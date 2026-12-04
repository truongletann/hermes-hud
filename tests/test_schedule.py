from datetime import datetime, timezone
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.design.templates import load_template
from app.renderer import Renderer
from app.schedule import evaluate, next_boundary, rotation_page, validate_schedule
from app.state import State

VECTORS = json.loads((Path(__file__).parent / "fixtures" / "hud-v1" / "schedule-cases.json").read_text())


def local_time(case):
    if "local" in case:
        return datetime.fromisoformat(case["local"])
    moment = datetime.fromisoformat(case["utc"]).replace(tzinfo=timezone.utc)
    return moment.astimezone(ZoneInfo(case["tz"])).replace(tzinfo=None)


def two_pages():
    design = load_template("dong-ho")
    design["pages"].append({**design["pages"][0], "id": "second", "rotate_s": 10, "widgets": []})
    return design


@pytest.mark.parametrize("case", VECTORS["cases"], ids=lambda c: f"{c['schedule']}@{c.get('local') or c['utc'] + c['tz']}")
def test_vectors(case):
    assert evaluate(VECTORS["schedules"][case["schedule"]], local_time(case)) == case["expect"]


def test_enough_vectors():
    assert len(VECTORS["cases"]) >= 20


@pytest.mark.parametrize("change,path,code", [
    ({"to": "08:00"}, "rules[0].to", "range"), ({"from": "24:00"}, "rules[0].from", "range"),
    ({"days": []}, "rules[0].days", "range"), ({"days": [7]}, "rules[0].days", "range"),
    ({"page": "nope"}, "rules[0].page", "id"), ({"brightness": 101}, "rules[0].brightness", "range"),
    ({"action": "reboot"}, "rules[0].action", "range"),
])
def test_validation(change, path, code):
    design = two_pages()
    rule = {"days": [0], "from": "08:00", "to": "09:00", "action": "page", "page": "second", **change}
    assert {"path": path, "code": code} in validate_schedule({"default_page": "main", "rules": [rule]}, design)


def test_valid_schedule_and_limits():
    design = two_pages()
    rule = {"days": [0], "from": "22:00", "to": "06:00", "action": "off"}
    assert validate_schedule({"default_page": "main", "rules": [rule]}, design) == []
    assert validate_schedule({"rules": [rule] * 21}, design) == [{"path": "rules", "code": "too_many"}]


def test_rotation_starts_at_the_default_page():
    design = two_pages()  # main 20 s, second 10 s
    assert rotation_page(design, "second", 0, 5) == "second"
    assert rotation_page(design, "second", 0, 15) == "main"
    assert rotation_page(design, "second", 0, 31) == "second"
    assert rotation_page(design, None, 0, 25) == "second"


def test_next_boundary():
    schedule = VECTORS["schedules"]["night"]
    assert next_boundary(schedule, datetime(2026, 12, 6, 23, 0)) == datetime(2026, 12, 7, 6, 0)
    assert next_boundary({"rules": []}, datetime(2026, 12, 6)) is None


def test_renderer_follows_the_schedule(tmp_path):
    state = State(tmp_path / "theme.json", 45)
    renderer = Renderer("LANDSCAPE", (480, 320), 60)
    design = two_pages()
    rules = [{"days": [0], "from": "08:00", "to": "09:00", "action": "page", "page": "second", "brightness": 10},
             {"days": [0], "from": "22:00", "to": "23:00", "action": "off"}]
    state.update(design=design, schedule={"default_page": "main", "rules": rules})
    pinned = renderer.frame(state.snapshot(), datetime(2026, 12, 7, 8, 30), 100.0)
    assert (pinned.page, pinned.brightness, pinned.power) == ("second", 10, True)
    assert renderer.frame(state.snapshot(), datetime(2026, 12, 7, 22, 30), 100.0).power is False
    first = renderer.frame(state.snapshot(), datetime(2026, 12, 7, 12, 0), 200.0)
    later = renderer.frame(state.snapshot(), datetime(2026, 12, 7, 12, 0), 212.0)  # 112 s after rotation began
    assert (first.brightness, first.power) == (45, True)
    assert {first.page, later.page} == {"main", "second"}
