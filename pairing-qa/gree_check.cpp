// C++17 host regression. Public UART examples plus synthetic frames.
#include "../universal_c6_components/appliance_auto/gree_protocol.h"
#include <cassert>
#include <cstdio>
#include <numeric>
using namespace esphome::appliance_auto;
using namespace esphome::appliance_auto::gree;

static uint8_t checksum(const Frame &f) {
  return std::accumulate(f.begin()+2,f.end()-1,0)&255;
}
static Frame response(uint8_t status,uint8_t target,uint8_t swing,size_t n=50) {
  Frame r(n,0);
  r[0]=r[1]=0x7e;r[2]=uint8_t(n-3);r[3]=0x31;
  r[8]=status;r[9]=(target-16)*16;r[10]=2;r[11]=2;
  r[12]=swing;r[46]=62;r.back()=checksum(r);
  return r;
}
static int inject(Session &session,const Frame &r,State &out,uint32_t now=0) {
  int found=0;
  for(auto b:r){found+=feed(session,b,now,out);now+=2;}
  return found;
}
int main() {
  // Published captures reconstructed from their nonzero bytes. No embedded
  // device IDs. Include a final checksum equal to sync and both RX lengths.
  // https://github.com/piotrva/esphome_gree_ac/issues/2#issuecomment-3016198954
  // https://github.com/piotrva/esphome_gree_ac/issues/3#issuecomment-2108795867
  {
    Session observed;
    State sample;
    Frame r(52,0);
    r[0]=r[1]=0x7e;r[2]=r[3]=0x31;r[6]=0x40;r[8]=0x90;r[9]=0x80;
    r[10]=r[11]=2;r[12]=0x40;r[46]=0x43;r[48]=0x45;r[51]=0x7e;
    assert(inject(observed,r,sample)==1 && sample.temperature==27 && sample.target==24);
    Frame t(50,0);
    t[0]=t[1]=0x7e;t[2]=0x2f;t[3]=1;t[7]=0xaf;t[8]=0x90;t[9]=0x70;
    t[10]=t[11]=2;t[12]=0x40;t[43]=2;t[49]=0x25;
    assert(control(observed,sample,-1,-1,23,-1,-1,-1)==t);
    Frame release=clear(t);
    t[7]=0;t[49]=0x76;
    assert(release==t);
    r.resize(50);
    r[2]=0x2f;r[8]=0x10;r[9]=0x90;r[12]=0;r[28]=0x19;r[46]=r[48]=0;r[49]=0x5d;
    assert(inject(observed,r,sample)==1 && !sample.power && sample.target==25);
    t[8]=0x10;t[9]=0x90;t[12]=0;t[15]=8;t[49]=0xde;
    assert(query(observed)==t);
  }
  Session session;
  State s;
  Frame probe(50,0);
  probe[0]=probe[1]=0x7e;probe[2]=0x2f;probe[3]=1;
  probe[11]=2;probe[15]=8;probe[43]=2;probe[49]=0x3c;
  assert(query(session)==probe);
  assert(inject(session,probe,s)==0);
  assert(control(session,s,1,-1,NAN,-1,-1,-1).empty());
  Frame reply=response(0x92,24,0x14);
  assert(inject(session,reply,s,100)==1);
  assert(s.power && s.mode==Mode::COOL && s.speed==3 && s.target==24 && s.temperature==22);
  assert(s.values[14] && !s.values[16] && s.value_valid[14] && s.value_valid[16]);
  Frame sent=control(session,s,-1,-1,NAN,0,-1,-1);
  assert(sent[8]==0x90 && sent[7]==0xaf && sent[15]==0 && sent[12]==0x14);
  assert(sent.back()==checksum(sent) && s.speed==3 && session.last==reply);
  Frame cleared=clear(sent);
  assert(cleared[7]==0 && cleared[15]==0 && cleared[8]==0x90 && cleared.back()==checksum(cleared));
  assert(clear(probe).empty() && clear(cleared).empty() && clear(reply).empty() && clear({}).empty());
  assert(inject(session,sent,s)==0 && inject(session,cleared,s)==0);
  for(size_t i=0;i<reply.size();++i){
    Frame bad=reply;bad[i]^=1;
    assert(!inject(session,bad,s));
    assert(session.last==reply && s.mode==Mode::COOL);
    Frame invalid=sent;invalid[i]^=1;
    assert(clear(invalid).empty());
  }
  assert(!inject(session,response(0xf1,22,0x44),s));
  assert(!inject(session,response(0x81,31,0x44),s));
  {
    Session imperial;
    State standby;
    Frame warm=response(0x40,31,0x44);
    warm[11]|=0xc0;warm.back()=checksum(warm);
    assert(inject(imperial,warm,standby)==1 && standby.target==31);
    assert(control(imperial,standby,1,-1,NAN,-1,-1,-1)[9]==0xf0);
    assert(control(imperial,standby,-1,-1,31,-1,-1,-1).empty());
    assert(control(imperial,standby,-1,-1,30,-1,-1,-1)[9]==0xe0);
  }
  Frame wrong=reply;wrong[3]=0x33;wrong.back()=checksum(wrong);
  assert(!inject(session,wrong,s));
  assert(!inject(session,response(0x91,23,0x11,51),s));
  assert(session.last==reply);
  assert(control(session,s,-1,-1,NAN,-1,-1,-1).empty());
  assert(control(session,s,2,-1,NAN,-1,-1,-1).empty());
  assert(control(session,s,-1,2,NAN,-1,-1,-1).empty());
  assert(control(session,s,-1,-1,15,-1,-1,-1).empty());
  assert(control(session,s,-1,-1,31,-1,-1,-1).empty());
  assert(control(session,s,-1,-1,INFINITY,-1,-1,-1).empty());
  assert(control(session,s,-1,-1,NAN,4,-1,-1).empty());
  assert(control(session,s,-1,-1,NAN,-1,2,-1).empty());
  assert(control(session,s,-1,-1,NAN,-1,-1,-2).empty());
  Session stream;
  for(unsigned i=0;i<50000;++i){
    assert(!feed(stream,uint8_t(i*31),i,s));
    assert(stream.rx.size()<=52);
  }
  // Noise and truncation with and without an idle gap, and clock rollover.
  Frame part(reply.begin(),reply.begin()+35);
  assert(!inject(stream,part,s,51000));
  assert(inject(stream,reply,s,51070)==1);
  assert(!inject(stream,part,s,51500));
  assert(!inject(stream,Frame(reply.begin()+35,reply.end()),s,52000));
  assert(inject(stream,reply,s,0xfffffff0)==1);
  // Status-only bytes must not be replayed. Preserve sleep, X-Fan, plasma,
  // display mode, eco, quiet and both vane angles across a setpoint write.
  Frame rich=response(0x9b,22,0x96,52);
  rich[10]=0x0f;rich[11]=0xc2;rich[13]=0x20;rich[15]=0x40;rich[20]=8;
  rich[28]=0x23;rich[46]=0xff;rich.back()=checksum(rich);
  assert(inject(session,rich,s)==1);
  assert(s.values[14] && !s.values[16] && std::isnan(s.temperature));
  Frame only=control(session,s,-1,-1,26,-1,-1,-1);
  assert(only[4]==4 && only[8]==0x9b && only[9]==0xa0 && only[10]==0x0f &&
         only[11]==0x82 && only[12]==0x96 && only[13]==0x20 && only[15]==0x40 &&
         only[20]==8 && only[28]==0 && only[46]==0);
  assert(query(session)[7]==0 && query(session)[15]==0x48);
  Frame automatic=control(session,s,-1,-1,NAN,0,-1,-1);
  assert(automatic[8]==0x98 && automatic[20]==0 && automatic[10]==0x0e);
  assert(control(session,s,-1,-1,NAN,-1,0,-1)[12]==0x46);
  assert(control(session,s,-1,-1,NAN,-1,-1,1)[12]==0x91);
  for(bool short_poll:{false,true}){
    Session current;
    current.short_poll=short_poll;
    if(short_poll){
      Frame q(47,0);
      q[0]=q[1]=0x7e;q[2]=0x2c;q[3]=1;q[10]=q[11]=2;q.back()=0x31;
      assert(query(current)==q);
    }
    constexpr Mode modes[]{Mode::AUTO,Mode::COOL,Mode::DRY,Mode::FAN,Mode::HEAT};
    constexpr uint8_t speeds[]{0,2,3,4};
    for(int m=0;m<5;++m)for(int fan=0;fan<4;++fan)for(int temp=16;temp<=30;++temp)
    for(int v=0;v<=1;++v)for(int h=0;h<=1;++h){
      uint8_t raw=(m<<4)|fan;
      Frame rx=response(raw,temp,0x44,temp%2?50:52);
      assert(inject(current,rx,s)==1);
      assert(!s.power && s.mode==Mode::OFF && s.ac_mode==modes[m] && s.speed==speeds[fan]);
      Frame tx=control(current,s,1,int(modes[m]),float(temp),fan,v,h);
      assert(tx.size()==(short_poll?47:50) && tx[2]+3U==tx.size());
      assert(tx[7]==0xaf && tx[8]==(short_poll&&m==2?0xa1:0x80+raw));
      assert(tx[9]==(temp-16)*16 && tx[12]==(v?0x10:0x40)+(h?1:4));
      assert(tx.back()==checksum(tx) && !clear(tx).empty());
      Frame status=response(tx[8],temp,tx[12]);
      assert(inject(current,status,s)==1 && s.mode==modes[m] && s.target==temp);
      assert(s.power && s.values[14]==v && s.values[16]==h);
      Frame off=control(current,s,0,-1,NAN,-1,-1,-1);
      assert(off[8]==(tx[8]&0x7f));
      Frame poll=query(current);
      assert(poll[7]==0 && poll[15]==(short_poll?0:8) && poll.back()==checksum(poll));
    }
  }
  std::puts("PASS Gree 2400 combinations, standby, AF/clear, two read-only probes, malformed frames and resync");
}
