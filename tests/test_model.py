import copy
import json
from pathlib import Path

import pytest

from app.design.model import (DesignError, apply_overrides, orphans, parse_design, validate_overrides,
                              widget_rect)
from app.design.templates import TEMPLATE_DIR, default_design, load_template

DESIGNS = Path(__file__).parent / "fixtures" / "hud-v1" / "designs"
SHA = "a" * 64


def widget(ident="w1", kind="cpu", x=1, y=1, w=3, h=2, **extra):
    return {"id": ident, "type": kind, "x": x, "y": y, "w": w, "h": h, **extra}


def doc(*widgets, **top):
    return {"schema": 1, "orientation": "landscape", "pages": [{"id": "p1", "widgets": list(widgets)}], **top}


def codes(raw):
    with pytest.raises(DesignError) as caught:
        parse_design(raw)
    return {(e["path"], e["code"]) for e in caught.value.errors}


def test_defaults_are_filled_in():
    design = parse_design(doc(widget()))
    assert design["grid"] == {"gap": 5}
    assert design["theme"]["background"] == {"kind": "color", "color": "#0B1016"}
    assert design["pages"][0]["rotate_s"] == 20
    assert design["pages"][0]["widgets"][0]["props"] == {"view": "ring", "show_temp": True, "history_s": 300}


@pytest.mark.parametrize("raw,path,code", [
    (doc(widget(), widget("w2", x=2)), "pages[0].widgets[1]", "overlap"),
    (doc(widget(x=11)), "pages[0].widgets[0]", "bounds"),
    (doc(widget(), widget(x=4)), "pages[0].widgets[1].id", "duplicate_id"),
    (doc(widget("A!")), "pages[0].widgets[0].id", "id"),
    (doc(widget(kind="video")), "pages[0].widgets[0].type", "type"),
    (doc(widget(style={"font": "comic"})), "pages[0].widgets[0].style.font", "font"),
    (doc(widget(kind="image", props={"asset": "xyz"})), "pages[0].widgets[0].props.asset", "asset"),
    (doc(widget(), theme={"background": {"kind": "image"}}), "theme.background.asset", "asset"),
    (doc(widget(), schema=2), "schema", "schema"),
    (doc(widget(), orientation="diagonal"), "orientation", "orientation"),
    (doc(widget(), extra=1), "extra", "schema"),
    (doc(widget(), grid={"gap": 11}), "grid.gap", "range"),
    (doc(widget(style={"size": 97})), "pages[0].widgets[0].style.size", "range"),
    (doc(widget(props={"history_s": True})), "pages[0].widgets[0].props.history_s", "range"),
])
def test_rule_codes(raw, path, code):
    assert (path, code) in codes(raw)


def test_rotate_range_and_limits():
    raw = doc(widget())
    raw["pages"][0]["rotate_s"] = 4
    assert ("pages[0].rotate_s", "range") in codes(raw)
    many_pages = doc()
    many_pages["pages"] = [{"id": f"p{n}", "widgets": []} for n in range(9)]
    assert ("pages", "too_many") in codes(many_pages)
    many = doc(*[widget(f"w{n}", x=1 + n % 12, y=1 + n // 12, w=1, h=1) for n in range(25)])
    assert ("pages[0].widgets", "too_many") in codes(many)


def test_widget_ids_are_unique_across_pages():
    raw = doc(widget())
    raw["pages"].append({"id": "p2", "widgets": [widget()]})
    assert ("pages[1].widgets[0].id", "duplicate_id") in codes(raw)


def test_widget_rect():
    assert widget_rect({"x": 1, "y": 1, "w": 3, "h": 2}, 5) == (2, 2, 115, 75)
    assert widget_rect({"x": 2, "y": 3, "w": 1, "h": 1}, 0) == (40, 80, 40, 40)


def test_overrides():
    design = parse_design(doc(widget(), widget("t1", "text", x=4)))
    overrides = {"w1.hidden": True, "t1.props.content": "xin chào", "t1.style.color": "#112233",
                 "theme.palette.accent": "#FF0000", "gone.hidden": True}
    assert validate_overrides(design, overrides) == []
    assert orphans(design, overrides) == ["gone.hidden"]
    applied = apply_overrides(design, overrides)
    assert [w["id"] for w in applied["pages"][0]["widgets"]] == ["t1"]
    assert applied["pages"][0]["widgets"][0]["props"]["content"] == "xin chào"
    assert applied["theme"]["palette"]["accent"] == "#FF0000"
    assert len(design["pages"][0]["widgets"]) == 2  # the original is untouched


@pytest.mark.parametrize("key,value,code", [
    ("w1.x", 2, "schema"), ("theme.card.fill", True, "schema"), ("theme.palette.nope", "#000000", "schema"),
    ("w1.style.color", "red", "range"), ("w1.style.font", "comic", "font"), ("w1.props.content", "a", "type"),
    ("w1.props.asset", SHA, "type"), ("w1.hidden", "yes", "range"),
])
def test_rejected_overrides(key, value, code):
    design = parse_design(doc(widget()))
    assert validate_overrides(design, {key: value}) == [{"path": key, "code": code}]
    assert apply_overrides(design, {key: value}) == design


@pytest.mark.parametrize("name", ["tong-quan", "tong-quan-doc", "he-thong", "dong-ho", "anh-va-gio"])
def test_templates_parse_and_match_fixtures(name):
    load_template(name)
    runtime = json.loads((TEMPLATE_DIR / f"{name}.json").read_text(encoding="utf-8"))
    assert runtime == json.loads((DESIGNS / f"{name}.json").read_text(encoding="utf-8"))


def test_default_design_follows_orientation():
    assert default_design("LANDSCAPE")["orientation"] == "landscape"
    assert default_design("PORTRAIT")["orientation"] == "portrait"
    types = {w["type"] for w in default_design("PORTRAIT")["pages"][0]["widgets"]}
    assert {"text", "cpu", "ram", "disk", "hermes"} <= types


def test_parse_is_idempotent():
    design = load_template("tong-quan")
    assert parse_design(copy.deepcopy(design)) == design
