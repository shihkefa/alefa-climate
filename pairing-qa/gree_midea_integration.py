"""Emulate the Gree and Midea indoor units for the extracted AFW01 bus driver."""
TESTS = r'''
namespace gm_test {
using Bytes=std::vector<uint8_t>;
// Generate replies independently. Reference CRC polynomial 0x31 (reflected).
Bytes report(bool g,bool on=true,int fan=2,int target=24,int swing=0,bool ack=false) {
  if(g){
    Bytes r(52);
    r[0]=r[1]=0x7e;r[2]=r[3]=0x31;r[6]=0x40;r[8]=(on?128:0)+16+fan;
    r[9]=(target-16)*16;r[10]=r[11]=2;r[12]=swing;r[46]=67;r[48]=69;
    for(size_t i=2;i+1<r.size();++i)r.back()+=r[i];
    return r;
  }
  Bytes r(35);
  r[0]=0xaa;r[1]=34;r[2]=0xac;r[8]=3;r[9]=ack?2:3;r[10]=0xc0;
  r[11]=on;r[12]=64+target-16;r[13]=fan?fan*20+20:102;
  r[14]=r[15]=127;r[17]=48+swing;r[21]=104;
  uint8_t v=0;
  for(int i=10;i<33;++i){
    for(int b=0;b<8;b++){
      bool x=((v>>7)^(r[i]>>b))&1;
      v<<=1;if(x)v^=0x31;
    }
  }
  for(int b=0;b<8;++b)r[33]|=((v>>b)&1)<<(7-b);
  for(int i=1;i<=33;++i)r[34]-=r[i];
  return r;
}
void tick(ApplianceAuto &h) {
  size_t before=h.output.size();now_ms=h.next_ms_;h.loop();
  CHECK(h.waiting_ && h.output.size()==before+1 && !h.failed);
}
bool read_only(const Bytes &q,bool g){
  return g ? (q.size()==50||q.size()==47)&&q[0]==0x7e&&q[3]==1&&q[7]==0&&(q.size()==47||(q[15]&8))
           : q.size()==34&&q[0]==0xaa&&q[2]==0xac&&q[9]==3&&q[10]==0x41&&q[11]==0x81;
}
void start(ApplianceAuto &h,bool g,bool second=false){
  CHECK(h.candidate_==(g?ac_uart::GREE:ac_uart::MIDEA));
  CHECK(h.bus.baud==(g?4800:9600)&&h.bus.bits==8&&h.bus.parity==(g?2:0)&&h.bus.stops==1);
  CHECK(!h.detected_.inverted&&!uart_inverted&&!h.online()&&!h.profile_saved);
  tick(h);CHECK(read_only(h.request_,g));
  CHECK(g?h.request_[2]==0x2f:h.request_[8]==3);
  if(second){
    now_ms+=1101;h.receive_();CHECK(!h.waiting_&&!h.online());
    tick(h);CHECK(read_only(h.request_,g));
    CHECK(g?h.request_[2]==0x2c:h.request_[8]==0);
  }
  feed(h,h.request_);feed(h,report(!g));
  auto r=report(g),bad=r;bad.back()^=1;feed(h,bad);
  CHECK(h.waiting_&&!h.online()&&!h.profile_saved);
  feed(h,Bytes(r.begin(),r.begin()+12));CHECK(h.waiting_);
  feed(h,Bytes(r.begin()+12,r.end()));CHECK(!h.waiting_&&!h.online()&&!h.profile_saved);
  CHECK(!h.portal_control("power",-1,1)&&!h.control_ready_.load());
  feed(h,r);CHECK(!h.profile_saved&&!h.online());
  tick(h);CHECK(read_only(h.request_,g));
  feed(h,r);
}
void test(bool g){
  const uint8_t slot=g?ac_uart::GREE:ac_uart::MIDEA;
  const Profile p=g?Profile::GREE_AC:Profile::MIDEA_AC;
  ApplianceAuto cold;cold.begin_probe_(0);
  // Run the real timeout scan from TaiSEIA through both inverted variants.
  for(int i=0;i<22 && cold.candidate_!=slot;++i){
    tick(cold);now_ms+=2100;cold.receive_();
    CHECK(!cold.profile_saved&&!cold.online());
  }
  start(cold,g,true);
  CHECK(cold.profile_saved&&cold.saved_profile.type==p&&!cold.saved_profile.inverted);
  CHECK(cold.rebooting_&&!cold.online());
  ApplianceAuto h;h.stored_=cold.saved_profile;h.profile_=p;
  h.spi_started_=true;h.listening_=true;h.listen_since_=now_ms;
  now_ms+=1300;h.loop();start(h,g);
  CHECK(h.online()&&h.control_ready_.load()&&!h.beeper_armed_);
  CHECK(h.native_climate_.current_temperature==27&&h.native_climate_.target_temperature==24);
  CHECK(h.native_climate_.fan_mode==CLIMATE_FAN_MEDIUM);
  CHECK(h.snapshot_json_.find(g?"\"protocol\":\"Gree\"":"\"protocol\":\"Midea\"")!=std::string::npos);
  CHECK(!h.portal_control("target",-1,31)&&!h.portal_control("service",30,1));
  CHECK(h.portal_control("fan",-1,0));
  h.matter_vertical_swing(2);h.request_service(16,1);
  CHECK(h.request_external_control(-1,-1,22,-1));
  tick(h);
  auto tx=h.request_;
  CHECK(g ? tx[7]==0xaf && tx[8]==0x90 && tx[9]==0x60 && tx[12]==0x11 :
            tx[9]==2 && tx[10]==64 && tx[11]==3 && tx[12]==70 && tx[13]==102 && tx[17]==63);
  CHECK(h.state_.target==24&&h.state_.speed==3);
  feed(h,tx);CHECK(h.waiting_);feed(h,report(g,true,0,22,g?17:15,true));
  CHECK(h.state_.target==24&&h.state_.speed==3&&!h.waiting_);
  // A subsequent power change must not suppress write verification.
  h.request_power(false);
  if(g){
    tick(h);CHECK(h.request_[7]==0&&!(h.request_[15]&8)&&h.request_[8]==tx[8]);
    feed(h,report(g));
  }
  tick(h);CHECK(read_only(h.request_,g));feed(h,report(g,true,0,22,g?17:15));
  CHECK(h.state_.speed==0&&h.state_.power&&h.state_.target==22);
  CHECK(h.native_climate_.fan_mode==CLIMATE_FAN_AUTO&&h.native_climate_.swing_mode==CLIMATE_SWING_BOTH);
  tick(h);CHECK(g?!(h.request_[8]&128):!(h.request_[11]&1));
  now_ms+=1101;h.receive_(); // no write reply; never retry
  if(g){tick(h);CHECK(h.request_[7]==0);now_ms+=1101;h.receive_();}
  tick(h);CHECK(read_only(h.request_,g));feed(h,report(g,false,0,22));
  CHECK(!h.state_.power&&h.state_.ac_mode==Mode::COOL&&h.online());
  h.matter_fan_mode(5);CHECK(h.request_external_control(-1,4,NAN,-1));
  tick(h);CHECK(g?h.request_[8]==0x40:!(h.request_[11]&1)&&(h.request_[12]>>5)==4);
  feed(h,report(g,false,0,22,0,true));
  if(g){tick(h);feed(h,report(g,false));}
  tick(h);CHECK(read_only(h.request_,g));
  h.request_power(true);now_ms+=1101;h.receive_();
  CHECK(!h.online()&&!h.control_ready_.load()&&!h.ac_bus_.busy()&&h.candidate_==slot);
  CHECK(!h.portal_control("power",-1,1));
  ApplianceAuto wrong;wrong.profile_=Profile::TAI_AC;wrong.stored_.type=Profile::TAI_AC;
  wrong.begin_probe_(slot);start(wrong,g);
  CHECK(wrong.mismatch_&&!wrong.profile_saved&&!wrong.online());
  ApplianceAuto late;late.begin_probe_(slot);tick(late);feed(late,report(g));tick(late);
  now_ms+=1101;feed(late,report(g));
  CHECK(!late.online()&&!late.profile_saved&&late.candidate_!=slot);
}
}
void gm_workflow(){
  now_ms=UINT32_MAX-5000;
  gm_test::test(true);gm_test::test(false);
  puts("PASS: Gree and Midea scan, framing, fallback, two reads, timeout/wrap, mismatch, reboot, auto fan, both swings, standby, coalescing, readback, offline gating");
}
'''

