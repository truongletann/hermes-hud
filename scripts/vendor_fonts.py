"""Download the pinned OFL render fonts and write tests/fixtures/hud-v1/fonts.json.

Run by hand when a font changes (needs fontTools). The TTFs are committed; the
hub copies the very same files.
"""
import hashlib
from io import BytesIO
import json
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "assets" / "fonts"
GOOGLE = "https://raw.githubusercontent.com/google/fonts/ea38d571f5afd617cab890d5e86377c75ced3e99/ofl"
JETBRAINS = "https://raw.githubusercontent.com/JetBrains/JetBrainsMono/19371302b95d218af43299bce79ddbddd0bc364d"

# id -> (output file, source URL, variable-font axis pins or None); checksums live beside this script
SOURCES = {
    "mono": ("JetBrainsMono-Regular.ttf", f"{JETBRAINS}/fonts/ttf/JetBrainsMono-Regular.ttf", None),
    "mono-bold": ("JetBrainsMono-Bold.ttf", f"{JETBRAINS}/fonts/ttf/JetBrainsMono-Bold.ttf", None),
    "sans": ("BeVietnamPro-Regular.ttf", f"{GOOGLE}/bevietnampro/BeVietnamPro-Regular.ttf", None),
    "sans-bold": ("BeVietnamPro-SemiBold.ttf", f"{GOOGLE}/bevietnampro/BeVietnamPro-SemiBold.ttf", None),
    "display": ("BricolageGrotesque-SemiBold.ttf",
                f"{GOOGLE}/bricolagegrotesque/{quote('BricolageGrotesque[opsz,wdth,wght].ttf')}",
                {"opsz": 24, "wdth": 100, "wght": 600}),
    "inter": ("Inter-Regular.ttf", f"{GOOGLE}/inter/{quote('Inter[opsz,wght].ttf')}", {"opsz": 14, "wght": 400}),
    "inter-bold": ("Inter-SemiBold.ttf", f"{GOOGLE}/inter/{quote('Inter[opsz,wght].ttf')}", {"opsz": 14, "wght": 600}),
    "serif": ("Lora-Regular.ttf", f"{GOOGLE}/lora/{quote('Lora[wght].ttf')}", {"wght": 400}),
}
LICENCES = {
    "OFL-JetBrainsMono.txt": f"{JETBRAINS}/OFL.txt",
    "OFL-BeVietnamPro.txt": f"{GOOGLE}/bevietnampro/OFL.txt",
    "OFL-BricolageGrotesque.txt": f"{GOOGLE}/bricolagegrotesque/OFL.txt",
    "OFL-Inter.txt": f"{GOOGLE}/inter/OFL.txt",
    "OFL-Lora.txt": f"{GOOGLE}/lora/OFL.txt",
}
CHECKSUMS = Path(__file__).with_name("font-sources.sha256.json")


def fetch(url: str, pinned: dict) -> bytes:
    with urlopen(url, timeout=60) as response:
        content = response.read()
    digest = hashlib.sha256(content).hexdigest()
    if pinned.setdefault(url, digest) != digest:
        raise SystemExit(f"Checksum mismatch for {url}")
    return content


def main() -> None:
    FONTS.mkdir(parents=True, exist_ok=True)
    pinned = json.loads(CHECKSUMS.read_text()) if CHECKSUMS.exists() else {}
    table = {}
    for ident, (name, url, axes) in SOURCES.items():
        content = fetch(url, pinned)
        if axes:
            buffer = BytesIO()
            font = TTFont(BytesIO(content), recalcTimestamp=False)
            instantiateVariableFont(font, axes, static=True).save(buffer)
            content = buffer.getvalue()
        (FONTS / name).write_bytes(content)
        font = TTFont(BytesIO(content))
        table[ident] = {"file": name, "ascent": font["hhea"].ascent, "descent": font["hhea"].descent,
                        "upm": font["head"].unitsPerEm}
    for name, url in LICENCES.items():
        (FONTS / name).write_bytes(fetch(url, pinned))
    CHECKSUMS.write_text(json.dumps(pinned, indent=2, sort_keys=True) + "\n", newline="\n")
    text = json.dumps(table, indent=2) + "\n"
    (ROOT / "assets" / "fonts" / "fonts.json").write_text(text, newline="\n")
    fixtures = ROOT / "tests" / "fixtures" / "hud-v1" / "fonts.json"
    fixtures.write_text(text, newline="\n")


if __name__ == "__main__":
    main()
