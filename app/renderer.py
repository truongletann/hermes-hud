from datetime import datetime
from functools import lru_cache
from itertools import groupby
import math
from time import monotonic
import unicodedata

from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageOps

from app.config import ROOT
from app.state import Snapshot

FONT_PATH = ROOT / "assets" / "JetBrainsMono-Regular.ttf"
TITLE = "N100 HOMELAB // HERMES NODE"
STATE_COLORS = {
    "IDLE": "#8AA9CC",
    "RUNNING": "#50E4CA",
    "THINKING": "#BEADFF",
    "ERROR": "#FF8895",
    "OFFLINE": "#AAB8C8",
    "STALE": "#FFD185",
}


@lru_cache(maxsize=32)
def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_PATH), size)


def blend(background, foreground, amount: float) -> tuple[int, int, int]:
    return tuple(round(a + (b - a) * amount) for a, b in zip(background, foreground))


def clean(text: str) -> str:
    return " ".join("".join(
        " " if char.isspace() else char
        for char in unicodedata.normalize("NFC", text)
        if char.isspace() or not unicodedata.category(char).startswith("C")
    ).split())


def fitted(text: str, width: int, typeface: ImageFont.FreeTypeFont) -> str:
    if typeface.getlength(text) <= width:
        return text
    suffix = "…"
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if typeface.getlength(text[:middle] + suffix) <= width:
            low = middle
        else:
            high = middle - 1
    return text[:low].rstrip() + suffix if width >= typeface.getlength(suffix) else ""


def wrapped(text: str, width: int, max_lines: int, typeface: ImageFont.FreeTypeFont) -> list[str]:
    lines = []
    while text and len(lines) < max_lines:
        if typeface.getlength(text) <= width:
            lines.append(text)
            break
        if len(lines) == max_lines - 1:
            lines.append(fitted(text, width, typeface))
            break
        prefix = fitted(text, width, typeface)[:-1]
        cut = len(prefix)
        if text[cut:cut + 1] != " " and " " in prefix:
            cut = prefix.rindex(" ")
        cut = max(1, cut)
        lines.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    return lines


