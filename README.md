# eInk Display Weather Station

<p align="center">
  <a href="20261223_211540.jpg">
    <img src="20261223_211540.jpg" width="380" alt="LaskaKit e-paper weather station showing the time, indoor and outdoor readings, and a Czech weather forecast">
  </a>
</p>

A Czech weather dashboard for Home Assistant. The portrait display shows the time and date, indoor and outdoor temperature and humidity, four six-hour forecasts and the next three days.

The ESPink connects only to your local network. Home Assistant can fetch forecasts from the internet. Partial refreshes let the clock advance every minute without flashing the whole screen.

## Downloads

- [Home Assistant app](https://github.com/semik/weather-station/releases/latest/download/weather-station-ha.zip)
- [ESPink v3.6 firmware and USB tools](https://github.com/semik/weather-station/releases/latest/download/weather-station-firmware.zip)
- [SHA-256 checksums](https://github.com/semik/weather-station/releases/latest/download/SHA256SUMS)

## Hardware

- [Good Display GDEY075T7 7.5″ 800 × 480 e-paper display, four shades of gray](https://www.laskakit.cz/good-display-gdey075t7-7-5--800x480-epaper-displej-grayscale/)
- [LaskaKit ESPink v3.6 with ESP32-S3](https://www.laskakit.cz/laskakit-espink-esp32-e-paper-pcb-antenna/)
- bought as [a kit](https://www.laskakit.cz/laskakit-live-7-5-menu-e-paper-stavebnice-s-wifi-pro---zivy-obraz---v1/) from LaskaKit

## Documentation

- [Architecture](docs/architecture.md)
- [Installing Home Assistant app](app/DOCS.md)
- [Installing firmware on the ESPink](docs/espink.md)
- [Changelog](CHANGELOG.md)

## Licence

Original code and documentation © 2026 Jan Tomášek, [MIT](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md) for the font and libraries.
