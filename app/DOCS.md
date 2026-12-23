# Installing the Home Assistant app

## Install on Home Assistant OS

Download [weather-station-ha.zip](https://github.com/semik/weather-station/releases/latest/download/weather-station-ha.zip) or [build it from Git](#build-the-app-zip-from-git). Copy it to HA using your host's LAN address.

```sh
scp weather-station-ha.zip root@192.168.1.10:local_apps/
```

**HA terminal**

```sh
cd ~/local_apps
unzip -o weather-station-ha.zip
ha store reload
ha apps install local_weather_station
```

## Configure Weather Station

Generate a separate display token on your computer.

```sh
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
```

In **Settings → Apps → Weather Station → Configuration**, replace the token and five example entity IDs. Find the IDs in **Developer tools → States**. Choose a weather entity with hourly and daily forecasts, such as [Met.no](https://www.home-assistant.io/integrations/met/).

```yaml
indoor_temperature: sensor.indoor_temperature
indoor_humidity: sensor.indoor_humidity
outdoor_temperature: sensor.outdoor_temperature
outdoor_humidity: sensor.outdoor_humidity
weather: weather.forecast_home
display_token: "<generated token>"
mode: mixed
sensor_minutes: 5
forecast_minutes: 60
partial_sensor_updates: true
full_refresh_minutes: 20
battery_reporting: false
battery_low_percent: 20
battery_recovery_percent: 30
mqtt_discovery_prefix: homeassistant
debug_display: false
```

Save and start the app. Open `http://192.168.1.10:8099/preview.png` and sign in as **display** with the generated token. Keep port 8099 on your trusted LAN. HTTP sends the token in clear text.

## Display settings

| Mode | Display | Clock |
|---|---|---|
| `live` (default) | Black and white | Every minute |
| `pattern` | Simulated gray using dots | Every minute |
| `mixed` | Four shades with partial updates | Every minute |
| `gray4` | Four shades, full refresh each sync | Snapshot time marked **STAV K** |

| Option | Default | Effect |
|---|---|---|
| `sensor_minutes` | 15 | Update readings and fetch a frame every 1–60 minutes |
| `forecast_minutes` | 60 | Fetch forecasts every 15–360 minutes |
| `partial_sensor_updates` | false | Update readings in black and white alongside the clock |
| `full_refresh_minutes` | 6 | Allow 2–30 minutes between scheduled full refreshes |

The last two options apply to minute clocks. The example uses an experimental 20-minute interval. Return to 6 if shadows appear. Restart the app after changes. The ESPink picks them up at its next sync.

## Daily forecasts

The three daily icons use hourly forecasts from 06:00 up to 18:00 Prague time. At least 0.5 mm of daytime precipitation or two rainy hours count as rain. If sunny or partly cloudy spells are also forecast, the icon shows sun, cloud and rain together. Snow and severe weather take priority.

With incomplete hourly data, the app uses the available evidence for rain or sunshine and otherwise keeps Home Assistant's daily icon. Temperatures and precipitation totals cover the entire day, including overnight.

## Optional battery reporting

With a battery connected and firmware 1.3.0 or later, enable MQTT discovery in HA and set `battery_reporting: true`. Match `mqtt_discovery_prefix` to your MQTT integration.

| Default entity | Reading |
|---|---|
| `sensor.espink_battery_voltage` | Voltage in V |
| `sensor.espink_battery` | Estimated charge in % |
| `binary_sensor.espink_battery_low` | Low-battery alert |

By default, two consecutive readings at or below 20% trigger a persistent notification. It clears at 30%. USB power alone can produce a misleading voltage.

## Diagnostics

Set `debug_display: true`, restart and open **Weather Station → Log**. Expect one request per sensor interval. Check `http://192.168.1.10:8099/health` for current settings and battery readings.

| Symptom | Check |
|---|---|
| `last_frame: null` | Wait for the first authenticated frame request after restart. |
| HTTP 401 | Check the display token. |
| HTTP 503 or **!** | Check entity IDs and the `missing` and `stale` lists in health. |
| **×** | The ESPink is showing cached data. Check Wi-Fi and port 8099. |

## Update an installed app

Copy the new ZIP as above, then update with a backup in the HA terminal.

```sh
cd ~/local_apps
unzip -o weather-station-ha.zip
ha store reload
ha apps update local_weather_station --backup
```

## Build the app ZIP from Git

```sh
git clone https://github.com/semik/weather-station.git
cd weather-station
python3 tools/package.py --source-only
```

MET Norway provides [Met.no forecast data](https://api.met.no/doc/TermsOfService).
