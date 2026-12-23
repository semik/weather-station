"""Render a Czech weather snapshot for a portrait-mounted GDEY075T7."""
import argparse
import json
import math
from collections import Counter
from datetime import datetime, time, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

from .icons import icon

ROOT = Path(__file__).resolve().parent
PRAGUE = ZoneInfo("Europe/Prague")
WEEK = ("Pondělí", "Úterý", "Středa", "Čtvrtek", "Pátek", "Sobota", "Neděle")
MONTH = ("ledna", "února", "března", "dubna", "května", "června",
         "července", "srpna", "září", "října", "listopadu", "prosince")
SIZE = (480, 800)
CLOCK = (32, 16, 448, 144)  # left, top, right, bottom, exclusive end
S = 3  # supersampling
MISSING = "—"
SEVERE_OR_SNOW = ("exceptional", "lightning-rainy", "lightning", "hail",
                  "snowy-rainy", "snowy")
PRIORITY = SEVERE_OR_SNOW + ("pouring", "rainy")
DAYTIME = range(6, 18)


def local_time(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=PRAGUE)
    return dt.astimezone(PRAGUE)


def date_label(dt):
    return f"{WEEK[dt.weekday()]} {dt.day}. {MONTH[dt.month - 1]}"


def number(value, decimals=0):
    try:
        n = float(value)
    except (ValueError, TypeError):
        return MISSING
    if not math.isfinite(n):
        return MISSING
    rounded = round(n, decimals) or 0
    return f"{rounded:.{decimals}f}".replace(".", ",").replace("-", "−")


def degrees(value):
    text = number(value)
    return text if text == MISSING else text + "°"


def summarize(rows):
    if not rows:
        return {}
    counts = Counter(row["condition"] for row in rows if row.get("condition"))
    condition = next((name for name in PRIORITY if name in counts), None)
    if not condition and counts:
        condition = counts.most_common(1)[0][0]
    temps = [row["temperature"] for row in rows if row.get("temperature") is not None]
    amounts = [row["precipitation"] for row in rows if row.get("precipitation") is not None]
    return {"condition": condition, "templow": min(temps, default=None),
            "temperature": max(temps, default=None),
            "precipitation": math.fsum(amounts) if amounts else None}


def precipitation_label(amount):
    if amount is None or amount <= 0:
        return ""
    return "<0,1 mm" if amount < 0.1 else f"{number(amount, 1)} mm"


def daily_condition(daytime, fallback):
    """Choose one icon from daytime hours, keeping the provider's 24-hour totals."""
    counts = Counter(row["condition"] for row in daytime if row.get("condition"))
    for condition in SEVERE_OR_SNOW:
        if condition in counts or condition == fallback:
            return condition

    mm = math.fsum(row["precipitation"] for row in daytime if row.get("precipitation") is not None)
    rain = mm >= 0.5 or counts["rainy"] + counts["pouring"] >= 2
    sun = counts["sunny"] or counts["partlycloudy"]
    if rain:
        if sun:
            return "partlycloudy-rainy"
        return "pouring" if counts["pouring"] else "rainy"
    if sun:
        return "partlycloudy" if counts["partlycloudy"] or counts["cloudy"] else "sunny"

    # A few overcast hours cannot rule out rain later in the day.
    if sum(counts.values()) == len(DAYTIME):
        return next((name for name, _ in counts.most_common()
                     if name not in ("rainy", "pouring")), fallback)
    return fallback


