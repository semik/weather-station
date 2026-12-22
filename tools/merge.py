"""Combine the PlatformIO build into a USB-flashable image starting at 0x0."""
import os
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
pio = Path(os.environ.get("PLATFORMIO_CORE_DIR", Path.home()/".platformio"))/"packages"
build = root/"firmware/.pio/build/espink"
out = root/"output/espink-v36.bin"
out.parent.mkdir(exist_ok=True)
parts = [(0, build/"bootloader.bin"), (0x8000, build/"partitions.bin"),
         (0xe000, pio/"framework-arduinoespressif32/tools/partitions/boot_app0.bin"),
         (0x10000, build/"firmware.bin")]
tool = [sys.executable, str(pio/"tool-esptoolpy/esptool.py"), "--chip", "esp32s3"]
subprocess.run(tool + ["merge_bin", "-o", str(out)] +
               [item for offset,path in parts for item in (hex(offset),str(path))], check=True)
result = out.read_bytes()
for offset, path in parts:
    part = path.read_bytes()
    if result[offset:offset+len(part)] != part:
        raise ValueError(f"Bad offset for {path.name}")
for path in ("bootloader.bin", "firmware.bin"):
    subprocess.run(tool + ["image_info", str(build/path)],check=True)

# Same app partition as the initial install. Never write the merged image here.
app = (build/"firmware.bin").read_bytes()
if not 0 < len(app) <= 0x1f0000 or app != result[0x10000:]:
    raise ValueError("Invalid app partition size or offset")
(out.parent/"espink-v36-app.bin").write_bytes(app)
