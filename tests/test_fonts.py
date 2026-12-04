import json
from pathlib import Path
import unicodedata

from fontTools.ttLib import TTFont
import pytest

from app.design.fonts import FONT_IDS, font, font_path, metrics

FIXTURES = Path(__file__).parent / "fixtures" / "hud-v1"
VIETNAMESE = "Nhiệt độ ổ đĩa đang cập nhật ỹ Ữ ặ — … °"


def test_fixture_table_matches_runtime_table():
    runtime = json.loads((font_path("mono").parent / "fonts.json").read_text())
    assert runtime == json.loads((FIXTURES / "fonts.json").read_text())
    assert tuple(runtime) == FONT_IDS


@pytest.mark.parametrize("ident", FONT_IDS)
def test_font_loads_with_matching_metrics_and_glyphs(ident):
    assert font(ident, 12).size == 12
    parsed = TTFont(font_path(ident))
    assert "fvar" not in parsed
    assert metrics(ident) == {"ascent": parsed["hhea"].ascent, "descent": parsed["hhea"].descent,
                              "upm": parsed["head"].unitsPerEm}
    cmap = parsed.getBestCmap()
    missing = [c for c in unicodedata.normalize("NFC", VIETNAMESE) if ord(c) not in cmap]
    assert missing == []
