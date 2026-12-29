#include "mqtt_bridge.h"
#include "mqtt_state.h"
#include "esphome/core/defines.h"
#include "esphome/core/hal.h"
#include "esphome/components/appliance_auto/appliance_auto.h"
#include <esp_crt_bundle.h>
#include <esp_netif_sntp.h>
#include <nvs.h>
#include <ctime>
#include <memory>

namespace esphome::pairing_portal {
using namespace mqttcfg;
static constexpr char NAMESPACE_NAME[]="alefa-mqtt";
static constexpr char SETTINGS_KEY[]="settings";
static const char *truth(bool value) {return value?"true":"false";}

void MqttBridge::setup(const std::string &hostname) {
  hostname_=hostname;
  nvs_handle_t h;
  auto err=nvs_open(NAMESPACE_NAME,NVS_READONLY,&h);
  if(err==ESP_OK) {
    Stored s{};
    size_t n=sizeof(s);
    err=nvs_get_blob(h,SETTINGS_KEY,&s,&n);
    nvs_close(h);
    if(err==ESP_OK && (n!=sizeof(s)||!unpack(s,desired_)))err=ESP_FAIL;
  }
  if(err!=ESP_OK && err!=ESP_ERR_NVS_NOT_FOUND){link_=Link::ERROR;return;}
  if(desired_.enabled) {revision_=1;enabled_=true;link_=Link::WAIT_WIFI;}
}

MqttBridge::Save MqttBridge::save(const Form &form) {
  // Called serially by the HTTP task. Commit a complete record before
  // changing the live connection. No credentials in logs or responses.
  Config next;
  Result result;
  {
    LockGuard lock(mutex_);
    result=apply(desired_,form,next);
  }
  if(result==Result::PASSWORD_REQUIRED)return Save::PASSWORD_REQUIRED;
  if(result!=Result::OK)return Save::INVALID;
  auto stored=std::make_unique<Stored>(pack(next));
  nvs_handle_t h;
  if(stopping_ || nvs_open(NAMESPACE_NAME,NVS_READWRITE,&h)!=ESP_OK)return Save::STORAGE;
  const bool ok=nvs_set_blob(h,SETTINGS_KEY,stored.get(),sizeof(*stored))==ESP_OK &&
                nvs_commit(h)==ESP_OK;
  nvs_close(h);
  if(!ok)return Save::STORAGE;
  {
    LockGuard lock(mutex_);
    desired_=std::move(next);
    revision_.fetch_add(1);
    session_.fetch_add(1);
    incoming_.clear();results_.clear();state_.clear();
    enabled_=desired_.enabled;
    link_=!desired_.enabled?Link::DISABLED:wifi_?Link::CONNECTING:Link::WAIT_WIFI;
  }
  return Save::OK;
}

std::string MqttBridge::config_json(bool editable) {
  LockGuard lock(mutex_);
  const auto &c=desired_;
  std::string s="{\"enabled\":";s+=truth(c.enabled);
  s+=",\"tls\":";s+=truth(c.tls);
  s+=",\"port\":"+std::to_string(c.port);
  s+=",\"host\":";state_detail::quote(s,editable?c.host:"");
  s+=",\"username\":";state_detail::quote(s,editable?c.username:"");
  s+=",\"has_password\":";s+=truth(editable && !c.password.empty());
  s+=",\"editable\":";s+=truth(editable);
  s+=",\"topic\":";state_detail::quote(s,c.topic);
  s+=",\"base\":";state_detail::quote(s,base(c,hostname_));
  return s+"}";
}

std::string MqttBridge::status_json(bool editable) const {
  static constexpr const char *names[]={"disabled","waiting_wifi","waiting_time","connecting",
                                        "connected","disconnected","auth_error","error"};
  return std::string("{\"status\":\"")+names[unsigned(link_.load())]+"\",\"editable\":"+truth(editable)+"}";
}

void MqttBridge::loop(bool wifi) {
  if(wifi_.exchange(wifi) && !wifi && enabled_) {
    // Invalidate the session even on a very short Wi-Fi outage that the
    // network worker would miss between iterations.
    revision_.fetch_add(1);
    drop_(Link::WAIT_WIFI);
  }
  if(!enabled_ || stopping_)return;
  const uint32_t now=millis();
  if(!worker_started_ && (!task_retry_ || int32_t(now-task_retry_)>=0)){
    worker_started_=xTaskCreate(worker_,"alefa_mqtt",4608,this,3,nullptr)==pdPASS;
    if(!worker_started_){task_retry_=now+15000;link_=Link::ERROR;return;}
  }
  if(!wifi || link_!=Link::CONNECTED){sampled_=false;return;}
  dispatch_(now);
  if(sampled_ && uint32_t(now-sample_at_)<500)return;
  sample_at_=now;sampled_=true;
  auto *a=appliance_auto::global_appliance;
  appliance_auto::State sample;
  auto json=state_json(hostname_,ESPHOME_PROJECT_VERSION,a->profile(),a->read_bridge_state(sample)?&sample:nullptr);
  LockGuard lock(mutex_);
  state_=std::move(json);
}

void MqttBridge::dispatch_(uint32_t now) {
  Pending item{};uint32_t session;
  {
    LockGuard lock(mutex_);
    if(incoming_.empty() || link_!=Link::CONNECTED)return;
    item=std::move(incoming_.front());incoming_.pop_front();
    session=session_.load();
  }
  const auto &c=item.command;
  auto *a=appliance_auto::global_appliance;
  const char *status;
  if(!item.valid)status="invalid";
  else if(uint32_t(now-item.at)>2000)status="expired";
  else if(!item.ready || !enabled_ || !a->online() || !wifi_ || link_!=Link::CONNECTED ||
          session!=session_.load())status="offline";
  else status=a->mqtt_control(c.key,c.service,c.value)?"accepted":"unsupported";
  std::string result="{\"status\":\"";result+=status;result+='"';
  if(item.valid){
    result+=",\"command\":\""+c.key;
    if(c.service>=0)result+="/"+std::to_string(c.service);
    result+='"';
  }
  result+='}';
  LockGuard lock(mutex_);
  if(session==session_.load() && link_==Link::CONNECTED && results_.size()<8)
    results_.push_back(std::move(result));
}

void MqttBridge::drop_(Link status) {
  LockGuard lock(mutex_);
  link_=status;session_.fetch_add(1);
  incoming_.clear();results_.clear();state_.clear();
}

void MqttBridge::event_(void *arg,esp_event_base_t,int32_t,void *data) {
  static_cast<MqttBridge *>(arg)->on_event_(*static_cast<esp_mqtt_event_t *>(data));
}

void MqttBridge::on_event_(esp_mqtt_event_t &ev) {
  if(ev.client!=client_ || active_!=revision_.load() || stopping_ || !wifi_)return;
  switch(ev.event_id) {
    case MQTT_EVENT_BEFORE_CONNECT:
      started_at_=millis();drop_(Link::CONNECTING);break;
    case MQTT_EVENT_CONNECTED:
      drop_(Link::CONNECTING);
      subscription_=esp_mqtt_client_subscribe_single(ev.client,(root_+"/set/#").c_str(),1);
      if(subscription_<0)drop_(Link::ERROR);
      break;
    case MQTT_EVENT_SUBSCRIBED:
      if(subscription_<0 || ev.msg_id!=subscription_ || ev.data_len!=1 || !ev.data ||
         uint8_t(ev.data[0])>1 || (ev.error_handle && ev.error_handle->error_type==MQTT_ERROR_TYPE_SUBSCRIBE_FAILED))
        drop_(Link::AUTH);
      else {session_.fetch_add(1);link_=Link::CONNECTED;}
      break;
    case MQTT_EVENT_ERROR: {
      auto *e=ev.error_handle;
      const bool denied=e && e->error_type==MQTT_ERROR_TYPE_CONNECTION_REFUSED &&
          (e->connect_return_code==MQTT_CONNECTION_REFUSE_BAD_USERNAME ||
           e->connect_return_code==MQTT_CONNECTION_REFUSE_NOT_AUTHORIZED);
      drop_(denied?Link::AUTH:Link::ERROR);
      break;
    }
    case MQTT_EVENT_DISCONNECTED:
      if(link_!=Link::AUTH && link_!=Link::ERROR)drop_(Link::DISCONNECTED);
      break;
    case MQTT_EVENT_DATA: {
      // Only accept complete, current-session, non-retained requests for
      // exactly this device. Never echo arbitrary user payloads to the broker.
      if(link_!=Link::CONNECTED || ev.retain || ev.dup || ev.current_data_offset!=0 ||
         ev.total_data_len!=ev.data_len || ev.data_len<=0 || ev.data_len>32 ||
         !ev.topic || !ev.data || ev.topic_len<=0 || ev.topic_len>128)return;
      const std::string_view topic(ev.topic,ev.topic_len);
      const size_t n=root_.size();
      if(topic.size()<=n+5 || topic.substr(0,n)!=root_ || topic.substr(n,5)!="/set/")return;
      Pending item{};
      item.at=millis();
      item.ready=appliance_auto::global_appliance->portal_ready();
      item.valid=parse_command(std::string(topic.substr(n+5)),std::string(ev.data,ev.data_len),item.command);
      LockGuard lock(mutex_);
      if(active_==revision_.load() && link_==Link::CONNECTED && incoming_.size()<8)
        incoming_.push_back(std::move(item));
      break;
    }
    default:break;
  }
}

bool MqttBridge::connect_(const Config &c) {
  root_=base(c,hostname_);
  const std::string will=root_+"/availability";
  esp_mqtt_client_config_t cfg{};
  cfg.broker.address.hostname=c.host.c_str();
  cfg.broker.address.port=c.port;
  cfg.broker.address.transport=c.tls?MQTT_TRANSPORT_OVER_SSL:MQTT_TRANSPORT_OVER_TCP;
  if(c.tls)cfg.broker.verification.crt_bundle_attach=esp_crt_bundle_attach;
  cfg.credentials.client_id=hostname_.c_str();
  if(!c.username.empty())cfg.credentials.username=c.username.c_str();
  if(!c.password.empty())cfg.credentials.authentication.password=c.password.c_str();
  cfg.session.last_will.topic=will.c_str();
  cfg.session.last_will.msg="offline";
  cfg.session.last_will.qos=1;
  cfg.session.last_will.retain=1;
  cfg.session.protocol_ver=MQTT_PROTOCOL_V_3_1_1;
  cfg.session.keepalive=30;
  cfg.network.timeout_ms=5000;
  cfg.network.reconnect_timeout_ms=10000;
  cfg.task.priority=4;
  cfg.task.stack_size=6144;
  cfg.buffer.size=1024;
  cfg.buffer.out_size=1536;
  cfg.outbox.limit=4096;
  started_at_=millis();link_=Link::CONNECTING;
  client_=esp_mqtt_client_init(&cfg);
  if(!client_)return false;
  if(esp_mqtt_client_register_event(client_,MQTT_EVENT_ANY,event_,this)!=ESP_OK ||
     esp_mqtt_client_start(client_)!=ESP_OK){
    esp_mqtt_client_destroy(client_);client_=nullptr;
    return false;
  }
  return true;
}

bool MqttBridge::publish_(const char *suffix,const std::string &payload,bool retain) {
  // QoS 0 publishes run on the worker and never queue stale states for replay.
  return esp_mqtt_client_publish(client_,(root_+suffix).c_str(),payload.data(),payload.size(),0,retain?1:0)>=0;
}

void MqttBridge::disconnect_() {
  if(!client_)return;
  if(announced_ && wifi_)publish_("/availability","offline",true);
  esp_mqtt_client_destroy(client_);
  client_=nullptr;
  announced_=false;
  sent_.clear();
  drop_(Link::DISCONNECTED);
}

void MqttBridge::service_() {
  const auto now=millis();
  if(active_!=revision_.load() || !wifi_ || !enabled_) {
    disconnect_();
    if(timed_){esp_netif_sntp_deinit();timed_=false;}
    active_=revision_.load();retry_=0;
    if(!enabled_){link_=Link::DISABLED;return;}
    if(!wifi_){link_=Link::WAIT_WIFI;return;}
  }
  if(!client_) {
    if(retry_ && int32_t(now-retry_)<0)return;
    Config c;
    {
      LockGuard lock(mutex_);
      if(active_!=revision_.load() || !enabled_)return;
      c=desired_;
    }
    if(c.tls && std::time(nullptr)<1700000000) {
      if(!timed_){
        esp_sntp_config_t cfg=ESP_NETIF_SNTP_DEFAULT_CONFIG("pool.ntp.org");
        cfg.wait_for_sync=false;
        timed_=esp_netif_sntp_init(&cfg)==ESP_OK;
      }
      link_=Link::WAIT_TIME;retry_=now+3000;return;
    }
    if(!connect_(c)){link_=Link::ERROR;retry_=now+15000;}
    return;
  }
  if(active_!=revision_.load() || !enabled_ || !wifi_)return;
  if(link_!=Link::CONNECTED) {
    // IDF normally handles reconnects. Retry the full handshake after a
    // missing/rejected SUBACK, which otherwise leaves TCP up indefinitely.
    const auto started=started_at_.load();
    if(int32_t(now-started)>25000) {
      disconnect_();retry_=now+5000;
    }
    return;
  }
  const auto session=session_.load();
  if(published_session_!=session) {
    published_session_=session;announced_=false;sent_.clear();
  }
  if(!announced_){
    if(!publish_("/availability","online",true))return;
    announced_=true;
  }
  std::string state,result;
  {
    LockGuard lock(mutex_);
    if(active_!=revision_.load() || session!=session_.load() || link_!=Link::CONNECTED)return;
    if(!results_.empty()){
      result=std::move(results_.front());results_.pop_front();
    }
    if(state_!=sent_ || uint32_t(now-last_sent_)>=60000U)state=state_;
  }
  if(!result.empty())publish_("/result",result,false);
  if(!state.empty() && session==session_.load() && publish_("/state",state,true)) {
    sent_=std::move(state);last_sent_=now;
  }
}

void MqttBridge::worker_(void *self) {
  auto *bridge=static_cast<MqttBridge *>(self);
  while(!bridge->stopping_) {
    bridge->service_();
    vTaskDelay(pdMS_TO_TICKS(80));
  }
  bridge->disconnect_();
  bridge->done_=true;
  vTaskDelete(nullptr);
}
void MqttBridge::shutdown(){
  stopping_=true;
  if(worker_started_)for(unsigned i=0;i<20 && !done_;++i)vTaskDelay(pdMS_TO_TICKS(10));
}

} // namespace esphome::pairing_portal
