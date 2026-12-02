"""Download only the pinned upstream LCD modules, notices, and font."""
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent.parent
DRIVER = "https://raw.githubusercontent.com/mathoudebine/turing-smart-screen-python/36ebc0a87729d7142bde2d3147e6fad5414bd75f"
FONT = "https://raw.githubusercontent.com/JetBrains/JetBrainsMono/19371302b95d218af43299bce79ddbddd0bc364d"
MODULES = (
    "lcd_comm.py", "lcd_comm_rev_a.py", "lcd_comm_rev_b.py",
    "lcd_comm_rev_c.py", "lcd_simulated.py", "serialize.py", "color.py",
)


def fetch(url: str) -> bytes:
    with urlopen(url, timeout=30) as response:
        return response.read()


def adapt(name: str, source: str) -> str:
    source = source.replace("from library.lcd.", "from .").replace("from library.log import logger", "from .log import logger")
    if name == "lcd_comm_rev_c.py":
        start = source.index('        while not response.startswith("chs_"):')
        end = source.index("        # Note: ID returned", start)
        source = source[:start] + (
            '        if not response.startswith("chs_"):\n'
            '            raise serial.SerialException("Revision C screen returned an invalid handshake")\n\n'
        ) + source[end:]
    if name == "serialize.py":
        source = source.replace("import numpy as np", "from .pixels import image_to_RGB565, image_to_BGR, image_to_BGRA")
        source = source.replace("Iterator, Literal", "Iterator")
        start = source.index("def image_to_RGB565")
        end = source.index("# FIXME", start)
        source = source[:start] + source[end:]
    return source


def main() -> None:
    files = {
        ROOT / "driver" / name: adapt(name, fetch(f"{DRIVER}/library/lcd/{name}").decode()).encode()
        for name in MODULES
    }
    files[ROOT / "LICENSE"] = fetch(f"{DRIVER}/LICENSE")
    files[ROOT / "assets" / "JetBrainsMono-Regular.ttf"] = fetch(f"{FONT}/fonts/ttf/JetBrainsMono-Regular.ttf")
    files[ROOT / "assets" / "OFL-JetBrainsMono.txt"] = fetch(f"{FONT}/OFL.txt")
    for path, content in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


if __name__ == "__main__":
    main()
