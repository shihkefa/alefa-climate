"""AFW01 cross-protocol UART regressions for uart_workflow_0623_check.py.

The harness exercises extracted production methods. All indoor responses here
are synthetic, including the conflicting TaiSEIA snapshots. No serial I/O.
"""
TESTS = r'''
namespace legacy_id {
using Bytes=std::vector<uint8_t>;
using Phase=ApplianceAuto::Phase;
Bytes tai(uint8_t command,Bytes data) {
  Bytes f{uint8_t(data.size()+4),0,command};
  f.insert(f.end(),data.begin(),data.end());
  uint8_t check=0;for(auto b:f)check^=b;
  f.push_back(check);return f;
}
Bytes identity(uint8_t id){return tai(4,{0,id});}
// The AC vertical vane at service 14 equals 1. A parser trusting power and
// service 14 alone will misread this as a dehumidifier operating at low speed.
const Bytes air=tai(8,{0,0,1,1,0,4,2,0,3,3,0,24,4,0,26,14,0,1,40,4,210});
const Bytes dry=tai(8,{0,0,1,1,0,1,2,0,0,3,0,60,7,0,61,10,0,0,14,0,3});
const Bytes g1={6,2,'G','1','1','3',76,'5',93,3};
const Bytes gc={6,2,'G','C','S','I','M','1',164,3};
void offline(ApplianceAuto &h) {
  CHECK(!h.online()&&!h.profile_saved&&!h.rebooting_&&!h.control_ready_.load());
  CHECK(!h.portal_control("power",-1,1));
}
void expired(ApplianceAuto &h,const Bytes &r,uint32_t delay=701) {
  CHECK(h.waiting_);now_ms=h.sent_ms_+delay;feed(h,r);
  CHECK(!h.waiting_);offline(h);
}
void start_tai(ApplianceAuto &h,uint8_t id,bool noise=false){
  h.begin_probe_(0);query(h);
  CHECK(h.bus.baud==9600&&h.bus.parity==0&&h.bus.stops==1&&!uart_inverted);
  // Registration, brand, model and capabilities can be absent.
  now_ms+=701;h.receive_();
  for(int i=0;i<2;i++){
    query(h);CHECK(h.request_==tai(4,{255,255}));feed(h,h.request_);
    CHECK(h.waiting_);offline(h);
    auto r=identity(id);
    if(noise)r.insert(r.begin(),0xaa); // Stray Midea sync, not a 170-byte frame.
    feed(h,r);CHECK(!h.waiting_);offline(h);
  }
  CHECK(h.phase_==Phase::BRAND);
  for(uint8_t service:{5,6,7}){
    query(h);CHECK(h.request_==tai(service,{255,255}));
    now_ms+=701;h.receive_();offline(h);
  }
  CHECK(h.phase_==Phase::STATUS1);
}
void statuses(ApplianceAuto &h,const Bytes &r){
  for(int i=0;i<2;i++){
    query(h);CHECK(h.request_==tai(8,{255,255}));feed(h,r);
    CHECK(!h.waiting_);offline(h);
  }
  CHECK(h.phase_==Phase::VERIFY_ID);
  query(h);CHECK(h.request_==tai(4,{255,255}));
}
void tai_checks(){
  for(uint8_t id:{1,4}){
    const auto &good=id==1?air:dry;
    const auto &bad=id==1?dry:air;
    const Profile profile=id==1?Profile::TAI_AC:Profile::TAI_DEHUM;
    ApplianceAuto cold;start_tai(cold,id,true);statuses(cold,good);
    feed(cold,cold.request_);CHECK(cold.waiting_);offline(cold);
    feed(cold,identity(id));
    CHECK(cold.profile_saved&&cold.saved_profile.type==profile&&cold.rebooting_&&!cold.online());
    ApplianceAuto live;live.profile_=profile;live.stored_=cold.saved_profile;
    start_tai(live,id);statuses(live,good);feed(live,identity(id));
    CHECK(live.online()&&live.control_ready_.load()&&!live.profile_saved);
    live.poll_();feed(live,bad);offline(live);
    CHECK(!live.beeper_armed_&&live.commands_.empty());
    start_tai(live,id);statuses(live,good);feed(live,identity(id));CHECK(live.online());
    // A contradictory unsolicited reply is not a delta on the previous unit.
    feed(live,bad);offline(live);CHECK(!live.beeper_armed_&&live.commands_.empty());
    start_tai(live,id);statuses(live,good);feed(live,identity(id));CHECK(live.online());
    // No stale packet may unlock command traffic between losing the write ACK
    // and the main loop scheduling its next probe.
    live.request_power(false);now_ms=live.next_ms_;live.loop();
    CHECK(live.waiting_&&live.purpose_==ApplianceAuto::Purpose::WRITE);
    now_ms+=701;live.receive_();offline(live);
    feed(live,good);offline(live);
    ApplianceAuto changed;start_tai(changed,id);statuses(changed,good);
    feed(changed,identity(id==1?4:1));offline(changed);
    ApplianceAuto no_final;start_tai(no_final,id);statuses(no_final,good);
    expired(no_final,identity(id));
    ApplianceAuto late;start_tai(late,id);query(late);feed(late,good);query(late);
    expired(late,good);CHECK(late.phase_!=Phase::VERIFY_ID);
    // IDs belong to one unit, full reports belong to a different class.
    // An implementation may reject immediately or wait out that transaction.
    ApplianceAuto swap;start_tai(swap,id);
    for(int i=0;i<2&&swap.candidate_==0;++i){
      query(swap);feed(swap,bad);offline(swap);
      if(swap.waiting_) {now_ms+=701;swap.receive_();offline(swap);}
    }
    CHECK(swap.phase_!=Phase::VERIFY_ID);
  }
}
void s21_checks(){
  ApplianceAuto h;h.begin_probe_(2);query(h);
  CHECK(h.bus.baud==2400&&h.bus.parity==2&&h.bus.stops==2&&!uart_inverted);
  Bytes rx{6};rx.insert(rx.end(),h.request_.begin(),h.request_.end());
  rx.insert(rx.end(),g1.begin()+1,g1.end());feed(h,rx);
  CHECK(!h.waiting_&&h.phase_==Phase::STATUS2&&h.candidate_==2);offline(h);
  const size_t before=h.output.size();
  now_ms+=45;h.fire("s21_ack");
  CHECK(h.output.size()==before+1&&h.output.back()==Bytes{6});
  query(h);feed(h,g1);CHECK(h.phase_==Phase::MODEL);offline(h);
  now_ms+=45;h.fire("s21_ack");query(h);feed(h,gc);
  CHECK(h.profile_saved&&h.saved_profile.type==Profile::S21_AC&&h.rebooting_&&!h.online());
  ApplianceAuto live;live.profile_=Profile::S21_AC;live.stored_=h.saved_profile;
  live.begin_probe_(2);query(live);feed(live,g1);query(live);feed(live,g1);query(live);feed(live,gc);
  CHECK(live.online()&&live.state_.mode==Mode::COOL&&live.state_.target==24);
  ApplianceAuto late;late.begin_probe_(2);query(late);feed(late,g1);query(late);
  expired(late,g1);CHECK(late.phase_!=Phase::MODEL);
  // The first byte of the six-byte TaiSEIA AC identity is not an S21 ACK.
  // Its unrelated payload must disarm the parser before a stale G1 arrives.
  ApplianceAuto mixed;mixed.begin_probe_(2);query(mixed);rx=identity(1);
  rx.insert(rx.end(),g1.begin()+1,g1.end());feed(mixed,rx);offline(mixed);
  CHECK(mixed.candidate_!=2||mixed.phase_==Phase::STATUS1);
  if(mixed.waiting_){now_ms+=701;mixed.receive_();offline(mixed);}
  CHECK(mixed.candidate_!=2);
  // A deferred ACK must not leak onto the next bus, including a polarity flip.
  for(uint8_t slot:{3,4,6,8,9}){
    ApplianceAuto swapped;swapped.begin_probe_(2);query(swapped);feed(swapped,g1);
    const size_t sent=swapped.output.size();swapped.begin_probe_(slot);now_ms+=45;
    if(swapped.timers.count("s21_ack"))swapped.fire("s21_ack");
    CHECK(swapped.output.size()==sent);offline(swapped);
  }
}
void binary_checks(){
  ApplianceAuto cn;cn.begin_probe_(4);query(cn);auto r=cn_packet(0x7a,{0,0});
  r.insert(r.begin(),0xfc);feed(cn,r);CHECK(!cn.waiting_&&cn.phase_==Phase::STATUS1);
  query(cn);feed(cn,cn_settings());CHECK(cn.phase_==Phase::STATUS2);offline(cn);
  query(cn);expired(cn,cn_settings(),2001);
  ApplianceAuto x;x.begin_probe_(6);query(x);r=x50_reply(0xaa,{1});
  r.insert(r.begin(),6);feed(x,r);CHECK(!x.waiting_&&x.phase_==Phase::MODEL);
  query(x);now_ms+=701;x.receive_();
  query(x);feed(x,x50_reply(0xbb));query(x);feed(x,x50_status());
  CHECK(x.phase_==Phase::STATUS2);offline(x);
  query(x);expired(x,x50_status());
}
}
void legacy_id_tests(){
  now_ms=UINT32_MAX-600;
  legacy_id::tai_checks();legacy_id::s21_checks();legacy_id::binary_checks();
  std::puts("PASS: legacy UART deadlines, wrap, noise, S21 delayed ACK, TaiSEIA final identity, AC/DH conflicting status, reconnect and control gating");
}
'''
