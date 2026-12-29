#include "../universal_c6_components/appliance_auto/mhi_protocol.h"
#include <cassert>
#include <cstdio>
using namespace esphome::appliance_auto;
using namespace esphome::appliance_auto::mhi;
int main() {
  for(size_t n:{0U,1U,23U,24U,48U,96U,127U,289U})assert(!plausible_clock(n));
  for(size_t n:{128U,159U,160U,161U,263U,264U,265U,288U})assert(plausible_clock(n));
  for(uint32_t base:{0U,UINT32_MAX-75U}){
    for(uint32_t age=0;age<1000;++age){
      assert(wait_ms(base+age,base,false,true)==100);
      assert(wait_ms(base+age,base,true,false)==0);
      const uint32_t wait=wait_ms(base+age,base,true,true);
      if(age>=STALE_MS)assert(wait==0);
      else assert(wait>0 && wait<=100 && age+wait<=STALE_MS);
    }
    Detector fallback;
    Sample f{};f.bytes=20;
    for(uint32_t offset:{0U,1000U,2000U}){
      f.at=base+offset;
      assert(!fallback.feed(f,true) && fallback.count==1 && !fallback.established);
    }
    f.at+=50;assert(!fallback.feed(f,true)&&fallback.count==2);
    f.at+=50;assert(fallback.feed(f,true)&&fallback.count==3&&!fallback.extended);
    f.at+=STALE_MS;assert(!fallback.feed(f,true)&&fallback.count==1&&!fallback.established);
    f.at+=50;assert(!fallback.feed(f,true));fallback.invalid();
    f.at+=50;assert(!fallback.feed(f,true)&&fallback.count==1);
    f.bytes=33;
    for(int i=0;i<3;++i){f.at+=50;assert(fallback.feed(f)==(i==2));}
    assert(fallback.extended&&fallback.established);
  }
  puts("PASS MHI short fallback requires three fresh frames, clock filtering, stale TX deadlines and rollover");
  // Independent fixed example, AC on in COOL at 24 C, medium, 25 C return.
  uint8_t b[36]={0x6c,0x80,4,0x89,0x81,48,161,0,0,0,0,0,0,0,0,0,0,0,2,0xcb};
  Sample s; State a;
  assert(decode(b,160,100,s));
  s.apply(a);
  assert(a.power && a.mode==Mode::COOL && a.temperature==25 && a.target==24 && a.speed==3);
  assert(!a.value_valid[16] && a.value_valid[14] && !a.values[14]);
  for(int n=0;n<=288;n++) if(n!=160&&n!=264) assert(!decode(b,n,0,s));
  uint8_t variant[36];std::memcpy(variant,b,36);
  variant[0]=0x6d;variant[3]=0xc9;variant[4]=1;variant[19]=0x8c;
  Sample v;assert(decode(variant,160,120,v)&&v.vertical_known&&v.vertical);
  variant[3]=9;variant[19]=0xcc;variant[18]=1;
  assert(decode(variant,160,140,v)&&!v.vertical_known);
  Detector d;
  assert(!d.feed(s));assert(!d.feed(s));d.invalid();
  for(int i=0;i<22;i++){s.at+=50;assert(!d.feed(s));}
  assert(d.extended);
  s.at+=50;assert(d.feed(s)&&!d.extended);
  b[21]=2;b[22]=1;b[32]=0x9b;
  assert(decode(b,264,1500,s));
  s.apply(a);assert(a.value_valid[16] && a.values[16]);
  for(int i=0;i<264;i++){
    b[i/8]^=1<<(i%8);assert(!decode(b,264,0,s));b[i/8]^=1<<(i%8);
  }
  for(int i=0;i<3;i++) {s.at+=50;assert(d.feed(s)==(i==2));}
  assert(d.extended);s.at+=600;assert(!d.feed(s));
  const int modes[]={1,8,3,7,4};
  for(int mode=0;mode<5;mode++)for(int f=0;f<=3;f++)for(int t=16;t<=30;t++)
    for(int up=0;up<2;up++)for(int lr=0;lr<2;lr++)for(int phase=0;phase<2;phase++){
      reply(b,true,phase,s,{1,modes[mode],float(t),f,up,lr});
      assert(b[0]==170 && b[2]==7 && b[3]==(0xa3|(mode<<2)|(up<<6)));
      assert(b[4]==((up?0:128)|(f?7+f:15)) && b[5]==128+t*2);
      assert(b[17]==phase*4 && b[21]==(lr?0:18) && b[22]==2+lr);
      unsigned check=0;for(int k=0;k<18;k++)check+=b[k];
      assert(check==256*b[18]+b[19]);
      for(int k=18;k<32;k++)check+=b[k];assert((check&255)==b[32]);
    }
  reply(b,false,true,s,{-1,-1,NAN,0,-1,1});assert(b[0]==169 && !b[3] && b[4]==15 && !b[22]);
  Command c; c.merge({1,3,22});c.merge({-1,-1,NAN,2,1,1});
  c.merge({0});reply(b,true,false,s,c);assert(b[3]==2&&!b[4]&&!b[5]&&!b[22]);
  reply(b,true,true,s,{});assert(!b[3]&&!b[4]&&!b[5]&&!b[22]&&b[6]==255);
  puts("PASS CNS short, long, corruption, detection and 2400 setting combinations");
}
