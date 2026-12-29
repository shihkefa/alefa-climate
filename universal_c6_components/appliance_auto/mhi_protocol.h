// GPL-3.0-or-later. CNS wire format and reply defaults per SOURCES.txt.
#pragma once
#include "protocol.h"
#include <cstring>
namespace esphome::appliance_auto::mhi {
constexpr uint32_t STALE_MS = 600;
// A short burst is enough to synchronise virtual CS, not to take over UART.
// On C6, IDF RX ping-pong accumulates two edge durations per symbol. Leave
// headroom for the ends of the 160/264-clock burst and one missed half block.
inline constexpr bool plausible_clock(size_t symbols) { return symbols>=128 && symbols<=288; }
// Do not leave a queued SPI output driven for a full 100 ms polling slice
// after the last confirmed frame has expired. Zero requests a nonblocking poll.
inline constexpr uint32_t wait_ms(uint32_t now,uint32_t last,bool driving,bool enabled) {
  if(!driving) return 100;
  const uint32_t age=now-last;
  if(!enabled || age>=STALE_MS) return 0;
  return age<STALE_MS-100 ? 100 : STALE_MS-age;
}
struct Sample {
  uint32_t at{};
  uint8_t bytes{}, mode{}, speed{}, target{}, room{}, ud{}, lr{};
  bool power{}, vertical_known{}, vertical{}, horizontal{};
  void apply(State &s) const {
    s.power=power;
    s.mode=power ? Mode(mode) : Mode::OFF;
    s.speed=speed;
    s.target=target ? target/2.f : NAN;
    s.temperature=room==255 ? NAN : (int(room)-61)/4.f;
    s.value_valid[14]=vertical_known;
    s.values[14]=vertical;
    s.value_valid[16]=bytes==33;
    s.values[16]=horizontal;
  }
};
inline uint16_t sum(const uint8_t *b, unsigned n) {
  uint16_t v=0;
  while(n--) v+=*b++;
  return v;
}
inline bool decode(const uint8_t *b, size_t bits, uint32_t now, Sample &out) {
  if((bits!=160 && bits!=264) || (b[0]&0xfe)!=0x6c || b[1]!=0x80 || b[2]!=4 ||
     sum(b,18)!=((b[18]<<8)|b[19]) || (bits==264 && uint8_t(sum(b,32))!=b[32])) return false;
  const Mode modes[]={Mode::AUTO, Mode::DRY, Mode::COOL, Mode::FAN, Mode::HEAT};
  unsigned m=(b[3]>>2)&7, f=(b[4]&7)|((b[9]&64)>>4);
  if(m>4 || (f>2 && f<6)) return false;
  Sample s{};
  s.at=now; s.bytes=bits/8; s.power=b[3]&1; s.mode=uint8_t(modes[m]);
  s.speed=f==7 ? 0 : f>=2 ? 4 : f+2;
  s.target=b[5]&127; s.room=b[6];
  if(s.target>60) s.target=0;
  // DB0 marks swing, DB1 marks a fixed position. IR may clear both.
  s.vertical_known=(b[3]|b[4])&0x80;
  s.vertical=b[3]&0x40; s.ud=b[4]&0x30;
  if(bits==264) { s.horizontal=b[22]&1; s.lr=b[21]&7; }
  out=s;
  return true;
}

// Short status may be the initial format on a long-capable AC. Request
// extended status with empty settings. Short-only units get A9 thereafter.
struct Detector {
  uint32_t last{};
  uint8_t count{}, bytes{}, attempts{};
  bool established{}, extended{};
  bool feed(const Sample &s,bool short_only=false) {
    if(uint32_t(s.at-last)>=STALE_MS) *this={};
    last=s.at;
    // Only skip length negotiation. Never skip timing or frame-count checks.
    if(short_only && s.bytes==20) attempts=20;
    if(bytes!=s.bytes) { bytes=s.bytes; count=0; established=false; }
    if(count<3) ++count;
    if(count<3) return false;
    if(bytes==33) { extended=true; attempts=20; }
    else if(attempts<20) { extended=true; ++attempts; return false; }
    else extended=false;
    return established=true;
  }
  void invalid() { count=0; established=false; }
};
struct Command {
  int power{-1}, mode{-1};
  float target{NAN};
  int fan{-1}, vertical{-1}, horizontal{-1};
  void merge(const Command &c) {
    if(c.power==0) { *this={}; power=0; return; }
    if(c.power==1) power=1;
    if(c.mode>0) mode=c.mode;
    if(temperature_valid(c.target)) target=c.target;
    if(c.fan>=0) fan=c.fan;
    if(c.vertical>=0) vertical=c.vertical;
    if(c.horizontal>=0) horizontal=c.horizontal;
  }
};
inline void reply(uint8_t *b,bool extended,bool first,const Sample &s,const Command &c) {
  std::memset(b,0,36);
  b[0]=extended?0xaa:0xa9;
  b[2]=7; b[6]=0xff; b[9]=0x80;
  std::memset(b+12,0xff,4); b[16]=15; b[17]=first?4:0;
  std::memset(b+28,0xff,4);
  if(c.power==0 || c.power==1) b[3]=2|c.power;
  if(c.power!=0) {
    if(c.mode>0 && valid_mode(c.mode))
      b[3]|=0x20|(c.mode==1?0:c.mode==8?4:c.mode==3?8:c.mode==7?12:16);
    if(temperature_valid(c.target)) b[5]=0x80|uint8_t(std::lround(c.target*2));
    if(c.fan>=0 && c.fan<=3) b[4]=8|(c.fan==0?7:c.fan-1);
    if(c.vertical>=0) {
      b[3]|=c.vertical?0xc0:0x80;
      if(!c.vertical) b[4]|=0x80|s.ud;
    }
    if(extended && s.bytes==33 && c.horizontal>=0) {
      b[22]=c.horizontal?3:2;
      if(!c.horizontal) b[21]=0x10|(s.lr<7?s.lr:2);
    }
  }
  const auto check=sum(b,18);
  b[18]=check>>8; b[19]=uint8_t(check); b[32]=uint8_t(sum(b,32));
}
}  // namespace esphome::appliance_auto::mhi
