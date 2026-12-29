// Host-only checks. All example credentials and addresses are synthetic.
#include "../universal_c6_components/pairing_portal/mqtt_settings.h"
#include "../universal_c6_components/appliance_auto/protocol.h"
#include <cassert>
#include <cstdio>
using namespace esphome::pairing_portal::mqttcfg;
using esphome::appliance_auto::Mode;

void configuration() {
  Config defaults,saved;
  assert(!defaults.enabled && !defaults.tls && defaults.port==1883 && defaults.password.empty());
  assert(base(defaults,"node-010203")=="alefa/node-010203");
  Form f{"1","1","broker.lan","8883","operator","test secret","0","office/ac-2.room_1"};
  assert(apply(defaults,f,saved)==Result::OK);
  assert(saved.enabled && saved.tls && saved.port==8883);
  assert(base(saved,"node-010203")=="office/ac-2.room_1/node-010203");
  f.password.clear();
  Config out;
  auto unchanged=[&](const Form &x,Result expected) {
    Config before=saved;
    assert(apply(before,x,before)==expected);
    const auto a=pack(saved), b=pack(before);
    assert(std::memcmp(&a,&b,sizeof a)==0);
  };
  for(int i=0;i<5;++i) {
    Form x=f;
    if(i==0)x.host="elsewhere.lan";
    if(i==1)x.port="1883";
    if(i==2)x.tls="0";
    if(i==3)x.username="another";
    if(i==4)x.username="";
    unchanged(x,Result::PASSWORD_REQUIRED);
    x.enabled="0";
    unchanged(x,Result::PASSWORD_REQUIRED);
    x.clear_password="1";
    assert(apply(saved,x,out)==Result::OK && out.password.empty());
    x.password="new";
    unchanged(x,Result::INVALID);
    x.clear_password="0";
    if(i==4)unchanged(x,Result::INVALID);
    else assert(apply(saved,x,out)==Result::OK && out.password=="new");
  }
  f.enabled="0";
  f.topic="another/topic";
  assert(apply(saved,f,out)==Result::OK && !out.enabled && out.password==saved.password);
  f.enabled="1";
  assert(apply(out,f,out)==Result::OK && out.enabled && out.password==saved.password);
  f.clear_password="1";
  assert(apply(out,f,out)==Result::OK && out.password.empty());
  for(char c:pack(out).password)assert(!c);
  f.clear_password="0";
  f.username="";
  f.topic="";
  f.host="";
  unchanged(f,Result::INVALID);
  f.enabled="0";
  assert(apply(defaults,f,out)==Result::OK);
  f.enabled="1";
  for(auto host:{"broker","B-1.office.local","192.168.0.1","1.2.3.255","127.0.0.1"}) {
    f.host=host;
    assert(apply(defaults,f,out)==Result::OK && out.host==host);
  }
  for(auto host:{"-x","x-",".x","x.","a..b","a .b","10.0.0","256.0.0.1","01.2.3.4",
                 "999","http://x","a/b","host:1883","x@y","X\n","::1","a_b","\xc2\xa0"}) {
    f.host=host;
    unchanged(f,Result::INVALID);
  }
  f.host=std::string("x\0y",3);
  unchanged(f,Result::INVALID);
  f.host=std::string(64,'a');
  unchanged(f,Result::INVALID);
  f.host=std::string(63,'a')+"."+std::string(63,'b');
  f.username=std::string(63,'c');
  f.password=std::string(95,'d');
  f.topic=std::string(63,'e');
  f.port="65535";
  assert(apply(defaults,f,out)==Result::OK && out.port==65535);
  Config restored;
  assert(unpack(pack(out),restored));
  assert(out.host==restored.host && out.password==restored.password &&
         out.username==restored.username && out.topic==restored.topic);
  for(auto field:{&Form::host,&Form::username,&Form::password,&Form::topic}) {
    Form x=f;
    (x.*field)+='X';
    unchanged(x,Result::INVALID);
  }
  for(auto field:{&Form::enabled,&Form::clear_password,&Form::tls})for(auto bad:{"","00","yes","-1","2","true"}) {
    Form x=f;
    x.*field=bad;
    unchanged(x,Result::INVALID);
  }
  for(auto bad:{"0","65536","01","1883 ","+1883","1.0","1e3","-1","","999999999999999999999"}) {
    f.port=bad;
    unchanged(f,Result::INVALID);
  }
  f.port="1";
  for(auto bad:{"/office","office/","a//b","a/../b","a/.","a/./b",".","..","$SYS","a/#","a/+","a b","%MQTT"}) {
    f.topic=bad;
    unchanged(f,Result::INVALID);
  }
  f.topic="air";
  f.username="\xe5\xae\xb6";
  f.password=" \xf0\x9f\x8c\xa1 +&=%";
  assert(apply(defaults,f,out)==Result::OK && out.password==f.password && out.port==1);
  for(auto field:{&Form::username,&Form::password}) {
    for(auto bad:{"\r","\t","\x7f","\x80","\xc0\x80","\xc2\x90","\xc2","\xf0\x9f\x8c",
                  "\xed\xa0\x80","\xe0\x80\x80","\xf0\x80\x80\x80","\xff","\xf4\x90\x80\x80",
                  "\xef\xbf\xbf","\xe2\x22\x80"}) {
      Form x=f;
      x.*field=bad;
      unchanged(x,Result::INVALID);
    }
    Form x=f;
    x.*field=std::string("user\0name",9);
    unchanged(x,Result::INVALID);
  }
  puts("PASS MQTT configuration: UTF-8, bounds, DNS, IPv4, topic, port, defaults, retained/cleared credentials and endpoint isolation");
}

