"""Compile martinhladil's unmodified test_protocol.cpp against AFW01's actual codecs.
Run with python check_martin_afw01.py MARTIN_REPO AFW01_SOURCE --compiler g++.
The second argument contains universal_c6_components. Does not access devices.
"""
from pathlib import Path
import argparse,hashlib,os,subprocess,tempfile
cli=argparse.ArgumentParser(description=__doc__)
cli.add_argument("reference",type=Path)
cli.add_argument("afw01",type=Path)
cli.add_argument("--compiler",default="g++")
args=cli.parse_args()
source=(args.reference/"tests/test_protocol.cpp").read_bytes()
tree=(args.afw01/"universal_c6_components/appliance_auto").resolve()
assert (tree/"fujitsu_protocol.h").is_file()
canonical=source.replace(b"\r\n",b"\n")
blob=hashlib.sha1(b"blob "+str(len(canonical)).encode()+b"\0"+canonical).hexdigest()
if blob!="bc15f8b22e0ae981a87f6b78edd8623b3782ca98":
    raise SystemExit("Expected martinhladil/esphome_fujitsu_ac c0b3a533 tests/test_protocol.cpp")
print("Testing",tree,"using original test blob",blob,flush=True)
with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)
    (d/"test_protocol.cpp").write_bytes(source)
    (d/"protocol.h").write_text(r"""
#pragma once
#include "fujitsu_protocol.h"
#include <algorithm>
#include <stdexcept>
namespace esphome::fujitsu_ac {
namespace fu=esphome::appliance_auto::fujitsu;
using esphome::appliance_auto::State;
using esphome::appliance_auto::ServiceCapabilities;
using esphome::appliance_auto::Mode;
constexpr auto MAX_FRAME_LEN=fu::MAX_FRAME;
constexpr uint8_t CMD_INIT1=0,CMD_INIT2=1,CMD_READ=3;
inline size_t build_frame(uint8_t cmd,const uint8_t* src,size_t n,uint8_t *out){
  // The author tests a two-address example, not the periodic CAP group.
  if(cmd==CMD_READ && n!=4)throw std::runtime_error("Unexpected read vector");
  const auto frame=cmd==CMD_READ?fu::read({uint16_t((src[0]<<8)|src[1]),uint16_t((src[2]<<8)|src[3])}):
      fu::query(cmd==CMD_INIT1?fu::Step::INIT1:fu::Step::INIT2);
  if(!fu::valid(frame)||frame[0]!=cmd||frame[4]!=n||!std::equal(src,src+n,frame.begin()+5))
    throw std::runtime_error("AFW01 request payload mismatch");
  std::copy(frame.begin(),frame.end(),out);
  return frame.size();
}
inline bool frame_valid(const uint8_t *buf,size_t n){return fu::valid(fu::Frame(buf,buf+n));}
inline uint16_t encode_setpoint(float t){
  const auto frame=fu::control(State{},Mode::COOL,-1,-1,t,-1);
  if(!fu::valid(frame)||frame.size()!=11||fu::get(frame,5)!=fu::TARGET)
    throw std::runtime_error("No AFW01 temperature write");
  return fu::get(frame,7);
}
inline float decode_setpoint(uint16_t raw){
  fu::Frame reply{3,0,0,0,0,1};
  for(auto id:{fu::POWER,fu::MODE,fu::FAN,fu::TARGET}){
    fu::put(reply,id);fu::put(reply,id==fu::TARGET?raw:id==fu::FAN?0:1);
  }
  State s;
  if(!fu::status(fu::finish(reply),ServiceCapabilities{},s))
    throw std::runtime_error("AFW01 status decode failed");
  return s.target;
}
inline float decode_temp_offset(uint16_t raw,bool outdoor){return fu::temperature(raw,outdoor);}
}
""",encoding="utf8")
    exe=d/('protocol.exe' if os.name=="nt" else 'protocol')
    subprocess.run([args.compiler,"-std=c++17",*(["-static"] if os.name=="nt" else []),"-I",str(tree),str(d/"test_protocol.cpp"),"-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
