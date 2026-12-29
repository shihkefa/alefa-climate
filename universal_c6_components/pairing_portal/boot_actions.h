#pragma once
#include <cstdint>

namespace esphome::pairing_portal {
enum class Action : uint8_t { NONE, AP, APPLIANCE, MIJIA };

// Main loop only. The GPIO component filters electrical contact bounce.
// A sequence is timed between releases, including the one-second boundary.
class BootActions {
 public:
  using Action = esphome::pairing_portal::Action;

  Action edge(bool down,uint32_t now) {
    if(down==pressed_)return Action::NONE;
    if(down) {
      // The loop may not have run since the preceding sequence ended.
      const Action previous=tick(now);
      pressed_=true;
      down_at_=now;
      return previous;
    }
    pressed_=false;
    const uint32_t duration=now-down_at_;
    if(duration<50U || duration>650U) {
      taps_=0;
      return duration>=10000U ? Action::MIJIA : Action::NONE;
    }
    if(uint32_t(now-last_up_)>1000U)taps_=0;
    last_up_=now;
    // Saturate until a quiet period. Extra taps must not also open the AP.
    if(taps_<10 && ++taps_==10)return Action::APPLIANCE;
    return Action::NONE;
  }

  Action tick(uint32_t now) {
    // An in-progress sixth press cancels the five-tap decision until
    // release, even if the one-second deadline passes with BOOT held.
    if(pressed_ || !taps_ || uint32_t(now-last_up_)<=1000U)return Action::NONE;
    const Action result=taps_==5 ? Action::AP : Action::NONE;
    taps_=0;
    return result;
  }

 private:
  uint32_t down_at_{}, last_up_{};
  uint8_t taps_{};
  bool pressed_{};
};
}  // namespace esphome::pairing_portal
