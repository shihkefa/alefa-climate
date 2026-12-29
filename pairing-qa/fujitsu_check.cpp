// Host only, C++17. Independent response encoding and fixed protocol examples.
#include "../universal_c6_components/appliance_auto/fujitsu_protocol.h"
#include <cassert>
#include <cstdio>
using namespace esphome::appliance_auto;
using namespace esphome::appliance_auto::fujitsu;
Frame response(std::initializer_list<std::pair<uint16_t,uint16_t>> entries) {
  Frame f{3,0,0,0,uint8_t(1+4*entries.size()),1};
  for(auto e:entries) for(auto v:{e.first,e.second}){
    f.push_back(v>>8);f.push_back(v&255);
  }
  unsigned total=0;for(auto x:f)total+=x;
  f.push_back((65535-total)>>8);f.push_back((65535-total)&255);
  return f;
}
int main(){
  assert(query(Step::INIT1)==Frame({0,0,0,0,4,0,0,0,0,0xff,0xfb}));
  assert(query(Step::INIT2)==Frame({1,0,0,0,4,0,4,0,1,0xff,0xf5}));
  // Fixed bytes captured from the C3, including all three read checksums.
  assert(query(Step::CAP)==Frame({3,0,0,0,0x16,1,0x30,1,0x31,1,0x42,1,0x43,1,0x50,1,0x51,
                                 1,0x52,1,0x53,1,0x70,1,0x71,1,0x93,0xfc,0x3b}));
  assert(query(Step::A)==Frame({3,0,0,0,0x12,16,0,16,1,16,2,16,3,16,0x11,16,0x23,
                               16,0xa0,16,0xa9,16,0x33,0xfd,0xa4}));
  assert(query(Step::B)==Frame({3,0,0,0,0x12,17,0,17,1,17,2,17,8,17,0x20,17,0x21,
                               17,0x44,32,0x20,32,0x21,0xfe,0x62}));
  assert(query(Step::VERIFY).empty()&&query(Step::WRITE).empty());
  assert(INTERVAL_MS==400&&RESPONSE_MS==200&&MAX_MISSED==5);
  assert(next_request_ms(100,300)==500&&next_request_ms(100,501)==501);
  assert(next_request_ms(0xfffffff0,2)==384);
  // Standalone framing example from the author's protocol test.
  const Frame req=read({1,257}),reply=response({{1,0},{257,0}});
  assert(req==Frame({3,0,0,0,4,0,1,1,1,0xff,0xf5}));
  assert(matches(req,reply)&&matches(req,response({{257,2},{1,3}})));
  assert(!matches(req,req)&&!matches(req,response({{257,1},{257,2}})));
  assert(!matches(req,response({{1,0}}))&&!matches(req,response({{1,0},{258,0}})));
  assert(!matches(read({1,1}),reply));
  for(size_t i=0;i<reply.size();++i){Frame bad=reply;bad[i]^=1;assert(!matches(req,bad));}
  Session ses;Frame rx;
  for(unsigned i=0;i<50000;++i){
    assert(!feed(ses,rx,req,uint8_t(i*71),i));assert(rx.size()<=128);
  }
  int hits=0;
  for(auto byte:reply)hits+=feed(ses,rx,req,byte,50000);
  assert(hits==1);
  rx.clear();
  for(size_t i=0;i<reply.size();++i)
    assert(feed(ses,rx,req,reply[i],i<6?51000:51035)==(i+1==reply.size()));
  for(const auto step:{Step::INIT1,Step::INIT2}){
    const auto handshake=query(step);
    rx.clear();
    for(auto transient:{0xfe,0xfc,1-handshake[0]}){
      for(auto byte:finish({uint8_t(transient),0,0,0,0,2}))
        assert(!feed(ses,rx,handshake,byte,52000));
    }
    hits=0;
    for(auto byte:finish({handshake[0],0,0,0,0,1}))hits+=feed(ses,rx,handshake,byte,52001);
    assert(hits==1&&matches(handshake,rx));
    rx.clear();hits=0;
    for(auto byte:finish({handshake[0],0,0,0,0,0}))hits+=feed(ses,rx,handshake,byte,52002);
    assert(hits==1&&!matches(handshake,rx));
  }
  ServiceCapabilities c;
  features(Step::CAP,response({{0x0131,1},{0x0143,0xffff},{0x0150,1},{0x0170,0}}),c);
  assert(feature_mask(c)==9);
  State s;
  const uint16_t speeds[]={0,2,5,8,11};
  for(int i=0;i<5;i++)for(int k=0;k<5;k++){
    auto f=response({{POWER,1},{MODE,uint16_t(i)},{FAN,speeds[k]},{TARGET,235},{0x1033,0x1b71},{VSWING,1},{HSWING,1}});
    assert(status(f,c,s)&&s.mode==decode_mode(i)&&encode_mode(int(s.mode))==i);
    assert(s.speed==k&&s.target==23.5f&&s.temperature==20.f);
    assert(s.value_valid[14]&&!s.value_valid[16]);
  }
  assert(!status(response({{POWER,1},{MODE,9},{FAN,5}}),c,s));
  assert(!status(response({{POWER,0},{MODE,1},{FAN,3}}),c,s));
  assert(!status(response({{POWER,3},{MODE,1},{FAN,0}}),c,s));
  assert(std::isnan(temperature(0xffff))&&std::isnan(temperature(0xffff,true)));
  assert(temperature(0xfffe,true)==-50.27f&&temperature(0)==-50.25f);
  assert(temperature(4900,true)==-1.25f);
  assert(status(response({{POWER,0},{MODE,2},{FAN,5},{TARGET,0xffff},{0x1033,0xffff}}),c,s));
  assert(!s.power&&s.mode==Mode::OFF&&s.fu_mode==Mode::DRY&&std::isnan(s.temperature)&&std::isnan(s.target));
  auxiliary(response({{ECO,0},{BOOST,1},{0x1101,0},{0x1144,0},{0x2020,8125}}),c,s);
  assert(s.fu_outdoor==31);
  assert(!feature_command(s,c,27,1).empty()&&feature_command(s,c,26,1).empty());
  assert(feature_command(s,c,30,1).empty()&&feature_command(s,c,16,0).empty());
  const Frame automatic=control(s,Mode::COOL,-1,-1,NAN,0);
  assert(automatic==Frame({2,0,0,0,4,0x10,3,0,0,0xff,0xe6}));
  assert(confirmed(automatic,response({{FAN,0}}))&&!confirmed(automatic,response({{FAN,5}})));
  for(int k=0;k<=4;k++){
    auto f=control(s,Mode::COOL,-1,-1,NAN,k);
    assert(f.size()==11&&get(f,5)==FAN&&get(f,7)==(k==4?2:k==0?0:k*3+2));
  }
  assert(control(s,Mode::FAN,-1,-1,23,-1).empty());
  assert(get(control(s,Mode::HEAT,-1,-1,16,-1),7)==160);
  assert(get(control(s,Mode::AUTO,-1,-1,16,-1),7)==180);
  assert(get(control(s,Mode::COOL,-1,-1,22.5f,-1),7)==225);
  const auto heat=control(s,Mode::COOL,1,4,16.5f,3);
  assert(confirmed(heat,response({{POWER,1},{MODE,4},{TARGET,165},{FAN,11}})));
  assert(confirmed(merge(heat,control(s,Mode::HEAT,1,3,NAN,-1)),response({{POWER,1},{MODE,1},{TARGET,180},{FAN,11}})));
  assert(confirmed(merge(heat,control(s,Mode::HEAT,1,7,NAN,-1)),response({{POWER,1},{MODE,3},{FAN,11}})));
  assert(confirmed(merge(heat,control(s,Mode::HEAT,0,4,17,1)),response({{POWER,0}})));
  {
    Frame plan=heat,written;
    for(auto id:{MODE,POWER,TARGET,FAN}){
      const Frame one=take_one(plan,s,written);
      assert(valid(one)&&one[4]==4&&get(one,5)==id);
      assert(append_written(written,one));
    }
    assert(plan.empty()&&verify_query(written)==read({MODE,POWER,TARGET,FAN}));
    assert(written==heat&&confirmed(written,response({{MODE,4},{POWER,1},{TARGET,165},{FAN,11}})));
    plan=heat;assert(take_one(plan,s,written).empty()&&plan.empty());
    plan=control(s,Mode::HEAT,0,-1,NAN,-1);
    const Frame off=take_one(plan,s,written);
    assert(valid(off)&&append_written(written,off));
    assert(verify_query(written)==read({MODE,POWER,TARGET,FAN}));
    const auto last=response({{MODE,4},{POWER,0},{TARGET,165},{FAN,11}});
    assert(confirmed(written,last)&&apply_readback(last,c,s));
    assert(!s.power&&s.fu_mode==Mode::HEAT&&s.target==16.5f&&s.speed==4);
    assert(!apply_readback(response({{POWER,1},{FAN,3}}),c,s)&&!s.power);
    assert(!apply_readback(response({{POWER,1},{POWER,0}}),c,s));
    assert(!append_written(written,req));
    // The C3 sends only POWER=1 when the stopped unit is already in HEAT.
    plan=heat;written.clear();
    const Frame on=take_one(plan,s,written);
    assert(on==Frame({2,0,0,0,4,16,0,0,1,0xff,0xe8}));
    assert(take_one(plan,s,written).empty());
    assert(apply_readback(response({{POWER,1}}),c,s)&&s.mode==Mode::HEAT);
    // Switching running HEAT to COOL does not also resend POWER=1.
    plan=control(s,Mode::HEAT,1,int(Mode::COOL),NAN,-1);
    assert(get(take_one(plan,s,written),5)==MODE&&take_one(plan,s,written).empty());
    assert(apply_readback(response({{MODE,1},{TARGET,245},{FAN,0}}),c,s));
    assert(s.power&&s.mode==Mode::COOL&&s.target==24.5f&&s.speed==0);
    features(Step::CAP,response({{0x0131,1},{0x0143,1},{0x0150,1},{0x0170,1}}),c);
    assert(feature_mask(c)==15);
    assert(apply_readback(response({{VSWING,0},{HSWING,0},{ECO,0},{BOOST,0}}),c,s));
    plan=merge(feature_command(s,c,14,1),feature_command(s,c,16,1));
    for(auto id:{VSWING,HSWING}){
      const Frame one=take_one(plan,s,written);
      assert(valid(one)&&one[4]==4&&get(one,5)==id&&append_written(written,one));
    }
    assert(verify_query(written)==read({VSWING,HSWING}));
    assert(apply_readback(response({{VSWING,1},{HSWING,1}}),c,s));
    assert(s.values[14]&&s.values[16]);
  }
  for(int flag=0;flag<2;++flag){
    s.fu_drying=flag;s.fu_min_heat=!flag;
    assert(locked(s)&&control(s,Mode::AUTO,1,3,22,2).empty());
    assert(feature_command(s,c,27,1).empty());
    assert(confirmed(control(s,Mode::AUTO,0,-1,NAN,-1),response({{POWER,0}})));
  }
  std::puts("PASS: Fujitsu C3 INIT1/INIT2/CAP/A/B, 50k noise bytes, fragmented replies, mode/fan, temperatures, locks, single writes and ordered combined readback");
}
