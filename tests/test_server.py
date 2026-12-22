import base64
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
import zlib
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from PIL import Image, ImageChops

from app.renderer.render import ROOT, local_time
from app.server import frames
from app.server.__main__ import handler
from app.server.source import Cache, HomeAssistant, SENSORS, MODES, precipitation, validate

BASE = Path(__file__).resolve().parents[1]
SAMPLE = json.loads((ROOT / "sample.json").read_text())
NOW = int(local_time(SAMPLE["now"]).timestamp())
TOKEN = "demo" * 8


def options():
    return dict({name: "sensor." + name for name in SENSORS}, weather="weather.house",
                mode="live", sensor_minutes=15, forecast_minutes=60, display_token=TOKEN)


class FakeHA(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("Authorization") != "Bearer internal":
            return self.send_error(401)
        if self.path.endswith("weather.house"):
            return self.send_json({"attributes":{"temperature_unit": "°C", "precipitation_unit": "mm"}})
        field = self.path.split(".")[-1]
        if field in self.server.down:
            return self.send_error(503)
        room, name = field.split("_")
        value = SAMPLE[room][name]
        unit = "%" if name == "humidity" else "°C"
        if field == "indoor_temperature":
            value, unit = value * 1.8 + 32, "°F"
        self.send_json({"state":str(value), "attributes":{"unit_of_measurement":unit}})

    def do_POST(self):
        if self.path != "/services/weather/get_forecasts?return_response":
            return self.send_error(400)
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        kind = request["type"]
        self.server.calls.append(kind)
        if kind in self.server.down:
            return self.send_error(503)
        self.send_json({"service_response": {request["entity_id"]: {
            "forecast": [{}] + SAMPLE[kind]}}})

    def send_json(self, data):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def log_message(self, *args):
        pass


class AppTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = options()
        self.ha = self.start(FakeHA)
        self.ha.down, self.ha.calls = set(), []
        api = HomeAssistant("internal", f"http://127.0.0.1:{self.ha.server_port}/")
        self.cache = Cache(self.config, api, Path(tmp.name)/"db.json")

    def start(self, cls, server=HTTPServer):
        http = server(("127.0.0.1", 0), cls)
        threading.Thread(target=http.serve_forever, args=(.02,), daemon=True).start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        return http

    def test_validate(self):
        validate(self.config)
        self.assertIs(self.config["partial_sensor_updates"], False)
        self.assertEqual(self.config["full_refresh_minutes"], 6)
        for override in [dict(weather="../config"), dict(mode="bad"), dict(display_token=""),
                         dict(partial_sensor_updates="false"), dict(full_refresh_minutes=1),
                         dict(full_refresh_minutes=31), dict(full_refresh_minutes=2.5)]:
            with self.assertRaises(ValueError):
                validate({**self.config, **override})

    def test_partial_refresh_negotiation(self):
        self.config.update(mode="mixed", sensor_minutes=5, partial_sensor_updates=True,
                           full_refresh_minutes=20)
        validate(self.config)
        self.cache.poll(NOW)
        http = self.start(handler(self.config, self.cache), ThreadingHTTPServer)

        def get(path, capable=False):
            headers = {"Authorization": "Bearer " + TOKEN}
            if capable:
                headers["X-WS-Refresh"] = "1"
            req = Request(f"http://127.0.0.1:{http.server_port}/"+path, headers=headers)
            with urlopen(req, timeout=3) as response:
                return response.headers, response.read()

        with patch("app.server.__main__.time.time", return_value=NOW):
            state = json.loads(get("health")[1])
            self.assertTrue(state["partial_sensor_updates"])
            self.assertEqual((state["sensor_minutes"], state["full_refresh_minutes"]), (5, 20))
            old_headers, old_packet = get("frame.bin")
            headers, packet = get("frame.bin", True)
            preview = Image.open(io.BytesIO(get("preview.png")[1]))
            self.assertNotIn("X-WS-Full-Minutes", old_headers)
            self.assertEqual(headers["X-WS-Partial-Sensors"], "1")
            self.assertEqual(headers["X-WS-Full-Minutes"], "20")
            self.assertEqual(len(packet), 96020)
            self.assertEqual(packet, frames.packed(preview.transpose(Image.Transpose.ROTATE_90),
                                                   "mixed", 5, NOW))
            with Image.open(BASE / "output/gray4-ccw.png") as original:
                self.assertEqual(old_packet, frames.packed(original, "mixed", 5, NOW))
            self.assertNotEqual(old_packet, packet)
            self.config.update(partial_sensor_updates=False)
            headers, disabled = get("frame.bin", True)
            self.assertEqual(headers["X-WS-Partial-Sensors"], "0")
            self.assertEqual(disabled, old_packet)
            self.config.update(mode="gray4", partial_sensor_updates=True)
            headers, snapshot = get("frame.bin", True)
            self.assertNotIn("X-WS-Partial-Sensors", headers)
            self.assertEqual(snapshot, get("frame.bin")[1])

    def test_five_minute_sensor_poll(self):
        self.config.update(sensor_minutes=5)
        with patch.object(self.cache.api, "read", wraps=self.cache.api.read) as read:
            start = NOW//3600*3600
            self.cache.poll(start)
            self.cache.poll(start+284)
            self.assertEqual(read.call_count, 6)
            self.cache.poll(start+285)
            self.assertEqual(read.call_count, 10)
            self.assertEqual(self.ha.calls, ["hourly", "daily"])

    def test_precipitation_units_and_missing_values(self):
        self.assertAlmostEqual(precipitation({"precipitation": "0.5"}, "in")["precipitation"], 12.7)
        for value in (None, float("nan"), -2, "unknown", float("inf")):
            row = dict(precipitation=value, precipitation_probability=45)
            self.assertEqual(precipitation(row, "mm"), {"precipitation_probability": 45})
        self.assertEqual(precipitation(dict(precipitation=0, precipitation_probability=110), "mm"),
                         {"precipitation": 0})

    def test_mixed_forecast_end_to_end(self):
        self.config.update(mode="mixed", sensor_minutes=20)
        self.cache.poll(NOW)
        data, missing, stale = Cache(self.config, self.cache.api, self.cache.path).snapshot(NOW)
        self.assertFalse(missing or stale)
        self.assertEqual(data["hourly"], SAMPLE["hourly"])
        self.assertEqual(data["daily"], [
            dict(day, datetime=local_time(day["datetime"]).isoformat()) for day in SAMPLE["daily"]
        ])
        http = self.start(handler(self.config, self.cache), ThreadingHTTPServer)
        def get(path):
            req = Request(f"http://127.0.0.1:{http.server_port}/"+path,
                          headers={"Authorization":"Bearer "+TOKEN})
            with urlopen(req, timeout=3) as response:
                return response.read()
        with patch("app.server.__main__.time.time", return_value=NOW):
            health = json.loads(get("health"))
            self.assertEqual((health["mode"], health["sensor_minutes"]), ("mixed", 20))
            preview = Image.open(io.BytesIO(get("preview.png")))
            panel = Image.open(io.BytesIO(get("display.png")))
            packet = get("frame.bin")
        for image, name in [(preview, "portrait"), (panel, "ccw")]:
            with Image.open(BASE / f"output/gray4-{name}.png") as expected:
                self.assertEqual(image.tobytes(), expected.tobytes())
        self.assertEqual(len(packet), 96020)
        self.assertEqual(packet, frames.packed(panel, "mixed", 20, NOW))

    def test_poll_caching_failure_recovery(self):
        self.cache.poll(NOW)
        data, missing, stale = self.cache.snapshot(NOW)
        self.assertAlmostEqual(data["indoor"]["temperature"],22.4)
        self.assertFalse(missing or stale)
        self.assertEqual(len(data["daily"]), 3)
        self.ha.down.add("outdoor_humidity")
        with self.assertLogs(level="WARNING") as warning:
            self.cache.poll(NOW + 900)
        self.assertIn("HTTP 503", warning.output[0])
        self.assertEqual(self.ha.calls, ["hourly", "daily"])
        self.assertIn("outdoor_humidity", self.cache.snapshot(NOW+900)[2])
        self.assertIn("outdoor_humidity", self.cache.snapshot(NOW+3601)[1])
        self.ha.down = {"daily"}
        self.cache.poll(NOW+3601)
        data, missing, stale = self.cache.snapshot(NOW+3601)
        self.assertEqual(stale, ["daily"])
        self.assertEqual(data["outdoor"]["humidity"], 86)
        restored = Cache(self.config, self.cache.api, self.cache.path)
        self.assertEqual(restored.snapshot(NOW+3602)[0]["outdoor"], data["outdoor"])
        self.config["indoor_temperature"] = "sensor.different"
        self.assertIn("indoor_temperature", restored.snapshot(NOW+3602)[1])

    def test_http(self):
        import time
        http = self.start(handler(self.config, self.cache), ThreadingHTTPServer)
        def get(path, auth="Bearer "+TOKEN):
            req = Request(f"http://127.0.0.1:{http.server_port}/"+path, headers={"Authorization":auth})
            with urlopen(req, timeout=3) as response:
                return response.read()
        for path, auth, status in [("frame.bin","",401), ("health","Bearer "+TOKEN,503),
                                   ("frame.bin?token="+TOKEN,"",404)]:
            with self.assertRaises(HTTPError) as err:
                get(path, auth)
            self.assertEqual(err.exception.code, status)
        self.cache.poll(int(time.time()))
        basic = "Basic "+base64.b64encode(("display:"+TOKEN).encode()).decode()
        self.assertTrue(json.loads(get("health", basic))["ready"])
        for path, size in [("preview.png",(480,800)),("display.png",(800,480))]:
            self.assertEqual(Image.open(io.BytesIO(get(path))).size,size)
        self.assertEqual(len(get("frame.bin")),48020)
        self.config.update(mode="gray4", sensor_minutes=15)
        health=json.loads(get("health", basic))
        self.assertEqual((health["mode"],health["sensor_minutes"]),("gray4",15))
        packet=get("frame.bin")
        self.assertEqual(len(packet),96020)
        magic, mode, minutes, _, _, length, crc=frames.HEADER.unpack_from(packet)
        self.assertEqual((magic,mode,minutes,length,crc),
                         (b"WST1",2,15,96000,zlib.crc32(packet[20:])))


@unittest.skipUnless(shutil.which("g++"), "C++ compiler unavailable")
class TransportTests(unittest.TestCase):
    def test_sensor_reference_and_next_plane(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = str(Path(tmp)/"sensors")
            subprocess.run(["g++", "-std=c++11", "-I", str(BASE/"firmware/include"),
                            str(BASE/"tests/check_sensors.cpp"), "-o", exe], check=True)
            new = dict(SAMPLE, now="2026-12-22T07:43:00+01:00",
                       indoor={"temperature": -19.8, "humidity": 100},
                       outdoor={"temperature": 0.1, "humidity": 5})
            for mode in ("mixed", "live", "pattern"):
                def packet(image):
                    return frames.packed(image.transpose(Image.Transpose.ROTATE_90), mode, 5, NOW)

                def mono(image):
                    panel = image.transpose(Image.Transpose.ROTATE_90)
                    return panel.convert("1", dither=Image.Dither.NONE).tobytes()

                a, b = [frames.render(snapshot, mode, False, True) for snapshot in (SAMPLE, new)]
                if mode == "mixed":
                    original = frames.render(SAMPLE, mode, False)
                    diff = ImageChops.difference(original, a)
                    for box in frames.SENSOR_BOXES:
                        self.assertEqual({v for _, v in a.crop(box).getcolors()}, {0, 255})
                        self.assertIsNotNone(diff.crop(box).getbbox())
                        diff.paste(0, box)
                    self.assertIsNone(diff.getbbox())
                    self.assertEqual({v for _, v in a.getcolors()}, {0, 85, 170, 255})
                    # Grayscale sensor edges from the previous release require a full refresh.
                    result = subprocess.run([exe], input=packet(original)+packet(b))
                    self.assertEqual(result.returncode, 2)

                pair = packet(a) + packet(b)
                self.assertEqual(subprocess.check_output([exe], input=pair), mono(a)+mono(b))
                broken = bytearray(pair)
                broken[66] ^= 1
                self.assertEqual(subprocess.run([exe], input=broken).returncode, 1)
                # Date, center divider, forecast and last byte of frame must all veto partial.
                for pos in [(100, 160), (240, 300), (75, 460), (0, 799)]:
                    changed = b.copy()
                    changed.putpixel(pos, 0 if changed.getpixel(pos) else 255)
                    self.assertEqual(subprocess.run([exe], input=packet(a)+packet(changed)).returncode, 2)

    def test_firmware_pixel_equivalence(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = str(Path(tmp)/"decode")
            subprocess.run(["g++", "-std=c++11","-I",str(BASE/"firmware/include"),
                            str(BASE/"tests/check_frame.cpp"),"-o",exe],check=True)
            for mode in MODES:
                data = frames.render(SAMPLE, mode, False).transpose(Image.Transpose.ROTATE_90)
                packet = frames.packed(data, mode, 15, NOW)
                if mode == "live":
                    self.assertEqual(data.tobytes(), Image.open(BASE/"output/bw-ccw.png").tobytes())
                if mode == "mixed":
                    self.assertEqual(data.tobytes(), Image.open(BASE/"output/gray4-ccw.png").tobytes())
                for hm in ("0742","0000","1111","1859","2359"):
                    snapshot = dict(SAMPLE, now=f"2026-12-22T{hm[:2]}:{hm[2:]}:00+01:00")
                    expected = data.copy()
                    window = frames.render(snapshot,mode,False).transpose(
                        Image.Transpose.ROTATE_90).crop(frames.PANEL_CLOCK)
                    expected.paste(window, frames.PANEL_CLOCK)
                    bitmap = subprocess.check_output([exe,hm],input=packet)
                    if len(bitmap)==96000:
                        result = bytes(85*((b>>s)&3) for b in bitmap for s in (6,4,2,0))
                        mono = subprocess.check_output([exe,hm,"mono"],input=packet)
                        self.assertEqual(mono, expected.convert("1",dither=Image.Dither.NONE).tobytes())
                    else:
                        result = bitmap
                    self.assertEqual(result, expected.tobytes(), f"{mode} {hm}")
                for broken in (packet[:-1],packet[:-1]+bytes([packet[-1]^1]),b"!" + packet[1:]):
                    self.assertNotEqual(subprocess.run([exe,"0742"],input=broken).returncode,0)

    def test_schedule_for_24_hours(self):
        self.run_check("schedule")

    def test_fragmented_frame_and_retry(self):
        self.run_check("receive")

    def test_battery_median_and_divider(self):
        self.run_check("battery")

    def run_check(self, name):
        with tempfile.TemporaryDirectory() as tmp:
            exe = str(Path(tmp)/name)
            subprocess.run(["g++", "-std=c++11","-I",str(BASE/"firmware/include"),
                            str(BASE/f"tests/check_{name}.cpp"),"-o",exe],check=True)
            subprocess.run([exe], check=True)


class USBTests(unittest.TestCase):
    def test_follow_across_sleep(self):
        try:
            from tools import monitor
        except ImportError:
            self.skipTest("pyserial unavailable")
        with patch.object(monitor.serial, "Serial") as port, patch("builtins.print") as output, \
             patch.object(monitor.time, "sleep"):
            port.return_value.__enter__.return_value.readline.side_effect = [
                b"boot\n", b"WS sleep 59 seconds\n", monitor.serial.SerialException("disconnect"),
                b"WS mode 3, 1045, partial reason=clock+sensors\n", KeyboardInterrupt()]
            with self.assertRaises(KeyboardInterrupt):
                monitor.monitor("/dev/ttyACM1", follow=True)
            self.assertEqual(port.call_count, 2)
            self.assertIn("clock+sensors", str(output.call_args_list))
            self.assertNotIn("Tap RESET", str(output.call_args_list))

    def test_setup_only_sends_credentials_on_ready(self):
        from tools.provision import provision, payload
        from unittest.mock import Mock, patch
        packet = payload("192.168.1.50", "Home", "wifi-test", TOKEN, 8099)
        link = Mock()
        link.readline.side_effect = [b"boot\n", b"READY\r\n", b"SAVED\r\n"]
        with patch("builtins.print"):
            provision(link, packet)
        self.assertEqual([call.args[0] for call in link.write.call_args_list],
                         [b"WEATHER1\n", packet[:48], packet[48:]])
        self.assertEqual(packet.decode().splitlines(), [
            "Home", "wifi-test", "http://192.168.1.50:8099/frame.bin", TOKEN])
        for address, password in [("203.0.113.1", "wifi"), ("192.168.1.50","a\nb")]:
            with self.assertRaises(ValueError):
                payload(address, "Home", password, TOKEN, 8099)

    def test_fragmented_responses_and_empty_reads(self):
        from tools.provision import provision
        from unittest.mock import Mock, patch
        link = Mock()
        link.readline.side_effect = [b"boot\n", b"starting\n", b"RE", b"", b"ADY\r\n",
                                     b"", b"diagnostic\n", b"SAV", b"", b"ED\r\n"]
        with patch("builtins.print"):
            provision(link, b"example")
        self.assertEqual([x.args[0] for x in link.write.call_args_list], [b"WEATHER1\n", b"example"])

    def test_terminal_failures_never_replay_or_print_secrets(self):
        from tools.provision import provision
        from unittest.mock import Mock, patch
        for message, reason in [(b"INVALID\n", "INVALID"), (b"READY\n", "Another"),
                                (OSError("reset"), "disconnected")]:
            link = Mock()
            link.readline.side_effect = [b"READY\n", TOKEN.encode()+b"\n", message]
            with patch("builtins.print") as out, self.assertRaisesRegex(RuntimeError, reason):
                provision(link, TOKEN.encode())
            self.assertEqual(link.write.call_count, 2)
            self.assertNotIn(TOKEN, str(out.call_args_list))

    def test_reconnect_after_reset(self):
        from tools.provision import connect
        from unittest.mock import MagicMock, Mock, patch
        try:
            import serial
        except ImportError:
            self.skipTest("pyserial unavailable")
        old = Mock(device="/dev/ttyACM1", serial_number="123", vid=1, pid=2)
        new = Mock(device="/dev/ttyACM2", serial_number="123", vid=1, pid=2)
        other = Mock(device="/dev/ttyACM1", serial_number="456", vid=1, pid=2)
        link = MagicMock()
        link.__enter__.return_value = link
        link.readline.side_effect = [b"READY\n", b"SAVED\n"]
        with patch("tools.provision.time.sleep"), patch("builtins.print"), \
             patch("serial.tools.list_ports.comports", side_effect=[[old], [old], [], [other, new]]), \
             patch("serial.Serial", side_effect=[serial.SerialException("disconnect"), link]) as port:
            connect(old.device, b"example")
        self.assertEqual([call.args[0] for call in port.call_args_list], [old.device, new.device])
