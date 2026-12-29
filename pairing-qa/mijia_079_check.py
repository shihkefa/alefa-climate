"""Exercise the real bridge codec, serial loop and appliance command methods.

SDK/UART/time are replaced; controller/bridge method bodies are extracted from
the delivered source. No serial hardware or live appliance is opened.
"""
from pathlib import Path
import importlib.util
import re

ROOT = Path(__file__).resolve().parents[1]
COMPONENTS = ROOT / "universal_c6_components"
QA = ROOT / "pairing-qa"

def load(name):
    spec = importlib.util.spec_from_file_location(name, QA / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def make_harness():
    base = load("fan_portal_regression_0623_check")
    text = base.make_harness(COMPONENTS)
    text = text[:text.index(base.TESTS)]
    text = text.replace("class Component {};", """
namespace setup_priority { constexpr float DATA=600; }
class Component { public:
 virtual ~Component()=default; virtual void setup(){}; virtual void loop(){};
 virtual void dump_config(){}; virtual float get_setup_priority()const{return 0;}
 virtual float get_loop_priority()const{return 0;}
};""")
    text = text.replace("uint32_t millis(){return 100000;}", "uint32_t mock_now=100000; uint32_t millis(){return mock_now;}")
    auto = (COMPONENTS / "appliance_auto/appliance_auto.cpp").read_text(encoding="utf-8")
    methods = [base.extract_method(auto, name) for name in ("read_bridge_state", "request_external_control")]
    declarations = "\n".join(m.split("{", 1)[0].replace("ApplianceAuto::", "").strip()+";" for m in methods)
    text = text.replace("  bool configured() const", declarations + "\n  bool configured() const", 1)
    text += "\n" + "\n".join(methods) + "\n} // namespace esphome::appliance_auto\n"
    for name in ("protocol.h", "mijia_display.h", "mijia_bridge.h"):
        header = (COMPONENTS / "mijia_bridge" / name).read_text(encoding="utf-8")
        text += "\n" + re.sub(r'^#(?:include|pragma).*$', '', header, flags=re.M)
        if name == "protocol.h": text += UART_STUB
    text += "\n" + re.sub(r'^#include.*$', '', (COMPONENTS / "mijia_bridge/mijia_bridge.cpp").read_text(encoding="utf-8"), flags=re.M)
    return text + TESTS

UART_STUB = r'''
using nvs_handle_t=int;
constexpr int NVS_READONLY=1,NVS_READWRITE=2,ESP_OK=0;
static int stored_rh=-1,pending_rh=-1,writes=0,commit_error=0;
inline int nvs_open(const char*,int mode,nvs_handle_t *h){*h=1;return mode==NVS_READONLY&&stored_rh==-1 ? -1:0;}
inline int nvs_get_u8(nvs_handle_t,const char*,uint8_t *v){*v=stored_rh;return 0;}
inline int nvs_set_u8(nvs_handle_t,const char*,uint8_t v){pending_rh=v;++writes;return 0;}
inline int nvs_commit(nvs_handle_t){if(commit_error)return -1;stored_rh=pending_rh;return 0;}
inline void nvs_close(nvs_handle_t){}
#ifndef ESP_LOGD
#define ESP_LOGI(...) do{}while(0)
#define ESP_LOGD(...) do{}while(0)
#endif
#define ESP_LOGW(...) do{}while(0)
#define ESP_LOGCONFIG(...) do{}while(0)
namespace esphome::uart {
enum UARTParityOptions {UART_CONFIG_PARITY_NONE};
enum class UARTFlushResult {UART_FLUSH_RESULT_SUCCESS, UART_FLUSH_RESULT_TIMEOUT, UART_FLUSH_RESULT_FAILED};
class UARTDevice {
 public:
  std::deque<uint8_t> input;
  std::vector<std::vector<uint8_t>> output;
  size_t available()const{return input.size();}
  bool read_byte(uint8_t *p){if(input.empty())return false;*p=input.front();input.pop_front();return true;}
  void write_array(const uint8_t *p,size_t n){output.emplace_back(p,p+n);}
  UARTFlushResult flush_result{UARTFlushResult::UART_FLUSH_RESULT_SUCCESS};
  UARTFlushResult flush(){return flush_result;}
  void check_uart_settings(int,int,UARTParityOptions,int){}
};
}
'''

TESTS = r'''
using namespace esphome::appliance_auto;
using namespace esphome::mijia_bridge;
#define VERIFY(c) do {if(!(c)){std::fprintf(stderr,"FAIL %d: %s\n",__LINE__,#c);std::abort();}}while(0)
class TestBridge:public MijiaBridge {public:
 using MijiaBridge::waiting_; using MijiaBridge::sent_at_; using MijiaBridge::next_poll_;
 using MijiaBridge::network_state_; using MijiaBridge::parser_;
 void inject(std::vector<uint8_t> f,uint32_t elapsed){esphome::mock_now=sent_at_+elapsed;input.insert(input.end(),f.begin(),f.end());loop();}
};
std::vector<uint8_t> reply(std::initializer_list<uint8_t> body) {
 std::vector<uint8_t> f(body);f.push_back(add8(f.data(),f.size()));return f;
}
void online_ac(ApplianceAuto &h) {
 h.profile_=Profile::TAI_AC;h.state_.power=true;h.state_.mode=Mode::COOL;
 h.state_.target=24;h.state_.temperature=26;h.state_.speed=3;
 h.state_.value_valid[1]=1;h.state_.values[1]=0;
 h.native_matter_.started=true;
}
void poll(TestBridge &b,uint32_t at) {esphome::mock_now=at;b.next_poll_=at;b.loop();VERIFY(b.waiting_);}
int main(){
 std::setvbuf(stdout,nullptr,_IONBF,0);
 const std::vector<std::vector<uint8_t>> examples{
  {1,1,0x14,8,4,0x20,0,0x15,1,0x58},
  {1,255,255,255,255,255,0xfc},{1,0,255,255,255,255,0xfd},
  {1,1,0x16,255,255,255,0x15},{1,1,0x16,1,255,255,0x17},
  {1,1,0x16,1,1,255,0x19},{1,255,0x13,255,255,255,0x10},
  {1,255,255,2,255,255,255},{255,0xee,0x18,3,0x1a,1,0,0x23}};
 for(const auto &f:examples)VERIFY(add8(f.data(),f.size()-1)==f.back());
 VERIFY(pairing_frame(255)[7]==0x23&&pairing_frame(1)[7]==0x25);
 for(int i=16;i<=32;++i)VERIFY(decode_target(encode_target(i))==i);
 for(int i=32;i<=64;++i)VERIFY(decode_target(encode_target(i/2.0f))==i/2.0f);
 VERIFY(encode_target(NAN)==255&&encode_target(15)==255&&encode_target(24.25f)==255);
 VERIFY(decode_target(47)==18.5f&&std::isnan(decode_target(41)));
 VERIFY(decode_mode(1)==int(Mode::COOL)&&decode_mode(8)==int(Mode::HEAT));
 VERIFY(decode_fan(0)==0&&decode_fan(1)==1&&decode_fan(3)==2&&decode_fan(5)==3);
 VERIFY(decode_fan(2)==1&&decode_fan(4)==3&&decode_fan(101)==-1);
 puts("PASS: all nine document checksums; pairing; integer/half-degree and enum codecs");

 ReplyParser parser;Reply parsed;
 auto feed=[&](const std::vector<uint8_t>&f){bool got=false;for(auto b:f)got=parser.feed(b,parsed,123)||got;return got;};
 auto set=reply({1,1,22,8,5,255});
 VERIFY(feed(set)&&parsed.first_at==123&&parsed.settings());
 Control c;VERIFY(decode_control(parsed,false,c));
 VERIFY(c.power==1&&c.mode==int(Mode::HEAT)&&c.target==22&&c.fan==3);
 VERIFY(decode_control(parsed,true,c)&&c.power==1&&c.mode==-1&&std::isnan(c.target)&&c.fan==-1);
 VERIFY(feed(reply({1,255,255,255,255,255}))&&decode_control(parsed,false,c)&&c.empty());
 VERIFY(feed(reply({1,0,0,10,200,31}))&&decode_control(parsed,false,c)&&c.power==0&&c.mode==-1);
 VERIFY(feed(reply({1,255,31,255,255,255}))&&!decode_control(parsed,false,c));
 for(size_t i=0;i<set.size();++i){auto bad=set;bad[i]^=0x40;parser.reset();VERIFY(!feed(bad));}
 parser.reset();VERIFY(!feed(reply({2,1,22,8,5,255})));
 parser.reset();VERIFY(feed(reply({1,0xa0,4,255,255,255,255}))&&parsed.extended());
 parser.reset();VERIFY(feed(reply({1,0xaa,1,4}))&&parsed.network());
 uint32_t rng=42;
 for(int i=0;i<100000;++i){rng=rng*1664525+1013904223;parser.feed(rng>>24,parsed);VERIFY(parser.buffered()<=8);}
 parser.reset();VERIFY(feed(set));
 puts("PASS: FF/no-op, dehumidifier power-only, invalid settings, corruption/address checks, bounded noise parser");

 for(Profile p:{Profile::GREE_AC,Profile::MIDEA_AC}){
   ApplianceAuto ac;online_ac(ac);ac.profile_=ac.stored_.type=p;
   ac.state_.power=false;ac.state_.mode=Mode::OFF;ac.state_.ac_mode=Mode::HEAT;
   TestBridge bridge;bridge.set_appliance(&ac);bridge.setup();poll(bridge,88000);
   auto frame=bridge.output.back();
   VERIFY(frame[1]==0&&frame[2]==24&&frame[3]==8&&frame[4]==3&&frame[5]==26);
   bridge.inject(reply({1,255,22,1,0,255}),10);
   auto changes=ac.ac_bus_.pending;
   VERIFY(changes.power==-1&&changes.target==22&&changes.mode==int(Mode::COOL)&&changes.fan==0);
   VERIFY(!ac.state_.power&&ac.state_.ac_mode==Mode::HEAT&&ac.state_.target==24);
   poll(bridge,89000);bridge.inject(set,10);
   changes=ac.ac_bus_.pending;
   VERIFY(changes.power==1&&changes.mode==int(Mode::HEAT)&&changes.fan==3&&changes.target==22);
   poll(bridge,90000);bridge.inject(reply({1,0,255,255,255,255}),10);
   changes=ac.ac_bus_.pending;
   VERIFY(changes.power==0&&changes.mode==-1&&changes.fan==-1&&std::isnan(changes.target));
 }
 puts("PASS Gree/Midea: actual Mijia UART standby mode, control merging, Auto, power override");
 ApplianceAuto h;online_ac(h);TestBridge b;b.set_appliance(&h);b.setup();poll(b,100000);
 VERIFY(b.output.back().size()==10&&b.output.back()[1]==1&&b.output.back()[2]==24&&b.output.back()[3]==1);
 VERIFY(b.output.back()[4]==3&&b.output.back()[5]==26&&b.output.back()[6]==255&&b.output.back()[7]==255&&b.output.back()[8]==255);
 b.inject(set,10);VERIFY(b.waiting_&&h.commands_.size()==4);
 VERIFY(h.state_.target==24&&h.state_.mode==Mode::COOL); // no optimistic state
 VERIFY(h.commands_[0]==tai_request(1,0x81,4)&&h.commands_[1]==tai_request(1,0x83,22));
 VERIFY(h.commands_[2]==tai_request(1,0x82,4)&&h.commands_[3]==tai_request(1,0x80,1));
 h.commands_.clear();auto actual=h.state_;actual.target=22;actual.mode=Mode::HEAT;actual.speed=4;
 h.publish_state_(actual);VERIFY(h.native_climate_.target_temperature==22&&h.native_climate_.mode==esphome::climate::CLIMATE_MODE_HEAT);
 VERIFY(!esphome::matter::updates.empty());poll(b,101000);VERIFY(b.output.back()[2]==22&&b.output.back()[3]==8&&b.output.back()[4]==5);
 // Same real state publisher handles physical-panel and ESPHome/Matter changes.
 h.commands_.clear();VERIFY(h.portal_control("target",-1,25));VERIFY(h.state_.target==22);
 h.commands_.clear();actual.target=25;h.publish_state_(actual);poll(b,102000);VERIFY(b.output.back()[2]==25);
 puts("PASS: module -> actual command queue -> appliance readback -> ESPHome/Matter -> module; no feedback/optimistic state");

 h.commands_.clear();h.state_.power=false;h.state_.mode=Mode::OFF;
 VERIFY(h.request_external_control(-1,int(Mode::HEAT),NAN,0));
 VERIFY(h.commands_.size()==2&&h.commands_[0][2]==0x81&&h.commands_[1]==tai_request(1,0x82,0));
 h.pending_mode_=int(Mode::COOL);h.pending_fan_.store(3);h.target_dirty_=true;
 VERIFY(h.request_external_control(0,-1,NAN,-1));VERIFY(h.commands_.size()==1&&h.commands_[0]==tai_request(1,0x80,0));
 VERIFY(h.pending_mode_==-1&&h.pending_fan_.load()==-1&&!h.target_dirty_);
 h.commands_.clear();h.profile_=Profile::S21_AC;h.wire_s21_=true;h.state_.s21_raw={'0','3',76,'5'};
 VERIFY(h.request_external_control(-1,int(Mode::HEAT),23,0));VERIFY(h.commands_.size()==1&&h.commands_[0][3]=='0'&&h.commands_[0][4]=='4'&&h.commands_[0][6]=='A');
 h.commands_.clear();h.profile_=Profile::CN105_AC;h.wire_s21_=false;h.wire_cn105_=true;
 VERIFY(h.request_external_control(-1,int(Mode::HEAT),23,0));VERIFY(h.commands_.size()==1&&(h.commands_[0][6]&1)==0);
 h.commands_.clear();h.state_.cn_temp_b=true;
 VERIFY(h.request_external_control(-1,-1,22.5f,-1));VERIFY(h.commands_.size()==1&&h.commands_[0][19]==173&&cn_sum(h.commands_[0])==0);
 h.commands_.clear();h.profile_=Profile::X50_AC;h.wire_cn105_=false;h.wire_x50_=true;
 VERIFY(h.request_external_control(-1,int(Mode::HEAT),23,0));VERIFY(!h.commands_.empty()&&h.commands_[0][5]==0);
 State snapshot;h.allowed_=false;VERIFY(!h.read_bridge_state(snapshot));h.allowed_=true;h.temperature_ms_=0;
 VERIFY(h.read_bridge_state(snapshot)&&std::isnan(snapshot.temperature));
 h.commands_.clear();h.profile_=Profile::TAI_AC;h.capabilities_.known=true;
 VERIFY(!h.request_external_control(1,-1,NAN,-1)&&h.commands_.empty());h.capabilities_.known=false;
 puts("PASS: masked power preservation across TaiSEIA/S21/CN105/X50; fan Auto; Off dominance; stale/offline state gating");

 ApplianceAuto dh;dh.profile_=Profile::TAI_DEHUM;dh.state_.power=false;TestBridge db;db.set_appliance(&dh);db.setup();poll(db,200000);
 VERIFY(db.output.back()[1]==0);for(int i=2;i<=8;++i)VERIFY(db.output.back()[i]==(i==3?2:255));
 db.inject(reply({1,1,22,8,5,0x95}),10);VERIFY(dh.commands_.size()==1&&dh.commands_[0]==tai_request(4,0x80,1));
 dh.commands_.clear();dh.state_.power=true;poll(db,201000);
 VERIFY(db.output.back()[1]==1 && db.output.back()[3]==2 && db.output.back()[9]==add8(db.output.back().data(),9));
 db.inject(reply({1,255,22,8,5,0x95}),10);VERIFY(dh.commands_.empty());
 poll(db,202000);VERIFY(db.output.back()[3]==2);
 db.inject(reply({1,0xa0,4,1,1,1,1}),10);VERIFY(dh.commands_.empty());
  uint32_t at=202000;
 for(uint8_t mode:{1,8,4,5,2}){
   for(bool seven:{false,true}){
    for(bool power:{false,true}){
     dh.state_.power=power;poll(db,at+=1000);
     auto cmd=seven?reply({1,255,25,mode,3,255}):reply({1,255,25,mode,3});
     db.inject(cmd,55);db.inject({},65);VERIFY(dh.commands_.empty());
     poll(db,at+=1000);auto &f=db.output.back();
     VERIFY(f[1]==power&&f[3]==2&&f[2]==255&&f[4]==255&&f[9]==add8(f.data(),9));
    }
   }
 }
 puts("PASS: 20 mode overrides COOL/HEAT/FAN/AUTO/DRY x 6/7-byte x OFF/ON, no commands, next status DRY");
 for(int rh:{0,1,45,65,85,100,101,255,65535,65}){
   std::vector<uint8_t> raw{16,0,8,0,0,1,14,0,2,3,0,50,7,uint8_t(rh>>8),uint8_t(rh),0};
   raw.back()=esphome::appliance_auto::xor_sum(raw.data(),15);
   VERIFY(esphome::appliance_auto::tai_state(raw,Profile::TAI_DEHUM,dh.state_));
   for(bool power:{false,true}){
     dh.state_.power=power;poll(db,at+=1000);auto &f=db.output.back();
     VERIFY(f[1]==power&&f[2]==255&&f[3]==2&&f[5]==(rh<=100?rh:255)&&f[9]==add8(f.data(),9));
   }
 }
 puts("PASS: TaiSEIA service 7 measured RH -> Mijia ambient (not service 3), 0..100, invalid/missing, power on/off");
 dh.allowed_=false;poll(db,at+=1000);for(int i=1;i<=8;++i)VERIFY(db.output.back()[i]==(i==3?2:255));
 db.inject(reply({1,1,255,255,255,255}),10);VERIFY(dh.commands_.empty());
 auto disabled=status_frame(1,Profile::TAI_DEHUM,&dh.state_,false);
 VERIFY(disabled[3]==255 && disabled[1]==255 && status_frame(1,Profile::UNKNOWN,nullptr,true)[3]==255);
 VERIFY(db.output.back()[9]==add8(db.output.back().data(),9));
 puts("PASS: legacy opt-in power-only DH profile remains compatible");

 // Current AFW01 YAML: use real six-byte 12G changes, split as on the USB
 // trace. Never let the AC panel set a DH temperature or operating mode.
 dh.allowed_=true;dh.stored_.type=dh.profile_=Profile::TAI_DEHUM;
 db.set_dehumidifier_power_only(false);db.set_dehumidifier_fan_control(true);
 dh.capabilities_.known=true;
 for(int id:{0,8,14})dh.capabilities_.present[id]=dh.capabilities_.writable[id]=1;
 dh.state_.value_valid[8]=true;dh.state_.values[8]=0;
 dh.state_.power=true;dh.state_.value_valid[14]=true;dh.state_.values[14]=2;dh.state_.speed=2;
 VERIFY(humidity_display.enabled() && writes==0);
 poll(db,at+=1000);auto before_rh=db.output.back();VERIFY(before_rh[5]==65);
 VERIFY(humidity_display.save(false)&&humidity_display.save(false)&&writes==1);
 HumidityDisplay rebooted;rebooted.load();VERIFY(!rebooted.enabled());
 poll(db,at+=1000);auto after_rh=db.output.back();
 VERIFY(after_rh[5]==25 && after_rh[9]==add8(after_rh.data(),9));
 for(size_t i=0;i<9;i++)if(i!=5)VERIFY(before_rh[i]==after_rh[i]);
 VERIFY(dh.state_.values[7]==65&&dh.commands_.empty());
 for(bool powered:{false,true})for(int rh:{0,25,65,100,101,65535}){
   auto ss=dh.state_;ss.power=powered;ss.values[7]=rh;ss.value_valid[7]=rh!=65535;
   auto fixed=status_frame(1,Profile::TAI_DEHUM,&ss,false,true,false);
   auto live=status_frame(1,Profile::TAI_DEHUM,&ss,false,true,true);
   VERIFY(fixed[5]==25 && fixed[9]==add8(fixed.data(),9) && fixed[1]==powered);
   VERIFY(live[5]==(rh<=100?rh:255)&&live[9]==add8(live.data(),9));
   for(size_t i=0;i<9;++i)if(i!=5)VERIFY(fixed[i]==live[i]);
 }
 VERIFY(status_frame(1,Profile::TAI_DEHUM,nullptr,false,true,false)[5]==25);
 VERIFY(status_frame(1,Profile::UNKNOWN,nullptr,false,true,false)[5]==255);
 State ac_temp{};ac_temp.temperature=26;
 VERIFY(status_frame(1,Profile::TAI_AC,&ac_temp,false,true,false)[5]==26);
 commit_error=1;VERIFY(!humidity_display.save(true)&&!humidity_display.enabled());
 commit_error=0;VERIFY(humidity_display.save(true));rebooted.load();VERIFY(rebooted.enabled());
 poll(db,at+=1000);VERIFY(db.output.back()==before_rh);
 puts("PASS: 12G RH display defaults on, off=fixed 25 C, AC unchanged, no service writes, NVS reboot, failed commit and same-value guards");
 auto inject_fan=[&](uint8_t raw,bool seven){
    poll(db,at+=1000);
    auto v=seven?reply({1,255,255,255,raw,255}):reply({1,255,255,255,raw});
    db.inject({v.begin(),v.begin()+3},55);db.inject({v.begin()+3,v.end()},58);
    db.inject({},66);
 };
 for(bool swing:{false,true})for(bool seven:{false,true})for(bool power:{false,true}){
    dh.state_.power=power;
    for(uint8_t raw:{0,3,1,2,4,5}){
      dh.commands_.clear();dh.state_.values[8]=swing;
      inject_fan(raw,seven);
      VERIFY(dh.commands_.size()==1);
      const int levels[]={0,1,1,2,3,4};
      VERIFY(dh.commands_[0]==tai_request(4,0x8e,levels[raw]));
      VERIFY(dh.state_.power==power && db.output.back()[1]==power);
      VERIFY(dh.state_.values[8]==swing && dh.state_.values[14]==2 && db.output.back()[4]==3);
      VERIFY(db.output.back()[3]==2 && db.output.back()[5]==65 && db.output.back()[2]==255);
    }
 }
 // Replay complete appliance readbacks. Service 08 (swing) never selects Auto.
 dh.commands_.clear();
 for(uint8_t swing:{0,1})for(uint8_t power:{0,1})for(uint8_t n:{0,1,2,3,4}){
   const int codes[]={0,1,3,4,5};
   std::vector<uint8_t> frame{19,0,8,0,0,power,14,0,n,3,0,50,7,0,65,8,0,swing,0};
   frame.back()=esphome::appliance_auto::xor_sum(frame.data(),frame.size()-1);
   VERIFY(esphome::appliance_auto::tai_state(frame,Profile::TAI_DEHUM,dh.state_));
   poll(db,at+=1000);const auto &out=db.output.back();
   VERIFY(out[1]==power&&out[4]==codes[n]&&out[3]==2&&out[5]==65&&out[9]==add8(out.data(),9));
 }
 dh.state_.values[14]=65535;poll(db,at+=1000);VERIFY(db.output.back()[4]==255);
 dh.state_.value_valid[14]=false;dh.state_.values[14]=0;
 poll(db,at+=1000);VERIFY(db.output.back()[4]==255);
 dh.state_.value_valid[14]=true;dh.state_.values[14]=4;
 for(uint8_t invalid:{6,101,254,255}){inject_fan(invalid,false);VERIFY(dh.commands_.empty());}
 dh.capabilities_.writable[8]=0;
 for(uint8_t raw:{0,1}){
   inject_fan(raw,true);
   VERIFY(dh.commands_.size()==1&&dh.commands_[0]==tai_request(4,0x8e,raw));
   dh.commands_.clear();
 }
 dh.capabilities_.writable[8]=1;dh.capabilities_.writable[14]=0;
 for(uint8_t raw:{0,5}){inject_fan(raw,false);VERIFY(dh.commands_.empty());}
 dh.capabilities_.writable[14]=1;
 poll(db,at+=1000);db.inject(reply({1,255,25,8,255,0x95}),40);VERIFY(dh.commands_.empty());
 poll(db,at+=1000);db.inject(reply({1,1,22,8,5,255}),40);
 VERIFY(dh.commands_.size()==2&&dh.commands_[0]==tai_request(4,0x80,1)&&dh.commands_[1]==tai_request(4,0x8e,4));
 poll(db,at+=1000);db.inject(reply({1,0,25,1,0,255}),40);
 VERIFY(dh.commands_.size()==1&&dh.commands_[0]==tai_request(4,0x80,0));
 dh.commands_.clear();inject_fan(1,false);inject_fan(0,false);
 VERIFY(dh.commands_.size()==1&&dh.commands_[0]==tai_request(4,0x8e,0));
 dh.commands_.clear();dh.waiting_=true;dh.request_=tai_request(4,0x88,1);
 inject_fan(4,true);
 VERIFY(dh.commands_.size()==1&&dh.commands_[0]==tai_request(4,0x8e,3));
 dh.waiting_=false;dh.commands_.clear();dh.state_.values[8]=1;
 dh.commands_.push_back(tai_request(4,0x88,0));
 for(int i=0;i<6;i++)dh.commands_.push_back(tai_request(4,0x90+i,i));
 auto queue=dh.commands_;inject_fan(0,false);
 queue.push_back(tai_request(4,0x8e,0));VERIFY(dh.commands_==queue);
 inject_fan(3,true);queue.back()=tai_request(4,0x8e,2);VERIFY(dh.commands_==queue);
 queue.back()=tai_request(4,0x96,6);dh.commands_=queue;
 for(uint8_t raw:{0,1}){inject_fan(raw,false);VERIFY(dh.commands_==queue);}
 dh.commands_.clear();dh.allowed_=false;inject_fan(1,false);
 VERIFY(dh.commands_.empty()&&db.output.back()[4]==255&&db.output.back()[3]==2);
 puts("PASS: 12G DH Auto and 4 fixed speeds via 0x0E only, swing 0x08 independent, split 6/7-byte settings, readback, DRY and RH, masked power, new commands, queue limits, offline and capabilities");

 ApplianceAuto timed;online_ac(timed);TestBridge tb;tb.set_appliance(&timed);tb.setup();
 tb.input.insert(tb.input.end(),set.begin(),set.end());esphome::mock_now=300000;tb.loop();VERIFY(timed.commands_.empty());
 poll(tb,301000);tb.inject(set,151);VERIFY(timed.commands_.empty());
 poll(tb,302000);tb.inject({set[0],set[1]},39);VERIFY(tb.waiting_);tb.inject(std::vector<uint8_t>(set.begin()+2,set.end()),50);VERIFY(timed.commands_.size()==4);
 timed.commands_.clear();poll(tb,303000);tb.inject({1},1);tb.inject(set,155);VERIFY(timed.commands_.empty());
 poll(tb,304000);tb.inject({1,1},39);tb.inject(std::vector<uint8_t>(set.begin()+2,set.end()),161);VERIFY(timed.commands_.empty());
 poll(tb,305000);tb.inject(reply({1,255,255,255,255,255}),10);VERIFY(timed.commands_.empty());
 esphome::text_sensor::TextSensor net;esphome::binary_sensor::BinarySensor recent;
 tb.set_status_sensor(&net);tb.set_connected_sensor(&recent);poll(tb,306000);tb.inject(reply({1,0xaa,1,4}),10);
 VERIFY(net.state=="已聯網"&&tb.network_state_==4);
 esphome::mock_now=337000;tb.loop();VERIFY(tb.network_state_==4&&net.state=="已聯網"); // silence is legal
 timed.commands_.clear();tb.start_pairing();esphome::mock_now+=100;tb.loop();
 auto pair=pairing_frame(1);VERIFY(tb.output.back()==std::vector<uint8_t>(pair.begin(),pair.end())&&timed.commands_.empty());
 TestBridge failed_tx;failed_tx.set_appliance(&timed);failed_tx.flush_result=esphome::uart::UARTFlushResult::UART_FLUSH_RESULT_TIMEOUT;
 esphome::mock_now=400000;failed_tx.loop();VERIFY(!failed_tx.waiting_);
 failed_tx.input.insert(failed_tx.input.end(),set.begin(),set.end());failed_tx.loop();VERIFY(timed.commands_.empty());
 puts("PASS: unsolicited/late/noisy/truncated input rejected; window 150ms; quiet link valid; pairing isolated");
 ApplianceAuto legacy;online_ac(legacy);TestBridge lm;lm.set_appliance(&legacy);lm.setup();poll(lm,500000);
 lm.inject({1,255,255,255,255,253},52);lm.inject({},59);VERIFY(legacy.commands_.empty());
 poll(lm,501000);lm.inject({1,255,22,8,3,33},57);lm.inject({},60);VERIFY(legacy.commands_.empty());lm.inject({},62);
 VERIFY(legacy.commands_.size()==3&&legacy.commands_[1]==tai_request(1,0x83,22));
 legacy.commands_.clear();poll(lm,502000);lm.inject({1,0,255,255,255,254},72);lm.inject({},83);
 VERIFY(legacy.commands_.size()==1&&legacy.commands_[0]==tai_request(1,0x80,0));
 legacy.commands_.clear();poll(lm,503000);auto two=reply({1,0xaa,1,4});auto on=reply({1,1,255,255,255});two.insert(two.end(),on.begin(),on.end());lm.inject(two,75);lm.inject({},85);
 VERIFY(legacy.commands_.size()==1&&legacy.commands_[0]==tai_request(1,0x80,1));
 legacy.commands_.clear();poll(lm,504000);lm.inject({1,0,255,255,255,253},74);lm.inject({},90);VERIFY(legacy.commands_.empty());
 parser.reset();auto amb=reply({1,1,25,1,1,29});VERIFY(feed(amb)&&parsed.size==7);
 puts("PASS BC7215 six-byte 52/57/72 ms, on/off, quiet guard, bad checksum, status+command, ambiguous 7-byte"); puts("ALL MIJIA INTEGRATION CHECKS PASSED");
}
'''

if __name__ == "__main__":
    output = QA / "mijia-079.cpp"
    output.write_text(make_harness(), encoding="utf-8")
    print("WROTE", output)


