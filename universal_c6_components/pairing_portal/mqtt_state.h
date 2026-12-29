// Stable MQTT schema for confirmed appliance readings only.
#pragma once
#include "../appliance_auto/service_semantics.h"
#include <cmath>
#include <string>

namespace esphome::pairing_portal::mqttcfg {
namespace state_detail {
using appliance_auto::Mode;
using appliance_auto::Profile;

inline const char *protocol(Profile p) {
  switch(p) {
    case Profile::TAI_AC: case Profile::TAI_DEHUM:return "TaiSEIA";
    case Profile::S21_AC:return "Daikin S21";
    case Profile::X50_AC:return "Daikin X50A";
    case Profile::CN105_AC:return "Mitsubishi CN105";
    case Profile::MHI_AC:return "MHI CNS SPI";
    case Profile::FUJITSU_AC:return "Fujitsu TFSXW1";
    case Profile::GREE_AC:return "Gree";
    case Profile::MIDEA_AC:return "Midea";
    default:return "Unknown";
  }
}
inline const char *mode_json(Mode m) {
  switch(m) {
    case Mode::OFF:return "\"off\"";
    case Mode::AUTO:return "\"auto\"";
    case Mode::COOL:return "\"cool\"";
    case Mode::HEAT:return "\"heat\"";
    case Mode::FAN:return "\"fan_only\"";
    case Mode::DRY:return "\"dry\"";
    default:return "null";
  }
}
inline void quote(std::string &json,const std::string &text) {
  constexpr char hex[]="0123456789abcdef";
  json+='"';
  for(unsigned char c:text) {
    if(c<0x20) {
      json+="\\u00";
      json+=hex[c>>4];
      json+=hex[c&15];
    } else {
      if(c=='"' || c=='\\')json+='\\';
      json+=char(c);
    }
  }
  json+='"';
}
inline const char *boolean(int value) {
  return value<0 ? "null" : value ? "true" : "false";
}
inline std::string integer(int value) {
  return value<0 ? "null" : std::to_string(value);
}
// Avoid locale-dependent decimal separators and non-JSON NaN/Inf.
inline std::string temperature(float value) {
  if(!std::isfinite(value) || value < -100.f || value > 150.f)return "null";
  const int n=int(std::lround(value*100));
  const int magnitude=n<0 ? -n : n;
  std::string text=n<0 ? "-" : "";
  text+=std::to_string(magnitude/100);
  if(magnitude%100) {
    text+='.';
    text+=char('0'+magnitude/10%10);
    if(magnitude%10)text+=char('0'+magnitude%10);
  }
  return text;
}
inline int fan(Profile p,int speed) {
  if(p==Profile::TAI_DEHUM)return speed>=0 && speed<=4 ? speed : -1;
  if(p==Profile::FUJITSU_AC && speed==1)return 4;
  if(speed>6)return -1;
  return speed==0 ? 0 : speed<=2 ? 1 : speed==3 ? 2 : 3;
}
}  // namespace state_detail

inline std::string state_json(const std::string &hostname,const std::string &version,
                              appliance_auto::Profile profile,const appliance_auto::State *state) {
  using namespace state_detail;
  const bool ac=appliance_auto::is_ac(profile);
  const bool dh=profile==Profile::TAI_DEHUM;
  const bool online=state && (ac || dh);
  const bool tai=profile==Profile::TAI_AC;
  const auto raw=[&](int id) -> int {
    return online && id>=0 && id<128 && state->value_valid[id] && state->values[id]!=0xffff
        ? int(state->values[id]) : -1;
  };
  const auto percent=[&](int id) {
    int n=dh?raw(id):-1;
    return n<=100?n:-1;
  };
  const auto vane=[&](bool horizontal) {
    if(!online || !ac || profile==Profile::S21_AC || (horizontal && profile==Profile::X50_AC))
      return -1;
    return appliance_auto::swing_state(*state,horizontal);
  };
  const int beep_id=appliance_auto::beeper_service(profile);
  const int beep_raw=raw(beep_id);
  const int beep=beep_raw<0 || beep_raw>1 ? -1 :
      int(appliance_auto::service_switch_on(profile,uint8_t(beep_id),uint16_t(beep_raw)));
  const int energy=tai?raw(40):-1;
  std::string json;
  json.reserve(640);
  json+="{\"name\":";quote(json,hostname);
  json+=",\"version\":";quote(json,version);
  json+=",\"protocol\":\"";json+=protocol(profile);
  json+="\",\"type\":\"";json+=ac?"air_conditioner":dh?"dehumidifier":"unknown";
  json+="\",\"online\":";json+=boolean(online);
  json+=",\"power\":";json+=boolean(online?int(state->power):-1);
  json+=",\"mode\":";json+=online && ac ? mode_json(state->power?state->mode:Mode::OFF) : "null";
  const bool fu_fan=online && profile==Profile::FUJITSU_AC &&
      (state->mode==Mode::FAN || state->fu_mode==Mode::FAN);
  json+=",\"target\":";json+=online && ac && !fu_fan ? temperature(state->target) : "null";
  json+=",\"fan\":";json+=integer(online?state_detail::fan(profile,state->speed):-1);
  json+=",\"vertical\":";json+=boolean(vane(false));
  json+=",\"horizontal\":";json+=boolean(vane(true));
  json+=",\"temperature\":";json+=online && ac ? temperature(state->temperature) : "null";
  json+=",\"humidity\":";json+=integer(percent(7));
  json+=",\"target_humidity\":";json+=integer(percent(3));
  json+=",\"tank_full\":";json+=boolean(dh?raw(10):-1);
  json+=",\"energy_kwh\":";
  if(energy<0)json+="null";
  else {json+=std::to_string(energy/10);json+='.';json+=char('0'+energy%10);}
  json+=",\"beeper\":";json+=boolean(beep);
  json+=",\"services\":{";
  // Match the portal's per-device command vocabulary. These are reported
  // values, not a claim of writability. Missing readings stay null.
  const auto add=[&](int id) {
    if(json.back()!='{')json+=',';
    json+='"';json+=std::to_string(id);json+="\":";
    json+=integer(id==beep_id ? beep : dh && id==3 ? percent(3) : raw(id));
  };
  if(online) {
    if(tai)for(int id:{5,6,8,11,12,18,23,24,26,27,30,32,57})add(id);
    if(dh)for(int id:{1,3,4,8,14,19,20,22,24,41})add(id);
    if(profile==Profile::FUJITSU_AC){add(26);add(27);}
  }
  json+="}}";
  return json;
}
}  // namespace esphome::pairing_portal::mqttcfg
