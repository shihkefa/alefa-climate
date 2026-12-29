"""Extract the release code into a standalone C++17 Wi-Fi / Matter test."""
import argparse
from pathlib import Path

root = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument('--emit-cpp', type=Path, default=root.parent/'validation/wifi-policy.cpp')
args = p.parse_args()
y = (root/'Universal-C6-Pairing.yaml').read_text(encoding='utf-8')
m = (root/'universal_c6_components/matter/matter_component.cpp').read_text(encoding='utf-8')
w = (root/'universal_c6_components/pairing_portal/pairing_portal.cpp').read_text(encoding='utf-8')
assert 'RendezvousInformationFlag::kOnNetwork' in m and 'kDnssdOnly' in m
assert all(t not in m+y for t in ('RendezvousInformationFlag::kBLE', 'pause_wifi', 'ble_thread:', 'kThreadStateChange', 'kThreadConnectivityChange'))
assert '->disable()' not in m and 'esp_wifi_stop(' not in m
assert all(k in y for k in ('id(setup_portal).button_edge(x)', 'id(appliance).reidentify()', 'Action::MIJIA', 'id(mijia_module).start_pairing()', 'ap_timeout: 0s','reboot_timeout: 0s'))
assert not any(k in y for k in ('factory_reset','on_click:', 'open_setup()'))
assert all(k in w for k in ('!ap && pairing_visible_() ? matter_->manual_code() : ""', 'if (ap || !pairing_visible_())','via_ap(request)','if(!w->has_sta())open_setup()', 'fallback_pending_=w->has_sta() && !w->is_connected()', 'boot_.tick(millis())==Action::AP', 'request->arg("confirm")!="RESET"', 'matter_->factory_reset()', 'wifi->start_connecting(wifi->get_sta())'))
assert '->disable()' not in w and 'esp_wifi_stop(' not in w and 'factory_reset_all' not in w
assert '->clear_profile()' not in m
def method(src, signature):
    start = src.index(signature)
    return src[start:src.index('\n}', start)+2] + '\n'

