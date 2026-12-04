"""Display list -> Pillow image. Shapes are supersampled so edges stay smooth."""
from functools import lru_cache
import logging
import math
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageOps

from app.design.fonts import font

log = logging.getLogger(__name__)
SCALE = 4
ELLIPSIS = "…"
MAX_ASSET_PIXELS = 4096 * 4096
MAX_SIDE = 960  # twice the screen; larger sources only cost memory


class AssetStore:
    """Images saved as <dir>/<sha256>; missing or broken files simply do not draw."""

    def __init__(self, directory: Path | None):
        self.directory = directory
        self._cache: dict[str, Image.Image] = {}
        self._sized: dict[tuple, tuple] = {}
        self._broken: dict[str, int] = {}  # sha -> mtime of the unreadable file

    def get(self, sha: str) -> Image.Image | None:
        if sha in self._cache:
            return self._cache[sha]
        if self.directory is None or len(sha) != 64 or not all(c in "0123456789abcdef" for c in sha):
            return None
        path = self.directory / sha
        try:
            modified = path.stat().st_mtime_ns
            if self._broken.get(sha) == modified:
                return None
            with Image.open(path) as source:
                if source.width * source.height > MAX_ASSET_PIXELS:
                    return None
                picture = source.convert("RGBA")
            picture.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
        except FileNotFoundError:
            return None
        except (OSError, ValueError, Image.DecompressionBombError):
            log.warning("Unreadable image asset %s", sha, exc_info=True)
            try:
                self._broken[sha] = path.stat().st_mtime_ns
            except OSError:
                pass
            return None
        if len(self._cache) >= 16:
            self._cache.pop(next(iter(self._cache)))
        self._cache[sha] = picture
        return picture

    def sized(self, sha: str, size: tuple[int, int], fit: str, pos: tuple[int, int] = (50, 50)):
        """(picture scaled for the box, offset inside it) or None; scaled once."""
        key = (sha, size, fit, pos)
        if key not in self._sized:
            picture = self.get(sha)
            if picture is None:
                return None
            if len(self._sized) >= 32:
                self._sized.pop(next(iter(self._sized)))
            self._sized[key] = _fitted(picture, size, fit, pos)
        return self._sized[key]


def _shape(image: Image.Image, box: tuple[int, int, int, int], color: str, draw_fn) -> None:
    """Draw on a 4x mask covering `box`, then paint `color` through it."""
    left, top, width, height = box
    if width <= 0 or height <= 0:
        return
    mask = Image.new("L", (width * SCALE, height * SCALE), 0)
    draw_fn(ImageDraw.Draw(mask))
    image.paste(ImageColor.getrgb(color), (left, top), mask.reduce(SCALE))


