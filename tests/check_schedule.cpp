#include <initializer_list>
#include "schedule.h"
#include <cassert>

static void simulate(Mode mode, unsigned minutes, RefreshPolicy policy, bool changeSensors) {
  RefreshHistory history={};
  unsigned next=0, syncs=0, fullCount=0, refreshes=0;
  for (uint32_t now=0; now<86400; ) {
    bool synced=now>=next;
    if (synced) {
      ++syncs;
      next=nextSyncAt(now,minutes);
    }
    bool baseChanged=changeSensors && synced && !policy.sensors;
    bool full=history.fullReason(now,policy,mode,now>0,baseChanged,false,false);
    if (full) ++fullCount;
    history.record(now,full);
    assert(history.partials<policy.minutes);
    ++refreshes;
    unsigned wake=nextWakeAt(now,next,mode);
    assert(wake>now);
    now=wake;
  }
  assert(syncs==1440/minutes);
  assert(refreshes==(mode==GRAY4 ? syncs : 1440));
  bool everySync=mode==GRAY4 || (changeSensors && !policy.sensors);
  assert(fullCount==(everySync ? syncs : 1440/policy.minutes));
}

int main() {
  for (auto mode : {LIVE, PATTERN, GRAY4, MIXED})
    simulate(mode,15,LEGACY_REFRESH,false);
  for (uint8_t minutes : {2,6,10,20,30})
    simulate(MIXED,5,{true,minutes},true);
  simulate(MIXED,5,LEGACY_REFRESH,true);
  assert(nextSyncAt(3540,17)==3600);
  assert(nextSyncAt(86399,60)==86400);
  assert(nextWakeAt(120,900,GRAY4)==900);
  assert(nextWakeAt(120,900,MIXED)==180);
  for (auto value : {"","0","1","31","2.5","30x","-5","1234567890"}) {
    auto fallback=parsePolicy("1",value);
    assert(!fallback.sensors && fallback.minutes==6);
  }
  assert(parsePolicy("","20").minutes==6);
  assert(parsePolicy("0","12").minutes==12);
  auto p=parsePolicy("1","20");
  assert(p.sensors && p.minutes==20);
  RefreshHistory h={};
  assert(h.fullReason(0,p,MIXED,false,false,false,false));
  h.record(0,true);
  assert(!h.fullReason(60,p,MIXED,true,false,false,false));
  assert(h.fullReason(60,p,MIXED,true,true,false,false)); // forecast
  assert(h.fullReason(60,p,MIXED,true,false,true,true));  // offline
  assert(h.fullReason(60,p,MIXED,true,false,true,false)); // recovered
  assert(h.fullReason(60,p,GRAY4,true,false,true,true));
  assert(!h.fullReason(3600,p,GRAY4,true,false,false,true));
  assert(h.fullReason(60,p,GRAY4,true,false,false,false));
  // Deadline still works after skipped wakes. An early full starts a new interval.
  assert(h.fullReason(1200,p,MIXED,true,false,false,false));
  h.record(1200,true);
  assert(!h.fullReason(1260,p,MIXED,true,false,false,false));
  assert(h.fullReason(1140,p,MIXED,true,false,false,false));
  for (int i=0; i<19; ++i) h.record(1260,false);
  assert(h.fullReason(1320,p,MIXED,true,false,false,false));
  assert(h.fullReason(1320,LEGACY_REFRESH,MIXED,true,false,false,false));
}
