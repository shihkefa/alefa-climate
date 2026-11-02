
std::vector<uint8_t> beep_status(Profile profile,uint16_t value=1) {
 std::vector<uint8_t> f{0,0,8,0,0,1};
 if(profile==Profile::TAI_AC)f.insert(f.end(),{1,0,0,2,0,3,3,0,24});
 else f.insert(f.end(),{14,0,3});
 f.insert(f.end(),{beeper_service(profile),uint8_t(value>>8),uint8_t(value)});
 f[0]=f.size()+1;f.push_back(xor_sum(f.data(),f.size()));return f;
}
struct BeepSwitch : AutoServiceSwitch {using AutoServiceSwitch::write_state;};
void beep_ready(ApplianceAuto &h,Profile p,int capability=-1,bool reported=true) {
 h.profile_=p;h.stored_.type=p;h.detected_.type=p;h.phase_=ApplianceAuto::Phase::STATUS2;
 CHECK(tai_state(beep_status(p),p,h.state_));
 const uint8_t id=beeper_service(p);
 if(!reported)h.state_.value_valid[id]=0;
 if(capability>=0) {h.capabilities_.known=true;h.capabilities_.present[id]=capability!=0;h.capabilities_.writable[id]=capability==2;}
 h.accept_profile_();CHECK(h.online()&&h.control_ready_.load());
}
size_t automatic_on_count(const ApplianceAuto &h,Profile p) {
 const auto wanted=tai_request(p==Profile::TAI_AC?1:4,0x80|beeper_service(p),0);
 return std::count(h.output.begin(),h.output.end(),wanted);
}
void beep_ack(ApplianceAuto &h) {auto f=h.request_;feed(h,f);}
void beep_refresh(ApplianceAuto &h,Profile p,uint16_t value) {
 h.purpose_=ApplianceAuto::Purpose::POLL;h.complete_(true,beep_status(p,value));
}
void beeper_workflow_checks() {
 for(auto p:{Profile::TAI_AC,Profile::TAI_DEHUM}) {
  for(int capability:{-1,2}) {
   ApplianceAuto h;beep_ready(h,p,capability);
   const uint32_t start=now_ms;
   now_ms=start+2999;h.loop();CHECK(automatic_on_count(h,p)==0);
   now_ms=start+3000;h.loop();CHECK(automatic_on_count(h,p)==1&&h.waiting_&&!h.beeper_armed_);
   CHECK(h.request_[1]==(p==Profile::TAI_AC?1:4)&&h.request_[2]==(0x80|beeper_service(p))&&h.request_[3]==0&&h.request_[4]==0);
   beep_ack(h);CHECK(!h.waiting_);
   // Real native HA switch accepts manual Off and reports the inverted wire value.
   BeepSwitch entity;entity.set_parent(&h);entity.set_profile(p==Profile::TAI_AC?1:2);entity.set_service(beeper_service(p));entity.apply_profile(p);
   CHECK(!entity.internal);entity.write_state(false);CHECK(h.commands_.size()==1&&h.commands_[0][4]==1);
   now_ms=h.next_ms_;h.loop();CHECK(h.request_[4]==1);beep_ack(h);
   entity.publish_value(1);CHECK(!entity.state);entity.publish_value(0);CHECK(entity.state);
   for(int i=0;i<20;i++){now_ms+=1000;beep_refresh(h,p,1);h.loop();}
   CHECK(automatic_on_count(h,p)==1&&!h.beeper_armed_); // polls cannot re-arm
   CHECK(h.portal_control("service",beeper_service(p),1));CHECK(h.commands_.size()==1&&h.commands_[0][4]==0);
   h.commands_.clear(); // manual On is allowed; timer still stays consumed
   // A new, successful full handshake is eligible for exactly one new On.
   h.begin_probe_(0);h.detected_.type=p;CHECK(tai_state(beep_status(p),p,h.state_));h.accept_profile_();
   now_ms+=3000;h.loop();CHECK(automatic_on_count(h,p)==2);
  }
  for(int capability:{0,1}) { // missing or read-only service
   ApplianceAuto h;beep_ready(h,p,capability);now_ms+=3000;h.loop();
   CHECK(automatic_on_count(h,p)==0);CHECK(!h.portal_control("service",beeper_service(p),1));
   h.request_service(beeper_service(p),0);CHECK(h.commands_.empty());
  }
  {ApplianceAuto h;beep_ready(h,p,-1,false);now_ms+=3000;h.loop();CHECK(automatic_on_count(h,p)==0);
   h.state_.value_valid[beeper_service(p)]=1;h.state_.values[beeper_service(p)]=2;
   h.loop();CHECK(automatic_on_count(h,p)==0);
   h.state_.values[beeper_service(p)]=1;h.loop();CHECK(automatic_on_count(h,p)==1);}
  {ApplianceAuto h;beep_ready(h,p,2,false);now_ms+=3000;h.loop();CHECK(automatic_on_count(h,p)==1);}
  {ApplianceAuto h;beep_ready(h,p);h.waiting_=true;h.sent_ms_=now_ms+2800;
   now_ms+=3000;h.loop();CHECK(automatic_on_count(h,p)==0);h.waiting_=false;h.loop();CHECK(automatic_on_count(h,p)==1);}
  {ApplianceAuto h;beep_ready(h,p);h.begin_probe_(0);now_ms+=3000;
   CHECK(!h.beeper_armed_&&!h.send_handshake_beeper_()&&automatic_on_count(h,p)==0);}
  {ApplianceAuto h;now_ms=UINT32_MAX-1000;beep_ready(h,p);now_ms+=2999;CHECK(!h.send_handshake_beeper_());
   now_ms+=1;CHECK(h.send_handshake_beeper_()&&automatic_on_count(h,p)==1);}
  {ApplianceAuto h;beep_ready(h,p);now_ms+=3000;CHECK(h.send_handshake_beeper_());
   h.complete_(false);CHECK(!h.online());CHECK(!h.send_handshake_beeper_()&&automatic_on_count(h,p)==1);}
 }
 for(auto p:{Profile::S21_AC,Profile::CN105_AC,Profile::X50_AC}) {
  ApplianceAuto h;h.profile_=p;h.stored_.type=p;h.detected_.type=p;h.accept_profile_();
  now_ms+=3000;CHECK(!h.beeper_armed_&&!h.send_handshake_beeper_()&&h.output.empty());
 }
 std::puts("PASS: actual one-shot beeper: both TaiSEIA profiles, 2999/3000 ms boundary, support/permissions, raw On=0, HA and web manual control, repeated polls, fresh re-handshake, disconnect, busy UART, failed ACK, unknown/invalid/late capabilities, unsupported protocols and millis rollover");
}

