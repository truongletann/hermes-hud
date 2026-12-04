"""cpu, temp, ram, disk, net, uptime."""
from app.design.widgets.common import (DASH, Ctx, ascent, clamp, decimal, duration, fit_size, half_up, line_height, percent,
                                       rate, size_pair)


def _usage(pair):
    """(percent, 'used/total GB') from [used, total] bytes, or (None, '')."""
    if not pair or not pair[1]:
        return None, ""
    return pair[0] * 100 / pair[1], size_pair(pair[0], pair[1])


def _readings(ctx: Ctx):
    """label, value (percent or degrees), display text, detail line, history samples."""
    sys, history = ctx.snap.get("sys", {}), ctx.snap.get("history", {})
    kind = ctx.widget["type"]
    temp = sys.get("temp")
    if kind == "cpu":
        label = "CPU"
        if ctx.props["show_temp"] and temp is not None:
            label += f" · {half_up(temp)} °C"
        value = sys.get("cpu")
        cores, freq = sys.get("cores"), sys.get("freq")
        facts = [f"{int(cores)} cores"] if cores else []
        if freq:
            facts.append(f"{decimal(freq / 1000)} GHz")
        return label, value, percent(value), " · ".join(facts), history.get("cpu")
    if kind == "temp":
        text = DASH if temp is None else f"{half_up(temp)}°"
        return "TEMP", temp, text, "", history.get("temp")
    if kind == "ram":
        value, detail = _usage(sys.get("ram"))
        return "RAM", value, percent(value), detail, history.get("ram")
    mount = ctx.props["mount"]
    value, detail = _usage((sys.get("disks") or {}).get(mount))
    return f"DISK {mount}", value, percent(value), detail, None


def _one_line(ctx: Ctx, text: str, color: str) -> None:
    """One-row widgets: a single centred line, no caption."""
    ctx.card()
    size = ctx.style.get("size") or 11
    top = ctx.y + (ctx.h - line_height(ctx.text_font, size)) // 2
    ctx.text(top, text, size, color=color)


def _aside(ctx: Ctx, label: str, detail: str, number: tuple | None = None) -> None:
    """A detail with no line of its own goes right of the caption, with 3 characters of air.
    A CPU's two facts that do not fit there go right of the number (`number` is its top,
    text, size and font): both, or the second one while the first stays by the caption."""
    if not detail:
        return
    size = ctx.label_size
    facts = detail.split(" · ")

    def fits_caption(text: str) -> bool:
        return (len(label) + len(text) + 3) * size * 6 // 10 <= ctx.w

    def beside(text: str) -> bool:
        if number is None:
            return False
        top, shown, number_size, font = number
        if len(shown) * number_size * 6 // 10 + (len(text) + 2) * size * 6 // 10 > ctx.w:
            return False
        ctx.text(top + ascent(font, number_size) - ascent(ctx.text_font, size), text, size,
                 color=ctx.palette["muted"], align="right")
        return True

    def caption(text: str) -> bool:
        if not fits_caption(text):
            return False
        ctx.text(ctx.y, text, size, color=ctx.palette["muted"], align="right")
        return True

    if caption(detail) or (len(facts) > 1 and beside(detail)):
        return
    caption(facts[0])
    if len(facts) > 1:
        beside(facts[1])


