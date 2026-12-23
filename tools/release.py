"""Check a release tag and assemble the files for a GitHub draft release."""
import argparse
import hashlib
import os
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile

from . import package

ROOT = package.root
HA = "weather-station-ha"
FIRMWARE = "weather-station-firmware"
REPO = "https://github.com/semik/weather-station"


def release_notes(tag, config, changelog):
    if not re.fullmatch(r"v(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", tag):
        raise ValueError("Expected a release tag like v1.3.2")
    version = tag[1:]
    if re.findall(r'^version:\s*["\']?([0-9.]+)["\']?\s*$', config, re.M) != [version]:
        raise ValueError(f"{tag} does not match app/config.yaml")
    sections = re.split(r"^## (.+)$", changelog, flags=re.M)
    entries = [body.strip() for title, body in zip(sections[1::2], sections[2::2])
               if title.strip() == version]
    if len(entries) != 1 or not entries[0]:
        raise ValueError(f"Expected one non-empty changelog entry for {version}")
    base = f"{REPO}/blob/{tag}"
    return (f"{entries[0]}\n\n## Downloads\n\n"
            f"- `{HA}.zip` — [Home Assistant installation]({base}/app/DOCS.md)\n"
            f"- `{FIRMWARE}.zip` — [ESPink v3.6 installation and updates]({base}/docs/espink.md)\n"
            "- `SHA256SUMS` — verify both downloads with `sha256sum -c SHA256SUMS`\n")


def include_arduino(z, framework, prefix):
    """Include the matching Arduino core and library sources from this build."""
    folders = ["cores/esp32", "variants/esp32s3"]
    folders += [f"libraries/{lib}/src" for lib in
                ("HTTPClient", "Preferences", "SPI", "WiFi", "WiFiClientSecure", "Wire")]
    for folder in folders:
        sources = [p for p in (framework / folder).rglob("*")
                   if p.suffix in (".h", ".hpp", ".c", ".cpp", ".S") or p.name in ("LICENSE", "AUTHORS")]
        if not sources:
            raise ValueError(f"Missing Arduino sources in {folder}")
        for path in sorted(sources):
            if not path.is_symlink() and path.name != "secrets.h":
                z.write(path, prefix + path.relative_to(framework).as_posix())


def add_firmware(z, framework):
    prefix = FIRMWARE + "/"
    images = ROOT / "output"
    full = images / "espink-v36.bin"
    update = images / "espink-v36-app.bin"
    if not 0 < update.stat().st_size <= 0x1f0000 or full.read_bytes()[0x10000:] != update.read_bytes():
        raise ValueError("Firmware images do not match at 0x10000")
    for path in (full, update, ROOT / "tools/provision.py", ROOT / "tools/monitor.py",
                 ROOT / "firmware/requirements.txt"):
        z.write(path, prefix + path.name)
    z.write(ROOT / "docs/espink.md", prefix + "README.md")
    z.write(ROOT / "app/renderer/fonts/OFL.txt", prefix + "LICENSES/OFL.txt")
    for name in package.project:
        if name in package.notices or name.startswith("LICENSES/"):
            z.write(ROOT / name, prefix + name)
        elif name.startswith("firmware/") or name == "tools/merge.py":
            z.write(ROOT / name, prefix + "source/" + name)
    include_arduino(z, framework, prefix + "source/arduino-esp32/")


def build_release(dist, notes, framework):
    dist.mkdir(exist_ok=True)
    sums = []
    for name in (HA, FIRMWARE):
        path = dist / (name + ".zip")
        with ZipFile(path, "w", ZIP_DEFLATED) as z:
            if name == HA:
                package.add_app(z, "weather_station/")
            else:
                add_firmware(z, framework)
        with ZipFile(path) as z:
            if z.testzip() or len(z.namelist()) != len(set(z.namelist())):
                raise ValueError(f"Corrupt or duplicate entries in {path.name}")
        sums.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n")
    (dist / "SHA256SUMS").write_text("".join(sums), encoding="ascii")
    (dist / "notes.md").write_text(notes, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("--check", action="store_true", help="Only validate release metadata")
    args = parser.parse_args()
    try:
        notes = release_notes(args.tag, (ROOT / "app/config.yaml").read_text(encoding="utf-8"),
                              (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
        if not args.check:
            pio = Path(os.environ.get("PLATFORMIO_CORE_DIR", Path.home() / ".platformio"))
            build_release(ROOT / "dist", notes, pio / "packages/framework-arduinoespressif32")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
