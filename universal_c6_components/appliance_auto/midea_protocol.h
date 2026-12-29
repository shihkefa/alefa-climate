// GPL-3.0-or-later. Midea standard AC Wi-Fi module port, 9600 8N1.
// Independent wire codec. Protocol references and exceptions in SOURCES.txt.
#pragma once
#include "protocol.h"

namespace esphome::appliance_auto::midea {
using Frame = std::vector<uint8_t>;
constexpr uint8_t READ = 0x03, WRITE = 0x02;
constexpr size_t HEADER = 10, MAX_FRAME = 128, MIN_STATUS = 31;
struct Session {
  Frame rx;
  Frame status;   // Last validated READ payload, excluding CRC. Empty until first reply.
  uint32_t last_byte{};
  uint8_t version{3}, sequence{}, expected{READ};
};

inline uint8_t crc8(const uint8_t *bytes, size_t n) {
  uint8_t crc = 0;
  for (size_t i=0; i<n; ++i) {
    crc ^= bytes[i];
    for (unsigned b=0; b<8; ++b) crc = uint8_t((crc>>1) ^ ((crc&1) ? 0x8c : 0));
  }
  return crc;
}
inline uint8_t check(const uint8_t *bytes, size_t n) {
  uint8_t result = 0;
  while (n--) result -= *bytes++;
  return result;
}
inline Frame build(Session &s, uint8_t kind, const Frame &data) {
  const uint8_t length = uint8_t(HEADER + data.size() + 1);
  Frame f{0xaa,length,0xac,uint8_t(length ^ 0xac),0,0,0,0,s.version,kind};
  f.insert(f.end(),data.begin(),data.end());
  f.push_back(crc8(data.data(),data.size()));
  f.push_back(check(f.data()+1,f.size()-1));
  s.expected = kind;
  s.rx.clear();
  return f;
}
inline Frame query(Session &s) {
  // Only ask for state during discovery. Some ACs require version 3 on the
  // first request, others use 0. Retain the unit's version once it answers.
  Frame data(22,0);
  data[0]=0x41; data[1]=0x81; data[3]=0xff; data[4]=3; data[5]=0xff;
  data[7]=2; data[20]=3; data[21]=s.sequence++;
  auto frame=build(s,READ,data);
  if (s.status.empty()) s.version = s.version==3 ? 0 : 3;
  return frame;
}

inline uint8_t encode(Mode mode) {
  switch (mode) {
    case Mode::AUTO: return 1;
    case Mode::COOL: return 2;
    case Mode::DRY:  return 3;
    case Mode::HEAT: return 4;
    case Mode::FAN:  return 5;
    default: return 0;
  }
}
inline bool decode(Session &s, const uint8_t *f, size_t n, State &out) {
  if (n<MIN_STATUS || n>MAX_FRAME || f[0]!=0xaa || size_t(f[1])+1!=n || f[2]!=0xac ||
      (f[3] && f[3]!=(f[1]^f[2])) || f[9]!=s.expected || f[10]!=0xc0 ||
      check(f+1,n-1)!=0) return false;
  // The first valid read chooses the unit's version, which can differ from
  // our probe. A second read from another dialect cannot complete discovery.
  if (s.expected==READ && !s.status.empty() && f[8]!=s.version) return false;
  const auto *d=f+HEADER;
  const size_t count=n-HEADER-2;
  // Legacy version-0 devices may use a second additive checksum (see the
  // 0x1E capture in the host tests). Always verify both payload and envelope.
  if (crc8(d,count)!=d[count] && !(f[8]==0 && check(d,count)==d[count])) return false;

  constexpr Mode modes[]{Mode::OFF,Mode::AUTO,Mode::COOL,Mode::DRY,Mode::HEAT,Mode::FAN};
  const int mode=d[2]>>5, speed=d[3]&0x7f;
  // Auto in both standby and operation can report 0x65 (ESPHome issue
  // 2152). Keep 0x66 as the control code, including after leaving Auto.
  if (mode<1 || mode>5 || speed>102 || (speed==101 && mode!=1)) return false;
  const int extended=d[13]&31;
  const int degrees=extended ? extended+12 : (d[2]&15)+16;
  const float target=degrees + ((d[2]&16)?0.5f:0.f);
  if (target>35.f) return false;
  // An ACK releases the write slot only. Never let it change the version
  // for the following read, or replace the confirmed control baseline.
  if (s.expected==WRITE) return true;
  // Commit atomically after all structural, checksum and range tests.
  out.power=(d[1]&1)!=0;
  out.ac_mode=modes[mode];
  out.mode=out.power ? out.ac_mode : Mode::OFF;
  out.speed=(speed>=101 || !speed) ? 0 : speed<=40 ? 2 : speed<=60 ? 3 : 4;
  out.target=target;
  const int t=int(d[11])-50, tenths=d[15]&15;
  float indoor=t*0.5f;
  if (tenths>0 && tenths<=9) {
    const float fraction=(d[10]&4) ? (tenths>=5 ? 0.5f : std::fabs(indoor-t/2)) : tenths*0.1f;
    indoor=float(t/2)+(t<0 ? -fraction : fraction);
  }
  out.temperature=(d[11]!=0xff && indoor>=-25.f && indoor<=80.f) ? indoor : NAN;
  out.value_valid[14]=out.value_valid[16]=1;
  out.values[14]=(d[7]&12)==12;
  out.values[16]=(d[7]&3)==3;
  s.version=f[8];
  s.status.assign(d,d+count);
  return true;
}

inline bool feed(Session &s, uint8_t byte, uint32_t now, State &out) {
  if (uint32_t(now-s.last_byte)>=60) s.rx.clear();
  s.last_byte=now;
  if (s.rx.empty() && byte!=0xaa) return false;
  if (s.rx.size()>=MAX_FRAME) s.rx.erase(s.rx.begin());
  s.rx.push_back(byte);
  // Inspect complete suffixes so an incomplete packet with an inflated
  // length cannot hide the next response. 0xAA is legal inside a payload.
  for (size_t i=0; i+MIN_STATUS<=s.rx.size(); ++i) {
    if (s.rx[i]==0xaa && i+1+s.rx[i+1]==s.rx.size() &&
        decode(s,s.rx.data()+i,s.rx.size()-i,out)) {
      s.rx.clear();
      return true;
    }
  }
  return false;
}

inline Frame control(Session &s, const State &, int power, int mode, float target,
                     int fan, int vertical, int horizontal) {
  if (s.status.size()<MIN_STATUS-HEADER-2 || power< -1 || power>1 ||
      (mode!=-1 && !valid_mode(mode)) || fan< -1 || fan>3 ||
      vertical< -1 || vertical>1 || horizontal< -1 || horizontal>1 ||
      (!std::isnan(target) && !temperature_valid(target))) return {};
  if (power<0 && mode<0 && std::isnan(target) && fan<0 && vertical<0 && horizontal<0) return {};
  const auto &r=s.status;
  // The bridge can change a saved mode while in standby. Only explicit
  // power=1 starts the unit, even when mode or fan accompanies this call.
  const bool on=mode!=0 && (power<0 ? bool(r[1]&1) : power==1);
  const int next=mode>0 ? encode(Mode(mode)) : r[2]>>5;
  Frame d(24,0);
  d[0]=0x40; d[1]=uint8_t(2|on);  // App-origin command, no command beep.
  d[2]=uint8_t((next<<5) | (r[2]&31));
  d[18]=r[13]&31;
  if (std::isfinite(target)) {
    const int half=int(std::lround(target*2));
    d[2]=uint8_t((next<<5) | ((half&1)<<4) | (half/2-16));
    // Extended setpoint is in a different position in the control packet.
    d[18]=uint8_t(half/2-12);
  }
  constexpr uint8_t speeds[]{102,40,60,80};
  d[3]=fan>=0 ? speeds[fan] : r[3]&0x7f;
  if (next==1 || !d[3] || d[3]==101) d[3]=102;
  d[4]=r[4]; d[5]=r[5]; d[6]=r[6];  // Timer values
  d[7]=0x30 | (r[7]&15);
  if (vertical>=0) d[7]=uint8_t((d[7]&~12) | (vertical?12:0));
  if (horizontal>=0) d[7]=uint8_t((d[7]&~3) | (horizontal?3:0));
  // Report and write layouts differ. Retain settings without reflecting
  // report-only flags (faults, temperature unit in byte 9) as commands.
  d[8]=r[8]&0x80;
  d[9]=r[9]&0x28;
  d[10]=r[10]&4;
  // The last payload byte can be a sequence ID, not a settings field.
  if (r.size()>20) d[19]=r[19]&0x7f;
  if (on && fan<=0) {
    if (next==2 && (r[9]&0x10)) d[9]|=0x80;
    if (next!=3 && next!=5) d[10]|=r[10]&1;
    if (fan<0 && (next==2 || next==4) && ((r[8]&0x20) || (r[10]&2))) {
      d[8]|=0x20; d[10]|=2;
    }
  }
  if (on && next==4 && r.size()>22) d[21]=r[21]&0x80;
  return build(s,WRITE,d);
}
} // namespace esphome::appliance_auto::midea
