  {
    CHECK(cn_connect()==std::vector<uint8_t>({0xfc,0x5a,1,0x30,2,0xca,1,0xa8}));
    CHECK(!cn_valid(cn_connect(),0x7a)); // local echo cannot identify a unit
    CHECK(!cn_valid(cn_packet(0x7a,{}),0x62));
    std::vector<uint8_t> payload(16,0);
    payload[0]=2; payload[3]=1; payload[4]=1; payload[5]=7;
    payload[6]=3; payload[7]=7; payload[10]=0x8c; payload[11]=176;
    auto frame=cn_packet(0x62,payload); State decoded;
    CHECK(cn_state(frame,decoded));
    CHECK(decoded.power && decoded.mode==Mode::HEAT && decoded.speed==3 && decoded.target==24);
    CHECK(decoded.values[14]==1 && decoded.values[16]==1 && decoded.cn_wide_adjust && decoded.cn_temp_b);
    for(size_t i=0;i<frame.size();++i) {
      auto bad=frame; bad[i]^=1; State out=decoded; CHECK(!cn_state(bad,out));
      CHECK(out.mode==decoded.mode && out.target==decoded.target);
    }
    for(size_t n=0;n<frame.size();++n) CHECK(!cn_state(std::vector<uint8_t>(frame.begin(),frame.begin()+n),decoded));
    const int cn_modes[]{1,2,3,7,8}, public_modes[]{4,8,3,7,1};
    for(int i=0;i<5;++i) {
      payload[4]=cn_modes[i]; CHECK(cn_state(cn_packet(0x62,payload),decoded));
      CHECK(int(decoded.mode)==public_modes[i]);
      auto cmd=cn_control(1,public_modes[i],NAN,-1,-1,-1,decoded);
      CHECK(cmd[6]==3 && cmd[8]==1 && cmd[9]==cn_modes[i] && cn_valid(cmd,0x41));
    }
    payload[4]=0xff; CHECK(!cn_state(cn_packet(0x62,payload),decoded));payload[4]=3;
    payload[6]=4; CHECK(!cn_state(cn_packet(0x62,payload),decoded));payload[6]=0;
    payload[10]=0; payload[11]=0; CHECK(cn_state(cn_packet(0x62,payload),decoded));
    CHECK(!decoded.value_valid[16] && decoded.target==24 && !decoded.cn_temp_b);
    auto legacy=cn_control(-1,-1,16,-1,-1,-1,decoded);CHECK(legacy[10]==15 && legacy[19]==0);
    decoded.cn_temp_b=true;
    auto modern=cn_control(-1,-1,30,-1,-1,-1,decoded);CHECK(modern[19]==188 && modern[10]==0);
    CHECK(cn_control(-1,-1,31,-1,-1,-1,decoded).empty());
    payload.assign(16,0);payload[0]=3;payload[3]=14;
    float temp=0;CHECK(cn_temperature(cn_packet(0x62,payload),temp)&&temp==24);
    payload[6]=179;CHECK(cn_temperature(cn_packet(0x62,payload),temp)&&temp==25.5f);
    for(bool power:{false,true}) {
      ApplianceAuto hub;init(hub,Profile::CN105_AC,power);hub.wire_cn105_=true;
      hub.state_.value_valid[14]=hub.state_.value_valid[16]=1;
      hub.state_.cn_temp_b=true;
      CHECK(hub.portal_control("fan",-1,0));
      CHECK(hub.commands_.size()==1 && hub.commands_[0][6]==8 && hub.commands_[0][11]==0);
      hub.request_climate(4,25,3);
      CHECK(hub.commands_.size()==1 && hub.commands_[0][6]==15 && hub.commands_[0][9]==1);
      hub.request_swing(false,true);hub.request_swing(true,true);
      CHECK(hub.commands_[0][6]==31 && hub.commands_[0][7]==1 && hub.commands_[0][12]==7 && hub.commands_[0][18]==12);
      CHECK(hub.commands_[0][19]==178 && hub.commands_[0][11]==6);
      hub.request_power(false);
      CHECK(hub.commands_.size()==1 && hub.commands_[0][6]==1 && hub.commands_[0][8]==0);
      hub.request_climate(-1,NAN,0);
      CHECK(hub.commands_[0][6]==9 && hub.commands_[0][8]==0); // fan does not turn it on
      hub.commands_.clear();hub.matter_fan_mode(5);
      CHECK(hub.commands_[0][6]==8 && hub.commands_[0][11]==0);
      hub.commands_.clear();hub.matter_vertical_swing(2);
      CHECK(hub.commands_[0][6]==16 && hub.commands_[0][12]==7);
      hub.commands_.clear();hub.allowed_=false;hub.request_power(true);
      CHECK(hub.commands_.empty() && !hub.portal_control("fan",-1,0));
    }
    std::puts("PASS: CN105 checksum/echo rejection, malformed frames, modes, fan Auto, temperature encodings, swing, masked control coalescing and offline gate");
  }
