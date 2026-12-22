#include "frame.h"
#include <cstdio>
#include <cstdlib>

int main(int argc, char **argv) {
  Header header;
  uint8_t bytes[96000];
  if (argc < 2 || fread(&header, sizeof header, 1, stdin)!=1 || !header.valid() ||
      fread(bytes, 1, header.length, stdin)!=header.length ||
      checksum(bytes,header.length)!=header.crc) return 1;
  stamp(bytes,header.gray(),atoi(argv[1]));
  if (argc > 2 && header.gray()) {
    monoReference(bytes);
    header.length=48000;
  }
  fwrite(bytes,1,header.length,stdout);
}