def sync_age(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m"
    if seconds < 86400:
        return f"{seconds // 3600}h"
    return f"{seconds // 86400}d"


def size_pair(used: int, total: int) -> str:
    return f"{used / 1e9:.1f}/{total / 1e9:.1f} GB"


class Dashboard:
    def __init__(self, orientation: str, frame_size: tuple[int, int], heartbeat_timeout: int):
        self.landscape = orientation == "LANDSCAPE"
        self.frame_size = frame_size
        self.heartbeat_timeout = heartbeat_timeout

    def render(self, snapshot: Snapshot, now: datetime | None = None, tick: float | None = None) -> Image.Image:
        now = now or datetime.now()
        tick = monotonic() if tick is None else tick
        width, height = (480, 320) if self.landscape else (320, 480)
        background = ImageColor.getrgb(snapshot.theme.background)
        accent = ImageColor.getrgb(snapshot.theme.accent)
        lightness = sum(a * b for a, b in zip(background, (0.2126, 0.7152, 0.0722)))
        foreground = (239, 246, 252) if lightness < 142 else (10, 16, 23)
        muted = blend(background, foreground, 0.72)
        border = blend(background, foreground, 0.21)
        card = blend(background, foreground, 0.065)
        image = Image.new("RGB", (width, height), background)
        draw = ImageDraw.Draw(image)

        def typeface(size: int) -> ImageFont.FreeTypeFont:
            return font(round(size * snapshot.theme.font_scale / 100))

        def label(x, y, text, size, fill=foreground, anchor="lt"):
            draw.text((x, y), text, font=typeface(size), fill=fill, anchor=anchor)

        margin = 12
        gap = 7
        content_width = width - 2 * margin
        telemetry = snapshot.telemetry
        online = bool(telemetry.lan_ip or telemetry.tailscale_ip)
        draw.rectangle((margin, 13, margin + 3, 24), fill=accent if online else muted)
        label(margin + 10, 13, TITLE, 12)
        net_x = width - margin
        network = [f"LAN  {telemetry.lan_ip or '—'}"]
        if telemetry.has_tailscale:
            network.append(f"TS   {telemetry.tailscale_ip or '—'}")
        clock = now.strftime("%H:%M:%S")
        clock_width = content_width - 10 - max(typeface(10).getlength(item) for item in network)
        clock_size = 30
        while typeface(clock_size).getlength(clock) > clock_width:
            clock_size -= 1
        label(margin, 34, clock, clock_size)
        for index, item in enumerate(network):
            label(net_x, 35 + index * 15, item, 10, muted, "rt")
        draw.line((margin, 68, width - margin - 1, 68), fill=border)

        temp = telemetry.temperature
        metrics = {
            "cpu": ("CPU", telemetry.cpu, f"{temp:.0f} °C" if temp is not None and math.isfinite(temp) else "— °C"),
            "ram": ("RAM", telemetry.ram_percent, size_pair(telemetry.ram_used, telemetry.ram_total)),
            "disk": ("DISK /", telemetry.disk_percent, size_pair(telemetry.disk_used, telemetry.disk_total)),
        }
        panels = [panel for panel in snapshot.theme.order if panel not in snapshot.theme.hidden]
        rows = []
        if self.landscape:
            for is_agent, group in groupby(panels, key=lambda panel: panel == "hermes"):
                rows.append(tuple(group))
        else:
            rows = [(panel,) for panel in panels]

        y = 79
        metric_height = 59 if self.landscape else 62
        agent_height = height - margin - y - sum(metric_height for row in rows if row != ("hermes",))
        agent_height -= max(0, len(rows) - 1) * gap
        for row in rows:
            if row == ("hermes",):
                self._agent(draw, label, typeface, snapshot, tick, margin, y, content_width,
                            agent_height, card, border, muted)
                y += agent_height + gap
                continue
            for index, panel in enumerate(row):
                available = content_width - (len(row) - 1) * gap
                left = margin + (available * index) // len(row) + gap * index
                right = margin + (available * (index + 1)) // len(row) + gap * index
                name, percent, detail = metrics[panel]
                draw.rounded_rectangle((left, y, right - 1, y + metric_height - 1), 8, fill=card, outline=border)
                label(left + 9, y + 8, name, 12)
                label(right - 9, y + 8, f"{percent:.0f}%", 12, foreground, "rt")
                label(left + 9, y + 26, fitted(detail, right - left - 18, typeface(11)), 11, muted)
                track_left, track_right = left + 9, right - 10
                track_y = y + metric_height - 13
                draw.rounded_rectangle((track_left, track_y, track_right, track_y + 4), 2, fill=border)
                filled = round((track_right - track_left + 1) * max(0, min(100, percent)) / 100)
                if filled:
                    draw.rounded_rectangle((track_left, track_y, track_left + filled - 1, track_y + 4), 2, fill=accent)
            y += metric_height + gap

        if image.size != self.frame_size:
            image = ImageOps.pad(image, self.frame_size, method=Image.Resampling.LANCZOS, color=background)
        return image

    def _agent(self, draw, label, typeface, snapshot, tick, x, y, width, height, card, border, muted):
        agent = snapshot.agent
        age = max(0, int(tick - snapshot.agent_received)) if snapshot.agent_received is not None else None
        status = agent.state if agent else "OFFLINE"
        if age is not None and age >= self.heartbeat_timeout:
            status = "OFFLINE" if age >= 2 * self.heartbeat_timeout or status == "OFFLINE" else "STALE"
        right = x + width - 1
        draw.rounded_rectangle((x, y, right, y + height - 1), 8, fill=card, outline=border)
        label(x + 10, y + 13, "HERMES AGENT", 12)
        badge_width = math.ceil(typeface(10).getlength(status)) + 16
        badge_right = right - 9
        draw.rounded_rectangle((badge_right - badge_width, y + 7, badge_right, y + 27), 6, fill=STATE_COLORS[status])
        label(badge_right - 8, y + 13, status, 10, (10, 16, 23), "rt")

        pills = ["Last sync: " + (f"{sync_age(age)} ago" if age is not None else "—")]
        if agent:
            pills[0:0] = [f"{'VPS' if key.lower() == 'vps' else clean(key).capitalize()}: {clean(str(value))}"
                         for key, value in agent.meta.items() if value is not None and clean(key)]
        pill_font = typeface(10)
        pill_rows = 2 if height >= 145 else 1
        pill_top = y + height - 9 - pill_rows * 21
        task = clean(agent.task) if agent else "Waiting for the first Hermes heartbeat"
        task = task or "No active task"
        line_height = typeface(14).size + 5
        for index, line in enumerate(wrapped(task, width - 22, max(1, (pill_top - y - 33) // line_height), typeface(14))):
            label(x + 10, y + 34 + index * line_height, line, 14)

        left = x + 10
        # Reserve space for the last-sync label by drawing it first.
        for pill in [pills[-1], *pills[:-1]]:
            pill = fitted(pill, width - 34, pill_font)
            pill_width = math.ceil(pill_font.getlength(pill)) + 12
            if left + pill_width > right - 9:
                left = x + 10
                pill_top += 21
            if pill_top + 17 >= y + height - 3:
                break
            draw.rounded_rectangle((left, pill_top, left + pill_width, pill_top + 17), 4, outline=border)
            label(left + 6, pill_top + 4, pill, 10, muted)
            left += pill_width + 5
