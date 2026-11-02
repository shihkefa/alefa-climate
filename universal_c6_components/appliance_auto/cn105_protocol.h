// GPL-3.0-or-later. CN105 mappings: echavet/MitsubishiCN105ESPHome.
// See SOURCES.txt and CN105-LICENSE. No SDK dependency.
#pragma once
#include "protocol.h"
namespace esphome::appliance_auto {
inline uint8_t cn_sum(const std::vector<uint8_t> &f) {
  uint8_t sum=0; for (auto b:f) sum+=b; return uint8_t(0xfc-sum);
}
inline std::vector<uint8_t> cn_packet(uint8_t command, const std::vector<uint8_t> &payload) {
  if(payload.size()>16) return {};
  std::vector<uint8_t> f{0xfc,command,1,0x30,uint8_t(payload.size())};
  f.insert(f.end(),payload.begin(),payload.end()); f.push_back(cn_sum(f)); return f;
}
inline bool cn_valid(const std::vector<uint8_t> &f, uint8_t command) {
  return f.size()>=6 && f.size()<=22 && f[0]==0xfc && f[1]==command &&
    f[2]==1 && f[3]==0x30 && f.size()==size_t(f[4])+6 && cn_sum(f)==0;
}
inline std::vector<uint8_t> cn_connect() { return cn_packet(0x5a,{0xca,1}); }
inline std::vector<uint8_t> cn_query(uint8_t code) {
  std::vector<uint8_t> p(16,0); p[0]=code; return cn_packet(0x42,p);
}
inline bool cn_state(const std::vector<uint8_t> &f, State &out) {
  if(!cn_valid(f,0x62) || f[4]!=16 || f[5]!=2) return false;
  const uint8_t *p=f.data()+5;
  if(p[3]>1) return false;
  State s; s.power=p[3];
  const uint8_t m=p[4]>8 ? p[4]-8 : p[4]; // i-See bit in mode
  switch(m) {case 1:s.mode=Mode::HEAT;break;case 2:s.mode=Mode::DRY;break;
    case 3:s.mode=Mode::COOL;break;case 7:s.mode=Mode::FAN;break;
    case 8:s.mode=Mode::AUTO;break;default:return false;}
  switch(p[6]) {case 0:s.speed=0;break;case 1:case 2:s.speed=2;break;
    case 3:s.speed=3;break;case 5:case 6:s.speed=4;break;default:return false;}
  s.cn_temp_b=p[11]!=0 && p[11]!=0x80;
  if(s.cn_temp_b) s.target=(int(p[11])-128)/2.0f;
  else if(p[11]==0 && p[5]<=15) s.target=31-p[5];
  if(std::isfinite(s.target) && (s.target<10 || s.target>31.5f)) return false;
  if(p[7]<=5 || p[7]==7) {s.value_valid[14]=1; s.values[14]=p[7]==7;}
  const auto wide=p[10]&15;
  if(p[10] && ((wide>=1 && wide<=5) || wide==8 || wide==12)) {
    s.value_valid[16]=1; s.values[16]=wide==12;
  }
  s.cn_wide_adjust=(p[10]&0xf0)==0x80;
  if(!s.power) s.mode=Mode::OFF;
  out=s; return true;
}
inline bool cn_temperature(const std::vector<uint8_t> &f, float &out) {
  if(!cn_valid(f,0x62) || f[4]!=16 || f[5]!=3) return false;
  const float t=f[11] ? (int(f[11])-128)/2.0f : f[8]+10.0f;
  if(t < -40 || t > 85) return false;
  out=t; return true;
}
// Masked writes change only requested fields. Fan Auto never writes power.
inline std::vector<uint8_t> cn_control(int power,int mode,float target,int fan,
                                      int vertical,int horizontal,const State &state) {
  if(power < -1 || power>1 || (mode!=-1 && !valid_mode(mode)) || mode==0 ||
     fan < -1 || fan>3 || vertical < -1 || vertical>1 || horizontal < -1 || horizontal>1 ||
     (std::isfinite(target) && !temperature_valid(target))) return {};
  std::vector<uint8_t> p(16,0); p[0]=1;
  if(power>=0) {p[1]|=1;p[3]=power;}
  if(mode>0) {p[1]|=2;p[4]=mode==4?1:mode==8?2:mode==1?8:uint8_t(mode);}
  if(std::isfinite(target)) {
    p[1]|=4;
    if(state.cn_temp_b) p[14]=uint8_t(std::lround(target)*2+128);
    else p[5]=uint8_t(31-std::lround(target));
  }
  if(fan>=0) {const uint8_t map[]{0,2,3,6};p[1]|=8;p[6]=map[fan];}
  if(vertical>=0) {p[1]|=16;p[7]=vertical?7:0;}
  if(horizontal>=0) {p[2]|=1;p[13]=(horizontal?12:3)|(state.cn_wide_adjust?0x80:0);}
  return cn_packet(0x41,p);
}
// Coalesce unsent masked controls without losing independent settings.
inline void cn_merge(std::vector<uint8_t> &older,const std::vector<uint8_t> &newer) {
  if(!cn_valid(older,0x41)||!cn_valid(newer,0x41)||older.size()!=22||newer.size()!=22) return;
  for(int bit=0;bit<5;bit++) if(newer[6]&(1<<bit)) older[8+bit]=newer[8+bit];
  if(newer[6]&4) older[19]=newer[19];
  if(newer[7]&1) older[18]=newer[18];
  older[6]|=newer[6]; older[7]|=newer[7];
  older.pop_back(); older.push_back(cn_sum(older));
}
} // namespace
