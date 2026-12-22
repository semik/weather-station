"""CCW display frames. The firmware owns the clock in the packed transport."""
import io
import struct
import zlib

from PIL import Image, ImageDraw

from app.renderer.render import Dashboard, font
from .source import MODES

PANEL_CLOCK = (16, 32, 144, 448)
# Portrait rectangles, excluding the center divider and the forecast rule.
SENSOR_BOXES = ((16, 264, 232, 392), (248, 264, 464, 392))
HEADER = struct.Struct("<4sBBHIII")


def render(snapshot, mode, warning, partial_sensors=False):
    image = Dashboard(mode == "live").render(snapshot)
    if mode == "mixed" and partial_sensors:
        for box in SENSOR_BOXES:
            image.paste(image.crop(box).point([0]*128 + [255]*128), box)
    draw = ImageDraw.Draw(image)
    if warning:
        draw.ellipse((25, 151, 53, 179), fill=0)
        draw.text((39, 172), "!", font=font(7, 800), fill=255, anchor="ms")
    if mode == "gray4":
        draw.text((240, 15), "STAV K", font=font(5, 800), fill=0, anchor="ms")
        # No antialiasing grays outside the four levels.
        image = image.point([85 * round(n / 85) for n in range(256)])
    if mode == "pattern":
        # Disperse gray pixels locally. This never diffuses errors into the clock.
        dither = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))
        raw = image.tobytes()
        image = Image.frombytes("L", image.size, bytes(
            255 if n > 16*dither[(i//480)%4][i%4] + 8 else 0
            for i, n in enumerate(raw))).convert("1")
    return image


def png(image):
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def packed(panel, mode, minutes, now):
    panel = panel.copy()
    # Suppress the clock from the base image to avoid per-minute flash writes.
    panel.paste(255, PANEL_CLOCK)
    if mode in ("live", "pattern"):
        payload = panel.convert("1").tobytes()
    else:
        levels = panel.point([round(n / 85) for n in range(256)]).tobytes()
        payload = bytes(a << 6 | b << 4 | c << 2 | d for a, b, c, d in
                        zip(levels[::4], levels[1::4], levels[2::4], levels[3::4]))
    return HEADER.pack(b"WST1", MODES.index(mode), minutes, 0, int(now), len(payload),
                       zlib.crc32(payload)) + payload
