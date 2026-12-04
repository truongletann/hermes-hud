import pytest
from PIL import Image, ImageChops

from app.design.fonts import font
from app.design.golden import FIXTURES, cases, render_png
from app.design.overlay import overlay
from app.design.raster import AssetStore, fit_text, raster

CASES = {case["name"]: case for case in cases()}
BG = {"op": "bg", "kind": "color", "color": "#000000"}


def same(a: Image.Image, b: Image.Image) -> bool:
    return a.size == b.size and ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getbbox() is None


@pytest.mark.parametrize("name", sorted(CASES))
def test_png_matches_golden(name):
    with Image.open(FIXTURES / "png" / f"{name}.png") as golden:
        assert same(render_png(CASES[name]), golden)


def test_long_text_is_cut_and_stays_inside_its_box():
    face = font("mono", 14)
    cut = fit_text(face, "một hai ba bốn năm sáu bảy tám chín mười", 100, 0)
    assert cut.endswith("…") and face.getlength(cut) <= 100
    assert face.getlength(fit_text(face, "abcdefghijklmnop", 60, 3)) + 3 * 5 <= 60
    for align in ("left", "center", "right"):
        op = {"op": "text", "x": 50, "baseline": 40, "w": 100, "text": "W" * 80, "font": "mono", "size": 14,
              "color": "#FFFFFF", "align": align, "tracking": 0, "fit": "ellipsis"}
        left, _, right, _ = raster([BG, op], (200, 60)).getbbox()
        assert left >= 49 and right <= 151


def test_missing_asset_draws_nothing(tmp_path):
    op = {"op": "image", "x": 0, "y": 0, "w": 50, "h": 50, "asset": "c" * 64, "fit": "cover"}
    assert raster([BG, op], (60, 60), AssetStore(tmp_path)).getbbox() is None
    (tmp_path / ("c" * 64)).write_bytes(b"not an image")
    assert raster([BG, op], (60, 60), AssetStore(tmp_path)).getbbox() is None
    background = {"op": "bg", "kind": "image", "asset": "d" * 64, "fit": "cover", "dim": 40}
    assert raster([background], (60, 60), AssetStore(tmp_path)).getbbox() is None


def test_offline_dot():
    drawn = overlay(Image.new("RGB", (480, 320)), {"offline": True})
    assert drawn.getbbox() == (470, 4, 476, 10)
    assert drawn.getpixel((472, 7)) == (242, 165, 65)


def test_pairing_is_a_small_corner_box():
    blank = Image.new("RGB", (480, 320))
    for status in ({"pairing": "K7Q4M2"}, {"pairing_hint": "ghép: 192.168.1.24:8765"}):
        left, top, right, bottom = overlay(blank, status).getbbox()
        assert left > 240 and top > 240 and right <= 480 and bottom <= 320
    assert blank.getbbox() is None  # the input is not modified


def test_updating_replaces_the_screen():
    drawn = overlay(Image.new("RGB", (480, 320), "#FF0000"), {"updating": "2.0.1"})
    assert drawn.getpixel((0, 0)) == (11, 16, 22)
    assert drawn.getbbox() == (0, 0, 480, 320)


@pytest.mark.parametrize("pos_y,expected", [(0, (255, 0, 0, 255)), (100, (0, 0, 255, 255))])
def test_cover_picture_can_be_moved_inside_its_box(pos_y, expected):
    from PIL import Image

    from app.design.raster import _fitted

    tall = Image.new("RGBA", (10, 40), (255, 0, 0, 255))
    tall.paste((0, 0, 255, 255), (0, 20, 10, 40))
    shown, offset = _fitted(tall, (10, 10), "cover", (50, pos_y))
    assert offset == (0, 0) and shown.getpixel((5, 5)) == expected


def test_contain_picture_position_and_layout_op():
    from PIL import Image

    from app.design.raster import _fitted

    _, offset = _fitted(Image.new("RGBA", (10, 10)), (30, 10), "contain", (100, 50))
    assert offset == (20, 0)
