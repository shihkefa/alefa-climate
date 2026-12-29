// GPL-3.0-or-later. Gree indoor Wi-Fi port, 4800 8E1.
// Field references: maxrd/esphome_gree_ac and bekmansurov/gree-hvac-protocol.
#pragma once
#include "protocol.h"

namespace esphome::appliance_auto::gree {
using Frame = std::vector<uint8_t>;
struct Session {
  Frame rx, last;
  uint32_t last_byte{};
  bool short_poll{}; // Try the 0x2C format only after a silent 0x2F probe.
};

// All indices below include both sync bytes, LEN and CMD.
inline uint8_t sum(const uint8_t *f,size_t size) {
  uint8_t total=0;
  for(size_t i=2;i+1<size;++i)total+=f[i];
  return total;
}
inline bool report(const uint8_t *f,size_t size) {
  if((size!=50 && size!=52) || f[0]!=0x7e || f[1]!=0x7e || size!=size_t(f[2])+3 ||
     f[3]!=0x31 || f[size-1]!=sum(f,size))return false;
  // The last code is used for 87/88 F on Fahrenheit displays. A remote
  // setting above the D17 control range must not disable communication.
  return ((f[8]>>4)&7)<=4 && ((f[9]>>4)<=14 || (f[11]&0x80));
}
inline bool feed(Session &session,uint8_t b,uint32_t now,State &out) {
  Frame &rx=session.rx;
  // Match valid suffixes to recover from noise, local echo, and a truncated
  // response followed immediately by the next frame. No untrusted allocation.
  if(uint32_t(now-session.last_byte)>100)rx.clear();
  session.last_byte=now;
  if(rx.size()>=52)rx.erase(rx.begin());
  rx.push_back(b);
  for(size_t n:{52U,50U}){
    if(rx.size()<n)continue;
    const uint8_t *f=rx.data()+rx.size()-n;
    if(!report(f,n))continue;
    constexpr Mode modes[]{Mode::AUTO,Mode::COOL,Mode::DRY,Mode::FAN,Mode::HEAT};
    constexpr uint8_t speeds[]{0,2,3,4};
    out.power=(f[8]&0x80)!=0;
    out.ac_mode=modes[(f[8]>>4)&7];
    out.mode=out.power?out.ac_mode:Mode::OFF;
    out.speed=(f[10]&1)?4:speeds[f[8]&3];
    out.target=16+(f[9]>>4); // D17 exposes whole Celsius steps.
    if(f[11]&0x80) {
      constexpr uint8_t base_f[]{60,62,64,66,68,69,71,73,75,77,78,80,82,84,86,87};
      const unsigned code=f[9]>>4;
      const int extra=(f[11]&0x40) && code!=4 && code!=9 && code!=14;
      out.target=std::round((base_f[code]+extra-32)*5.f/9.f);
    }
    out.temperature=f[46]>=20 && f[46]<=120 ? float(int(f[46])-40) : NAN;
    const unsigned v=f[12]>>4,h=f[12]&7;
    out.value_valid[14]=v<=11;
    out.value_valid[16]=h<=6;
    out.values[14]=v==1 || (v>=7 && v<=11); // Full or partial sweep.
    out.values[16]=h==1;
    session.last.assign(f,f+n);
    rx.clear();
    return true;
  }
  return false;
}

// Rebuild only documented command fields. Never copy telemetry, timers,
// command flags or unknown bits from an indoor report into a request.
inline Frame settings(const Session &session) {
  Frame f(session.short_poll?47:50,0);
  f[0]=f[1]=0x7e;
  f[2]=uint8_t(f.size()-3);
  f[3]=1;
  f[11]=2;
  if(session.short_poll)f[10]=2;
  else f[43]=2;
  const Frame &r=session.last;
  if(report(r.data(),r.size())){
    f[8]=r[8]&0xfb; // Power, remembered mode, sleep, fan.
    f[9]=r[9]&0xf0;
    f[10]=r[10]&0x0f; // X-Fan, plasma, display and turbo.
    if(!session.short_poll && ((r[4]|r[10])&4)) {
      f[4]|=4;
      f[10]|=4;
    }
    f[11]|=r[11]&0xc0; // Preserve display units and rounding bit.
    f[12]=r[12]&0xf7;
    f[13]=r[13]&0x30;
    f[15]=r[15]&0x40;
    f[20]=r[20]&8;
  }
  return f;
}
inline Frame query(const Session &session) {
  Frame f=settings(session);
  // Both variants require command marker 0. maxrd also sets NoUpdate.
  if(!session.short_poll)f[15]|=8;
  f.back()=sum(f.data(),f.size());
  return f;
}
inline Frame control(const Session &session,const State &s,int power,int mode,float target,
                     int fan,int vertical,int horizontal) {
  if(!report(session.last.data(),session.last.size()) ||
     power< -1 || power>1 || (mode!=-1&&!valid_mode(mode)) ||
     (!std::isnan(target)&&!temperature_valid(target)) || fan< -1 || fan>3 ||
     vertical< -1 || vertical>1 || horizontal< -1 || horizontal>1 ||
     (vertical>=0&&!s.value_valid[14]) || (horizontal>=0&&!s.value_valid[16]) ||
     (power<0 && mode<0 && std::isnan(target) && fan<0 && vertical<0 && horizontal<0))return {};
  Frame f=settings(session);
  f[7]=0xaf;
  if(power==0 || mode==0) {
    f[8]&=0x7f;
  } else {
    if(power==1)f[8]|=0x80;
    if(mode>0){
      constexpr Mode modes[]{Mode::AUTO,Mode::COOL,Mode::DRY,Mode::FAN,Mode::HEAT};
      for(uint8_t i=0;i<5;++i)if(Mode(mode)==modes[i])f[8]=(f[8]&0x8f)|(i<<4);
    }
    if(std::isfinite(target)){
      f[9]=uint8_t((std::lround(target)-16)<<4);
      f[11]&=0xbf;
    }
    if(session.short_poll && (f[8]&0x70)==0x20)fan=1; // 0x2C dry runs low.
    if(fan>=0){
      f[8]=(f[8]&0xfc)|uint8_t(fan);
      f[10]&=0xfe; // Explicit speed replaces turbo and quiet overrides.
      f[20]&=0xf7;
    }
    // A moving vane stops at centre. Leave the other axis untouched.
    if(vertical>=0)f[12]=(f[12]&7)|(vertical?0x10:0x40);
    if(horizontal>=0)f[12]=(f[12]&0xf0)|(horizontal?1:4);
  }
  f.back()=sum(f.data(),f.size());
  return f;
}
inline Frame clear(const Frame &sent) {
  if((sent.size()!=47 && sent.size()!=50) || sent[0]!=0x7e || sent[1]!=0x7e ||
     size_t(sent[2])+3!=sent.size() || sent[3]!=1 || sent[7]!=0xaf ||
     (sent[15]&8) || sent.back()!=sum(sent.data(),sent.size()))return {};
  Frame f=sent;
  f[7]=0;
  f.back()=sum(f.data(),f.size());
  return f;
}
} // namespace esphome::appliance_auto::gree
