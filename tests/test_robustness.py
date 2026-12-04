"""Odd but valid input must never raise (review focus 2 and 5)."""
import math

import pytest
from PIL import Image

from app.design.golden import load
from app.design.layout import layout
from app.design.model import DesignError, parse_design
from app.design.raster import AssetStore, raster
from app.design.widgets.media import place_key
from app.schedule import validate_schedule
from app.weather import Weather

DESIGN = parse_design(load("designs/edge-misc.json"))
SHA = "e" * 64


def design(*widgets, **theme):
    return parse_design({"schema": 1, "orientation": "landscape", "theme": theme,
                         "pages": [{"id": "p", "widgets": list(widgets)}]})


def widget(kind, w=4, h=2, props=None, style=None):
    return {"id": kind, "type": kind, "x": 1, "y": 1, "w": w, "h": h, "props": props or {}, "style": style or {}}


BROKEN = [
    {}, {"sys": None, "history": None, "vars": None, "data": None, "weather": None},
    {"sys": {"cpu": math.inf, "temp": "hot", "ram": "x", "disks": [], "net": {"a": 1}, "uptime_s": math.nan}},
    {"history": {"cpu": ["a", None, 5, 7], "net_up": [1]}, "has_hermes": True, "hermes": {}},
    {"has_hermes": True, "hermes": {"state": 3, "task": None, "age_s": None}},
    {"data": {"email": {}, "pct": {"value": None, "age_s": None}, "note": {"value": "x" * 2_000_000}, "old": 5},
     "weather": {"21.03,105.85": {"temp_c": math.nan, "age_s": None}, "0.00,0.00": {}}},
]


@pytest.mark.parametrize("snap", BROKEN)
def test_broken_snapshots_draw_placeholders(snap):
    for page in DESIGN["pages"]:
        raster(layout(DESIGN, page["id"], snap), (480, 320))


@pytest.mark.parametrize("value", [None, True, 1.5, {"a": 1}])
def test_only_strings_are_data_values(value):
    snap = {"data": {"k": {"value": value, "age_s": 0}}}
    ops = layout(design(widget("data", props={"key": "k"})), "p", snap)
    assert "—" in [op.get("text") for op in ops]


@pytest.mark.parametrize("size", [(4096, 1), (1, 4096), (1000, 2)])
@pytest.mark.parametrize("fit", ["cover", "contain"])
def test_thin_images_do_not_crash(tmp_path, size, fit):
    Image.new("RGB", size, "#FF0000").save(tmp_path / SHA, "PNG")
    placed = design(widget("image", props={"asset": SHA, "fit": fit}),
                    background={"kind": "image", "asset": SHA, "fit": fit})
    raster(layout(placed, "p", {}), (480, 320), AssetStore(tmp_path))


def test_missing_asset_leaves_the_empty_card_and_redownload_is_seen(tmp_path):
    ops = layout(design(widget("image", props={"asset": SHA})), "p", {})
    assert [op["op"] for op in ops] == ["bg", "rect", "image"]
    store = AssetStore(tmp_path)
    (tmp_path / SHA).write_bytes(b"broken")
    assert store.get(SHA) is None and store.get(SHA) is None
    Image.new("RGB", (4, 4), "#00FF00").save(tmp_path / SHA, "PNG")
    assert store.get(SHA) is not None


@pytest.mark.parametrize("kind", ["uptime", "cpu", "clock", "text", "data", "weather", "net", "hermes"])
def test_explicit_size_stays_inside_the_widget(kind):
    for height in (1, 2, 4):
        placed = design(widget(kind, w=2, h=height, style={"size": 96}, props={"content": "Aj"} if kind == "text" else {}))
        snap = {"has_hermes": True, "sys": {"cpu": 5, "uptime_s": 100}}
        for op in layout(placed, "p", snap):
            if op["op"] == "text":
                assert op["baseline"] <= height * 40, (kind, height, op)


def test_place_key_rounds_like_the_port():
    assert place_key({"lat": 0.125, "lon": -0.0}) == "0.13,0.00"
    assert place_key({"lat": -33.8688, "lon": 151.2093}) == "-33.87,151.21"


def test_weather_deduplicates_before_the_limit():
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"current": {"temperature_2m": 1, "weather_code": 0}}

    weather = Weather(fetch=lambda url, params, timeout: Response(), clock=lambda: 0.0)
    weather.refresh([{"lat": 1, "lon": 1}] * 4 + [{"lat": 2, "lon": 2}])
    assert sorted(weather.view()) == ["1.00,1.00", "2.00,2.00"]


def test_unhashable_values_are_reported_not_raised():
    with pytest.raises(DesignError):
        design(widget("cpu"), background={"kind": ["color"]})
    base = design(widget("cpu"))
    rule = {"days": [0], "from": "01:00", "to": "02:00", "action": "page", "page": ["p"]}
    errors = validate_schedule({"default_page": ["p"], "rules": [rule]}, base)
    assert {e["path"] for e in errors} == {"default_page", "rules[0].page"}
