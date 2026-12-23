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
    "sunny", "partlycloudy", "cloudy", "clear-night",
    "partlycloudy-rainy", "rainy", "pouring", "hail",
    "snowy", "snowy-rainy", "lightning-rainy", "lightning",
    "windy", "windy-variant", "fog", "exceptional",
)
SENSORS = {"home": 29, "trees": 29, "drop": 25}
OUT = ROOT / "output" / "icons"


def glyph(name, size, mono):
    tile = icon(name, size*S, mono)
    return palette(tile.resize((size, size), Image.Resampling.LANCZOS), mono)


def sheet(mono):
    rows = [WEATHER[i:i+4] for i in range(0, len(WEATHER), 4)] + [tuple(SENSORS)]
    image = Image.new("L", (960, 66 + len(rows)*162), 255)
    draw = ImageDraw.Draw(image)
    draw.text((24, 44), "Weather Station", font=font(10, 800), fill=0, anchor="ls")
    draw.text((936, 43), "Black & white" if mono else "Four shades of gray",
              font=font(6, 650), fill=0, anchor="rs")
    for row, names in enumerate(rows):
        y = 66 + row*162
        draw.line((24, y, 936, y), fill=0 if row in (0, len(rows)-1) else 170)
        for col, name in enumerate(names):
            x = (2*col+1)*image.width//(2*len(names))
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
