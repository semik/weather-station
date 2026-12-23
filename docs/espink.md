# Installing firmware on the ESPink

Check the [Home Assistant app](https://github.com/semik/weather-station/blob/develop/app/DOCS.md) preview first. Download [weather-station-firmware.zip](https://github.com/semik/weather-station/releases/latest/download/weather-station-firmware.zip) for the ESPink v3.6 and GDEY075T7.

## USB setup

```sh
unzip weather-station-firmware.zip
cd weather-station-firmware
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m serial.tools.list_ports -v
```

Set your serial port and Home Assistant LAN address.

```sh
export PORT=/dev/ttyACM1
export HA_IP=192.168.1.10
python -m esptool --chip esp32s3 --port "$PORT" flash_id
python -m esptool --chip esp32s3 --port "$PORT" get_security_info
```

For an existing Weather Station installation, skip to [Update firmware](#update-firmware).

## Back up the original firmware

Use a new filename and keep the backup private. It may contain Wi-Fi credentials.

```sh
python -m esptool --chip esp32s3 --port "$PORT" -b 460800 --after no_reset read_flash 0 ALL ../espink-original.bin
python -m esptool --chip esp32s3 --port "$PORT" -b 460800 verify_flash 0 ../espink-original.bin
```

## First installation

**This replaces the bootloader, partition table, settings and firmware.** Proceed only with a verified backup, an ESPink v3.6 with at least 8 MB flash, and both Secure Boot and flash encryption disabled.

```sh
python -m esptool --chip esp32s3 --port "$PORT" -b 460800 write_flash 0x0 espink-v36.bin
```

## Provision Wi-Fi and the display token

```sh
python provision.py "$PORT" "$HA_IP"
```

Enter your 2.4 GHz Wi-Fi credentials and the app's display token. Press RESET once if prompted. Repeat provisioning when credentials change.

## Monitor the display

```sh
python monitor.py "$PORT" --follow
```

Look for `frame verified` and `panel refresh complete`. Stop with Ctrl+C before using the serial port again.

## Update firmware

**Only for boards already running this project's firmware.** The app-only image at `0x10000` preserves your settings.

```sh
python -m esptool --chip esp32s3 --port "$PORT" -b 460800 write_flash 0x10000 espink-v36-app.bin
```

## Restore the original firmware

Use the verified backup from the same board. This replaces Weather Station and its settings.

```sh
python -m esptool --chip esp32s3 --port "$PORT" -b 460800 write_flash 0x0 ../espink-original.bin
```

## Build from source

Use a Git checkout or the firmware ZIP's `source/` directory.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install platformio==6.2.0
pio run -d firmware
python tools/merge.py
```

Both images are in `output/`. To relink with a modified Arduino core, copy the contents of `arduino-esp32/` from the source bundle into your build's PlatformIO `packages/framework-arduinoespressif32/` directory, then clean, rebuild and merge.

```sh
pio run -d firmware -t clean
pio run -d firmware
python tools/merge.py
```
