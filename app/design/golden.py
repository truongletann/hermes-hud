"""Loads the shared golden cases (used by tests and scripts/gen_fixtures.py)."""
import json

from app.config import ROOT
from app.design.layout import layout
from app.design.model import SCREEN, parse_design
from app.design.raster import AssetStore, raster

FIXTURES = ROOT / "tests" / "fixtures" / "hud-v1"


def load(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def cases() -> list[dict]:
    return load("cases.json")


def design_of(case: dict) -> dict:
    return parse_design(load(f"designs/{case['design']}.json"))


def render_ops(case: dict) -> list[dict]:
    return layout(design_of(case), case["page"], load(f"snapshots/{case['snapshot']}.json"), case["overrides"])


def render_png(case: dict):
    return raster(render_ops(case), SCREEN[design_of(case)["orientation"]], AssetStore(FIXTURES / "assets"))
