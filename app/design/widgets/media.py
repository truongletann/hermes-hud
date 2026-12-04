"""Image and weather."""
from app.design.weather_codes import LABELS
from app.design.widgets.common import DASH, Ctx, fit_size, half_up, line_height


def image(ctx: Ctx) -> None:
    asset = ctx.props["asset"]
    ctx.card()  # stays visible while the file is missing or broken
    if asset:
        left, top, width, height = ctx.rect
        op = {"op": "image", "x": left, "y": top, "w": width, "h": height, "asset": asset, "fit": ctx.props["fit"]}
        pos = [ctx.props["pos_x"], ctx.props["pos_y"]]
        if pos != [50, 50]:  # which part shows, like CSS object-position
            op["pos"] = pos
        ctx.ops.append(op)
        return
    ctx.text(ctx.y + (ctx.h - line_height(ctx.text_font, 14)) // 2, DASH, 14,
             color=ctx.palette["muted"], align="center")


def _hundredths(value: float) -> str:
    n = half_up(value * 100)
    return f"{'-' if n < 0 else ''}{abs(n) // 100}.{abs(n) % 100:02d}"


def place_key(place: dict) -> str:
    return f"{_hundredths(place['lat'])},{_hundredths(place['lon'])}"


def weather(ctx: Ctx) -> None:
    place = ctx.props["place"]
    reading = (ctx.snap.get("weather") or {}).get(place_key(place))
    muted = ctx.palette["muted"]
    temperature, condition, value, stale = DASH, "", None, True
    if reading:
        value = reading["temp_c"]
        if ctx.props["units"] == "f":
            value = value * 9 / 5 + 32
        temperature = f"{half_up(value)}°"
        condition = LABELS.get(reading["code"], "")
        stale = reading["age_s"] > 3600
    color = muted if stale else ctx.tone(value)
    ctx.card()
    if ctx.rect[3] <= 40:
        size = ctx.style.get("size") or 13
        top = ctx.y + (ctx.h - line_height(ctx.text_font, size)) // 2
        line = " ".join(part for part in (place.get("label", ""), temperature, condition) if part)
        ctx.text(top, line, size, color=color)
        return
    top = ctx.label(place.get("label", "") or "THỜI TIẾT")
    caption = line_height(ctx.text_font, 11)
    size = ctx.style.get("size") or fit_size(len(temperature) + 1, ctx.w, ctx.y + ctx.h - top - caption, 14, 44)
    below = ctx.text(top, temperature, size, font=ctx.numbers_font, color=color)
    if condition and below + caption <= ctx.y + ctx.h + 4:
        ctx.text(below, condition, 11, color=muted)
