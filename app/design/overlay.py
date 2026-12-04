"""Agent status drawn over any design (atlas section 16)."""
from PIL import Image, ImageDraw

from app.design.fonts import font

AMBER = "#F2A541"
DARK = "#0B1016"
TEXT = "#EEF3F7"
MUTED = "#8FA1B3"


def show_code(code: str) -> str:
    return f"{code[:3]}-{code[3:]}"


def _updating(size: tuple[int, int], version: str) -> Image.Image:
    image = Image.new("RGB", size, DARK)
    draw = ImageDraw.Draw(image)
    cx, cy = size[0] // 2, size[1] // 2
    draw.text((cx, cy - 36), "ĐANG CẬP NHẬT HUD", font=font("mono", 13), fill=MUTED, anchor="ms")
    draw.text((cx, cy + 16), version, font=font("mono-bold", 40), fill=AMBER, anchor="ms")
    draw.text((cx, cy + 48), "khoảng 20 giây", font=font("mono", 12), fill=MUTED, anchor="ms")
    return image


def _corner(draw: ImageDraw.ImageDraw, size: tuple[int, int], lines: list[tuple[str, str, int, str]]) -> None:
    """A small right-aligned box in the bottom-right corner."""
    faces = [font(ident, points) for _, ident, points, _ in lines]
    width = int(max(face.getlength(line[0]) for face, line in zip(faces, lines))) + 20
    height = sum(points + 6 for _, _, points, _ in lines) + 10
    left, top = size[0] - width - 6, size[1] - height - 6
    draw.rounded_rectangle((left, top, left + width - 1, top + height - 1), 6, fill=DARK, outline=AMBER)
    y = top + 6
    for face, (value, _, points, color) in zip(faces, lines):
        y += points
        draw.text((left + width - 10, y), value, font=face, fill=color, anchor="rs")
        y += 6


def overlay(image: Image.Image, status: dict) -> Image.Image:
    """status: {offline, pairing: code|None, pairing_hint: str|None, updating: version|None}."""
    if status.get("updating"):
        return _updating(image.size, status["updating"])
    image = image.copy()
    draw = ImageDraw.Draw(image)
    if status.get("offline"):
        draw.ellipse((image.width - 10, 4, image.width - 5, 9), fill=AMBER)
    if status.get("pairing"):
        _corner(draw, image.size, [(show_code(status["pairing"]), "mono-bold", 20, AMBER),
                                   ("mã ghép · hud.core47.xyz", "mono", 10, TEXT)])
    elif status.get("pairing_hint"):
        _corner(draw, image.size, [(status["pairing_hint"], "mono", 10, MUTED)])
    return image
