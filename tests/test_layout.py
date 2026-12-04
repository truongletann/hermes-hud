import json

import pytest

from app.design.golden import FIXTURES, cases, design_of, render_ops
from app.design.layout import expand_vars, layout
from app.design.model import SCREEN
from app.design.widgets.common import decimal, duration, mix, rate
from app.design.widgets.data import grouped

CASES = {case["name"]: case for case in cases()}


def texts(name):
    return [op["text"] for op in render_ops(CASES[name]) if op["op"] == "text"]


def colors(name):
    return {op.get("color") or op.get("fill") for op in render_ops(CASES[name])}


@pytest.mark.parametrize("name", sorted(CASES))
def test_layout_matches_golden(name):
    golden = json.loads((FIXTURES / "ops" / f"{name}.json").read_text(encoding="utf-8"))
    assert render_ops(CASES[name]) == golden


@pytest.mark.parametrize("name", sorted(CASES))
def test_ops_are_integers_on_screen(name):
    ops = render_ops(CASES[name])
    width, height = SCREEN[design_of(CASES[name])["orientation"]]
    assert ops[0]["op"] == "bg"
    for op in ops[1:]:
        numbers = [op[k] for k in ("x", "y", "w", "h", "baseline", "cx", "cy", "r") if k in op]
        numbers += [n for point in op.get("points", []) for n in point]
        assert all(type(n) is int for n in numbers), op
        assert 0 <= op.get("x", 0) <= width and 0 <= op.get("baseline", 0) <= height, op


def test_values_and_placeholders():
    assert {"23%", "41%", "86%", "down 2,4 MB/s", "up 310 KB/s"} <= set(texts("tong-quan"))
    assert "CPU · 48 °C" in texts("tong-quan")
    assert "—" in texts("tong-quan-empty")
    assert "DISK /missing" in texts("views-disk") and "—" in texts("views-disk")
    assert "down —" in texts("views-net-empty")


def test_warn_colour_only_when_threshold_crossed():
    warn = "#FF8A80"
    assert warn in colors("tong-quan")  # the disk is at 86 % with warn_at 85
    assert warn not in colors("views-cpu")
    assert warn in colors("views-cpu-hot")


def test_hermes_states():
    assert not any("HERMES" in t for t in texts("tong-quan-no-hermes"))
    assert "ERROR · cũ" in texts("misc-hermes-hot")
    assert "Chờ nhịp đầu tiên của Hermes" in texts("misc-hermes-none")


def test_overrides_apply():
    shown = texts("overrides")
    assert "Ghi đè 21:47" in shown and "tải 2,4 MB/s" not in shown
    assert "#F2A541" in colors("overrides")


def test_data_text_and_timezone():
    assert {"14", "73,5%", "Họp lúc 9 giờ", "OLD · cũ", "—"} <= set(texts("misc-data"))
    assert "Phòng khách · 100.101.12.7 · {khong_co} n100" in texts("misc-text")
    assert "15:47:32" in texts("misc-clock")  # 21:47 in Hanoi is 15:47 in Berlin
    assert "09:47 CH" in texts("misc-clock")


def test_formatting_helpers():
    assert decimal(3.14) == "3,1" and decimal(16.0) == "16" and decimal(412.3) == "412"
    assert rate(999) == "999 B/s" and rate(310_000) == "310 KB/s" and rate(999_600) == "1 MB/s"
    assert duration(1_051_320) == "12d 4h" and duration(125) == "2m" and duration(15_000) == "4h 10m"
    assert grouped("1234567.5") == "1.234.567,5" and grouped("-0.001") == "0"
    assert mix("#000000", "#FFFFFF", 50) == "#808080"
    snap = {"now": "2026-01-02T03:04:05", "vars": {}}
    assert expand_vars("{ngay} {gio} {ip_lan} {x}", snap) == "02/01/2026 03:04 — {x}"


def test_cpu_and_disk_show_cores_and_capacity_and_net_is_english():
    shown = texts("tong-quan-doc")
    assert {"4 cores · 2,9 GHz", "412/480 GB", "DISK /", "NETWORK", "down 2,4 MB/s", "up 310 KB/s"} <= set(shown)


def test_temp_and_uptime_captions_are_english():
    shown = {op["text"] for name in CASES for op in render_ops(CASES[name]) if op["op"] == "text"}
    assert {"TEMP", "UPTIME"} <= shown
    assert not {"NHIỆT ĐỘ", "HOẠT ĐỘNG"} & shown


def test_a_detail_beside_the_caption_keeps_a_clear_gap():
    case = CASES["tong-quan-doc"]
    design = design_of(case)
    for widget in design["pages"][0]["widgets"]:
        if widget["type"] == "cpu":
            widget["w"], widget["h"] = 4, 2
            widget["props"]["view"] = "bar"
    design["pages"][0]["widgets"] = [w for w in design["pages"][0]["widgets"] if w["type"] == "cpu"]
    snapshot = json.loads((FIXTURES / "snapshots" / "base.json").read_text(encoding="utf-8"))
    ops = layout(design, design["pages"][0]["id"], snapshot, {})
    label, detail = [op for op in ops if op["op"] == "text" and op["size"] == 10][:2]
    gap = label["w"] - (len(label["text"]) + len(detail["text"])) * 6
    assert label["text"].startswith("CPU") and gap >= 18, (label["text"], detail["text"], gap)


@pytest.mark.parametrize("width,beside,caption", [
    (5, "4 cores · 2,9 GHz", None),  # all of it beside the number
    (4, "2,9 GHz", "4 cores"),       # split between the caption and the number line
])
@pytest.mark.parametrize("view", ["bar", "history"])
def test_a_small_cpu_block_still_shows_the_clock_speed(view, width, beside, caption):
    design = design_of(CASES["tong-quan-doc"])
    cpu = next(w for w in design["pages"][0]["widgets"] if w["type"] == "cpu")
    cpu.update({"w": width, "h": 2})
    cpu["props"]["view"] = view
    design["pages"][0]["widgets"] = [cpu]
    snapshot = json.loads((FIXTURES / "snapshots" / "base.json").read_text(encoding="utf-8"))
    ops = [op for op in layout(design, design["pages"][0]["id"], snapshot, {}) if op["op"] == "text"]
    shown = {op["text"]: op for op in ops}
    number = shown["23%"]
    assert shown[beside]["align"] == "right"
    assert number["baseline"] - 8 <= shown[beside]["baseline"] <= number["baseline"]
    room = shown[beside]["w"] - len("23%") * number["size"] * 6 // 10 - len(beside) * shown[beside]["size"] * 6 // 10
    assert room >= 10, room
    if caption:
        assert shown[caption]["baseline"] == shown["CPU · 48 °C"]["baseline"]
