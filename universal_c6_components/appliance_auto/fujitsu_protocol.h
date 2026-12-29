// GPL-3.0-or-later. TFSXW1 sequence and mappings follow
// martinhladil/esphome_fujitsu_ac (c0b3a533), as used in the ESP32-C3.
// This file has no SDK dependencies. Addresses and values are big endian.
#pragma once
#include "service_semantics.h"

namespace esphome::appliance_auto::fujitsu {
using Frame = std::vector<uint8_t>;
constexpr uint32_t INTERVAL_MS=400, RESPONSE_MS=200;
constexpr uint8_t MAX_FRAME=128, MAX_MISSED=5;
constexpr uint16_t POWER=0x1000, MODE=0x1001, TARGET=0x1002, FAN=0x1003,
                   VSWING=0x1011, HSWING=0x1023, ECO=0x1100, BOOST=0x1120;
enum class Step : uint8_t { INIT1, INIT2, CAP, A, B, WRITE, VERIFY };
struct Session {
  Step step{Step::INIT1}, poll{Step::A};
  uint8_t init_attempts{}, samples{}, missed{};
  bool recovering{}, resume{};
  Frame written;
};
// The upstream controller measures the interval from TX, not from RX.
inline uint32_t next_request_ms(uint32_t sent,uint32_t now) {
  return uint32_t(now-sent)<INTERVAL_MS ? sent+INTERVAL_MS : now;
}
inline uint16_t get(const Frame &f,size_t i) {return uint16_t(f[i])<<8|f[i+1];}
inline void put(Frame &f,uint16_t v){f.push_back(uint8_t(v>>8));f.push_back(uint8_t(v));}
inline uint16_t checksum(const Frame &f,size_t n) {
  uint16_t sum=0xffff;
  for(size_t i=0;i<n;++i)sum-=f[i];
  return sum;
}
inline Frame finish(Frame f) {
  if(f.size()<5 || f.size()>MAX_FRAME-2)return {};
  f[4]=uint8_t(f.size()-5);
  put(f,checksum(f,f.size()));
  return f;
}
inline bool valid(const Frame &f) {
  return f.size()>=8 && f.size()<=MAX_FRAME && f.size()==size_t(f[4])+7 &&
         !(f[1]|f[2]|f[3]) && checksum(f,f.size()-2)==get(f,f.size()-2);
}
inline Frame read(std::initializer_list<uint16_t> ids) {
  Frame f{3,0,0,0,0};
  for(auto id:ids)put(f,id);
  return finish(std::move(f));
}
inline Frame query(Step step) {
  switch(step){
    case Step::INIT1: return finish({0,0,0,0,0,0,0,0,0});
    case Step::INIT2: return finish({1,0,0,0,0,0,4,0,1});
    case Step::CAP: return read({0x0130,0x0131,0x0142,0x0143,0x0150,0x0151,
      0x0152,0x0153,0x0170,0x0171,0x0193});
    case Step::A: return read({POWER,MODE,TARGET,FAN,VSWING,HSWING,0x10a0,0x10a9,0x1033});
    case Step::B: return read({ECO,0x1101,0x1102,0x1108,BOOST,0x1121,0x1144,0x2020,0x2021});
    default:return {};
  }
}
inline uint16_t reg(const Frame &reply,uint16_t id) {
  for(size_t i=6;i+5<reply.size();i+=4)if(get(reply,i)==id)return get(reply,i+2);
  return 0xffff;
}
// No sequence number on this bus. Match the entire requested set, even if
// returned out of order. Reject echoes, partial data and duplicate addresses.
inline bool matches(const Frame &request,const Frame &reply) {
  if(!valid(request)||!valid(reply)||reply[0]!=request[0]||reply[5]!=1)return false;
  if(request[0]!=3)return request[0]<=2 && reply.size()==8;
  if(request[4]%2 || reply[4]!=1+2*request[4])return false;
  for(size_t p=5;p+3<request.size();p+=2) {
    for(size_t i=5;i<p;i+=2)if(get(request,i)==get(request,p))return false;
    unsigned found=0;
    for(size_t q=6;q+5<reply.size();q+=4)found+=get(request,p)==get(reply,q);
    if(found!=1)return false;
  }
  return true;
}
// Scan a bounded window. A complete valid response can follow a truncated
// packet, a local echo or a boot notice without any idle gap.
inline bool feed(Session &,Frame &rx,const Frame &request,uint8_t b,uint32_t) {
  // The loop timestamps when it drains the UART, not when each byte arrived.
  // Frame length, checksum and the exchange timeout delimit responses.
  if(request.size()<8 || request[0]>3)return false;
  const size_t need=request[0]==3 ? 8U+2U*request[4] : 8U;
  if(need>MAX_FRAME)return false;
  if(rx.size()>=need)rx.erase(rx.begin());
  rx.push_back(b);
  if(rx.size()==need && matches(request,rx))return true;
  // Recognize an explicit failure status separately from a lost reply.
  // Never let an echoed request or a frame from another protocol act as an ACK.
  if(rx.size()>=8) {
    const auto n=rx.size()-8;
    if(rx[n]==request[0] && rx[n+4]==1 && rx[n+5]!=1){
      Frame rejected(rx.begin()+n,rx.end());
      if(valid(rejected)){rx=std::move(rejected);return true;}
    }
  }
  return false;
}
inline Mode decode_mode(uint16_t code) {
  constexpr Mode modes[]{Mode::AUTO,Mode::COOL,Mode::DRY,Mode::FAN,Mode::HEAT};
  return code<5?modes[code]:Mode::OFF;
}
inline uint16_t encode_mode(int mode) {
  switch(Mode(mode)){
    case Mode::AUTO:return 0;case Mode::COOL:return 1;case Mode::DRY:return 2;
    case Mode::FAN:return 3;case Mode::HEAT:return 4;default:return 0xffff;
  }
}
inline float temperature(uint16_t raw,bool outdoor=false) {
  if(raw==0xffff)return NAN;
  const int32_t reading=outdoor?int32_t(int16_t(raw)):int32_t(raw);
  return (reading-5025)/100.f;
}
inline void features(Step step,const Frame &f,ServiceCapabilities &c) {
  if(step!=Step::CAP)return;
  c.known=true;
  auto feature=[&](uint8_t id,uint16_t address){
    const auto raw=reg(f,address);
    c.writable[id]=c.present[id]=(raw!=0 && raw!=0xffff);
  };
  feature(14,0x0131);feature(16,0x0143);feature(26,0x0170);feature(27,0x0150);
}
inline uint8_t feature_bit(int id){
  return id==14?1:id==16?2:id==26?4:id==27?8:0;
}
inline uint8_t feature_mask(const ServiceCapabilities &c){
  uint8_t mask=0;
  for(int id:{14,16,26,27})if(c.writable[id])mask|=feature_bit(id);
  return mask;
}
inline void flag(State &s,const ServiceCapabilities &c,int id,uint16_t raw) {
  s.value_valid[id]=c.present[id]&&raw<=1;
  s.values[id]=s.value_valid[id]?raw:0;
}
inline uint8_t decode_speed(uint16_t raw) {
  switch(raw){
    case 0:return 0;case 2:return 1;case 5:return 2;case 8:return 3;case 11:return 4;
    default:return 0xff;
  }
}
inline bool status(const Frame &f,const ServiceCapabilities &c,State &s) {
  const uint16_t power=reg(f,POWER),mode=reg(f,MODE),target=reg(f,TARGET);
  const uint8_t speed=decode_speed(reg(f,FAN));
  if(power>1||mode>4||speed>4)return false;
  s.power=power==1; s.fu_mode=decode_mode(mode); s.mode=s.power?s.fu_mode:Mode::OFF;
  s.speed=speed; s.target=(target>=160 && target<=300)?target/10.f:NAN;
  s.temperature=temperature(reg(f,0x1033));
  flag(s,c,14,reg(f,VSWING));flag(s,c,16,reg(f,HSWING));
  return true;
}
inline void auxiliary(const Frame &f,const ServiceCapabilities &c,State &s) {
  s.fu_min_heat=reg(f,0x1101)==1;
  s.fu_drying=reg(f,0x1144)==1;
  s.fu_outdoor=temperature(reg(f,0x2020),true);
  flag(s,c,26,reg(f,BOOST));flag(s,c,27,reg(f,ECO));
}
inline bool locked(const State &s){return s.fu_min_heat||s.fu_drying;}
inline bool available(const State &s,const ServiceCapabilities &c,int id) {
  return feature_bit(id) && c.writable[id] && s.value_valid[id] &&
         ((id==14||id==16)?!s.fu_drying:!locked(s));
}
inline int feature_id(uint16_t address){
  return address==VSWING?14:address==HSWING?16:address==BOOST?26:address==ECO?27:-1;
}
// Update only values actually returned. Static status polls contain more
// registers than a readback and must not be synthesized from it.
inline bool apply_readback(const Frame &f,const ServiceCapabilities &c,State &s){
  if(!valid(f)||f[0]!=3||f[5]!=1||f[4]<5||(f[4]-1)%4)return false;
  State sample=s;
  for(size_t i=6;i+5<f.size();i+=4){
    const auto id=get(f,i),v=get(f,i+2);
    for(size_t j=6;j<i;j+=4)if(get(f,j)==id)return false;
    switch(id){
      case POWER: if(v>1)return false;sample.power=v==1;break;
      case MODE: if(v>4)return false;sample.fu_mode=decode_mode(v);break;
      case FAN: sample.speed=decode_speed(v);if(sample.speed>4)return false;break;
      case TARGET:
        if(v!=0xffff && (v<160 || v>300))return false;
        sample.target=v==0xffff?NAN:v/10.f;break;
      default: {
        const int feature=feature_id(id);
        if(feature<0||v>1)return false;
        flag(sample,c,feature,v);break;
      }
    }
  }
  sample.mode=sample.power?sample.fu_mode:Mode::OFF;
  s=sample;return true;
}
inline void set(Frame &f,uint16_t id,uint16_t value) {
  for(size_t i=5;i+3<f.size();i+=4)if(get(f,i)==id){
    f[i+2]=uint8_t(value>>8);f[i+3]=uint8_t(value);return;
  }
  put(f,id);put(f,value);
}
inline Frame feature_command(const State &s,const ServiceCapabilities &c,int id,int value) {
  if(!available(s,c,id)||(value!=0&&value!=1))return {};
  Frame f{2,0,0,0,0};
  set(f,id==14?VSWING:id==16?HSWING:id==26?BOOST:ECO,uint16_t(value));
  return finish(std::move(f));
}
inline Mode planned_mode(const Frame &f,Mode fallback){
  for(size_t i=5;i+5<f.size();i+=4)if(get(f,i)==MODE)return decode_mode(get(f,i+2));
  return fallback;
}
inline Frame control(const State &s,Mode previous,int power,int mode,float target,int fan){
  Frame f{2,0,0,0,0};
  if(power==0 || mode==0){set(f,POWER,0);return finish(std::move(f));}
  if(power>1||power< -1||fan>4||fan< -1||(mode!=-1&&!valid_mode(mode))||std::isinf(target))return {};
  if(locked(s)&&(mode>0||std::isfinite(target)||fan>=0))return {};
  if(mode>0)set(f,MODE,encode_mode(mode));
  if(power==1)set(f,POWER,1);
  const Mode effective=mode>0?Mode(mode):previous;
  if(std::isfinite(target)&&effective!=Mode::FAN&&effective!=Mode::OFF){
    if(!temperature_valid(target))return {};
    int deci=((int(target*10.f+0.5f)+2)/5)*5;
    if(effective!=Mode::HEAT&&deci<180)deci=180;
    set(f,TARGET,uint16_t(deci));
  }
  if(fan>=0){constexpr uint16_t speeds[]{0,5,8,11,2};set(f,FAN,speeds[fan]);}
  return f.size()>5?finish(std::move(f)):Frame{};
}
// Coalesce UI events only in RAM. Send one register per ordinary wire
// write, then read the affected addresses in one batch when the queue drains.
inline Frame take_one(Frame &plan) {
  if(!valid(plan)||plan[0]!=2||!plan[4]||plan[4]%4)return {};
  size_t index=5;
  for(size_t i=5;i+5<plan.size();i+=4)if(get(plan,i)==MODE){index=i;break;}
  Frame out=finish({2,0,0,0,0,plan[index],plan[index+1],plan[index+2],plan[index+3]});
  plan.erase(plan.begin()+index,plan.begin()+index+4);
  if(plan.size()==7)plan.clear();
  else { plan.resize(plan.size()-2);plan=finish(std::move(plan)); }
  return out;
}
inline uint16_t expected(const State &s,const Frame &written,uint16_t id){
  for(size_t i=5;i+5<written.size();i+=4)if(get(written,i)==id)return get(written,i+2);
  switch(id){
    case POWER:return s.power?1:0;
    case MODE:return encode_mode(int(s.fu_mode));
    case FAN:{
      constexpr uint16_t raw[]{0,2,5,8,11};
      return s.speed<5?raw[s.speed]:0xffff;
    }
    case TARGET:return temperature_valid(s.target)?uint16_t(std::lround(s.target*10.f)):0xffff;
    default:{
      const int feature=feature_id(id);
      return feature>=0 && s.value_valid[feature]?s.values[feature]:0xffff;
    }
  }
}
inline Frame take_one(Frame &plan,const State &s,const Frame &written){
  while(!plan.empty()){
    Frame one=take_one(plan);
    if(one.empty()){plan.clear();return {};}
    const auto id=get(one,5);
    if(get(one,7)==expected(s,written,id))continue;
    if(id!=POWER && ((id==VSWING||id==HSWING)?s.fu_drying:locked(s)))continue;
    return one;
  }
  return {};
}
// Keep the first issue order and the last value. In particular, a rapid
// ON/OFF reversal still requires a readback for previously issued writes.
inline bool append_written(Frame &written,const Frame &next){
  if(!valid(next)||next[0]!=2||next[4]%4)return false;
  if(!written.empty()&&(!valid(written)||written[0]!=2||written[4]%4))return false;
  Frame f=written.empty()?Frame{2,0,0,0,0}:Frame(written.begin(),written.end()-2);
  for(size_t i=5;i+5<next.size();i+=4)set(f,get(next,i),get(next,i+2));
  auto combined=finish(std::move(f));
  if(combined.empty())return false;
  written=std::move(combined);return true;
}
inline Frame merge(const Frame &a,const Frame &b){
  Frame f{2,0,0,0,0};
  for(const Frame *v:{&a,&b}){
    if(!valid(*v)||(*v)[0]!=2||(*v)[4]%4)return {};
    for(size_t i=5;i+5<v->size();i+=4) {
      const uint16_t id=get(*v,i),value=get(*v,i+2);
      if(id==POWER && !value)f.resize(5);
      set(f,id,value);
    }
  }
  // A new mode can invalidate an earlier unsent setpoint.
  Frame result=finish(std::move(f));
  const Mode mode=planned_mode(result,Mode::OFF);
  for(size_t i=5;i+5<result.size();i+=4)if(get(result,i)==TARGET){
    if(mode==Mode::FAN)result.erase(result.begin()+i,result.begin()+i+4);
    else if(mode!=Mode::OFF&&mode!=Mode::HEAT&&get(result,i+2)<180){result[i+2]=0;result[i+3]=180;}
    result.resize(result.size()-2);
    return finish(std::move(result));
  }
  return result;
}
inline Frame verify_query(const Frame &written) {
  if(!valid(written)||written[0]!=2||written[4]%4)return {};
  Frame f{3,0,0,0,0};
  for(size_t i=5;i+5<written.size();i+=4)put(f,get(written,i));
  return finish(std::move(f));
}
inline bool confirmed(const Frame &written,const Frame &reply) {
  if(!matches(verify_query(written),reply))return false;
  for(size_t i=5;i+5<written.size();i+=4)
    if(reg(reply,get(written,i))!=get(written,i+2))return false;
  return true;
}
} // namespace esphome::appliance_auto::fujitsu
