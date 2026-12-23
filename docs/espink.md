# Installing firmware on the ESPink

Check the [Home Assistant app](../app/DOCS.md) preview first. For a Git checkout or `weather-station-source.zip`, [build the firmware](#build-the-firmware) first. If you already have a local `weather-station.zip` with firmware, start below.

## USB setup

```sh
unzip weather-station.zip
cd weather-station
python3 -m venv .venv
. .venv/bin/activate
python -m pip install 'esptool>=4.8,<5' pyserial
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
python -m esptool --chip esp32s3 --port "$PORT" -b 460800 write_flash 0x0 output/espink-v36.bin
```

## Provision Wi-Fi and the display token

```sh
python tools/provision.py "$PORT" "$HA_IP"
```

Enter your 2.4 GHz Wi-Fi credentials and the app's display token. Press RESET once if prompted. Repeat provisioning when credentials change.

## Monitor the display

```sh
python tools/monitor.py "$PORT" --follow
```

Look for `frame verified` and `panel refresh complete`. Stop with Ctrl+C before using the serial port again.

## Update firmware

**Only for boards already running this project's firmware.** The app-only image at `0x10000` preserves your settings.

```sh
python -m esptool --chip esp32s3 --port "$PORT" -b 460800 write_flash 0x10000 output/espink-v36-app.bin
```

## Restore the original firmware

Use the verified backup from the same board. This replaces Weather Station and its settings.

```sh
python -m esptool --chip esp32s3 --port "$PORT" -b 460800 write_flash 0x0 ../espink-original.bin
```

## Build the firmware

From the repository root, build both `weather-station.zip` and `weather-station-ha.zip`.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install platformio
pio run -d firmware
python tools/merge.py
python tools/package.py
```

Keep the compiled images and `weather-station.zip` local while the [driver licence](../THIRD_PARTY_NOTICES.md#firmware) is unresolved. Continue with [USB setup](#usb-setup) from the `pip install` line.
