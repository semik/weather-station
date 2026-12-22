// Feed the actual controller reference and replacement planes back to Pillow.
#include "sensors.h"
#include <cstdio>

static bool readPacket(Header &h, uint8_t *frame) {
  return fread(&h,sizeof(h),1,stdin)==1 && h.valid() &&
         fread(frame,1,h.length,stdin)==h.length && checksum(frame,h.length)==h.crc;
}

int main() {
  uint8_t oldFrame[96000], frame[96000];
  Header oldHeader, header;
  SensorDelta delta;
  if (!readPacket(oldHeader,oldFrame) || !readPacket(header,frame)) return 1;
  if (oldHeader.mode!=header.mode || header.mode==GRAY4 ||
      !delta.capture(oldFrame,frame,header.gray())) return 2;
  if (header.gray()) monoReference(frame);
  prepareMono(frame,742,&delta);
  fwrite(frame,1,48000,stdout);
  prepareMono(frame,743,&delta);
  fwrite(frame,1,48000,stdout);
}