def forecast(data, now):
    # Key by UTC instant so the two autumn 02:00 readings remain distinct.
    hours = {local_time(row["datetime"]).astimezone(timezone.utc): row
             for row in data.get("hourly", [])}
    days = {local_time(row["datetime"]).date(): row for row in data.get("daily", [])}
    current = now.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    start = now.replace(hour=now.hour//6*6, minute=0, second=0, microsecond=0, fold=0)
    periods = []
    for _ in range(4):
        # Boundaries stay on the local clock even on 23- and 25-hour days.
        end = start + timedelta(hours=6)
        slot = max(start.astimezone(timezone.utc), current)
        limit = end.astimezone(timezone.utc)
        rows = []
        while slot < limit:
            if slot in hours:
                rows.append(hours[slot])
            slot += timedelta(hours=1)
        periods.append((start, summarize(rows)))
        start = end
    daily = []
    for i in range(1, 4):
        day = now.date() + timedelta(days=i)
        # Look beyond the four visible periods. Never modify cached HA rows.
        slots = (datetime.combine(day, time(h), PRAGUE).astimezone(timezone.utc)
                 for h in DAYTIME)
        daytime = [hours[slot] for slot in slots if slot in hours]
        row = days.get(day, {})
        condition = daily_condition(daytime, row.get("condition"))
        if condition != row.get("condition"):
            row = dict(row, condition=condition)
        daily.append((day, row))
    return periods, daily


@lru_cache(maxsize=64)
def font(size, weight):
    face = ImageFont.truetype(ROOT / "fonts" / "Manrope.ttf", size*S)
    face.set_variation_by_axes([weight])
    return face


def width(text, size, weight):
    return font(size, weight).getlength(text) / S


def palette(image, mono):
    if mono:
        return image.point([0 if n < 144 else 255 for n in range(256)], mode="1")
    return image.point([85 * round(n / 85) for n in range(256)])


def clock_image(now):
    """Render isolated fixed digit cells for reuse in minute updates."""
    left, top, right, bottom = CLOCK
    size = (right - left, bottom - top)
    image = Image.new("L", (size[0]*S, size[1]*S), 255)
    draw = ImageDraw.Draw(image)
    for x, digit in zip((86, 177, 303, 394), now.strftime("%H%M")):
        draw.text(((x-left)*S, (130-top)*S), digit, font=font(140, 740),
                  fill=0, anchor="ms")
    for y in (58, 101):
        cx, cy = 240-left, y-top
        draw.ellipse(((cx-10)*S, (cy-10)*S, (cx+10)*S, (cy+10)*S), fill=0)
    return palette(image.resize(size, Image.Resampling.LANCZOS), True)


class Dashboard:
    def __init__(self, mono):
        self.mono = mono
        self.image = Image.new("L", (SIZE[0]*S, SIZE[1]*S), 255)
        self.draw = ImageDraw.Draw(self.image)
        self.secondary = 0 if mono else 85

    def text(self, x, baseline, value, size, weight=650, align="m", color=0):
        self.draw.text((round(x*S), baseline*S), value, font=font(size, weight),
                       anchor=align+"s", fill=color)

    def label(self, x, baseline, value):
        for char in value:
            self.text(x, baseline, char, 18, 800, "l")
            x += width(char, 18, 800) + 1.5

    def symbol(self, name, x, y, size):
        glyph = icon(name, size*S, self.mono)
        self.image.paste(glyph, (round((x-size/2)*S), round((y-size/2)*S)))

    def line(self, x, y, x2, y2, thickness=1, color=0):
        self.draw.line((round(x*S), y*S, x2*S, y2*S), fill=color, width=thickness*S)

    def sensor(self, x, caption, symbol, values):
        label_width = sum(width(c, 18, 800) + 1.5 for c in caption)
        start = x - (label_width+38)/2
        self.symbol(symbol, start+14, 240, 29)
        self.label(start+38, 247, caption)

        temp = number(values.get("temperature"), 1)
        unit = "" if temp == MISSING else "°C"
        size = 64
        while size > 36 and width(temp, size, 750) + width(unit, 29, 650) + 3 > 204:
            size -= 1
        digits = width(temp, size, 750)
        start = x - (digits + width(unit, 29, 650) + 3)/2
        baseline = 302 + round(0.35*size)
        self.text(start, baseline, temp, size, 750, "l")
        self.text(start+digits+3, baseline-round(0.72*size)+22, unit, 29, 650, "l")

        humidity = number(values.get("humidity"))
        if humidity != MISSING:
            humidity += " %"
        start = x - (width(humidity, 28, 650)+31)/2
        self.symbol("drop", start+12, 365, 25)
        self.text(start+31, 375, humidity, 28, 650, "l")

    def period(self, x, start, row):
        self.text(x, 436, f"{start.hour:02}–{(start.hour+6)%24:02}", 24, 700)
        self.symbol(row.get("condition"), x, 484, 67)
        low, high = degrees(row.get("templow")), degrees(row.get("temperature"))
        if low == high:
            self.text(x, 550, high, 27, 750)
        else:
            size = 27
            while size > 14 and width(low, size, 600) + width(high, size, 780) + 18 > 102:
                size -= 1
            middle = x + (width(low, size, 600) - width(high, size, 780))/2
            self.text(middle-9, 550, low, size, 600, "r", self.secondary)
            self.text(middle, 550, "/", size-2, 450, color=self.secondary)
            self.text(middle+9, 550, high, size, 780, "l")

        self.precipitation(x, 583, row, 102, "m")

    def precipitation(self, x, baseline, row, available, align):
        rain = precipitation_label(row.get("precipitation"))
        if rain:
            size = 20
            while size > 14 and width(rain, size, 650) > available:
                size -= 1
            self.text(x, baseline, rain, size, 650, align)

    def render(self, data):
        self.image.paste(255, (0, 0, *self.image.size))
        now = local_time(data["now"])
        periods, daily = forecast(data, now)
        self.text(240, 179, date_label(now), 29, 600)
        self.line(26, 204, 454, 204, 2)
        self.sensor(125, "DOMA", "home", data.get("indoor") or {})
        self.sensor(355, "VENKU", "trees", data.get("outdoor") or {})
        self.line(240, 228, 240, 377, color=self.secondary)

        self.line(26, 400, 454, 400, color=self.secondary)
        for i, (start, row) in enumerate(periods):
            self.period(75 + i*110, start, row)

        self.line(26, 605, 454, 605, color=self.secondary)
        for i, (day, row) in enumerate(daily):
            y = 649 + 60*i
            self.text(26, y, WEEK[day.weekday()], 26, 630, "l")
            self.symbol(row.get("condition"), 160, y-9, 47)
            self.precipitation(280, y-2, row, 88, "r")
            self.text(354, y, degrees(row.get("templow")), 27, 570, "r", self.secondary)
            self.text(374, y, "/", 24, 450, color=self.secondary)
            self.text(454, y, degrees(row.get("temperature")), 27, 780, "r")

        result = palette(self.image.resize(SIZE, Image.Resampling.LANCZOS), self.mono)
        result.paste(clock_image(now), CLOCK)
        return result


def export(data, out):
    out.mkdir(parents=True, exist_ok=True)
    for name, mono in (("gray4", False), ("bw", True)):
        frame = Dashboard(mono).render(data)
        frame.save(out / f"{name}-portrait.png")
        frame.transpose(Image.Transpose.ROTATE_270).save(out / f"{name}-cw.png")
        frame.transpose(Image.Transpose.ROTATE_90).save(out / f"{name}-ccw.png")


def main(output):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, nargs="?", default=ROOT / "sample.json")
    parser.add_argument("--out", type=Path, default=output)
    args = parser.parse_args()
    export(json.loads(args.snapshot.read_text(encoding="utf-8")), args.out)
