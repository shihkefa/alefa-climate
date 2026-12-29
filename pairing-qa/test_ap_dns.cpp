#include "../universal_c6_components/pairing_portal/ap_dns.h"
#include <cassert>
using esphome::pairing_portal::ap_dns;
int main(){
 uint8_t b[512]={0x12,0x34,1,0,0,1,0,0,0,0,0,1,3,'w','w','w',2,'c','n',0,0,1,0,1};
 for(int i=0;i<24;i++)assert(!ap_dns(b,i,512));
 assert(!ap_dns(b,24,39));
 b[12]=192;assert(!ap_dns(b,24,512));b[12]=3;
 b[21]=15;assert(!ap_dns(b,24,512));
 b[21]=28;assert(ap_dns(b,24,512)==24 && !b[7]);
 b[2]=1;b[21]=1;b[11]=1;
 assert(ap_dns(b,35,512)==40 && b[7]==1 && !b[11]);
 assert(b[0]==18 && b[1]==52 && b[36]==192 && b[37]==168 && b[38]==4 && b[39]==1);
 assert(!ap_dns(b,40,512));
}
