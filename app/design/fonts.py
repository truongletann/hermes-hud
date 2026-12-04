"""The bundled render fonts (contract C4), same files on the hub."""
from functools import lru_cache
import json

from PIL import ImageFont

from app.config import ROOT
from app.design.model import FONT_IDS

FONT_DIR = ROOT / "assets" / "fonts"
_TABLE: dict = json.loads((FONT_DIR / "fonts.json").read_text(encoding="utf-8"))


def metrics(ident: str) -> dict:
    entry = _TABLE[ident]
    return {key: entry[key] for key in ("ascent", "descent", "upm")}


def font_path(ident: str):
    return FONT_DIR / _TABLE[ident]["file"]


@lru_cache(maxsize=96)
def font(ident: str, size: int) -> ImageFont.FreeTypeFont:
    # Basic layout: no libraqm on some machines, and goldens must not depend on it.
    return ImageFont.truetype(str(font_path(ident)), size, layout_engine=ImageFont.Layout.BASIC)


__all__ = ["FONT_IDS", "font", "font_path", "metrics"]
