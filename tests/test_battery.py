import json
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app.server.__main__ import handler
from app.server.battery import BatteryMonitor, STATE_TOPIC, percentage
from app.server.source import HomeAssistant, validate
from tests.test_server import NOW, SAMPLE, TOKEN, options


class BatteryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "battery.json"
        self.config = dict(options(), sensor_minutes=5, battery_reporting=True)
        validate(self.config)
        self.api = Mock()
        self.monitor = BatteryMonitor(self.config, self.api, self.path)

    def test_curve_and_options(self):
        self.assertEqual([percentage(v) for v in (2900, 3300, 3600, 3700, 3750,
                                                  3800, 3900, 4000, 4200, 4300)],
                         [0, 0, 10, 20, 35, 50, 65, 80, 100, 100])
        legacy = options()
        validate(legacy)
        self.assertFalse(legacy["battery_reporting"])
        self.assertFalse(legacy["debug_display"])
        for override in (dict(battery_reporting="true"), dict(battery_low_percent=-1),
                         dict(battery_low_percent=30), dict(battery_recovery_percent=101),
                         dict(mqtt_discovery_prefix="bad/#"), dict(debug_display="false")):
            with self.assertRaises(ValueError):
                validate({**legacy, **override})

    def test_invalid_missing_stale_and_duplicate(self):
        m = self.monitor
        for mv in ("", "0", "nan", "-200", "2499", "4501", "3700.1", "٣٧٠٠"):
            m.receive(mv, "a"*16, NOW)
        m.receive("3400", "", NOW)
        self.assertIsNone(m.health(NOW)["voltage"])
        m.receive("3700", "a"*16, NOW)
        m.receive("3400", "a"*16, NOW+5)
        self.assertFalse(m.health(NOW+5)["low"])
        self.assertEqual(m.health(NOW+5)["voltage"], 3.7)
        self.assertFalse(m.health(NOW+899)["stale"])
        self.assertTrue(m.health(NOW+900)["stale"])
        m.receive("3660", "b"*16, NOW+901)
        self.assertFalse(m.health(NOW+901)["low"])
        m.receive("3910", "c"*16, NOW+1201)
        m.receive("3660", "d"*16, NOW+1501)
        self.assertFalse(m.health(NOW+1501)["low"])

    def test_alert_hysteresis_restart_and_retries(self):
        m = self.monitor
        m.receive("3700", "1"*16, NOW)
        m.process(NOW)
        m = BatteryMonitor(self.config, self.api, self.path)
        m.receive("3700", "1"*16, NOW+1)
        self.assertFalse(m.health(NOW+1)["low"])
        m.receive("3680", "2"*16, NOW+300)
        self.api.request.side_effect = TimeoutError()
        with self.assertLogs(level="WARNING"):
            m.process(NOW+300)
        self.assertTrue(m.health(NOW+300)["notification_pending"])
        m = BatteryMonitor(self.config, self.api, self.path)
        self.api.request.side_effect = None
        self.api.request.reset_mock()
        m.process(NOW+302)
        m.process(NOW+304)
        self.assertFalse(m.health(NOW+304)["notification_pending"])
        m = BatteryMonitor(self.config, self.api, self.path)
        for i, mv in enumerate(("3690", "3720", "3734"), start=3):
            m.receive(mv, str(i)*16, NOW+i*300)
            m.process(NOW+i*300)
            self.assertEqual(m.health(NOW+i*300)["low"], i < 5)
        alerts = [c.args for c in self.api.request.call_args_list if "notification" in c.args[0]]
        self.assertEqual([path for path, _ in alerts],
                         ["services/persistent_notification/create",
                          "services/persistent_notification/dismiss"])
        self.assertIn("18 %", alerts[0][1]["message"])
        self.assertIn("3,68 V", alerts[0][1]["message"])
        self.assertEqual(alerts[0][1]["notification_id"], alerts[1][1]["notification_id"])

    def test_discovery_state_expiry_and_recovery(self):
        m = BatteryMonitor(dict(self.config, mqtt_discovery_prefix="ha", sensor_minutes=20),
                           self.api, self.path)
        m.receive("3870", "a"*16, NOW)
        m.process(NOW)
        path, config = self.api.request.call_args.args
        self.assertEqual(path, "services/mqtt/publish")
        self.assertTrue(config["retain"])
        self.assertEqual(config["topic"], "ha/device/weather_station_espink/config")
        payload = json.loads(config["payload"])
        self.assertEqual(payload["state_topic"], STATE_TOPIC)
        self.assertEqual(payload["device"]["name"], "Weather Station ESPink")
        entities = payload["components"].values()
        self.assertEqual({e["default_entity_id"] for e in entities},
                         {"sensor.espink_battery_voltage", "sensor.espink_battery",
                          "binary_sensor.espink_battery_low"})
        self.assertTrue(all(e["expire_after"] == 3600 for e in entities))
        self.api.request.side_effect = TimeoutError()
        with self.assertLogs(level="WARNING"):
            m.process(NOW+3)
        self.assertEqual(m.health(NOW+3)["mqtt_status"], "error")
        self.api.request.side_effect = None
        m.process(NOW+33)
        m.process(NOW+36)
        state = self.api.request.call_args.args[1]
        self.assertFalse(state["retain"])
        self.assertEqual(state["topic"], STATE_TOPIC)
        self.assertEqual(json.loads(state["payload"]),
                         dict(voltage=3.87, percentage=60, low="OFF"))
        self.assertEqual(m.health(NOW+36)["mqtt_status"], "published")
        self.api.request.reset_mock()
        m.process(NOW+3601)
        self.api.request.assert_not_called()
        self.assertTrue(m.health(NOW+3601)["stale"])

    def test_no_mqtt_dependency_for_alerts(self):
        def fail_mqtt(path, body):
            if path == "services/mqtt/publish":
                raise OSError()
        self.api.request.side_effect = fail_mqtt
        m = self.monitor
        m.receive("3650", "1"*16, NOW)
        m.receive("3650", "2"*16, NOW+300)
        with self.assertLogs(level="WARNING"):
            m.process(NOW+300)
        self.assertFalse(m.health(NOW+300)["notification_pending"])
        self.assertEqual(m.health(NOW+300)["mqtt_status"], "error")

    def start(self, cls):
        http = ThreadingHTTPServer(("127.0.0.1", 0), cls)
        threading.Thread(target=http.serve_forever, args=(.02,), daemon=True).start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        return f"http://127.0.0.1:{http.server_port}/"

    def test_display_debug(self):
        config = dict(self.config, debug_display=True, mode="mixed")
        battery = BatteryMonitor(config, self.api, self.path)
        cache = Mock()
        cache.snapshot.return_value = (SAMPLE, [], [])
        base = self.start(handler(config, cache, battery))
        sample_id = "1234567890abcdef"
        report = {"X-WS-Battery-MV": "3900", "X-WS-Battery-ID": sample_id}

        def get(path="frame.bin", headers=None, token=TOKEN):
            req = Request(base+path, headers={"Authorization": "Bearer "+token, **(headers or {})})
            with urlopen(req, timeout=3) as res:
                return res.read()

        def last():
            return json.loads(get("health"))["last_frame"]

        with patch("app.server.__main__.time.time", return_value=NOW), self.assertLogs(level="INFO") as logs:
            get("preview.png", report)
            with self.assertRaises(HTTPError) as err:
                get(headers=report, token="wrong-secret")
            self.assertEqual(err.exception.code, 401)
            self.assertIsNone(last())
            expected = get()
            self.assertEqual(last()["battery_status"], "missing")
            self.assertEqual(get(headers=report), expected)
            frame = last()
            self.assertEqual(frame["battery_status"], "accepted")
            self.assertEqual((frame["voltage"], frame["percentage"]), (3.9, 65))
            self.assertEqual(frame["frame_bytes"], 96020)
            self.assertNotIn(sample_id, str(frame))
            battery.process(NOW)
            battery.process(NOW+2)
            get(headers=report)
            self.assertEqual(last()["battery_status"], "duplicate")
            get(headers={**report, "X-WS-Battery-ID": "invalid-secret"})
            self.assertEqual(last()["battery_status"], "invalid_id")
            get(headers={**report, "X-WS-Battery-MV": "bad-secret"})
            self.assertEqual(last()["battery_status"], "invalid_voltage")
            cache.snapshot.return_value = (SAMPLE, ["missing"]*6, [])
            with self.assertRaises(HTTPError) as err:
                get()
            self.assertEqual(err.exception.code, 503)
        lines = "\n".join(logs.output)
        for expected in ("HTTP=401", "HTTP=503", "from=127.0.0.1", "battery=duplicate",
                         "battery=accepted voltage=3.900V estimated=65%", "MQTT state sent"):
            self.assertIn(expected, lines)
        for secret in (TOKEN, sample_id, "wrong-secret", "bad-secret", "invalid-secret", "Bearer"):
            self.assertNotIn(secret, lines)

    def test_debug_independent_of_mqtt(self):
        cache = Mock()
        cache.snapshot.return_value = (SAMPLE, [], [])
        for debug in (False, True):
            config = dict(self.config, battery_reporting=False, debug_display=debug)
            base = self.start(handler(config, cache))
            headers = {"Authorization": "Bearer "+TOKEN, "X-WS-Battery-MV": "3700",
                       "X-WS-Battery-ID": "1"*16}
            with self.assertLogs(level="INFO") if debug else self.assertNoLogs(level="INFO"):
                with urlopen(Request(base+"frame.bin", headers=headers), timeout=3) as response:
                    self.assertEqual(len(response.read()), 48020)
                with urlopen(Request(base+"health", headers=headers), timeout=3) as response:
                    health = json.load(response)
            self.assertEqual(health["battery"], {"enabled": False})
            if debug:
                self.assertEqual(health["last_frame"]["battery_status"], "reporting_off")
                self.assertEqual(health["last_frame"]["voltage"], 3.7)
            else:
                self.assertNotIn("last_frame", health)

    def test_frame_auth_legacy_and_blocked_mqtt(self):
        started, release = threading.Event(), threading.Event()
        requests = []

        class FakeSupervisor(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append((self.path, self.headers.get("Authorization"), body))
                started.set()
                release.wait(4)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"[]")

            def log_message(self, *args):
                pass

        m = BatteryMonitor(self.config, HomeAssistant("internal", self.start(FakeSupervisor)),
                           self.path)
        cache = Mock()
        cache.snapshot.return_value = (SAMPLE, [], [])
        base = self.start(handler(self.config, cache, m))
        params = {"X-WS-Battery-MV": "3900", "X-WS-Battery-ID": "b"*16}

        def get(path, headers=None, auth=TOKEN):
            req = Request(base+path, headers={"Authorization": "Bearer "+auth, **(headers or {})})
            with urlopen(req, timeout=2) as res:
                return res.read()

        with patch("app.server.__main__.time.time", return_value=NOW):
            old = get("frame.bin")
            with self.assertRaises(HTTPError) as err:
                get("frame.bin", params, "bad")
            self.assertEqual(err.exception.code, 401)
            self.assertIsNone(json.loads(get("health", params))["battery"]["voltage"])
            worker = threading.Thread(target=m.process, args=(NOW,))
            worker.start()
            try:
                self.assertTrue(started.wait(1))
                self.assertEqual(get("frame.bin", params), old)
                self.assertEqual(get("frame.bin", params), old)
                health = json.loads(get("health"))["battery"]
                self.assertEqual(health["voltage"], 3.9)
                self.assertFalse(health["low"])
            finally:
                release.set()
                worker.join(3)
            m.process(NOW+3)
        self.assertEqual(len(requests), 2)
        for path, auth, payload in requests:
            self.assertEqual((path, auth), ("/services/mqtt/publish", "Bearer internal"))
            self.assertNotIn(TOKEN, str(payload))
        self.assertEqual(requests[1][2]["topic"], STATE_TOPIC)
