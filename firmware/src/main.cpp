#include <Arduino.h>
#include <HTTPClient.h>
#include <Adafruit_GFX.h>
#include <Preferences.h>
#include <WiFi.h>
#include <esp_partition.h>
#include <driver/gpio.h>
#include <gdey/GxEPD2_750_GDEY075T7.h>
#include "schedule.h"
#include "sensors.h"
#include "receive.h"
#include "battery.h"

// ESPink 3.6. The panel driver already treats BUSY as active low.
constexpr int CS=10, DC=48, RST=45, PANEL_BUSY=38, CLOCK_PIN=12, MOSI_PIN=11;
constexpr gpio_num_t POWER = GPIO_NUM_47;
constexpr int SLOT_BYTES = 24 * 4096;
constexpr uint32_t MAGIC = 0x57454132;
GxEPD2_750_GDEY075T7 panel(CS, DC, RST, PANEL_BUSY);
const esp_partition_t *storage;
// Reserve before the Wi-Fi heap becomes fragmented. The same bytes back the
// local diagnostic screen, so even a failed download can be explained.
static uint8_t pixels[96000];
static SensorDelta sensorDelta;
static uint32_t busyTicks;
static volatile uint8_t disconnectReason;

void report(const char *fmt, ...) {
  char line[160];
  va_list args;
  va_start(args,fmt);
  vsnprintf(line,sizeof(line),fmt,args);
  va_end(args);
  Serial0.printf("WS %s\n",line);
  Serial.printf("WS %s\n",line);
}

void busyTick(const void *) {
  ++busyTicks;
  delay(1);
}

void beginPanel() {
  report("panel power on");
  digitalWrite(POWER,HIGH);
  delay(200);
  SPI.begin(CLOCK_PIN,-1,MOSI_PIN,CS);
  panel.init(0,false,10,false);
  panel.setBusyCallback(busyTick);
}

bool finishPanel(bool full, bool readings=false) {
  busyTicks=0;
  if (full) panel.refresh(false);
  else if (readings) panel.refresh(16,16,SENSOR_X+SENSOR_WIDTH-16,448);
  else panel.refresh(16,32,128,416);
  bool ok=digitalRead(PANEL_BUSY)==HIGH && busyTicks>0;
  report("panel refresh %s busy_ticks=%lu",ok ? "complete" : "no response",busyTicks);
  panel.hibernate();
  panel.end();
  digitalWrite(POWER,LOW);
  return ok;
}

// Portrait, rotated CCW. Draw only when there is no usable cached dashboard.
class StatusScreen : public Adafruit_GFX {
 public:
  StatusScreen(): Adafruit_GFX(480,800) {}
  void drawPixel(int16_t x, int16_t y, uint16_t color) override {
    if (x<0 || x>=480 || y<0 || y>=800) return;
    uint8_t &b=pixels[(479-x)*100+y/8];
    const uint8_t mask=0x80>>(y%8);
    if (color) b|=mask;
    else b&=~mask;
  }
};

RTC_DATA_ATTR uint32_t previousError;

void errorScreen(Failure error) {
  uint32_t id=checksum((const uint8_t*)error.stage,strlen(error.stage)) ^ uint32_t(error.detail);
  if (id==previousError) return;
  StatusScreen screen;
  memset(pixels,255,48000);
  screen.setTextColor(0);
  screen.setTextSize(4);
  screen.setCursor(28,220);
  screen.print("Weather Station");
  screen.fillRect(28,270,424,3,0);
  screen.setTextSize(5);
  screen.setCursor(28,310);
  screen.print(error.stage);
  screen.setCursor(28,370);
  screen.printf("Kod %d",error.detail);
  screen.setTextSize(3);
  screen.setCursor(28,465);
  screen.print("Dalsi pokus za 5 minut");
  beginPanel();
  panel.writeImageForFullRefresh(pixels,0,0,800,480);
  if (finishPanel(true)) previousError=id;
}

struct State {
  uint32_t magic;
  Header base;
  unsigned previous, slot;
  RefreshPolicy policy;
  RefreshHistory history;
  uint32_t nextSync;
  bool offline;
};
RTC_DATA_ATTR State saved;

struct Settings {
  char ssid[33], password[65], url[128], token[97];
};
Settings config = {};