def gauge(ctx: Ctx) -> None:
    label, value, text, detail, samples = _readings(ctx)
    view = ctx.props["view"]
    if ctx.rect[3] <= 40:
        name = label.split(" · ")[0]
        _one_line(ctx, f"{name} {text}", ctx.tone(value))
        return
    ctx.card()
    top = ctx.label(label)
    bottom = ctx.y + ctx.h
    shown = False
    room = max(1, bottom - top)
    level = 0 if value is None else max(0, min(100, value))
    tone, ink = ctx.tone(value), ctx.tone(value, "accent")
    font = ctx.numbers_font

    if view == "ring":
        diameter = min(ctx.w, room)
        radius = diameter // 2
        cx, cy = ctx.x + ctx.w // 2, top + room // 2
        width = max(3, diameter // 10)
        arc = {"op": "arc", "cx": cx, "cy": cy, "r": radius, "width": width, "start_deg": 0}
        ctx.ops.append({**arc, "sweep_deg": 360, "color": ctx.track})
        sweep = half_up(level * 360 / 100)
        if sweep:
            ctx.ops.append({**arc, "sweep_deg": sweep, "color": ink})
        size = ctx.style.get("size") or clamp(diameter * 26 // 100, 10, 48)
        ctx.text(cy - line_height(font, size) // 2, text, size, font=font, color=tone,
                 x=cx - radius, w=2 * radius, align="center")
        _aside(ctx, label, detail)
        return

    if view == "history":
        size = ctx.style.get("size") or fit_size(len(text), ctx.w, room // 2 + 6, 12, 40)
        plot = ctx.text(top, text, size, font=font, color=tone)
        # The detail takes a line of its own only while the sparkline keeps 16 px.
        under = detail and bottom - plot - line_height(ctx.text_font, 11) - 2 >= 16
        if under:
            plot = ctx.text(plot, detail, 11, color=ctx.palette["muted"])
        plot += 2
        ctx.history(samples, ctx.props["history_s"] // 2, ctx.x, plot, ctx.w, bottom - plot, 100, ink)
        if not under:
            _aside(ctx, label, detail, (top, text, size, font))
        return

    bar = view == "bar"
    usable = room - (8 if bar else 0)
    size = ctx.style.get("size") or fit_size(len(text), ctx.w, usable, 12, 40)
    limit = bottom - (8 if bar else 0)
    if not bar:
        block = line_height(font, size) + (line_height(ctx.text_font, 11) if detail else 0)
        top += max(0, (limit - top - block) // 2)
    below = ctx.text(top, text, size, font=font, color=tone)
    if detail and below + line_height(ctx.text_font, 11) <= limit:
        ctx.text(below, detail, 11, color=ctx.palette["muted"])
        shown = True
    if bar:
        ctx.box(ctx.x, bottom - 4, ctx.w, 4, ctx.track, 2)
        ctx.box(ctx.x, bottom - 4, half_up(ctx.w * level / 100), 4, ink, 2)
    if not shown:
        _aside(ctx, label, detail, (top, text, size, font))


def net(ctx: Ctx) -> None:
    nets = ctx.snap.get("sys", {}).get("net") or {}
    iface = ctx.props["iface"]
    name = next(iter(nets), None) if iface == "auto" else iface
    up, down = nets.get(name) or (None, None)
    show, view = ctx.props["show"], ctx.props["view"]
    if ctx.rect[3] <= 40:
        parts = ([f"down {rate(down)}"] if show != "up" else []) + ([f"up {rate(up)}"] if show != "down" else [])
        _one_line(ctx, " · ".join(parts), ctx.tone(down if show != "up" else up))
        return
    ctx.card()
    top = ctx.label("NETWORK" if iface == "auto" else f"NETWORK {iface}")
    bottom = ctx.y + ctx.h
    lines = []
    if show != "up":
        lines.append((f"down {rate(down)}", down, "net_down"))
    if show != "down":
        lines.append((f"up {rate(up)}", up, "net_up"))
    muted = ctx.palette["muted"]

    if view == "history":
        summary = " · ".join(line[0] for line in lines)
        plot = ctx.text(top, summary, ctx.style.get("size") or 11, font=ctx.numbers_font,
                        color=ctx.tone(lines[0][1])) + 2
        history = ctx.snap.get("history", {})
        series = [(history.get(key) or {}).get(name) or [] for _, _, key in lines]
        vmax = max([1024] + [v for values in series for v in values])
        for values, color in zip(series, (ctx.color("accent"), muted)):
            ctx.history(values, ctx.props["history_s"] // 2, ctx.x, plot, ctx.w, bottom - plot, vmax, color)
        return

    longest = max(len(line[0]) for line in lines)
    size = ctx.style.get("size") or min(13 if len(lines) > 1 else 24, fit_size(longest, ctx.w, bottom - top))
    y = top
    for index, (text, value, _) in enumerate(lines):
        if index and y + line_height(ctx.numbers_font, size) > bottom + 4:
            break
        color = muted if index and not ctx.hot(value) else ctx.tone(value)
        y = ctx.text(y, text, size, font=ctx.numbers_font, color=color) + 1


def uptime(ctx: Ctx) -> None:
    seconds = ctx.snap.get("sys", {}).get("uptime_s")
    text = duration(seconds)
    if ctx.rect[3] <= 40:
        _one_line(ctx, f"uptime {text}", ctx.tone(seconds))
        return
    ctx.card()
    top = ctx.label("UPTIME")
    size = ctx.style.get("size") or fit_size(len(text), ctx.w, ctx.y + ctx.h - top, 11, 28)
    ctx.text(top, text, size, font=ctx.numbers_font, color=ctx.tone(seconds))
