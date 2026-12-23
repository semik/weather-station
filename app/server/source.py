"""Read selected entities via Home Assistant Supervisor, independently caching each."""
import json
import logging
import math
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app.renderer.render import local_time, PRAGUE

SENSORS = ("indoor_temperature", "indoor_humidity", "outdoor_temperature", "outdoor_humidity")
FORECASTS = ("hourly", "daily")
MODES = ("live", "pattern", "gray4", "mixed")


def validate(config):
    # Older installs can have an options.json without these keys.
    config.setdefault("partial_sensor_updates", False)
    config.setdefault("full_refresh_minutes", 6)
    config.setdefault("battery_reporting", False)
    if not isinstance(config.setdefault("debug_display", False), bool):
        raise ValueError("Invalid debug_display")
    low = config.setdefault("battery_low_percent", 20)
    recovery = config.setdefault("battery_recovery_percent", 30)
    prefix = config.setdefault("mqtt_discovery_prefix", "homeassistant")
    if not isinstance(config["battery_reporting"], bool):
        raise ValueError("Invalid battery_reporting")
    if type(low) is not int or type(recovery) is not int or not 0 <= low < recovery <= 100:
        raise ValueError("Set the battery recovery percentage above the low threshold")
    if not isinstance(prefix, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,128}", prefix):
        raise ValueError("Invalid MQTT discovery prefix")
    if not isinstance(config["partial_sensor_updates"], bool):
        raise ValueError("Invalid partial_sensor_updates")
    if type(config["full_refresh_minutes"]) is not int or not 2 <= config["full_refresh_minutes"] <= 30:
        raise ValueError("Invalid full_refresh_minutes")
    for name in (*SENSORS, "weather"):
        domain = "weather" if name == "weather" else "sensor"
        if not re.fullmatch(domain + r"\.[a-z0-9_]+", config[name]):
            raise ValueError(f"Check the {name} entity ID")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{24,96}", config["display_token"]):
        raise ValueError("Set display_token to 24–96 letters, digits, hyphens or underscores")
    if config["mode"] not in MODES:
        raise ValueError("Invalid mode")
    if not (1 <= config["sensor_minutes"] <= 60 and 15 <= config["forecast_minutes"] <= 360):
        raise ValueError("Invalid interval")


class HomeAssistant:
    def __init__(self, token, base="http://supervisor/core/api/"):
        self.base = base
        self.token = token

    def request(self, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = Request(self.base + path, data=data, headers={
            "Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        with urlopen(req, timeout=5) as response:
            return json.load(response)

    def read(self, name, entity):
        if name in FORECASTS:
            result = self.request("services/weather/get_forecasts?return_response",
                                  {"entity_id": entity, "type": name})
            rows = result["service_response"][entity]["forecast"]
            attributes = self.request("states/" + entity)["attributes"]
            unit = attributes.get("temperature_unit")
            clean = []
            for row in rows:
                try:
                    when = local_time(row["datetime"])
                    entry = {"datetime": when.isoformat(), "condition": row.get("condition")}
                    for key in ("temperature", "templow"):
                        if row.get(key) is not None:
                            entry[key] = numeric(row[key], unit)
                    if "temperature" in entry:
                        entry.update(precipitation(row, attributes.get("precipitation_unit")))
                        clean.append(entry)
                except (KeyError, TypeError, ValueError):
                    continue
            if not clean:
                raise ValueError("Empty forecast")
            return clean
        data = self.request("states/" + entity)
        return numeric(data["state"], data["attributes"].get("unit_of_measurement"),
                       name.endswith("humidity"))


def precipitation(row, unit):
    """Keep optional precipitation fields independent of temperature and each other."""
    result = {}
    for key in ("precipitation", "precipitation_probability"):
        try:
            value = float(row.get(key))
        except (ValueError, TypeError):
            continue
        if key == "precipitation":
            # Legacy metric sources may omit the unit.
            if unit in ("in", "inches"):
                value *= 25.4
            elif unit not in (None, "mm"):
                continue
        elif value > 100:
            continue
        if math.isfinite(value) and value >= 0:
            result[key] = value
    return result


def numeric(value, unit, humidity=False):
    n = float(value)
    if humidity:
        if unit not in ("%", None) or not 0 <= n <= 100:
            raise ValueError("Invalid humidity")
    else:
        if unit in ("°F", "F"):
            n = (n - 32) / 1.8
        elif unit not in ("°C", "C", None):
            raise ValueError("Invalid temperature unit")
        if not -100 <= n <= 100:
            raise ValueError("Invalid temperature")
    return n


class Cache:
    def __init__(self, config, api, path):
        self.config, self.api, self.path = config, api, Path(path)
        self.lock = threading.Lock()
        try:
            self.data = json.loads(self.path.read_text())
            if not isinstance(self.data, dict):
                self.data = {}
        except (OSError, ValueError):
            self.data = {}
        self.failed = set()
        self.next_poll = {}

    def entity(self, key):
        return self.config["weather" if key in FORECASTS else key]

    def period(self, key):
        return 60 * self.config["forecast_minutes" if key in FORECASTS else "sensor_minutes"]

    def poll(self, now):
        changed = False
        for key in (*SENSORS, *FORECASTS):
            if now < self.next_poll.get(key, 0):
                continue
            entity = self.entity(key)
            try:
                value = self.api.read(key, entity)
            except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
                reason = f"HTTP {exc.code}" if isinstance(exc, HTTPError) else type(exc).__name__
                logging.warning("No %s from %s (%s)", key, entity, reason)
                self.next_poll[key] = now + 60
                with self.lock:
                    self.failed.add(key)
                continue
            with self.lock:
                self.failed.discard(key)
                self.data[key] = [entity, now, value]
            period = self.period(key)
            # Finish polling ahead of devices waking on the quarter hour.
            self.next_poll[key] = ((now + 15) // period + 1) * period - 15
            changed = True
        if changed:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data))
            tmp.replace(self.path)

    def run(self):
        while True:
            try:
                self.poll(int(time.time()))
            except Exception:
                logging.exception("Cache refresh failed")
            time.sleep(2)

    def snapshot(self, now):
        result = {"now": datetime.fromtimestamp(now, PRAGUE).isoformat(),
                  "indoor": {}, "outdoor": {}, "hourly": [], "daily": []}
        missing, stale = [], []
        with self.lock:
            for key in (*SENSORS, *FORECASTS):
                record = self.data.get(key)
                ttl = 21600 if key in FORECASTS else max(3600, 2*self.period(key))
                if (not record or record[0] != self.entity(key)
                        or not 0 <= now - record[1] < ttl):
                    missing.append(key)
                    continue
                if key in self.failed or now - record[1] > self.period(key) + 60:
                    stale.append(key)
                if key in FORECASTS:
                    result[key] = record[2]
                else:
                    room, field = key.split("_")
                    result[room][field] = record[2]
        return result, missing, stale