// Accept provisioning only on the local USB serial port following a manual reset.
bool provision(bool cold) {
  Preferences prefs;
  if (!prefs.begin("weather", false)) { report("NVS open failed"); return false; }
  bool ready = prefs.getBytesLength("config")==sizeof(config) &&
               prefs.getBytes("config", &config, sizeof(config))==sizeof(config);
  if (cold) {
    report("config %s",ready ? "loaded" : "missing");
    Serial0.setTimeout(3000);
    Serial.setTimeout(3000);
    uint32_t start = millis();
    while (millis()-start < (ready ? 4000U : 90000U)) {
      if (!Serial0.available() && !Serial.available()) { delay(25); continue; }
      Stream &port=Serial0.available() ? (Stream &)Serial0 : (Stream &)Serial;
      String line = port.readStringUntil('\n');
      if (line != "WEATHER1") continue;
      port.println("READY");
      String ssid=port.readStringUntil('\n'), password=port.readStringUntil('\n');
      String url=port.readStringUntil('\n'), token=port.readStringUntil('\n');
      if (!ssid.length() || ssid.length()>32 || password.length()>64 ||
          !url.startsWith("http://") || !url.endsWith("/frame.bin") ||
          url.length()>=sizeof(config.url) || token.length()<24 || token.length()>96) {
        port.println("INVALID");
        continue;
      }
      Settings next = {};
      ssid.toCharArray(next.ssid,sizeof(next.ssid));
      password.toCharArray(next.password,sizeof(next.password));
      url.toCharArray(next.url,sizeof(next.url));
      token.toCharArray(next.token,sizeof(next.token));
      if (prefs.putBytes("config", &next, sizeof(next))==sizeof(next)) {
        config=next;
        ready=true;
        port.println("SAVED");
        delay(150);
        break;
      }
      port.println("STORE_ERROR");
    }
  }
  prefs.end();
  return ready;
}

// Rotate erase sectors only on a changed weather frame. Clock writes stay in RAM.
bool storeFrame(const Header &h) {
  const unsigned next=(saved.slot+1) % (storage->size/SLOT_BYTES);
  const unsigned offset=next*SLOT_BYTES;
  if (esp_partition_erase_range(storage,offset,SLOT_BYTES)!=ESP_OK ||
      esp_partition_write(storage,offset,pixels,h.length)!=ESP_OK) return false;
  saved.slot=next;
  return true;
}

bool restoreFrame() {
  const auto &h=saved.base;
  return saved.magic==MAGIC && h.valid() && saved.slot<storage->size/SLOT_BYTES &&
         esp_partition_read(storage,saved.slot*SLOT_BYTES,pixels,h.length)==ESP_OK &&
         checksum(pixels,h.length)==h.crc;
}

// restoreFrame already verified the CRC of this slot before the download.
// Compare the previous bytes in flash before rotating to a new slot.
bool sensorsOnly() {
  const void *previous=nullptr;
  spi_flash_mmap_handle_t mapping;
  if (esp_partition_mmap(storage,saved.slot*SLOT_BYTES,saved.base.length,
                         SPI_FLASH_MMAP_DATA,&previous,&mapping)!=ESP_OK) {
    report("cache map failed, using full refresh");
    return false;
  }
  bool ok=sensorDelta.capture(static_cast<const uint8_t *>(previous),pixels,saved.base.gray());
  spi_flash_munmap(mapping);
  return ok;
}

bool receive(WiFiClient &client, uint8_t *out, size_t count, const char *stage) {
  auto result=readFrameBytes(client,out,count,millis,delay);
  report("%s %u/%u bytes in %lu ms %s",stage,unsigned(result.received),
         unsigned(count),(unsigned long)result.elapsed,result.error ? result.error : "ok");
  return !result.error;
}

unsigned measureBattery() {
  constexpr int pin=9;
  analogSetPinAttenuation(pin,ADC_11db);
  uint32_t samples[16];
  for (auto &sample : samples) {
    sample=analogReadMilliVolts(pin);
    delay(2);
  }
  unsigned mv=batteryMillivolts(samples);
  report("battery %u mV (divider ADC %u mV)",mv,unsigned((samples[7]+samples[8])/2));
  return mv;
}

