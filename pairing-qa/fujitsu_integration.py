"""TFSXW1 indoor-unit simulation for uart_workflow_0623_check.py.

The production state machine sends the requests. This fixture encodes the
responses independently, including address order and the 16-bit checksum.
Protocol reference: martinhladil/esphome_fujitsu_ac c0b3a533.
"""
TESTS = r'''
namespace fu_test {
using Bytes=std::vector<uint8_t>;
using Words=std::vector<uint16_t>;
using Registers=std::map<uint16_t,uint16_t>;
const Bytes init1={0,0,0,0,4,0,0,0,0,0xff,0xfb};
const Bytes init2={1,0,0,0,4,0,4,0,1,0xff,0xf5};
const Bytes ack1={0,0,0,0,1,1,0xff,0xfd};
const Bytes ack2={1,0,0,0,1,1,0xff,0xfc};
const Bytes wrote={2,0,0,0,1,1,0xff,0xfb};
const Words caps={0x0130,0x0131,0x0142,0x0143,0x0150,0x0151,0x0152,0x0153,0x0170,0x0171,0x0193};
const Words A={0x1000,0x1001,0x1002,0x1003,0x1011,0x1023,0x10a0,0x10a9,0x1033};
const Words B={0x1100,0x1101,0x1102,0x1108,0x1120,0x1121,0x1144,0x2020,0x2021};
void append16(Bytes &data,uint16_t v){data.push_back(v>>8);data.push_back(v&255);}
Bytes frame(uint8_t opcode,const Bytes &payload){
  Bytes b={opcode,0,0,0,uint8_t(payload.size())};
  b.insert(b.end(),payload.begin(),payload.end());
  unsigned sum=0;for(auto v:b)sum+=v;
  append16(b,uint16_t(0xffffU-sum));return b;
}
Bytes request(const Words &keys){
  Bytes b;for(auto k:keys)append16(b,k);return frame(3,b);
}
struct Indoor {
  Registers regs={{0x0130,6},{0x0131,1},{0x0142,5},{0x0143,1},{0x0150,1},{0x0170,1},
                  {0x1000,1},{0x1001,1},{0x1002,245},{0x1003,8},
                  {0x1010,3},{0x10a0,3},{0x1022,2},{0x10a9,2},
                  {0x1033,0x1b71},{0x2020,0x1964}};
  Bytes reply(const Words &keys){
    Bytes b{1};
    for(auto k:keys){append16(b,k);append16(b,regs[k]);}
    return frame(3,b);
  }
};
constexpr int inverted_mask=UART_SIGNAL_RXD_INV|UART_SIGNAL_TXD_INV;
void tick(ApplianceAuto &h){
  const size_t before=h.output.size();
  now_ms=h.next_ms_;h.loop();
  CHECK(h.output.size()==before+1&&h.waiting_&&!h.failed);
  CHECK(uart_inverted==inverted_mask);
}
void inverted(ApplianceAuto &h){
  CHECK(h.candidate_==ac_uart::FUJITSU&&!h.wire_s21_&&!h.wire_x50_&&!h.wire_cn105_);
  CHECK(!h.online()&&!h.control_ready_.load()&&!h.profile_saved&&!h.waiting_);
  CHECK(h.fu_.step==fujitsu::Step::INIT1&&h.next_ms_==now_ms);
  CHECK(h.bus.baud==9600&&h.bus.bits==8&&h.bus.parity==0&&h.bus.stops==1);
  CHECK(uart_inverted==inverted_mask);
}
void begin(ApplianceAuto &h){
  h.begin_probe_(ac_uart::FUJITSU);inverted(h);
  feed(h,ack1);CHECK(!h.waiting_&&h.fu_.step==fujitsu::Step::INIT1);
  tick(h);CHECK(h.output.back()==init1);
}
void slot(ApplianceAuto &h,const Bytes &expected){
  CHECK(uint32_t(h.next_ms_-h.sent_ms_)==400);
  const size_t before=h.output.size();
  now_ms=h.next_ms_-1;h.loop();
  CHECK(!h.waiting_&&h.output.size()==before);
  tick(h);CHECK(h.output.back()==expected);
}
void timeout(ApplianceAuto &h){
  now_ms=h.sent_ms_+199;h.receive_();CHECK(h.waiting_);
  ++now_ms;h.receive_();CHECK(!h.waiting_);
}
void transport_checks(){
  {
    ApplianceAuto h;begin(h);
    for(int n=0;n<3;n++){
      timeout(h);
      CHECK(!h.online()&&!h.profile_saved&&!h.rebooting_&&!h.control_ready_.load());
      CHECK(!h.portal_control("power",-1,1)&&h.commands_.empty());
      if(n<2){inverted(h);tick(h);CHECK(h.output.back()==init1);}
    }
    CHECK(h.output.size()==3&&h.candidate_==0);
  }
  for(int phase:{0,1,3})for(int status:{0,2}){
    ApplianceAuto h;h.stored_.type=h.profile_=Profile::FUJITSU_AC;h.stored_.inverted=1;
    begin(h);
    if(phase){feed(h,ack1);slot(h,init2);}
    if(phase==3){feed(h,ack2);slot(h,request(caps));}
    feed(h,frame(uint8_t(phase),{uint8_t(status)}));
    inverted(h);tick(h);CHECK(h.output.back()==init1);
  }
  for(int polarity:{0,1}){
    // Previously stored profiles must always start inverted and retry Init1.
    ApplianceAuto saved;saved.stored_.type=saved.profile_=Profile::FUJITSU_AC;
    saved.stored_.inverted=polarity;
    begin(saved);
    for(int n=0;n<6;n++){
      timeout(saved);inverted(saved);tick(saved);
      CHECK(saved.output.back()==init1&&!saved.mismatch_);
    }
  }
  for(int gap:{19,20,75,199,200}){
    now_ms=UINT32_MAX-15;
    ApplianceAuto h;begin(h);
    feed(h,Bytes(ack1.begin(),ack1.begin()+4));CHECK(h.waiting_);
    now_ms+=gap;feed(h,Bytes(ack1.begin()+4,ack1.end()));
    CHECK(!h.waiting_&&!h.profile_saved&&h.fu_.step==fujitsu::Step::INIT2);
    slot(h,init2);
  }
  std::puts("PASS Fujitsu C3 transport: immediate Init1, inverted 9600 8N1, timeouts, negative statuses, split frames, rollover");
}
void read(ApplianceAuto &h,Indoor &unit,const Words &keys){
  slot(h,request(keys));
  feed(h,unit.reply(keys));CHECK(!h.waiting_);
}
void init(ApplianceAuto &h,Indoor &unit){
  CHECK(h.waiting_&&h.output.back()==init1);
  feed(h,{0xfe,0,0,0,1,2,0xfe,0xfe});feed(h,{0xfc,0,0,0,1,2,0xff,0x00});
  feed(h,init1);
  auto broken=ack1;broken.back()^=1;feed(h,broken);
  CHECK(h.waiting_&&!h.online()&&!h.profile_saved);
  feed(h,ack1);CHECK(!h.waiting_&&!h.online());
  slot(h,init2);feed(h,ack2);
  CHECK(!h.waiting_&&!h.online()&&!h.profile_saved);
  read(h,unit,caps);
}
void status_pair(ApplianceAuto &h,Indoor &unit){
  slot(h,request(A));
  feed(h,request(A));feed(h,unit.reply(B));
  auto bad=unit.reply(A);bad.back()^=0x80;feed(h,bad);
  auto different=A;different.back()=0x2020;feed(h,unit.reply(different));
  CHECK(h.waiting_&&!h.online()&&!h.profile_saved);
  const auto valid=unit.reply(A);
  feed(h,Bytes(valid.begin(),valid.begin()+17));CHECK(h.waiting_&&!h.online());
  now_ms+=55;feed(h,Bytes(valid.begin()+17,valid.end()));
  CHECK(!h.waiting_&&!h.online()&&!h.profile_saved);
  read(h,unit,B);CHECK(!h.online()&&!h.profile_saved);
  read(h,unit,A);
}
void handshake(ApplianceAuto &h,Indoor &unit){
  begin(h);init(h,unit);status_pair(h,unit);
}
Bytes write_frame(uint16_t key,uint16_t value){
  Bytes b;append16(b,key);append16(b,value);return frame(2,b);
}
void write_batch(ApplianceAuto &h,Indoor &unit,std::initializer_list<std::pair<uint16_t,uint16_t>> changes){
  Words keys;const auto previous=h.state_;
  for(auto [key,value]:changes){
    slot(h,write_frame(key,value));
    feed(h,h.output.back());CHECK(h.waiting_);
    feed(h,wrote);CHECK(!h.waiting_);
    CHECK(h.state_.power==previous.power&&h.state_.speed==previous.speed&&h.state_.target==previous.target);
    keys.push_back(key);unit.regs[key]=value;
  }
  read(h,unit,keys);
  CHECK(h.online()&&h.control_ready_.load()&&h.commands_.empty()&&h.fu_.written.empty());
}
void set_one(ApplianceAuto &h,Indoor &unit,uint16_t key,uint16_t value){
  write_batch(h,unit,{{key,value}});
}
void recovery(const ApplianceAuto &first){
  Indoor unit;
  ApplianceAuto h;h.stored_=first.saved_profile;h.profile_=h.stored_.type;
  handshake(h,unit);
  h.request_power(false);slot(h,write_frame(0x1000,0));timeout(h);
  CHECK(h.online()&&h.state_.power);
  // Lost ACK: do not replay the write. Read back the actual value.
  read(h,unit,{0x1000});
  CHECK(h.online()&&h.state_.power&&h.fu_.missed==0);
  // A rejected write also requires verification. The previous state wins.
  h.request_power(false);slot(h,write_frame(0x1000,0));feed(h,frame(2,{0}));
  CHECK(!h.waiting_&&h.state_.power);
  read(h,unit,{0x1000});CHECK(h.state_.power&&h.fu_.missed==0);
  h.request_power(false);slot(h,write_frame(0x1000,0));feed(h,wrote);
  slot(h,request({0x1000}));timeout(h);
  CHECK(!h.control_ready_.load()&&!h.portal_control("power",-1,1));
  unit.regs[0x1000]=0;read(h,unit,A);
  CHECK(h.control_ready_.load()&&!h.state_.power);
  // A reversal in flight must keep a single readback of the final value.
  h.request_power(true);slot(h,write_frame(0x1000,1));
  h.request_power(false);feed(h,wrote);
  slot(h,write_frame(0x1000,0));feed(h,wrote);read(h,unit,{0x1000});
  CHECK(!h.state_.power&&h.commands_.empty());
  for(int n=0;n<5;++n){
    slot(h,request(B));if(n==4)h.request_power(true);
    timeout(h);
    if(n<4)CHECK(h.online()&&h.fu_.missed==n+1);
  }
  inverted(h);CHECK(h.fu_.resume&&!h.portal_control("power",-1,1));
  tick(h);init(h,unit);
  // Previously accepted control drains immediately after CAP, before A.
  slot(h,write_frame(0x1000,1));feed(h,wrote);unit.regs[0x1000]=1;
  read(h,unit,{0x1000});CHECK(!h.online());
  status_pair(h,unit);CHECK(h.online()&&h.state_.power&&h.control_ready_.load());
  for(int n=0;n<5;++n){
    slot(h,request(B));if(n==4)h.request_power(false);
    timeout(h);
  }
  inverted(h);CHECK(h.fu_.resume);
  now_ms+=11000;h.loop();init(h,unit);
  status_pair(h,unit);CHECK(h.online()&&h.commands_.empty()&&h.state_.power);
  // If the capability set changes on reconnect, pending writes must be
  // discarded even when less than 10 seconds have passed.
  for(int n=0;n<5;++n){
    slot(h,request(B));if(n==4)h.request_power(false);
    timeout(h);
  }
  inverted(h);CHECK(h.fu_.resume);
  unit.regs[0x0143]=0;tick(h);init(h,unit);
  status_pair(h,unit);
  CHECK(h.mismatch_&&!h.online()&&h.commands_.empty()&&!h.control_ready_.load());
  std::puts("PASS Fujitsu recovery: ACK loss, discrepant readback, missed verification, reversal, five misses, immediate Init1, pending action after CAP, stale action discarded");
}
void export_trace(const ApplianceAuto &h){
  if(const auto *path=std::getenv("AFW01_FUJITSU_TRACE")){
    std::ofstream out(path);CHECK(out.good());
    out<<"[";bool first=true;
    for(const auto &wire:h.output){
      if(!first)out<<",";
      first=false;out<<"[";
      for(size_t i=0;i<wire.size();i++)out<<(i?",":"")<<int(wire[i]);
      out<<"]";
    }
    out<<"]";out.close();CHECK(out.good());
  }
}
} // namespace fu_test

void fujitsu_workflow(){
  using namespace fu_test;
  transport_checks();
  now_ms=UINT32_MAX-950;
  Indoor unit;
  ApplianceAuto first;handshake(first,unit);
  CHECK(first.profile_saved&&first.rebooting_&&!first.online());
  CHECK(first.saved_profile.type==Profile::FUJITSU_AC&&first.saved_profile.inverted==1);
  CHECK(first.saved_profile.fu_features==15);
  int boots=App.reboots;first.fire("profile_restart");CHECK(App.reboots==boots+1);
  recovery(first);
  {
    ApplianceAuto warm;warm.stored_=first.saved_profile;warm.profile_=warm.stored_.type;
    warm.listening_=warm.spi_started_=true;warm.listen_since_=now_ms;
    const auto assigned=pin_assignments;now_ms+=1201;warm.loop();
    CHECK(pin_assignments==assigned+1);
    CHECK(warm.candidate_==ac_uart::FUJITSU&&warm.output.size()==1&&warm.output.back()==init1&&!warm.online());
  }
  ApplianceAuto h;h.stored_=first.saved_profile;h.profile_=h.stored_.type;
  handshake(h,unit);
  CHECK(h.online()&&h.control_ready_.load()&&!h.profile_saved&&!h.beeper_armed_);
  CHECK(h.state_.power&&h.state_.mode==Mode::COOL);
  CHECK(h.native_climate_.current_temperature==20&&h.native_climate_.target_temperature==24.5f);
  CHECK(h.snapshot_json_.find("Fujitsu")!=std::string::npos);
  CHECK(h.portal_control("fan",-1,0));set_one(h,unit,0x1003,0);
  CHECK(h.state_.power&&h.native_climate_.fan_mode==CLIMATE_FAN_AUTO);
  CHECK(h.portal_control("fan",-1,4));set_one(h,unit,0x1003,2);
  CHECK(h.state_.power&&h.native_climate_.fan_mode==CLIMATE_FAN_QUIET);
  h.matter_fan_mode(5);set_one(h,unit,0x1003,0);
  CHECK(h.state_.power&&h.native_climate_.fan_mode==CLIMATE_FAN_AUTO);
  h.matter_vertical_swing(2);set_one(h,unit,0x1011,1);
  CHECK(h.native_climate_.swing_mode==CLIMATE_SWING_VERTICAL);
  CHECK(h.portal_control("horizontal",-1,1));set_one(h,unit,0x1023,1);
  CHECK(h.native_climate_.swing_mode==CLIMATE_SWING_BOTH);
  CHECK(h.portal_control("target_x10",-1,235));set_one(h,unit,0x1002,235);
  CHECK(h.native_climate_.target_temperature==23.5f&&h.state_.power);
  CHECK(h.portal_control("service",26,1));set_one(h,unit,0x1120,1);
  CHECK(h.portal_control("service",27,1));set_one(h,unit,0x1100,1);
  // HEAT and target must share a readback. Already on, no power write.
  h.request_climate(int(Mode::HEAT),NAN);
  h.request_climate(-1,16.5f);
  write_batch(h,unit,{{0x1001,4},{0x1002,165}});
  CHECK(h.state_.mode==Mode::HEAT&&h.native_climate_.target_temperature==16.5f);
  CHECK(h.request_external_control(-1,-1,NAN,3));
  set_one(h,unit,0x1003,11);
  CHECK(h.state_.power&&h.state_.mode==Mode::HEAT);
  h.request_power(false);set_one(h,unit,0x1000,0);CHECK(!h.state_.power);
  h.request_power(true);set_one(h,unit,0x1000,1);CHECK(h.state_.power);
  h.request_power(false);set_one(h,unit,0x1000,0);
  h.request_climate(int(Mode::COOL),24.5f,2);
  write_batch(h,unit,{{0x1001,1},{0x1000,1},{0x1002,245},{0x1003,8}});
  CHECK(h.state_.power&&h.state_.mode==Mode::COOL&&h.state_.target==24.5f&&h.state_.speed==3);
  // Unchanged settings resume the next B poll without writing.
  h.request_climate(int(Mode::COOL),24.5f,2);
  read(h,unit,B);read(h,unit,A);
  CHECK(h.online()&&h.commands_.empty()&&h.control_ready_.load());
  export_trace(h);
  std::puts("PASS Fujitsu C3 Init1/Init2/CAP/A/B/A, single writes, ordered combined verification, power, mode, half-degree target, fan, both swings, features, dedup");
}
'''
