"""Test the AFW01 BOOT gesture helper with a simulated 32-bit millisecond clock."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile


TESTS = r"""
#include <cassert>
#include <cstdio>
#include <initializer_list>
using esphome::pairing_portal::BootActions;
using Action=BootActions::Action;

struct Button {
  BootActions b;
  uint32_t now;
  unsigned ap=0,appliance=0,mijia=0;
  explicit Button(uint32_t start) : now(start) {}
  void consume(Action a) {
    if(a==Action::AP)++ap;
    else if(a==Action::APPLIANCE)++appliance;
    else if(a==Action::MIJIA)++mijia;
    else assert(a==Action::NONE);
  }
  void wait(uint32_t ms){now+=ms;consume(b.tick(now));}
  void press(){consume(b.edge(true,now));}
  void release(){consume(b.edge(false,now));}
  void tap(unsigned duration=150,unsigned pause=140){
    wait(pause);press();wait(duration);release();
  }
  void batch(unsigned n,unsigned duration=150,unsigned pause=140){
    while(n--)tap(duration,pause);
  }
  void counts(unsigned a,unsigned p,unsigned m) const {
    assert(ap==a && appliance==p && mijia==m);
  }
};
int main(){
  for(uint32_t t:{0U,UINT32_MAX-500U,UINT32_MAX-1499U,UINT32_MAX-10000U}) {
    // Exhaustively check prefixes, extra presses, and saturation.
    for(unsigned n=0;n<=30;n++){
      Button h(t);
      h.release();h.batch(n);
      h.counts(0,n>=10,0);
      h.wait(1000);h.counts(0,n>=10,0);
      h.wait(1);h.counts(n==5,n>=10,0);
      h.wait(12000);h.release();h.counts(n==5,n>=10,0);
      h.batch(10);h.counts(n==5,1+(n>=10),0);
      h.wait(1001);h.batch(5);h.wait(1001);h.counts(1+(n==5),1+(n>=10),0);
    }
    // The tenth release acts immediately and only once. Time is measured
    // between releases, so the maximum allowed pause depends on tap length.
    for(unsigned duration:{50U,150U,650U}){
      Button h(t);h.batch(9,duration,1000-duration);
      h.wait(1000-duration);h.press();h.wait(duration);h.counts(0,0,0);
      h.release();h.release();h.counts(0,1,0);
      h.wait(1001);h.batch(10,duration,1001-duration);h.wait(1100);
      h.counts(0,1,0);
    }
    // A held sixth button must never open the AP. Short noise and
    // unassigned holds reset pending taps. Long hold acts on release.
    for(unsigned duration:{0U,20U,49U,651U,1000U,5000U,6000U,7000U,9999U,
                           10000U,10001U,60000U,65000U}){
      Button h(t);h.batch(5);h.wait(950);h.press();
      h.wait(duration/2);h.press();h.wait(duration-duration/2);
      h.counts(0,0,0);h.release();h.release();
      h.wait(1);h.counts(0,0,duration>=10000);
      h.batch(9);h.counts(0,0,duration>=10000);
      h.tap();h.counts(0,1,duration>=10000);
    }
    // Press #6 begins inside the allowed gap but finishes outside.
    // No transient five-tap action, and this release starts a new sequence.
    Button slow(t);slow.batch(5);slow.tap(150,900);slow.wait(1001);slow.counts(0,0,0);
    // No timer poll occurred between the fifth release and the next down.
    Button busy(t);busy.batch(5);busy.now+=1500;busy.press();busy.counts(1,0,0);
    busy.wait(200);busy.release();busy.batch(4);busy.wait(1001);busy.counts(2,0,0);
    // The fifth release just before rollover is still recognized once.
    Button wrap(UINT32_MAX-5*290-1);wrap.batch(5);wrap.wait(1000);wrap.counts(0,0,0);
    wrap.wait(1);wrap.counts(1,0,0);
    Button hold(t);hold.press();hold.wait(9999);hold.press();hold.wait(1);
    hold.counts(0,0,0);hold.release();hold.wait(5000);hold.counts(0,0,1);
  }
  puts("PASS BOOT: 5 + quiet AP, 10 appliance once, 10s hold Mijia on release, no mixed triggers, bounds, bounce, delayed polling and wrap");
}
"""


def make_harness(components):
    header = (components / "pairing_portal" / "boot_actions.h").read_text(encoding="utf8")
    return header.replace("#pragma once", "") + "\n" + TESTS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("components", type=Path, nargs="?",
                        default=Path(__file__).resolve().parents[1] / "universal_c6_components")
    parser.add_argument("--emit-cpp", type=Path)
    parser.add_argument("--compiler", default="g++")
    args = parser.parse_args()
    src = make_harness(args.components)
    if args.emit_cpp:
        args.emit_cpp.parent.mkdir(parents=True, exist_ok=True)
        args.emit_cpp.write_text(src, encoding="utf8")
        print("WROTE:", args.emit_cpp)
        return
    with tempfile.TemporaryDirectory(prefix="afw01-boot74-") as folder:
        cpp = Path(folder) / "boot74.cpp"
        cpp.write_text(src, encoding="utf8")
        exe = cpp.with_suffix(".exe" if os.name == "nt" else "")
        flags = ["-static"] if os.name == "nt" else []
        subprocess.run([args.compiler, "-std=c++17", "-O1", "-Wall", "-Wextra", "-Werror",
                        "-UNDEBUG", *flags, cpp, "-o", exe], check=True)
        subprocess.run([exe], check=True)


if __name__ == "__main__":
    main()
