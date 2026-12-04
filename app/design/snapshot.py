"""Make a layout input safe: wrong types vanish, strings are capped (contract C6).

Part of the reference: the hub's port applies the same rules. String lengths
count Unicode code points.
"""
from datetime import datetime
import math
import re

# One shared definition of "whitespace" so Python and JavaScript agree.
SPACES = re.compile("[\\x00-\\x20\\x7f-\\xa0\\u2028\\u2029\\ufeff]+")
NOW = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}")
EPOCH = "2000-01-01T00:00:00"
HISTORY_LIMIT = 300


def one_line(value: str) -> str:
    return SPACES.sub(" ", value).strip(" ")


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if math.isfinite(value) and abs(value) < 1e15 else None


def text(value, limit: int):
    return value[:limit] if isinstance(value, str) else None


def mapping(value) -> dict:
    return value if isinstance(value, dict) else {}


def pair(value):
    if not isinstance(value, list) or len(value) != 2:
        return None
    result = [number(value[0]), number(value[1])]
    return None if None in result else result


def pairs(value) -> dict:
    return {key: found for key, item in mapping(value).items() if (found := pair(item))}


def series(value) -> list:
    if not isinstance(value, list):
        return []
    return [item for item in value[-HISTORY_LIMIT:] if number(item) is not None]


def _now(value) -> str:
    if isinstance(value, str) and NOW.fullmatch(value):
        try:
            datetime.fromisoformat(value)
            return value
        except ValueError:
            pass
    return EPOCH


def _age(entry: dict):
    return number(entry.get("age_s")) or 0


def clean(snap: dict) -> dict:
    snap = mapping(snap)
    sys, history, names = mapping(snap.get("sys")), mapping(snap.get("history")), mapping(snap.get("vars"))
    hermes = snap.get("hermes")
    if isinstance(hermes, dict) and isinstance(hermes.get("state"), str):
        hermes = {"state": hermes["state"][:16], "task": text(hermes.get("task"), 200) or "", "age_s": _age(hermes)}
    else:
        hermes = None
    data = {key: {"value": entry["value"][:200], "age_s": _age(entry)}
            for key, entry in mapping(snap.get("data")).items()
            if isinstance(entry, dict) and isinstance(entry.get("value"), str)}
    weather = {}
    for key, entry in mapping(snap.get("weather")).items():
        if isinstance(entry, dict) and number(entry.get("temp_c")) is not None:
            code = entry.get("code")
            weather[key] = {"temp_c": entry["temp_c"], "code": code if type(code) is int else -1, "age_s": _age(entry)}
    return {
        "now": _now(snap.get("now")),
        "tz": text(snap.get("tz"), 64),
        "vars": {key: text(names.get(key), 64) for key in ("ten_may", "ip_lan", "ip_tailscale", "hostname")},
        "sys": {"cpu": number(sys.get("cpu")), "cores": number(sys.get("cores")), "freq": number(sys.get("freq")), "temp": number(sys.get("temp")), "ram": pair(sys.get("ram")),
                "disks": pairs(sys.get("disks")), "net": pairs(sys.get("net")), "uptime_s": number(sys.get("uptime_s"))},
        "history": {**{key: series(history.get(key)) for key in ("cpu", "temp", "ram")},
                    **{key: {name: series(items) for name, items in mapping(history.get(key)).items()}
                       for key in ("net_up", "net_down")}},
        "hermes": hermes,
        "has_hermes": snap.get("has_hermes") is True,
        "data": data,
        "weather": weather,
    }