void storage() {
  Config c{true,false,1883,"broker","guest","test",""},out;
  assert(unpack(pack(Config{}),out) && !out.enabled);
  const Stored saved=pack(c);
  assert(unpack(saved,out) && out.host==c.host && out.password==c.password && out.enabled && !out.tls);
  auto reject=[&](const Stored &x){
    assert(!unpack(x,out));
    auto current=pack(out);
    assert(!std::memcmp(&saved,&current,sizeof current));
  };
  reject(Stored{});
  for(size_t i=0;i<sizeof(Stored)*8;++i) {
    auto s=saved;
    reinterpret_cast<unsigned char*>(&s)[i/8]^=1U<<(i%8);
    reject(s);
  }
  for(int k=0;k<8;++k) {
    auto s=saved;
    if(k==0)++s.version;
    if(k==1)s.tls=3;
    if(k==2)s.enabled=2;
    if(k==3)s.port=0;
    if(k==4)s.host[1]='/';
    if(k==5)std::memset(s.password,'x',sizeof s.password);
    if(k==6)s.password[95]='a';
    if(k==7)s.topic[0]='#';
    s.crc=detail::crc(s);
    reject(s);
  }
  c.topic=std::string(64,'x');
  reject(pack(c));
  puts("PASS MQTT storage: version, CRC, every single-bit error, byte flags, terminators and malformed fields");
}

void commands() {
  Command out;
  auto check=[&](const std::string &key,const std::string &value,int expected,int service=-1) {
    assert(parse_command(key,value,out));
    assert(out.key==(service==-1?key:"service") && out.service==service && out.value==expected);
  };
  auto reject=[&](const std::string &k,const std::string &v){
    auto prev=out;
    assert(!parse_command(k,v,out));
    assert(prev.key==out.key && prev.value==out.value && prev.service==out.service);
  };
  for(auto key:{"power","vertical","horizontal"}) {
    check(key,"ON",1); check(key,"OFF",0); check(key,"1",1); check(key,"0",0);
    for(auto bad:{"on","true"," ON","NO","2","01","OFF\n",""})reject(key,bad);
  }
  check("mode","auto",int(Mode::AUTO));check("mode","cool",int(Mode::COOL));
  check("mode","dry",int(Mode::DRY));check("mode","heat",int(Mode::HEAT));
  check("mode","fan_only",int(Mode::FAN));check("mode","off",int(Mode::OFF));
  reject("mode","fan");reject("mode","COOL");reject("mode","0");
  for(int t=16;t<=30;++t)check("target",std::to_string(t),t);
  for(int f=0;f<=4;++f)check("fan",std::to_string(f),f);
  for(auto bad:{"15","31","24.5","24\n","-1","016","","1e1","99999999999"})reject("target",bad);
  reject("fan","5");reject("fan","0 ");reject("fan","-1");reject("fan","00");
  for(int i=0;i<128;++i) {
    check("service/"+std::to_string(i),"0",0,i);
    check("service/"+std::to_string(i),"65534",65534,i);
  }
  for(auto bad:{"","service","service/","service/128","service/-1","service//1","service/01","service/+",
                "service/1/a","set/fan","/power","POWER","power/","power ","+","#","status","reset"})
    reject(bad,"1");
  for(auto bad:{"65535","99999999","-1","00","1.5"," 1"})reject("service/0",bad);
  reject("power",std::string("ON\0",3));
  reject(std::string("fan\0",4),"0");
  puts("PASS MQTT commands: AC modes, fan, power, temperature, swing, all service IDs, malformed suffix and payload rejection");
}
int main() { configuration();storage();commands(); }
