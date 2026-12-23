# Local Czech weather station

For **LaskaKit ESPink v3.6, ESP32-S3, GDEY075T7**. The 480 × 800 portrait dashboard is sent as 800 × 480 pixels rotated counterclockwise. Rotation was confirmed on the original display. The firmware and app still require a physical installation test.

![Mixed mode full refresh with sample readings](output/gray4-portrait.png)

Version 1.3.2 removes the daily forecast heading and gives the three rows more space. [Update the HA app](app/DOCS.md#updating-the-local-app-to-132) without changing the firmware or [refresh settings](app/DOCS.md#five-minute-readings). For [display diagnostics](app/DOCS.md#display-diagnostics), enable `debug_display` to see frame requests in the app log and `/health`. For [battery reporting](app/DOCS.md#battery-reporting) use [firmware 1.3.0 or later](#update-an-existing-weather-station).

## First install the Home Assistant app

Follow the [HA OS setup and mode guide](app/DOCS.md). Confirm the browser preview shows live readings and a forecast before modifying the display. Start with `live` for the one-minute clock, then try `mixed` to see whether your panel preserves the preferred grays. If it loses contrast, try `pattern`. Choose `gray4` for a native four-level image with snapshot time.

The [reference project](https://github.com/Samot89/epaper-dashboard-ha) informed the board mapping and deep-sleep approach. Here the app runs Pillow on HA OS, and the ESP32 downloads packed frames from it over local HTTP. Only Home Assistant needs internet access for the recommended Met.no forecast. A firewall rule can deny the display WAN access while allowing DHCP and local TCP access to HA on port 8099.

## USB installation

Use a computer with a USB data cable and Python 3.12. Run the following in the extracted project directory. If you cloned the repository, [build the firmware](#development) before flashing. Only the release ZIP includes the compiled images. Examples use a POSIX shell. On Windows run `.venv\Scripts\python.exe` in place of `.venv/bin/python` and replace `/dev/ttyUSB0` with the actual COM port.

1. Check the [board label](https://www.laskakit.cz/laskakit-espink-esp32-e-paper-pcb-antenna/) and panel. Leave the working DIP switch settings as they are. Close other serial tools and identify the port.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install "esptool>=4.8,<5" pyserial
.venv/bin/python -m serial.tools.list_ports -v
.venv/bin/python -m esptool --chip esp32s3 --port /dev/ttyUSB0 flash_id
```

2. Back up the entire working Živý obraz installation to a new file. The backup may contain Wi-Fi secrets. Keep it private and outside the app directory. Compare its size to the detected flash size and verify it against the board. Do not proceed if identification or backup fails, flash encryption or secure boot is enabled, or the hardware does not match. The image targets an ESP32-S3 with at least 8 MB of flash.

```sh
.venv/bin/python -m esptool --chip esp32s3 --port /dev/ttyUSB0 -b 460800 --after no_reset read_flash 0 ALL ../espink-original.bin
.venv/bin/python -m esptool --chip esp32s3 --port /dev/ttyUSB0 -b 460800 verify_flash 0 ../espink-original.bin
```

3. **This replaces the bootloader, partition table, saved settings and firmware.** Write the included merged image at offset zero. Use this file only for USB installation. If the board cannot enter download mode automatically, hold BOOT, tap RESET and release BOOT. See the [esptool v4 guide](https://docs.espressif.com/projects/esptool/en/release-v4/esp32s3/esptool/basic-commands.html).

```sh
.venv/bin/python -m esptool --chip esp32s3 --port /dev/ttyUSB0 -b 460800 write_flash 0x0 output/espink-v36.bin
```

4. Substitute your HA OS machine's private LAN IPv4 address below. Provide your 2.4 GHz Wi-Fi credentials and the separate display token when prompted. Wait three seconds. If the helper has not printed READY, press RESET once. After READY, leave the board connected and wait up to 15 seconds for SAVED. The helper uses serial at 115200 baud. Settings are saved in the board's NVS and are not written to a local credentials file. Repeat this step after a network or token change. The helper retries if the USB port disconnects before READY and follows a port number change when the USB serial number uniquely identifies the board. If necessary, list ports again and rerun with the current device. Close serial monitors before setup. If SAVED is missing, check for a new dashboard on the panel before retrying. Do not share credentials or arbitrary serial logs. The usual CH9102 USB bridge remains connected.

```sh
.venv/bin/python tools/provision.py /dev/ttyUSB0 192.168.1.50
```

5. Expect a first full refresh after the board connects. USB UART logs at 115200 show HTTP status, mode (0 live, 1 pattern, 2 gray4, 3 mixed), refresh type and battery voltage. Network wakes report both battery and divider millivolts. On a manual reset the setup window is four seconds if configured. Timer wakes skip the setup window.

### Diagnose an unchanged screen after SAVED

SAVED confirms the ESP32 stored the settings. It still needs to connect to Wi-Fi, fetch a valid frame and drive the panel. Keep the port private and enter the display token at the curl prompt. Substitute your HA IP address.

```sh
curl --noproxy '*' -u display -sS --max-time 10 -o /dev/null -w 'HTTP %{http_code}, %{size_download} bytes\n' http://192.168.1.50:8099/frame.bin
```

Expect HTTP 200 and 48020 bytes for live/pattern, 96020 for gray4/mixed. A laptop test does not verify connectivity from the ESP32.

### Update an existing Weather Station

**For an ESPink already flashed with this project's USB image only**, the following update preserves the NVS settings, partition table and bootloader. The application-only image goes at `0x10000`. Never use the full image at that offset. Use your actual serial port in place of `/dev/ttyACM1`.

```sh
export PORT=/dev/ttyACM1
python -m esptool --chip esp32s3 --port "$PORT" -b 460800 write_flash 0x10000 output/espink-v36-app.bin && python tools/monitor.py "$PORT"
```

The monitor reads only WS diagnostic lines and retries through a reset. If the port vanishes in deep sleep, tap RESET and check the port again. The diagnostic firmware reports over both USB CDC and UART. With no valid cache it also tries to display a failure code on the panel and retries after five minutes. With cached content the normal × marker remains in use.

`HTTP 200 bytes=96020` gives the advertised size. Look for `Payload 96000/96000` and `frame verified mode=gray4 sensor_minutes=15` to confirm the board received and verified a full grayscale snapshot. A partial transfer now reports the received byte count and reason. The board retries a short or corrupt transfer once on a fresh connection while Wi-Fi remains connected. A repeated failure with an already marked offline gray snapshot leaves it on the panel without another full refresh. A manual reset clears the in-memory cache index and forces a new download.

In `gray4`, **STAV K** is the last snapshot time. To keep the clock current between Wi-Fi sessions, try `mixed` for grayscale or `live` for black and white. See the [app guide](app/DOCS.md) for mode selection and the optional app update. The red LED is connected to the charge controller on the [ESPink v3.6 schematic](https://github.com/LaskaKit/ESPink/blob/main/HW/ESPink_v3_6.pdf).

| Message | What to check |
|---|---|
| Wi-Fi status or reason | Association, Wi-Fi credentials, 2.4 GHz coverage, DHCP |
| HTTP negative code | Direct connection to the app IP and port from the display network |
| HTTP 401 | Display token |
| HTTP 503 | App is waiting for HA data. Check /health and HA entity IDs. |
| Header, Length, Payload or CRC | Direct frame download and app/firmware version match |
| Frame verified, panel no response | Board version, power, cable, BUSY and CS pins |
| Frame verified, panel refresh complete | The driver observed BUSY activity. Visually check the display. |

### Restore the original firmware

Only on the same board, use the complete verified backup. This replaces the weather station firmware and settings.

```sh
.venv/bin/python -m esptool --chip esp32s3 --port /dev/ttyUSB0 -b 460800 write_flash 0 ../espink-original.bin
```

## Panel and battery trial

- Verify Czech labels, the top of the clock, the 24-hour time, four readings and seven forecast slots. The server and device use Prague daylight saving rules.
- In live mode observe seven consecutive minute changes. Only the changing digits should visibly move between full refreshes. The [manufacturer](https://www.good-display.com/product/396.html) recommends a full refresh after five partial operations. This means a visible flash about every six minutes, and possibly sooner on changed weather data or connection status.
- Try mixed mode. Compare the gray low temperatures, clouds and separators after the first and fifth minute. The [driver lists mixed-mode limitations](https://github.com/ZinggJM/GxEPD2_4G/blob/master/examples/GxEPD2_4G_MixedExample/GxEPD2_4G_MixedExample_display_selection.h#L594-L596). Inspect the digits after a sensor change. The physical result remains unverified.
- Use `python tools/monitor.py "$PORT" --follow` across timer wakes on the same USB port. Avoid RESET during the trial. A normal tick reports `partial reason=clock`, a changed reading can report `partial reason=clock+sensors`, and a periodic full refresh reports `partial-limit` or `deadline`. A changed forecast or other content reports `base-changed`. Check for `partial_sensor_updates=1` and the selected interval after a verified frame.
- Interrupt the app for one network check. Confirm the × marker on the cached dashboard and recovery after restarting the app. A cold boot clears the cache index and may show a diagnostic screen if the download fails.
- Run on battery for 24 hours with USB disconnected. Record voltage at the beginning and end under the same conditions, visible ghosting, clock drift and refresh behavior. The simulated schedule has 96 Wi-Fi sessions per ordinary day with default settings and no failures. Actual battery life requires measurement.

## Development

The standalone renderer needs Pillow. The tests use loopback HTTP and optionally g++ for native checks of the firmware logic. Test snapshots contain illustrative values only.

```sh
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python render.py
.venv/bin/python render.py app/renderer/sample.json --out my-images
.venv/bin/python -m unittest -v
```

Install `tzdata` on systems without a zone database. The sample JSON uses an ISO timestamp, two objects with Celsius temperatures and relative humidity, and hourly and daily Home Assistant forecast arrays. Optional `precipitation` values in both arrays are numeric millimetres. The app converts inches to mm before caching. Missing sensor values become dashes. Static output still includes both palettes and all three orientations.

To rebuild the firmware, run these from the project root. Regenerate the glyphs after font or clock layout changes. The PlatformIO core directory defaults to `~/.platformio` and can be overridden with `PLATFORMIO_CORE_DIR`.

```sh
.venv/bin/python -m pip install platformio
.venv/bin/python tools/digits.py
.venv/bin/pio run -d firmware
.venv/bin/python tools/merge.py
.venv/bin/python tools/package.py
```

Packaging creates `weather-station-ha.zip` and `weather-station.zip`. Run `.venv/bin/python tools/dump_icons.py` to recreate the optional icon sheets and individual PNGs under `output/icons/`.

The display driver is [GxEPD2_4G 1.0.9](https://github.com/ZinggJM/GxEPD2_4G/tree/de006169dba1d905f618d70423f0e1a9215b20c7). [Manrope](https://github.com/google/fonts/tree/main/ofl/manrope) and its derived digit assets use the [SIL Open Font License](app/renderer/fonts/OFL.txt). The firmware uses CS 10, DC 48, active-low BUSY 38, RESET 45, SCK 12, MOSI 11 and active-high panel power 47.

### Local interface

All GET requests use either HTTP Basic with username `display` or a Bearer token. The HA Supervisor token stays inside the app. Home Assistant calls use [weather.get_forecasts](https://www.home-assistant.io/integrations/weather/) and the Supervisor REST proxy.

| Path | Response |
|---|---|
| `/health` | JSON readiness, missing and stale fields, mode, sensor interval, refresh settings and battery diagnostics |
| `/preview.png` | Portrait view with clock |
| `/display.png` | Native CCW preview with clock |
| `/frame.bin` | Clock-free native base image and UTC timestamp for the device |

The little-endian header `<4sBBHIII` holds WST1 magic, mode, polling minutes, reserved zero, Unix seconds, payload length and payload CRC32. Rows use high bits first. Monochrome uses 48,000 bytes and grayscale uses 96,000 bytes. Zero means black. The ESP32 stamps its own glyphs in the 128 × 416 rectangle at (16, 32). Changed base images rotate through 20 flash slots. The previous time, slot and counters live in RTC memory between sleeps. The CCW clock image is rebuilt into controller memory on each wake.

Firmware 1.3.0 samples GPIO 9 sixteen times before enabling Wi-Fi or the display, applies the [LaskaKit divider factor](https://github.com/LaskaKit/ESPink/blob/main/README.md) of 1.769388 to the median and sends `X-WS-Battery-MV` with `X-WS-Battery-ID` on authenticated frame requests. Readings outside 2500–4500 mV are omitted. Each network wake has a random 16-digit hexadecimal ID shared by its retries. The app ignores these headers when both reporting and diagnostics are disabled.

When enabled, a separate worker stores the last sample and alert state in `/data/battery.json`. It sends retained discovery to `homeassistant/device/weather_station_espink/config` at startup, after MQTT errors and every six hours. Fresh measurements go to `weather_station/espink/battery` without retention. Failed HA service calls are retried in the background. No additional ESPink connection or screen refresh is required.

Firmware 1.2.0 and later sends `X-WS-Refresh: 1` on `/frame.bin`. For minute-clock modes the app replies with `X-WS-Partial-Sensors` (0 or 1) and `X-WS-Full-Minutes` (2–30). Missing or invalid settings select the original clock-only partial updates and a six-minute interval. Legacy clients receive the original frame. With the new settings enabled, PNG previews show the sensor rendering used by the new firmware.

The firmware compares incoming pixels with the verified previous flash slot. Only changes confined to the two monochrome sensor windows can use the differential path. It saves 6,912 bytes of old sensor pixels, loads the previous clock and readings into both controller planes, then writes the new clock and readings to one plane before a single refresh. A change elsewhere forces a full refresh.
