"""Clock and calendar."""
from datetime import datetime
from zoneinfo import ZoneInfo

from app.design.widgets.common import Ctx, fit_size, line_height

WEEKDAYS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật")
SHORT = ("Th 2", "Th 3", "Th 4", "Th 5", "Th 6", "Th 7", "CN")


def zoned(now: datetime, device: str | None, wanted: str) -> datetime:
    """The device-local `now` seen in another zone; device time if unknown."""
    if wanted == "device" or not device:
        return now
    try:
        return now.replace(tzinfo=ZoneInfo(device)).astimezone(ZoneInfo(wanted)).replace(tzinfo=None)
    except (KeyError, ValueError, OSError):
        return now


def clock(ctx: Ctx) -> None:
    now = zoned(datetime.fromisoformat(ctx.snap["now"]), ctx.snap.get("tz"), ctx.props["tz"])
    hour = now.hour if ctx.props["h24"] else (now.hour % 12 or 12)
    time = f"{hour:02d}:{now.minute:02d}"
    if ctx.props["seconds"]:
        time += f":{now.second:02d}"
    if not ctx.props["h24"]:
        time += " CH" if now.hour >= 12 else " SA"
    style = ctx.props["date"]
    date = ""
    if style == "short":
        date = f"{SHORT[now.weekday()]}, {now.day:02d}/{now.month:02d}"
    elif style == "long":
        date = f"{WEEKDAYS[now.weekday()]} · {now.day:02d}.{now.month:02d}.{now.year}"
    ctx.card()
    font = ctx.numbers_font
    date_size = 14 if ctx.rect[3] >= 150 else 11
    reserve = line_height(ctx.text_font, date_size) + 4 if date else 0
    if reserve and ctx.h - reserve < 14:
        date, reserve = "", 0
    size = fit_size(len(time), ctx.w, ctx.h - reserve, 12, ctx.style.get("size") or 96)
    block = line_height(font, size) + reserve
    top = ctx.y + max(0, (ctx.h - block) // 2)
    align = "left" if date else "center"
    below = ctx.text(top, time, size, font=font, align=align)
    if date:
        ctx.text(below + 4, date, date_size, color=ctx.palette["muted"], align=align)
