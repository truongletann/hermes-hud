"""Design + page + snapshot + overrides -> display list (contract C5, C6).

Pure and integer-only. This is the reference the hub's TypeScript port matches.
"""
import logging

from app.design.model import Design, apply_overrides, widget_rect
from app.design.snapshot import clean
from app.design.widgets import clock, data, hermes, media, system, text
from app.design.widgets.common import Ctx
from app.design.widgets.text import expand_vars

log = logging.getLogger(__name__)
WIDGETS = {
    "cpu": system.gauge, "temp": system.gauge, "ram": system.gauge, "disk": system.gauge,
    "net": system.net, "uptime": system.uptime, "clock": clock.clock, "text": text.free_text,
    "image": media.image, "weather": media.weather, "hermes": hermes.hermes, "data": data.data,
}


def _background(theme: dict) -> dict:
    op = {"op": "bg", **theme["background"]}
    for key in ("color", "from", "to"):
        if key in op:
            op[key] = op[key].upper()
    return op


def layout(design: Design, page_id: str, snap: dict, overrides: dict | None = None) -> list[dict]:
    design = apply_overrides(design, overrides or {})
    page = next((p for p in design["pages"] if p["id"] == page_id), design["pages"][0])
    snap = clean(snap)
    ops = [_background(design["theme"])]
    for widget in page["widgets"]:
        rect = widget_rect(widget, design["grid"]["gap"])
        before = len(ops)
        try:
            WIDGETS[widget["type"]](Ctx(widget, design["theme"], snap, rect, ops))
        except Exception:  # one bad block must not stop the screen
            log.exception("Widget %s failed to lay out", widget["id"])
            del ops[before:]
    return ops


__all__ = ["WIDGETS", "expand_vars", "layout"]
