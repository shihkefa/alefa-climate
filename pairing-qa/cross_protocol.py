"""Replay the independent lab fixtures through AFW01 production handshake methods."""
from pathlib import Path
import json
def wire(data):
    assert data and len(data)<=200 and all(type(x)==int and 0<=x<=255 for x in data)
    return "{"+",".join(map(str,data))+"}"
def record(sample):
    steps=','.join('{'+wire(s['tx'])+','+wire(s['rx'])+'}' for s in sample['steps'])
    assert sample['profile'] in {'TAI_AC','TAI_DEHUM','S21_AC','CN105_AC','X50_AC','GREE_AC','MIDEA_AC','FUJITSU_AC','NONE'}
    p='UNKNOWN' if sample['profile']=='NONE' else sample['profile']
    return '{%s,%d,Profile::%s,{%s}}'%(json.dumps(sample['name']),sample['slot'],p,steps)
samples=json.loads(Path(__file__).with_name("handshake_samples.json").read_text(encoding="utf8"))
assert len(samples)==18
# The lab's independent ESPHome-compatible engine emits Init1, Init2,
# one capability request, then A/B/A. Both UART lines must be inverted.
assert [(s["slot"],len(s["steps"])) for s in samples if s["profile"]=="FUJITSU_AC"]==[(10,6)]
TESTS=r'''
namespace matrix {
using B=std::vector<uint8_t>;
struct Step { B tx,rx; };
struct Device { const char *label; uint8_t slot; Profile type; std::vector<Step> steps; };
const std::vector<Device> devices={
'''+',\n'.join(record(d) for d in samples)+r'''
};
unsigned good=0,blocked=0,foreign=0,rejected=0,invalid=0,spi_windows=0,stream_count=0,unsupported=0;
B short_mhi{0x6c,0x80,4,0x89,0x81,48,161,0,0,0,0,0,0,0,0,0,0,0,2,0xcb};
B long_mhi=short_mhi;
void start(ApplianceAuto &h,uint8_t slot){
  h.begin_probe_(slot);
  CHECK(h.candidate_==slot);
  CHECK(!h.online()&&!h.control_ready_.load()&&!h.profile_saved&&!h.rebooting_&&!h.failed);
  if(!h.configured())CHECK(h.snapshot_json_.find("\"protocol\":\"Unknown\"")!=std::string::npos);
  if(slot==10)fu_test::inverted(h);
}
void send(ApplianceAuto &h,const B &tx){
  CHECK(!h.waiting_&&!h.rebooting_);
  query(h);
  if(h.candidate_==10)CHECK(uart_inverted==fu_test::inverted_mask);
  CHECK(h.waiting_ && h.request_==tx && h.output.back()==tx);
}
void reply(ApplianceAuto &h,const B &rx) {
  CHECK(h.waiting_);
  const auto split=rx.size()/2;
  feed(h,B(rx.begin(),rx.begin()+split));
  CHECK(h.waiting_&&!h.online()&&!h.profile_saved&&!h.rebooting_);
  now_ms+=5;
  feed(h,B(rx.begin()+split,rx.end()));
  CHECK(!h.waiting_&&h.input.empty());
  if(h.timers.count("s21_ack")){
    now_ms+=45;h.fire("s21_ack");
    CHECK(h.output.back()==B{6});
  }
}
void play(ApplianceAuto &h,const Device &d,int slot,size_t n){
  start(h,slot);
  for(size_t j=0;j<n;++j){
    CHECK(h.candidate_==slot&&!h.online()&&!h.profile_saved&&!h.rebooting_);
    send(h,d.steps[j].tx); reply(h,d.steps[j].rx);
    if(j+1<n)CHECK(!h.online()&&!h.control_ready_.load()&&!h.profile_saved&&!h.rebooting_);
  }
}
void verified(const Device &d,int slot){
  ApplianceAuto cold;
  CHECK(!cold.mqtt_control("power",-1,1));
  play(cold,d,slot,d.steps.size());
  CHECK(cold.rebooting_&&cold.profile_saved&&!cold.online());
  CHECK(!cold.mqtt_control("power",-1,1));
  auto saved=cold.saved_profile;
  CHECK(saved.type==d.type&&saved.inverted==(slot==10 || (slot<8 && (slot&1))));
  CHECK(ac_uart::initial(saved.type,saved.inverted)==slot);
  CHECK(cold.timers.count("profile_restart")==1);
  if(d.slot==0){
    CHECK(std::string(saved.brand)+" "+saved.model==d.label);
    CHECK(cold.capabilities_.known&&cold.capabilities_.present[0]&&cold.capabilities_.writable[0]);
  }
  ApplianceAuto warm;warm.stored_=saved;warm.profile_=saved.type;
  play(warm,d,slot,d.steps.size());
  CHECK(warm.online()&&warm.control_ready_.load()&&!warm.profile_saved&&!warm.rebooting_);
  CHECK(!warm.mqtt_control("power",0,1) && !warm.mqtt_control("service",127,1));
  CHECK(warm.mqtt_control("power",-1,slot==10?1:0));
  if(is_gree_midea(d.type))CHECK(warm.ac_bus_.pending.power==0);
  else CHECK(warm.commands_.size()==1);
  ++good;
  // Changed profile, polarity, metadata or available feature set never
  // overwrites a deployed Matter/HA descriptor.
  auto deny=[&](StoredProfile old) {
    ApplianceAuto h;h.stored_=old;h.profile_=old.type;play(h,d,slot,d.steps.size());
    CHECK(h.mismatch_&&!h.online()&&!h.profile_saved&&!h.rebooting_&&!h.control_ready_.load());
    CHECK(!h.mqtt_control("power",-1,1));
    CHECK(!h.portal_control("power",-1,1)&&h.commands_.empty());++blocked;
  };
  if(slot<8){auto old=saved;old.inverted^=1;deny(old);}
  if(d.slot==0) {
    auto old=saved;std::strcpy(old.brand,"OTHER");deny(old);
    old=saved;std::strcpy(old.model,"OTHER");deny(old);
  }
  if(d.type==Profile::FUJITSU_AC){
    auto old=saved;old.fu_features^=1;deny(old);
    old.inverted=0;deny(old);
    old=saved;old.inverted=0;std::strcpy(old.model,"OTHER");deny(old);
    old=saved;old.inverted=0;std::strcpy(old.brand,"OTHER");deny(old);
    // Migrate only after a complete match, even if the old profile said normal UART.
    old=saved;old.inverted=0;
    for(bool storage_ok:{false,true}){
      ApplianceAuto h;h.stored_=old;h.profile_=old.type;h.storage_ok=storage_ok;
      play(h,d,slot,d.steps.size());
      CHECK(!h.rebooting_&&!h.mismatch_&&h.profile_saved==storage_ok);
      CHECK(h.online()==storage_ok&&h.control_ready_.load()==storage_ok);
      CHECK(h.stored_.inverted==int(storage_ok));
      if(storage_ok)CHECK(h.saved_profile.inverted==1&&h.saved_profile.fu_features==saved.fu_features);
      else CHECK(h.snapshot_json_.find("storage_error")!=std::string::npos);
    }
  }
  else for(auto p:{Profile::TAI_AC,Profile::TAI_DEHUM,Profile::S21_AC,Profile::X50_AC,Profile::CN105_AC,
                   Profile::GREE_AC,Profile::MIDEA_AC}){
    if(p==saved.type)continue;
    StoredProfile other{};other.type=p;deny(other);
  }
}
void reject_one(const Device &d,int slot,size_t index,const B &wrong,bool other=true) {
  ApplianceAuto h;play(h,d,slot,index);
  send(h,d.steps[index].tx);
  const auto phase=h.phase_; const auto sub=h.fu_.step;
  feed(h,wrong);
  if(other)++foreign;else ++invalid;
  // A negative response may abort immediately. It must never complete a
  // mandatory step, restart the board, publish a profile or allow commands.
  CHECK(!h.online()&&!h.control_ready_.load()&&!h.profile_saved&&!h.rebooting_);
  CHECK(h.candidate_!=slot || (h.phase_==phase && h.fu_.step==sub));
  if(h.waiting_ && slot==10) {
    const size_t writes=h.output.size();
    now_ms=h.sent_ms_+199;h.receive_();
    CHECK(h.waiting_&&h.fu_.step==sub&&h.candidate_==slot);
    ++now_ms;h.receive_();
    CHECK(h.output.size()==writes&&!h.control_ready_.load());
  } else if(h.waiting_) { now_ms=h.sent_ms_+2001;h.receive_(); }
  CHECK(!h.waiting_&&!h.profile_saved&&!h.online()&&!h.rebooting_);
  ++rejected;
}
// From a simulated power-on, let the production loop choose and abandon
// every preceding candidate. The indoor unit answers only at the matching
// UART configuration. Repeat with an already saved profile and first poll.
void complete_scan(const Device &d,int slot) {
  StoredProfile stored{};
  for(int warm:{0,1}){
    ApplianceAuto h;h.listening_=h.spi_started_=true;
    if(warm){h.stored_=stored;h.profile_=stored.type;}
    h.listen_since_=now_ms;h.loop();CHECK(h.output.empty());
    now_ms+=1201;h.loop();CHECK(!h.listening_&&h.candidate_==(warm?slot:0));
    int prev=-1;size_t j=0;
    const uint32_t scan_start=now_ms;
    for(int tries=0;tries<52&&!h.online()&&!h.rebooting_;++tries){
      if(h.candidate_!=prev){
        if(!warm)CHECK(h.candidate_==prev+1);
        prev=h.candidate_;
      }
      now_ms=h.next_ms_;h.loop();
      CHECK(h.waiting_);
      CHECK(h.purpose_==ApplianceAuto::Purpose::PROBE);
      if(h.candidate_!=slot){
        CHECK(!warm && h.candidate_<slot);
        // At the wrong slot the bridge hears no response, or only itself.
        if((tries&1)==0)feed(h,h.request_);
        now_ms+=2100;h.loop();
        CHECK(!h.profile_saved&&!h.rebooting_&&!h.online()&&!h.control_ready_.load());
        continue;
      }
      CHECK(j<d.steps.size()&&h.request_==d.steps[j].tx);
      CHECK(h.bus.baud==(slot==8?4800:slot>=2&&slot<6?2400:9600));
      CHECK(h.bus.stops==(slot==2||slot==3?2:1));
      CHECK(h.bus.parity==(slot>=2&&slot<=8?2:0));
      CHECK(bool(uart_inverted)==(slot==10 || (slot<8 && (slot&1))));
      if(slot==10){
        CHECK(uart_inverted==fu_test::inverted_mask);
        if(warm&&!j)CHECK(now_ms==scan_start);
      }
      const B &rx=d.steps[j++].rx;
      h.input.insert(h.input.end(),rx.begin(),rx.end());
      now_ms+=40;h.loop();
      if(h.timers.count("s21_ack")){now_ms+=45;h.fire("s21_ack");}
      CHECK(h.input.empty());
      if(j<d.steps.size())CHECK(!h.profile_saved&&!h.rebooting_&&!h.online());
    }
    CHECK(j==d.steps.size());
    if(!warm){
      CHECK(h.profile_saved&&h.rebooting_&&!h.online()&&h.saved_profile.type==d.type);
      stored=h.saved_profile;
      if(slot==10)CHECK(stored.inverted==1&&stored.type==Profile::FUJITSU_AC);
    }else{
      CHECK(h.online()&&h.control_ready_.load()&&!h.mismatch_&&!h.profile_saved);
      if(slot==10){
        // With a live matching appliance, a missed B read retries B at
        // the next 400 ms slot. A different valid group must not match B.
        fu_test::tick(h);CHECK(h.request_==d.steps[4].tx);
        const auto sent=h.sent_ms_;
        const size_t count=h.output.size();
        now_ms=sent+199;h.loop();
        CHECK(h.waiting_&&h.output.size()==count);
        now_ms=sent+200;h.receive_();
        CHECK(!h.waiting_&&h.next_ms_==sent+400);
        now_ms=sent+399;h.loop();
        CHECK(h.output.size()==count);
        fu_test::tick(h);CHECK(h.request_==d.steps[4].tx);
        feed(h,d.steps[3].rx);CHECK(h.waiting_);
        feed(h,d.steps[4].rx);CHECK(!h.waiting_);
        fu_test::tick(h);CHECK(h.request_==d.steps[3].tx);
        feed(h,d.steps[3].rx);
        CHECK(h.online()&&h.control_ready_.load()&&!h.profile_saved);
        CHECK(h.state_.temperature==27.f&&h.state_.target==26.f&&h.state_.fu_outdoor==31.f);
        CHECK(h.mqtt_control("power",-1,1));
        fu_test::tick(h);CHECK(h.request_==fu_test::frame(2,{0x10,0,0,1}));
        const size_t written=h.output.size();
        feed(h,fu_test::wrote);CHECK(!h.waiting_);
        fu_test::tick(h);CHECK(h.request_==fu_test::frame(3,{0x10,0}));
        feed(h,fu_test::frame(3,{1,0x10,0,0,1}));
        CHECK(h.state_.power&&h.online()&&h.control_ready_.load()&&h.commands_.empty());
        CHECK(h.output.size()==written+1);
        // Verify does not consume the next poll slot.
        fu_test::tick(h);CHECK(h.request_==d.steps[4].tx);
        feed(h,d.steps[4].rx);
      }
      if(slot<2){
        now_ms+=5100;h.loop();
        if(h.purpose_==ApplianceAuto::Purpose::WRITE){
          CHECK(h.request_[1]==(slot<2&&d.type==Profile::TAI_AC?1:4));
          feed(h,h.request_);now_ms=h.next_ms_;h.loop();
        }
        CHECK(h.waiting_&&h.purpose_==ApplianceAuto::Purpose::POLL&&h.request_==d.steps[6].tx);
        feed(h,d.steps[6].rx);CHECK(h.online());
      }
    }
  }
}
// Always retry a configured profile; an unconfigured scan must advance
// after the third unanswered initialization, including across millis wrap.
void fujitsu_boundaries(const Device &d){
  ApplianceAuto cold;play(cold,d,10,d.steps.size());
  CHECK(cold.profile_saved&&cold.saved_profile.inverted==1);
  for(bool trusted:{false,true}){
    now_ms=UINT32_MAX-195;
    ApplianceAuto h;
    if(trusted){h.stored_=cold.saved_profile;h.profile_=h.stored_.type;}
    start(h,10);
    for(int attempt=0;attempt<(trusted?5:3);++attempt){
      fu_test::tick(h);CHECK(h.request_==d.steps[0].tx);
      const auto at=h.sent_ms_;
      now_ms=at+199;h.loop();CHECK(h.waiting_&&!h.online());
      now_ms=at+200;h.receive_();
      CHECK(!h.waiting_&&!h.profile_saved&&!h.control_ready_.load());
      CHECK(h.output.size()==size_t(attempt+1));
      if(!trusted&&attempt==2){CHECK(h.candidate_==0);break;}
      CHECK(h.candidate_==10&&h.fu_.step==fujitsu::Step::INIT1);
      CHECK(uart_inverted==fu_test::inverted_mask&&h.next_ms_==now_ms);
    }
    if(trusted){
      for(auto &step:d.steps){
        fu_test::tick(h);CHECK(h.request_==step.tx);
        now_ms+=40;feed(h,step.rx);
      }
      CHECK(h.online()&&h.control_ready_.load());
    }
  }
  // Corrupt but checksum-valid responses with a duplicated address
  // cannot complete CAP or either status group.
  for(size_t j=1;j<d.steps.size();j++){
    const auto &step=d.steps[j];
    ApplianceAuto h;h.stored_=cold.saved_profile;h.profile_=h.stored_.type;
    play(h,d,10,j);send(h,step.tx);
    if(j>=2){
      B payload(step.rx.begin()+5,step.rx.end()-2);
      payload[5]=payload[1];payload[6]=payload[2];
      feed(h,fu_test::frame(3,payload));
      CHECK(h.waiting_&&!h.control_ready_.load());
    }
    now_ms=h.sent_ms_+199;h.receive_();
    CHECK(h.waiting_&&!h.online()&&!h.control_ready_.load());
    ++now_ms;h.receive_();
    CHECK(!h.waiting_&&!h.online()&&!h.control_ready_.load()&&!h.profile_saved&&!h.rebooting_);
    CHECK(h.candidate_==10&&uart_inverted==fu_test::inverted_mask);
    // Never consume a late ACK after the transaction has timed out.
    feed(h,step.rx);CHECK(!h.waiting_&&!h.online());
    fu_test::tick(h);
    if(j<3)CHECK(h.request_==d.steps[0].tx);
    else CHECK(h.request_==step.tx);
  }
  std::puts("PASS Fujitsu C3 timing: immediate Init1, 200 ms timeout, millis wrap, bounded cold probes, saved profile retry, strict CAP/A/B addresses");
}
void simulate(){
  long_mhi.resize(33);long_mhi[21]=2;long_mhi[22]=1;long_mhi[32]=0x9b;
  mhi::Sample s;
  CHECK(mhi::decode(short_mhi.data(),160,now_ms,s)&&mhi::decode(long_mhi.data(),264,now_ms,s));
  for(auto &d:devices) {
    for(auto &step:d.steps) for(auto p:{&step.tx,&step.rx}){
      for(size_t n:{20U,33U})for(size_t j=0;j+n<=p->size();j++){
        CHECK(!mhi::decode(p->data()+j,n*8,now_ms,s));++spi_windows;
      }
    }
    if(d.type==Profile::UNKNOWN) {
      for(int slot:{0,1}) {
        ApplianceAuto h;start(h,slot);
        for(size_t j=0;j<2&&h.candidate_==slot;j++) {
          send(h,d.steps[j].tx); reply(h,d.steps[j].rx);
        }
        CHECK(h.candidate_!=slot&&!h.online()&&!h.profile_saved&&!h.rebooting_);++unsupported;
      }
      continue;
    }
    if(d.slot==10)fujitsu_boundaries(d);
    ++stream_count;
    for(int slot=d.slot;slot<=d.slot+(d.slot<8);slot++){
      {
        complete_scan(d,slot);
        verified(d,slot);
        // Every required step, including both status acquisitions. Optional
        // model queries may time out by design and are checked separately.
        for(size_t j=0;j<d.steps.size();j++){
          if(d.slot==0 && (j==0 || (j>=3 && j<6)))continue;
          if(d.slot==2 && j==2)continue;
          if(d.slot==6 && (j==1||j==2))continue;
          for(auto &x:devices)if(x.slot!=d.slot)for(auto &step:x.steps)reject_one(d,slot,j,step.rx);
          reject_one(d,slot,j,short_mhi);reject_one(d,slot,j,long_mhi);
          if(d.slot==10){
            auto damaged=d.steps[j].rx;damaged.back()^=1;
            reject_one(d,slot,j,damaged,false);
            reject_one(d,slot,j,d.steps[j].tx,false);
          }
        }
      }
    }
  }
  CHECK(stream_count==14&&good==25&&unsupported==8&&invalid==12&&foreign+invalid==rejected);
  std::puts("PASS Fujitsu: 6 inverted exchanges, migration, 12 corrupt/echoes rejected, B retry and MQTT power ACK + readback");
  std::printf("PASS matrix: %u supported streams, %u full cold + %u warm scans, %u stored mismatches, %u unsupported, %u/%u foreign replies rejected, %u UART windows rejected by MHI\n",stream_count,good,good,blocked,unsupported,rejected-invalid,foreign,spi_windows);
}
void interruptions() {
  for(int slot=0;slot<=10;slot++){
    ApplianceAuto h;h.spi_started_=true;
    start(h,slot);query(h);CHECK(h.waiting_);
    mhi::clock_present=true;h.loop();CHECK(h.listening_&&!h.waiting_&&!h.online());
    mhi::clock_present=false;now_ms+=1201;h.loop();
    CHECK(!h.listening_&&h.candidate_==slot&&!h.profile_saved&&!h.online());
    CHECK(h.snapshot_json_.find("\"protocol\":\"Unknown\"")!=std::string::npos);
  }
  for(int echo:{0,1}){
    ApplianceAuto h;start(h,0);
    for(int n=0;n<40;n++) {
      query(h);
      if(h.waiting_&&echo){feed(h,h.request_);}
      now_ms+=2100;h.receive_();
      CHECK(!h.online()&&!h.profile_saved&&!h.rebooting_&&!h.control_ready_.load());
      if(h.candidate_==0&&n>5)break;
    }
    CHECK(h.candidate_==0);
  }
  // A non-empty registration SA must match the separate ID query.
  ApplianceAuto mixed;start(mixed,0);query(mixed);feed(mixed,devices.front().steps[0].rx);
  query(mixed);feed(mixed,legacy_id::identity(4));
  CHECK(mixed.candidate_!=0&&!mixed.profile_saved&&!mixed.online());
  std::puts("PASS: 11 UART slots resume after clock interruption, silence/loopback scan, conflicting TaiSEIA registration");
}
void mqtt_controls() {
  for(auto p:{Profile::TAI_AC,Profile::TAI_DEHUM}) {
    const bool dh=p==Profile::TAI_DEHUM;
    const int sa=dh?4:1, beep=dh?24:30;
    ApplianceAuto h;beep_ready(h,p);
    CHECK(!h.mqtt_control("fan",-1,dh?0:4));
    CHECK(!h.mqtt_control("service",beep,2));
    CHECK(!h.mqtt_control("target_x10",-1,240));
    CHECK(!h.mqtt_control("target",-1,31));
    CHECK(!h.mqtt_control("service",8,1));
    CHECK(!h.mqtt_control("horizontal",-1,1));
    CHECK(h.commands_.empty());
    CHECK(h.mqtt_control("service",beep,1));
    CHECK(h.commands_.back()==tai_request(sa,0x80|beep,0));
    CHECK(h.mqtt_control("service",beep,0));
    CHECK(h.commands_.size()==1&&h.commands_.back()==tai_request(sa,0x80|beep,1));
    h.commands_.clear();
    if(dh){
      CHECK(!h.mqtt_control("mode",-1,8)&&!h.mqtt_control("target",-1,24));
      CHECK(h.mqtt_control("fan",-1,4));
      CHECK(h.commands_.size()==2&&h.commands_[0]==tai_request(4,0x8e,4)&&h.commands_[1]==tai_request(4,0x80,1));
    }else{
      CHECK(h.mqtt_control("fan",-1,0));
      CHECK(h.commands_.size()==1&&h.commands_[0]==tai_request(1,0x82,0));
    }
    h.commands_.clear();
    h.capabilities_.known=true;
    h.capabilities_.present.fill(1);h.capabilities_.writable.fill(0);
    for(auto key:{"power","fan","mode","target","vertical","horizontal"})
      CHECK(!h.mqtt_control(key,-1,std::string(key)=="target"?24:1));
    CHECK(!h.mqtt_control("service",beep,1));
    h.capabilities_.writable.fill(1);
    h.capabilities_.writable[0]=0;
    CHECK(!h.mqtt_control(dh?"fan":"mode",-1,1));
    CHECK(h.commands_.empty());
    h.capabilities_.writable[0]=1;
    if(dh){
      CHECK(!h.mqtt_control("service",3,39));
      CHECK(h.mqtt_control("service",3,55));
      CHECK(h.commands_.size()==1&&h.commands_[0]==tai_request(4,0x83,55));
    } else {
      CHECK(h.mqtt_control("target",-1,24)&&h.commands_[0]==tai_request(1,0x83,24));
      CHECK(h.mqtt_control("horizontal",-1,1)&&h.commands_.size()==3);
      CHECK(h.commands_[1]==tai_request(1,0x90,1)&&h.commands_[2]==tai_request(1,0x91,0));
    }
    h.commands_.clear();
    for(int id=50;id<57;++id)h.commands_.push_back(tai_request(sa,0x80|id,1));
    const auto before=h.commands_;
    CHECK(!h.mqtt_control(dh?"fan":"mode",-1,1));
    CHECK(!h.mqtt_control("vertical",-1,1));
    CHECK(h.commands_==before);
    CHECK(h.mqtt_control("service",beep,1)&&h.commands_.size()==8);
    CHECK(h.mqtt_control("service",beep,0)&&h.commands_.size()==8);
    CHECK(!h.mqtt_control("service",8,1)&&h.commands_.size()==8);
    CHECK(h.mqtt_control("power",-1,0)&&h.commands_.size()==1);
    CHECK(h.commands_[0]==tai_request(sa,0x80,0));
    now_ms+=15000;
    CHECK(!h.mqtt_control("power",-1,1));
  }
  {
    ApplianceAuto h;h.stored_.type=h.profile_=h.detected_.type=Profile::S21_AC;
    CHECK(s21_state(B(legacy_id::g1.begin()+1,legacy_id::g1.end()),h.state_));
    h.wire_s21_=true;h.accept_profile_();CHECK(h.online());
    CHECK(!h.mqtt_control("vertical",-1,1));
    CHECK(h.mqtt_control("target",-1,25));
    CHECK(h.mqtt_control("mode",-1,8)&&!h.mqtt_control("target",-1,23));
    CHECK(h.mqtt_control("mode",-1,3)&&h.mqtt_control("target",-1,21));
  }
  {
    ApplianceAuto h;h.stored_.type=h.profile_=h.detected_.type=Profile::MHI_AC;
    h.mhi_bytes_=20;h.accept_profile_();mhi::queued={};
    CHECK(h.mqtt_control("fan",-1,0)&&mhi::queued.fan==0&&mhi::queued.power==-1);
    CHECK(!h.mqtt_control("horizontal",-1,1));
    h.mhi_bytes_=33;CHECK(h.mqtt_control("horizontal",-1,1)&&mhi::queued.horizontal==1);
    now_ms+=600;CHECK(!h.mqtt_control("power",-1,1));mhi::queued={};
  }
  std::puts("PASS MQTT appliance routing: fresh state, profile/permissions, compound queue bounds, OFF, Auto, beeper, DH, S21 and MHI");
}
void reidentify() {
  for(int i=0;i<6;++i) {
    nv={};nv.fail_at=i;nv.absent=i==5;
    const auto before=App.reboots;
    ApplianceAuto h;beep_ready(h,Profile::TAI_AC);
    CHECK(h.mqtt_control("power",-1,1));
    h.reidentify();
    CHECK(nv.opened==1&&nv.closed==(i!=1));
    if(i==0||i==5){
      CHECK(nv.silenced==1&&nv.committed==1&&App.reboots==before+1);
      CHECK(h.rebooting_&&!h.online()&&!h.control_ready_.load()&&!h.beeper_armed_&&h.commands_.empty());
      CHECK(!h.mqtt_control("power",-1,1));h.reidentify();
      CHECK(App.reboots==before+1&&nv.opened==1);
    } else {
      CHECK(!h.rebooting_&&h.online()&&nv.silenced==0&&App.reboots==before);
      CHECK(nv.marked==(i>1)&&nv.erased==(i>2)&&nv.committed==(i>3));
    }
  }
  std::puts("PASS BOOT appliance rediscovery: only alefa-auto/profile removed, reset marker, already absent, no reboot on NVS errors");
}
}
void cross_protocol_tests(){matrix::interruptions();matrix::simulate();matrix::mqtt_controls();matrix::reidentify();}
'''

