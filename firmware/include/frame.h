#pragma once
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include "digits.h"

enum Mode : uint8_t { LIVE, PATTERN, GRAY4, MIXED };
struct Header {
  char magic[4];
  uint8_t mode, minutes;
  uint16_t reserved;
  uint32_t epoch, length, crc;
  bool gray() const { return mode == GRAY4 || mode == MIXED; }
  bool valid() const {
    return !memcmp(magic, "WST1", 4) && mode <= MIXED && !reserved &&
           minutes >= 1 && minutes <= 60 && epoch >= 1735689600 && epoch < 2147483647 &&
           length == (gray() ? 96000U : 48000U);
  }
};
static_assert(sizeof(Header) == 20, "Frame protocol requires little-endian 20-byte header");

inline uint32_t checksum(const uint8_t *p, size_t count) {
  uint32_t crc = 0xffffffffU;
  while (count--) {
    crc ^= *p++;
    for (int i=0; i<8; ++i) crc = (crc >> 1) ^ ((crc & 1) ? 0xedb88320U : 0U);
  }
  return ~crc;
}

// Rows are in native CCW order. Each row has 128 clock pixels.
inline void stamp(uint8_t *frame, bool gray, unsigned hhmm) {
  const unsigned digits[] = {hhmm/1000, hhmm/100%10, hhmm/10%10, hhmm%10, 10};
  const int rows[] = {349, 258, 132, 41, 222};
  for (int cell=0; cell<5; ++cell) {
    auto src = glyphs + digits[cell]*91*16;
    for (int y=rows[cell]; y<rows[cell]+(cell==4 ? 36 : 91); ++y) {
      auto dst = frame + (100*y+2)*(gray ? 2 : 1);
      if (gray) {
        for (int i=0; i<32; ++i) {
          uint8_t bits = src[i/2] >> (i%2 ? 0 : 4);
          dst[i] = ((bits&8)?192:0) | ((bits&4)?48:0) |
                   ((bits&2)?12:0) | ((bits&1)?3:0);
        }
      } else memcpy(dst, src, 16);
      src += 16;
    }
  }
}

// For a mixed-mode differential trial both controller planes need identical
// pixels outside the clock. Compact in place to the high bit of each level.
inline void monoReference(uint8_t *frame) {
  for (int i=0; i<48000; ++i) {
    uint8_t packed=0;
    for (int bit=0; bit<8; ++bit)
      packed = (packed<<1) | ((frame[i*2+bit/4] >> (7-2*(bit%4)))&1);
    frame[i]=packed;
  }
}
