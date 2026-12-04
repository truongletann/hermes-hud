"""Built-in read-only templates (atlas section 9)."""
import json
from pathlib import Path

from app.design.model import Design, parse_design

TEMPLATE_DIR = Path(__file__).parent / "templates"


def load_template(name: str) -> Design:
    return parse_design(json.loads((TEMPLATE_DIR / f"{name}.json").read_text(encoding="utf-8")))


def default_design(orientation: str) -> Design:
    return load_template("tong-quan" if orientation.lower() == "landscape" else "tong-quan-doc")
