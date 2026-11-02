
std::vector<uint8_t> x50_reply(uint8_t cmd,const std::vector<uint8_t>&p={}) {
 auto f=x50_packet(cmd,p);f[4]=6;f.pop_back();uint8_t sum=0;for(auto b:f)sum+=b;f.push_back(uint8_t(255-sum));return f;
}
std::vector<uint8_t> x50_status() {
 std::vector<uint8_t> p(17,0);p[0]=1;p[1]=2;p[6]=0x40;return x50_reply(0xca,p);
}
void x50_identify(ApplianceAuto &h) {
 h.begin_probe_(6);query(h);CHECK(h.output.back()==x50_query(0xaa));
 feed(h,x50_reply(0xaa,{1}));CHECK(h.phase_==ApplianceAuto::Phase::MODEL&&!h.online());
 query(h);CHECK(h.output.back()==x50_query(0xba));now_ms+=701;h.receive_();
 CHECK(h.phase_==ApplianceAuto::Phase::SERVICES);
 query(h);feed(h,x50_reply(0xbb,{}));CHECK(h.phase_==ApplianceAuto::Phase::STATUS1);
 query(h);CHECK(h.output.back()==x50_query(0xca));feed(h,x50_status());
 CHECK(h.phase_==ApplianceAuto::Phase::STATUS2&&!h.online()&&!h.profile_saved);
 query(h);feed(h,x50_status());
}
void x50_workflow() {
 {ApplianceAuto h;h.begin_probe_(6);query(h);feed(h,x50_query(0xaa));CHECK(h.waiting_);
  feed(h,x50_reply(0xbb,{}));CHECK(h.waiting_&&!h.online());
  feed(h,x50_reply(0xaa,{0}));CHECK(h.candidate_==7&&!h.online());
  query(h);now_ms+=701;h.receive_();CHECK(h.candidate_==0);}
 ApplianceAuto first;x50_identify(first);CHECK(first.profile_saved&&first.rebooting_);
 CHECK(first.saved_profile.type==Profile::X50_AC);CHECK(!first.online());
 ApplianceAuto h;h.profile_=Profile::X50_AC;h.stored_=first.saved_profile;
 x50_identify(h);CHECK(h.online()&&h.control_ready_.load()&&h.wire_x50_);
 h.poll_();feed(h,x50_status());h.fire("x50_telemetry");CHECK(h.output.back()==x50_query(0xbd));
 std::vector<uint8_t> bd(29,0);bd[0]=0x80;bd[1]=0x0d;bd[8]=0x80;bd[9]=0x0c;
 feed(h,x50_reply(0xbd,bd));CHECK(h.native_climate_.current_temperature==27&&h.native_climate_.target_temperature==25);
 h.fire("x50_telemetry");CHECK(h.output.back()==x50_query(0xbe));
 std::vector<uint8_t> be(9,0);be[4]=2;be[5]=1;feed(h,x50_reply(0xbe,be));
 CHECK(h.native_climate_.swing_mode==CLIMATE_SWING_VERTICAL);
 CHECK(h.portal_control("fan",-1,0));now_ms=h.next_ms_;h.loop();
 CHECK(h.output.back()[1]==0xcb&&h.output.back()[6]==0x80);
 feed(h,x50_reply(0xcb,{}));CHECK(h.online());
 h.request_power(false);now_ms=h.next_ms_;h.loop();CHECK(h.output.back()[1]==0xca&&h.output.back()[5]==2);
 now_ms+=701;h.receive_();CHECK(!h.online()&&!h.portal_ready());
 now_ms=h.next_ms_;h.loop();CHECK(h.phase_==ApplianceAuto::Phase::REGISTER&&h.candidate_==6);
 // A queued telemetry timer from a previous handshake never writes into a different probe.
 h.x50_telemetry_(0xbd);h.begin_probe_(0);const size_t before=h.output.size();
 h.fire("x50_telemetry");CHECK(h.output.size()==before);
 ApplianceAuto wrong;wrong.profile_=Profile::TAI_AC;wrong.stored_.type=Profile::TAI_AC;
 x50_identify(wrong);CHECK(wrong.mismatch_&&!wrong.online()&&!wrong.profile_saved);
 std::puts("PASS: actual X50A UART readiness/two status verification, echo/wrong-command/busy rejection, optional model timeout, stored profile, CA->BD->BE reporting, CB Auto, missing ACK/offline, telemetry generation and type mismatch");
}

