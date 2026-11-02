"""Emit actual UART state-machine methods with a fake byte transport and clock.
No appliance protocol or state transition is reimplemented by the fixture.
Run emitted C++ with g++ -std=c++17 -fsanitize=undefined.
"""
from pathlib import Path
import importlib.util
root=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('fan_check',Path(__file__).with_name('fan_portal_regression_0623_check.py'))
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
source=(root/'universal_c6_components/appliance_auto/appliance_auto.cpp').read_text(encoding='utf-8')
names=['begin_probe_','probe_next_','send_','receive_','complete_','accept_profile_','poll_','loop','control_allowed_','matter_target','matter_mode','x50_telemetry_','send_handshake_beeper_']
methods=[base.extract_method(source,n) for n in names]
declarations='\n'.join(m.split('{',1)[0].replace('ApplianceAuto::','')+';' for m in methods)
declarations=declarations.replace("const std::vector<uint8_t>&frame)","const std::vector<uint8_t>&frame={})")
extra=r"""
  enum class Phase {REGISTER,ID1,ID2,BRAND,MODEL,SERVICES,STATUS1,STATUS2,READY};
  Phase phase_{Phase::REGISTER};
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
  bool set_wire_(bool s21,bool) {wire_s21_=s21;input.clear();return true;}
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
base.STUB=base.STUB.replace('  bool online() const { return configured() && allowed_; }',
    '  bool online() const { return control_allowed_(); }')
base.STUB=base.STUB.replace('__DECLARATIONS__',extra+declarations+'\n__DECLARATIONS__')
harness=base.make_harness(root/'universal_c6_components')
harness=harness.split('\n}  // namespace esphome::appliance_auto\nusing namespace',1)[0]
harness=harness.replace('uint32_t millis(){return 100000;}','uint32_t now_ms=100000; uint32_t millis(){return now_ms;}')
fixtures=r"""
#include <cstring>
#include <map>
#include <functional>
#define ESP_LOGW(...) ((void)0)
#define ESP_LOGI(...) ((void)0)
namespace esphome {
struct FakeApp {int reboots=0;void safe_reboot(){++reboots;}} App;
namespace uart {struct IDFUARTComponent {void flush_input(){}};}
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
  query(h);now_ms+=701;h.receive_();CHECK(h.candidate_==0);}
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
    // Failed probes scan both polarities and all three protocols without writes.
    ApplianceAuto h;h.begin_probe_(4);query(h);now_ms+=2001;h.receive_();CHECK(h.candidate_==5);
    query(h);now_ms+=2001;h.receive_();CHECK(h.candidate_==6&&h.wire_x50_&&!h.wire_cn105_&&!h.wire_s21_);
    query(h);now_ms+=701;h.receive_();CHECK(h.candidate_==7);
    query(h);now_ms+=701;h.receive_();CHECK(h.candidate_==0);
    for(int i=0;i<2;i++){query(h);now_ms+=701;h.receive_();}
    CHECK(h.candidate_==1);
    CHECK(!h.online()&&!h.profile_saved);
  }
  std::puts("PASS: actual UART methods reject echoes/corruption/unrelated replies, require handshake+two status frames, preserve target encoding, reboot once, reject profile mismatch/storage failure, gate on missing ACK and scan candidates");
}
"""
out=root/'pairing-qa/uart-workflow-0623.cpp'
out.write_text(harness,encoding='utf-8')
print('WROTE:',out)
