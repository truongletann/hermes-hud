"""Hermes agent status; draws nothing on machines without Hermes."""
from app.design.snapshot import one_line
from app.design.widgets.common import Ctx, line_height, mix


def hermes(ctx: Ctx) -> None:
    if not ctx.snap.get("has_hermes"):
        return
    report = ctx.snap.get("hermes")
    show = ctx.props["show"]
    state = report["state"] if report else "OFFLINE"
    task = one_line(report["task"]) if report else ""
    task = task or ("Không có việc đang chạy" if report else "Chờ nhịp đầu tiên của Hermes")
    stale = bool(report) and report["age_s"] > ctx.props["stale_s"]
    muted = ctx.palette["muted"]
    if stale or state == "OFFLINE":
        ink = muted
    elif state == "ERROR":
        ink = ctx.palette["warn"]
    else:
        ink = ctx.color("accent")
    status = f"{state} · cũ" if stale else state
    ctx.card()
    top = ctx.label("HERMES")
    bottom = ctx.y + ctx.h

    if show == "status":
        size = ctx.style.get("size") or min(24, max(12, (bottom - top) * 2 // 3))
        middle = top + line_height(ctx.numbers_font, size) // 2
        ctx.ops.append({"op": "dot", "x": ctx.x + 5, "y": middle, "r": 5, "color": ink})
        ctx.text(top, status, size, font=ctx.numbers_font, color=ink, x=ctx.x + 18, w=max(1, ctx.w - 18))
        return

    if show == "both":
        width = min(ctx.w - 56, len(status) * 6 + 12)
        if width > 20:
            left = ctx.x + ctx.w - width
            ctx.box(left, ctx.y - 2, width, 16, ink, 4)
            ctx.text(ctx.y, status, 10, color=mix(ink, "#000000", 85), x=left, w=width, align="center")
        top += 2
    size = ctx.style.get("size") or (14 if ctx.rect[3] >= 100 else 13)
    ctx.text(top, task, size, color=muted if stale else ctx.color())
