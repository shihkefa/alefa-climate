"""Exercise the production service_semantics.h with a host C++ compiler.

    python pairing-qa/service_semantics_0618_check.py
    python pairing-qa/service_semantics_0618_check.py --emit-cpp service-semantics-0618.cpp
    g++ -std=c++17 -O1 -g -fsanitize=undefined -fno-sanitize-recover=all \
        service-semantics-0618.cpp -o service-semantics-0618
    ./service-semantics-0618

The emitted harness embeds current protocol.h and service_semantics.h verbatim,
except their include guards/local include. It never copies the tested functions.
No hardware or network is accessed when running this test.

Reference provenance (these are implementation/capture references, not an
official TaiSEIA/CNS conformance claim):
* tsunglung/taixia commit 581bd578407a166f1d15a9058ae114d5a5a7458f:
  components/taixia/taixia.cpp, switch/taixia_switch.cpp,
  climate/taixia_climate.cpp.
* https://github.com/slee124565/twseia/blob/main/tests/sample_pdus.py
  kPANASONIC_FYTW_08810115_SERVICES_PDU is a public captured standard response.
  HITACHI RAD-50NK/RAS-50NF descriptors below come from public registration
  captures, then are synthetically wrapped in a READ_SERVICES response.
* The Panasonic bare-header fixture is SYNTHETIC: the exact public Panasonic
  descriptor bytes are repackaged in the headerless layout accepted by taixia.
  It is not claimed to be a separately captured real-device bare response.
Capability words stay opaque. In particular, no generic min/max decoding from
the public sample's metadata is used in these tests.
"""

import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile


PREFIX = r'''
#include <algorithm>
#include <cstdio>
#include <cstdlib>
'''

