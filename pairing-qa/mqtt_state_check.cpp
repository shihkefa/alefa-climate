// Exercise only the production state serializer. No network or device access.
#include "../universal_c6_components/pairing_portal/mqtt_state.h"
#include "../universal_c6_components/pairing_portal/mqtt_settings.h"
#include <cassert>
#include <cstdio>
#include <limits>
using namespace esphome::appliance_auto;
using namespace esphome::pairing_portal::mqttcfg;
std::string report(Profile p,const State *s) {
  auto json=state_json("alefa-climate-123456","0.7.4",p,s);
  assert(json.size()<768 && json.substr(json.size()-2)=="}}");
  for(auto forbidden:{"password","manual_code","ssid","username","identity","\"ip\"","nan","inf","token","watts"})
    assert(json.find(forbidden)==std::string::npos);
  return json;
}
void field(const std::string &json,const std::string &key,const std::string &value) {
  auto token="\""+key+"\":";
  size_t i=json.find(token);
  assert(i!=std::string::npos && json.find(token,i+1)==std::string::npos);
  i+=token.size();
  assert(json.compare(i,value.size(),value)==0);
  assert(json[i+value.size()]==',' || json[i+value.size()]=='}');
}
void give(State &s,int id,int value) {
  s.value_valid[id]=1;
  s.values[id]=value;
}
int main() {
  auto offline=report(Profile::TAI_AC,nullptr);
  assert(offline==R"({"name":"alefa-climate-123456","version":"0.7.4","protocol":"TaiSEIA","type":"air_conditioner","online":false,"power":null,"mode":null,"target":null,"fan":null,"vertical":null,"horizontal":null,"temperature":null,"humidity":null,"target_humidity":null,"tank_full":null,"energy_kwh":null,"beeper":null,"services":{}})");
  State s;
  s.power=true;s.mode=Mode::COOL;s.speed=3;s.target=24.5f;s.temperature=-0.25f;
  give(s,30,0);give(s,14,1);give(s,15,3);give(s,16,0);give(s,17,0);give(s,40,1234);
  give(s,6,440);give(s,3,55);give(s,24,1);give(s,7,72);give(s,10,1);give(s,127,12);
  auto ac=report(Profile::TAI_AC,&s);
  assert(ac==R"({"name":"alefa-climate-123456","version":"0.7.4","protocol":"TaiSEIA","type":"air_conditioner","online":true,"power":true,"mode":"cool","target":24.5,"fan":2,"vertical":false,"horizontal":true,"temperature":-0.25,"humidity":null,"target_humidity":null,"tank_full":null,"energy_kwh":123.4,"beeper":true,"services":{"5":null,"6":440,"8":null,"11":null,"12":null,"18":null,"23":null,"24":1,"26":null,"27":null,"30":1,"32":null,"57":null}})");
  give(s,40,65534);give(s,30,1);s.temperature=23.56f;
  ac=report(Profile::TAI_AC,&s);
  field(ac,"energy_kwh","6553.4");field(ac,"beeper","false");field(ac,"30","0");
  field(ac,"temperature","23.56");
  give(s,40,0);give(s,30,2);s.temperature=std::numeric_limits<float>::infinity();s.target=NAN;
  ac=report(Profile::TAI_AC,&s);
  field(ac,"energy_kwh","0.0");field(ac,"target","null");field(ac,"temperature","null");
  field(ac,"beeper","null");field(ac,"30","null");
  give(s,40,0xffff);field(report(Profile::TAI_AC,&s),"energy_kwh","null");
  auto unknown=report(Profile::UNKNOWN,&s);
  assert(unknown==report(Profile::UNKNOWN,nullptr));
  field(unknown,"type","\"unknown\"");field(unknown,"protocol","\"Unknown\"");
  s.target=24;s.temperature=26;s.speed=1;
  auto dh=report(Profile::TAI_DEHUM,&s);
  assert(dh==R"({"name":"alefa-climate-123456","version":"0.7.4","protocol":"TaiSEIA","type":"dehumidifier","online":true,"power":true,"mode":null,"target":null,"fan":1,"vertical":null,"horizontal":null,"temperature":null,"humidity":72,"target_humidity":55,"tank_full":true,"energy_kwh":null,"beeper":false,"services":{"1":null,"3":55,"4":null,"8":null,"14":1,"19":null,"20":null,"22":null,"24":0,"41":null}})");
  give(s,24,0);give(s,10,0);give(s,3,101);give(s,7,0);
  dh=report(Profile::TAI_DEHUM,&s);
  field(dh,"beeper","true");field(dh,"24","1");field(dh,"tank_full","false");
  field(dh,"target_humidity","null");field(dh,"3","null");field(dh,"humidity","0");
  give(s,7,100);field(report(Profile::TAI_DEHUM,&s),"humidity","100");
  give(s,7,101);field(report(Profile::TAI_DEHUM,&s),"humidity","null");
  s.value_valid[10]=0;s.value_valid[24]=0;s.power=false;s.speed=0;
  dh=report(Profile::TAI_DEHUM,&s);
  field(dh,"tank_full","null");field(dh,"beeper","null");field(dh,"fan","0");field(dh,"power","false");
  s.power=true;give(s,14,0);give(s,8,1);dh=report(Profile::TAI_DEHUM,&s);
  field(dh,"power","true");field(dh,"fan","0");field(dh,"14","0");field(dh,"8","1");
  for(int i=1;i<=4;++i) {s.speed=i;field(report(Profile::TAI_DEHUM,&s),"fan",std::to_string(i));}
  puts("PASS MQTT state: exact AC, dehumidifier and offline JSON, inverted beepers, level override, sensor ranges, unknown values and kWh");
  s=State{};
  s.power=true;s.speed=1;s.mode=Mode::DRY;s.target=22;
  give(s,14,1);give(s,16,0);give(s,26,1);give(s,27,0);give(s,30,0);give(s,40,400);
  struct Unit {Profile p;const char *name;};
  for(auto unit:{Unit{Profile::S21_AC,"Daikin S21"},Unit{Profile::X50_AC,"Daikin X50A"},
                 Unit{Profile::CN105_AC,"Mitsubishi CN105"},Unit{Profile::MHI_AC,"MHI CNS SPI"},
                 Unit{Profile::FUJITSU_AC,"Fujitsu TFSXW1"},Unit{Profile::GREE_AC,"Gree"},
                 Unit{Profile::MIDEA_AC,"Midea"}}) {
    auto p=unit.p;
    auto json=report(p,&s);
    field(json,"type","\"air_conditioner\"");field(json,"protocol",std::string("\"")+unit.name+"\"");
    field(json,"services",p==Profile::FUJITSU_AC ? R"({"26":1,"27":0})" : "{}");
    field(json,"beeper","null");field(json,"energy_kwh","null");
    field(json,"fan",p==Profile::FUJITSU_AC?"4":"1");
    field(json,"vertical",p==Profile::S21_AC?"null":"true");
    field(json,"horizontal",p==Profile::S21_AC || p==Profile::X50_AC ? "null":"false");
    auto off=report(p,nullptr);
    field(off,"online","false");field(off,"power","null");field(off,"services","{}");
  }
  s.mode=Mode::FAN;field(report(Profile::FUJITSU_AC,&s),"target","null");
  s.value_valid[16]=0;field(report(Profile::MHI_AC,&s),"horizontal","null");
  for(std::string mode:{"off","auto","cool","heat","fan_only","dry"}) {
    Command c;assert(parse_command("mode",mode,c));s.mode=Mode(c.value);s.power=mode!="off";
    field(report(Profile::TAI_AC,&s),"mode","\""+mode+"\"");
  }
  const int normal[]={0,1,1,2,3,3,3};
  for(int i=0;i<=6;++i){s.speed=i;field(report(Profile::TAI_AC,&s),"fan",std::to_string(normal[i]));}
  auto escaped=state_json("room\"1\\\n","x\t",Profile::UNKNOWN,nullptr);
  field(escaped,"name",R"("room\"1\\\u000a")");field(escaped,"version",R"("x\u0009")");
  puts("PASS MQTT state: all protocol names, capability isolation, normalized fan and mode mapping, swing availability and escaping");
}
