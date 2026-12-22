#pragma once
#include <algorithm>
#include <stdint.h>

// ESPink v3.6 divider. Average the two middle readings before rounding to mV.
inline unsigned batteryMillivolts(uint32_t (&samples)[16]) {
  std::sort(samples,samples+16);
  return unsigned((samples[7]+samples[8])*0.5*1.769388+0.5);
}
