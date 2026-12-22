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
| `mixed` | Experimental. Four shades at full refresh, then differential black-and-white clock updates. Test for lost grays and ghosting. |
| `gray4` | Four shades, updated on each successful network check. **STAV K** labels the snapshot time. |

Save and restart after changing options. The device fetches the new mode at its next network check. No reflashing is needed. The default `sensor_minutes` is 15 and `forecast_minutes` is 60. The display also syncs at the top of each hour. Local time is Europe/Prague.

For example, at 14:17 a healthy `gray4` screen can still show **STAV K 14:15** until 14:30. For a clock that advances every minute with grayscale weather, try `mixed` with `sensor_minutes` at 15. Expect five partial updates, then a full refresh, sometimes earlier if the data change. Setting `gray4` to a one-minute interval would require a network request and a full refresh every minute.

## Reading the six-hour forecast

The four columns start with the current Prague time period. At 07:42 they read **06–12**, **12–18**, **18–00**, **00–06**. The last column belongs to tomorrow. The first column uses the current hour if supplied and skips completed hours. Each boundary belongs to the new period. On daylight-saving changes, the overnight column covers five or seven actual hours.

Each column shows the lowest and highest forecast temperatures, or one value if they round to the same degree. Thunderstorms, hail, snow and rain take priority over the most frequent fair-weather condition.

Each six-hour column sums the available hourly precipitation in mm, including water equivalent for snow. Incomplete hourly data can give a partial total.

Under **DALŠÍ DNY**, the three rows start tomorrow. Each shows the provider's full-day precipitation total between the icon and the temperatures. Both sections leave zero or unavailable amounts blank. A probability alone cannot tell us the amount.

## Updating the local app to 1.1.2

Copy `weather-station-ha.zip` to `~/local_apps` on HA OS. Run these commands in the HA terminal to replace the app source and request an in-place update with a backup.

```sh
cd ~/local_apps
unzip -o weather-station-ha.zip
grep '^version:' weather_station/config.yaml
ha store reload
ha apps update local_weather_station --backup
ha apps info local_weather_station | grep -E '^(version|state):'
```

Expect version `1.1.2` and state `started`. Check `/health` and `/preview.png` on port 8099. Keep your existing settings, token and ESPink firmware. Daily amounts become available after the first successful daily forecast fetch. The ESPink will load the layout at its next network check.

## Troubleshooting

- If the configuration form disagrees with the running app, check `/health` on port 8099 and the most recent startup line. Reload the HA page and check the saved options in the YAML editor before saving anything. The source `config.yaml` contains installation defaults. A new mode reaches the panel on its next successful download.
- **401** indicates incorrect display credentials. In a browser, clear the stored HTTP login if the token changed.
- **503** indicates no usable data yet. Wait for HA startup and check entity IDs and app logs. Errors are retried every minute.
- **!** beside the date signals missing or stale app data. Last successful values are stored under `/data`. Unavailable sensors expire after an hour or two configured sensor intervals, whichever is longer. Forecasts expire after six hours. HA must report an error or unavailability for the cache to detect a failed source. A sensor continuously returning an old numeric value still looks valid.
- **×** beside the date signals that the ESPink could not obtain a new frame. The date and forecast belong to the previous successful snapshot. The live clock continues while RTC state is available. The device retries after up to five minutes.
- For missing forecast rows, run `weather.get_forecasts` in Developer tools → Actions with your weather entity and try `type: hourly` and `type: daily` separately. Check the hourly timestamps and the `precipitation` values. A period without forecast entries shows a dash.

Forecast data for the recommended setup come from MET Norway. See [Met.no terms](https://api.met.no/doc/TermsOfService).
