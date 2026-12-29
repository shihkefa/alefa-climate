"""v0.6.23: check actual portal/fan/swing/service command and reporting paths.

Usage:
  python pairing-qa/fan_portal_regression_0618_check.py [components-directory]
  python pairing-qa/fan_portal_regression_0618_check.py --emit-cpp fan-regression.cpp
  g++ -std=c++17 -O1 -g -fsanitize=undefined -fno-sanitize-recover=all \
      fan-regression.cpp -o fan-regression && ./fan-regression

The emitted file is self-contained for a remote build host. It embeds the real
protocol.h and service_semantics.h and extracts the real controller/entity
methods, while replacing only SDK state/readiness dependencies. These checks
do not simulate appliance hardware. The 0.6.17 regression file is preserved.
"""

import argparse
import ast
import gzip
from html.parser import HTMLParser
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


class Controls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []
        self.fans = {"ac-fan": [], "dh-fan": []}
        self.dh_modes = []
        self.inputs = {}

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        ancestors = [item[1] for item in self.stack]
        for group in self.fans:
            if tag == "button" and group in ancestors:
                self.fans[group].append(int(attrs["data-fan"]))
        if tag == "option" and "dh-mode" in ancestors:
            self.dh_modes.append(int(attrs["value"]))
        if tag == "input" and "id" in attrs:
            self.inputs[attrs["id"]] = attrs
        if tag not in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}:
            self.stack.append((tag, attrs.get("id")))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break


def check_html(components):
    portal = components / "pairing_portal"
    html = (portal / "portal.html").read_bytes()
    parsed = Controls()
    parsed.feed(html.decode("utf-8"))
    assert parsed.fans["ac-fan"] in ([0, 1, 2, 3],[0, 1, 2, 3, 4]), "AC fan modes"
    assert parsed.fans["dh-fan"] == [0, 1, 2, 3, 4], "Dehumidifier needs Auto and four fixed speeds"
    assert b"Number(b.dataset.fan)===0?sendControl('service',0,14)" in html
    assert 'data-service="8">自動擺風'.encode() in html
    assert parsed.dh_modes == list(range(10)), "Dehumidifier automatic operating mode must remain"
    humidity = parsed.inputs["dh-humidity"]
    assert (humidity["min"], humidity["max"]) == ("40", "70"), "Humidity UI must match controller range"
    embedded = (portal / "portal_ui.h").read_text(encoding="utf-8")
    match = re.search(r"PORTAL_HTML_GZIP\[\]\s*=\s*\{(.*?)\};", embedded, re.S)
    assert match, "Missing embedded portal payload"
    compressed = bytes(int(value, 16) for value in re.findall(r"0x([0-9a-fA-F]{2})", match[1]))
    assert gzip.decompress(compressed) == html, "Flash-embedded portal differs from portal.html"
    print("PASS: AC Auto visible; dehumidifier fan/mode separated; humidity range and embedded gzip match")


def check_endpoint_features(components):
    """Inspect both emitted-C++ lists without importing ESPHome's generator."""
    source = (components / "matter" / "endpoints.py").read_text(encoding="utf-8")
    guard = "if (esphome::appliance_auto::global_appliance->profile() == esphome::appliance_auto::Profile::TAI_AC || esphome::appliance_auto::global_appliance->profile() == esphome::appliance_auto::Profile::CN105_AC || esphome::appliance_auto::global_appliance->profile() == esphome::appliance_auto::Profile::X50_AC || esphome::appliance_auto::global_appliance->profile() == esphome::appliance_auto::Profile::MHI_AC || esphome::appliance_auto::is_gree_midea(esphome::appliance_auto::global_appliance->profile()) || esphome::appliance_auto::global_appliance->fu_supports(14)) {"
    checked = 0
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, (ast.List, ast.Tuple)):
            continue
        statements = []
        for item in node.elts:
            if isinstance(item, ast.Constant) and isinstance(item.value, str):
                statements.append(item.value)
            elif isinstance(item, ast.JoinedStr):
                statements.append("".join(part.value if isinstance(part, ast.Constant) else "<expression>" for part in item.values))
            else:
                statements.append("")
        for index, statement in enumerate(statements):
            if "feature::rocking::add(" not in statement:
                continue
            assert index >= 3 and statements[index - 3] == guard, "Rocking creation must be guarded by the TaiSEIA AC profile"
            assert index + 1 < len(statements) and statements[index + 1] == "}", "Rocking guard must enclose feature creation"
            checked += 1
    assert checked == 2, f"Expected both FanControl Rocking code paths, found {checked}"
    print("PASS: both Matter Rocking feature paths allow TaiSEIA/CN105/X50A/MHI Gree/Midea and compatible Fujitsu AC; S21 does not advertise unsupported swing")


