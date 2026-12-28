"""Parse the public subset of snapshot v1. Never retain raw payloads."""

import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

from homeassistant.util import dt as dt_util

TOKEN = re.compile("[a-f0-9]{32}")
KEY = re.compile("[a-z][a-zA-Z0-9]{0,63}")
ICON = re.compile("mdi:[a-z0-9]+(?:-[a-z0-9]+)*")
UNITS = {"%": "battery", "s": "duration", "V": "voltage", "W": "power", "px": None}


class InvalidSnapshot(Exception):
    """Carry only a translation key."""


@dataclass(frozen=True)
class Field:
    binary: bool
    value: int | bool | None
    name: str
    unit: str | None
    device_class: str | None
    measurement: bool
    diagnostic: bool
    icons: tuple[str | None, str | None, str | None]
    zero_disabled: bool


@dataclass(frozen=True)
class Device:
    name: str
    manufacturer: str | None
    model: str | None
    fields: dict[str, Field]


@dataclass(frozen=True)
class Snapshot:
    bridge: str
    interval: int
    expires: datetime  # HA-clock deadline; see parse()
    sampled: datetime  # bridge-clock sampledAt, used only for change detection
    devices: dict[str, Device]


def label(value: object) -> str | None:
    if isinstance(value, str) and 0 < len(value) <= 128 and value.isprintable():
        return value.strip() or None
    return None


def icon(value: object) -> str | None:
    if isinstance(value, str) and len(value) <= 64 and ICON.fullmatch(value):
        return value
    return None


def parse_field(key, raw, connected) -> Field | None:
    if (
        not KEY.fullmatch(key)
        or not isinstance(raw, dict)
        or raw.get("type") not in ("boolean", "integer")
    ):
        return None
    binary = raw["type"] == "boolean"
    value = raw.get("value")
    if (
        not connected
        or raw.get("available") is not True
        or type(value) is not (bool if binary else int)
        or abs(value) > 2**53 - 1
    ):
        value = None
    meta = raw.get("entity")
    if not isinstance(meta, dict) or meta.get("platform") != (
        "binary_sensor" if binary else "sensor"
    ):
        meta = {}
    unit = label(meta.get("unit"))
    if binary or unit not in UNITS:
        unit = None
    cls = label(meta.get("deviceClass"))
    if cls not in (
        ("battery", "power", "battery_charging") if binary else (UNITS.get(unit),)
    ):
        cls = None
    diagnostic = meta.get("category") == "diagnostic"
    return Field(
        binary,
        value,
        label(meta.get("name")) or re.sub("([A-Z])", r" \1", key).capitalize(),
        unit,
        cls,
        not binary
        and not diagnostic
        and meta.get("stateClass") == "measurement"
        and (unit is not None or meta.get("unit") is None),
        diagnostic,
        (icon(meta.get("icon")), icon(meta.get("iconOn")), icon(meta.get("iconOff"))),
        not binary and meta.get("zeroMeansDisabled") is True,
    )


def timestamp(value) -> datetime:
    if isinstance(value, str) and len(value) <= 48:
        try:
            dt = datetime.fromisoformat(value)
            if dt.tzinfo:
                return dt
        except ValueError:
            pass
    raise InvalidSnapshot("invalid_snapshot")


def parse(
    raw,
    received: datetime | None = None,
    served: datetime | None = None,
    previous: "Snapshot | None" = None,
) -> Snapshot:
    """Parse a snapshot and derive a deadline on HA's own clock.

    sampledAt/expiresAt come from the bridge clock, which may be skewed against
    HA's. Never compare them with HA's clock. Only their difference (the bridge's
    time-to-live) and bridge-side evidence are used:

    * ``stale`` is the bridge's own verdict, made with its clock at delivery.
    * ``served`` (the response's Date header, same bridge clock) refines how much
      of the time-to-live was already used up at delivery. Optional.
    * The remaining time-to-live is added to ``received`` (HA's receive time),
      giving ``Snapshot.expires`` on HA's clock. Skew cancels out.
    * If ``sampledAt`` has not advanced since ``previous``, the bridge is not
      producing fresh samples, so the deadline is not extended.
    """
    if (
        not isinstance(raw, dict)
        or type(raw.get("schemaVersion")) is not int
        or raw["schemaVersion"] != 1
    ):
        raise InvalidSnapshot("unsupported")
    bridge = raw.get("bridgeId")
    devices = raw.get("devices")
    interval = raw.get("pollIntervalSeconds")
    if (
        not isinstance(bridge, str)
        or not TOKEN.fullmatch(bridge)
        or not isinstance(devices, list)
        or type(interval) is not int
        or not 1 <= interval <= 86400
    ):
        raise InvalidSnapshot("invalid_snapshot")
    received = received or dt_util.utcnow()
    sampled = timestamp(raw.get("sampledAt"))
    bridge_expires = timestamp(raw.get("expiresAt"))
    ttl = (bridge_expires - sampled).total_seconds()
    if raw.get("stale") is not False or not 0 < ttl <= 90:
        raise InvalidSnapshot("stale")
    remaining = ttl
    if served is not None:
        # Both timestamps are from the bridge clock, so skew cancels.
        if served >= bridge_expires or (sampled - served).total_seconds() > 5:
            raise InvalidSnapshot("stale")
        remaining = (bridge_expires - max(served, sampled)).total_seconds()
    expires = received + timedelta(seconds=remaining)
    if previous and previous.bridge == bridge and previous.sampled == sampled:
        # Same sample again: the bridge is not sampling. Do not extend its life.
        if previous.expires <= received:
            raise InvalidSnapshot("stale")
        expires = min(expires, previous.expires)
    # Bound registry growth even for a compact malicious response.
    if (
        len(devices) > 128
        or sum(
            len(item["fields"])
            for item in devices
            if isinstance(item, dict) and isinstance(item.get("fields"), dict)
        )
        > 1024
    ):
        raise InvalidSnapshot("invalid_snapshot")
    pairs = [
        (item["deviceId"], item)
        for item in devices
        if isinstance(item, dict)
        and isinstance(item.get("deviceId"), str)
        and TOKEN.fullmatch(item["deviceId"])
    ]
    counts = Counter(token for token, _ in pairs)
    result = {}
    for token, item in pairs:
        fields = item.get("fields")
        if (
            counts[token] != 1
            or item.get("ambiguous") is not False
            or not isinstance(fields, dict)
        ):
            continue
        connected = item.get("available") is True
        result[token] = Device(
            label(item.get("suggestedName")) or "HID device",
            label(item.get("manufacturer")),
            label(item.get("model")),
            {
                key: field
                for key, data in fields.items()
                if (field := parse_field(key, data, connected))
            },
        )
    return Snapshot(bridge, max(30, interval), expires, sampled, result)
