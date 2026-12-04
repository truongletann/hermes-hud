"""On-device schedule (contract C3). `local` is naive device-local time."""
from datetime import datetime, timedelta
import re

MAX_RULES = 20
CLOCK = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")


def validate_schedule(raw, design: dict) -> list[dict]:
    errors = []

    def add(path, code):
        errors.append({"path": path, "code": code})

    if not isinstance(raw, dict) or set(raw) - {"default_page", "rules"} or not isinstance(raw.get("rules"), list):
        return [{"path": "", "code": "schema"}]
    pages = {p["id"] for p in design["pages"]}
    default = raw.get("default_page")
    if default is not None and (not isinstance(default, str) or default not in pages):
        add("default_page", "id")
    if len(raw["rules"]) > MAX_RULES:
        add("rules", "too_many")
        return errors
    for index, rule in enumerate(raw["rules"]):
        path = f"rules[{index}]"
        if not isinstance(rule, dict) or set(rule) - {"days", "from", "to", "action", "page", "brightness"}:
            add(path, "schema")
            continue
        days = rule.get("days")
        if (not isinstance(days, list) or not days or len(set(map(repr, days))) != len(days)
                or not all(type(d) is int and 0 <= d <= 6 for d in days)):
            add(f"{path}.days", "range")
        for key in ("from", "to"):
            if not isinstance(rule.get(key), str) or not CLOCK.fullmatch(rule[key]):
                add(f"{path}.{key}", "range")
        if rule.get("from") == rule.get("to") and isinstance(rule.get("from"), str):
            add(f"{path}.to", "range")
        action = rule.get("action")
        if action not in ("page", "off"):
            add(f"{path}.action", "range")
        page = rule.get("page")
        if action == "page" and (not isinstance(page, str) or page not in pages):
            add(f"{path}.page", "id")
        brightness = rule.get("brightness")
        if brightness is not None and not (type(brightness) is int and 0 <= brightness <= 100):
            add(f"{path}.brightness", "range")
    return errors


def _minutes(text: str) -> int:
    return int(text[:2]) * 60 + int(text[3:])


def _matches(rule: dict, local: datetime) -> bool:
    start, end = _minutes(rule["from"]), _minutes(rule["to"])
    now, day = local.hour * 60 + local.minute, local.weekday()
    if start < end:
        return day in rule["days"] and start <= now < end
    # Crosses midnight: the period belongs to the day it starts.
    return (day in rule["days"] and now >= start) or ((day - 1) % 7 in rule["days"] and now < end)


def evaluate(schedule: dict | None, local: datetime) -> dict:
    """{mode: 'rotate'|'page'|'off', page?, brightness?}; the first matching rule wins."""
    for rule in (schedule or {}).get("rules", []):
        if _matches(rule, local):
            if rule["action"] == "off":
                return {"mode": "off"}
            result = {"mode": "page", "page": rule["page"]}
            if rule.get("brightness") is not None:
                result["brightness"] = rule["brightness"]
            return result
    return {"mode": "rotate"}


def next_boundary(schedule: dict | None, local: datetime) -> datetime | None:
    """The next minute within a week at which the schedule's answer changes."""
    if not (schedule or {}).get("rules"):
        return None
    current = evaluate(schedule, local)
    start = local.replace(second=0, microsecond=0)
    for minutes in range(1, 7 * 1440 + 1):
        moment = start + timedelta(minutes=minutes)
        if evaluate(schedule, moment) != current:
            return moment
    return None


def rotation_page(design: dict, start_page: str | None, since: float, now: float) -> str:
    """The page showing at `now` when rotation began at `since` on `start_page`."""
    pages = design["pages"]
    first = next((i for i, p in enumerate(pages) if p["id"] == start_page), 0)
    ordered = pages[first:] + pages[:first]
    elapsed = max(0.0, now - since) % sum(p["rotate_s"] for p in ordered)
    for page in ordered:
        if elapsed < page["rotate_s"]:
            return page["id"]
        elapsed -= page["rotate_s"]
    return ordered[0]["id"]
