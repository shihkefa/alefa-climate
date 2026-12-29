#pragma once
#include <cstdint>
#include <cstring>
#include <cstddef>
namespace esphome::pairing_portal {
// Single uncompressed IN question. Reply only to A/AAAA; never proxy upstream.
inline size_t ap_dns(uint8_t *b, size_t n, size_t cap) {
  if (n < 17 || n > cap || (b[2] & 0xfa) || b[4] || b[5]!=1) return 0;
  size_t i=12;
  while(i<n && b[i]) {
    if(b[i]>63 || i+1+b[i]>=n) return 0;
    i+=1+b[i];
  }
  if(i>266 || i+5>n || b[i+1] || b[i+3] || b[i+4]!=1) return 0;
  const auto type=b[i+2];
  if(type!=1 && type!=28) return 0;
  i+=5;
  static constexpr uint8_t ans[]={0xc0,12,0,1,0,1,0,0,0,0,0,4,192,168,4,1};
  if(i+sizeof(ans)>cap) return 0;
  b[2]=0x84|(b[2]&1); b[3]=0;
  memset(b+6,0,6);
  if(type==28) return i;
  b[7]=1; memcpy(b+i,ans,sizeof(ans));return i+sizeof(ans);
}
}
