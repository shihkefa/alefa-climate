"""Emit the actual YAML RGB lambda with fake status/light objects."""
from pathlib import Path
import argparse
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
struct Radio {
 bool disabled=false,connected=false,ap=false;
 bool is_disabled()const{return disabled;}
 bool is_connected()const{return connected;}
 bool is_ap_active()const{return ap;}
} radio,*global_wifi_component=&radio;
}
struct Light {
 bool on=false;float r=0,g=0,b=0,brightness=0;
 struct Call {
  Light *l;bool enable;float red=0,green=0,blue=0,brightness=0;int transition=-1;
  void set_transition_length(int ms){transition=ms;}
  void set_brightness(float v){brightness=v;}
  void set_rgb(float r,float g,float b){red=r;green=g;blue=b;}
  void perform(){
   if(!enable)assert(transition==0);
   l->on=enable;l->r=red;l->g=green;l->b=blue;l->brightness=brightness;
  }
 };
 Call turn_on(){return {this,true};}Call turn_off(){return {this,false};}
} status_rgb;
void tick() {
"""
suffix=r"""
}
int main() {
 for(bool paired:{false,true})for(bool online:{false,true})for(bool disabled:{false,true})
 for(bool connected:{false,true})for(bool ap:{false,true}){
  matter_bridge.paired=paired;appliance.active=online;esphome::wifi::radio={disabled,connected,ap};
  const bool red=!disabled&&connected;
  const bool blue=paired&&red;
  const bool green=online;
  bool saw_red=false,saw_green=false,saw_blue=false;
  for(int i=0;i<200;i++){
   tick();
   assert(status_rgb.on==(blue||green||red));
   assert(green || status_rgb.g==0);assert(blue || status_rgb.b==0);
   assert(red || status_rgb.r==0);
   const bool peak=status_rgb.brightness>=0.295f;
   saw_red|=status_rgb.r>0.9f&&peak;saw_green|=status_rgb.g>0.9f&&peak;saw_blue|=status_rgb.b>0.9f&&peak;
   if(status_rgb.on){assert(status_rgb.brightness>=0.159f&&status_rgb.brightness<=0.301f);
     assert(std::fabs(status_rgb.r+status_rgb.g+status_rgb.b-1)<0.001f);}
  }
  assert(saw_red==red&&saw_green==green&&saw_blue==blue);
 }
 // A manual AP can coexist with a home station. Toggling the AP must
 // never mask valid appliance traffic or create a station connection.
 auto &radio=esphome::wifi::radio;
 matter_bridge.paired=false;appliance.active=false;
 radio={false,false,true};tick();assert(!status_rgb.on);
 appliance.active=true;tick();assert(status_rgb.on&&status_rgb.g==1.0f);
 radio.ap=false;tick();assert(status_rgb.on&&status_rgb.g==1.0f);
 appliance.active=false;radio.ap=true;radio.connected=true;
 tick();assert(status_rgb.on&&status_rgb.r==1.0f);
 appliance.active=true;radio.connected=false;
 tick();assert(status_rgb.on&&status_rgb.g==1.0f&&status_rgb.r==0.0f);
 appliance.active=false;tick();assert(!status_rgb.on);
 std::puts("PASS: RGB 32 combinations x 200 ticks; AP independent, red STA, green verified appliance, blue committed Matter + STA");
}
"""
# initializer_list is explicitly needed on hosts rather than supplied by ESPHome.
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--emit-cpp',type=Path,default=root.parent/'validation/led-policy-0623.cpp')
out=parser.parse_args().emit_cpp
out.parent.mkdir(exist_ok=True, parents=True)
out.write_text('#include <initializer_list>\n'+prefix+body+suffix,encoding='utf-8')
print('WROTE:',out)
