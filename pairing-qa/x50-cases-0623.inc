
std::vector<uint8_t> x50_rx(uint8_t cmd,const std::vector<uint8_t>&p={}) {
 auto f=x50_packet(cmd,p);f[4]=6;f.pop_back();uint8_t sum=0;for(auto b:f)sum+=b;f.push_back(uint8_t(255-sum));return f;
}
void x50_checks() {
 CHECK(x50_query(0xaa)==std::vector<uint8_t>({6,0xaa,7,1,0,1,0x46}));
 CHECK(!x50_ready(x50_query(0xaa)));CHECK(x50_ready(x50_rx(0xaa,{1})));
 CHECK(!x50_ready(x50_rx(0xaa,{0})));CHECK(!x50_ready(x50_rx(0xaa,{})));
 std::vector<uint8_t> p(17,0);p[0]=1;p[1]=2;p[6]=0x40;
 const auto good=x50_rx(0xca,p);State state;
 CHECK(x50_state(good,State{},state)&&state.power&&state.mode==Mode::COOL&&state.speed==3);
 CHECK(std::isnan(state.target)&&std::isnan(state.temperature));
 for(size_t n=0;n<good.size();n++)CHECK(!x50_state(std::vector<uint8_t>(good.begin(),good.begin()+n),state,state));
 for(size_t i=0;i<good.size();i++){auto bad=good;bad[i]^=1;CHECK(!x50_state(bad,state,state));}
 for(int mode:{0,1,2,3,7})for(int fan=0;fan<=6;fan++) {
   p[1]=mode;p[6]=fan<<4;CHECK(x50_state(x50_rx(0xca,p),state,state));
   CHECK(state.speed==(fan==0?0:fan<=2?2:fan<=4?3:4));
 }
 p[1]=4;CHECK(!x50_state(x50_rx(0xca,p),state,state));p[1]=2;p[6]=0x70;
 CHECK(!x50_state(x50_rx(0xca,p),state,state));p[6]=0;p[0]=2;
 CHECK(!x50_state(x50_rx(0xca,p),state,state));
 std::vector<uint8_t> bd(29,0);bd[0]=0x80;bd[1]=0x0d;bd[8]=0x80;bd[9]=0x0c;
 CHECK(x50_temperatures(x50_rx(0xbd,bd),state)&&state.temperature==27&&state.target==25);
 bd[0]=0;bd[1]=0;bd[8]=0;bd[9]=0;CHECK(x50_temperatures(x50_rx(0xbd,bd),state));
 CHECK(std::isnan(state.temperature)&&std::isnan(state.target));
 bd[0]=0x80;bd[1]=0xfd;CHECK(x50_temperatures(x50_rx(0xbd,bd),state)&&state.temperature==-5);
 CHECK(!x50_temperatures(x50_rx(0xbd,{}),state));
 std::vector<uint8_t> be(9,0);be[4]=2;be[5]=1;CHECK(x50_swing(x50_rx(0xbe,be),state));
 CHECK(state.value_valid[14]&&state.values[14]==1&&state.x50_vane==2);
 be[5]=2;CHECK(x50_swing(x50_rx(0xbe,be),state)&&!state.value_valid[14]);
 for(bool power:{false,true}) {
  ApplianceAuto h;init(h,Profile::X50_AC,power);h.wire_x50_=true;h.state_.x50_mode=2;
  h.state_.value_valid[14]=1;h.state_.values[14]=0;h.state_.x50_vane=2;
  h.request_climate(-1,NAN,0);CHECK(h.commands_.size()==1&&h.commands_[0]==x50_fan_swing(2,0,-1,2));
  CHECK(h.commands_[0][6]==0x80); // Auto, no power or vane mask.
  h.request_climate(4,27,3);
  CHECK(h.commands_.size()==2&&h.commands_[0][1]==0xca&&h.commands_[1][1]==0xcb);
  CHECK(h.commands_[0][5]==3&&h.commands_[0][6]==0x11&&h.commands_[0][8]==27&&h.commands_[0][9]==0x80);
  CHECK(h.commands_[1][5]==1&&h.commands_[1][6]==0xe0);
  h.request_swing(false,true);CHECK(h.commands_[1][6]==0xef);
  h.request_swing(false,false);CHECK(h.commands_[1][6]==0xea); // preserve fan, restore position 2
  CHECK(!h.portal_control("horizontal",-1,1));
  h.request_power(false);CHECK(h.commands_.size()==1&&h.commands_[0][5]==2&&h.commands_[0][6]==0);
  h.commands_.clear();h.matter_fan_mode(5);CHECK(h.commands_.size()==1&&h.commands_[0][6]==0x80);
  h.commands_.clear();h.request_climate(0,NAN);CHECK(h.commands_[0][5]==2);
  h.commands_.clear();h.allowed_=false;h.request_power(true);CHECK(h.commands_.empty());
 }
 // Independent CA fields preserve a pending Heat command and subsequent target.
 auto ca=x50_control(1,4,NAN);x50_merge(ca,x50_control(-1,-1,26));
 CHECK(ca[5]==3&&ca[6]==0x11&&ca[8]==26&&ca[9]==0x80);
 auto cb=x50_fan_swing(2,0,-1,0);x50_merge(cb,x50_fan_swing(2,-1,1,0));CHECK(cb[6]==0x8f);
 CHECK(x50_control(-1,99,24).empty());CHECK(x50_control(-1,-1,31).empty());
 CHECK(x50_fan_swing(2,4,-1,0).empty());
 uint32_t random=0x503022;for(int i=0;i<100000;i++){
   random=random*1664525u+1013904223u;std::vector<uint8_t> f(random%80);
   for(auto &b:f){random=random*1664525u+1013904223u;b=random>>24;}
   State out=state;const bool ok=x50_state(f,state,out);
   if(ok)CHECK(x50_valid(f,0xca));
 }
 std::puts("PASS: X50A ready/core/checksum/echo/length/mode/fan validation, signed/unknown temperatures, BE motion flag, masked CA/CB controls, mode-context ordering, coalescing, Auto/offline and 100000 noise frames");
}