head = r'''
#include <atomic>
#include <cassert>
#include <cstdio>
#include <string>
#include <cstdint>
#include <cstring>
#define ESP_LOGE(...)
#define ESP_LOGW(...)
#define ESP_LOGI(...)
#define CHIP_NO_ERROR 0
#define ESP_OK 0
namespace chip {
constexpr int kUndefinedFabricIndex=0;
enum class CommissioningWindowAdvertisement { kDnssdOnly };
namespace System::Clock { using Seconds32 = int; }
struct Server {
 static Server & GetInstance(){static Server ctx;return ctx;}
 Server & GetFabricTable(){return *this;}
 Server & GetCommissioningWindowManager(){return *this;}
 int total=0, pending=0, requests=0; bool window=false;
 int GetPendingNewFabricIndex()const{return pending;}
 unsigned FabricCount()const{return static_cast<unsigned>(total);}
 bool IsCommissioningWindowOpen(){return window;}
 int OpenBasicCommissioningWindow(int secs,CommissioningWindowAdvertisement adv){
   assert(secs==900&&adv==CommissioningWindowAdvertisement::kDnssdOnly);
   ++requests;window=true;return 0;
 }
};
namespace DeviceLayer {
struct Work{int ScheduleWork(void(*fn)(intptr_t),intptr_t arg){fn(arg);return 0;}};
Work PlatformMgr(){return {};}
}
}
struct MatterComponent {
 std::atomic<bool> commissioned_{false},pairing_open_{false};
 bool live=false;
 bool ready()const{return live;}
 bool commissioned()const{return commissioned_.load();}
 bool pairing_open()const{return pairing_open_.load();}
 void refresh_pairing_state();void reopen_pairing();
};
namespace wifi {
struct FakeRadio {
 bool connected=false, has=false;
 bool is_connected(){return connected;}
 bool has_sta(){return has;}
 bool is_ap_active(){return true;}
 struct Config {std::string get_password()const{return "testOnly!";}};
 Config get_ap(){return {};}
} radio,*global_wifi_component=&radio;
}
uint32_t t=0;
uint32_t millis(){return t;}
enum wifi_mode_t {WIFI_MODE_STA, WIFI_MODE_APSTA, WIFI_MODE_AP};
wifi_mode_t actual=WIFI_MODE_STA;
constexpr int WIFI_IF_AP=1,WIFI_AUTH_WPA2_PSK=2,WIFI_CIPHER_TYPE_CCMP=3;
struct wifi_config_t{struct {char ssid[32],password[64];int ssid_len,authmode,pairwise_cipher,channel,max_connection,beacon_interval;} ap;};
bool up=true;
bool setup_interface_up(){return up;}
int clients=0;
struct wifi_sta_list_t{int num;};
using wifi_second_chan_t=int;
int esp_wifi_get_channel(uint8_t *c,int*){*c=6;return 0;}
int esp_wifi_ap_get_sta_list(wifi_sta_list_t *list){list->num=clients;return clients<0?-1:0;}
bool fail_config=false,fail_close=false;
int open_attempts=0,close_attempts=0;
int esp_wifi_get_mode(wifi_mode_t* mode){*mode=actual;return 0;}
int esp_wifi_set_mode(wifi_mode_t mode){
 if(mode==WIFI_MODE_STA)++close_attempts;else ++open_attempts;
 if(fail_close&&mode==WIFI_MODE_STA)return -1;
 actual=mode;return 0;
}
int esp_wifi_set_config(int iface,wifi_config_t* c){
 assert(iface==WIFI_IF_AP&&actual==WIFI_MODE_APSTA);
 assert(c->ap.channel==(wifi::radio.connected?6:1));
 assert(c->ap.authmode==WIFI_AUTH_WPA2_PSK && c->ap.pairwise_cipher==WIFI_CIPHER_TYPE_CCMP);
 assert(std::string(c->ap.password)=="testOnly!"&&std::string(c->ap.ssid,c->ap.ssid_len)=="alefa-climate-test");
 return fail_config?-1:0;
}
struct PairingPortal {
 MatterComponent *matter_;
 std::atomic<bool> wifi_connected_{false},ap_live_{false},profile_valid_{false},qr_ready_{false},setup_override_{false};
 std::string hostname_="alefa-climate-test";
 uint32_t startup_at_=0,idle_at_=0,rescue_tick_=0;
 bool ap_ready_=false,station_at_open_=false;uint8_t missing_ap_ticks_=0;
 bool fallback_pending_=false,requested_=false,idle_=false,rescue_error_=false;
 void service_recovery_();void open_setup();bool pairing_visible_()const;
};
'''
tests = r'''
int main(){
 MatterComponent m;PairingPortal p{&m};auto &s=chip::Server::GetInstance();
 m.reopen_pairing();assert(!s.requests);
 m.live=true;m.reopen_pairing();m.reopen_pairing();assert(s.requests==1&&m.pairing_open());
 for(int mask=0;mask<64;mask++){
   p.wifi_connected_=bool(mask&1);p.ap_live_=bool(mask&2);
   p.profile_valid_=bool(mask&4);p.qr_ready_=bool(mask&8);
   s.total=bool(mask&16);s.window=bool(mask&32);
   m.refresh_pairing_state();
   assert(p.pairing_visible_()==((mask&~2)==(1+4+8+32)));
 }
 s.total=1;s.pending=1;s.window=false;m.refresh_pairing_state();
 assert(!m.commissioned());m.reopen_pairing();assert(s.requests==1);
 s.pending=0;m.refresh_pairing_state();assert(m.commissioned());
 m.reopen_pairing();assert(s.requests==1&&!m.pairing_open());
 s.total=2;s.pending=2;m.refresh_pairing_state();assert(m.commissioned());
 s.total=0;s.pending=0;m.reopen_pairing();assert(s.requests==2);
 puts("PASS: on-network 900s window, pending vs committed fabrics, 64 portal visibility states");
 auto step=[&](uint32_t delta){t+=delta;p.service_recovery_();};
 // STA wins even at the exact 60 s boundary across millis() wrap.
 t=0xffff8000U;wifi::radio={false,true};p.fallback_pending_=true;p.startup_at_=t;
 step(59999);assert(actual==WIFI_MODE_STA);
 wifi::radio.connected=true;step(1);assert(!p.fallback_pending_&&!p.requested_);
 wifi::radio.connected=false;step(1200000);assert(actual==WIFI_MODE_STA&&open_attempts==0);
 // A new boot with saved but unreachable network has exactly one fallback.
 p.fallback_pending_=true;p.startup_at_=t;
 step(59999);assert(actual==WIFI_MODE_STA);step(1);
 assert(actual==WIFI_MODE_APSTA&&!p.fallback_pending_);
 step(899000);assert(actual==WIFI_MODE_APSTA);
 step(1000);assert(actual==WIFI_MODE_STA&&!p.requested_);
 step(5400000);assert(actual==WIFI_MODE_STA);
 // Late boot success with an AP client. Do not wait for the next
 // one-second radio poll, or rearm the boot fallback on a later outage.
 p.fallback_pending_=true;p.startup_at_=t;
 step(60000);assert(actual==WIFI_MODE_APSTA);
 clients=1;step(1000);assert(p.ap_ready_&&p.requested_);
 wifi::radio.connected=true;step(1);
 assert(actual==WIFI_MODE_STA&&!p.requested_&&!p.fallback_pending_);
 wifi::radio.connected=false;step(60001);assert(actual==WIFI_MODE_STA);
 clients=0;
 // Manual open on a connected STA, clients and lost client-list readings.
 wifi::radio.connected=true;p.open_setup();step(0);assert(actual==WIFI_MODE_APSTA);
 clients=1;step(899000);step(1800000);assert(actual==WIFI_MODE_APSTA);
 clients=0;step(1000);step(899000);assert(actual==WIFI_MODE_APSTA);
 clients=-1;step(1000);assert(actual==WIFI_MODE_APSTA);
 clients=0;step(1000);step(899000);assert(actual==WIFI_MODE_APSTA);
 step(1000);assert(actual==WIFI_MODE_STA&&wifi::radio.connected);
 // ESPHome already dropped the AP on association. Never restore it.
 wifi::radio.connected=false; p.open_setup();step(0);step(300000);
 int opens=open_attempts;
 actual=WIFI_MODE_STA;wifi::radio.connected=true;step(1);step(1000);step(599000);
 assert(actual==WIFI_MODE_STA&&!p.requested_&&open_attempts==opens);
 // A manual five-tap session can run while STA is already connected.
 // A brief disconnect and reconnect between polls must still close it,
 // including across wrap with an unreadable AP client count.
 t=0xffffff00U;clients=-1;p.open_setup();step(0);
 assert(actual==WIFI_MODE_APSTA&&p.requested_);
 wifi::radio.connected=false;step(200);assert(actual==WIFI_MODE_APSTA);
 wifi::radio.connected=true;step(56);
 assert(t==0&&actual==WIFI_MODE_STA&&!p.requested_);
 step(1000);assert(actual==WIFI_MODE_STA);
 // If changing mode fails, revoke the request now, retry the radio later.
 wifi::radio.connected=false;p.open_setup();step(0);step(1000);
 int closes=close_attempts;
 fail_close=true;wifi::radio.connected=true;step(1);
 assert(close_attempts>closes&&actual==WIFI_MODE_APSTA&&!p.requested_);
 fail_close=false;step(1000);assert(actual==WIFI_MODE_STA&&wifi::radio.connected);
 clients=0;
 // First setup: submitting credentials alone is not success. A live
 // connection must close the AP even while its interface is starting.
 wifi::radio={false,false};actual=WIFI_MODE_AP;p.open_setup();step(0);
 wifi::radio.has=true;up=false;step(1000);
 assert(actual==WIFI_MODE_AP&&p.requested_&&!p.ap_ready_);
 wifi::radio.connected=true;step(1);up=true;
 assert(actual==WIFI_MODE_STA&&!p.requested_);
 puts("PASS: immediate AP shutdown on STA success/reconnect, client present, partial startup, retry, no reopen, manual BOOT access");
 // First setup, no credentials, never automatically retry after idle.
 wifi::radio={false,false};t=0xfff80000U;actual=WIFI_MODE_AP;
 p.open_setup();step(0);step(899000);assert(actual==WIFI_MODE_AP);
 step(1000);step(60000);assert(actual==WIFI_MODE_STA);
 // 5 taps before fallback cancels the pending timer. Retry mode errors.
 p.fallback_pending_=true;fail_config=true;p.open_setup();step(0);
 assert(actual==WIFI_MODE_STA&&!p.fallback_pending_);
 fail_config=false;step(1000);step(1000);assert(actual==WIFI_MODE_APSTA);
 fail_close=true;step(900000);assert(actual==WIFI_MODE_APSTA&&!p.requested_);
 fail_close=false;step(1000);assert(actual==WIFI_MODE_STA);
 // Missing AP_START/interface: allow a grace period and retry APSTA.
 p.open_setup();step(0);up=false;
 for(int i=0;i<3;i++) {step(1000);assert(actual==WIFI_MODE_APSTA&&!p.ap_ready_);}
 step(1000);assert(actual==WIFI_MODE_STA);up=true;step(1000);step(1000);
 assert(actual==WIFI_MODE_APSTA&&p.ap_ready_);
 puts("PASS: saved STA priority, one 60s boot fallback, manual APSTA, no-credential AP, 15min idle, client presence, wrap, retry");
}
'''
out=args.emit_cpp
out.parent.mkdir(parents=True,exist_ok=True)
out.write_text(head+method(m,'void MatterComponent::refresh_pairing_state()')+
               method(m,'void MatterComponent::reopen_pairing()')+
               method(w,'bool PairingPortal::pairing_visible_()')+
               method(w,'void PairingPortal::open_setup()')+
               method(w,'void PairingPortal::service_recovery_()')+tests,encoding='utf-8')
print('WROTE:',out)
