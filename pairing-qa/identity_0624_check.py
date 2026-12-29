"""Exercise actual identity storage/load/reset methods with fake SDK dependencies.

The fake RNG, NVS and SPAKE primitive test lifecycle/error handling, not radio,
flash power-loss physics or the SDK's cryptographic implementation.
"""
from pathlib import Path
import argparse
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / 'universal_c6_components/matter/matter_component.cpp').read_text(encoding='utf-8')
HEADER = (ROOT / 'universal_c6_components/matter/commissioning_identity.h').read_text(encoding='utf-8').replace('#pragma once', '')

def method(signature):
    start = SOURCE.index(signature)
    opening = SOURCE.index('{', start)
    level = 1
    end = opening + 1
    while level:
        level += (SOURCE[end] == '{') - (SOURCE[end] == '}')
        end += 1
    return SOURCE[start:end]

globals_code = SOURCE[SOURCE.index('static constexpr const char *NVS_NAMESPACE'):SOURCE.index('class EspHomeCommissionableDataProvider')]
storage = SOURCE[SOURCE.index('// The private identity partition'):SOURCE.index('namespace esphome::matter {')]
setup = method('void MatterComponent::setup()')
# Run the actual setup and STA gate. Stub only node creation after QR generation.
loop = method('void MatterComponent::loop()')
network_start = method('void MatterComponent::start_on_network_()')
assert 'this->generate_commissioning_codes_();' in network_start
network_start = network_start.split('  // Always update device-name', 1)[0] + '  started = true;\n}\n'
assert 'RendezvousInformationFlag::kOnNetwork' in method('void MatterComponent::generate_commissioning_codes_()')
reset = method('void MatterComponent::factory_reset()')
reset_all = method('void MatterComponent::factory_reset_all()')

