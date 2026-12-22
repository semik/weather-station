#pragma once
#include "frame.h"

// Native CCW coordinates for the two portrait sensor boxes in frames.py.
// The divider between the columns stays outside both windows.
constexpr unsigned SENSOR_X=264, SENSOR_WIDTH=128, SENSOR_HEIGHT=216;
constexpr unsigned SENSOR_Y[]={16,248};
constexpr unsigned SENSOR_BYTES=SENSOR_WIDTH/8;

// Only retain the old sensor bits. The new image can occupy the same 96 KB
// buffer throughout download, caching, mono conversion and panel writes.
struct SensorDelta {
  uint8_t previous[2][SENSOR_HEIGHT][SENSOR_BYTES];

  bool capture(const uint8_t *oldFrame, const uint8_t *newFrame, bool gray) {
    const unsigned stride=gray ? 200 : 100;
    const unsigned offset=SENSOR_X/8*(gray ? 2 : 1);
    const unsigned length=SENSOR_BYTES*(gray ? 2 : 1);
    unsigned checked=0;
    for (unsigned box=0; box<2; ++box) {
      for (unsigned row=0; row<SENSOR_HEIGHT; ++row) {
        unsigned pos=(SENSOR_Y[box]+row)*stride+offset;
        // Compare all intervening bytes, including the other columns on each row.
        if (memcmp(oldFrame+checked,newFrame+checked,pos-checked)) return false;
        checked=pos+length;
        uint8_t *prior=previous[box][row];
        if (!gray) {
          memcpy(prior,oldFrame+pos,length);
          continue;
        }
        for (unsigned i=0; i<SENSOR_BYTES; ++i) {
          uint8_t bits=0;
          for (unsigned j=0; j<8; ++j) {
            unsigned index=pos+2*i+j/4;
            unsigned shift=6-2*(j%4);
            unsigned a=(oldFrame[index]>>shift)&3, b=(newFrame[index]>>shift)&3;
            if ((a!=0 && a!=3) || (b!=0 && b!=3)) return false;
            bits=(bits<<1)|(a&1);
          }
          prior[i]=bits;
        }
      }
    }
    return !memcmp(oldFrame+checked,newFrame+checked,480*stride-checked);
  }

  // Swap twice to produce first the old controller reference, then the new
  // mono image. Every other pixel stays identical between the two planes.
  void swapReadings(uint8_t *mono) {
    for (unsigned box=0; box<2; ++box) {
      for (unsigned row=0; row<SENSOR_HEIGHT; ++row) {
        uint8_t *dst=mono+(SENSOR_Y[box]+row)*100+SENSOR_X/8;
        uint8_t *src=previous[box][row];
        for (unsigned i=0; i<SENSOR_BYTES; ++i) {
          uint8_t tmp=dst[i];
          dst[i]=src[i];
          src[i]=tmp;
        }
      }
    }
  }
};

inline void prepareMono(uint8_t *frame, unsigned clock, SensorDelta *sensors) {
  if (sensors) sensors->swapReadings(frame);
  stamp(frame,false,clock);
}
