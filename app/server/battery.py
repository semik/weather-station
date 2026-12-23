"""One ESPink per app. Only the background worker does disk and HA I/O."""
import json
import logging
import re
import threading
import time
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError

DEVICE = "weather_station_espink"
STATE_TOPIC = "weather_station/espink/battery"
NOTIFICATION = "weather_station_espink_battery_low"
# Approximation for the kit's 1S2P Li-ion pack. Voltage is measured, charge inferred.
CURVE = ((3300, 0), (3600, 10), (3700, 20), (3800, 50), (4000, 80), (4200, 100))


def _failure(action, exc):
    reason = f"HTTP {exc.code}" if isinstance(exc, HTTPError) else type(exc).__name__
    logging.warning("Battery %s failed (%s)", action, reason)


def percentage(mv):
    if mv <= CURVE[0][0]:
        return 0
    for (a, low), (b, high) in zip(CURVE, CURVE[1:]):
        if mv <= b:
            return round(low + (mv - a) * (high - low) / (b - a))
    return 100


def parse_report(value, sample_id):
    """Only return fixed status labels and validated numbers for diagnostics."""
    if not value and not sample_id:
        return "missing", None
    if not re.fullmatch("[0-9]{4}", value) or not 2500 <= int(value) <= 4500:
        return "invalid_voltage", None
    if not re.fullmatch("[0-9a-f]{16}", sample_id):
        return "invalid_id", None
    return "valid", int(value)


def discovery(expiry):
    def component(key, name, device_class, field, unit=None):
        platform = "sensor" if unit else "binary_sensor"
        entity = dict(platform=platform, name=name, device_class=device_class,
                      unique_id=f"{DEVICE}_{key}", default_entity_id=f"{platform}.espink_{key}",
                      value_template="{{ value_json." + field + " }}", expire_after=expiry)
        if unit:
            entity.update(unit_of_measurement=unit, state_class="measurement")
        return entity

    return dict(
        device=dict(identifiers=[DEVICE], name="Weather Station ESPink",
                    manufacturer="LaskaKit", model="ESPink v3.6"),
        origin=dict(name="Weather Station"), state_topic=STATE_TOPIC, qos=1,
        components={
            "voltage": component("battery_voltage", "Battery voltage", "voltage", "voltage", "V"),
            "charge": component("battery", "Estimated battery", "battery", "percentage", "%"),
            "low": component("battery_low", "Low battery", "battery", "low"),
        })


@dataclass(frozen=True)
class Sample:
    sample_id: str
    mv: int
    seen: int
    low: bool
    pending: bool

    def fresh(self, now, expiry):
        return 0 <= now - self.seen < expiry


class BatteryMonitor:
    def __init__(self, config, api, path):
        self.api = api
        self.debug = config.get("debug_display", False)
        self.path = Path(path)
        self.low = config["battery_low_percent"]
        self.recovery = config["battery_recovery_percent"]
        self.expiry = max(900, 180 * config["sensor_minutes"])
        self.topic = f"{config['mqtt_discovery_prefix']}/device/{DEVICE}/config"
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.sample = self.saved = self._load()
        self.discover_at = 0
        self.mqtt_status = "waiting"
        # History survives restarts, but never refresh MQTT expiry with a cached sample.
        self.published = self.sample.sample_id if self.sample else None

    def _load(self):
        try:
            s = Sample(**json.loads(self.path.read_text()))
            if (isinstance(s.sample_id, str) and re.fullmatch("[0-9a-f]{16}", s.sample_id)
                    and type(s.mv) is int and 2500 <= s.mv <= 4500
                    and type(s.seen) is int and 0 < s.seen < 2**32
                    and type(s.low) is bool and type(s.pending) is bool):
                return s
        except FileNotFoundError:
            return None
        except (OSError, ValueError, TypeError):
            pass
        logging.warning("Ignoring invalid battery cache")
        return None

    def _save(self, sample):
        if sample == self.saved:
            return
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(asdict(sample)))
            tmp.replace(self.path)
            self.saved = sample
        except OSError as exc:
            _failure("cache write", exc)

    def receive(self, value, sample_id, now):
        """Accept only authenticated frame reports. A GET retry has the same ID."""
        status, mv = parse_report(value, sample_id)
        if mv is None:
            return status, None
        with self.lock:
            prev = self.sample
            if prev and prev.sample_id == sample_id:
                return "duplicate", mv
            was_low = bool(prev and prev.low)
            level = percentage(mv)
            if was_low:
                low = level < self.recovery
            else:
                low = bool(level <= self.low and prev and prev.fresh(now, self.expiry)
                           and percentage(prev.mv) <= self.low)
            pending = low != was_low or bool(prev and prev.pending)
            self.sample = Sample(sample_id, mv, now, low, pending)
        self.wake.set()
        return "accepted", mv

    def health(self, now):
        with self.lock:
            s = self.sample
        return dict(enabled=True, voltage=s.mv / 1000 if s else None,
                    percentage=percentage(s.mv) if s else None, low=s.low if s else None,
                    last_seen=datetime.fromtimestamp(s.seen, timezone.utc).isoformat() if s else None,
                    stale=not s or not s.fresh(now, self.expiry), mqtt_status=self.mqtt_status,
                    notification_pending=bool(s and s.pending))

    def _publish(self, topic, payload, retain):
        self.api.request("services/mqtt/publish", dict(topic=topic, retain=retain, qos=1,
                                                      payload=json.dumps(payload)))

    def _notify(self, s):
        data = {"notification_id": NOTIFICATION}
        if s.low:
            volts = f"{s.mv/1000:.2f}".replace(".", ",")
            data.update(title="Weather Station – nízký stav baterie",
                        message=f"Baterie displeje má přibližně {percentage(s.mv)} % "
                                f"({volts} V). Připojte displej k nabíječce.")
        action = "create" if s.low else "dismiss"
        self.api.request("services/persistent_notification/" + action, data)

    def process(self, now):
        """Return True after discovery so the worker can wait for subscriptions."""
        with self.lock:
            s = self.sample
        self._save(s)
        if s and s.pending and (not s.low or s.fresh(now, self.expiry)):
            try:
                self._notify(s)
            except Exception as exc:
                _failure("notification", exc)
            else:
                with self.lock:
                    if self.sample.low == s.low:
                        self.sample = replace(self.sample, pending=False)
                    s = self.sample
                self._save(s)

        try:
            if now >= self.discover_at:
                self._publish(self.topic, discovery(self.expiry), True)
                self.discover_at = now + 6*3600
                self.mqtt_status = "discovery_sent"
                if self.debug:
                    logging.info("Battery MQTT discovery sent to Home Assistant")
                return True
            if s and s.sample_id != self.published and s.fresh(now, self.expiry):
                self._publish(STATE_TOPIC, dict(voltage=s.mv/1000, percentage=percentage(s.mv),
                                                low="ON" if s.low else "OFF"), False)
                self.published = s.sample_id
                self.mqtt_status = "published"
                if self.debug:
                    logging.info("Battery MQTT state sent to Home Assistant low=%s", s.low)
        except Exception as exc:
            _failure("MQTT publish", exc)
            self.mqtt_status = "error"
            self.discover_at = 0
        return False

    def run(self):
        while True:
            self.wake.clear()
            if self.process(int(time.time())):
                # An incoming report during discovery must not skip the subscription delay.
                time.sleep(2)
            else:
                self.wake.wait(30)
