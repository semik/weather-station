"""Small LAN-only image server. Never forward a client URL to Supervisor."""
import base64
import hmac
import json
import logging
import os
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image

from app.renderer.render import PRAGUE
from . import frames
from .battery import BatteryMonitor, parse_report, percentage
from .source import Cache, HomeAssistant, validate


def handler(config, cache, battery=None):
    token = config["display_token"]
    basic = base64.b64encode(("display:" + token).encode()).decode()
    render_lock = threading.Lock()
    debug = config.get("debug_display", False)
    last_frame = None

    class Handler(BaseHTTPRequestHandler):
        timeout = 5

        def log_message(self, fmt, *args):
            # Neither request paths nor credentials belong in the app log.
            pass

        def log_frame(self, now, report, code, size):
            nonlocal last_frame
            status, mv = report
            seen = datetime.fromtimestamp(now, PRAGUE).isoformat()
            level = percentage(mv) if mv is not None else None
            # Replace the entire snapshot so concurrent health requests see one request.
            last_frame = dict(received_at=seen, http_status=code, frame_bytes=size,
                              battery_status=status, voltage=mv / 1000 if mv else None,
                              percentage=level)
            reading = f" voltage={mv/1000:.3f}V estimated={level}%" if mv else ""
            logging.info("Display frame %s from=%s HTTP=%d bytes=%d mode=%s battery=%s%s",
                         seen, self.client_address[0], code, size, config["mode"], status, reading)

        def reply(self, code, body=b"", content_type="text/plain", headers=()):
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for name, value in headers:
                self.send_header(name, value)
            if code == 401:
                self.send_header("WWW-Authenticate", 'Basic realm="Weather Station"')
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path not in ("/preview.png", "/display.png", "/frame.bin", "/health"):
                return self.reply(404)
            auth = self.headers.get("Authorization", "").encode()
            if not (hmac.compare_digest(auth, ("Bearer " + token).encode()) or
                    hmac.compare_digest(auth, ("Basic " + basic).encode())):
                if debug and self.path == "/frame.bin":
                    logging.info("Display frame from=%s HTTP=401 authentication failed",
                                 self.client_address[0])
                return self.reply(401)
            now = int(time.time())
            report = None
            if self.path == "/frame.bin" and (battery or debug):
                value = self.headers.get("X-WS-Battery-MV", "")
                sample_id = self.headers.get("X-WS-Battery-ID", "")
                if battery:
                    report = battery.receive(value, sample_id, now)
                else:
                    status, mv = parse_report(value, sample_id)
                    report = ("reporting_off" if mv else status, mv)
            data, missing, stale = cache.snapshot(now)
            ready = len(missing) < 6
            mode = config["mode"]
            partial = config.get("partial_sensor_updates", False)
            minutes = config.get("full_refresh_minutes", 6)
            if self.path == "/health":
                state = dict(ready=ready, missing=missing, stale=stale, mode=mode,
                             sensor_minutes=config["sensor_minutes"],
                             partial_sensor_updates=partial, full_refresh_minutes=minutes)
                state["battery"] = battery.health(now) if battery else {"enabled": False}
                state["debug_display"] = debug
                if debug:
                    state["last_frame"] = last_frame
                return self.reply(200 if ready else 503, json.dumps(state).encode(),
                                  "application/json")
            if not ready:
                if debug and report:
                    self.log_frame(now, report, 503, 0)
                return self.reply(503, b"Waiting for Home Assistant data")
            # Legacy clients receive the original WST1 image, including gray text edges.
            capable = self.headers.get("X-WS-Refresh") == "1"
            preview = self.path != "/frame.bin"
            # The renderer shares cached font objects. Keep client I/O outside the lock.
            with render_lock:
                image = frames.render(data, mode, bool(missing or stale),
                                      partial and (preview or capable))
            if self.path == "/preview.png":
                return self.reply(200, frames.png(image), "image/png")
            panel = image.transpose(Image.Transpose.ROTATE_90)
            if self.path == "/display.png":
                return self.reply(200, frames.png(panel), "image/png")
            payload = frames.packed(panel, mode, config["sensor_minutes"], now)
            if debug:
                self.log_frame(now, report, 200, len(payload))
            headers = ()
            if capable and mode != "gray4":
                headers = (("X-WS-Partial-Sensors", "1" if partial else "0"),
                           ("X-WS-Full-Minutes", str(minutes)))
            # Allow the ESPink time to drain its receive window. Keep the
            # shorter request timeout for idle browsers and unauthenticated clients.
            self.connection.settimeout(25)
            try:
                self.reply(200, payload, "application/octet-stream", headers)
            except (TimeoutError, ConnectionError) as exc:
                logging.warning("Frame send interrupted (%s, mode %s, expected %d bytes)",
                                type(exc).__name__, mode, len(payload))

    return Handler


def main():
    config = json.loads(Path("/data/options.json").read_text())
    validate(config)
    logging.basicConfig(level=logging.INFO)
    api = HomeAssistant(os.environ["SUPERVISOR_TOKEN"])
    cache = Cache(config, api, "/data/weather.json")
    threading.Thread(target=cache.run, daemon=True).start()
    battery = None
    if config["battery_reporting"]:
        battery = BatteryMonitor(config, api, "/data/battery.json")
        threading.Thread(target=battery.run, daemon=True).start()
    logging.info("Weather Station on port 8099, mode %s, sensor_minutes=%d, "
                 "partial_sensor_updates=%s, full_refresh_minutes=%d, "
                 "battery_reporting=%s, debug_display=%s",
                 config["mode"], config["sensor_minutes"], config["partial_sensor_updates"],
                 config["full_refresh_minutes"], config["battery_reporting"], config["debug_display"])
    with ThreadingHTTPServer(("0.0.0.0", 8099), handler(config, cache, battery)) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
