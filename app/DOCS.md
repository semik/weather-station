# Weather Station

This local app renders a Czech portrait dashboard for the ESPink v3.6 and GDEY075T7. The ESP32 connects only to this app. The app reads Home Assistant through the [Supervisor proxy](https://contributors.home-assistant.io/apps/guides/communication/). No long-lived Home Assistant token goes into the firmware.

## Install on Home Assistant OS

1. Under **Settings → Devices & services** check for [Meteorologisk institutt (Met.no)](https://www.home-assistant.io/integrations/met/). Add it for the home location if needed. It provides hourly and daily forecasts without an API key. Home Assistant needs internet access to update these forecasts.
2. In **Developer tools → States**, find the four temperature and relative humidity sensors and the weather entity. The example IDs in the app options are placeholders.
3. Extract the app archive into the HA OS local apps folder. The resulting path should be `local_apps/weather_station/config.yaml`. Older installations and some shares call the parent folder `addons`. If installing from the full project, copy the contents of `app/` into `weather_station/` instead. Include the Dockerfile and both Python subdirectories.
4. In **Settings → Apps → App store**, check for updates or reload the store. Install **Weather Station** from Local apps. The first build downloads Python and dependencies. Supported architectures are amd64 and aarch64.
5. On **Configuration**, replace all five entity IDs. Generate a fresh token on a trusted computer with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Enter it in **display_token**. The app refuses to start with a blank or invalid token. It accepts 24–96 letters, digits, underscores or hyphens.
6. Start the app. Open `http://HA_IP:8099/health` and `http://HA_IP:8099/preview.png` on your LAN, substituting the HA host's private IPv4 address. Sign in as **display** with the display token. A healthy setup has `ready` true and empty `missing` and `stale` lists. Compare the readings with HA before flashing. Use a reserved DHCP address for HA.

Keep port 8099 private. HTTP transmits credentials and images in clear text. Use a trusted LAN, restrict access to the display and your own clients, and do not forward this port. The app has privileged Home Assistant access via Supervisor. Keep the display token distinct from every HA credential.

## Modes

| App setting | Behavior |
|---|---|
| `live` | Default. Black and white with minute clock and differential refresh. |
| `pattern` | Minute clock with a dot pattern approximating grayscale on a monochrome panel. |
| `mixed` | Experimental. Four shades at full refresh, then differential clock updates and optional black-and-white sensor updates. |
| `gray4` | Four shades, updated on each successful network check. **STAV K** labels the snapshot time. |

Save and restart after changing options. The device fetches the new mode at its next network check. No reflashing is needed. The default `sensor_minutes` is 15 and `forecast_minutes` is 60. The display also syncs at the top of each hour. Local time is Europe/Prague.

For example, at 14:17 a healthy `gray4` screen can still show **STAV K 14:15** until 14:30. For a minute clock with grayscale weather, try `mixed`. Setting `gray4` to a one-minute interval requires a network request and a full refresh every minute.

## Five-minute readings

Use app and firmware 1.2.0 or later. In Configuration, keep the existing entity IDs and token. Start with these settings.

```yaml
mode: mixed
sensor_minutes: 5
forecast_minutes: 60
partial_sensor_updates: true
full_refresh_minutes: 6
```

Save and restart the app. Check the settings on `/health`. The ESPink picks them up at its next successful network check, which can still be one old interval away. A five-minute interval means 288 scheduled Wi-Fi sessions per day. Each downloads a complete frame. Actual reading freshness also depends on when the sensors report to HA.

- `partial_sensor_updates` defaults to `false`. Enable it to update changed temperatures and humidity together with the clock in one partial refresh. In `mixed`, the readings become strictly black and white. The forecast retains its four shades.
- `full_refresh_minutes` defaults to 6 and accepts integers from 2 to 30. A successful full refresh restarts the interval. A setting of 20 allows up to 19 partial updates. Changes to the date, forecast graphics, mode or connectivity indicator can cause an earlier full refresh.
- Both options apply to `mixed`, `live` and `pattern`. The `gray4` snapshot mode ignores them. The health endpoint reports the configured values, not the current state of the panel.

[Good Display](https://www.good-display.com/product/396.html) recommends a full refresh after five partial updates. Test at 6 minutes for 30 minutes first. If the digits remain clean and the grays stable, optionally try 10 minutes for two hours and then 20 minutes for a day. Longer intervals are experimental. If shadows or fading appear, return to 6 and disable partial sensor updates. No reflash is needed for these setting changes.

## Reading the six-hour forecast

The four columns start with the current Prague time period. At 07:42 they read **06–12**, **12–18**, **18–00**, **00–06**. The last column belongs to tomorrow. The first column uses the current hour if supplied and skips completed hours. Each boundary belongs to the new period. On daylight-saving changes, the overnight column covers five or seven actual hours.

Each column shows the lowest and highest forecast temperatures, or one value if they round to the same degree. Thunderstorms, hail, snow and rain take priority over the most frequent fair-weather condition.

Each six-hour column sums the available hourly precipitation in mm, including water equivalent for snow. Incomplete hourly data can give a partial total.

The three rows below the divider show the daily forecast starting tomorrow. Each shows the provider's full-day precipitation total between the icon and the temperatures. Both sections leave zero or unavailable amounts blank. A probability alone cannot tell us the amount.

## Battery reporting

This feature supports one ESPink per app. Install app and firmware 1.3.0 or later. In **Settings → Devices & services → MQTT**, confirm that Home Assistant is connected to the broker and discovery is enabled. Keep the existing Weather Station settings and change only these options. Save and restart the app.

```yaml
battery_reporting: true
battery_low_percent: 20
battery_recovery_percent: 30
mqtt_discovery_prefix: homeassistant
```

Reporting defaults to off. Use the same discovery prefix as your MQTT integration. The app uses Home Assistant's [mqtt.publish action](https://www.home-assistant.io/integrations/mqtt/) through Supervisor. Broker credentials stay in Home Assistant. The panel layout and Wi-Fi schedule stay unchanged.

Find **Weather Station ESPink** under MQTT devices. The first state arrives after the next display connection. Home Assistant can assign a different entity ID if the suggested one is already taken.

| Default entity | What it shows |
|---|---|
| `sensor.espink_battery_voltage` | Battery voltage in V, calculated from GPIO 9 |
| `sensor.espink_battery` | Estimated charge in percent for the kit's 1S2P Li-ion pack |
| `binary_sensor.espink_battery_low` | On while the low-battery alert is active |

Two successive fresh readings at or below 20% trigger one Czech [persistent notification](https://www.home-assistant.io/integrations/persistent_notification/). Download retries reuse the same sample ID. The notification clears at 30% or higher. Customize both thresholds together, keeping recovery above the low threshold. Alert processing is independent of MQTT delivery.

The estimate interpolates between 3.30 V (0%), 3.60 V (10%), 3.70 V (20%), 3.80 V (50%), 4.00 V (80%) and 4.20 V (100%). These are approximate points. USB charging, temperature, cell condition and measurement error affect the estimate. Check voltage history after unplugging USB and observe several days of battery use before adjusting thresholds.

Check the `battery` section of `/health`. It includes voltage, percentage, low status, last report time in UTC, staleness, notification delivery status and MQTT status. A missing measurement is unknown. A stale measurement remains visible here with `stale` true. MQTT entities expire after three sensor intervals or 15 minutes, whichever is longer. Turning reporting off stops updates. Previously discovered entities can remain in HA as unavailable.

## Display diagnostics

Set `debug_display: true` in the app configuration, save and restart. Open **Weather Station → Log**. Wait for the next network check, normally within `sensor_minutes`. The clock runs locally between checks. A sample log line follows.

```text
Display frame 2026-12-22T18:05:00+01:00 from=192.168.1.42 HTTP=200 bytes=96020 mode=mixed battery=accepted voltage=3.900V estimated=65%
```

The timestamp uses Prague time. HTTP 200 and the byte count describe the response prepared by the app. Only the board can confirm receipt and screen refresh. HTTP 401 means authentication failed. HTTP 503 means the app is still waiting for weather data.

| Battery status | Meaning |
|---|---|
| `accepted` | New sample received. The percentage is estimated by the app. |
| `duplicate` | Same sample ID as the last report, usually a download retry. |
| `missing` | No battery headers. This can be older firmware, a manual frame request or an out-of-range ADC reading omitted by the firmware. |
| `invalid_voltage` or `invalid_id` | Incomplete or invalid report. The app discarded it. |
| `reporting_off` | Valid reading visible for debugging. MQTT and alerts remain disabled. |

With debugging on, `/health` includes `last_frame` for the latest authenticated frame request since startup, even when there was no usable battery reading. It starts as null. Browser previews and health checks never update it. A manual download of `/frame.bin` does count. When battery reporting is enabled, successful MQTT service calls are logged separately.

Set `debug_display: false` and restart to stop logging client IP addresses and readings. No Wi-Fi credentials, display tokens or sample IDs are needed for troubleshooting.

## Updating the local app to 1.3.2

Copy `weather-station-ha.zip` to `~/local_apps` on HA OS. Run these commands in the HA terminal to replace the app source and request an in-place update with a backup.

```sh
cd ~/local_apps
unzip -o weather-station-ha.zip
grep '^version:' weather_station/config.yaml
ha store reload
ha apps update local_weather_station --backup
ha apps info local_weather_station | grep -E '^(version|state):'
```

Expect version `1.3.2` and state `started`. Check `/health` and `/preview.png` on port 8099. Keep your existing settings and token. The layout update requires no firmware change. Voltage readings require ESPink firmware 1.3.0 or later.

## Troubleshooting

- If `battery.last_seen` stays empty, check reporting is enabled, firmware 1.3.0 is installed and the ESPink has made a network request. Browser previews never report a battery sample. Look for `WS battery` on USB.
- If `battery.mqtt_status` shows `error`, check the HA MQTT integration and app logs. `discovery_sent` and `published` mean the HA service call succeeded. To verify delivery, listen to `weather_station/espink/battery` in the MQTT integration during a sync. A mismatched discovery prefix can prevent registration even when readings arrive.
- If the configuration form disagrees with the running app, check `/health` on port 8099 and the most recent startup line. Reload the HA page and check the saved options in the YAML editor before saving anything. The source `config.yaml` contains installation defaults. A new mode reaches the panel on its next successful download.
- **401** indicates incorrect display credentials. In a browser, clear the stored HTTP login if the token changed.
- **503** indicates no usable data yet. Wait for HA startup and check entity IDs and app logs. Errors are retried every minute.
- **!** beside the date signals missing or stale app data. Last successful values are stored under `/data`. Unavailable sensors expire after an hour or two configured sensor intervals, whichever is longer. Forecasts expire after six hours. HA must report an error or unavailability for the cache to detect a failed source. A sensor continuously returning an old numeric value still looks valid.
- **×** beside the date signals that the ESPink could not obtain a new frame. The date and forecast belong to the previous successful snapshot. The live clock continues while RTC state is available. The device retries after up to five minutes.
- For missing forecast rows, run `weather.get_forecasts` in Developer tools → Actions with your weather entity and try `type: hourly` and `type: daily` separately. Check the hourly timestamps and the `precipitation` values. A period without forecast entries shows a dash.

Forecast data for the recommended setup come from MET Norway. See [Met.no terms](https://api.met.no/doc/TermsOfService).