Failure download(Header &h, RefreshPolicy &policy, unsigned battery, const char *sampleId) {
  WiFiClient client;
  HTTPClient http;
  http.setConnectTimeout(5000);
  http.setTimeout(8000);
  http.setReuse(false);
  if (!http.begin(client,config.url)) return {"URL",0};
  const char *keys[]={"X-WS-Partial-Sensors","X-WS-Full-Minutes"};
  http.collectHeaders(keys,2);
  http.addHeader("X-WS-Refresh","1");
  if (battery>=2500 && battery<=4500) {
    http.addHeader("X-WS-Battery-MV",String(battery));
    http.addHeader("X-WS-Battery-ID",sampleId);
  }
  http.addHeader("Authorization",String("Bearer ")+config.token);
  int code=http.GET();
  report("HTTP %d bytes=%d",code,http.getSize());
  Failure failed={nullptr,0};
  if (code!=200) failed={"HTTP",code,code<0};
  else if (!receive(client,(uint8_t*)&h,sizeof(h),"Header")) failed={"Header",1,true};
  else if (!h.valid()) failed={"Header",2};
  else if (http.getSize()!=int(sizeof(h)+h.length)) failed={"Length",http.getSize()};
  else if (!receive(client,pixels,h.length,"Payload")) failed={"Payload",1,true};
  else if (checksum(pixels,h.length)!=h.crc) failed={"CRC",1,true};
  else {
    const char *names[]={"live","pattern","gray4","mixed"};
    policy=h.mode==GRAY4 ? LEGACY_REFRESH :
        parsePolicy(http.header(keys[0]).c_str(),http.header(keys[1]).c_str());
    report("frame verified mode=%s sensor_minutes=%u partial_sensor_updates=%u full_refresh_minutes=%u",
           names[h.mode],h.minutes,policy.sensors,policy.minutes);
  }
  http.end();
  return failed;
}

Failure fetch(Header &h, RefreshPolicy &policy) {
  // Measure with radio and panel off. Clock-only wakes never enter fetch().
  const unsigned battery=measureBattery();
  report("Wi-Fi connecting");
  WiFi.persistent(false);
  WiFi.onEvent([](arduino_event_id_t, arduino_event_info_t info) {
    disconnectReason=info.wifi_sta_disconnected.reason;
  }, ARDUINO_EVENT_WIFI_STA_DISCONNECTED);
  if (!WiFi.mode(WIFI_STA)) return {"Wi-Fi start", -1};
  WiFi.setSleep(false); // Stay awake only for the short transfer, then power down.
  WiFi.begin(config.ssid,config.password);
  uint32_t start=millis();
  while (WiFi.status()!=WL_CONNECTED && millis()-start<20000) delay(50);
  if (WiFi.status()!=WL_CONNECTED) {
    report("Wi-Fi status=%d reason=%u",WiFi.status(),disconnectReason);
    if (disconnectReason) return {"Wi-Fi reason",disconnectReason};
    return {"Wi-Fi status",int(WiFi.status())};
  }
  report("Wi-Fi connected RSSI=%d",WiFi.RSSI());
  // Reuse one ID and reading if the transfer has to restart from byte zero.
  char sampleId[17];
  snprintf(sampleId,sizeof(sampleId),"%08x%08x",unsigned(esp_random()),unsigned(esp_random()));
  return fetchFrame([&]() { return download(h,policy,battery,sampleId); }, [](Failure failed) {
    if (WiFi.status()!=WL_CONNECTED) return false;
    report("retry after %s code=%d",failed.stage,failed.detail);
    delay(250);
    return true;
  });
}

unsigned localClock(time_t now) {
  tm local={};
  localtime_r(&now,&local);
  return local.tm_hour*100+local.tm_min;
}

bool show(unsigned current, bool full, SensorDelta *readings) {
  bool gray=saved.base.gray();
  // Break in the connection: put an X beside the date on cached frames.
  if (saved.offline) {
    for (int y=26; y<48; ++y) {
      for (int x=154; x<176; ++x) {
        if (abs(x-154-(y-26))>2 && abs(x-154-(47-y))>2) continue;
        int n=(y*800+x)*(gray?2:1);
        pixels[n/8] &= ~((gray ? 192 : 128) >> (n%8));
      }
    }
  }
  beginPanel();
  if (full) {
    stamp(pixels,gray,current);
    if (gray) panel.writeImage_4G(pixels,2,0,0,800,480);
    else panel.writeImageForFullRefresh(pixels,0,0,800,480);
  } else {
    // Both planes match outside the clock and the optional sensor windows.
    if (gray) monoReference(pixels);
    prepareMono(pixels,saved.previous,readings);
    panel.writeImageForFullRefresh(pixels,0,0,800,480);
    prepareMono(pixels,current,readings);
    panel.writeImagePart(pixels,16,32,800,480,16,32,128,416);
    if (readings) {
      for (unsigned y : SENSOR_Y)
        panel.writeImagePart(pixels,SENSOR_X,y,800,480,SENSOR_X,y,SENSOR_WIDTH,SENSOR_HEIGHT);
    }
  }
  return finishPanel(full,readings!=nullptr);
}

