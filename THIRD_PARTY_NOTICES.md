# Third-party notices

The [MIT licence](LICENSE) covers Weather Station's original code and documentation. Third-party components retain their own terms.

## Home Assistant app

- [Manrope](https://github.com/googlefonts/manrope) © 2018 The Manrope Project Authors. The font and the clock glyphs generated from it use the [SIL Open Font License 1.1](https://openfontlicense.org/open-font-license-official-text/). The full notice is in `renderer/fonts/OFL.txt` inside the app.
- [Pillow](https://github.com/python-pillow/Pillow/blob/13.0.0/LICENSE) uses the MIT-CMU licence. The app installs Pillow when building its container.
- Home Assistant supplies weather data. The example uses [MET Norway](https://api.met.no/doc/TermsOfService).

## Firmware

**Before publishing firmware binaries**, confirm redistribution terms for Jean-Marc Zingg's [GxEPD2_4G 1.0.9](https://github.com/ZinggJM/GxEPD2_4G/tree/de006169dba1d905f618d70423f0e1a9215b20c7). The pinned revision has no clear project-wide licence. Its README credits Good Display for the grayscale waveform. The separate GxEPD2 repository has its own licence.

The source archive contains build instructions. PlatformIO fetches the display driver and other firmware dependencies at build time. The Home Assistant app runs independently of them.

| Component | Terms | Copy in the project archive |
|---|---|---|
| [Arduino-ESP32 2.0.17](https://github.com/espressif/arduino-esp32/tree/2.0.17) | LGPL-2.1-or-later for the core | `LICENSES/LGPL-2.1.txt` |
| [ESP-IDF 4.4.7](https://github.com/espressif/esp-idf/tree/v4.4.7) | Apache-2.0 with component-specific exceptions | `LICENSES/Apache-2.0.txt` |
| [Adafruit GFX 1.11.11](https://github.com/adafruit/Adafruit-GFX-Library/tree/1.11.11) | BSD-2-Clause | `LICENSES/Adafruit-GFX.txt` |
| [Adafruit BusIO](https://github.com/adafruit/Adafruit_BusIO) | MIT | `LICENSES/Adafruit-BusIO.txt` |

For a binary release, also check the exact linked components and the source and relinking requirements in section 6 of the [LGPL 2.1](https://github.com/espressif/arduino-esp32/blob/2.0.17/LICENSE.md). These notices alone do not establish permission to redistribute a firmware image.

## Design references

[Samot89's epaper-dashboard-ha](https://github.com/Samot89/epaper-dashboard-ha) ([MIT](https://github.com/Samot89/epaper-dashboard-ha/blob/main/LICENSE)) informed the ESPink pin mapping and deep sleep design. [LaskaKit](https://github.com/LaskaKit/ESPink) documents the board and battery voltage divider.
