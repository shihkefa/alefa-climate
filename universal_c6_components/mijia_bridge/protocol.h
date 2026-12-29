// GPL-3.0-or-later. Serial protocol from the supplied AC module v0.8 document.
// No SDK dependencies: the same parser and codec are exercised by host tests.
#pragma once
#include "../appliance_auto/protocol.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>

namespace esphome::mijia_bridge {
constexpr uint8_t UNCHANGED = 0xff;
using appliance_auto::Mode;
using appliance_auto::Profile;
using appliance_auto::State;

inline uint8_t add8(const uint8_t *data, size_t length) {
  uint8_t sum = 0;
  while (length--) sum = uint8_t(sum + *data++);
  return sum;
}

struct Reply {
  std::array<uint8_t, 8> data{};
  size_t size{0};
  uint32_t first_at{0};
  bool settings() const { return size == 6 || size == 7; }
  bool extended() const { return size == 8 && data[1] == 0xa0; }
  bool network() const { return size == 5 && data[1] == 0xaa; }
};

// There is no sync word in this protocol. Keep at most eight bytes and slide
// after invalid addresses, lengths, opcodes or checksums. Reset at each poll.
class ReplyParser {
 public:
  explicit ReplyParser(uint8_t address = 1) : address_(address) {}
  void set_address(uint8_t address) { address_ = address; reset(); }
  void reset() { size_ = 0; }
  size_t buffered() const { return size_; }
  bool feed(uint8_t byte, Reply &out, uint32_t now = 0) {
    if (size_ == buffer_.size()) discard_();
    times_[size_] = now;
    buffer_[size_++] = byte;
    while (size_) {
      if (buffer_[0] != address_) { discard_(); continue; }
      if (size_ < 2) return false;
      const uint8_t function = buffer_[1];
      const size_t wanted = function == 0xa0 ? 8 : function == 0xaa ? 5 : 7;
      if (function != 0xa0 && function != 0xaa && function != 0 && function != 1 && function != UNCHANGED) {
        discard_(); continue;
      }
      if (size_ >= 3 && ((function == 0xa0 && buffer_[2] != 4) ||
                            (function == 0xaa && buffer_[2] != 1))) {
        discard_(); continue;
      }
      if (size_ < wanted) return false;
      // Prefer a full valid 7-byte reply over an ambiguous 6-byte prefix.
      if (add8(buffer_.data(), wanted - 1) == buffer_[wanted - 1]) return emit_(wanted, out);
      if (wanted == 7 && buffer_[6] == address_ && add8(buffer_.data(), 5) == buffer_[5]) return emit_(6, out);
      discard_();
    }
    return false;
  }
  // Called only after a quiet interval and after draining hardware RX. This
  // avoids consuming six bytes before a fragmented seventh byte is read.
  bool finish_legacy(Reply &out) {
    if (size_ == 6 && buffer_[0] == address_ &&
        (buffer_[1] == 0 || buffer_[1] == 1 || buffer_[1] == UNCHANGED) &&
        add8(buffer_.data(), 5) == buffer_[5]) return emit_(6, out);
    return false;
  }
 protected:
  bool emit_(size_t length, Reply &out) {
    out.data = buffer_; out.size = length; out.first_at = times_[0];
    for (size_t i=length; i<size_; ++i) { buffer_[i-length]=buffer_[i]; times_[i-length]=times_[i]; }
    size_ -= length;
    return true;
  }
  void discard_() {
    for (size_t i = 1; i < size_; ++i) { buffer_[i - 1] = buffer_[i]; times_[i - 1] = times_[i]; }
    if (size_) --size_;
  }
  std::array<uint8_t, 8> buffer_{};
  std::array<uint32_t, 8> times_{};
  size_t size_{0};
  uint8_t address_{1};
};

struct Control {
  int power{-1}, mode{-1}, fan{-1};
  float target{NAN};
  bool ignored_direction{false};
  bool empty() const {
    return power < 0 && mode < 0 && fan < 0 && !std::isfinite(target);
  }
};

inline int decode_mode(uint8_t value) {
  switch (value) {
    case 1: return int(Mode::COOL);
    case 2: return int(Mode::DRY);
    case 4: return int(Mode::FAN);
    case 5: return int(Mode::AUTO);
    case 8: return int(Mode::HEAT);
    default: return -1;
  }
}
inline uint8_t encode_mode(Mode mode) {
  switch (mode) {
    case Mode::COOL: return 1;
    case Mode::DRY: return 2;
    case Mode::FAN: return 4;
    case Mode::AUTO: return 5;
    case Mode::HEAT: return 8;
    default: return UNCHANGED;
  }
}
inline float decode_target(uint8_t value) {
  if (value >= 16 && value <= 32) return float(value);
  if (value >= 42 && value <= 74) return (float(value) - 10) / 2;
  return NAN;
}
inline uint8_t encode_target(float value) {
  if (!std::isfinite(value) || value < 16 || value > 32) return UNCHANGED;
  if (std::fabs(value - std::round(value)) < 0.01f) return uint8_t(std::lround(value));
  const long half = std::lround(value * 2);
  return std::fabs(value * 2 - float(half)) < 0.01f ? uint8_t(half + 10) : UNCHANGED;
}

// The existing bridge exposes Auto / Low / Medium / High. Intermediate fixed
// speeds are normalized to that same model; continuous/special speeds are not
// invented. Zero means fan Auto and must never turn the appliance off.
inline int decode_fan(uint8_t value) {
  if (value == 0) return 0;
  if (value == 1 || value == 2) return 1;
  if (value == 3) return 2;
  if (value == 4 || value == 5) return 3;
  return -1;
}
inline uint8_t encode_fan(uint8_t native_speed) {
  return native_speed == 0 ? 0 : native_speed <= 2 ? 1 : native_speed == 3 ? 3 : 5;
}

// Mijia AC panel has five fixed positions, the D17 DH profile has four.
// Keep the centre position at Medium. Zero selects automatic speed, never Off.
inline int decode_dh_fan(uint8_t value) {
  constexpr int levels[]{0,1,1,2,3,4};
  return value<=5 ? levels[value] : -1;
}
inline uint8_t encode_dh_fan(const State &s) {
  constexpr uint8_t levels[]{0,1,3,4,5};
  return s.value_valid[14] && s.values[14]<=4 ? levels[s.values[14]] : UNCHANGED;
}

inline bool decode_control(const Reply &reply, bool ignore_ac_fields, Control &out, bool dh_fan=false) {
  if (!reply.settings()) return false;
  Control next;
  const auto &b = reply.data;
  if (b[1] != UNCHANGED) {
    if (b[1] > 1) return false;
    next.power = b[1];
  }
  if (next.power == 0) { out = next; return true; }
  if (ignore_ac_fields) {
    // Keep the panel on Dry. No AC target, mode or vane is a DH control.
    if(dh_fan && b[4]!=UNCHANGED)next.fan=decode_dh_fan(b[4]);
    out = next;
    return true;
  }
  if (b[2] != UNCHANGED) {
    next.target = decode_target(b[2]);
    if (!appliance_auto::temperature_valid(next.target)) return false;
  }
  if (b[3] != UNCHANGED) {
    next.mode = decode_mode(b[3]);
    if (next.mode < 0) return false;
  }
  if (b[4] != UNCHANGED) {
    next.fan = decode_fan(b[4]);
    if (next.fan < 0) return false;
  }
  // No documented physical-angle mapping exists between the module and all
  // supported appliance protocols. Keep this field inactive, rather than
  // silently converting a requested angle into a different vane position.
  next.ignored_direction = reply.size == 7 && b[5] != UNCHANGED;
  out = next;
  return true;
}

inline uint8_t reported_mode(Profile profile, const State &state) {
  if (state.mode != Mode::OFF) return encode_mode(state.mode);
  if (appliance_auto::is_gree_midea(profile) && state.ac_mode != Mode::OFF)
    return encode_mode(state.ac_mode);
  if (profile == Profile::FUJITSU_AC && state.fu_mode != Mode::OFF)
    return encode_mode(state.fu_mode);
  if (profile == Profile::TAI_AC && state.value_valid[1] && state.values[1] <= 4) {
    constexpr uint8_t values[]{1, 2, 4, 5, 8};
    return values[state.values[1]];
  }
  if (profile == Profile::S21_AC) {
    switch (state.s21_raw[1]) {
      case '0': case '1': case '7': return 5;
      case '2': return 2;
      case '3': return 1;
      case '4': return 8;
      case '6': return 4;
    }
  }
  if (profile == Profile::X50_AC) {
    switch (state.x50_mode) {
      case 0: return 4; case 1: return 8; case 2: return 1;
      case 3: return 5; case 7: return 2;
    }
  }
  return UNCHANGED;
}

inline std::array<uint8_t, 10> status_frame(uint8_t address, Profile profile, const State *state,
                                            bool dehumidifier_power_only, bool dh_fan=false,
                                            bool show_dh_humidity=true) {
  std::array<uint8_t, 10> frame;
  frame.fill(UNCHANGED); frame[0] = address;
  // The 12G AC panel needs a stable display mode even when the dehumidifier
  // is off or awaiting a fresh readback. Power remains strictly readback-only.
  const bool dh=profile==Profile::TAI_DEHUM && (dehumidifier_power_only || dh_fan);
  if (dh) {
    frame[3] = encode_mode(Mode::DRY);
    // With RH display disabled, replace cached RH on the 12G AC panel
    // with a fixed 25 C. Never insert this placeholder in appliance state.
    if (!show_dh_humidity) frame[5] = 25;
  }
  if (state && (appliance_auto::is_ac(profile) || dh)) {
    frame[1] = state->power ? 1 : 0;
    if(dh && dh_fan)frame[4]=encode_dh_fan(*state);
    // 12G AC panel has no RH field. Display measured RH (TaiSEIA DH service
    // 0x07), never the humidity setpoint (0x03), in ambient temperature.
    if (dh && show_dh_humidity && state->value_valid[7] && state->values[7] <= 100)
      frame[5] = static_cast<uint8_t>(state->values[7]);
    if (appliance_auto::is_ac(profile)) {
      frame[2] = encode_target(state->target);
      frame[3] = reported_mode(profile, *state);
      frame[4] = encode_fan(state->speed);
      if (std::isfinite(state->temperature) && state->temperature >= 0 && state->temperature <= 254)
        frame[5] = uint8_t(std::lround(state->temperature));
    }
  }
  // Fault code, vane angle and packed extension flags have no universal
  // mapping in the appliance driver: FF explicitly denotes unavailable data.
  frame[9] = add8(frame.data(), 9);
  return frame;
}
inline std::array<uint8_t, 8> pairing_frame(uint8_t address) {
  std::array<uint8_t, 8> frame{address, 0xee, 0x18, 3, 0x1a, 1, 0, 0};
  frame[7] = add8(frame.data(), 7);
  return frame;
}
} // namespace esphome::mijia_bridge
