#include "battery.h"
#include <cassert>

int main() {
  uint32_t samples[16]={2300,2100,2000,2400,2200,2100,2100,2550,
                        2000,2200,2050,2000,2200,1900,1900,2120};
  // Middle values are both 2100 mV, before applying the divider ratio.
  assert(batteryMillivolts(samples)==3716);
  uint32_t split[16]={};
  for (int i=0; i<16; ++i) split[i]=i%2 ? 2300 : 2100;
  assert(batteryMillivolts(split)==3893);
  split[0]=0;
  split[15]=3100;
  assert(batteryMillivolts(split)==3893);
  uint32_t disconnected[16]={};
  assert(batteryMillivolts(disconnected)==0);
}
