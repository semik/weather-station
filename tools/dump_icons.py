"""Export labeled sheets and individual PNGs from the dashboard's glyphs."""
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.renderer.icons import icon
from app.renderer.render import S, font, palette

WEATHER = (
    "sunny", "partlycloudy", "clear-night",
    "cloudy", "fog", "exceptional",
    "rainy", "pouring", "hail",
    "snowy", "snowy-rainy", "lightning-rainy",
    "lightning", "windy", "windy-variant",
)
SENSORS = {"home": 29, "trees": 29, "drop": 25}
OUT = ROOT / "output" / "icons"


def glyph(name, size, mono):
    tile = icon(name, size*S, mono)
    return palette(tile.resize((size, size), Image.Resampling.LANCZOS), mono)


def sheet(mono):
    image = Image.new("L", (720, 1040), 255)
    draw = ImageDraw.Draw(image)
    draw.text((24, 44), "Weather Station", font=font(10, 800), fill=0, anchor="ls")
    draw.text((696, 43), "Black & white" if mono else "Four shades of gray",
              font=font(6, 650), fill=0, anchor="rs")
    for i, name in enumerate((*WEATHER, *SENSORS)):
        row, col = divmod(i, 3)
        x, y = 120 + col*240, 66 + row*162
        if not col:
            draw.line((24, y, 696, y), fill=0 if row in (0, 5) else 170)
        image.paste(glyph(name, 104, mono), (x-52, y+12))
        draw.text((x, y+141), name, font=font(7, 650), fill=0, anchor="ms")
    return palette(image, mono)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with ZipFile(OUT.parent / "weather-station-icons.zip", "w", ZIP_DEFLATED) as archive:
        for mode, mono in (("gray4", False), ("bw", True)):
            path = OUT / f"{mode}.png"
            sheet(mono).save(path)
            archive.write(path, path.name)
            for name in (*WEATHER, *SENSORS):
                sizes = (SENSORS[name],) if name in SENSORS else (67, 47)
                for size in (128, *sizes):
                    path = OUT / mode / f"{size}px" / f"{name}.png"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    glyph(name, size, mono).save(path)
                    archive.write(path, path.relative_to(OUT))


if __name__ == "__main__":
    main()
