import json
import tempfile
import unittest
from datetime import timedelta, timezone
from pathlib import Path

from PIL import Image, ImageChops

from app.renderer.render import (
    CLOCK, ROOT, SIZE, Dashboard, clock_image, date_label,
    degrees, export, forecast, local_time, number, precipitation_label, summarize,
)


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "sample.json").read_text(encoding="utf-8"))

    def test_png_files(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            export(self.data, out)
            self.assertEqual(len(list(out.glob("*.png"))), 6)
            for name, levels in [("gray4", {0, 85, 170, 255}), ("bw", {0, 255})]:
                with Image.open(out / f"{name}-portrait.png") as original:
                    self.assertEqual(original.size, SIZE)
                    self.assertEqual({value for _, value in original.getcolors()}, levels)
                    self.assertEqual({v for _, v in original.crop(CLOCK).getcolors()}, {0, 255})
                    for tag, undo in [("cw", Image.Transpose.ROTATE_90),
                                      ("ccw", Image.Transpose.ROTATE_270)]:
                        with Image.open(out / f"{name}-{tag}.png") as upload:
                            self.assertEqual(upload.size, (800, 480))
                            self.assertEqual(upload.transpose(undo).tobytes(), original.tobytes())

    def test_clock_only_minute_update(self):
        self.assertTrue(all(value % 8 == 0 for value in CLOCK))
        for mono in (False, True):
            renderer = Dashboard(mono)
            before = renderer.render(self.data)
            after = renderer.render(dict(self.data, now="2026-12-22T07:43:00+01:00"))
            changed = ImageChops.difference(before, after)
            self.assertIsNotNone(changed.getbbox())
            # The last digit changes but even the other digits must stay put.
            self.assertGreaterEqual(changed.getbbox()[0], 348)
            changed.paste(0, CLOCK)
            self.assertIsNone(changed.getbbox())

    def test_sensor_format_and_gaps(self):
        self.assertEqual(number(-2.8, 1), "−2,8")
        self.assertEqual(number(22, 1), "22,0")
        self.assertEqual(degrees(-0.2), "0°")
        for missing in (None, "unknown", "unavailable", "nan", float("inf")):
            self.assertEqual(number(missing), "—")
        renderer = Dashboard(False)
        renderer.render(self.data)
        empty = dict(now=self.data["now"], indoor=None, outdoor={"humidity": "unavailable"})
        self.assertEqual(renderer.render(empty).tobytes(),
                         Dashboard(False).render({"now": empty["now"]}).tobytes())

    def test_forecast_periods(self):
        periods, _ = forecast(self.data, local_time(self.data["now"]))
        self.assertEqual([start.hour for start, _ in periods], [6, 12, 18, 0])
        self.assertEqual([start.day for start, _ in periods], [22, 22, 22, 23])
        rows = [row for _, row in periods]
        self.assertEqual([(r["templow"], r["temperature"]) for r in rows],
                         [(-3, 1), (2, 4), (-2, 1), (-4, -2)])
        self.assertEqual([r["condition"] for r in rows],
                         ["partlycloudy", "rainy", "snowy", "clear-night"])
        self.assertEqual([precipitation_label(r["precipitation"]) for r in rows],
                         ["", "2,4 mm", "0,6 mm", ""])

    def test_elapsed_hours_gaps_and_duplicates(self):
        now = local_time("2026-12-22T14:20+01:00")
        # A duplicate in UTC must not count twice. The 13:00 shower has passed.
        duplicate = dict(self.data["hourly"][6], datetime="2026-12-22T13:00Z")
        self.data["hourly"].append(duplicate)
        periods, _ = forecast(self.data, now)
        self.assertEqual([dt.hour for dt, _ in periods], [12, 18, 0, 6])
        self.assertAlmostEqual(periods[0][1]["precipitation"], 1.8)
        self.assertEqual(periods[-1][1], {})
        self.assertEqual(forecast(self.data, local_time("2026-12-22T18:00+01:00"))[0][0],
                         periods[1])

    def test_precipitation_and_conditions(self):
        def period(*names):
            return summarize([dict(condition=name, temperature=6, precipitation_probability=70)
                              for name in names])
        self.assertEqual(period("cloudy", "cloudy", "rainy")["condition"], "rainy")
        self.assertEqual(period("rainy", "snowy", "rainy")["condition"], "snowy")
        self.assertEqual(period("snowy", "lightning-rainy")["condition"], "lightning-rainy")
        self.assertEqual(period("sunny", "cloudy", "cloudy")["condition"], "cloudy")
        self.assertIsNone(period("rainy")["precipitation"])
        self.assertEqual(precipitation_label(None), "")
        self.assertEqual(precipitation_label(0.03), "<0,1 mm")
        self.assertEqual(precipitation_label(1), "1,0 mm")
        self.assertAlmostEqual(summarize([{"precipitation": 1.2, "precipitation_probability": 30},
                                          {"precipitation": 0.6}, {}])["precipitation"], 1.8)

    def test_daily_precipitation_column(self):
        days = [dict(day, templow=-28, temperature=-19) for day in self.data["daily"]]
        for day in days:
            day.pop("precipitation")
        for mono in (True, False):
            renderer = Dashboard(mono)
            before = renderer.render(dict(self.data, daily=days))
            dry = [dict(day, precipitation=0) for day in days]
            dry[1] = dict(days[1], precipitation_probability=75)
            self.assertEqual(renderer.render(dict(self.data, daily=dry)).tobytes(),
                             before.tobytes())
            wet = [dict(day, precipitation=mm) for day, mm in zip(days, [3.2, 123.4, 0.02])]
            after = renderer.render(dict(self.data, daily=wet))
            changes = ImageChops.difference(before, after)
            for i in range(3):
                y = 649 + 60*i
                area = (189, y-24, 284, y+5)
                self.assertIsNotNone(changes.crop(area).getbbox())
                changes.paste(0, area)
            self.assertIsNone(changes.getbbox())

    def test_forecast_column_bounds(self):
        for mono in (True, False):
            renderer = Dashboard(mono)
            renderer.period(75, local_time(self.data["now"]), {
                "templow": -28, "temperature": -19, "precipitation": 123.4,
                "condition": "lightning-rainy"})
            left, top, right, bottom = ImageChops.invert(renderer.image).getbbox()
            scale = renderer.image.width / SIZE[0]
            self.assertTrue(left >= 22*scale and right <= 128*scale)
            self.assertTrue(top > 400*scale and bottom < 600*scale)

    def test_midnight_and_forecast_rollover(self):
        before = local_time("2026-12-31T23:59+01:00")
        after = local_time("2026-12-31T23:00Z")
        self.assertEqual(date_label(before), "Čtvrtek 31. prosince")
        self.assertEqual(date_label(after), "Pátek 1. ledna")
        self.assertNotEqual(clock_image(before).tobytes(), clock_image(after).tobytes())
        data = {"hourly": [{"datetime": "2027-01-01T01:00+01:00", "temperature": -8}],
                "daily": [{"datetime": "2027-01-01", "temperature": 5}]}
        hours, days = forecast(data, before)
        self.assertEqual([dt.hour for dt, _ in hours], [18, 0, 6, 12])
        self.assertEqual(hours[0][1], {})
        self.assertEqual(hours[1][1]["temperature"], -8)
        self.assertEqual(days[0][1]["temperature"], 5)
        self.assertEqual(forecast(data, after)[0][0], hours[1])
        self.assertEqual(forecast(data, after)[1][0][0].day, 2)

    def test_prague_summer_time(self):
        for midnight, duration in (("2026-03-29T00:00+01:00", 5),
                                   ("2026-10-25T00:00+02:00", 7)):
            now = local_time(midnight)
            first = now.astimezone(timezone.utc)
            data = {"hourly": [{"datetime": (first + timedelta(hours=i)).isoformat(),
                                "temperature": i, "precipitation": 1}
                               for i in range(24)]}
            periods, _ = forecast(data, now)
            self.assertEqual([dt.hour for dt, _ in periods], [0, 6, 12, 18])
            self.assertEqual(periods[0][1]["precipitation"], duration)
            self.assertEqual(periods[1][1]["templow"], duration)
            self.assertEqual(periods[1][1]["precipitation"], 6)
            if duration == 7:
                # The first 02:00 has elapsed by the second 02:00.
                later = local_time("2026-10-25T02:20+01:00")
                self.assertEqual(forecast(data, later)[0][0][1]["precipitation"], 4)


if __name__ == "__main__":
    unittest.main()
