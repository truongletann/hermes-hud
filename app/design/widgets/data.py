"""Values pushed from the hub."""
import re

from app.design.snapshot import one_line
from app.design.widgets.common import DASH, Ctx, fit_size, half_up

NUMBER = re.compile(r"-?[0-9]{1,12}(\.[0-9]+)?")


def grouped(raw: str) -> str:
    """1234567.5 -> 1.234.567,5 (at most two decimals)."""
    hundredths = half_up(abs(float(raw)) * 100)
    whole, part = hundredths // 100, hundredths % 100
    text = f"{whole:,}".replace(",", ".")
    if part:
        text += "," + f"{part:02d}".rstrip("0")
    return "-" + text if float(raw) < 0 and hundredths else text


def data(ctx: Ctx) -> None:
    key, form = ctx.props["key"], ctx.props["format"]
    entry = (ctx.snap.get("data") or {}).get(key) if key else None
    text, value, stale = DASH, None, False
    if entry:
        text = one_line(entry["value"]) or DASH
        stale = entry["age_s"] > ctx.props["stale_min"] * 60
        if NUMBER.fullmatch(text):
            value = float(text)
            if form != "text":
                text = grouped(text) + ("%" if form == "percent" else "")
    muted = ctx.palette["muted"]
    color = muted if stale else ctx.tone(value)
    caption = ctx.props["label"] or key.upper() or "DỮ LIỆU"
    ctx.card()
    top = ctx.label(f"{caption} · cũ" if stale else caption)
    if form == "text":
        size = ctx.style.get("size") or (18 if ctx.rect[3] >= 100 else 13)
        ctx.text(top, text, size, font=ctx.style.get("font") or ctx.text_font, color=color)
        return
    size = ctx.style.get("size") or fit_size(len(text), ctx.w, max(1, ctx.y + ctx.h - top), 12, 40)
    ctx.text(top, text, size, font=ctx.numbers_font, color=color)