TESTS = r'''
using namespace esphome::appliance_auto;
#define CHECK(condition) do { if (!(condition)) { \
  std::fprintf(stderr,"FAIL line %d: %s\n",__LINE__,#condition); std::abort(); \
} } while (0)

bool same(const ServiceCapabilities &a,const ServiceCapabilities &b) {
  return a.known==b.known && a.present==b.present && a.writable==b.writable && a.words==b.words;
}
void repair_checksum(std::vector<uint8_t> &frame) {
  frame[0]=static_cast<uint8_t>(frame.size());
  frame.back()=xor_sum(frame.data(),frame.size()-1);
}
std::vector<uint8_t> wrap_descriptors(const std::vector<uint8_t> &descriptors,bool bare=false) {
  std::vector<uint8_t> frame{0};
  if(!bare) {frame.push_back(0);frame.push_back(7);}
  frame.insert(frame.end(),descriptors.begin(),descriptors.end());
  frame.push_back(0); repair_checksum(frame); return frame;
}
void reject_unchanged(const std::vector<uint8_t> &frame,const ServiceCapabilities &previous) {
  ServiceCapabilities out=previous;
  CHECK(!tai_capabilities(frame,out)); CHECK(same(out,previous));
}
size_t count_present(const ServiceCapabilities &caps) {
  size_t count=0;for(auto present:caps.present) count+=present!=0;return count;
}

int main() {
  // Public real-device response; preserve every byte including its checksum.
  const std::vector<uint8_t> panasonic{
    40,0,7,128,0,3,129,0,127,130,0,12,132,0,6,7,0,0,137,0,15,
    10,0,0,141,0,3,142,0,15,18,0,0,152,0,3,157,0,0,206};
  ServiceCapabilities pan;
  CHECK(tai_capabilities(panasonic,pan)); CHECK(pan.known && count_present(pan)==12);
  const std::array<uint8_t,12> pan_ids{0,1,2,4,7,9,10,13,14,18,24,29};
  const std::array<uint16_t,12> pan_words{3,127,12,6,0,15,0,3,15,0,3,0};
  const std::array<uint8_t,12> pan_write{1,1,1,1,0,1,0,1,1,0,1,1};
  for(size_t i=0;i<pan_ids.size();i++) {
    CHECK(pan.present[pan_ids[i]] && pan.words[pan_ids[i]]==pan_words[i]);
    CHECK(pan.writable[pan_ids[i]]==pan_write[i]);
  }
  for(uint8_t id:{3,5,6,8,11,12,15,16,17,19,30,127}) {
    CHECK(!pan.present[id] && !pan.writable[id] && pan.words[id]==0);
  }
  const std::vector<uint8_t> pan_descriptors(panasonic.begin()+3,panasonic.end()-1);
  const auto pan_bare=wrap_descriptors(pan_descriptors,true); // synthetic bare layout
  ServiceCapabilities bare;
  CHECK(tai_capabilities(pan_bare,bare)); CHECK(same(pan,bare));
  puts("PASS: public Panasonic standard frame and synthetic headerless rewrap preserve all 12 triplets, permissions and opaque words");

  // Exact descriptor portion of the public RAD-50NK registration response.
  const std::vector<uint8_t> rad_descriptors{
    128,0,3,129,0,31,130,0,31,131,16,32,4,0,40,134,5,160,
    139,5,160,140,5,160,151,0,3,154,0,3,155,0,3,157,0,63,
    158,0,3,33,233,40,168,255,255,41,0,85,175,82,88,176,3,32};
  ServiceCapabilities rad=pan;
  CHECK(tai_capabilities(wrap_descriptors(rad_descriptors),rad));
  CHECK(rad.known && count_present(rad)==18);
  CHECK(rad.present[3] && rad.writable[3] && rad.words[3]==0x1020);
  CHECK(rad.present[6] && rad.writable[6] && rad.words[6]==0x05a0);
  CHECK(rad.present[33] && !rad.writable[33] && rad.words[33]==0xe928);
  CHECK(rad.present[40] && rad.writable[40] && rad.words[40]==0xffff);
  CHECK(rad.present[47] && rad.words[47]==0x5258);
  CHECK(!rad.present[14] && !rad.present[16] && !rad.present[17]);
  CHECK(!rad.present[7] && !rad.present[24]); // replace, do not merge old Panasonic caps
  CHECK(rad.present[29] && rad.writable[29] && rad.words[29]==0x003f); // descriptor 0x9d replaces Panasonic's 0x0000
  // Public RAS-50NF registration has vertical flag14 and horizontal LEVEL17,
  // but lacks horizontal flag16. This is the missing-swing regression shape.
  const std::vector<uint8_t> ras_descriptors{
    128,0,3,129,0,31,130,0,31,131,16,32,4,0,40,134,5,160,
    139,5,160,140,5,160,142,0,3,145,0,63,20,30,90,151,0,3,
    154,0,3,155,0,3,157,0,63,158,0,3,159,0,15,160,0,7,
    33,233,40,168,255,255,41,0,85,175,82,88,176,3,32,
    185,0,3,58,0,3,59,0,7};
  ServiceCapabilities ras;
  CHECK(tai_capabilities(wrap_descriptors(ras_descriptors),ras));
  CHECK(count_present(ras)==26 && ras.present[14] && ras.writable[14]);
  CHECK(ras.present[17] && ras.writable[17] && ras.words[17]==0x003f);
  CHECK(!ras.present[16] && ras.present[30] && ras.writable[30]);
  puts("PASS: public Hitachi descriptors retain opaque words, replace previous capabilities, and represent angle17 without flag16");

  reject_unchanged(wrap_descriptors({0x81,0,3}),rad); // lacks power service
  reject_unchanged(wrap_descriptors({0x80,0,3,0,0,1}),rad); // same id even with different write bit
  reject_unchanged(wrap_descriptors({0x80,0,3,0x81}),rad); // partial descriptor
  reject_unchanged(wrap_descriptors({}),rad);
  reject_unchanged(tai_request(0,7),rad); // request, not capability response
  reject_unchanged(tai_request(1,0,1),rad);
  auto bad=panasonic; bad[2]=8; repair_checksum(bad); reject_unchanged(bad,rad);
  bad=panasonic; bad[1]=4; repair_checksum(bad); reject_unchanged(bad,rad);
  for(size_t byte=0;byte<panasonic.size();byte++) {
    bad=panasonic;bad[byte]^=1;reject_unchanged(bad,rad);
  }
  for(size_t length=0;length<panasonic.size();length++) {
    bad=panasonic;bad.resize(length);reject_unchanged(bad,rad);
  }
  for(size_t length=0;length<pan_bare.size();length++) {
    bad=pan_bare;bad.resize(length);reject_unchanged(bad,rad);
  }
  puts("PASS: checksum, length, triplet, duplicate, unrelated-response and missing-power failures leave all output bytes unchanged");

  for(Profile profile:{Profile::UNKNOWN,Profile::TAI_AC,Profile::TAI_DEHUM,Profile::S21_AC}) {
    for(int id=0;id<128;id++) {
      const bool inverted=(profile==Profile::TAI_AC&&id==30)||(profile==Profile::TAI_DEHUM&&id==24);
      CHECK(beeper_inverted(profile,id)==inverted);
      CHECK(service_switch_on(profile,id,0)==inverted);
      CHECK(service_switch_on(profile,id,1)==!inverted);
      CHECK(service_switch_raw(profile,id,true)==(inverted?0:1));
      CHECK(service_switch_raw(profile,id,false)==(inverted?1:0));
      for(bool on:{false,true}) CHECK(service_switch_on(profile,id,service_switch_raw(profile,id,on))==on);
    }
  }
  puts("PASS: only AC beeper30 and DH beeper24 invert logical On/Off; all profiles/services round-trip correctly");

  State state;
  for(bool horizontal:{false,true}) {
    const uint8_t flag=horizontal?16:14,level=flag+1;
    state=State{};CHECK(swing_state(state,horizontal)==-1);
    state.values[flag]=1; state.values[level]=0;
    CHECK(swing_state(state,horizontal)==-1); // invalid/stale array content is unknown
    state.value_valid[flag]=1;
    CHECK(swing_state(state,horizontal)==1);
    state.values[flag]=0; CHECK(swing_state(state,horizontal)==0);
    state.value_valid[level]=1;
    CHECK(swing_state(state,horizontal)==1); // level0 overrides flag0
    state.values[flag]=1;
    for(uint16_t angle=1;angle<=15;angle++) {
      state.values[level]=angle; CHECK(swing_state(state,horizontal)==0);
    }
    state.value_valid[flag]=0;CHECK(swing_state(state,horizontal)==0); // level-only device
    state.values[level]=0;CHECK(swing_state(state,horizontal)==1);
    state.value_valid[level]=0;CHECK(swing_state(state,horizontal)==-1);
  }
  state=State{};
  state.value_valid[14]=1;state.values[14]=1;
  CHECK(swing_state(state,false)==1 && swing_state(state,true)==-1);
  state.value_valid[17]=1;state.values[17]=3;
  CHECK(swing_state(state,false)==1 && swing_state(state,true)==0);
  puts("PASS: independent swing axes use LEVEL 0=moving, positive=fixed, with level priority and unknown-state preservation");

  ServiceCapabilities unknown;
  state=State{};
  CHECK(!service_writable(state,unknown,0));
  state.value_valid.fill(1);
  for(int id=0;id<128;id++) {
    CHECK(service_writable(state,unknown,id));
    CHECK(service_writable(state,pan,id)==bool(pan.present[id]&&pan.writable[id]));
  }
  state.value_valid.fill(0);
  for(int id=0;id<128;id++) CHECK(service_writable(state,pan,id)==bool(pan.present[id]&&pan.writable[id]));
  CHECK(service_writable(state,ras,17));CHECK(!service_writable(state,ras,16));
  for(uint8_t id:{uint8_t(128),uint8_t(200),uint8_t(255)}) {
    CHECK(!service_writable(state,unknown,id)); CHECK(!service_writable(state,pan,id));
  }
  puts("PASS: capabilities override fallback state; readonly/absent reject, supported-but-unreported writable accepts, invalid IDs reject");

  // Turning the portal power switch back on must restore the appliance's raw
  // operating mode even though the public mode becomes OFF while powered off.
  const std::array<Mode,5> tai_modes{Mode::COOL,Mode::DRY,Mode::FAN,Mode::AUTO,Mode::HEAT};
  for(size_t raw=0;raw<tai_modes.size();raw++) {
    state=State{};state.value_valid[1]=1;state.values[1]=raw;
    CHECK(remembered_mode(Profile::TAI_AC,state)==tai_modes[raw]);
  }
  state=State{};state.values[1]=4;
  CHECK(remembered_mode(Profile::TAI_AC,state)==Mode::COOL); // no valid raw report
  state.value_valid[1]=1;state.values[1]=5;
  CHECK(remembered_mode(Profile::TAI_AC,state)==Mode::COOL); // out-of-range raw mode
  const std::array<uint8_t,7> s21_modes{'0','1','7','2','3','4','6'};
  const std::array<Mode,7> s21_expected{Mode::AUTO,Mode::AUTO,Mode::AUTO,Mode::DRY,Mode::COOL,Mode::HEAT,Mode::FAN};
  for(size_t i=0;i<s21_modes.size();i++) {
    state=State{};state.s21_raw[1]=s21_modes[i];
    CHECK(remembered_mode(Profile::S21_AC,state)==s21_expected[i]);
  }
  state=State{};state.s21_raw[1]='?';
  CHECK(remembered_mode(Profile::S21_AC,state)==Mode::COOL);
  state.mode=Mode::DRY;state.values[1]=4;state.value_valid[1]=1;state.s21_raw[1]='4';
  CHECK(remembered_mode(Profile::TAI_AC,state)==Mode::DRY);
  CHECK(remembered_mode(Profile::S21_AC,state)==Mode::DRY);
  puts("PASS: power-on remembers all TaiSEIA/S21 raw modes including Heat/Dry, with live mode priority and safe invalid fallback");

  uint32_t rng=0x0618;
  for(int count=0;count<100000;count++) {
    std::vector<uint8_t> noise(count%260);
    for(auto &byte:noise) {rng=rng*1664525+1013904223;byte=rng>>24;}
    if(noise.size()>=2 && count%2==0) repair_checksum(noise);
    ServiceCapabilities out=rad;
    if(!tai_capabilities(noise,out)) CHECK(same(out,rad));
    else {
      CHECK(out.known && out.present[0]);
      for(int id=0;id<128;id++) {
        CHECK(out.present[id]<=1 && out.writable[id]<=1);
        CHECK(out.present[id] || (!out.writable[id] && out.words[id]==0));
      }
    }
  }
  puts("PASS: 100000 arbitrary frames, including repaired XOR noise, preserve rejected output and accepted invariants");
}
'''


