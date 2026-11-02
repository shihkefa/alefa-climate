// GPL-3.0-or-later. Service semantics follow the pinned tsunglung/taixia
// reference. Capability words remain opaque; they are not universal ranges.
#pragma once
#include "protocol.h"

namespace esphome::appliance_auto {
struct ServiceCapabilities {
  bool known{false};
  std::array<uint8_t,128> present{}, writable{};
  std::array<uint16_t,128> words{};
};
inline bool tai_capabilities(const std::vector<uint8_t> &f, ServiceCapabilities &out) {
  if (f.size() < 5 || f.size() > 200 || f[0] != f.size() || xor_sum(f.data(), f.size()) != 0)
    return false;
  // Standard SA=0 / READ_SERVICES=7 and Panasonic's headerless triplet list.
  const bool standard = f.size() >= 7 && f[1] == 0 && f[2] == 7;
  const size_t start = standard ? 3 : 1;
  if ((f.size() - start - 1) % 3 != 0) return false;
  ServiceCapabilities next;
  for (size_t i = start; i + 2 < f.size() - 1; i += 3) {
    const uint8_t id = f[i] & 0x7f;
    if (next.present[id]) return false;
    next.present[id] = 1;
    next.writable[id] = (f[i] & 0x80) != 0;
    next.words[id] = (uint16_t(f[i+1]) << 8) | f[i+2];
  }
  // Every supported appliance has a power service; reject unrelated valid
  // frames instead of treating a different response as a capability list.
  if (!next.present[0]) return false;
  next.known = true;
  out = next;
  return true;
}
inline bool beeper_inverted(Profile profile, uint8_t service) {
  return (profile == Profile::TAI_AC && service == 30) ||
         (profile == Profile::TAI_DEHUM && service == 24);
}
inline bool service_switch_on(Profile profile, uint8_t service, uint16_t raw) {
  return beeper_inverted(profile, service) ? raw == 0 : raw != 0;
}
inline uint16_t service_switch_raw(Profile profile, uint8_t service, bool on) {
  return beeper_inverted(profile, service) ? (on ? 0 : 1) : (on ? 1 : 0);
}
inline uint8_t beeper_service(Profile profile) {
  return profile==Profile::TAI_AC ? 30 : profile==Profile::TAI_DEHUM ? 24 : 0xff;
}
inline bool beeper_writable(Profile profile,const State &state,const ServiceCapabilities &caps) {
  const uint8_t id=beeper_service(profile);
  if(id==0xff)return false;
  if(caps.known)return caps.present[id]&&caps.writable[id];
  // Legacy devices without a service list must first report a valid boolean.
  return state.value_valid[id]&&state.values[id]<=1;
}
// The LEVEL service is authoritative when present: 0 means moving, while
// a positive angle means a stationary vane. It is not a boolean 0/1 flag.
inline int swing_state(const State &s, bool horizontal) {
  const uint8_t flag = horizontal ? 16 : 14, level = flag + 1;
  if (s.value_valid[level]) return s.values[level] == 0 ? 1 : 0;
  if (s.value_valid[flag]) return s.values[flag] != 0 ? 1 : 0;
  return -1;
}
inline bool service_writable(const State &s, const ServiceCapabilities &caps, uint8_t id) {
  if (id >= 128) return false;
  if (caps.known) return caps.present[id] && caps.writable[id];
  // Legacy devices may not implement READ_SERVICES; a known status value is
  // the fallback for the explicit writable services configured in our YAML.
  return s.value_valid[id] != 0;
}
inline Mode remembered_mode(Profile profile, const State &s) {
  if (s.mode != Mode::OFF) return s.mode;
  if (profile == Profile::TAI_AC && s.value_valid[1] && s.values[1] <= 4) {
    const Mode map[]{Mode::COOL,Mode::DRY,Mode::FAN,Mode::AUTO,Mode::HEAT};
    return map[s.values[1]];
  }
  if (profile == Profile::S21_AC) {
    switch (s.s21_raw[1]) {
      case '0': case '1': case '7': return Mode::AUTO;
      case '2': return Mode::DRY;
      case '3': return Mode::COOL;
      case '4': return Mode::HEAT;
      case '6': return Mode::FAN;
    }
  }
  return Mode::COOL;
}
} // namespace esphome::appliance_auto
