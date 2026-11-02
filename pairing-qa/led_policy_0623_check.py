"""Emit the actual YAML RGB lambda with fake status/light objects."""
from pathlib import Path
import textwrap
root=Path(__file__).resolve().parents[1]
yaml=(root/'Universal-C6-Pairing.yaml').read_text(encoding='utf-8')
body=yaml.split('      - lambda: |-\n',1)[1].split('\n# ESPHome integration',1)[0]
body=textwrap.dedent(body)
prefix=r"""
#include <cmath>
#include <cassert>
#include <cstdio>
#define id(x) x
struct Appliance {bool active=false;bool online()const{return active;}} appliance;
struct Matter {bool paired=false;bool commissioned()const{return paired;}} matter_bridge;
namespace esphome::wifi {
struct Radio {bool disabled=false;bool is_disabled()const{return disabled;}} radio,*global_wifi_component=&radio;
}
struct Light {
 bool on=false;float r=0,g=0,b=0,brightness=0;
 struct Call {Light *l;void set_transition_length(int){} void set_brightness(float v){l->brightness=v;}
 void set_rgb(float r,float g,float b){l->r=r;l->g=g;l->b=b;} void perform(){}};
 Call turn_on(){on=true;return {this};}Call turn_off(){on=false;r=g=b=0;return {this};}
} status_rgb;
void tick() {
"""
suffix=r"""
}
int main() {
 for(bool paired:{false,true})for(bool online:{false,true})for(bool disabled:{false,true}){
  matter_bridge.paired=paired;appliance.active=online;esphome::wifi::radio.disabled=disabled;
  for(int i=0;i<200;i++){
   tick();const bool red=!paired&&!disabled;
   assert(status_rgb.on==(paired||online||red));
   assert(online || status_rgb.g==0);assert(paired || status_rgb.b==0);
   assert(red || status_rgb.r==0);assert(!paired || status_rgb.r==0);
   if(status_rgb.on){assert(status_rgb.brightness>=0.119f&&status_rgb.brightness<=0.301f);
     assert(std::fabs(status_rgb.r+status_rgb.g+status_rgb.b-1)<0.001f);}
  }
 }
 std::puts("PASS: actual RGB lambda, all 8 status combinations; no green without appliance handshake, paired Thread excludes red, active colors blend and breathe");
}
"""
# initializer_list is explicitly needed on hosts rather than supplied by ESPHome.
out=root/'pairing-qa/led-policy-0623.cpp'
out.write_text('#include <initializer_list>\n'+prefix+body+suffix,encoding='utf-8')
print('WROTE:',out)