def make_harness(components):
    folder = components / "appliance_auto"
    protocol = (folder / "protocol.h").read_text(encoding="utf-8")
    semantics = (folder / "service_semantics.h").read_text(encoding="utf-8")
    return (PREFIX + protocol.replace("#pragma once", "")
            + semantics.replace("#pragma once", "").replace('#include "protocol.h"', "") + TESTS)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("components", nargs="?", type=Path,
                        default=Path(__file__).resolve().parents[1] / "universal_c6_components")
    parser.add_argument("--emit-cpp", type=Path, help="Write C++ for an external compiler instead of executing locally")
    parser.add_argument("--compiler", default="g++")
    args = parser.parse_args()
    source = make_harness(args.components)
    if args.emit_cpp:
        args.emit_cpp.write_text(source, encoding="utf-8")
        print(f"WROTE: {args.emit_cpp}; compile and execute to complete service semantics checks")
        return
    compiler = shutil.which(args.compiler)
    if not compiler:
        parser.error(f"Compiler {args.compiler!r} unavailable; use --emit-cpp PATH")
    with tempfile.TemporaryDirectory(prefix="alefa-services-0618-") as temporary:
        folder = Path(temporary)
        cpp, executable = folder / "service-semantics-0618.cpp", folder / "service-semantics-0618"
        cpp.write_text(source, encoding="utf-8")
        subprocess.run([compiler,"-std=c++17","-O1","-g","-fsanitize=undefined",
                        "-fno-sanitize-recover=all",str(cpp),"-o",str(executable)],check=True)
        subprocess.run([str(executable)],check=True)


if __name__ == "__main__":
    main()
