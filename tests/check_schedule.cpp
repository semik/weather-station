#include <initializer_list>
#include "schedule.h"
#include <cassert>
int main() {
  for (auto mode : {LIVE, PATTERN, GRAY4, MIXED}) {
    unsigned syncs=0, refreshes=0, partials=0, next=0;
    for (unsigned now=0; now<86400; ) {
      if (now>=next) {
        ++syncs;
        next=nextSyncAt(now,15);
      }
      bool full=needsFull(now>0,partials,false,false,mode);
      partials=full ? 0 : partials+1;
      assert(partials<=5);
      ++refreshes;
      unsigned wake=nextWakeAt(now,next,mode);
      assert(wake>now);
      now=wake;
    }
    assert(syncs==96);
    assert(refreshes==(mode==GRAY4 ? 96 : 1440));
  }
  assert(nextSyncAt(3540,17)==3600);
  assert(nextSyncAt(86399,60)==86400);
  assert(needsFull(true,0,false,true,LIVE));
  assert(needsFull(true,0,true,false,MIXED));
  assert(!needsFull(true,4,false,false,MIXED));
  assert(needsFull(true,0,false,true,GRAY4,true));
  assert(!needsFull(true,0,false,false,GRAY4,true));
  assert(needsFull(true,0,false,true,GRAY4,false));
  assert(nextWakeAt(120,900,GRAY4)==900);
  assert(nextWakeAt(120,900,MIXED)==180);
}
