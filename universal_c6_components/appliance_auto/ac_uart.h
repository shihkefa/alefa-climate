// GPL-3.0-or-later. Shared scheduling for full-state Gree and Midea frames.
#pragma once
#include "gree_protocol.h"
#include "midea_protocol.h"

namespace esphome::appliance_auto::ac_uart {
// Probe slots are local to this version. They are not the persistent Profile.
constexpr uint8_t GREE=8, MIDEA=9, FUJITSU=10;
constexpr uint32_t TIMEOUT_MS=1100;
inline bool selected(uint8_t n) { return n==GREE || n==MIDEA; }
inline uint8_t initial(Profile p, uint8_t inverted) {
  switch (p) {
    case Profile::GREE_AC: return GREE;
    case Profile::MIDEA_AC: return MIDEA;
    case Profile::FUJITSU_AC: return FUJITSU;
    case Profile::X50_AC: return 6+inverted;
    case Profile::CN105_AC: return 4+inverted;
    case Profile::S21_AC: return 2+inverted;
    default: return inverted;
  }
}
// Merge only the fields explicitly requested. Use the newest indoor unit
// report as the base when the slot reaches the wire, never an optimistic copy.
struct Changes {
  int power{-1}, mode{-1};
  float target{NAN};
  int fan{-1}, vertical{-1}, horizontal{-1};
  bool any() const {
    return power>=0 || mode>0 || std::isfinite(target) || fan>=0 || vertical>=0 || horizontal>=0;
  }
  void merge(const Changes &c) {
    if(c.power==0 || c.mode==0){ *this={}; power=0; return; }
    if(c.power==1) power=1;
    if(c.mode>0) mode=c.mode;
    if(temperature_valid(c.target)) target=std::round(c.target);
    if(c.fan>=0) fan=c.fan;
    if(c.vertical>=0) vertical=c.vertical;
    if(c.horizontal>=0) horizontal=c.horizontal;
  }
};
enum class Step : uint8_t { IDLE, APPLY, CLEAR, VERIFY };
struct Session {
  gree::Session g;
  midea::Session m;
  Changes pending;
  Step step{Step::IDLE};
  bool retried{};
  bool busy() const { return pending.any() || step!=Step::IDLE; }
  int fixed_fan(Profile p,Mode mode) const {
    if(p==Profile::MIDEA_AC && mode==Mode::AUTO)return 0;
    if(p==Profile::GREE_AC && g.short_poll && mode==Mode::DRY)return 1;
    return -1;
  }
  std::vector<uint8_t> query(uint8_t slot) {
    if(slot==GREE) { g.rx.clear(); return gree::query(g); }
    return midea::query(m);
  }
  bool feed(uint8_t slot,uint8_t b,uint32_t now,State &s) {
    return slot==GREE ? gree::feed(g,b,now,s) : midea::feed(m,b,now,s);
  }
  std::vector<uint8_t> write(uint8_t slot,const State &s) {
    const auto c=pending;
    pending={};
    if(slot==GREE) {
      g.rx.clear();
      return gree::control(g,s,c.power,c.mode,c.target,c.fan,c.vertical,c.horizontal);
    }
    return midea::control(m,s,c.power,c.mode,c.target,c.fan,c.vertical,c.horizontal);
  }
};
} // namespace esphome::appliance_auto::ac_uart
