"""Integer-only geometry and formatting shared by the widgets.

The hub ports this file to TypeScript; keep every rounding rule explicit.
"""
from dataclasses import dataclass
import math

from app.design.fonts import metrics

DASH = "—"


def half_up(value: float) -> int:
    return math.floor(value + 0.5)


def ascent(font: str, size: int) -> int:
    m = metrics(font)
    return (m["ascent"] * size * 2 + m["upm"]) // (2 * m["upm"])


def line_height(font: str, size: int) -> int:
    m = metrics(font)
    return ((m["ascent"] - m["descent"]) * size * 2 + m["upm"]) // (2 * m["upm"])


def mix(a: str, b: str, percent: int) -> str:
    """a moved `percent` of the way to b."""
    channels = ((int(a[i:i + 2], 16) * (100 - percent) + int(b[i:i + 2], 16) * percent + 50) // 100
                for i in (1, 3, 5))
    return "#" + "".join(f"{c:02X}" for c in channels)


def clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def fit_size(chars: int, width: int, height: int, low: int = 10, high: int = 96) -> int:
    """Largest size for `chars` digits (about 0.6 em each) in the box."""
    return clamp(min(width * 10 // (max(1, chars) * 6), height * 3 // 4), low, high)


def decimal(value: float) -> str:
    """One decimal with a Vietnamese comma; whole from 100 up or when .0."""
    if value >= 100:
        return str(half_up(value))
    tenths = half_up(value * 10)
    return f"{tenths // 10},{tenths % 10}" if tenths % 10 else str(tenths // 10)


def percent(value) -> str:
    return DASH if value is None else f"{half_up(value)}%"


def size_pair(used: float, total: float) -> str:
    return f"{decimal(used / 1e9)}/{decimal(total / 1e9)} GB"


def rate(bytes_per_second) -> str:
    if bytes_per_second is None:
        return DASH
    if bytes_per_second < 1000:
        return f"{half_up(bytes_per_second)} B/s"
    if bytes_per_second < 999_500:
        return f"{half_up(bytes_per_second / 1000)} KB/s"
    return f"{decimal(bytes_per_second / 1e6)} MB/s"


def duration(seconds) -> str:
    if seconds is None:
        return DASH
    minutes = int(seconds) // 60
    days, hours, minutes = minutes // 1440, minutes // 60 % 24, minutes % 60
    if days:
        return f"{days} ngày {hours} giờ"
    if hours:
        return f"{hours} giờ {minutes} phút"
    return f"{minutes} phút"


@dataclass
class Ctx:
    """One widget being laid out: its rect, padded inner box, theme and ops."""
    widget: dict
    theme: dict
    snap: dict
    rect: tuple[int, int, int, int]
    ops: list

    def __post_init__(self):
        self.style = self.widget["style"]
        self.props = self.widget["props"]
        self.palette = {key: value.upper() for key, value in self.theme["palette"].items()}
        left, top, width, height = self.rect
        self.has_card = self.style.get("card", self.theme["card"]["fill"])
        pad_x, pad_y = (10, 8) if self.has_card else (4, 4)
        if height <= 40:
            pad_y = 2
        self.x, self.y = left + pad_x, top + pad_y
        self.w, self.h = max(1, width - 2 * pad_x), max(1, height - 2 * pad_y)

    @property
    def numbers_font(self) -> str:
        return self.style.get("font") or self.theme["fonts"]["numbers"]

    @property
    def text_font(self) -> str:
        return self.theme["fonts"]["text"]

    def color(self, fallback: str = "text") -> str:
        chosen = self.style.get("color")
        return chosen.upper() if chosen else self.palette[fallback]

    def hot(self, value) -> bool:
        limit = self.style.get("warn_at")
        return limit is not None and value is not None and value >= limit

    def tone(self, value, fallback: str = "text") -> str:
        return self.palette["warn"] if self.hot(value) else self.color(fallback)

    @property
    def track(self) -> str:
        return mix(self.palette["card"], self.palette["muted"], 25)

    def card(self) -> None:
        card = self.theme["card"]
        if not self.has_card:
            return
        left, top, width, height = self.rect
        op = {"op": "rect", "x": left, "y": top, "w": width, "h": height, "radius": card["radius"],
              "fill": self.palette["card"]}
        if card["border"]:
            op["stroke"] = mix(self.palette["card"], self.palette["muted"], 45)
            op["stroke_w"] = card["border"]
        self.ops.append(op)

    def box(self, x: int, y: int, w: int, h: int, fill: str, radius: int = 0) -> None:
        if w > 0 and h > 0:
            self.ops.append({"op": "rect", "x": x, "y": y, "w": w, "h": h, "radius": radius, "fill": fill})

    def text(self, top: int, text: str, size: int, *, font: str | None = None, color: str | None = None,
             x: int | None = None, w: int | None = None, align: str = "left", tracking: int = 0) -> int:
        """Emit a line whose line box starts at `top`; returns its bottom."""
        font = font or self.text_font
        room = self.rect[1] + self.rect[3] - top
        while size > 6 and line_height(font, size) > room:  # never spill into the row below
            size -= 1
        self.ops.append({"op": "text", "x": self.x if x is None else x, "baseline": top + ascent(font, size),
                         "w": self.w if w is None else w, "text": text, "font": font, "size": size,
                         "color": color or self.color(), "align": align, "tracking": tracking, "fit": "ellipsis"})
        return top + line_height(font, size)

    @property
    def label_size(self) -> int:
        return 12 if self.rect[3] >= 150 else 10

    def label(self, text: str) -> int:
        """Muted caption at the top of the inner box; returns the body top."""
        return self.text(self.y, text, self.label_size, color=self.palette["muted"]) + 2

    def history(self, samples, count: int, x: int, y: int, w: int, h: int, vmax: float, color: str) -> None:
        """Polyline of the last `count` samples, right-aligned, peak per slot."""
        if h < 4 or w < 4:
            return
        values = ([None] * count + list(samples or []))[-count:]
        slots = max(2, min(count, w // 3))
        points = []
        for index in range(slots):
            bucket = [v for v in values[index * count // slots:(index + 1) * count // slots] if v is not None]
            if bucket:
                level = max(0.0, min(1.0, max(bucket) / vmax))
                points.append([x + index * (w - 1) // (slots - 1), y + h - 1 - half_up(level * (h - 1))])
        if len(points) >= 2:
            self.ops.append({"op": "poly", "points": points, "color": color, "width": 2})
