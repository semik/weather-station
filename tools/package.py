"""Package deployment files from an explicit list. Exclude local settings and caches."""
import argparse
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parents[1]
notices = ["LICENSE", "THIRD_PARTY_NOTICES.md"]
app = ["__init__.py", ".dockerignore", "config.yaml", "Dockerfile", "requirements.txt", "DOCS.md",
       "renderer/__init__.py", "renderer/render.py", "renderer/icons.py", "renderer/sample.json",
       "renderer/fonts/OFL.txt", "renderer/fonts/Manrope.ttf", "server/__init__.py",
       "server/source.py", "server/frames.py", "server/battery.py", "server/__main__.py"]
project = [*notices, "LICENSES/Adafruit-GFX.txt", "LICENSES/Adafruit-BusIO.txt",
           "LICENSES/Apache-2.0.txt", "LICENSES/LGPL-2.1.txt",
           "README.md", "docs/architecture.md", "docs/espink.md", "CHANGELOG.md",
           ".gitignore", "requirements.txt", "render.py", "firmware/platformio.ini",
           "firmware/partitions.csv", "firmware/include/digits.h", "firmware/include/frame.h",
           "firmware/include/schedule.h", "firmware/include/receive.h", "firmware/include/sensors.h",
           "firmware/src/main.cpp", "firmware/include/battery.h", "tests/check_sensors.cpp",
           "tests/check_battery.cpp", "tests/test_battery.py",
           "tools/digits.py", "tools/dump_icons.py", "tools/merge.py", "tests/check_receive.cpp",
           "tools/package.py", "tools/monitor.py", "tools/provision.py", "tests/__init__.py", "tests/test_render.py",
           "tests/test_server.py", "tests/check_frame.cpp", "tests/check_schedule.cpp"]
project += [f"output/{mode}-{orientation}.png" for mode in ("bw","gray4")
            for orientation in ("cw","ccw","portrait")]


def add_app(z, prefix):
    for name in notices:
        z.write(root / name, prefix + name)
    for name in app:
        z.write(root / "app" / name, prefix + name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-only", action="store_true",
                        help="Build the HA app and source ZIPs without compiled firmware")
    args = parser.parse_args()
    with ZipFile(root / "weather-station-ha.zip", "w", ZIP_DEFLATED) as z:
        add_app(z, "weather_station/")
    archive = "weather-station-source.zip" if args.source_only else "weather-station.zip"
    files = project.copy()
    if not args.source_only:
        files.extend(["output/espink-v36.bin", "output/espink-v36-app.bin"])
        print("Keep weather-station.zip local pending driver licence clarification. "
              "Use --source-only for distribution.")
    with ZipFile(root / archive, "w", ZIP_DEFLATED) as z:
        add_app(z, "weather-station/app/")
        for name in files:
            z.write(root / name, "weather-station/" + name)


if __name__ == "__main__":
    main()
