#include "receive.h"
#include <cassert>
#include <cstring>

struct FakeClient {
  uint32_t tick=0, next=0, gap=0;
  size_t bytes=96000, pos=0;
  bool open=true;
  int available() { return tick>=next && pos<bytes ? 400 : 0; }
  bool connected() { return open; }
  int read(uint8_t *dst, size_t count) {
    assert(available() && count<=400);
    if (count>bytes-pos) count=bytes-pos;
    for (size_t i=0; i<count; ++i) dst[i]=uint8_t(pos++);
    next=tick+gap;
    return int(count);
  }
  ReadResult run(uint8_t *out) {
    return readFrameBytes(*this,out,96000,[this](){ return tick; },
                          [this](unsigned ms){ tick+=ms; });
  }
};

int main() {
  uint8_t out[96000];
  FakeClient slow;
  slow.gap=60;
  auto result=slow.run(out);
  assert(!result.error && result.elapsed>10000 && result.received==96000);
  for (size_t i=0; i<96000; ++i) assert(out[i]==uint8_t(i));

  FakeClient cut;
  cut.bytes=17239;
  cut.open=false;
  result=cut.run(out);
  assert(!strcmp(result.error,"closed") && result.received==cut.bytes);
  FakeClient stalled;
  stalled.bytes=4200;
  result=stalled.run(out);
  assert(!strcmp(result.error,"idle") && result.elapsed==5000 && result.received==4200);
  FakeClient trickle;
  trickle.gap=200;
  result=trickle.run(out);
  assert(!strcmp(result.error,"deadline") && result.elapsed==25000);

  unsigned attempts=0;
  auto retry=[](Failure){ return true; };
  auto failure=fetchFrame([&](){
    ++attempts;
    FakeClient client;
    if (attempts==1) client.bytes=139;
    return client.run(out).error ? Failure{"Payload",1,true} : Failure{nullptr,0};
  },retry);
  assert(!failure.stage && attempts==2);
  attempts=0;
  failure=fetchFrame([&](){ ++attempts; return Failure{"Payload",1,true}; },retry);
  assert(failure.stage && attempts==2);
  attempts=0;
  failure=fetchFrame([&](){ ++attempts; return Failure{"HTTP",401}; },retry);
  assert(failure.detail==401 && attempts==1);
}
