#pragma once
#include <stdint.h>
#include <stddef.h>

struct Failure {
  const char *stage;
  int detail;
  bool retry;
  Failure(const char *where, int code, bool transient=false)
    : stage(where), detail(code), retry(transient) {}
};

template<class Request, class BeforeRetry>
Failure fetchFrame(Request request, BeforeRetry prepare) {
  Failure failed=request();
  if (failed.retry && prepare(failed)) return request();
  return failed;
}

// Keep a slow but progressing frame alive, with a hard limit on radio time.
// Check queued data before connection state, including after a server FIN.
struct ReadResult {
  size_t received;
  uint32_t elapsed;
  const char *error;
};

template<class Client, class Clock, class Pause>
ReadResult readFrameBytes(Client &client, uint8_t *dst, size_t count,
                          Clock now, Pause pause) {
  const uint32_t start=now();
  uint32_t last=start;
  size_t received=0;
  while (received<count) {
    const uint32_t t=now();
    if (t-start>=25000) return {received,t-start,"deadline"};
    const int queued=client.available();
    if (queued>0) {
      size_t chunk=count-received;
      if (chunk>1024) chunk=1024;
      if (chunk>size_t(queued)) chunk=queued;
      int got=client.read(dst+received,chunk);
      if (got<0) return {received,t-start,"read error"};
      if (got>0) {
        received+=size_t(got);
        last=now();
        continue;
      }
    } else if (!client.connected()) {
      return {received,t-start,"closed"};
    }
    if (t-last>=5000) return {received,t-start,"idle"};
    pause(2);
  }
  return {received,uint32_t(now()-start),nullptr};
}
