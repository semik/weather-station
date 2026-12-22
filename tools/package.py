"""Package deployment files from an explicit list. Exclude local settings and caches."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parents[1]
app = ["__init__.py", ".dockerignore", "config.yaml", "Dockerfile", "requirements.txt", "DOCS.md",
       "renderer/__init__.py", "renderer/render.py", "renderer/icons.py", "renderer/sample.json",
       "renderer/fonts/OFL.txt", "renderer/fonts/Manrope.ttf", "server/__init__.py",
       "server/source.py", "server/frames.py", "server/battery.py", "server/__main__.py"]
project = ["README.md", ".gitignore", "requirements.txt", "render.py", "firmware/platformio.ini",
           "firmware/partitions.csv", "firmware/include/digits.h", "firmware/include/frame.h",
           "firmware/include/schedule.h", "firmware/include/receive.h", "firmware/include/sensors.h",
           "firmware/src/main.cpp", "firmware/include/battery.h", "tests/check_sensors.cpp",
           "tests/check_battery.cpp", "tests/test_battery.py",
           "tools/digits.py", "tools/dump_icons.py", "tools/merge.py", "tests/check_receive.cpp",
           "tools/package.py", "tools/monitor.py", "tools/provision.py", "tests/__init__.py", "tests/test_render.py",
           "tests/test_server.py", "tests/check_frame.cpp", "tests/check_schedule.cpp",
           "output/espink-v36.bin", "output/espink-v36-app.bin"]
project += [f"output/{mode}-{orientation}.png" for mode in ("bw","gray4")
            for orientation in ("cw","ccw","portrait")]
with ZipFile(root / "weather-station-ha.zip", "w", ZIP_DEFLATED) as z:
    for name in app:
        z.write(root / "app" / name, "weather_station/" + name)
with ZipFile(root / "weather-station.zip", "w", ZIP_DEFLATED) as z:
    for name in project + ["app/" + name for name in app]:
        z.write(root / name, "weather-station/" + name)