def _rounded(draw: ImageDraw.ImageDraw, width: int, height: int, radius: int, inset: int, fill: int) -> None:
    w, h, i = width * SCALE, height * SCALE, inset * SCALE
    if w - 2 * i <= 0 or h - 2 * i <= 0:
        return
    r = max(0, min(radius - inset, (min(width, height) - 2 * inset) // 2)) * SCALE
    draw.rounded_rectangle((i, i, w - i - 1, h - i - 1), r, fill=fill)


def _rect(image, op, _assets) -> None:
    width, height, radius = op["w"], op["h"], op.get("radius", 0)
    box = (op["x"], op["y"], width, height)
    border = op.get("stroke_w", 0) if op.get("stroke") else 0
    if op.get("fill"):
        _shape(image, box, op["fill"], lambda d: _rounded(d, width, height, radius, 0, 255))
    if border:
        def ring(draw):
            _rounded(draw, width, height, radius, 0, 255)
            _rounded(draw, width, height, radius, border, 0)
        _shape(image, box, op["stroke"], ring)


def fit_text(typeface, text: str, width: int, tracking: int) -> str:
    """Trim with an ellipsis so the tracked text is no wider than `width`."""
    def measure(value: str) -> float:
        return typeface.getlength(value) + tracking * max(0, len(value) - 1)

    if measure(text) <= width:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if measure(text[:middle].rstrip() + ELLIPSIS) <= width:
            low = middle
        else:
            high = middle - 1
    return text[:low].rstrip() + ELLIPSIS if measure(ELLIPSIS) <= width else ""


def _text(image, op, _assets) -> None:
    typeface = font(op["font"], op["size"])
    tracking, width = op.get("tracking", 0), op["w"]
    ellipsis = op.get("fit", "ellipsis") == "ellipsis"
    value = fit_text(typeface, op["text"], width, tracking) if ellipsis else op["text"]
    if not value:
        return
    length = typeface.getlength(value) + tracking * max(0, len(value) - 1)
    offset = {"left": 0, "center": (width - length) / 2, "right": width - length}[op.get("align", "left")]
    draw = ImageDraw.Draw(image)
    x, y = op["x"] + round(offset), op["baseline"]
    color = ImageColor.getrgb(op["color"])
    if not tracking:
        draw.text((x, y), value, font=typeface, fill=color, anchor="ls")
        return
    for char in value:
        draw.text((round(x), y), char, font=typeface, fill=color, anchor="ls")
        x += typeface.getlength(char) + tracking


def _arc(image, op, _assets) -> None:
    r, sweep = op["r"], op["sweep_deg"]
    if r <= 0 or sweep <= 0:
        return
    start = op["start_deg"] - 90
    _shape(image, (op["cx"] - r, op["cy"] - r, 2 * r, 2 * r), op["color"], lambda d: d.arc(
        (0, 0, 2 * r * SCALE - 1, 2 * r * SCALE - 1), start, start + min(360, sweep), fill=255,
        width=op["width"] * SCALE))


def _poly(image, op, _assets) -> None:
    points, width = op["points"], op["width"]
    left = min(p[0] for p in points) - width
    top = min(p[1] for p in points) - width
    box = (left, top, max(p[0] for p in points) + width + 1 - left, max(p[1] for p in points) + width + 1 - top)
    scaled = [((x - left + 0.5) * SCALE, (y - top + 0.5) * SCALE) for x, y in points]
    _shape(image, box, op["color"], lambda d: d.line(scaled, fill=255, width=width * SCALE, joint="curve"))


def _dot(image, op, _assets) -> None:
    r = op["r"]
    _shape(image, (op["x"] - r, op["y"] - r, 2 * r, 2 * r), op["color"],
           lambda d: d.ellipse((0, 0, 2 * r * SCALE - 1, 2 * r * SCALE - 1), fill=255))


def _fitted(picture: Image.Image, size: tuple[int, int], fit: str,
            pos: tuple[int, int] = (50, 50)) -> tuple[Image.Image, tuple[int, int]]:
    if fit == "cover":
        centering = (pos[0] / 100, pos[1] / 100)
        return ImageOps.fit(picture, size, method=Image.Resampling.LANCZOS, centering=centering), (0, 0)
    ratio = min(size[0] / picture.width, size[1] / picture.height)
    scaled = picture.resize((max(1, round(picture.width * ratio)), max(1, round(picture.height * ratio))),
                            Image.Resampling.LANCZOS)
    return scaled, ((size[0] - scaled.width) * pos[0] // 100, (size[1] - scaled.height) * pos[1] // 100)


def _image(image, op, assets) -> None:
    pos = tuple(op.get("pos", (50, 50)))
    found = assets.sized(op["asset"], (op["w"], op["h"]), op["fit"], pos) if assets else None
    if found is None:
        return
    scaled, (dx, dy) = found
    image.paste(scaled, (op["x"] + dx, op["y"] + dy), scaled)


@lru_cache(maxsize=4)
def _gradient(size: tuple[int, int], start: str, end: str, angle: int) -> Image.Image:
    """CSS linear-gradient: 0 deg points up, 90 deg points right."""
    width, height = size
    dx, dy = math.sin(math.radians(angle)), -math.cos(math.radians(angle))
    length = abs(width * dx) + abs(height * dy)
    mask = Image.new("L", size)
    mask.putdata([
        round(255 * max(0.0, min(1.0, ((x + 0.5 - width / 2) * dx + (y + 0.5 - height / 2) * dy) / length + 0.5)))
        for y in range(height) for x in range(width)
    ])
    return Image.composite(Image.new("RGB", size, end), Image.new("RGB", size, start), mask)


def _background(size: tuple[int, int], op: dict, assets) -> Image.Image:
    kind = op["kind"]
    if kind == "gradient":
        return _gradient(size, op["from"], op["to"], op["angle"]).copy()
    if kind == "color":
        return Image.new("RGB", size, op["color"])
    image = Image.new("RGB", size, "#000000")
    found = assets.sized(op["asset"], size, op["fit"]) if assets else None
    if found is not None:
        scaled, offset = found
        image.paste(scaled, offset, scaled)
        if op["dim"]:
            image = Image.blend(image, Image.new("RGB", size, "#000000"), op["dim"] / 100)
    return image


DRAW = {"rect": _rect, "text": _text, "arc": _arc, "poly": _poly, "dot": _dot, "image": _image}


def raster(ops: list[dict], size: tuple[int, int], assets: AssetStore | None = None) -> Image.Image:
    image = _background(size, ops[0], assets)
    for op in ops[1:]:
        try:
            DRAW[op["op"]](image, op, assets)
        except Exception:  # skip the op, keep the screen
            log.exception("Could not draw a %s op", op.get("op"))
    return image
