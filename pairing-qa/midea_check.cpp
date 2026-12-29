// Standalone C++17 host test. Captures from the linked upstream issue reports.
#include "../universal_c6_components/appliance_auto/midea_protocol.h"
#include <cassert>
#include <cstdio>
#include <string>
using namespace esphome::appliance_auto;
using namespace esphome::appliance_auto::midea;

Frame hex(const std::string &s) {
  Frame f;
  for(size_t i=0;i<s.size();i+=3) f.push_back(uint8_t(std::stoi(s.substr(i,2),nullptr,16)));
  return f;
}
// Reference checksum derived independently, processing bits MSB first.
uint8_t reflect(uint8_t x){
  unsigned y=0;
  for(int i=0;i<8;i++){y=(y<<1)|(x&1); x>>=1;}
  return uint8_t(y);
}
Frame finish(Frame f,bool inner=true){
  if(inner){
    uint8_t crc=0;
    for(size_t i=10;i+2<f.size();++i){
      crc^=reflect(f[i]);
      for(int n=0;n<8;n++) crc=uint8_t((crc<<1)^((crc&128)?0x31:0));
    }
    f[f.size()-2]=reflect(crc);
  }
  int sum=0;
  for(size_t i=1;i+1<f.size();++i) sum+=f[i];
  f.back()=uint8_t(-sum);
  return f;
}
int main(){
  // https://github.com/esphome/esphome/issues/16601
  const auto read=hex("AA 21 AC 8D 00 00 00 00 03 03 41 81 00 FF 03 FF 00 02 00 00 00 00 00 00 00 00 00 00 00 00 03 C3 1F F6");
  const auto off=hex("AA 22 AC 00 00 00 00 00 03 03 C0 00 49 28 7F 7F 00 30 00 00 00 63 4E 00 00 00 00 00 00 00 00 00 1F 2B D2");
  // https://github.com/dudanov/MideaUART/issues/8
  const auto heat=hex("AA 28 AC 00 00 00 00 00 03 03 C0 01 88 3C 7F 7F 00 00 00 00 00 65 24 0C 00 09 00 00 00 00 00 00 00 00 00 00 00 00 05 A8 58");
  // https://github.com/esphome/issues/issues/3355
  const auto high=hex("AA 23 AC 8F 00 00 00 00 03 02 40 03 A5 50 7F 7F 00 30 00 00 04 00 00 00 00 00 00 00 00 00 00 00 00 00 B8 7B");
  const auto high_ack=hex("AA 23 AC 00 00 00 00 00 03 02 C0 01 A5 50 7F 7F 00 30 00 00 04 5E 5D 00 00 00 00 00 00 00 00 00 00 CD C8 F4");
  // https://github.com/esphome/issues/issues/2528
  const auto legacy=hex("AA 1E AC 00 00 00 00 00 00 03 C0 01 57 1E 7F 7F 00 00 00 00 04 65 6B 00 00 00 00 00 00 F8 33");
  // https://github.com/esphome/issues/issues/2152 (receive samples only)
  const auto auto_off=hex("AA 23 AC 00 00 00 00 00 03 03 C0 00 26 65 7F 7F 00 00 00 00 00 62 FF 0A 00 04 00 00 00 00 00 00 00 00 7C F7");
  const auto auto_on=hex("AA 23 AC 00 00 00 00 00 03 03 C0 01 27 65 7F 7F 00 00 00 00 00 63 5B 0B 00 55 00 00 00 00 00 00 00 00 25 9D");
  Session ss; State state;
  uint32_t now=0xfffffff0UL;
  auto parse=[&](const Frame &f) {
    bool ok=false;
    for(auto b:f){assert(!ok);ok=feed(ss,b,now++,state);}
    return ok;
  };
  ss.sequence=0xc3;
  assert(control(ss,state,1,-1,NAN,-1,-1,-1).empty());
  assert(query(ss)==read && !parse(read));
  assert(query(ss)[8]==0);
  assert(parse(off) && !state.power && state.mode==Mode::OFF && state.ac_mode==Mode::COOL);
  assert(state.target==25 && state.temperature==24.5f && state.speed==2);
  assert(control(ss,state,-1,4,NAN,-1,-1,-1)[11]==2);
  assert(control(ss,state,1,4,NAN,-1,-1,-1)[11]==3);
  assert(query(ss)[8]==3 && parse(heat) && state.mode==Mode::HEAT && state.speed==3);
  assert(state.target==24 && std::fabs(state.temperature-25.9f)<0.01f);
  const auto previous=ss.status;
  assert(!parse(legacy) && ss.version==3 && ss.status==previous && state.mode==Mode::HEAT);
  ss=Session{};
  assert(query(ss)[8]==3 && query(ss)[8]==0);
  assert(parse(legacy) && state.target==23.5f && state.speed==2 && query(ss)[8]==0);
  assert(!parse(off) && state.power && ss.version==0 && parse(legacy));
  assert(!parse(high_ack));
  ss=Session{};
  assert(query(ss)[8]==3 && parse(auto_off));
  assert(!state.power && state.mode==Mode::OFF && state.ac_mode==Mode::AUTO &&
         state.speed==0 && state.target==22);
  assert(query(ss)[8]==3 && parse(auto_on));
  assert(state.power && state.mode==Mode::AUTO && state.speed==0 && state.target==23);
  assert(control(ss,state,-1,3,NAN,-1,-1,-1)[13]==102);
  query(ss);
  auto misplaced=auto_on;misplaced[12]=0x47;
  assert(!parse(finish(misplaced)));
  auto fan_init=high_ack;
  fan_init[9]=3; fan_init[13]=40;
  assert(parse(finish(fan_init)));
  assert(control(ss,state,-1,-1,NAN,3,-1,-1)==high);
  assert(!parse(high) && !parse(off) && parse(high_ack));
  assert(ss.status[3]==40 && state.speed==2);
  auto alternate_ack=high_ack;alternate_ack[8]=0;
  assert(parse(finish(alternate_ack)) && ss.status[3]==40 && ss.version==3);
  assert(query(ss)[8]==3);
  auto confirmed=high_ack;confirmed[9]=3;
  assert(parse(finish(confirmed)));
  assert(state.mode==Mode::FAN && state.speed==4 && state.temperature==22);
  query(ss);
  for(size_t i=0;i<heat.size();i++) {
    auto bad=heat;
    bad[i]^=1;
    assert(!parse(bad));
  }
  for(size_t i:{2,3,9,10,12,13}) {
    auto bad=heat; bad[i]=0xff;
    assert(!parse(finish(bad)));
  }
  auto interior=heat;
  interior[13]=40;
  assert(!parse(finish(interior,false))); // repaired envelope, bad inner CRC
  assert(ss.status[3]==80 && state.mode==Mode::FAN);
  assert(!parse(Frame(off.begin(),off.begin()+15)));
  now+=100;
  assert(!parse(Frame(off.begin()+15,off.end())));
  for(unsigned i=0;i<10000;++i) assert(!feed(ss,uint8_t(i*33),now++,state) && ss.rx.size()<=128);
  assert(!parse({0xaa,0x7f,0xac,0,0,0,0,0,0,3,0xc0}) && parse(off));
  auto turbo=heat;
  turbo[18]|=0x20;
  turbo[20]|=2;
  assert(parse(finish(turbo)));
  auto automatic=control(ss,state,-1,-1,NAN,0,-1,-1);
  assert(automatic[13]==102 && !(automatic[18]&0x20) && !(automatic[20]&2));
  for(int v=0;v<=1;++v)for(int h=0;h<=1;++h){
    auto raw=heat;
    raw[17]=uint8_t(0x30|(v*12)|(h*3));
    query(ss);
    assert(parse(finish(raw)));
    assert(state.value_valid[14] && state.value_valid[16]);
    assert(state.values[14]==v && state.values[16]==h);
    auto vflip=control(ss,state,-1,-1,NAN,-1,1-v,-1);
    auto hflip=control(ss,state,-1,-1,NAN,-1,-1,1-h);
    assert(vflip[17]==(raw[17]^12) && hflip[17]==(raw[17]^3));
  }
  const int modes[]={0,1,3,8,4,7},speeds[]={102,40,60,80};
  for(int m=1;m<=5;m++)for(int speed=0;speed<=3;speed++)for(int half=32;half<=60;half++){
    auto f=control(ss,state,-1,modes[m],half/2.f,speed,-1,-1);
    assert(f.size()==36 && f[9]==2 && f[10]==0x40 && f[11]==3 && f==finish(f));
    assert(f[12]>>5==m && (f[12]&15)==half/2-16 && (f[12]&16)==16*(half%2));
    assert(f[28]==half/2-12 && f[13]==speeds[m==1?0:speed]);
  }
  assert(control(ss,state,0,-1,NAN,-1,-1,-1)[11]==2);
  assert(control(ss,state,-1,-1,NAN,0,-1,-1)[11]==3);
  assert(control(ss,state,-1,-1,NAN,-1,-1,-1).empty());
  assert(control(ss,state,-1,-1,31,0,-1,-1).empty());
  assert(control(ss,state,-1,-1,15.5f,0,-1,-1).empty());
  assert(control(ss,state,-1,2,NAN,-1,-1,-1).empty());
  assert(control(ss,state,-1,-1,NAN,4,-1,-1).empty());
  assert(control(ss,state,-1,-1,NAN,0,2,0).empty());
  std::puts("PASS Midea AC: 8 captures, Auto 0x65, version fallback and lock, ACK isolation, 580 mode/fan/setpoint controls, swing, CRC, noise and echo rejection");
}
