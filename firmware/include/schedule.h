#pragma once
#include "frame.h"

// Epoch-based deadlines avoid accumulated boot, network and refresh delays.
inline uint32_t nextSyncAt(uint32_t now, unsigned minutes) {
  uint32_t interval=60*minutes;
  uint32_t scheduled=(now/interval+1)*interval;
  uint32_t hour=(now/3600+1)*3600;
  return scheduled < hour ? scheduled : hour;
}

inline bool needsFull(bool cached, unsigned partials, bool changed,
                      bool linkChanged, uint8_t mode, bool offline=false) {
  // The offline gray snapshot already shows the last timestamp and ×.
  return !cached || partials>=5 || changed || linkChanged || (mode==GRAY4 && !offline);
}

inline uint32_t nextWakeAt(uint32_t shownAt, uint32_t nextSync, uint8_t mode) {
  uint32_t minute=(shownAt/60+1)*60;
  return mode==GRAY4 || nextSync < minute ? nextSync : minute;
}