def extract_method(source, name, class_name="ApplianceAuto"):
    match = re.search(r"^(?:void|bool|uint8_t|ClimateTraits) " + re.escape(class_name) + "::" + re.escape(name) + r"\([^\n]*\)[^{\n]*\{", source, re.M)
    if not match:
        raise AssertionError(f"Controller method not found: {name}")
    # Ignore braces in comments and quoted strings when finding the method end.
    tokens = re.compile(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[{}]', re.S)
    depth = 0
    for token in tokens.finditer(source, match.end() - 1):
        if token[0] == "{":
            depth += 1
        elif token[0] == "}":
            depth -= 1
            if depth == 0:
                return source[match.start():token.end()]
    raise AssertionError(f"Unbalanced method: {name}")


PREFIX = r'''
#include <algorithm>
#include <atomic>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <optional>
#include <string>
#include <vector>
'''

SDK = r'''
namespace chip {
template<class E> class BitMask {
 public: unsigned value{0}; void Set(E bit){value|=unsigned(bit);} bool Has(E bit)const{return (value&unsigned(bit))!=0;}
};
namespace app::DataModel {
template<class T> struct Nullable {
  bool null=true; T value{}; bool IsNull()const{return null;} T Value()const{return value;}
};
template<class T> Nullable<T> MakeNullable(T value){return {false,value};}
}
namespace app::Clusters {
namespace FanControl {
constexpr unsigned Id=0x0202;
enum class FanModeEnum : uint8_t {kOff=0,kLow=1,kMedium=2,kHigh=3,kOn=4,kAuto=5,kSmart=6};
enum class RockBitmap : uint8_t {kRockUpDown=2};
struct FanDriveState {FanModeEnum mode; chip::app::DataModel::Nullable<uint8_t> speedSetting;};
}
class FanControlCluster {
 public:
  FanControl::FanModeEnum mode=FanControl::FanModeEnum::kOff;
  DataModel::Nullable<uint8_t> speed_setting{};
  uint8_t speed_current=0, percent_current=0;
  BitMask<FanControl::RockBitmap> rock;
  int mode_writes=0, speed_writes=0;
  void SetFanMode(FanControl::FanModeEnum v) {
    ++mode_writes; mode=v;
    if(v==FanControl::FanModeEnum::kAuto || v==FanControl::FanModeEnum::kSmart) speed_setting={};
    if(v==FanControl::FanModeEnum::kOff) speed_setting=DataModel::MakeNullable<uint8_t>(0);
  }
  void SetSpeedSetting(DataModel::Nullable<uint8_t> v) {
    ++speed_writes; speed_setting=v;
    // Model the SDK's cross-attribute behavior that previously overwrote Auto.
    if(!v.IsNull()) mode=v.Value()==0 ? FanControl::FanModeEnum::kOff :
      v.Value()==1 ? FanControl::FanModeEnum::kLow :
      v.Value()==2 ? FanControl::FanModeEnum::kMedium : FanControl::FanModeEnum::kHigh;
  }
  void SetSpeedCurrent(uint8_t v){speed_current=v;}
  void SetPercentCurrent(uint8_t v){percent_current=v;}
  void SetRockSetting(BitMask<FanControl::RockBitmap> v){rock=v;}
};
}
namespace DeviceLayer {
struct Scheduler {template<class F> void ScheduleLambda(F fn){fn();}} scheduler;
Scheduler &SystemLayer(){return scheduler;}
}
}
namespace esp_matter::data_model::provider {
chip::app::Clusters::FanControlCluster ac_server, dh_server;
struct Path {int endpoint; unsigned cluster;};
struct Registry {
  void *Get(Path path){return path.cluster!=0x0202 ? nullptr : path.endpoint==1 ? &ac_server : path.endpoint==4 ? &dh_server : nullptr;}
};
struct Provider {Registry records; Registry &registry(){return records;}} provider;
Provider &get_instance(){return provider;}
}
template<class T>struct nullable {};
struct Attr {int value;};
Attr esp_matter_nullable_int16(nullable<int16_t>){return {0};}
namespace esp_matter::attribute {void update(int,int,int,Attr*){}}
namespace esphome {
class Component {};
struct Mutex {};
struct LockGuard {explicit LockGuard(Mutex &) {}};
uint32_t millis(){return 100000;}
namespace fan {
struct FanCall {
  std::optional<bool> state; std::optional<int> speed;
  auto get_state()const{return state;} auto get_speed()const{return speed;}
};
struct FanTraits {
  int count; FanTraits(bool,bool,bool,int value):count(value){} int supported_speed_count()const{return count;}
};
class Fan {
 public:
  bool state=false, internal=false; int speed=0, published=0;
  void set_internal(bool v){internal=v;} void publish_state(){++published;}
  virtual FanTraits get_traits()=0; virtual void control(const FanCall &)=0;
};
}
namespace sensor {class Sensor {public: float state=NAN; bool internal=false; void set_internal(bool v){internal=v;} void publish_state(float v){state=v;}};}
namespace binary_sensor {class BinarySensor {public: bool state=false,internal=false,known=false; void set_internal(bool v){internal=v;} void publish_state(bool v){state=v;known=true;} void invalidate_state(){known=false;}};}
namespace switch_ {
class Switch {
 public:
  bool state=false,internal=false; int published=0;
  void set_internal(bool v){internal=v;}
  void publish_state(bool v){state=v;++published;}
 protected: virtual void write_state(bool)=0;
};
}
namespace text_sensor {struct TextSensor {std::string state; void publish_state(const std::string &s){state=s;}};}
namespace climate {
enum ClimateMode {CLIMATE_MODE_OFF,CLIMATE_MODE_AUTO,CLIMATE_MODE_COOL,CLIMATE_MODE_HEAT,CLIMATE_MODE_FAN_ONLY,CLIMATE_MODE_DRY,CLIMATE_MODE_HEAT_COOL};
enum ClimateFanMode {CLIMATE_FAN_AUTO,CLIMATE_FAN_LOW,CLIMATE_FAN_MEDIUM,CLIMATE_FAN_HIGH,CLIMATE_FAN_QUIET};
enum ClimateSwingMode {CLIMATE_SWING_OFF,CLIMATE_SWING_VERTICAL,CLIMATE_SWING_HORIZONTAL,CLIMATE_SWING_BOTH};
constexpr unsigned CLIMATE_SUPPORTS_CURRENT_TEMPERATURE=1;
struct ClimateTraits {
  std::vector<ClimateSwingMode> swings;
  void set_supported_modes(std::initializer_list<ClimateMode>){}
  void set_supported_fan_modes(std::initializer_list<ClimateFanMode>){}
  void set_supported_swing_modes(std::initializer_list<ClimateSwingMode> v){swings=v;}
  void add_feature_flags(unsigned){}
  void set_visual_min_temperature(float){}
  void set_visual_max_temperature(float){}
  void set_visual_temperature_step(float){}
};
struct ClimateCall {
  std::optional<ClimateMode> mode;
  std::optional<ClimateFanMode> fan;
  std::optional<ClimateSwingMode> swing;
  std::optional<float> target;
  auto get_mode()const{return mode;} auto get_fan_mode()const{return fan;}
  auto get_swing_mode()const{return swing;} auto get_target_temperature()const{return target;}
};
class Climate {
 public:
  ClimateMode mode=CLIMATE_MODE_OFF; ClimateFanMode fan_mode=CLIMATE_FAN_AUTO;
  ClimateSwingMode swing_mode=CLIMATE_SWING_OFF;
  float target_temperature=NAN,current_temperature=NAN; int published=0;
  void publish_state(){++published;}
  virtual ClimateTraits traits()=0;
  virtual void control(const ClimateCall &)=0;
};
}
namespace matter {
struct MatterComponent {bool started=false; bool ready()const{return started;}};
struct MatterLocalReportGuard {};
struct Update {int endpoint,cluster,attribute; int64_t value;};
std::vector<Update> updates;
template<class T>void set_attribute_value_now(int ep,int cl,int at,T value){updates.push_back({ep,cl,at,int64_t(value)});}
}
}
'''

STUB = r'''
namespace esphome::appliance_auto {
namespace FC=chip::app::Clusters::FanControl;
using namespace esphome::climate;
class ApplianceAuto;
__ENTITY_CLASSES__
__NATIVE_MODE__
__FROM_NATIVE__
__QUOTE__
struct OtherService {uint8_t service_id()const{return 0;} void publish_value(uint16_t){}};
class ApplianceAuto {
 public:
  enum class Purpose { PROBE, POLL, TEMPERATURE, WRITE };
  Profile profile_{Profile::UNKNOWN};
  bool allowed_{true}, waiting_{false};
  Purpose purpose_{Purpose::POLL};
  State state_;
  fujitsu::Session fu_;
  ac_uart::Session ac_bus_;
  bool fu_supports(int id)const{return profile()==Profile::FUJITSU_AC && (stored_.fu_features & fujitsu::feature_bit(id));}
  uint8_t mhi_bytes_{};
  bool long_mhi() const {return mhi_bytes_==33;}
  StoredProfile stored_{}, detected_{};
  ServiceCapabilities capabilities_{};
  uint16_t last_vertical_level_{1}, last_horizontal_level_{3};
  uint32_t temperature_ms_{100000};
  std::atomic<bool> control_ready_{false};
  Mutex snapshot_mutex_;
  std::string snapshot_json_;
  text_sensor::TextSensor *status_sensor_{nullptr}, *protocol_sensor_{nullptr};
  std::atomic<uint32_t> generation_{0};
  std::deque<std::vector<uint8_t>> commands_;
  std::vector<uint8_t> request_;
  float cool_target_{24}, heat_target_{24}, last_target_{NAN};
  bool reporting_{false}, wire_x50_{false}, wire_cn105_{false}, wire_s21_{false}, target_dirty_{false}, last_target_heating_{false};
  uint8_t matter_ac_last_level_{1};
  std::atomic<bool> apple_fan_compat_{true};
  int pending_mode_{-1};
  std::atomic<int> pending_fan_{-1};
  std::atomic<int> pending_swing_{-1};
  std::atomic<bool> report_queued_{false};
  State report_state_; uint32_t report_generation_{0}; float report_heat_{24},report_cool_{24};
  AutoFan native_ac_fan_, native_dh_fan_;
  AutoClimate native_climate_;
  matter::MatterComponent native_matter_;
  AutoFan *ac_fan_{&native_ac_fan_}, *fan_{&native_dh_fan_};
  AutoClimate *climate_{&native_climate_};
  matter::MatterComponent *matter_{&native_matter_};
  std::vector<AutoServiceSwitch *> service_switches_;
  std::vector<OtherService *> service_numbers_,service_selects_;
  std::vector<AutoServiceBinarySensor *> service_binary_sensors_;
  std::vector<AutoServiceSensor *> service_sensors_;
  Profile profile() const { return profile_; }
  bool configured() const { return profile_!=Profile::UNKNOWN; }
  bool online() const { return configured() && allowed_; }
  bool control_allowed_() const { return allowed_; }
  void request_vertical_swing(bool enabled) { request_swing(false, enabled); }
__DECLARATIONS__
};
'''

TESTS = r'''
}  // namespace esphome::appliance_auto
using namespace esphome::appliance_auto;
#define CHECK(condition) do { if (!(condition)) { \
  std::fprintf(stderr, "FAIL line %d: %s\n", __LINE__, #condition); std::abort(); \
} } while (0)

void init(ApplianceAuto &hub, Profile profile, bool power=true) {
  hub.profile_=profile; hub.stored_.type=profile; hub.state_.power=power;
  hub.state_.mode=power ? Mode::COOL : Mode::OFF;
  hub.state_.target=24; hub.state_.speed=3;
  hub.state_.s21_raw={uint8_t(power ? '1' : '0'),'3',76,'5'};
  hub.state_.value_valid[0]=1; hub.state_.values[0]=power ? 1 : 0;
  if (profile==Profile::TAI_AC) {
    hub.state_.value_valid[1]=hub.state_.value_valid[2]=hub.state_.value_valid[3]=1;
    hub.state_.values[1]=0; hub.state_.values[2]=3; hub.state_.values[3]=24;
  }
  if (profile==Profile::TAI_DEHUM) {
    hub.state_.value_valid[14]=1; hub.state_.values[14]=3;
  }
  const uint8_t beep=beeper_service(profile);
  if(beep!=0xff){hub.state_.value_valid[beep]=1;hub.state_.values[beep]=1;}
  hub.native_climate_.set_parent(&hub);
  hub.native_ac_fan_.set_profile(uint8_t(EntityProfile::TAI_AC));
  hub.native_ac_fan_.set_parent(&hub);
  hub.native_dh_fan_.set_profile(uint8_t(EntityProfile::TAI_DEHUM));
  hub.native_dh_fan_.set_parent(&hub);
}
void expect_fan_only(const ApplianceAuto &hub, int fan) {
  CHECK(hub.commands_.size()==1);
  if (hub.profile()==Profile::TAI_AC) {
    const uint8_t speed[]{0,2,3,4};
    CHECK(hub.commands_.front()==tai_request(1,0x82,speed[fan]));
  } else {
    const uint8_t speed[]{'A','3','5','7'};
    auto expected=hub.state_.s21_raw; expected[3]=speed[fan];
    CHECK(hub.commands_.front()==s21_request('D','1',std::vector<uint8_t>(expected.begin(),expected.end())));
  }
}
void expect_off(const ApplianceAuto &hub) {
  CHECK(!hub.commands_.empty());
  if (hub.profile()==Profile::S21_AC) {
    CHECK(hub.commands_.back()[1]=='D' && hub.commands_.back()[2]=='1');
    CHECK(hub.commands_.back()[3]=='0');
  } else {
    const int sa=hub.profile()==Profile::TAI_DEHUM ? 4 : 1;
    CHECK(std::find(hub.commands_.begin(),hub.commands_.end(),tai_request(sa,0x80,0))!=hub.commands_.end());
    CHECK(std::find(hub.commands_.begin(),hub.commands_.end(),tai_request(sa,0x80,1))==hub.commands_.end());
  }
}
void reject(ApplianceAuto &hub, const std::string &command, int service, int value) {
  hub.commands_.clear(); const auto generation=hub.generation_.load();
  CHECK(!hub.portal_control(command,service,value));
  CHECK(hub.commands_.empty()); CHECK(hub.generation_.load()==generation);
}
void service_range(ApplianceAuto &hub, int service, int low, int high) {
  for (int value:{low,high}) {
    hub.commands_.clear(); const bool accepted=hub.portal_control("service",service,value);
    if(!accepted) std::fprintf(stderr,"Rejected expected service: profile=%d service=%d value=%d\n",int(hub.profile()),service,value);
    CHECK(accepted);
    CHECK(hub.commands_.size()==1);
    const int raw=beeper_inverted(hub.profile(),service) ? (value ? 0 : 1) : value;
    CHECK(hub.commands_.front()==tai_request(hub.profile()==Profile::TAI_DEHUM ? 4 : 1,0x80|service,raw));
  }
  reject(hub,"service",service,low-1); reject(hub,"service",service,high+1);
}
class TestServiceSwitch : public AutoServiceSwitch {
 public: using AutoServiceSwitch::write_state;
};
std::string snapshot_value(ApplianceAuto &hub, const std::string &key, bool service=false) {
  hub.snapshot_("ready");
  const auto &json=hub.snapshot_json_;
  const size_t start=service ? json.find("\"services\":{") : 0;
  CHECK(start!=std::string::npos);
  const std::string needle="\""+key+"\":";
  const size_t found=json.find(needle,start); CHECK(found!=std::string::npos);
  const size_t value=found+needle.size();
  if(json[value]=='[') return json.substr(value,json.find(']',value)-value+1);
  return json.substr(value,json.find_first_of(",}",value)-value);
}
void set_caps(ApplianceAuto &hub, std::initializer_list<int> writable, std::initializer_list<int> readonly={}) {
  hub.capabilities_={}; hub.capabilities_.known=true;
  for(int id:writable) {hub.capabilities_.present[id]=1;hub.capabilities_.writable[id]=1;}
  for(int id:readonly) {hub.capabilities_.present[id]=1;hub.capabilities_.writable[id]=0;}
}
void expect_swing_commands(const ApplianceAuto &hub, bool horizontal, bool on, bool flag, bool level, int stop) {
  std::deque<std::vector<uint8_t>> expected;
  if(flag) expected.push_back(tai_request(1,horizontal ? 0x90 : 0x8e,on ? 1 : 0));
  if(level) expected.push_back(tai_request(1,horizontal ? 0x91 : 0x8f,on ? 0 : stop));
  CHECK(hub.commands_==expected);
}

std::vector<uint8_t> x50_rx(uint8_t cmd,const std::vector<uint8_t>&p={}) {
 auto f=x50_packet(cmd,p);f[4]=6;f.pop_back();uint8_t sum=0;for(auto b:f)sum+=b;f.push_back(uint8_t(255-sum));return f;
}
void x50_checks() {
 CHECK(x50_query(0xaa)==std::vector<uint8_t>({6,0xaa,7,1,0,1,0x46}));
 CHECK(!x50_ready(x50_query(0xaa)));CHECK(x50_ready(x50_rx(0xaa,{1})));
 CHECK(!x50_ready(x50_rx(0xaa,{0})));CHECK(!x50_ready(x50_rx(0xaa,{})));
 std::vector<uint8_t> p(17,0);p[0]=1;p[1]=2;p[6]=0x40;
 const auto good=x50_rx(0xca,p);State state;
 CHECK(x50_state(good,State{},state)&&state.power&&state.mode==Mode::COOL&&state.speed==3);
 CHECK(std::isnan(state.target)&&std::isnan(state.temperature));
 for(size_t n=0;n<good.size();n++)CHECK(!x50_state(std::vector<uint8_t>(good.begin(),good.begin()+n),state,state));
 for(size_t i=0;i<good.size();i++){auto bad=good;bad[i]^=1;CHECK(!x50_state(bad,state,state));}
 for(int mode:{0,1,2,3,7})for(int fan=0;fan<=6;fan++) {
   p[1]=mode;p[6]=fan<<4;CHECK(x50_state(x50_rx(0xca,p),state,state));
   CHECK(state.speed==(fan==0?0:fan<=2?2:fan<=4?3:4));
 }
 p[1]=4;CHECK(!x50_state(x50_rx(0xca,p),state,state));p[1]=2;p[6]=0x70;
 CHECK(!x50_state(x50_rx(0xca,p),state,state));p[6]=0;p[0]=2;
 CHECK(!x50_state(x50_rx(0xca,p),state,state));
 std::vector<uint8_t> bd(29,0);bd[0]=0x80;bd[1]=0x0d;bd[8]=0x80;bd[9]=0x0c;
 CHECK(x50_temperatures(x50_rx(0xbd,bd),state)&&state.temperature==27&&state.target==25);
 bd[0]=0;bd[1]=0;bd[8]=0;bd[9]=0;CHECK(x50_temperatures(x50_rx(0xbd,bd),state));
 CHECK(std::isnan(state.temperature)&&std::isnan(state.target));
 bd[0]=0x80;bd[1]=0xfd;CHECK(x50_temperatures(x50_rx(0xbd,bd),state)&&state.temperature==-5);
 CHECK(!x50_temperatures(x50_rx(0xbd,{}),state));
 std::vector<uint8_t> be(9,0);be[4]=2;be[5]=1;CHECK(x50_swing(x50_rx(0xbe,be),state));
 CHECK(state.value_valid[14]&&state.values[14]==1&&state.x50_vane==2);
 be[5]=2;CHECK(x50_swing(x50_rx(0xbe,be),state)&&!state.value_valid[14]);
 for(bool power:{false,true}) {
  ApplianceAuto h;init(h,Profile::X50_AC,power);h.wire_x50_=true;h.state_.x50_mode=2;
  h.state_.value_valid[14]=1;h.state_.values[14]=0;h.state_.x50_vane=2;
  h.request_climate(-1,NAN,0);CHECK(h.commands_.size()==1&&h.commands_[0]==x50_fan_swing(2,0,-1,2));
  CHECK(h.commands_[0][6]==0x80); // Auto, no power or vane mask.
  h.request_climate(4,27,3);
  CHECK(h.commands_.size()==2&&h.commands_[0][1]==0xca&&h.commands_[1][1]==0xcb);
  CHECK(h.commands_[0][5]==3&&h.commands_[0][6]==0x11&&h.commands_[0][8]==27&&h.commands_[0][9]==0x80);
  CHECK(h.commands_[1][5]==1&&h.commands_[1][6]==0xe0);
  h.request_swing(false,true);CHECK(h.commands_[1][6]==0xef);
  h.request_swing(false,false);CHECK(h.commands_[1][6]==0xea); // preserve fan, restore position 2
  CHECK(!h.portal_control("horizontal",-1,1));
  h.request_power(false);CHECK(h.commands_.size()==1&&h.commands_[0][5]==2&&h.commands_[0][6]==0);
  h.commands_.clear();h.matter_fan_mode(5);CHECK(h.commands_.size()==1&&h.commands_[0][6]==0x80);
  h.commands_.clear();h.request_climate(0,NAN);CHECK(h.commands_[0][5]==2);
  h.commands_.clear();h.allowed_=false;h.request_power(true);CHECK(h.commands_.empty());
 }
 // Independent CA fields preserve a pending Heat command and subsequent target.
 auto ca=x50_control(1,4,NAN);x50_merge(ca,x50_control(-1,-1,26));
 CHECK(ca[5]==3&&ca[6]==0x11&&ca[8]==26&&ca[9]==0x80);
 auto cb=x50_fan_swing(2,0,-1,0);x50_merge(cb,x50_fan_swing(2,-1,1,0));CHECK(cb[6]==0x8f);
 CHECK(x50_control(1,8,24)[9]==0);CHECK(x50_control(-1,-1,24,0)[9]==0);
 CHECK(x50_control(-1,99,24).empty());CHECK(x50_control(-1,-1,31).empty());
 CHECK(x50_fan_swing(2,4,-1,0).empty());
 uint32_t random=0x503022;for(int i=0;i<100000;i++){
   random=random*1664525u+1013904223u;std::vector<uint8_t> f(random%80);
   for(auto &b:f){random=random*1664525u+1013904223u;b=random>>24;}
   State out=state;const bool ok=x50_state(f,state,out);
   if(ok)CHECK(x50_valid(f,0xca));
 }
 std::puts("PASS: X50A ready/core/checksum/echo/length/mode/fan validation, signed/unknown temperatures, BE motion flag, masked CA/CB controls, mode-context ordering, coalescing, Auto/offline and 100000 noise frames");
}


int main() {
 x50_checks();
  for(auto profile:{Profile::TAI_AC,Profile::S21_AC,Profile::CN105_AC,Profile::TAI_DEHUM}){
    ApplianceAuto h;init(h,profile);h.native_matter_.started=true;
    chip::app::Clusters::FanControl::FanDriveState drive{chip::app::Clusters::FanControl::FanModeEnum::kOn,chip::app::DataModel::MakeNullable<uint8_t>(1)};
    h.OnFanDriveStateChanged(drive);CHECK(h.pending_fan_.load()==(profile==Profile::TAI_DEHUM?4:3));
  }
  std::puts("PASS: actual Matter FanMode On maps to highest speed: AC 3 and dehumidifier 4");

  for (auto profile:{Profile::TAI_AC,Profile::TAI_DEHUM,Profile::S21_AC,Profile::CN105_AC}) {
    ApplianceAuto h; init(h,profile);h.wire_cn105_=profile==Profile::CN105_AC;
    h.pending_mode_=4;h.target_dirty_=true;h.pending_fan_.store(3);h.pending_swing_.store(1);
    h.request_power(false);
    CHECK(h.pending_mode_==-1 && !h.target_dirty_ && h.pending_fan_.load()==-1 && h.pending_swing_.load()==-1);
    if(is_ac(profile)) {
      h.pending_mode_=4;h.target_dirty_=true;h.pending_fan_.store(3);h.pending_swing_.store(1);
      h.request_climate(0,NAN);
      CHECK(h.pending_mode_==-1 && !h.target_dirty_ && h.pending_fan_.load()==-1 && h.pending_swing_.load()==-1);
    }
  }
  {ApplianceAuto h;init(h,Profile::CN105_AC);h.wire_cn105_=true;
   CHECK(h.validate_portal_control_("horizontal",-1,1));
   CHECK(!h.portal_control("horizontal",-1,1));CHECK(h.commands_.empty());
   h.state_.value_valid[16]=1;CHECK(h.portal_control("horizontal",-1,1));CHECK(h.commands_.size()==1);}
  std::puts("PASS: power-off cancels pending Matter mode/fan/swing/target on every profile; CN105 capability checks execute on the main loop");

  {
    CHECK(cn_connect()==std::vector<uint8_t>({0xfc,0x5a,1,0x30,2,0xca,1,0xa8}));
    CHECK(!cn_valid(cn_connect(),0x7a)); // local echo cannot identify a unit
    CHECK(!cn_valid(cn_packet(0x7a,{}),0x62));
    std::vector<uint8_t> payload(16,0);
    payload[0]=2; payload[3]=1; payload[4]=1; payload[5]=7;
    payload[6]=3; payload[7]=7; payload[10]=0x8c; payload[11]=176;
    auto frame=cn_packet(0x62,payload); State decoded;
    CHECK(cn_state(frame,decoded));
    CHECK(decoded.power && decoded.mode==Mode::HEAT && decoded.speed==3 && decoded.target==24);
    CHECK(decoded.values[14]==1 && decoded.values[16]==1 && decoded.cn_wide_adjust && decoded.cn_temp_b);
    for(size_t i=0;i<frame.size();++i) {
      auto bad=frame; bad[i]^=1; State out=decoded; CHECK(!cn_state(bad,out));
      CHECK(out.mode==decoded.mode && out.target==decoded.target);
    }
    for(size_t n=0;n<frame.size();++n) CHECK(!cn_state(std::vector<uint8_t>(frame.begin(),frame.begin()+n),decoded));
    const int cn_modes[]{1,2,3,7,8}, public_modes[]{4,8,3,7,1};
    for(int i=0;i<5;++i) {
      payload[4]=cn_modes[i]; CHECK(cn_state(cn_packet(0x62,payload),decoded));
      CHECK(int(decoded.mode)==public_modes[i]);
      auto cmd=cn_control(1,public_modes[i],NAN,-1,-1,-1,decoded);
      CHECK(cmd[6]==3 && cmd[8]==1 && cmd[9]==cn_modes[i] && cn_valid(cmd,0x41));
    }
    payload[4]=0xff; CHECK(!cn_state(cn_packet(0x62,payload),decoded));payload[4]=3;
    payload[6]=4; CHECK(!cn_state(cn_packet(0x62,payload),decoded));payload[6]=0;
    payload[10]=0; payload[11]=0; CHECK(cn_state(cn_packet(0x62,payload),decoded));
    CHECK(!decoded.value_valid[16] && decoded.target==24 && !decoded.cn_temp_b);
    auto legacy=cn_control(-1,-1,16,-1,-1,-1,decoded);CHECK(legacy[10]==15 && legacy[19]==0);
    decoded.cn_temp_b=true;
    auto modern=cn_control(-1,-1,30,-1,-1,-1,decoded);CHECK(modern[19]==188 && modern[10]==0);
    CHECK(cn_control(-1,-1,31,-1,-1,-1,decoded).empty());
    payload.assign(16,0);payload[0]=3;payload[3]=14;
    float temp=0;CHECK(cn_temperature(cn_packet(0x62,payload),temp)&&temp==24);
    payload[6]=179;CHECK(cn_temperature(cn_packet(0x62,payload),temp)&&temp==25.5f);
    for(bool power:{false,true}) {
      ApplianceAuto hub;init(hub,Profile::CN105_AC,power);hub.wire_cn105_=true;
      hub.state_.value_valid[14]=hub.state_.value_valid[16]=1;
      hub.state_.cn_temp_b=true;
      CHECK(hub.portal_control("fan",-1,0));
      CHECK(hub.commands_.size()==1 && hub.commands_[0][6]==8 && hub.commands_[0][11]==0);
      hub.request_climate(4,25,3);
      CHECK(hub.commands_.size()==1 && hub.commands_[0][6]==15 && hub.commands_[0][9]==1);
      hub.request_swing(false,true);hub.request_swing(true,true);
      CHECK(hub.commands_[0][6]==31 && hub.commands_[0][7]==1 && hub.commands_[0][12]==7 && hub.commands_[0][18]==12);
      CHECK(hub.commands_[0][19]==178 && hub.commands_[0][11]==6);
      hub.request_power(false);
      CHECK(hub.commands_.size()==1 && hub.commands_[0][6]==1 && hub.commands_[0][8]==0);
      hub.request_climate(-1,NAN,0);
      CHECK(hub.commands_[0][6]==9 && hub.commands_[0][8]==0); // fan does not turn it on
      hub.commands_.clear();hub.matter_fan_mode(5);
      CHECK(hub.commands_[0][6]==8 && hub.commands_[0][11]==0);
      hub.commands_.clear();hub.matter_vertical_swing(2);
      CHECK(hub.commands_[0][6]==16 && hub.commands_[0][12]==7);
      hub.commands_.clear();hub.allowed_=false;hub.request_power(true);
      CHECK(hub.commands_.empty() && !hub.portal_control("fan",-1,0));
    }
    std::puts("PASS: CN105 checksum/echo rejection, malformed frames, modes, fan Auto, temperature encodings, swing, masked control coalescing and offline gate");
  }

  for (Profile profile:{Profile::TAI_AC,Profile::S21_AC}) {
    for (bool power:{false,true}) {
      for (int fan=0;fan<=3;fan++) {
        ApplianceAuto hub; init(hub,profile,power);
        CHECK(hub.portal_control("fan",-1,fan)); expect_fan_only(hub,fan);
        CHECK(hub.state_.power==power && hub.state_.speed==3);
      }
      for (uint64_t mode:{5,6}) {
        ApplianceAuto hub; init(hub,profile,power);
        hub.matter_fan_mode(mode); expect_fan_only(hub,0);
      }
    }
    for (int entry=0;entry<4;entry++) {
      ApplianceAuto hub; init(hub,profile);
      if (entry==0) hub.request_fan(0);
      if (entry==1) hub.matter_fan_mode(0);
      if (entry==2) hub.matter_fan_speed(0);
      if (entry==3) hub.matter_fan_percent(0);
      expect_off(hub);
    }
    for (int fan=1;fan<=3;fan++) {
      ApplianceAuto hub; init(hub,profile,false); hub.matter_fan_speed(fan);
      CHECK(!hub.commands_.empty());
      if (profile==Profile::TAI_AC) {
        CHECK(hub.commands_.front()==tai_request(1,0x82,fan+1));
        CHECK(hub.commands_.back()==tai_request(1,0x80,1));
      } else {
        const uint8_t speeds[]{0,'3','5','7'};
        CHECK(hub.commands_.front()==s21_request('D','1',{'1','3',76,speeds[fan]}));
      }
    }
    ApplianceAuto hub; init(hub,profile);
    reject(hub,"fan",-1,-1); reject(hub,"fan",-1,4);
    reject(hub,"power",-1,-1); reject(hub,"power",-1,2);
    hub.matter_fan_mode(7); hub.matter_fan_percent(101); hub.matter_fan_speed(4);
    CHECK(hub.commands_.empty());
    CHECK(hub.portal_control("power",-1,0)); expect_off(hub);
    hub.commands_.clear(); CHECK(hub.portal_control("power",-1,1));
    CHECK(!hub.commands_.empty());
  }
  puts("PASS: AC portal Auto/fixed fan preserves power; Matter Auto/Smart route correctly; native/Matter zero remains Off");

  // A target set by a physical remote may lie outside our UI's 16..30 range.
  // Power-on must retain that target and must not silently reject the request.
  for (Profile profile:{Profile::TAI_AC,Profile::S21_AC}) {
    for (int target:{10,15,31,40}) {
      ApplianceAuto hub; init(hub,profile,false);
      hub.state_.target=target; hub.state_.s21_raw[2]=uint8_t(target*2+28);
      CHECK(hub.portal_control("power",-1,1)); CHECK(!hub.commands_.empty());
      if (profile==Profile::TAI_AC) {
        CHECK(hub.commands_.back()==tai_request(1,0x80,1));
        for (const auto &command:hub.commands_) CHECK(command[2]!=0x83);
      } else {
        CHECK(hub.commands_.size()==1);
        CHECK(hub.commands_.front()==s21_request('D','1',{'1','3',uint8_t(target*2+28),'5'}));
      }
      CHECK(hub.state_.target==target);
    }
  }
  puts("PASS: portal power-on preserves external targets 10/15/31/40 without target writes or range rejection");

  // A power toggle must preserve the actual appliance mode, including S21's
  // distinct raw Auto variants, and all pending D1 payload fields.
  for(int raw_mode=0;raw_mode<=4;raw_mode++) {
    ApplianceAuto hub; init(hub,Profile::TAI_AC,false);
    hub.state_.values[1]=raw_mode;
    CHECK(hub.portal_control("power",-1,1));
    CHECK(!hub.commands_.empty() && hub.commands_.back()==tai_request(1,0x80,1));
    for(const auto &cmd:hub.commands_) {
      CHECK(cmd[2]==0x80 || (cmd[2]==0x81 && cmd[4]==raw_mode));
    }
    CHECK(hub.state_.mode==Mode::OFF && hub.state_.values[1]==raw_mode);
  }
  for(uint8_t raw_mode:{uint8_t('0'),uint8_t('1'),uint8_t('7'),uint8_t('2'),uint8_t('3'),uint8_t('4'),uint8_t('6')}) {
    for(bool power:{false,true}) {
      ApplianceAuto hub; init(hub,Profile::S21_AC,!power);
      const uint8_t target=raw_mode=='2' ? 0x80 : 80;
      hub.state_.s21_raw={uint8_t(power ? '0' : '1'),raw_mode,target,'B'};
      CHECK(hub.portal_control("power",-1,power));
      CHECK(hub.commands_.size()==1);
      CHECK(hub.commands_.front()==s21_request('D','1',{uint8_t(power ? '1' : '0'),raw_mode,target,'B'}));
    }
  }
  for(bool waiting:{false,true}) {
    ApplianceAuto hub; init(hub,Profile::S21_AC,false);
    const auto pending=s21_request('D','1',{'0','7',82,'A'});
    if(waiting) {hub.waiting_=true;hub.purpose_=ApplianceAuto::Purpose::WRITE;hub.request_=pending;}
    else hub.commands_.push_back(pending);
    CHECK(hub.portal_control("power",-1,1));
    CHECK(hub.commands_.size()==1 && hub.commands_.front()==s21_request('D','1',{'1','7',82,'A'}));
  }
  {
    ApplianceAuto hub; init(hub,Profile::TAI_DEHUM,false); hub.state_.speed=0;
    hub.state_.value_valid[1]=1;hub.state_.values[1]=9;
    CHECK(hub.portal_control("power",-1,1));
    CHECK(hub.commands_.size()==1 && hub.commands_.front()==tai_request(4,0x80,1));
    CHECK(hub.state_.values[1]==9 && hub.state_.speed==0);
  }
  puts("PASS: power-only keeps TaiSEIA HEAT/DRY and S21 native Auto/Dry/mode/target/fan including pending D1");

  // A full command queue must never drop a user's OFF request. Clearing the
  // pending writes also prevents old settings from running after shutdown.
  for(Profile profile:{Profile::TAI_AC,Profile::TAI_DEHUM}) {
    ApplianceAuto hub;init(hub,profile);
    const uint8_t sa=profile==Profile::TAI_AC ? 1 : 4;
    for(uint8_t service=1;service<=8;service++)
      hub.commands_.push_back(tai_request(sa,uint8_t(0x80|service),service));
    CHECK(hub.commands_.size()==8);
    CHECK(hub.portal_control("power",-1,0));
    CHECK(hub.commands_.size()==1);
    CHECK(hub.commands_.front()==tai_request(sa,0x80,0));
    expect_off(hub);
  }
  puts("PASS: AC/DH power-off clears a full eight-command queue and leaves only the OFF frame");

  // S21 fan-only updates must retain native Auto variants, dry sentinel and
  // in-flight/queued power/mode/target, rather than reconstructing a COOL state.
  for (uint8_t mode:{uint8_t('0'),uint8_t('1'),uint8_t('7'),uint8_t('2')}) {
    ApplianceAuto hub; init(hub,Profile::S21_AC);
    hub.state_.s21_raw[1]=mode;
    if (mode=='2') hub.state_.s21_raw[2]=0x80;
    CHECK(hub.portal_control("fan",-1,0)); expect_fan_only(hub,0);
  }
  for (bool waiting:{false,true}) {
    ApplianceAuto hub; init(hub,Profile::S21_AC);
    const auto pending=s21_request('D','1',{'0','4',80,'7'});
    if (waiting) { hub.waiting_=true; hub.purpose_=ApplianceAuto::Purpose::WRITE; hub.request_=pending; }
    else hub.commands_.push_back(pending);
    CHECK(hub.portal_control("fan",-1,0)); CHECK(hub.commands_.size()==1);
    CHECK(hub.commands_.front()==s21_request('D','1',{'0','4',80,'A'}));
  }
  puts("PASS: S21 native mode, dry sentinel and pending command fields survive Auto fan selection");

  ApplianceAuto dehum; init(dehum,Profile::TAI_DEHUM);
  reject(dehum,"fan",-1,0); reject(dehum,"fan",-1,-1); reject(dehum,"fan",-1,5);
  for (int fan=1;fan<=4;fan++) {
    dehum.commands_.clear(); CHECK(dehum.portal_control("fan",-1,fan));
    CHECK(dehum.commands_.size()==2);
    CHECK(dehum.commands_.front()==tai_request(4,0x8e,fan));
    CHECK(dehum.commands_.back()==tai_request(4,0x80,1));
  }
  dehum.commands_.clear(); dehum.request_fan(0); expect_off(dehum);
  service_range(dehum,1,0,9); service_range(dehum,3,40,70); service_range(dehum,4,0,15);
  service_range(dehum,14,0,4);
  for (int service:{8,19,20,22,24,41}) service_range(dehum,service,0,1);
  for (int service:{0,2,6,10,30,127,128}) reject(dehum,"service",service,0);
  reject(dehum,"target",-1,24); reject(dehum,"mode",-1,3);
  reject(dehum,"vertical",-1,1); reject(dehum,"horizontal",-1,1);
  reject(dehum,"power",-1,2);

  ApplianceAuto tai; init(tai,Profile::TAI_AC);
  for (int service:{5,8,18,23,24,26,27,30,32,57}) service_range(tai,service,0,1);
  for (int service:{6,11,12}) service_range(tai,service,0,1440);
  for (int service:{0,1,2,3,10,14,16,127,128}) reject(tai,"service",service,0);
  for (const char *command:{"vertical","horizontal"}) {
    for (int value:{0,1}) {
      tai.commands_.clear(); CHECK(tai.portal_control(command,-1,value));
      CHECK(tai.commands_.front()==tai_request(1,command==std::string("vertical") ? 0x8e : 0x90,value));
    }
    reject(tai,command,-1,-1); reject(tai,command,-1,2);
  }
  ApplianceAuto s21; init(s21,Profile::S21_AC);
  for (int service:{1,3,5,6,8,11,12,14,16,24,30}) reject(s21,"service",service,1);
  reject(s21,"vertical",-1,1); reject(s21,"horizontal",-1,1);
  puts("PASS: dehumidifier fixed fan + automatic mode; portal power/service/range validation; unsupported S21 services rejected");

  // Run actual portal, native HA service switch and direct/Matter paths.
  // A device with only service 17 must never receive an invented service 16.
  for(bool horizontal:{false,true}) {
    const int flag=horizontal ? 16 : 14, level=flag+1, default_stop=horizontal ? 3 : 1;
    for(bool known:{false,true}) {
      for(int shape=0;shape<3;shape++) { // angle-only, flag-only, both
        const bool has_flag=shape!=0, has_level=shape!=1;
        for(int path=0;path<(horizontal ? 3 : 4);path++) {
          for(bool on:{false,true}) {
            ApplianceAuto hub; init(hub,Profile::TAI_AC);
            hub.state_.value_valid[flag]=has_flag;hub.state_.values[flag]=0;
            hub.state_.value_valid[level]=has_level;hub.state_.values[level]=0;
            if(known) {
              set_caps(hub,{});
              if(has_flag) hub.capabilities_.present[flag]=hub.capabilities_.writable[flag]=1;
              if(has_level) hub.capabilities_.present[level]=hub.capabilities_.writable[level]=1;
            }
            if(path==0) CHECK(hub.portal_control(horizontal ? "horizontal" : "vertical",-1,on));
            if(path==1) hub.request_swing(horizontal,on);
            if(path==2) {
              TestServiceSwitch entity;entity.set_parent(&hub);entity.set_service(flag);
              entity.set_profile(uint8_t(EntityProfile::TAI_AC));entity.write_state(on);
            }
            if(path==3) {
              hub.native_matter_.started=true;hub.matter_vertical_swing(on ? 2 : 0);
            }
            expect_swing_commands(hub,horizontal,on,has_flag,has_level,default_stop);
          }
        }
      }
    }
    // Once a stationary angle is seen, stop returns to that angle after any
    // number of moving/zero reports; it must not forget the last positive one.
    for(int position:{1,3,5}) {
      ApplianceAuto hub;init(hub,Profile::TAI_AC);set_caps(hub,{level});
      State s=hub.state_;s.value_valid[level]=1;s.values[level]=position;
      hub.publish_state_(s);
      s.values[level]=0;hub.publish_state_(s);hub.publish_state_(s);
      CHECK(hub.portal_control(horizontal ? "horizontal" : "vertical",-1,0));
      expect_swing_commands(hub,horizontal,false,false,true,position);
    }
    // Capability write flags override the legacy fallback, including cases
    // where telemetry exists but both services are explicitly read-only.
    for(int shape=0;shape<3;shape++) {
      ApplianceAuto hub;init(hub,Profile::TAI_AC);
      hub.state_.value_valid[flag]=hub.state_.value_valid[level]=1;
      if(shape==0) set_caps(hub,{}, {flag,level});
      if(shape==1) set_caps(hub,{level},{flag});
      if(shape==2) set_caps(hub,{flag},{level});
      const auto generation=hub.generation_.load();
      if(shape==0) {
        reject(hub,horizontal ? "horizontal" : "vertical",-1,1);
        hub.request_swing(horizontal,true);
        TestServiceSwitch entity;entity.set_parent(&hub);entity.set_service(flag);entity.write_state(true);
        CHECK(hub.commands_.empty() && hub.generation_.load()==generation);
      } else {
        CHECK(hub.portal_control(horizontal ? "horizontal" : "vertical",-1,1));
        expect_swing_commands(hub,horizontal,true,shape==2,shape==1,default_stop);
      }
    }
  }
  puts("PASS: actual swing control selects flag/angle capabilities; angle-only never writes flag; stop restores last positive angle; read-only rejects");

  // The level service is authoritative if a flag and level disagree. Verify
  // the actual native entities, Matter report and HTTP snapshot all agree.
  for(int shape=0;shape<3;shape++) {
    for(bool vertical:{false,true}) for(bool horizontal:{false,true}) {
      ApplianceAuto hub;init(hub,Profile::TAI_AC);
      set_caps(hub,{});
      TestServiceSwitch vs,hs;vs.set_service(14);hs.set_service(16);
      vs.set_profile(uint8_t(EntityProfile::TAI_AC));hs.set_profile(uint8_t(EntityProfile::TAI_AC));
      hub.service_switches_={&vs,&hs};
      State s=hub.state_;
      for(int axis=0;axis<2;axis++) {
        const int flag=axis ? 16 : 14, level=flag+1;const bool moving=axis ? horizontal : vertical;
        if(shape!=0) {
          s.value_valid[flag]=1;s.values[flag]=shape==2 ? !moving : moving;
          hub.capabilities_.present[flag]=hub.capabilities_.writable[flag]=1;
        }
        if(shape!=1) {
          s.value_valid[level]=1;s.values[level]=moving ? 0 : 3;
          hub.capabilities_.present[level]=hub.capabilities_.writable[level]=1;
        }
      }
      hub.publish_state_(s);
      CHECK(vs.state==vertical && hs.state==horizontal);
      const auto swing=vertical ? (horizontal ? CLIMATE_SWING_BOTH : CLIMATE_SWING_VERTICAL) : (horizontal ? CLIMATE_SWING_HORIZONTAL : CLIMATE_SWING_OFF);
      CHECK(hub.native_climate_.swing_mode==swing);
      hub.report_matter_(s,hub.generation_.load(),24,24);
      CHECK(esp_matter::data_model::provider::ac_server.rock.Has(chip::app::Clusters::FanControl::RockBitmap::kRockUpDown)==vertical);
      CHECK(snapshot_value(hub,"vertical_swing")==std::to_string(vertical));
      CHECK(snapshot_value(hub,"horizontal_swing")==std::to_string(horizontal));
      CHECK(snapshot_value(hub,"vertical_swing_available")=="true");
      CHECK(snapshot_value(hub,"horizontal_swing_available")=="true");
      CHECK(snapshot_value(hub,"supported_services")== (shape==0 ? "[15,17]" : shape==1 ? "[14,16]" : "[14,15,16,17]"));
      CHECK(snapshot_value(hub,"writable_services")==snapshot_value(hub,"supported_services"));
    }
  }
  {
    ApplianceAuto hub;init(hub,Profile::TAI_AC);
    CHECK(snapshot_value(hub,"vertical_swing")=="null");
    CHECK(snapshot_value(hub,"horizontal_swing")=="null");
    CHECK(snapshot_value(hub,"supported_services")=="null");
    set_caps(hub,{}, {14,15,16,17});
    CHECK(snapshot_value(hub,"vertical_swing_available")=="false");
    CHECK(snapshot_value(hub,"horizontal_swing_available")=="false");
    CHECK(snapshot_value(hub,"supported_services")=="[14,15,16,17]");
    CHECK(snapshot_value(hub,"writable_services")=="[]");
  }
  for(auto swing:{CLIMATE_SWING_OFF,CLIMATE_SWING_VERTICAL,CLIMATE_SWING_HORIZONTAL,CLIMATE_SWING_BOTH}) {
    ApplianceAuto hub;init(hub,Profile::TAI_AC);set_caps(hub,{15,17});
    CHECK(hub.native_climate_.traits().swings.size()==4);
    esphome::climate::ClimateCall call;call.swing=swing;
    hub.native_climate_.control(call);
    CHECK(hub.commands_.size()==2);
    CHECK(hub.commands_[0]==tai_request(1,0x8f,swing==CLIMATE_SWING_VERTICAL || swing==CLIMATE_SWING_BOTH ? 0 : 1));
    CHECK(hub.commands_[1]==tai_request(1,0x91,swing==CLIMATE_SWING_HORIZONTAL || swing==CLIMATE_SWING_BOTH ? 0 : 3));
  }
  {
    ApplianceAuto hub;init(hub,Profile::S21_AC);CHECK(hub.native_climate_.traits().swings.empty());
  }
  for(Profile p:{Profile::GREE_AC,Profile::MIDEA_AC}) {
    ApplianceAuto hub;init(hub,p);
    hub.state_.value_valid[14]=hub.state_.value_valid[16]=1;
    CHECK(hub.native_climate_.traits().swings.size()==4);
    esphome::climate::ClimateCall call;call.mode=CLIMATE_MODE_DRY;call.swing=CLIMATE_SWING_BOTH;
    call.fan=CLIMATE_FAN_AUTO;call.target=23.0f;
    hub.native_climate_.control(call);
    auto c=hub.ac_bus_.pending;
    CHECK(c.power==1&&c.mode==8&&c.target==23&&c.fan==0&&c.vertical==1&&c.horizontal==1);
    hub.ac_bus_.pending={};
    hub.native_matter_.started=true;
    hub.state_.values[14]=1;hub.state_.speed=0;
    hub.publish_state_(hub.state_);
    auto &server=esp_matter::data_model::provider::ac_server;
    CHECK(server.mode==FC::FanModeEnum::kLow && server.rock.Has(FC::RockBitmap::kRockUpDown));
    hub.apple_fan_compat_.store(false);
    hub.publish_state_(hub.state_);
    CHECK(server.mode==FC::FanModeEnum::kAuto&&server.rock.Has(FC::RockBitmap::kRockUpDown));
    hub.matter_fan_mode(5);CHECK(hub.ac_bus_.pending.power==-1&&hub.ac_bus_.pending.fan==0);
    hub.matter_vertical_swing(0);CHECK(hub.ac_bus_.pending.vertical==0);
    hub.matter_fan_mode(0);CHECK(hub.ac_bus_.pending.power==0&&hub.ac_bus_.pending.fan==-1);
    CHECK(!hub.portal_control("service",30,1));
    hub.ac_bus_.pending={};hub.ac_bus_.g.short_poll=true;
    hub.state_.ac_mode=p==Profile::GREE_AC?Mode::DRY:Mode::AUTO;
    CHECK(!hub.portal_control("fan",-1,3)&&!hub.ac_bus_.pending.any());
    CHECK(hub.portal_control("fan",-1,p==Profile::GREE_AC?1:0));
  }
  puts("PASS Gree/Midea: HA mode/target/Auto/both swings; Matter Rock, Auto and Off");
  puts("PASS: actual HA climate/switch, Matter and HTTP snapshot report consistent angle/flag swing; native climate controls both axes");

  // Beeper protocol values are inverted for AC 30 and DH 24 only. HTTP keeps
  // raw service values; the portal renderer and HA entity normalize them.
  for(Profile profile:{Profile::TAI_AC,Profile::TAI_DEHUM}) {
    const int service=profile==Profile::TAI_AC ? 30 : 24;
    for(bool logical:{false,true}) {
      const int raw=logical ? 0 : 1;
      ApplianceAuto hub;init(hub,profile);set_caps(hub,{service});
      CHECK(hub.portal_control("service",service,logical));
      CHECK(hub.commands_.size()==1 && hub.commands_.front()==tai_request(profile==Profile::TAI_AC ? 1 : 4,0x80|service,raw));
      TestServiceSwitch entity;entity.set_parent(&hub);entity.set_service(service);
      entity.set_profile(uint8_t(profile==Profile::TAI_AC ? EntityProfile::TAI_AC : EntityProfile::TAI_DEHUM));
      hub.service_switches_={&entity};hub.commands_.clear();entity.write_state(logical);
      CHECK(hub.commands_.size()==1 && hub.commands_.front()==tai_request(profile==Profile::TAI_AC ? 1 : 4,0x80|service,raw));
      State s=hub.state_;s.value_valid[service]=1;s.values[service]=raw;hub.publish_state_(s);
      CHECK(entity.state==logical && entity.published==1);
      CHECK(snapshot_value(hub,std::to_string(service),true)==std::to_string(raw));
      CHECK(service_switch_on(profile,service,raw)==logical);
      s.value_valid[service]=0;hub.publish_state_(s);
      CHECK(snapshot_value(hub,std::to_string(service),true)=="null");
      CHECK(entity.published==1); // Unknown is not fabricated as OFF/ON.
      set_caps(hub,{}, {service});
      reject(hub,"service",service,logical);entity.write_state(logical);
      CHECK(hub.commands_.empty());
    }
    const int ordinary=profile==Profile::TAI_AC ? 24 : 8;
    for(bool logical:{false,true}) {
      ApplianceAuto hub;init(hub,profile);
      TestServiceSwitch entity;entity.set_parent(&hub);entity.set_service(ordinary);
      entity.set_profile(uint8_t(profile==Profile::TAI_AC ? EntityProfile::TAI_AC : EntityProfile::TAI_DEHUM));
      entity.write_state(logical);
      CHECK(hub.commands_.front()==tai_request(profile==Profile::TAI_AC ? 1 : 4,0x80|ordinary,logical));
      entity.publish_value(logical);CHECK(entity.state==logical);
    }
  }
  puts("PASS: AC30/DH24 beeper logical read/write roundtrip; HTTP raw values retained; ordinary switches not inverted; read-only rejected");

  for (Profile profile:{Profile::TAI_AC,Profile::S21_AC,Profile::TAI_DEHUM}) {
    ApplianceAuto hub; init(hub,profile); hub.allowed_=false;
    reject(hub,"fan",-1,0); reject(hub,"fan",-1,1); reject(hub,"power",-1,1);
    hub.request_fan(0); hub.request_climate(-1,NAN,0);
    hub.matter_fan_mode(5); hub.matter_fan_speed(1); hub.matter_fan_percent(80);
    CHECK(hub.commands_.empty());
  }
  ApplianceAuto unknown; reject(unknown,"fan",-1,0); reject(unknown,"power",-1,1);
  puts("PASS: offline and unidentified devices reject control writes");

  using FCMode=chip::app::Clusters::FanControl::FanModeEnum;
  auto &ac_server=esp_matter::data_model::provider::ac_server;
  auto &dh_server=esp_matter::data_model::provider::dh_server;
  // Prove the SDK fake reproduces the coupling behind the original bug.
  ac_server={}; ac_server.SetFanMode(FCMode::kAuto);
  CHECK(ac_server.mode==FCMode::kAuto && ac_server.speed_setting.IsNull());
  ac_server.SetSpeedSetting(chip::app::DataModel::MakeNullable<uint8_t>(0));
  CHECK(ac_server.mode==FCMode::kOff);
  for (Profile profile:{Profile::TAI_AC,Profile::S21_AC}) {
    for (bool power:{false,true}) {
      ApplianceAuto hub; init(hub,profile,power); hub.state_.speed=0; ac_server={};
      hub.apple_fan_compat_.store(false);
      hub.report_matter_(hub.state_,hub.generation_.load(),24,24);
      CHECK(ac_server.mode==(power ? FCMode::kAuto : FCMode::kOff));
      CHECK(ac_server.speed_setting.IsNull()==power);
      CHECK(ac_server.speed_writes==(power ? 0 : 1));
      CHECK(ac_server.speed_current==(power?1:0) && ac_server.percent_current==(power?33:0) && !hub.reporting_);
    }
    for (int raw_speed:{1,2,3,4,5}) {
      ApplianceAuto hub; init(hub,profile); hub.state_.speed=raw_speed;
      hub.state_.value_valid[14]=1; hub.state_.values[14]=1; ac_server={};
      hub.report_matter_(hub.state_,hub.generation_.load(),24,24);
      const int speed=raw_speed<=2 ? 1 : raw_speed==3 ? 2 : 3;
      CHECK(int(ac_server.mode)==speed && ac_server.speed_setting.Value()==speed);
      CHECK(ac_server.speed_current==speed && ac_server.percent_current==speed*100/3);
      CHECK(ac_server.rock.Has(chip::app::Clusters::FanControl::RockBitmap::kRockUpDown));
    }
    ApplianceAuto hub; init(hub,profile); ac_server={};
    hub.report_matter_(hub.state_,hub.generation_.load()+1,24,24);
    CHECK(ac_server.mode_writes==0);
    hub.pending_fan_.store(0); hub.report_matter_(hub.state_,hub.generation_.load(),24,24);
    CHECK(ac_server.mode_writes==0);
    hub.pending_fan_.store(-1); hub.pending_swing_.store(1);
    hub.report_matter_(hub.state_,hub.generation_.load(),24,24); CHECK(ac_server.mode_writes==0);
  }
  for (auto profile:{Profile::TAI_AC,Profile::S21_AC,Profile::CN105_AC,Profile::X50_AC,
                    Profile::MHI_AC,Profile::FUJITSU_AC,Profile::GREE_AC,Profile::MIDEA_AC}) {
    ApplianceAuto hub; init(hub,profile); ac_server={};
    CHECK(hub.apple_fan_compat_.load());
    hub.native_matter_.started=true;
    auto report=[&](bool on,int raw) {
      State sample=hub.state_; sample.power=on; sample.speed=raw;
      hub.publish_state_(sample);
      CHECK(hub.state_.speed==raw && hub.state_.power==on && hub.commands_.empty());
      CHECK(!hub.reporting_ && hub.pending_fan_.load()==-1);
      if(!raw) CHECK(hub.native_climate_.fan_mode==CLIMATE_FAN_AUTO);
    };
    report(true,0);
    CHECK(ac_server.mode==FCMode::kLow && ac_server.speed_setting.Value()==1 && ac_server.percent_current==33);
    for(int level:{3,2,1}) {
      report(true,level+1);
      // A stale report must not replace the last confirmed running level.
      State stale=hub.state_;stale.speed=level==1?4:1;
      hub.report_matter_(stale,hub.generation_.load()+1,24,24);
      for(bool compat:{true,false,true}) {
        hub.apple_fan_compat_.store(compat);
        report(true,0);report(true,0);
        CHECK(ac_server.speed_current==level && ac_server.percent_current==level*100/3);
        CHECK(ac_server.speed_setting.IsNull()==!compat);
        CHECK(ac_server.mode==(compat?static_cast<FCMode>(level):FCMode::kAuto));
        if(compat)CHECK(ac_server.speed_setting.Value()==level);
        report(false,0);
        CHECK(ac_server.mode==FCMode::kOff && !ac_server.speed_current && !ac_server.percent_current);
        CHECK(!ac_server.speed_setting.IsNull() && !ac_server.speed_setting.Value());
      }
    }
  }
  puts("PASS: 8 AC profiles preserve appliance Auto, Apple slider and native Auto, previous nonzero levels, Off and stale reports");
  for (int speed=0;speed<=4;speed++) {
    ApplianceAuto hub; init(hub,Profile::TAI_DEHUM,speed!=0); hub.state_.speed=speed; dh_server={};
    hub.report_matter_(hub.state_,hub.generation_.load(),24,24);
    CHECK(dh_server.speed_setting.Value()==speed && dh_server.speed_current==speed);
    CHECK(dh_server.percent_current==speed*25);
  }
  {
    ApplianceAuto hub; init(hub,Profile::TAI_DEHUM,true); dh_server={};
    State s=hub.state_; s.power=true; s.speed=0; s.values[14]=0; s.value_valid[14]=true;
    hub.native_dh_fan_.speed=0;
    hub.publish_state_(s);
    CHECK(hub.native_dh_fan_.state && hub.native_dh_fan_.speed==1);
    CHECK(hub.state_.power && hub.state_.speed==0 && hub.commands_.empty());
    hub.report_matter_(hub.state_,hub.generation_.load(),24,24);
    CHECK(dh_server.speed_setting.Value()>0 && dh_server.percent_current>0);
    s.speed=3;s.values[14]=3;hub.publish_state_(s);
    s.speed=0;s.values[14]=0;hub.publish_state_(s);
    CHECK(hub.state_.speed==0 && hub.native_dh_fan_.state && hub.native_dh_fan_.speed==3);
  }
  puts("PASS: actual Matter report keeps AC Auto nullable, DH Auto powered, fixed speeds, swing and stale-report gate");

  // Exercise actual AutoFan traits/control and actual publish_state_ together.
  for (Profile profile:{Profile::TAI_AC,Profile::S21_AC,Profile::TAI_DEHUM}) {
    ApplianceAuto hub; init(hub,profile);
    auto &native=profile==Profile::TAI_DEHUM ? hub.native_dh_fan_ : hub.native_ac_fan_;
    const int max=profile==Profile::TAI_DEHUM ? 4 : 3;
    CHECK(native.get_traits().supported_speed_count()==max);
    for (int speed=1;speed<=max;speed++) {
      State state=hub.state_;
      state.speed=profile==Profile::TAI_DEHUM ? speed :
          profile==Profile::TAI_AC ? speed+1 : speed==1 ? 1 : speed==2 ? 3 : 5;
      hub.publish_state_(state);
      CHECK(native.state && native.speed==speed);
      hub.commands_.clear(); esphome::fan::FanCall call; call.speed=native.speed; native.control(call);
      if (profile==Profile::S21_AC) {
        const uint8_t speeds[]{0,'3','5','7'};
        CHECK(hub.commands_.back()==s21_request('D','1',{'1','3',76,speeds[speed]}));
      } else {
        CHECK(hub.commands_.front()==tai_request(profile==Profile::TAI_DEHUM ? 4 : 1,
          profile==Profile::TAI_DEHUM ? 0x8e : 0x82,profile==Profile::TAI_DEHUM ? speed : speed+1));
      }
    }
    hub.commands_.clear(); esphome::fan::FanCall off; off.state=false; off.speed=2;
    native.control(off); expect_off(hub);
  }
  puts("PASS: actual native fan state/control roundtrip uses AC three-speed and DH four-speed traits");

  auto frame=[](std::initializer_list<uint8_t> bytes){
    std::vector<uint8_t> result(bytes); result[0]=result.size()+1;
    result.push_back(xor_sum(result.data(),result.size())); return result;
  };
  const auto air=frame({0,0,8,0,0,1,1,0,0,2,0,3,3,0,24,4,0,26,40,4,210});
  const auto deh=frame({0,0,8,0,0,1,14,0,3,10,0,1});
  const auto basic=s21_request('G','1',{'1','3',76,'5'});
  State parsed;
  CHECK(tai_identity({6,0,4,0,1,3})==Profile::TAI_AC);
  CHECK(tai_identity({6,0,4,0,4,6})==Profile::TAI_DEHUM);
  CHECK(tai_identity(tai_request(0,4))==Profile::UNKNOWN);
  const std::vector<uint8_t> identity{6,0,4,0,1,3};
  for (size_t length=0;length<identity.size();length++) {
    auto broken=identity; broken.resize(length); CHECK(tai_identity(broken)==Profile::UNKNOWN);
  }
  for (size_t index=0;index<identity.size();index++) {
    auto broken=identity; broken[index]^=1; CHECK(tai_identity(broken)==Profile::UNKNOWN);
  }
  CHECK(tai_identity(frame({0,0,4,0,2}))==Profile::UNKNOWN);
  CHECK(tai_state(air,Profile::TAI_AC,parsed));
  CHECK(parsed.power && parsed.mode==Mode::COOL && parsed.speed==3 && parsed.target==24);
  CHECK(parsed.value_valid[40] && parsed.values[40]==1234);
  AutoServiceSensor energy; energy.set_service(40); energy.set_divisor(10);
  ApplianceAuto ahub; init(ahub,Profile::TAI_AC); ahub.service_sensors_.push_back(&energy);
  ahub.publish_state_(parsed); CHECK(std::fabs(energy.state-123.4f)<0.0001f);
  State updated;
  CHECK(tai_update(frame({0,0,8,4,0,27}),Profile::TAI_AC,parsed,updated));
  ahub.publish_state_(updated);CHECK(std::fabs(energy.state-123.4f)<0.0001f);
  CHECK(snapshot_value(ahub,"energy_raw")=="1234");
  CHECK(tai_update(frame({0,0,8,40,255,255}),Profile::TAI_AC,updated,updated));
  ahub.publish_state_(updated);CHECK(std::isnan(energy.state));
  CHECK(snapshot_value(ahub,"energy_raw")=="null");
  CHECK(tai_update(frame({0,0,8,40,0,100}),Profile::TAI_AC,updated,updated));
  ahub.publish_state_(updated);CHECK(energy.state==10.0f);
  AutoServiceBinarySensor tank; tank.set_service(10);
  ApplianceAuto dhub; init(dhub,Profile::TAI_DEHUM); dhub.service_binary_sensors_.push_back(&tank);
  CHECK(tai_state(deh,Profile::TAI_DEHUM,parsed)); CHECK(parsed.value_valid[10] && parsed.values[10]==1);
  dhub.publish_state_(parsed); CHECK(tank.known && tank.state);
  CHECK(snapshot_value(dhub,"tank_full")=="1");
  CHECK(tai_update(frame({0,0,8,14,0,2}),Profile::TAI_DEHUM,parsed,updated));
  dhub.publish_state_(updated); CHECK(tank.known && tank.state);
  CHECK(tai_state(frame({0,0,8,0,0,1,14,0,3,10,0,0}),Profile::TAI_DEHUM,parsed));
  dhub.publish_state_(parsed); CHECK(tank.known && !tank.state);
  CHECK(snapshot_value(dhub,"tank_full")=="0");
  CHECK(tai_state(frame({0,0,8,0,0,1,14,0,3,10,255,255}),Profile::TAI_DEHUM,parsed));
  CHECK(!parsed.value_valid[10]);
  dhub.publish_state_(parsed);CHECK(!tank.known);
  CHECK(snapshot_value(dhub,"tank_full")=="null");
  CHECK(tai_update(frame({0,0,8,10,0,1}),Profile::TAI_DEHUM,parsed,updated));
  dhub.publish_state_(updated);CHECK(tank.known && tank.state);
  CHECK(!tai_state(frame({0,0,8,0,0,1,14,0,3,10,0,1,10,0,0}),Profile::TAI_DEHUM,parsed));
  CHECK(!tai_state(air,Profile::TAI_DEHUM,parsed)); CHECK(!tai_state(deh,Profile::TAI_AC,parsed));
  for (const auto &valid:{air,deh,basic}) {
    for (size_t length=0;length<valid.size();length++) {
      auto broken=valid; broken.resize(length);
      CHECK(!tai_state(broken,Profile::TAI_AC,parsed)); CHECK(!tai_state(broken,Profile::TAI_DEHUM,parsed));
      CHECK(!s21_state(broken,parsed));
    }
    for (size_t index=0;index<valid.size();index++) {
      auto broken=valid; broken[index]^=1;
      CHECK(!tai_state(broken,Profile::TAI_AC,parsed)); CHECK(!tai_state(broken,Profile::TAI_DEHUM,parsed));
      CHECK(!s21_state(broken,parsed));
    }
  }
  CHECK(s21_state(basic,parsed) && parsed.speed==3 && parsed.target==24 && parsed.power);
  CHECK(!s21_state(s21_request('G','1',{'2','3',76,'5'}),parsed));
  CHECK(!s21_state(s21_request('G','1',{'1','9',76,'5'}),parsed));
  CHECK(!s21_state(s21_request('G','1',{'1','3',76,'Z'}),parsed));
  uint32_t rng=42;
  for (int count=0;count<100000;count++) {
    std::vector<uint8_t> noise(count%260);
    for (auto &byte:noise){rng=rng*1664525+1013904223; byte=rng>>24;}
    tai_identity(noise); tai_text(noise,5); tai_state(noise,Profile::TAI_AC,parsed);
    tai_state(noise,Profile::TAI_DEHUM,parsed); s21_state(noise,parsed);
  }
  puts("PASS: actual protocol identity/checksum/truncation/duplicate validation; 100000 noise packets; tank/energy entity roundtrip");
  puts("PASS: optional telemetry retained on deltas; explicit unknown clears HA sensor/tank + HTTP values and valid reports recover");
}
'''


def make_harness(components):
    root = components / "appliance_auto"
    source = (root / "appliance_auto.cpp").read_text(encoding="utf-8")
    names = ["fujitsu_control_", "x50_control_mode_", "OnFanDriveStateChanged", "enqueue_", "request_fan", "request_power", "request_climate", "request_service", "request_swing", "matter_fan_mode", "matter_fan_percent", "matter_fan_speed", "matter_vertical_swing", "portal_control", "report_matter_", "publish_state_", "publish_service_entities_", "snapshot_"]
    if "ApplianceAuto::validate_portal_control_" in source:
        names.append("validate_portal_control_")
    methods = [extract_method(source, name) for name in names]
    declarations = []
    for method in methods:
        declaration = method.split("{", 1)[0].replace("ApplianceAuto::", "").strip()
        if "request_climate(" in declaration:
            declaration = re.sub(r"int\s+fan\s*\)", "int fan=-1)", declaration)
        declarations.append("  " + declaration + ";")
    protocol = (root / "protocol.h").read_text(encoding="utf-8").replace("#pragma once", "")
    semantics = (root / "service_semantics.h").read_text(encoding="utf-8").replace("#pragma once", "").replace('#include "protocol.h"', "")
    header = (root / "appliance_auto.h").read_text(encoding="utf-8")
    enum = re.search(r"enum class EntityProfile[^;]+;", header)[0]
    entities = [enum]
    for name in ("AutoFan", "AutoClimate", "AutoServiceSwitch", "AutoServiceSensor", "AutoServiceBinarySensor"):
        entities.append(re.search(r"^class " + name + r" :.*?^\};", header, re.M | re.S)[0])
    entities.append(re.search(r"^struct StoredProfile \{.*?^\};", header, re.M | re.S)[0])
    stub = STUB.replace("__DECLARATIONS__", "\n".join(declarations)).replace("__ENTITY_CLASSES__", "\n".join(entities))
    for marker, signature in (("__NATIVE_MODE__", "static ClimateMode native_mode("), ("__FROM_NATIVE__", "static int from_native("), ("__QUOTE__", "static std::string quote(")):
        start = source.index(signature)
        end = source.index("\n}", start) + 2
        stub = stub.replace(marker, source[start:end])
    entity_methods = [extract_method(source, method, entity) for entity, method in (
        ("AutoFan", "control"), ("AutoClimate", "control"), ("AutoClimate", "traits"), ("AutoServiceSwitch", "write_state"))]
    cn = (root / "cn105_protocol.h").read_text().replace("#pragma once", "").replace('#include "protocol.h"', "")
    x50 = (root / "x50_protocol.h").read_text(encoding="utf-8").replace("#pragma once", "").replace('#include "protocol.h"', "")
    spi = (root / "mhi_protocol.h").read_text(encoding="utf-8").replace("#pragma once","").replace('#include "protocol.h"', "")
    spi += """
namespace esphome::appliance_auto::mhi {
Command queued;
Sample injected;
bool clock_present=false;
void submit(Command c){queued.merge(c);}
void passive(){}
bool latest(Sample &s){s=injected;injected={};return s.bytes!=0;}
bool clock_recent(uint32_t){return clock_present;}
}
"""
    fu = (root / "fujitsu_protocol.h").read_text(encoding="utf-8").replace("#pragma once","").replace('#include "service_semantics.h"', "")
    gm = ""
    for name in ("gree_protocol.h", "midea_protocol.h", "ac_uart.h"):
        gm += "\n" + re.sub(r'^#(?:pragma once|include ".*?")$', "", (root / name).read_text(encoding="utf8"), flags=re.M)
    return PREFIX + protocol + semantics + cn + x50 + spi + fu + gm + SDK + stub + "\n\n".join(methods + entity_methods) + TESTS


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("components", nargs="?", type=Path, default=Path(__file__).resolve().parents[1] / "universal_c6_components")
    parser.add_argument("--emit-cpp", type=Path, help="Write standalone C++ harness instead of compiling locally")
    parser.add_argument("--compiler", default="g++", help="C++ compiler (default: g++)")
    args = parser.parse_args()
    check_html(args.components)
    check_endpoint_features(args.components)
    harness = make_harness(args.components)
    if args.emit_cpp:
        args.emit_cpp.write_text(harness, encoding="utf-8")
        print(f"WROTE: {args.emit_cpp} (compile and execute it to complete command-path checks)")
        return
    compiler = shutil.which(args.compiler)
    if not compiler:
        parser.error(f"Compiler {args.compiler!r} unavailable; use --emit-cpp PATH and compile on the build host")
    with tempfile.TemporaryDirectory(prefix="alefa-fan-regression-") as temporary:
        path = Path(temporary)
        cpp, executable = path / "fan-regression.cpp", path / "fan-regression"
        cpp.write_text(harness, encoding="utf-8")
        subprocess.run([compiler, "-std=c++17", "-O1", "-g", "-fsanitize=undefined", "-fno-sanitize-recover=all", str(cpp), "-o", str(executable)], check=True)
        subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    main()
