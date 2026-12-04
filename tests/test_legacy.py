import json

import pytest

from app.agent_config import local_design
from app.legacy import legacy_theme_to_design
from app.store import Store

THEME = {"background": "#112233", "accent": "#FF0000", "font_scale": 110,
         "order": ["hermes", "disk", "cpu", "ram"], "hidden": ["ram"]}


def panels(design):
    ordered = sorted(design["pages"][0]["widgets"], key=lambda w: (w["y"], w["x"]))
    return [w["id"] for w in ordered if w["id"] in ("cpu", "ram", "disk", "hermes")]


@pytest.mark.parametrize("orientation", ["landscape", "portrait"])
def test_keeps_colours_order_and_hidden_panels(orientation):
    design = legacy_theme_to_design(THEME, orientation)
    assert design["orientation"] == orientation
    assert design["theme"]["background"] == {"kind": "color", "color": "#112233"}
    assert design["theme"]["palette"]["accent"] == "#FF0000"
    assert panels(design) == ["hermes", "disk", "cpu"]


@pytest.mark.parametrize("order", [["cpu", "hermes", "ram", "disk"], ["cpu", "ram", "disk", "hermes"],
                                   ["hermes", "cpu", "ram", "disk"]])
@pytest.mark.parametrize("orientation", ["landscape", "portrait"])
def test_every_order_fits_the_grid(order, orientation):
    assert panels(legacy_theme_to_design({"order": order}, orientation)) == order


def test_light_background_gets_dark_text():
    design = legacy_theme_to_design({"background": "#FFFFFF"}, "portrait")
    assert design["theme"]["palette"]["text"] == "#0A1017"


def test_junk_theme_still_gives_a_screen():
    assert panels(legacy_theme_to_design({"background": "red", "order": ["x"]}, "landscape")) \
        == ["cpu", "ram", "disk", "hermes"]


def test_theme_file_is_converted_once(tmp_path):
    store, theme = Store(tmp_path), tmp_path / "data" / "theme.json"
    assert local_design(store, "LANDSCAPE", theme) is None
    theme.write_text(json.dumps(THEME))
    first = local_design(store, "LANDSCAPE", theme)
    theme.write_text(json.dumps({}))
    assert local_design(store, "LANDSCAPE", theme) == first
