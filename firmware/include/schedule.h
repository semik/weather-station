#pragma once
#include "frame.h"

// Epoch-based deadlines avoid accumulated boot, network and refresh delays.
inline uint32_t nextSyncAt(uint32_t now, unsigned minutes) {
  uint32_t interval=60*minutes;
  uint32_t scheduled=(now/interval+1)*interval;
  uint32_t hour=(now/3600+1)*3600;
  return scheduled < hour ? scheduled : hour;
}

struct RefreshPolicy {
  bool sensors;
  uint8_t minutes;
};

constexpr RefreshPolicy LEGACY_REFRESH={false,6};

inline RefreshPolicy parsePolicy(const char *sensors, const char *minutes) {
  if (strcmp(sensors,"1") && strcmp(sensors,"0")) return LEGACY_REFRESH;
  unsigned n=0;
  for (const char *p=minutes; *p; ++p) {
    if (*p<'0' || *p>'9') return LEGACY_REFRESH;
    n=n*10+(*p-'0');
    if (n>30) return LEGACY_REFRESH;
  }
  if (n<2) return LEGACY_REFRESH;
  return {sensors[0]=='1',uint8_t(n)};
}

struct RefreshHistory {
  uint32_t lastFullMinute;
  unsigned partials;

  const char *fullReason(uint32_t now, RefreshPolicy policy, uint8_t mode,
                         bool cached, bool baseChanged, bool linkChanged, bool offline) const {
    if (!cached) return "no-cache";
    if (linkChanged) return "link";
    if (baseChanged) return "base-changed";
    // An offline gray snapshot already shows its last timestamp and ×.
    if (mode==GRAY4) return offline ? nullptr : "snapshot";
    // Count updates as well as elapsed minutes in case of time corrections.
    if (partials+1>=policy.minutes) return "partial-limit";
    if (now/60-lastFullMinute>=policy.minutes) return "deadline";
    return nullptr;
  }

  void record(uint32_t now, bool full) {
    if (full) {
      lastFullMinute=now/60;
      partials=0;
    } else ++partials;
  }
};

inline uint32_t nextWakeAt(uint32_t shownAt, uint32_t nextSync, uint8_t mode) {
  uint32_t minute=(shownAt/60+1)*60;
  return mode==GRAY4 || nextSync < minute ? nextSync : minute;
}
