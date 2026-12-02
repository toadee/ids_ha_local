"""
Pure protocol helpers for the IDS X-series IP module's local MQTT interface.

Decoded by reverse-engineering the module<->Trintel MQTT traffic (see
docs/protocol-notes.md). No Home Assistant imports here so it can be unit-tested
standalone.

Topics (base = 00010000/<device_id>/xseries01):
  base + "/</000000000000000"  commands  cloud -> module
  base + "/>/<correlation>"    responses module -> cloud
  base + "/>"                  events    module -> cloud (unsolicited)

Command envelope : {"c":[<unixtime>, "<correlation>", [<verb>, <code?>, <args...>]]}
Response envelope: {"x":[<unixtime>, <code>, <data>]}
Event envelope   : {"e":[<ts>, [[<event_ts>, 2000, {"event_num","partition","data"}]]]}
"""
from __future__ import annotations

import json
import time
import uuid
from typing import Any

# ---------------------------------------------------------------- topics

def base_topic(device_id: str) -> str:
    return f"00010000/{device_id}/xseries01"


def command_topic(device_id: str) -> str:
    # The cloud publishes commands here; the module subscribes to it.
    return base_topic(device_id) + "/</000000000000000"


def response_sub(device_id: str) -> str:
    # Catches every correlated response the module publishes.
    return base_topic(device_id) + "/>/#"


def event_topic(device_id: str) -> str:
    # Unsolicited events land on the bare ">" topic.
    return base_topic(device_id) + "/>"


# ---------------------------------------------------------------- correlation

def make_correlation(node: str = "haloc0") -> str:
    """Build a request/response correlation token.

    The real app uses >cytrus>aws00N:<ms>:<uuid>>:<ms>. The module just echoes
    whatever token it is given onto the response topic, so the exact shape does
    not have to match the cloud's - only be unique.
    """
    ms = int(time.time() * 1000)
    return f">cytrus>{node}:{ms}:{uuid.uuid4()}>{ms + 5}"


# ---------------------------------------------------------------- build commands

def _wrap(cmd_array: list[Any]) -> tuple[str, str]:
    """Return (correlation, json_payload) for a command array."""
    corr = make_correlation()
    envelope = {"c": [int(time.time()), corr, cmd_array]}
    return corr, json.dumps(envelope, separators=(",", ":"))


def cmd_arm_away(code: str, partition: int = 1) -> tuple[str, str]:
    return _wrap(["arm", code, partition])


def cmd_arm_stay(code: str, partition: int = 1, profile: int = 1) -> tuple[str, str]:
    return _wrap(["stay", code, partition, profile])


def cmd_disarm(code: str, partition: int = 1) -> tuple[str, str]:
    return _wrap(["disarm", code, partition])


def cmd_bypass(code: str, zone: int) -> tuple[str, str]:
    return _wrap(["bypass", code, zone])


def cmd_unbypass(code: str, zone: int) -> tuple[str, str]:
    return _wrap(["unbypass", code, zone])


def cmd_report(category: str, key: str) -> tuple[str, str]:
    """Request a report, e.g. cmd_report("state", "zones")."""
    return _wrap(["rep", category, key])


# ---------------------------------------------------------------- parse

# event_num -> (meaning, confidence). Correlated from captures; see protocol-notes.md.
EVENT_NAMES: dict[int, str] = {
    65: "zone_bypassed",
    87: "zone_unbypassed",
    2: "disarmed",
    1: "armed_stay",
    7: "armed_away",
    0: "exit_delay",
}


def parse_message(payload: bytes | str) -> dict[str, Any]:
    """Parse an MQTT payload into a normalised dict.

    Returns {"kind": "response"|"event"|"command"|"unknown", ...}.
    """
    try:
        text = payload.decode() if isinstance(payload, (bytes, bytearray)) else payload
        data = json.loads(text)
    except (ValueError, UnicodeDecodeError):
        return {"kind": "unknown", "raw": payload}

    if isinstance(data, dict) and "x" in data:
        arr = data["x"]
        return {
            "kind": "response",
            "ts": arr[0] if len(arr) > 0 else None,
            "code": arr[1] if len(arr) > 1 else None,
            "data": arr[2] if len(arr) > 2 else None,
        }
    if isinstance(data, dict) and "e" in data:
        return {"kind": "event", "events": _parse_events(data["e"])}
    if isinstance(data, dict) and "c" in data:
        arr = data["c"]
        return {
            "kind": "command",
            "ts": arr[0] if len(arr) > 0 else None,
            "correlation": arr[1] if len(arr) > 1 else None,
            "command": arr[2] if len(arr) > 2 else None,
        }
    return {"kind": "unknown", "raw": data}


def _parse_events(e: Any) -> list[dict[str, Any]]:
    """e is [outer_ts, [[event_ts, code, {event_num, partition, data}], ...]]."""
    out: list[dict[str, Any]] = []
    try:
        entries = e[1]
    except (IndexError, TypeError):
        return out
    for entry in entries:
        try:
            event_ts, code, body = entry[0], entry[1], entry[2]
        except (IndexError, TypeError):
            continue
        num = body.get("event_num") if isinstance(body, dict) else None
        out.append(
            {
                "event_ts": event_ts,
                "code": code,
                "event_num": num,
                "name": EVENT_NAMES.get(num),
                "partition": body.get("partition") if isinstance(body, dict) else None,
                "data": body.get("data") if isinstance(body, dict) else None,
            }
        )
    return out


# ---------------------------------------------------------------- zone bitfield

ZONE_BIT_OPEN = 0x01     # violated / open
ZONE_BIT_BYPASS = 0x04   # zone is bypassed


def decode_zone_value(value: int) -> dict[str, bool | int]:
    return {
        "open": bool(value & ZONE_BIT_OPEN),
        "bypassed": bool(value & ZONE_BIT_BYPASS),
        "raw": value,
    }


def decode_zones(arr: list[int]) -> list[dict[str, bool | int]]:
    """Decode a 'rep state zones' array into per-zone dicts (1-based index in UI)."""
    return [decode_zone_value(v) for v in arr]
