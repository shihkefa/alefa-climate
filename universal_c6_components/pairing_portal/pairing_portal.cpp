#include "pairing_portal.h"
#include "esphome/components/appliance_auto/appliance_auto.h"
#include "esphome/components/mijia_bridge/mijia_display.h"
#include "portal_ui.h"
#include "esphome/components/wifi/wifi_component.h"
#include "esphome/components/network/util.h"
#include "esphome/core/application.h"
#include "esphome/core/hal.h"
#include "esphome/core/log.h"
#include <esp_random.h>
#include <esp_wifi.h>
#include <esp_netif.h>
#include <cstring>
#include <lwip/sockets.h>
#include "ap_dns.h"
#include "esphome/components/wifi/scan_list.h"
#include <qrcodegen.h>
#include <cstdio>
#include <cstdlib>
#include <cerrno>
#include <climits>

namespace esphome::pairing_portal {
static const char *const TAG = "pairing_portal";

static std::string current_ip() {
  for (const auto &ip : network::get_ip_addresses()) {
    if (!ip.is_set()) continue;
    char buffer[network::IP_ADDRESS_BUFFER_SIZE];
    ip.str_to(buffer);
    return buffer;
  }
  return {};
}

static std::string json_quote(const std::string &value) {
  std::string result = "\"";
  char escaped[7];
  for (unsigned char c : value) {
    if (c == '"' || c == '\\') {
      result += '\\';
      result += static_cast<char>(c);
    } else if (c < 0x20) {
      snprintf(escaped, sizeof(escaped), "\\u%04x", c);
      result += escaped;
    } else {
      result += static_cast<char>(c);
    }
  }
  return result + '"';
}

void PairingPortal::setup() {
  char token[33];
  snprintf(token, sizeof(token), "%08lx%08lx%08lx%08lx",
           (unsigned long) esp_random(), (unsigned long) esp_random(),
           (unsigned long) esp_random(), (unsigned long) esp_random());
  csrf_ = token;
  hostname_ = App.get_name().c_str();
  mqtt_.setup(hostname_);
  base_->add_handler(this);
  base_->init();
  auto *w=wifi::global_wifi_component;
  w->set_ap_timeout(0);
  startup_at_=millis();
  fallback_pending_=w->has_sta() && !w->is_connected();
  if(!w->has_sta())open_setup();
  ESP_LOGI(TAG, "Setup: http://192.168.4.1/ (AP) or device Wi-Fi IP; web login disabled");
  ESP_LOGI(TAG, "Local URL: http://%s.local/", hostname_.c_str());
}

bool PairingPortal::pairing_visible_() const {
  return wifi_connected_.load() && profile_valid_.load() &&
      qr_ready_.load() && !matter_->commissioned() && matter_->pairing_open();
}

void PairingPortal::render_qr_() {
  uint8_t scratch[qrcodegen_BUFFER_LEN_FOR_VERSION(5)];
  uint8_t qr[qrcodegen_BUFFER_LEN_FOR_VERSION(5)];
  if (!qrcodegen_encodeText(matter_->qr_code().c_str(), scratch, qr, qrcodegen_Ecc_MEDIUM,
                           1, 5, qrcodegen_Mask_AUTO, true)) {
    ESP_LOGE(TAG, "Cannot encode Matter QR payload");
    return;
  }
  const int size = qrcodegen_getSize(qr);
  char buffer[140];
  snprintf(buffer, sizeof(buffer), "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 %d %d' shape-rendering='crispEdges'>", size + 8, size + 8);
  svg_ = buffer;
  svg_ += "<rect width='100%' height='100%' fill='white'/><path fill='black' d='";
  for (int y = 0; y < size; y++) {
    for (int x = 0; x < size; x++) {
      if (qrcodegen_getModule(qr, x, y)) {
        snprintf(buffer, sizeof(buffer), "M%d %dh1v1h-1z", x + 4, y + 4);
        svg_ += buffer;
      }
    }
  }
  svg_ += "'/></svg>";
  qr_ready_.store(true); // Publish immutable SVG to the HTTP task.
}

void PairingPortal::service_ap_() {
  auto *w=wifi::global_wifi_component;
  const bool active=requested_ && !rescue_error_ && ap_ready_ && w->is_ap_active() && !w->is_disabled();
  const bool was=ap_live_.exchange(active);
  if(!active) {
    if(was) w->set_keep_scan_results(false);
    if(dns_fd_>=0){lwip_close(dns_fd_);dns_fd_=-1;}
    scan_requested_.store(false);
    return;
  }
  const uint32_t now=millis();
  if(!was) {
    w->set_keep_scan_results(true);
    dns_retry_=now;
    scan_at_=now-6000;
    scan_requested_.store(true);
  }
  // Disconnected STA retries already scan. Keep their full results.
  // Never move a connected STA to STA_SCANNING just to refresh the portal.
  if(scan_requested_.load() && uint32_t(now-scan_at_)>=3000U) {
    scan_at_=now;
    if(!w->has_sta() || (w->is_connected() && !w->is_roaming_scan_active())){
      wifi_mode_t mode;
      if(esp_wifi_get_mode(&mode)==ESP_OK &&
         (mode==WIFI_MODE_APSTA || (mode==WIFI_MODE_AP && esp_wifi_set_mode(WIFI_MODE_APSTA)==ESP_OK))){
        wifi_scan_config_t cfg{};
        cfg.show_hidden=true;cfg.scan_time.active.min=30;cfg.scan_time.active.max=80;
        cfg.coex_background_scan=true;
        if(esp_wifi_scan_start(&cfg,false)==ESP_OK)scan_requested_.store(false);
      }
    } else if(w->has_sta() && !w->is_connected())scan_requested_.store(false);
  }
  if(dns_fd_<0 && int32_t(now-dns_retry_)>=0) {
    dns_retry_=now+2000;
    sockaddr_in local{};
    local.sin_family=AF_INET;local.sin_port=htons(53);
    local.sin_addr.s_addr=htonl(0xc0a80401U);
    int fd=lwip_socket(AF_INET,SOCK_DGRAM,IPPROTO_UDP);
    if(fd>=0) {
      if(lwip_bind(fd,reinterpret_cast<sockaddr*>(&local),sizeof(local))==0) dns_fd_=fd;
      else lwip_close(fd);
    }
  }
  if(dns_fd_<0) return;
  for(int k=0;k<3;k++){
    uint8_t b[512];sockaddr_in from{};socklen_t sz=sizeof(from);
    int len=lwip_recvfrom(dns_fd_,b,sizeof(b),MSG_DONTWAIT,reinterpret_cast<sockaddr*>(&from),&sz);
    if(len<=0)break;
    if((ntohl(from.sin_addr.s_addr)&0xffffff00U)!=0xc0a80400U)continue;
    auto n=ap_dns(b,len,sizeof(b));
    if(n) lwip_sendto(dns_fd_,b,n,MSG_DONTWAIT,reinterpret_cast<sockaddr*>(&from),sz);
  }
}

static bool setup_interface_up() {
  auto *net=esp_netif_get_handle_from_ifkey("WIFI_AP_DEF");
  esp_netif_ip_info_t info{};
  return net && esp_netif_is_netif_up(net) && esp_netif_get_ip_info(net,&info)==ESP_OK &&
         info.ip.addr==htonl(0xc0a80401U);
}

// One fallback opportunity per boot. A later STA outage never re-arms it.
// Keep the STA retry state machine running, including after AP expiry.
void PairingPortal::service_recovery_() {
  auto *w=wifi::global_wifi_component;
  const uint32_t now=millis();
  const bool connected=w->is_connected();
  if(fallback_pending_) {
    if(connected)fallback_pending_=false;
    else if(uint32_t(now-startup_at_)>=60000U)open_setup();
  }
  // Check on every loop, even if clients are on the AP or the driver
  // already dropped it. Do not recreate the AP after STA success.
  if(requested_) {
    if(!connected)station_at_open_=false;
    else if(!station_at_open_) {
      requested_=false;
      fallback_pending_=false;
      ap_ready_=false;
      idle_=false;
      missing_ap_ticks_=0;
      rescue_tick_=now-1000U;
      ESP_LOGI(TAG,"Home Wi-Fi connected, closing setup AP");
    }
  }
  if(uint32_t(now-rescue_tick_)<1000U)return;
  rescue_tick_=now;
  wifi_mode_t mode;
  if(esp_wifi_get_mode(&mode)!=ESP_OK)return;
  const bool running=mode==WIFI_MODE_APSTA || mode==WIFI_MODE_AP;
  ap_ready_=running && w->is_ap_active() && setup_interface_up();
  if(rescue_error_){
    if(running && esp_wifi_set_mode(WIFI_MODE_STA)!=ESP_OK)return;
    rescue_error_=false;
    return;
  }
  if(!running || ap_ready_)missing_ap_ticks_=0;
  if(running && requested_ && !ap_ready_) {
    // Mode may be stale during STA cooldown. Allow time for AP_START,
    // then retry without stopping the STA.
    if(++missing_ap_ticks_>=4){
      esp_wifi_set_mode(WIFI_MODE_STA);
      missing_ap_ticks_=0;
    }
    return;
  }
  if(running && requested_) {
    wifi_sta_list_t clients{};
    if(esp_wifi_ap_get_sta_list(&clients)!=ESP_OK || clients.num>0) {
      // An unknown client count is not evidence of an idle AP.
      idle_=false;
      return;
    }
    if(!idle_){idle_=true;idle_at_=now;}
    if(uint32_t(now-idle_at_)<900000U)return;
    requested_=false;
    ESP_LOGI(TAG,"Setup AP idle for 15 minutes; keeping Wi-Fi STA enabled");
  }
  if(!requested_){
    if(running)esp_wifi_set_mode(WIFI_MODE_STA);
    return;
  }
  // Restore an interrupted setup session only while still requested.
  if(running || mode!=WIFI_MODE_STA)return;
  const auto ap=w->get_ap();
  const auto pass=ap.get_password();
  wifi_config_t cfg{};
  if(hostname_.empty() || hostname_.size()>sizeof(cfg.ap.ssid) ||
     pass.size()<8 || pass.size()>=sizeof(cfg.ap.password))return;
  std::memcpy(cfg.ap.ssid,hostname_.data(),hostname_.size());
  cfg.ap.ssid_len=hostname_.size();
  std::memcpy(cfg.ap.password,pass.c_str(),pass.size());
  cfg.ap.authmode=WIFI_AUTH_WPA2_PSK;
  cfg.ap.pairwise_cipher=WIFI_CIPHER_TYPE_CCMP;
  uint8_t channel=1;
  wifi_second_chan_t secondary{};
  if(!w->is_connected() || esp_wifi_get_channel(&channel,&secondary)!=ESP_OK || !channel)channel=1;
  cfg.ap.channel=channel;
  cfg.ap.max_connection=4;
  cfg.ap.beacon_interval=100;
  if(esp_wifi_set_mode(WIFI_MODE_APSTA)!=ESP_OK)return;
  if(esp_wifi_set_config(WIFI_IF_AP,&cfg)!=ESP_OK){
    rescue_error_=true;
    esp_wifi_set_mode(WIFI_MODE_STA);
    ESP_LOGW(TAG,"Cannot configure setup AP, retrying");
  } else if(!idle_) {
    idle_=true;idle_at_=now;
  }
}

void PairingPortal::loop() {
  if(boot_.tick(millis())==Action::AP)open_setup();
  service_recovery_();
  service_ap_();
  const bool station=wifi::global_wifi_component->is_connected();
  wifi_connected_.store(station);
  mqtt_.loop(station);
  profile_valid_.store(appliance_auto::global_appliance->pairing_profile_valid());
  if (matter_->ready() && !qr_ready_.load() && !matter_->qr_code().empty()) render_qr_();
}

Action PairingPortal::button_edge(bool down) {
  const auto action=boot_.edge(down,millis());
  if(action==Action::AP)open_setup();
  return action;
}

void PairingPortal::open_setup() {
  fallback_pending_=false;
  // BOOT x5 remains useful when Wi-Fi is already connected. The next
  // connection (including a network change) ends that manual session.
  station_at_open_=wifi::global_wifi_component->is_connected();
  requested_=true;
  idle_=false;
  rescue_tick_=millis()-1000U;
  ESP_LOGI(TAG,"Setup AP requested; timeout after 15 minutes without clients");
}

// Select by local socket address. Host headers may point to a captive-portal
// probe domain. Treat ambiguous requests as AP-side for Matter access.
static bool via_ap(AsyncWebServerRequest *req) {
  sockaddr_storage addr{};
  socklen_t len=sizeof(addr);
  if(lwip_getsockname(httpd_req_to_sockfd(*req),reinterpret_cast<sockaddr*>(&addr),&len)!=0)return true;
  const auto ap=htonl(0xc0a80401U);
  if(addr.ss_family==AF_INET)return reinterpret_cast<sockaddr_in*>(&addr)->sin_addr.s_addr==ap;
#if LWIP_IPV6
  if(addr.ss_family==AF_INET6){
    const auto &ip=reinterpret_cast<sockaddr_in6*>(&addr)->sin6_addr;
    const uint8_t prefix[12]={0,0,0,0,0,0,0,0,0,0,255,255};
    if(!std::memcmp(ip.s6_addr,prefix,12))return !std::memcmp(ip.s6_addr+12,&ap,4);
    // Accept native IPv6 from the home STA only. Link-local and global
    // addresses must both match a current address of the station.
    auto *sta=esp_netif_get_handle_from_ifkey("WIFI_STA_DEF");
    esp_ip6_addr_t ips[CONFIG_LWIP_IPV6_NUM_ADDRESSES]{};
    const int n=sta?esp_netif_get_all_ip6(sta,ips):0;
    for(int i=0;i<n;++i)if(!std::memcmp(ips[i].addr,ip.s6_addr,16))return false;
    return true;
  }
#endif
  return true;
}

void PairingPortal::save_mqtt_(AsyncWebServerRequest *request) {
  if(!ap_live_.load()){
    request->send(409,"application/json","{\"error\":\"locked\"}");return;
  }
  const mqttcfg::Form form{request->arg("enabled"),request->arg("tls"),request->arg("host"),
    request->arg("port"),request->arg("username"),request->arg("password"),
    request->arg("clear_password"),request->arg("topic")};
  switch(mqtt_.save(form)){
    case MqttBridge::Save::OK:request->send(200,"application/json","{\"ok\":true}");break;
    case MqttBridge::Save::PASSWORD_REQUIRED:request->send(409,"application/json","{\"error\":\"password_required\"}");break;
    case MqttBridge::Save::INVALID:request->send(400,"application/json","{\"error\":\"invalid\"}");break;
    default:request->send(500,"application/json","{\"error\":\"storage\"}");break;
  }
}

bool PairingPortal::canHandle(AsyncWebServerRequest *request) const {
  char url[AsyncWebServerRequest::URL_BUF_SIZE];
  auto path = request->url_to(url);
  return (ap_live_.load() && request->method()==HTTP_GET && via_ap(request)) || path == "/networks" || path == "/rescan" || path == "/" || path == "/matter" || path == "/matter/qr.svg" ||
         path == "/status" || path == "/config" || path == "/wifi" ||
         path == "/pairing" || path == "/control" || path == "/mqtt" || path == "/matter/reset";
}

void PairingPortal::handleRequest(AsyncWebServerRequest *request) {
  char url[AsyncWebServerRequest::URL_BUF_SIZE];
  auto path = request->url_to(url);
  const bool ap=via_ap(request);
  if(ap && !ap_live_.load()){
    request->send(409,"text/plain","Setup AP unavailable");return;
  }
  if(ap && request->method()==HTTP_GET) {
    const auto host=request->get_header("Host");
    if((host.has_value() && *host!="192.168.4.1" && *host!="192.168.4.1:80" && *host!=hostname_+".local") ||
       (path!="/" && path!="/matter" && path!="/networks" && path!="/config" && path!="/status" && path!="/matter/qr.svg" && path!="/favicon.ico")) {
      request->redirect("http://192.168.4.1/");return;
    }
    if(path=="/favicon.ico"){request->send(404,"text/plain","");return;}
  }
  if(path=="/rescan"){
    if(!ap || request->method()!=HTTP_POST || request->arg("token")!=csrf_) {
      request->send(409,"text/plain","AP only");return;
    }
    scan_requested_.store(true);
    request->send(200,"application/json","{}");return;
  }
  if(path=="/networks"){
    if(!ap || request->method()!=HTTP_GET){request->send(404,"text/plain","AP only");return;}
    std::string body="[";
    {
      wifi::ScanResultsLock guard(wifi::global_wifi_component);
      const auto &entries=wifi::global_wifi_component->get_scan_result();
      size_t count=0;
      for(const auto &e:entries){
        bool auth=false;
        if(!wifi::should_show_scan_entry(entries,e,auth) || e.get_ssid().empty())continue;
        if(count++)body+=',';
        body+="{\"ssid\":"+json_quote(std::string(e.get_ssid().c_str()))+",\"rssi\":"+std::to_string(e.get_rssi())+
              ",\"secure\":"+(auth?"true":"false")+"}";
        if(count>=32)break;
      }
    }
    body+="]";
    auto *res=request->beginResponse(200,"application/json",body);
    res->addHeader("Cache-Control","no-store");request->send(res);return;
  }
  if (path == "/wifi" || path == "/pairing" || path == "/control" || path == "/mqtt" || path == "/matter/reset") {
    if (request->method() != HTTP_POST || request->contentLength()>1024 ||
        httpd_req_get_url_query_len(*request)!=0 || request->arg("token") != csrf_) {
      request->send(409, "text/plain", "Invalid setup request");
      return;
    }
    if(path=="/mqtt"){save_mqtt_(request);return;}
    if(path=="/matter/reset"){
      const auto host=request->get_header("Host");
      const auto ip=current_ip();
      const auto local=hostname_+".local";
      const bool known=host && (*host==local || *host==local+":80" ||
            (!ip.empty() && (*host==ip || *host==ip+":80")) ||
            (!host->empty() && host->front()=='[' && host->find(']')!=std::string::npos));
      if(!known || ap || !wifi_connected_.load() || !matter_->ready() ||
         request->arg("confirm")!="RESET" || resetting_.exchange(true)){
        request->send(409,"application/json","{\"error\":\"locked\"}");return;
      }
      this->defer([this](){
        this->set_timeout("reset_matter",750,[this](){
          matter_->factory_reset();
          this->set_timeout("reset_unlock",15000,[this](){resetting_=false;});
        });
      });
      request->send(200,"application/json","{\"ok\":true}");return;
    }
    if (path == "/pairing") {
      if (ap || !wifi_connected_.load() || !profile_valid_.load() ||
          !matter_->ready() || matter_->commissioned()) {
        request->send(409, "text/plain", "Pairing unavailable");
        return;
      }
      this->defer([this]() { matter_->reopen_pairing(); });
      request->send(200, "application/json", "{\"ok\":true}");
      return;
    }
    if (path == "/control") {
      const auto command = request->arg("command");
      const auto service_text = request->arg("service");
      const auto value_text = request->arg("value");
      if (command == "apple_fan_compat") {
        if (!service_text.empty() || (value_text != "0" && value_text != "1")) {
          request->send(400, "text/plain", "風速相容設定無效"); return;
        }
        auto *device = appliance_auto::global_appliance;
        if (!device || !device->portal_ready() || !appliance_auto::is_ac(device->profile())) {
          request->send(409, "text/plain", "請先連上空調"); return;
        }
        const bool enabled = value_text == "1";
        if (!device->save_apple_fan_compat(enabled)) {
          request->send(500, "text/plain", "無法儲存風速相容設定，請稍後再試"); return;
        }
        request->send(200, "application/json", enabled ?
          "{\"ok\":true,\"apple_fan_compat\":true}" : "{\"ok\":true,\"apple_fan_compat\":false}");
        return;
      }
      if(command=="mijia_humidity") {
        if(!service_text.empty() || (value_text!="0" && value_text!="1")) {
          request->send(400,"text/plain","米家顯示設定無效");return;
        }
        auto *device=appliance_auto::global_appliance;
        if(!device || !device->portal_ready() || device->profile()!=appliance_auto::Profile::TAI_DEHUM) {
          request->send(409,"text/plain","請先連上除濕機");return;
        }
        const bool enabled=value_text=="1";
        if(!mijia_bridge::humidity_display.save(enabled)) {
          request->send(500,"text/plain","無法儲存米家顯示設定，請稍後再試");return;
        }
        request->send(200,"application/json",enabled ?
          "{\"ok\":true,\"mijia_humidity\":true}" : "{\"ok\":true,\"mijia_humidity\":false}");
        return;
      }
      char *end = nullptr;
      errno = 0;
      const long service = service_text.empty() ? -1 : std::strtol(service_text.c_str(), &end, 10);
      if (!service_text.empty() && (end == service_text.c_str() || *end != '\0' || errno == ERANGE || service < -1 || service > 127)) {
        request->send(400, "text/plain", "Invalid service"); return;
      }
      end = nullptr;
      errno = 0;
      const long value = value_text.empty() ? -1 : std::strtol(value_text.c_str(), &end, 10);
      if (value_text.empty() || end == value_text.c_str() || *end != '\0' || errno == ERANGE || value < 0 || value > 65534) {
        request->send(400, "text/plain", "Invalid value"); return;
      }
      if (appliance_auto::global_appliance == nullptr ||
          !appliance_auto::global_appliance->portal_ready() ||
          !appliance_auto::global_appliance->validate_portal_control_(command, int(service), int(value))) {
        request->send(409, "text/plain", "Appliance is not ready or command is not supported");
        return;
      }
      // The HTTP task only validates immutable profile/ranges and the atomic
      // readiness flag. All mutable command/UART state belongs to the main loop.
      this->defer([command, service, value]() {
        if (!appliance_auto::global_appliance->portal_control(command, int(service), int(value)))
          ESP_LOGW(TAG, "Control discarded: appliance disconnected before execution");
      });
      request->send(200, "application/json", "{\"ok\":true,\"queued\":true}");
      return;
    }
    if (!ap_live_.load()) {
      request->send(409, "text/plain", "Press BOOT five times to allow Wi-Fi changes");
      return;
    }
    const auto ssid = request->arg("ssid");
    const auto psk = request->arg("psk");
    if (ssid.empty() || ssid.size() > 32 || psk.size() > 63 ||
        (!psk.empty() && psk.size() < 8) || ssid.find('\0') != std::string::npos ||
        psk.find('\0') != std::string::npos) {
      request->send(400, "text/plain", "SSID: 1-32 bytes. Password: 8-63 bytes or blank for an open network.");
      return;
    }
    this->defer([this, ssid, psk]() {
      this->set_timeout("apply_wifi", 1500, [this, ssid, psk]() {
        auto *wifi=wifi::global_wifi_component;
        const bool initiate=!wifi->has_sta() || wifi->is_connected();
        wifi->save_wifi_sta(ssid,psk);
        // Explicit credential changes switch only the station's target.
        // A failing saved network already has a retry in flight. ESPHome
        // exits cooldown automatically with the newly selected target.
        if(initiate)wifi->start_connecting(wifi->get_sta());
      });
    });
    request->send(200, "application/json", "{\"ok\":true}");
    return;
  }
  if (request->method() != HTTP_GET) {
    request->send(400, "text/plain", "Method not allowed");
    return;
  }
  if (path == "/config") {
    std::string config = "{\"name\":" + json_quote(hostname_);
    config += ",\"url\":" + json_quote("http://" + hostname_ + ".local/");
    config += ",\"ip\":" + json_quote(ap ? "192.168.4.1" : current_ip());
    config += ap ? ",\"setup_ap\":true" : ",\"setup_ap\":false";
    config += ",\"token\":" + json_quote(csrf_);
    config += ",\"manual_code\":" + json_quote(!ap && pairing_visible_() ? matter_->manual_code() : "");
    config += ",\"mqtt\":" + mqtt_.config_json(ap_live_.load()) + "}";
    auto *response = request->beginResponse(200, "application/json", config);
    response->addHeader("Cache-Control", "no-store");
    response->addHeader("X-Content-Type-Options", "nosniff");
    request->send(response);
    return;
  }
  if (path == "/matter/qr.svg") {
    if (ap || !pairing_visible_()) {
      request->send(409, "text/plain", "Pairing closed, already paired, or starting");
      return;
    }
    auto *response = request->beginResponse(200, "image/svg+xml", svg_);
    response->addHeader("Cache-Control", "no-store");
    request->send(response);
    return;
  }
  if (path == "/status") {
    std::string status = "{\"schema_version\":3,\"name\":" + json_quote(hostname_);
    status += ",\"paired\":";
    status += matter_->commissioned() ? "true" : "false";
    status += ",\"open\":";
    status += !ap && pairing_visible_() ? "true" : "false";
    status += ",\"ready\":";
    status += matter_->ready() ? "true" : "false";
    status += ",\"setup\":";
    status += ap_live_.load() ? "true" : "false";
    status += ",\"wifi\":";
    status += wifi_connected_.load() ? "true" : "false";
    status += ",\"transport\":\"wifi\"";
    status += ",\"ip\":" + json_quote(ap ? "192.168.4.1" : current_ip());
    status += ",\"mqtt\":" + mqtt_.status_json(ap_live_.load());
    status += mijia_bridge::humidity_display.enabled() ? ",\"mijia_humidity\":true" : ",\"mijia_humidity\":false";
    if (appliance_auto::is_ac(appliance_auto::global_appliance->profile()))
      status += appliance_auto::global_appliance->apple_fan_compat() ? ",\"apple_fan_compat\":true" : ",\"apple_fan_compat\":false";
    status += ",\"appliance\":" + appliance_auto::global_appliance->status_json() + "}";
    auto *response = request->beginResponse(200, "application/json", status);
    response->addHeader("Cache-Control", "no-store");
    request->send(response);
    return;
  }
  // Use the flash-backed HTTP response. Do not allocate two copies of the
  // whole page while Matter and a TLS handshake may also be using the heap.
  auto *response = request->beginResponse(200, "text/html; charset=utf-8",
                                          PORTAL_HTML_GZIP, sizeof(PORTAL_HTML_GZIP));
  response->addHeader("Content-Encoding", "gzip");
  response->addHeader("Cache-Control", "no-store");
  response->addHeader("X-Frame-Options", "DENY");
  response->addHeader("X-Content-Type-Options", "nosniff");
  request->send(response);
}
} // namespace esphome::pairing_portal
