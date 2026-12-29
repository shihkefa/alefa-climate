// D17 local MQTT settings and command translation. No SDK or network calls.
#pragma once
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <string>
#include <string_view>
#include <type_traits>
#include <utility>

namespace esphome::pairing_portal::mqttcfg {
struct Config {
  bool enabled{}, tls{};
  uint16_t port{1883};
  std::string host, username, password, topic;
};
struct Form {
  std::string enabled, tls, host, port, username, password, clear_password, topic;
};
enum class Result { OK, INVALID, PASSWORD_REQUIRED };

// NVS record v1, stored in the ordinary resettable preferences partition.
// Never serialize std::string objects, implicit padding, or previous secrets.
struct Stored {
  uint32_t version;
  uint16_t port;
  uint8_t enabled, tls;
  char host[128], username[64], password[96], topic[64];
  uint32_t crc;
};
static_assert(std::is_trivial_v<Stored> && std::is_standard_layout_v<Stored> &&
              sizeof(Stored)==364 && offsetof(Stored,crc)==360);

namespace detail {
constexpr uint32_t VERSION=0x4d515401;  // MQT, revision 1
inline uint32_t crc(const Stored &s) {
  const auto *bytes=reinterpret_cast<const unsigned char *>(&s);
  uint32_t v=0xffffffffU;
  for(size_t i=0;i<offsetof(Stored,crc);++i) {
    v^=bytes[i];
    for(unsigned bit=0;bit<8;++bit)v=(v>>1)^((v&1)?0xedb88320U:0U);
  }
  return ~v;
}
inline bool flag(const std::string &text) { return text=="0" || text=="1"; }
inline bool decimal(std::string_view s,int low,int high,int &out) {
  if(s.empty() || s.size()>5 || (s.size()>1 && s[0]=='0'))return false;
  int n=0;
  for(char c:s) {
    if(c<'0'||c>'9')return false;
    n=n*10+(c-'0');
  }
  if(n<low || n>high)return false;
  out=n;
  return true;
}
inline bool alnum(char c) {
  return (c>='0' && c<='9') || (c>='A' && c<='Z') || (c>='a' && c<='z');
}
inline bool valid_host(std::string_view s) {
  if(s.empty() || s.size()>=sizeof(Stored::host))return false;
  // Require canonical dotted decimal for numeric addresses. Ambiguous
  // legacy octal and short forms are interpreted differently by resolvers.
  const bool numeric=s.find_first_not_of("0123456789.")==std::string_view::npos;
  unsigned parts=0;
  for(;;) {
    size_t end=s.find('.');
    auto label=s.substr(0,end);
    if(label.empty() || label.size()>63 || label.front()=='-' || label.back()=='-')return false;
    if(numeric) {
      int octet;
      if(!decimal(label,0,255,octet))return false;
    } else {
      for(char c:label)if(!alnum(c) && c!='-')return false;
    }
    ++parts;
    if(end==std::string_view::npos)break;
    s.remove_prefix(end+1);
  }
  return !numeric || parts==4;
}
inline bool valid_topic(std::string_view s) {
  if(s.empty())return true;
  if(s.size()>=sizeof(Stored::topic))return false;
  for(;;) {
    const size_t end=s.find('/');
    const auto level=s.substr(0,end);
    if(level.empty() || level=="." || level=="..")return false;
    for(char c:level)if(!alnum(c) && c!='-' && c!='_' && c!='.')return false;
    if(end==std::string_view::npos)return true;
    s.remove_prefix(end+1);
  }
}
inline bool utf8_text(std::string_view text) {
  for(size_t i=0;i<text.size();) {
    uint32_t cp=static_cast<uint8_t>(text[i++]);
    if(cp<0x20 || cp==0x7f)return false;
    if(cp<0x80)continue;
    if(cp<0xc2 || cp>0xf4)return false;
    const size_t trail=cp<0xe0 ? 1 : cp<0xf0 ? 2 : 3;
    if(text.size()-i<trail)return false;
    cp&=0x7fU>>(trail+1);
    for(size_t n=0;n<trail;++n) {
      uint8_t c=static_cast<uint8_t>(text[i++]);
      if((c&0xc0)!=0x80)return false;
      cp=(cp<<6)|(c&0x3f);
    }
    if(cp<=0x9f || (trail==2 && cp<0x800) || (trail==3 && cp<0x10000) ||
       (cp>=0xd800 && cp<=0xdfff) || cp>0x10ffff ||
       (cp>=0xfdd0 && cp<=0xfdef) || (cp&0xffff)>=0xfffe)return false;
  }
  return true;
}
inline bool valid(const Config &c) {
  return c.port!=0 && (c.host.empty() ? !c.enabled : valid_host(c.host)) &&
      c.username.size()<sizeof(Stored::username) && c.password.size()<sizeof(Stored::password) &&
      (!c.username.empty() || c.password.empty()) && utf8_text(c.username) &&
      utf8_text(c.password) && valid_topic(c.topic);
}
template<size_t N> bool read_field(const char (&src)[N],std::string &dst) {
  size_t n=0;
  while(n<N && src[n]!=0)++n;
  if(n==N)return false;
  for(size_t i=n+1;i<N;++i)if(src[i]!=0)return false;
  dst.assign(src,n);
  return true;
}
}  // namespace detail

inline Result apply(const Config &before,const Form &f,Config &out) {
  int port;
  if(!detail::flag(f.enabled) || !detail::flag(f.tls) || !detail::flag(f.clear_password) ||
     (f.clear_password=="1" && !f.password.empty()) || !detail::decimal(f.port,1,65535,port) ||
     f.host.size()>=sizeof(Stored::host) || f.username.size()>=sizeof(Stored::username) ||
     f.password.size()>=sizeof(Stored::password) || f.topic.size()>=sizeof(Stored::topic))
    return Result::INVALID;
  Config c{f.enabled=="1",f.tls=="1",uint16_t(port),f.host,f.username,f.password,f.topic};
  if(!detail::valid(c))return Result::INVALID;
  if(f.password.empty() && f.clear_password=="0" && !before.password.empty()) {
    // A blank field may keep a secret for the exact same destination only.
    if(c.host!=before.host || c.port!=before.port || c.tls!=before.tls || c.username!=before.username)
      return Result::PASSWORD_REQUIRED;
    c.password=before.password;
    if(!detail::valid(c))return Result::INVALID;
  }
  out=std::move(c);
  return Result::OK;
}

inline std::string base(const Config &c,const std::string &hostname) {
  return (c.topic.empty() ? "alefa" : c.topic)+"/"+hostname;
}
inline Stored pack(const Config &c) {
  Stored s{};
  if(!detail::valid(c))return s;
  s.version=detail::VERSION;
  s.port=c.port;
  s.enabled=c.enabled;
  s.tls=c.tls;
  std::memcpy(s.host,c.host.data(),c.host.size());
  std::memcpy(s.username,c.username.data(),c.username.size());
  std::memcpy(s.password,c.password.data(),c.password.size());
  std::memcpy(s.topic,c.topic.data(),c.topic.size());
  s.crc=detail::crc(s);
  return s;
}
inline bool unpack(const Stored &s,Config &out) {
  if(s.version!=detail::VERSION || s.crc!=detail::crc(s) || s.enabled>1 || s.tls>1)return false;
  Config c;
  c.enabled=s.enabled;
  c.tls=s.tls;
  c.port=s.port;
  if(!detail::read_field(s.host,c.host) || !detail::read_field(s.username,c.username) ||
     !detail::read_field(s.password,c.password) || !detail::read_field(s.topic,c.topic) ||
     !detail::valid(c))return false;
  out=std::move(c);
  return true;
}

struct Command { std::string key; int service{-1}, value{-1}; };
// Accept only the suffix after the exact device root and "/set/".
// ApplianceAuto::portal_control validates device type and live capabilities.
inline bool parse_command(const std::string &suffix,const std::string &payload,Command &out) {
  if(suffix.empty() || suffix.size()>11 || payload.empty() || payload.size()>8)return false;
  Command c;
  c.key=suffix;
  if(suffix=="power" || suffix=="vertical" || suffix=="horizontal") {
    if(payload=="ON" || payload=="1")c.value=1;
    else if(payload=="OFF" || payload=="0")c.value=0;
    else return false;
  } else if(suffix=="mode") {
    // esphome::appliance_auto::Mode, checked by mqtt_settings_check.cpp.
    if(payload=="auto")c.value=1;
    else if(payload=="cool")c.value=3;
    else if(payload=="heat")c.value=4;
    else if(payload=="fan_only")c.value=7;
    else if(payload=="dry")c.value=8;
    else if(payload=="off")c.value=0;
    else return false;
  } else if(suffix=="target") {
    if(!detail::decimal(payload,16,30,c.value))return false;
  } else if(suffix=="fan") {
    if(!detail::decimal(payload,0,4,c.value))return false;
  } else if(suffix.compare(0,8,"service/")==0) {
    if(!detail::decimal(std::string_view(suffix).substr(8),0,127,c.service) ||
       !detail::decimal(payload,0,65534,c.value))return false;
    c.key="service";
  } else return false;
  out=std::move(c);
  return true;
}
}  // namespace esphome::pairing_portal::mqttcfg