void sleepFor(uint64_t us) {
  digitalWrite(POWER,LOW);
  gpio_hold_en(POWER);
  gpio_deep_sleep_hold_en();
  report("sleep %u seconds",unsigned(us/1000000ULL));
  Serial0.flush();
  delay(30);
  esp_sleep_enable_timer_wakeup(us);
  esp_deep_sleep_start();
}

void setup() {
  Serial0.begin(115200); // CH9102 USB to UART on ESPink v3.6
  Serial.begin(115200);  // Also allow provisioning over native USB CDC
  gpio_deep_sleep_hold_dis();
  gpio_hold_dis(POWER);
  pinMode(POWER,OUTPUT);
  digitalWrite(POWER,LOW);
  setenv("TZ","CET-1CEST,M3.5.0/2,M10.5.0/3",1);
  tzset();
  const bool cold=esp_sleep_get_wakeup_cause()!=ESP_SLEEP_WAKEUP_TIMER;
  if (cold) { saved=State{}; previousError=0; }
  if (!provision(cold)) {
    report("provision via USB after reset");
    sleepFor(900000000ULL);
  }
  storage=esp_partition_find_first(ESP_PARTITION_TYPE_DATA,ESP_PARTITION_SUBTYPE_ANY,"frames");
  if (!storage || storage->size < 2*SLOT_BYTES) {
    report("frame partition missing");
    errorScreen({"Partition",1});
    sleepFor(300000000ULL);
  }
  bool cached=restoreFrame();
  bool baseChanged=false, readingsChanged=false;
  const bool wasOffline=saved.offline;
  uint32_t now=time(nullptr);
  if (!cached || now<1735689600 || now>=saved.nextSync) {
    Header h={};
    RefreshPolicy policy=LEGACY_REFRESH;
    Failure failure=fetch(h,policy);
    WiFi.disconnect(true,false);
    WiFi.mode(WIFI_OFF);
    if (!failure.stage) {
      previousError=0;
      struct timeval tv={time_t(h.epoch),0};
      settimeofday(&tv,nullptr);
      now=h.epoch;
      bool changed=!cached || h.mode!=saved.base.mode || h.crc!=saved.base.crc;
      readingsChanged=changed && cached && !wasOffline && h.mode==saved.base.mode &&
                      policy.sensors && saved.policy.sensors && sensorsOnly();
      bool stored=!changed || storeFrame(h);
      if (!stored) report("frame cache write failed");
      baseChanged=!stored || (changed && !readingsChanged);
      saved.policy=policy;
      saved.base=h;
      saved.magic=stored ? MAGIC : 0;
      saved.offline=false;
      saved.nextSync=nextSyncAt(now,h.minutes);
    } else {
      report("error %s code=%d",failure.stage,failure.detail);
      if (!cached || !restoreFrame() || now<1735689600) {
        saved.magic=0;
        errorScreen(failure);
        sleepFor(300000000ULL);
      }
      saved.offline=true;
      saved.nextSync=nextSyncAt(time(nullptr),5);
    }
  }
  // Snapshot mode keeps the timestamp of the last successful contact.
  uint32_t shownAt=time(nullptr);
  const char *reason=saved.history.fullReason(shownAt,saved.policy,saved.base.mode,
                    cached,baseChanged,wasOffline!=saved.offline,saved.offline);
  bool full=reason!=nullptr;
  unsigned current=localClock(saved.base.mode==GRAY4 ? saved.base.epoch : shownAt);
  if (full || readingsChanged || current!=saved.previous) {
    report("mode %u, %04u, %s reason=%s prior_partials=%u",
           saved.base.mode,current,full ? "full":"partial",
           full ? reason : (readingsChanged ? "clock+sensors":"clock"),
           saved.history.partials);
    if (!show(current,full,readingsChanged && !full ? &sensorDelta : nullptr)) {
      report("check panel power, pins and BUSY");
      saved.magic=0;
      sleepFor(300000000ULL);
    }
    saved.history.record(shownAt,full);
    saved.previous=current;
  }
  timeval tv;
  gettimeofday(&tv,nullptr);
  uint32_t wake=nextWakeAt(shownAt,saved.nextSync,saved.base.mode);
  int64_t delayUs=(int64_t(wake)-tv.tv_sec)*1000000LL-tv.tv_usec;
  sleepFor(delayUs>100000 ? delayUs : 100000);
}

void loop() {}
