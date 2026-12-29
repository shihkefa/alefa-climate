"""Run the actual TaiSEIA protocol parser and delta merger with a host C++ compiler.

  python pairing-qa/protocol_0618_check.py
  python pairing-qa/protocol_0618_check.py --emit-cpp protocol-0618.cpp
  g++ -std=c++17 -O1 -g -fsanitize=undefined -fno-sanitize-recover=all \
      protocol-0618.cpp -o protocol-0618 && ./protocol-0618

Emitted C++ embeds the current protocol.h verbatim, apart from #pragma once.
No parser implementation is copied into the tests and no hardware is accessed.
"""

import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile


PREFIX = r'''
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <utility>
'''

TESTS = r'''
using namespace esphome::appliance_auto;
#define CHECK(condition) do { if (!(condition)) { \
  std::fprintf(stderr,"FAIL line %d: %s\n",__LINE__,#condition); std::abort(); \
} } while (0)

std::vector<uint8_t> status(std::initializer_list<std::pair<uint8_t,uint16_t>> values) {
  std::vector<uint8_t> f{0,0,8};
  for (const auto &entry:values) {
    f.push_back(entry.first); f.push_back(entry.second>>8); f.push_back(entry.second&255);
  }
  f[0]=f.size()+1; f.push_back(xor_sum(f.data(),f.size())); return f;
}
bool same_float(float a,float b) {return a==b || (std::isnan(a)&&std::isnan(b));}
bool same(const State &a,const State &b) {
  return a.power==b.power && a.mode==b.mode && a.speed==b.speed &&
      same_float(a.target,b.target) && same_float(a.temperature,b.temperature) &&
      a.s21_raw==b.s21_raw && a.values==b.values && a.value_valid==b.value_valid;
}
void rejected(const std::vector<uint8_t> &f,Profile profile,const State &previous) {
  State output=previous; output.s21_raw={1,2,3,4};
  const State before=output;
  CHECK(!tai_update(f,profile,previous,output)); CHECK(same(output,before));
  State aliased=previous; CHECK(!tai_update(f,profile,aliased,aliased)); CHECK(same(aliased,previous));
}
int main() {
  const auto ac_full=status({{0,1},{1,4},{2,3},{3,24},{4,26},{14,1},{40,1234}});
  const auto dh_full=status({{0,1},{14,3},{10,1},{7,65}});
  State ac,dh;
  CHECK(tai_state(ac_full,Profile::TAI_AC,ac));
  CHECK(ac.power && ac.mode==Mode::HEAT && ac.speed==3 && ac.target==24 && ac.temperature==26);
  CHECK(tai_state(dh_full,Profile::TAI_DEHUM,dh));
  CHECK(dh.power && dh.speed==3 && dh.values[10]==1 && dh.value_valid[10]);
  State output=ac;
  const State saved=output;
  CHECK(!tai_state(status({{40,1300}}),Profile::TAI_AC,output)); CHECK(same(output,saved));
  CHECK(!tai_state(status({{0,1},{1,0},{2,3}}),Profile::TAI_AC,output)); CHECK(same(output,saved));
  CHECK(!tai_state(status({{10,1}}),Profile::TAI_DEHUM,output)); CHECK(same(output,saved));
  rejected(status({{40,1300}}),Profile::TAI_AC,State{});
  rejected(status({{10,0}}),Profile::TAI_DEHUM,State{});
  puts("PASS: initial TaiSEIA handshake still requires complete valid core; optional-only input cannot establish state");

  CHECK(tai_update(status({{40,1300}}),Profile::TAI_AC,ac,output));
  CHECK(output.values[40]==1300 && output.values[14]==1 && output.value_valid[14]);
  CHECK(output.power && output.mode==Mode::HEAT && output.speed==3 && output.target==24 && output.temperature==26);
  CHECK(tai_update(status({{0,0}}),Profile::TAI_AC,output,output));
  CHECK(!output.power && output.mode==Mode::OFF && output.values[1]==4 && output.value_valid[1]);
  CHECK(output.target==24 && output.values[40]==1300 && output.temperature==26);
  CHECK(tai_update(status({{0,1}}),Profile::TAI_AC,output,output));
  CHECK(output.power && output.mode==Mode::HEAT);
  CHECK(tai_update(status({{0,0},{1,1},{3,27}}),Profile::TAI_AC,output,output));
  CHECK(output.mode==Mode::OFF && output.values[1]==1 && output.target==27);
  CHECK(tai_update(status({{0,1},{2,0}}),Profile::TAI_AC,output,output));
  CHECK(output.mode==Mode::DRY && output.speed==0 && output.target==27);
  // A later full-core response need not repeat optional readings.
  CHECK(tai_update(status({{0,1},{1,0},{2,2},{3,22}}),Profile::TAI_AC,output,output));
  CHECK(output.mode==Mode::COOL && output.values[40]==1300 && output.value_valid[40]);
  CHECK(output.temperature==26 && output.values[14]==1);
  CHECK(tai_update(status({{10,0}}),Profile::TAI_DEHUM,dh,output));
  CHECK(!output.values[10] && output.value_valid[10] && output.values[7]==65 && output.speed==3);
  CHECK(tai_update(status({{14,4}}),Profile::TAI_DEHUM,output,output));
  CHECK(output.speed==4 && output.value_valid[10] && output.values[10]==0 && output.values[7]==65);
  puts("PASS: valid AC/DH deltas preserve omitted services, merge core values, and restore raw mode across Off/On");

  CHECK(tai_update(status({{40,0xffff},{4,0xffff}}),Profile::TAI_AC,ac,output));
  CHECK(!output.value_valid[40] && output.values[40]==0);
  CHECK(!output.value_valid[4] && std::isnan(output.temperature));
  CHECK(output.value_valid[14] && output.values[14]==1 && output.mode==Mode::HEAT);
  CHECK(tai_update(status({{10,0xffff}}),Profile::TAI_DEHUM,dh,output));
  CHECK(!output.value_valid[10] && output.values[10]==0 && output.values[7]==65);
  for (uint8_t service:{0,1,2,3}) rejected(status({{40,9999},{service,0xffff}}),Profile::TAI_AC,ac);
  for (uint8_t service:{0,14}) rejected(status({{10,0},{service,0xffff}}),Profile::TAI_DEHUM,dh);
  puts("PASS: explicit FFFF clears optional data; unknown core rejects atomically instead of using unreliable state");

  for (int temperature:{-40,-2,0,26,85}) {
    const uint16_t wire=temperature<0 ? uint16_t(temperature+65536) : uint16_t(temperature);
    CHECK(tai_update(status({{4,wire}}),Profile::TAI_AC,ac,output));
    CHECK(output.temperature==temperature && output.values[4]==wire && output.value_valid[4]);
  }
  CHECK(tai_update(status({{4,0xffff}}),Profile::TAI_AC,ac,output)); CHECK(std::isnan(output.temperature));
  for (uint16_t wire:{uint16_t(0xffd7),uint16_t(86),uint16_t(0x8000)}) {
    CHECK(tai_update(status({{4,wire}}),Profile::TAI_AC,ac,output)); CHECK(std::isnan(output.temperature));
  }
  puts("PASS: signed return-air temperature uses explicit two's-complement conversion; FFFF and out-of-range readings are unknown");

  for (const auto &bad:{status({{40,2000},{40,2001}}),status({{0,1},{0,0}}),
      status({{40,2000},{0,2}}),status({{40,2000},{1,5}}),status({{2,7}}),
      status({{3,9}}),status({{3,41}}),status({{128,1}})}) rejected(bad,Profile::TAI_AC,ac);
  rejected(status({{10,0},{14,5}}),Profile::TAI_DEHUM,dh);
  CHECK(tai_update(status({{10,0},{14,0}}),Profile::TAI_DEHUM,dh,output));
  CHECK(output.power && output.speed==0 && output.value_valid[14] && output.values[14]==0);
  CHECK(tai_update(status({{0,0},{14,0}}),Profile::TAI_DEHUM,dh,output)); CHECK(!output.power && output.speed==0);
  rejected(status({{10,0}}),Profile::UNKNOWN,dh);
  rejected(status({{40,2000}}),Profile::S21_AC,ac);
  State invalid_previous=ac; invalid_previous.values[1]=5;
  rejected(status({{40,2000}}),Profile::TAI_AC,invalid_previous);
  auto bad=status({{40,2000}}); bad[1]=1; bad.back()=xor_sum(bad.data(),bad.size()-1);
  rejected(bad,Profile::TAI_AC,ac);
  bad=status({{40,2000}}); bad[2]=7; bad.back()=xor_sum(bad.data(),bad.size()-1);
  rejected(bad,Profile::TAI_AC,ac);
  bad={6,0,8,0,0,0}; bad.back()=xor_sum(bad.data(),bad.size()-1);
  rejected(bad,Profile::TAI_AC,ac);
  const auto delta=status({{40,2000},{4,25}});
  for (size_t index=0;index<delta.size();index++) {bad=delta; bad[index]^=1; rejected(bad,Profile::TAI_AC,ac);}
  for (size_t length=0;length<delta.size();length++) {bad=delta; bad.resize(length); rejected(bad,Profile::TAI_AC,ac);}
  puts("PASS: duplicate/service/frame/checksum/core failures cannot partially mutate output, including aliased state");

  uint32_t rng=42;
  for (int count=0;count<100000;count++) {
    std::vector<uint8_t> noise(count%260);
    for (auto &byte:noise) {rng=rng*1664525+1013904223; byte=rng>>24;}
    output=ac;
    if(!tai_update(noise,Profile::TAI_AC,ac,output)) CHECK(same(output,ac));
    output=dh;
    if(!tai_update(noise,Profile::TAI_DEHUM,dh,output)) CHECK(same(output,dh));
    tai_identity(noise); tai_state(noise,Profile::TAI_AC,output); s21_state(noise,output);
  }
  puts("PASS: 100000 malformed/noise frames leave failed delta output unchanged");
}
'''


