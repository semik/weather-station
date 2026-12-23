# Architecture

```mermaid
flowchart LR
    Sensors[Indoor and outdoor sensors] --> HA[Home Assistant]
    Forecast[Forecast provider] --> HA
    HA -->|Readings and forecasts| App[Weather Station app]
    ESP[ESPink] -->|Frame request and battery voltage| App
    App -->|Image and time| ESP
    App -->|Optional battery reports| HA
    HA -->|Discovery and state| MQTT[MQTT broker]
```

## From Home Assistant to the display

The [app](../app/DOCS.md) reads four sensors and an hourly and daily forecast through Home Assistant Supervisor. It renders a 480 × 800 portrait image and rotates it counterclockwise for the panel.

The [ESPink](espink.md) requests `/frame.bin` over local HTTP on port 8099. It uses a separate display token. Home Assistant credentials stay on the server.

## Refreshes and battery

In `mixed` mode the ESPink sleeps between minute ticks and updates the clock locally. Every `sensor_minutes` it connects to Wi-Fi for fresh data. With partial sensor updates enabled, only the clock and changed readings need refreshing. A changed forecast or the full refresh timer redraws the whole screen.

Battery voltage travels with the same request. With reporting enabled, the app estimates charge and uses Home Assistant to publish MQTT sensors and raise low-battery notifications.

## Credits

- [epaper-dashboard-ha](https://github.com/Samot89/epaper-dashboard-ha) inspired the ESPink setup and deep sleep approach.
- [GxEPD2_4G](https://github.com/ZinggJM/GxEPD2_4G/tree/de006169dba1d905f618d70423f0e1a9215b20c7) drives the display.
- [Manrope](https://github.com/googlefonts/manrope) and the clock digits use the [SIL Open Font License](../app/renderer/fonts/OFL.txt).