PREFIX = r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <cstdio>
#include <functional>
#include <map>
#include <set>
#include <string>
#include <vector>
#define ESP_LOGI(...) ((void)0)
#define ESP_LOGE(...) ((void)0)
#define ESP_LOGW(...) ((void)0)
#define USE_WIFI 1
#define BASE64_ENCODED_LEN(n) ((((n)+2)/3)*4)
using esp_err_t=int;
constexpr int ESP_OK=0, ESP_ERR_NVS_NOT_FOUND=1, ERROR=2, ESP_ERR_NVS_NO_FREE_PAGES=3;
constexpr int NVS_READONLY=0,NVS_READWRITE=1,CHIP_NO_ERROR=0;
#define CHIP_ERROR_FORMAT "d"
struct ChipError {int value=0;int Format()const{return value;}bool operator!=(int v)const{return value!=v;}};
uint32_t rng_state=0x13579bdf;
uint32_t esp_random(){rng_state=rng_state*1664525u+1013904223u;return rng_state;}
std::array<uint8_t,6> board_mac{0x02,0x11,0x22,0x33,0x44,0x55};
bool mac_fail=false,crypto_fail=false,init_fail=false,open_fail=false,read_fail=false;
bool write_fail=false,commit_fail=false,readback_fail=false,legacy_open_fail=false;
bool default_initialized=true;
int writes=0,commits=0,default_erases=0,factory_erases=0,reboots=0,qr_generations=0;
int esp_efuse_mac_get_default(uint8_t *mac){if(mac_fail)return ERROR;memcpy(mac,board_mac.data(),6);mac[6]=0xaa;mac[7]=0xbb;return ESP_OK;}
namespace chip {
struct ByteSpan {const uint8_t *p;size_t n;ByteSpan(const uint8_t*p,size_t n):p(p),n(n){}};
struct MutableByteSpan {uint8_t *p;size_t n;MutableByteSpan(uint8_t*p,size_t n):p(p),n(n){}};
namespace Crypto {
constexpr size_t kSpake2p_VerifierSerialized_Length=97;
struct Spake2pVerifier {
 std::array<uint8_t,97> bytes{};
 int Generate(uint32_t iterations,ByteSpan salt,uint32_t pin){
  if(crypto_fail)return ERROR;
  uint32_t state=pin^iterations;
  for(size_t i=0;i<salt.n;i++)state=(state^salt.p[i])*16777619u;
  for(auto &b:bytes){state=state*1103515245u+12345;b=uint8_t(state>>19);}
  return CHIP_NO_ERROR;
 }
 int Serialize(MutableByteSpan out){assert(out.n==bytes.size());memcpy(out.p,bytes.data(),bytes.size());return CHIP_NO_ERROR;}
};
}
uint32_t Base64Decode32(const char *s,size_t n,uint8_t *out){
 const std::string alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
 uint32_t bits=0;int count=0;size_t written=0;
 for(size_t i=0;i<n;i++){
  if(s[i]=='=')break;
  const auto v=alphabet.find(s[i]);if(v==std::string::npos)return 0;
  bits=(bits<<6)|uint32_t(v);count+=6;
  if(count>=8){count-=8;out[written++]=uint8_t(bits>>count);}
 }
 return uint32_t(written);
}
}
struct Entry {int type;std::vector<uint8_t> bytes;};
using Space=std::map<std::string,Entry>;
using Flash=std::map<std::string,Space>;
Flash flash;
struct nvs_handle_t {std::string space;};
std::string space(const char *partition,const char *ns){return std::string(partition)+"/"+ns;}
int nvs_flash_init_partition(const char *name){assert(std::string(name)=="alefa_factory");return init_fail?ESP_ERR_NVS_NO_FREE_PAGES:ESP_OK;}
int nvs_open_from_partition(const char *part,const char *ns,int mode,nvs_handle_t *handle){
 if(open_fail)return ERROR;
 const auto key=space(part,ns);
 if(mode==NVS_READONLY&&!flash.count(key))return ESP_ERR_NVS_NOT_FOUND;
 flash[key];handle->space=key;return ESP_OK;
}
int nvs_open(const char *ns,int mode,nvs_handle_t *h){
 if(!default_initialized||legacy_open_fail)return ERROR;
 return nvs_open_from_partition("nvs",ns,mode,h);
}
void nvs_close(nvs_handle_t){}
int nvs_get_u32(nvs_handle_t h,const char *key,uint32_t *out){
 if(read_fail)return ERROR;
 auto &s=flash[h.space];auto it=s.find(key);if(it==s.end())return ESP_ERR_NVS_NOT_FOUND;
 if(it->second.type!=0||it->second.bytes.size()!=4)return ERROR;
 memcpy(out,it->second.bytes.data(),4);return ESP_OK;
}
int nvs_get_str(nvs_handle_t h,const char *key,char *out,size_t *length){
 auto &s=flash[h.space];auto it=s.find(key);if(it==s.end())return ESP_ERR_NVS_NOT_FOUND;
 if(it->second.type!=1||*length<it->second.bytes.size())return ERROR;
 memcpy(out,it->second.bytes.data(),it->second.bytes.size());*length=it->second.bytes.size();return ESP_OK;
}
int nvs_get_blob(nvs_handle_t h,const char *key,void *out,size_t *length){
 if(read_fail)return ERROR;
 auto &s=flash[h.space];auto it=s.find(key);if(it==s.end())return ESP_ERR_NVS_NOT_FOUND;
 if(it->second.type!=2||*length<it->second.bytes.size())return ERROR;
 memcpy(out,it->second.bytes.data(),it->second.bytes.size());*length=it->second.bytes.size();
 if(readback_fail&&writes)static_cast<uint8_t*>(out)[0]^=1;
 return ESP_OK;
}
int nvs_set_blob(nvs_handle_t h,const char *key,const void *data,size_t length){
 if(write_fail)return ERROR;
 ++writes;const auto *p=static_cast<const uint8_t*>(data);flash[h.space][key]={2,{p,p+length}};return ESP_OK;
}
int nvs_commit(nvs_handle_t){++commits;return commit_fail?ERROR:ESP_OK;}
int nvs_erase_all(nvs_handle_t h){
 if(h.space.rfind("alefa_factory/",0)==0)++factory_erases;
 flash[h.space].clear();return ESP_OK;
}
struct Preferences {void reset(){
 ++default_erases;default_initialized=false;
 for(auto it=flash.begin();it!=flash.end();)if(it->first.rfind("nvs/",0)==0)it=flash.erase(it);else ++it;
}} preferences,*global_preferences=&preferences;
struct Application {void safe_reboot(){++reboots;}} App;
namespace wifi {
struct Radio {
 bool disabled=false,connected=false,ap=false;
 bool is_disabled() const {return disabled;}
 bool is_connected() const {return connected;}
 bool is_ap_active() const {return ap;}
} radio,*global_wifi_component=&radio;
}
namespace appliance_auto {
struct Appliance {bool known=true;bool configured()const{return known;}void clear_profile(){}} appliance,*global_appliance=&appliance;
}
namespace esp_matter {int factory_reset(){
 for(auto ns:{"chip-config","chip-counters","CHIP_KVS","openthread"})flash.erase(space("nvs",ns));
 ++reboots;return ESP_OK;
}}
namespace chip::DeviceLayer {
struct Platform {bool fail=false;ChipError ScheduleWork(void(*fn)(intptr_t)){if(fail)return {ERROR};fn(0);return {};}} platform;
Platform &PlatformMgr(){return platform;}
}
'''

CLASS = r'''
class MatterComponent {
 public:
 bool started=false,failed=false,waiting_for_wifi_=false;
 bool is_failed()const{return failed;}
 uint16_t discriminator_=0;uint32_t passcode_=0;
 bool ready()const{return started;}
 void mark_failed(){failed=true;}
 void generate_commissioning_codes_(){++qr_generations;}
 void setup();void loop();void start_on_network_();void factory_reset();void factory_reset_all();
 void set_timeout(const char*,int,std::function<void()> fn){fn();}
};
MatterComponent *global_matter_component=nullptr;
'''

TESTS = r'''
using namespace esphome::matter::identity;
void clean(){
 flash.clear();default_initialized=true;mac_fail=crypto_fail=init_fail=open_fail=read_fail=false;
 write_fail=commit_fail=readback_fail=legacy_open_fail=false;writes=commits=0;
 default_erases=factory_erases=reboots=qr_generations=0;g_commissioning_data_ready=false;
 board_mac={0x02,0x11,0x22,0x33,0x44,0x55};appliance_auto::appliance.known=true;
 wifi::radio={};wifi::global_wifi_component=&wifi::radio;
}
Entry &saved(){return flash["alefa_factory/chip-factory"]["identity-v1"];}
void legacy_u32(const char *key,uint32_t v){
 std::vector<uint8_t> data(4);memcpy(data.data(),&v,4);flash["nvs/chip-factory"][key]={0,data};
}
void legacy(uint32_t pin=38461925,uint32_t disc=731){legacy_u32("pin-code",pin);legacy_u32("discriminator",disc);}
void cold(){g_commissioning_data_ready=false;default_initialized=true;}
bool load(uint16_t &d,uint32_t &p){return load_or_generate_commissioning_data(d,p);}
void record_checks(){
 Data d;d.mac=board_mac;d.passcode=38461925;d.discriminator=731;
 for(size_t i=0;i<d.salt.size();i++)d.salt[i]=uint8_t(i);
 assert(generate_spake_verifier(d.passcode,d.iterations,d.salt.data(),d.verifier.data()));
 auto record=encode(d);Data out;assert(decode(record,board_mac,out));assert(encode(out)==record);
 for(size_t i=0;i<record.size();i++)for(int bit=0;bit<8;bit++){
  auto bad=record;bad[i]^=uint8_t(1<<bit);assert(!decode(bad,board_mac,out));
 }
 auto other=board_mac;other[5]^=1;assert(!decode(record,other,out));
 for(auto pin:{0u,12345678u,87654321u,11111111u,99999999u,100000000u}){
  d.passcode=pin;assert(!decode(encode(d),board_mac,out));
 }
 d.passcode=38461925;d.discriminator=4096;assert(!decode(encode(d),board_mac,out));
 d.discriminator=0;d.iterations=999;assert(!decode(encode(d),board_mac,out));
 d.iterations=100001;assert(!decode(encode(d),board_mac,out));
 assert(crc32(reinterpret_cast<const uint8_t*>("123456789"),9)==0xcbf43926u);
}
int main(){
 clean();record_checks();uint16_t d=0;uint32_t p=0;
 assert(load(d,p)&&valid_passcode(p)&&g_commissioning_data_ready&&writes==1);
 const auto original=saved().bytes;const auto pin=p;const auto disc=d;
 const auto salt=std::vector<uint8_t>(g_commissioning_salt,g_commissioning_salt+32);
 for(int i=0;i<20;i++){cold();assert(load(d,p)&&p==pin&&d==disc&&saved().bytes==original&&writes==1);}
 assert(std::equal(salt.begin(),salt.end(),g_commissioning_salt));
 for(bool ready:{false,true}){
  flash["nvs/openthread"]["dataset"]={2,{1,2,3}};legacy_u32("wifi",5);
  MatterComponent m;m.started=ready;m.factory_reset_all();assert(default_erases>0&&factory_erases==0);
  assert(!flash.count("nvs/openthread")&&!flash.count("nvs/chip-factory"));
  cold();assert(load(d,p)&&p==pin&&d==disc&&saved().bytes==original);
 }
 puts("PASS: fresh identity, 20 cold boots, application-only/default-NVS resets retain exact PIN/discriminator/salt/verifier");
 clean();legacy();MatterComponent early;appliance_auto::appliance.known=false;
 early.factory_reset_all();assert(default_erases==1&&saved().bytes.size()==RECORD_SIZE);
 cold();assert(load(d,p)&&p==38461925&&d==731);
 cold();early.setup();assert(!early.failed&&qr_generations==0&&early.passcode_==p&&early.discriminator_==d);
 wifi::radio.connected=true;
 for(int i=0;i<10;++i)early.loop();
 assert(!early.waiting_for_wifi_&&!early.ready()&&qr_generations==0);
 // A successful appliance identification reboots into a configured profile.
 appliance_auto::appliance.known=true;cold();MatterComponent pending;pending.setup();
 assert(!pending.failed&&pending.waiting_for_wifi_&&!pending.ready()&&qr_generations==0);
 assert(pending.passcode_==p&&pending.discriminator_==d);
 wifi::global_wifi_component=nullptr;pending.loop();assert(pending.waiting_for_wifi_&&qr_generations==0);
 wifi::global_wifi_component=&wifi::radio;
 for(bool disabled:{false,true})for(bool connected:{false,true})for(bool ap:{false,true}){
  if(!disabled&&connected)continue;
  wifi::radio={disabled,connected,ap};
  for(int j=0;j<10;++j)pending.loop();
  assert(pending.waiting_for_wifi_&&!pending.ready()&&qr_generations==0);
 }
 wifi::radio={false,true,true};pending.loop();
 assert(!pending.waiting_for_wifi_&&pending.ready()&&qr_generations==1);
 for(int j=0;j<20;++j){wifi::radio.connected=(j%2==0);pending.loop();}
 assert(qr_generations==1&&pending.passcode_==p&&pending.discriminator_==d&&writes==1);
 puts("PASS: legacy migration before legacy full reset; setup loads identity before handshake; connected STA with AP starts QR exactly once even across reconnects");
 clean();legacy();init_fail=true;MatterComponent blocked;blocked.setup();
 wifi::radio.connected=true;blocked.loop();
 assert(blocked.failed&&!blocked.ready()&&qr_generations==0&&writes==0);
 puts("PASS: failed identity initialization cannot publish Matter codes on a connected STA");
 clean();legacy();legacy_u32("iteration-count",2048);
 std::string b64="AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=";
 flash["nvs/chip-factory"]["salt"]={1,{b64.begin(),b64.end()}};
 flash["nvs/chip-factory"]["salt"].bytes.push_back(0);
 assert(load(d,p)&&p==38461925&&g_commissioning_iterations==2048);
 for(int i=0;i<32;i++)assert(g_commissioning_salt[i]==i);
 clean();legacy();b64=std::string(44,'A');flash["nvs/chip-factory"]["salt"]={1,{b64.begin(),b64.end()}};
 flash["nvs/chip-factory"]["salt"].bytes.push_back(0);
 assert(load(d,p)&&p==38461925); // malformed 33-byte base64 cannot overflow salt
 puts("PASS: complete/legacy missing verifier migration preserves PIN; malformed base64 handled safely");
 for(int failure=0;failure<7;failure++){
  clean();legacy();
  if(failure==0)mac_fail=true;if(failure==1)init_fail=true;if(failure==2)open_fail=true;
  if(failure==3)read_fail=true;if(failure==4)write_fail=true;if(failure==5)commit_fail=true;
  if(failure==6)readback_fail=true;
  MatterComponent m;m.factory_reset_all();assert(default_erases==0&&factory_erases==0&&!g_commissioning_data_ready);
  assert(flash["nvs/chip-factory"].count("pin-code"));
 }
 for(int failure=0;failure<6;failure++){
  clean();if(failure==0)legacy_u32("pin-code",38461925);
  if(failure==1)legacy(12345678);if(failure==2)legacy(38461925,4096);
  if(failure==3){legacy();legacy_u32("iteration-count",0);}
  if(failure==4){legacy();crypto_fail=true;}if(failure==5)legacy_open_fail=true;
  assert(!load(d,p)&&!g_commissioning_data_ready&&writes==0);
 }
 puts("PASS: init/open/read/write/commit/readback/crypto/partial/invalid legacy failures never erase or publish a replacement code");
 clean();assert(load(d,p));auto record=saved().bytes;saved().bytes[10]^=1;
 cold();assert(!load(d,p)&&writes==1);assert(saved().bytes[10]!=(record[10]));
 saved().bytes=record;board_mac[5]^=1;assert(!load(d,p)&&writes==1);
 board_mac[5]^=1;Record rec{};std::copy(record.begin(),record.end(),rec.begin());Data bad;
 assert(decode(rec,board_mac,bad));bad.verifier[0]^=1;auto badrec=encode(bad);saved().bytes={badrec.begin(),badrec.end()};
 assert(!load(d,p)&&writes==1);saved().bytes.pop_back();assert(!load(d,p)&&writes==1);
 puts("PASS: CRC/MAC/length/SPAKE mismatch fails closed; no silent rekey or erase");
 std::set<uint32_t> pins;
 for(int i=0;i<256;i++){clean();board_mac[4]=uint8_t(i);assert(load(d,p));assert(pins.insert(p).second);}
 puts("PASS: 256 simulated independently initialized boards have distinct valid random PINs (sample check, not a global uniqueness guarantee)");
}
'''

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--emit-cpp', type=Path)
    args = parser.parse_args()
    cpp = PREFIX + HEADER + globals_code + storage + CLASS + setup + loop + network_start + reset + reset_all + TESTS
    if args.emit_cpp:
        args.emit_cpp.write_text(cpp, encoding='utf-8')
        print('WROTE:', args.emit_cpp)
        return
    compiler = shutil.which('g++')
    assert compiler, 'Use --emit-cpp PATH and compile on the build host'
    with tempfile.TemporaryDirectory() as temporary:
        src = Path(temporary) / 'identity.cpp'
        exe = Path(temporary) / 'identity'
        src.write_text(cpp, encoding='utf-8')
        subprocess.run([compiler, '-std=c++17', '-O1', '-g', '-fsanitize=undefined',
                        '-fno-sanitize-recover=all', str(src), '-o', str(exe)], check=True)
        subprocess.run([str(exe)], check=True)

if __name__ == '__main__':
    main()