def make_harness(components):
    protocol = (components / "appliance_auto" / "protocol.h").read_text(encoding="utf-8")
    return PREFIX + protocol.replace("#pragma once", "") + TESTS


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("components", nargs="?", type=Path, default=Path(__file__).resolve().parents[1] / "universal_c6_components")
    parser.add_argument("--emit-cpp", type=Path, help="Write self-contained C++ for a remote compiler instead of running locally")
    parser.add_argument("--compiler", default="g++")
    args = parser.parse_args()
    source = make_harness(args.components)
    if args.emit_cpp:
        args.emit_cpp.write_text(source, encoding="utf-8")
        print(f"WROTE: {args.emit_cpp}; compile and execute to complete protocol checks")
        return
    compiler = shutil.which(args.compiler)
    if not compiler:
        parser.error(f"Compiler {args.compiler!r} unavailable; use --emit-cpp PATH")
    with tempfile.TemporaryDirectory(prefix="alefa-protocol-0618-") as temporary:
        folder = Path(temporary)
        cpp, executable = folder / "protocol-0618.cpp", folder / "protocol-0618"
        cpp.write_text(source, encoding="utf-8")
        subprocess.run([compiler,"-std=c++17","-O1","-g","-fsanitize=undefined","-fno-sanitize-recover=all",str(cpp),"-o",str(executable)],check=True)
        subprocess.run([str(executable)],check=True)


if __name__ == "__main__":
    main()
