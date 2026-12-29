"""Emit actual UART state-machine methods with a fake byte transport and clock.
The simulated indoor unit replies independently of the production codecs.
Run emitted C++ with g++ -std=c++17 -fsanitize=undefined.
"""
from pathlib import Path
import argparse
import importlib.util
root=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('fan_check',Path(__file__).with_name('fan_portal_regression_0623_check.py'))
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
source=(root/'universal_c6_components/appliance_auto/appliance_auto.cpp').read_text(encoding='utf-8')
names=['request_external_control','mhi_loop_','begin_probe_','probe_next_','send_','receive_','complete_','accept_profile_','poll_','loop','control_allowed_','matter_target','matter_mode','x50_telemetry_','send_handshake_beeper_']
names+=['fujitsu_next_', 'fujitsu_complete_', 'ac_uart_next_', 'ac_uart_complete_', 'set_wire_']
names+=['mqtt_control','clear_profile','reidentify']
methods=[base.extract_method(source,n) for n in names]
declarations='\n'.join(m.split('{',1)[0].replace('ApplianceAuto::','')+';' for m in methods)
declarations=declarations.replace("const std::vector<uint8_t>&frame)","const std::vector<uint8_t>&frame={})")
extra=r"""
  enum class Phase {REGISTER,ID1,ID2,BRAND,MODEL,SERVICES,STATUS1,STATUS2,VERIFY_ID,READY};
  Phase phase_{Phase::REGISTER};
  bool spi_started_{},listening_{},resume_probe_{};
  uint32_t listen_since_{};
  uint8_t candidate_{0};
  bool online_{false},mismatch_{false},rebooting_{false},migration_required_{false},s21_ack_{false};
  bool storage_ok{true},profile_saved{false},failed{false};
  StoredProfile saved_profile{};
  bool beeper_armed_{false};uint32_t beeper_due_ms_{0};
  uint32_t sent_ms_{0},next_ms_{0},last_status_ms_{0},last_poll_ms_{0},climate_due_{0};
  std::vector<uint8_t> rx_;
  text_sensor::TextSensor *brand_sensor_{nullptr},*model_sensor_{nullptr};
  esphome::uart::IDFUARTComponent bus,*parent_{&bus};
  std::deque<uint8_t> input;
  std::vector<std::vector<uint8_t>> output;
  std::map<std::string,std::function<void()>> timers;
  bool save_profile_() {profile_saved=storage_ok;if(storage_ok)saved_profile=detected_;return storage_ok;}
  void mark_failed(){failed=true;}
  bool available(){return !input.empty();}
  bool read_byte(uint8_t *b){if(input.empty())return false;*b=input.front();input.pop_front();return true;}
  void write_array(const std::vector<uint8_t>&f){output.push_back(f);}
  void write_byte(uint8_t b){output.push_back({b});}
  template<class F>void set_timeout(const char *name,uint32_t,F f){timers[name]=f;}
  void fire(const std::string &name){auto fn=timers.at(name);timers.erase(name);fn();}
"""
base.STUB=base.STUB.replace('  bool control_allowed_() const { return allowed_; }','')
# A retry can suspend writes without making the last valid sample stale.
# Test the production freshness gate separately from control_allowed_().
header=(root/'universal_c6_components/appliance_auto/appliance_auto.h').read_text(encoding='utf-8')
start=header.index('  bool online() const {')
end=header.index('\n  }',start)+4
base.STUB=base.STUB.replace('  bool online() const { return configured() && allowed_; }',header[start:end])
base.STUB=base.STUB.replace('__DECLARATIONS__',extra+declarations+'\n__DECLARATIONS__')
harness=base.make_harness(root/'universal_c6_components')
harness=harness.split('\n}  // namespace esphome::appliance_auto\nusing namespace',1)[0]
harness=harness.replace('uint32_t millis(){return 100000;}','uint32_t now_ms=100000; uint32_t millis(){return now_ms;}')
fixtures=r"""
#include <cstring>
#include <cstdlib>
#include <fstream>
#include <map>
#include <functional>
#define ESP_LOGW(...) ((void)0)
#define ESP_LOGI(...) ((void)0)
#define ESP_LOGE(...) ((void)0)
using uart_port_t = int;
constexpr int ESP_OK=0, UART_SIGNAL_TXD_INV=1, UART_SIGNAL_RXD_INV=2;
// Deliberately no generic NVS erase or identity API in this harness.
using nvs_handle_t=int;
constexpr int NVS_READWRITE=1, ESP_ERR_NVS_NOT_FOUND=3;
struct FakeProfileStorage {
  int fail_at{},opened{},marked{},erased{},committed{},closed{},silenced{};
  bool absent{};
} nv;
int nvs_open(const char *ns,int mode,nvs_handle_t *h) {
  assert(std::string(ns)=="alefa-auto" && mode==NVS_READWRITE);
  ++nv.opened;*h=12;return nv.fail_at==1?-1:ESP_OK;
}
int nvs_set_u32(nvs_handle_t h,const char *key,uint32_t value) {
  assert(h==12 && std::string(key)=="reset-ok" && value==0x0601a1ef);
  ++nv.marked;return nv.fail_at==2?-1:ESP_OK;
}
int nvs_erase_key(nvs_handle_t h,const char *key) {
  assert(h==12 && std::string(key)=="profile" && nv.marked==1);
  ++nv.erased;return nv.fail_at==3?-1:nv.absent?ESP_ERR_NVS_NOT_FOUND:ESP_OK;
}
int nvs_commit(nvs_handle_t h) {
  assert(h==12 && nv.erased==1);++nv.committed;return nv.fail_at==4?-1:ESP_OK;
}
void nvs_close(nvs_handle_t h){assert(h==12);++nv.closed;}
namespace esphome::appliance_auto::mhi {void silence(){++nv.silenced;queued={};}}
// No GPIO takeover or manual wake stage. Require the AFW01 terminal pinout
// when handing the pins back from the passive MHI detector to UART.
int uart_inverted=0,pin_assignments=0;
int uart_set_pin(int port,int tx,int rx,int rts,int cts){
  assert(port==1&&tx==20&&rx==19&&rts==-1&&cts==-1);
  ++pin_assignments;return ESP_OK;
}
int uart_set_line_inverse(uart_port_t port,int mask){
  if(port!=1)return -1;
  uart_inverted=mask;return ESP_OK;
}
namespace esphome {
struct FakeApp {int reboots=0;void safe_reboot(){++reboots;}} App;
namespace uart {
constexpr int UART_CONFIG_PARITY_NONE=0, UART_CONFIG_PARITY_EVEN=2;
struct IDFUARTComponent {
 int baud{},parity{},bits{},stops{};
 void flush_input(){} void flush(){} void set_flush_timeout(int){}
 void set_baud_rate(int x){baud=x;} void set_parity(int x){parity=x;}
 void set_data_bits(int x){bits=x;} void set_stop_bits(int x){stops=x;}
 int apply_settings_live(){return ESP_OK;} int get_hw_serial_number() const {return 1;}
};
}
}
"""
pos=harness.index('namespace esphome::appliance_auto {',harness.index('namespace matter {'))
harness=harness[:pos]+fixtures+harness[pos:]+'\n'+'\n'.join(methods)+'\n}\n'
harness+=r"""
using namespace esphome;
using namespace esphome::appliance_auto;
#define CHECK(v) do {if(!(v)){std::fprintf(stderr,"FAIL line %d: %s\n",__LINE__,#v);std::abort();}}while(0)
std::vector<uint8_t> cn_settings(uint8_t temp=176) {
  std::vector<uint8_t> p(16,0);p[0]=2;p[3]=1;p[4]=3;p[6]=3;p[7]=7;p[10]=12;p[11]=temp;
  return cn_packet(0x62,p);
}
void feed(ApplianceAuto &h,const std::vector<uint8_t>&f) {
  h.input.insert(h.input.end(),f.begin(),f.end());h.receive_();
}
void query(ApplianceAuto &h) {now_ms=h.next_ms_;h.probe_next_();}
void identify(ApplianceAuto &h) {
  h.begin_probe_(4);query(h);CHECK(h.output.back()==cn_connect());
  feed(h,cn_packet(0x7a,{0,0}));CHECK(h.phase_==ApplianceAuto::Phase::STATUS1);
  CHECK(!h.online()&&!h.control_ready_.load()&&!h.profile_saved);
  query(h);feed(h,cn_settings());CHECK(h.phase_==ApplianceAuto::Phase::STATUS2);
  CHECK(!h.online()&&!h.profile_saved);
  query(h);feed(h,cn_settings(0x80));
}

std::vector<uint8_t> x50_reply(uint8_t cmd,const std::vector<uint8_t>&p={}) {
 auto f=x50_packet(cmd,p);f[4]=6;f.pop_back();uint8_t sum=0;for(auto b:f)sum+=b;f.push_back(uint8_t(255-sum));return f;
}
std::vector<uint8_t> x50_status() {
 std::vector<uint8_t> p(17,0);p[0]=1;p[1]=2;p[6]=0x40;return x50_reply(0xca,p);
}
void x50_identify(ApplianceAuto &h) {
 h.begin_probe_(6);query(h);CHECK(h.output.back()==x50_query(0xaa));
 feed(h,x50_reply(0xaa,{1}));CHECK(h.phase_==ApplianceAuto::Phase::MODEL&&!h.online());
 query(h);CHECK(h.output.back()==x50_query(0xba));now_ms+=701;h.receive_();
 CHECK(h.phase_==ApplianceAuto::Phase::SERVICES);
 query(h);feed(h,x50_reply(0xbb,{}));CHECK(h.phase_==ApplianceAuto::Phase::STATUS1);
 query(h);CHECK(h.output.back()==x50_query(0xca));feed(h,x50_status());
 CHECK(h.phase_==ApplianceAuto::Phase::STATUS2&&!h.online()&&!h.profile_saved);
 query(h);feed(h,x50_status());
}
void x50_workflow() {
 {ApplianceAuto h;h.begin_probe_(6);query(h);feed(h,x50_query(0xaa));CHECK(h.waiting_);
  feed(h,x50_reply(0xbb,{}));CHECK(h.waiting_&&!h.online());
  feed(h,x50_reply(0xaa,{0}));CHECK(h.candidate_==7&&!h.online());
  query(h);now_ms+=701;h.receive_();CHECK(h.candidate_==8&&!h.wire_x50_);}
 ApplianceAuto first;x50_identify(first);CHECK(first.profile_saved&&first.rebooting_);
 CHECK(first.saved_profile.type==Profile::X50_AC);CHECK(!first.online());
 ApplianceAuto h;h.profile_=Profile::X50_AC;h.stored_=first.saved_profile;
 x50_identify(h);CHECK(h.online()&&h.control_ready_.load()&&h.wire_x50_);
 h.poll_();feed(h,x50_status());h.fire("x50_telemetry");CHECK(h.output.back()==x50_query(0xbd));
 std::vector<uint8_t> bd(29,0);bd[0]=0x80;bd[1]=0x0d;bd[8]=0x80;bd[9]=0x0c;
 feed(h,x50_reply(0xbd,bd));CHECK(h.native_climate_.current_temperature==27&&h.native_climate_.target_temperature==25);
 h.fire("x50_telemetry");CHECK(h.output.back()==x50_query(0xbe));
 std::vector<uint8_t> be(9,0);be[4]=2;be[5]=1;feed(h,x50_reply(0xbe,be));
 CHECK(h.native_climate_.swing_mode==CLIMATE_SWING_VERTICAL);
 CHECK(h.portal_control("fan",-1,0));now_ms=h.next_ms_;h.loop();
 CHECK(h.output.back()[1]==0xcb&&h.output.back()[6]==0x80);
 feed(h,x50_reply(0xcb,{}));CHECK(h.online());
 h.request_power(false);now_ms=h.next_ms_;h.loop();CHECK(h.output.back()[1]==0xca&&h.output.back()[5]==2);
 now_ms+=701;h.receive_();CHECK(!h.online()&&!h.control_ready_.load());
 now_ms=h.next_ms_;h.loop();CHECK(h.phase_==ApplianceAuto::Phase::REGISTER&&h.candidate_==6);
 // A queued telemetry timer from a previous handshake never writes into a different probe.
 h.x50_telemetry_(0xbd);h.begin_probe_(0);const size_t before=h.output.size();
 h.fire("x50_telemetry");CHECK(h.output.size()==before);
 ApplianceAuto wrong;wrong.profile_=Profile::TAI_AC;wrong.stored_.type=Profile::TAI_AC;
 x50_identify(wrong);CHECK(wrong.mismatch_&&!wrong.online()&&!wrong.profile_saved);
 std::puts("PASS: actual X50A UART readiness/two status verification, echo/wrong-command/busy rejection, optional model timeout, stored profile, CA->BD->BE reporting, CB Auto, missing ACK/offline, telemetry generation and type mismatch");
}



std::vector<uint8_t> beep_status(Profile profile,uint16_t value=1) {
 std::vector<uint8_t> f{0,0,8,0,0,1};
 if(profile==Profile::TAI_AC)f.insert(f.end(),{1,0,0,2,0,3,3,0,24});
 else f.insert(f.end(),{14,0,3});
 f.insert(f.end(),{beeper_service(profile),uint8_t(value>>8),uint8_t(value)});
 f[0]=f.size()+1;f.push_back(xor_sum(f.data(),f.size()));return f;
}
struct BeepSwitch : AutoServiceSwitch {using AutoServiceSwitch::write_state;};
void beep_ready(ApplianceAuto &h,Profile p,int capability=-1,bool reported=true) {
 h.profile_=p;h.stored_.type=p;h.detected_.type=p;h.phase_=ApplianceAuto::Phase::STATUS2;
 CHECK(tai_state(beep_status(p),p,h.state_));
 const uint8_t id=beeper_service(p);
 if(!reported)h.state_.value_valid[id]=0;
 if(capability>=0) {h.capabilities_.known=true;h.capabilities_.present[id]=capability!=0;h.capabilities_.writable[id]=capability==2;}
 h.accept_profile_();CHECK(h.online()&&h.control_ready_.load());
}
size_t automatic_on_count(const ApplianceAuto &h,Profile p) {
 const auto wanted=tai_request(p==Profile::TAI_AC?1:4,0x80|beeper_service(p),0);
 return std::count(h.output.begin(),h.output.end(),wanted);
}
void beep_ack(ApplianceAuto &h) {auto f=h.request_;feed(h,f);}
void beep_refresh(ApplianceAuto &h,Profile p,uint16_t value) {
 h.purpose_=ApplianceAuto::Purpose::POLL;h.complete_(true,beep_status(p,value));
}
void beeper_workflow_checks() {
 for(auto p:{Profile::TAI_AC,Profile::TAI_DEHUM}) {
  for(int capability:{-1,2}) {
   ApplianceAuto h;beep_ready(h,p,capability);
   const uint32_t start=now_ms;
   now_ms=start+2999;h.loop();CHECK(automatic_on_count(h,p)==0);
   now_ms=start+3000;h.loop();CHECK(automatic_on_count(h,p)==1&&h.waiting_&&!h.beeper_armed_);
   CHECK(h.request_[1]==(p==Profile::TAI_AC?1:4)&&h.request_[2]==(0x80|beeper_service(p))&&h.request_[3]==0&&h.request_[4]==0);
   beep_ack(h);CHECK(!h.waiting_);
   // Real native HA switch accepts manual Off and reports the inverted wire value.
   BeepSwitch entity;entity.set_parent(&h);entity.set_profile(p==Profile::TAI_AC?1:2);entity.set_service(beeper_service(p));entity.apply_profile(p);
   CHECK(!entity.internal);entity.write_state(false);CHECK(h.commands_.size()==1&&h.commands_[0][4]==1);
   now_ms=h.next_ms_;h.loop();CHECK(h.request_[4]==1);beep_ack(h);
   entity.publish_value(1);CHECK(!entity.state);entity.publish_value(0);CHECK(entity.state);
   for(int i=0;i<20;i++){now_ms+=1000;beep_refresh(h,p,1);h.loop();}
   CHECK(automatic_on_count(h,p)==1&&!h.beeper_armed_); // polls cannot re-arm
   CHECK(h.portal_control("service",beeper_service(p),1));CHECK(h.commands_.size()==1&&h.commands_[0][4]==0);
   h.commands_.clear(); // manual On is allowed; timer still stays consumed
   // A new, successful full handshake is eligible for exactly one new On.
   h.begin_probe_(0);h.detected_.type=p;CHECK(tai_state(beep_status(p),p,h.state_));h.accept_profile_();
   now_ms+=3000;h.loop();CHECK(automatic_on_count(h,p)==2);
  }
  for(int capability:{0,1}) { // missing or read-only service
   ApplianceAuto h;beep_ready(h,p,capability);now_ms+=3000;h.loop();
   CHECK(automatic_on_count(h,p)==0);CHECK(!h.portal_control("service",beeper_service(p),1));
   h.request_service(beeper_service(p),0);CHECK(h.commands_.empty());
  }
  {ApplianceAuto h;beep_ready(h,p,-1,false);now_ms+=3000;h.loop();CHECK(automatic_on_count(h,p)==0);
   h.state_.value_valid[beeper_service(p)]=1;h.state_.values[beeper_service(p)]=2;
   h.loop();CHECK(automatic_on_count(h,p)==0);
   h.state_.values[beeper_service(p)]=1;h.loop();CHECK(automatic_on_count(h,p)==1);}
  {ApplianceAuto h;beep_ready(h,p,2,false);now_ms+=3000;h.loop();CHECK(automatic_on_count(h,p)==1);}
  {ApplianceAuto h;beep_ready(h,p);h.waiting_=true;h.sent_ms_=now_ms+2800;
   now_ms+=3000;h.loop();CHECK(automatic_on_count(h,p)==0);h.waiting_=false;h.loop();CHECK(automatic_on_count(h,p)==1);}
  {ApplianceAuto h;beep_ready(h,p);h.begin_probe_(0);now_ms+=3000;
   CHECK(!h.beeper_armed_&&!h.send_handshake_beeper_()&&automatic_on_count(h,p)==0);}
  {ApplianceAuto h;now_ms=UINT32_MAX-1000;beep_ready(h,p);now_ms+=2999;CHECK(!h.send_handshake_beeper_());
   now_ms+=1;CHECK(h.send_handshake_beeper_()&&automatic_on_count(h,p)==1);}
  {ApplianceAuto h;beep_ready(h,p);now_ms+=3000;CHECK(h.send_handshake_beeper_());
   h.complete_(false);CHECK(!h.online());CHECK(!h.send_handshake_beeper_()&&automatic_on_count(h,p)==1);}
 }
 for(auto p:{Profile::S21_AC,Profile::CN105_AC,Profile::X50_AC}) {
  ApplianceAuto h;h.profile_=p;h.stored_.type=p;h.detected_.type=p;h.accept_profile_();
  now_ms+=3000;CHECK(!h.beeper_armed_&&!h.send_handshake_beeper_()&&h.output.empty());
 }
 std::puts("PASS: actual one-shot beeper: both TaiSEIA profiles, 2999/3000 ms boundary, support/permissions, raw On=0, HA and web manual control, repeated polls, fresh re-handshake, disconnect, busy UART, failed ACK, unknown/invalid/late capabilities, unsupported protocols and millis rollover");
}


int main() {
  {
    using namespace esphome::appliance_auto::mhi;
    ApplianceAuto cold;cold.spi_started_=cold.listening_=true;cold.listen_since_=now_ms;
    cold.loop();CHECK(cold.output.empty()&&!cold.profile_saved);
    clock_present=true;now_ms+=1500;cold.loop();CHECK(cold.listening_&&!cold.profile_saved);
    Sample s{};s.at=now_ms;s.bytes=20;s.power=true;s.mode=3;s.target=48;s.room=161;s.speed=3;
    injected=s;cold.loop();CHECK(cold.profile_saved&&cold.rebooting_&&!cold.online());
    CHECK(cold.saved_profile.type==Profile::MHI_AC);
    ApplianceAuto h;h.profile_=Profile::MHI_AC;h.stored_=cold.saved_profile;h.spi_started_=h.listening_=true;
    injected=s;h.loop();CHECK(h.online()&&!h.beeper_armed_&&h.native_climate_.current_temperature==25);
    CHECK(h.request_external_control(-1,4,22,3)&&queued.mode==4&&queued.target==22&&queued.fan==3&&queued.power==-1);
    queued={};
    CHECK(h.snapshot_json_.find("MHI CNS SPI")!=std::string::npos);
    CHECK(!h.portal_control("horizontal",-1,1));CHECK(h.portal_control("vertical",-1,1)&&queued.vertical==1);
    CHECK(h.portal_control("fan",-1,0)&&queued.fan==0&&queued.power==-1);
    CHECK(h.portal_control("mode",-1,8)&&queued.power==1&&queued.mode==8);
    CHECK(h.portal_control("target",-1,16)&&queued.target==16);
    CHECK(!h.portal_control("target",-1,31));
    s.bytes=33;s.at=++now_ms;injected=s;h.loop();
    CHECK(h.long_mhi()&&h.portal_control("horizontal",-1,1)&&queued.horizontal==1);
    h.request_power(false);CHECK(queued.power==0&&queued.fan==-1&&queued.horizontal==-1);
    queued={};h.matter_fan_mode(5);CHECK(queued.fan==0&&queued.power==-1);
    h.matter_vertical_swing(2);CHECK(queued.vertical==1&&h.output.empty());
    now_ms+=601;h.loop();CHECK(!h.online()&&!h.portal_control("power",-1,1));
    s.at=++now_ms;injected=s;h.loop();CHECK(h.online());
    ApplianceAuto wrong;wrong.spi_started_=true;wrong.profile_=Profile::CN105_AC;
    injected=s;wrong.loop();CHECK(wrong.mismatch_&&!wrong.online()&&!wrong.profile_saved);
    clock_present=false;ApplianceAuto legacy;legacy.listening_=legacy.spi_started_=true;
    legacy.listen_since_=now_ms;now_ms+=1250;legacy.loop();CHECK(!legacy.listening_);
    now_ms+=310;legacy.loop();CHECK(!legacy.output.empty());
    std::puts("PASS MHI detection, UART fallback, mismatch, portal, Mijia, Matter, offline, reconnect");
  }
 for(int entry:{0,1,2,3})for(int level:{1,2,3}){
    ApplianceAuto h;beep_ready(h,Profile::TAI_AC);
    h.native_matter_.started=true;h.beeper_armed_=false;
    h.state_.speed=0;h.state_.values[2]=0;h.publish_state_(h.state_);
    CHECK(h.state_.power && h.commands_.empty() && h.output.empty());
    if(entry==0)h.matter_fan_percent(level*100/3);
    if(entry==1)h.matter_fan_speed(level);
    if(entry==2)h.matter_fan_mode(level);
    if(entry==3)h.OnFanDriveStateChanged({static_cast<FC::FanModeEnum>(level),chip::app::DataModel::MakeNullable<uint8_t>(level)});
    // The simulated handshake does not issue a probe. Keep its clock monotonic.
    h.next_ms_=now_ms;h.loop();
    CHECK(h.waiting_ && h.output.size()==1 && h.output[0]==tai_request(1,0x82,level+1));
    CHECK(h.commands_.size()==1 && h.commands_.front()==tai_request(1,0x80,1));
    CHECK(h.state_.speed==0 && h.state_.power && h.state_.target==24);
 }
 puts("PASS: Auto -> manual via Matter percent, speed, mode and delegate sends TaiSEIA fan, no off, waits for readback");
 beeper_workflow_checks();
 x50_workflow();
  {
    ApplianceAuto h;h.begin_probe_(4);query(h);
    feed(h,cn_connect());CHECK(h.waiting_&&!h.profile_saved); // echo
    auto bad=cn_packet(0x7a,{0,0});bad.back()^=1;feed(h,bad);CHECK(h.waiting_);
    feed(h,cn_packet(0x7a,{0,0}));CHECK(!h.waiting_&&h.phase_==ApplianceAuto::Phase::STATUS1);
    query(h);feed(h,cn_query(2));CHECK(h.waiting_); // query echo
    std::vector<uint8_t> unrelated(16,0);unrelated[0]=3;
    feed(h,cn_packet(0x62,unrelated));CHECK(h.waiting_&&!h.online());
    feed(h,cn_settings());CHECK(h.phase_==ApplianceAuto::Phase::STATUS2&&!h.online());
    query(h);feed(h,cn_settings());CHECK(h.profile_saved&&h.rebooting_&&!h.online());
    CHECK(h.saved_profile.type==Profile::CN105_AC);h.fire("profile_restart");CHECK(App.reboots==1);
  }
  {
    ApplianceAuto h;identify(h);CHECK(h.state_.cn_temp_b&&h.state_.target==24);
    ApplianceAuto rebooted;rebooted.profile_=Profile::CN105_AC;rebooted.stored_=h.saved_profile;
    identify(rebooted);CHECK(rebooted.online()&&rebooted.control_ready_.load());
    CHECK(rebooted.phase_==ApplianceAuto::Phase::READY&&!rebooted.profile_saved);
    rebooted.request_climate(-1,25,0);CHECK(rebooted.commands_.size()==1);
    now_ms=rebooted.next_ms_;rebooted.loop();
    CHECK(rebooted.waiting_&&cn_valid(rebooted.output.back(),0x41));
    CHECK(rebooted.output.back()[6]==12&&rebooted.output.back()[19]==178);
    feed(rebooted,cn_packet(0x61,{}));CHECK(!rebooted.waiting_);
    now_ms=rebooted.next_ms_;rebooted.loop();CHECK(rebooted.output.back()==cn_query(2));
    auto settings=cn_settings(178);feed(rebooted,settings);CHECK(rebooted.state_.target==25);
    rebooted.fire("temperature");CHECK(rebooted.output.back()==cn_query(3));
    std::vector<uint8_t> temp(16,0);temp[0]=3;temp[6]=180;
    feed(rebooted,cn_packet(0x62,temp));CHECK(rebooted.native_climate_.current_temperature==26);
    // Heating setpoint edited while OFF must not silently use the cooling value.
    rebooted.state_.mode=Mode::OFF;rebooted.native_matter_.started=true;
    rebooted.heat_target_=24;rebooted.cool_target_=22;
    rebooted.matter_target(true,2700);now_ms=std::max(now_ms+81,rebooted.next_ms_);rebooted.loop();
    CHECK(rebooted.output.back()[19]==182 && rebooted.output.back()[6]==4);
    feed(rebooted,cn_packet(0x61,{}));
    // Missing ACK immediately gates new controls, then restarts identification.
    rebooted.request_power(false);now_ms=rebooted.next_ms_;rebooted.loop();
    CHECK(rebooted.waiting_);now_ms+=2001;rebooted.receive_();
    CHECK(!rebooted.online()&&!rebooted.control_ready_.load());
    CHECK(!rebooted.portal_control("power",-1,1));
    now_ms=rebooted.next_ms_;rebooted.loop();CHECK(rebooted.phase_==ApplianceAuto::Phase::REGISTER);
  }
  {
    ApplianceAuto mismatch;mismatch.profile_=Profile::TAI_AC;mismatch.stored_.type=Profile::TAI_AC;
    identify(mismatch);CHECK(mismatch.mismatch_&&!mismatch.online()&&!mismatch.profile_saved);
    ApplianceAuto storage;storage.storage_ok=false;identify(storage);
    CHECK(!storage.profile_saved&&!storage.rebooting_&&!storage.online());
  }
  {
    // Failed probes advance through both polarities to the Fujitsu inverted UART.
    ApplianceAuto h;h.begin_probe_(4);query(h);now_ms+=2001;h.receive_();CHECK(h.candidate_==5);
    query(h);now_ms+=2001;h.receive_();CHECK(h.candidate_==6&&h.wire_x50_&&!h.wire_cn105_&&!h.wire_s21_);
    query(h);now_ms+=701;h.receive_();CHECK(h.candidate_==7);
    query(h);now_ms+=701;h.receive_();CHECK(h.candidate_==8);
    for(int i=0;i<4;++i){query(h);now_ms+=1101;h.receive_();}
    CHECK(h.candidate_==ac_uart::FUJITSU);
    // A previously commissioned non-Fujitsu unit skips the Fujitsu UART probe.
    h.profile_=Profile::TAI_AC;h.stored_.type=Profile::TAI_AC;
    h.begin_probe_(7);query(h);now_ms+=701;h.receive_();CHECK(h.candidate_==ac_uart::GREE);
    for(int i=0;i<4;++i){query(h);now_ms+=1101;h.receive_();}CHECK(h.candidate_==0);
    for(int i=0;i<2;i++){query(h);now_ms+=701;h.receive_();}
    CHECK(h.candidate_==1);
    CHECK(!h.online()&&!h.profile_saved);
  }
  std::puts("PASS: actual UART methods reject echoes/corruption/unrelated replies, require handshake+two status frames, preserve target encoding, reboot once, reject profile mismatch/storage failure, gate on missing ACK and scan candidates");
  fujitsu_workflow();
  gm_workflow();
  legacy_id_tests();
  cross_protocol_tests();
}
"""
spec=importlib.util.spec_from_file_location('fujitsu_integration',Path(__file__).with_name('fujitsu_integration.py'))
fu=importlib.util.module_from_spec(spec);spec.loader.exec_module(fu)
harness=harness.replace('\nint main() {','\n'+fu.TESTS+'\nint main() {',1)
spec=importlib.util.spec_from_file_location('gm_integration',Path(__file__).with_name('gree_midea_integration.py'))
gm=importlib.util.module_from_spec(spec);spec.loader.exec_module(gm)
harness=harness.replace('\nint main() {','\n'+gm.TESTS+'\nint main() {',1)
from legacy_identification import TESTS as legacy_tests
harness=harness.replace('\nint main() {','\n'+legacy_tests+'\nint main() {',1)
from cross_protocol import TESTS as matrix_tests
harness=harness.replace('\nint main() {','\n'+matrix_tests+'\nint main() {',1)
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--emit-cpp',type=Path,default=root/'pairing-qa/uart-workflow-0623.cpp')
out=parser.parse_args().emit_cpp
out.parent.mkdir(parents=True,exist_ok=True)
out.write_text(harness,encoding='utf-8')
print('WROTE:',out)
