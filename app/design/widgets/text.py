"""Free text with variables."""
from datetime import datetime
import re

from app.design.widgets.common import DASH, Ctx, clamp, line_height

VARIABLE = re.compile(r"\{([a-z_]+)\}")


def expand_vars(text: str, snap: dict) -> str:
    now = datetime.fromisoformat(snap["now"])
    known = {key: (snap.get("vars") or {}).get(key) for key in ("ten_may", "ip_lan", "ip_tailscale", "hostname")}
    known["ngay"] = f"{now.day:02d}/{now.month:02d}/{now.year}"
    known["gio"] = f"{now.hour:02d}:{now.minute:02d}"
    return VARIABLE.sub(lambda m: (known[m[1]] or DASH) if m[1] in known else m[0], text)


def printable(text: str) -> str:
    """Newlines stay; other control characters become spaces or vanish."""
    return "".join(" " if c == "\t" else c for c in text if c in "\t\n" or ord(c) >= 32)


def free_text(ctx: Ctx) -> None:
    ctx.card()
    font = ctx.style.get("font") or ctx.text_font
    lines = printable(expand_vars(ctx.props["content"], ctx.snap)).split("\n")
    size = ctx.style.get("size") or (13 if ctx.rect[3] <= 40 else clamp(ctx.h // (len(lines) * 2), 13, 28))
    step = line_height(font, size)
    lines = lines[:max(1, ctx.h // step)]
    top = ctx.y + max(0, (ctx.h - step * len(lines)) // 2)
    for line in lines:
        top = ctx.text(top, line, size, font=font, align=ctx.props["align"], tracking=ctx.props["tracking"])
