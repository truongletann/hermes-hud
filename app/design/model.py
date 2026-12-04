"""Design document v1 (contract C1-C3): validation, defaults, overrides.

A design is a plain dict with every default filled in, so the hub's TypeScript
port can mirror it one to one. Errors are {path, code} on both sides.
"""
import copy
import re

CELL = 40
GRID = {"landscape": (12, 8), "portrait": (8, 12)}
SCREEN = {"landscape": (480, 320), "portrait": (320, 480)}
FONT_IDS = ("mono", "mono-bold", "sans", "sans-bold", "display", "inter", "inter-bold", "serif")
MAX_PAGES, MAX_WIDGETS = 8, 24

ID = re.compile(r"[a-z0-9-]{1,16}")
COLOR = re.compile(r"#[0-9a-fA-F]{6}")
ASSET = re.compile(r"[0-9a-f]{64}")
TZ = re.compile(r"[A-Za-z0-9_+\-/]{1,64}")
DATA_KEY = re.compile(r"[a-z0-9_]{0,32}")

PALETTE = {"text": "#EEF3F7", "muted": "#8FA1B3", "accent": "#4FD1C5", "warn": "#FF8A80", "card": "#141B23"}
FONTS = {"numbers": "mono-bold", "text": "mono"}
CARD = {"fill": True, "radius": 6, "border": 0}
HANOI = {"lat": 21.03, "lon": 105.85, "label": "Hà Nội"}

Design = dict


class DesignError(ValueError):
    def __init__(self, errors: list[dict]):
        super().__init__("; ".join(f"{e['path']}: {e['code']}" for e in errors))
        self.errors = errors


# --- value checks: each returns an error code or None ---------------------

def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value and abs(value) < 1e15


def integer(low, high):
    def check(value):
        ok = isinstance(value, int) and not isinstance(value, bool) and low <= value <= high
        return None if ok else "range"
    return check


def number(value):
    return None if _number(value) else "range"


def boolean(value):
    return None if isinstance(value, bool) else "range"


def choice(*options):
    return lambda value: None if isinstance(value, str) and value in options else "range"


def text(limit, minimum=0):
    return lambda value: None if isinstance(value, str) and minimum <= len(value) <= limit else "range"


def matching(pattern, code="range"):
    return lambda value: None if isinstance(value, str) and pattern.fullmatch(value) else code


color = matching(COLOR)
asset = matching(ASSET, "asset")


def asset_or_none(value):
    return None if value == "" else asset(value)


def font(value):
    return None if isinstance(value, str) and value in FONT_IDS else "font"


def timezone(value):
    return matching(TZ)(value)


def place(value):
    if not isinstance(value, dict) or set(value) - {"lat", "lon", "label"}:
        return "range"
    lat, lon, label = value.get("lat"), value.get("lon"), value.get("label", "")
    if not (_number(lat) and -90 <= lat <= 90 and _number(lon) and -180 <= lon <= 180):
        return "range"
    return text(32)(label)


# --- widget props: name -> (default, check) --------------------------------

HISTORY = (300, integer(60, 600))
VIEWS = choice("number", "bar", "ring", "history")

PROPS = {
    "cpu": {"view": ("ring", VIEWS), "show_temp": (True, boolean), "history_s": HISTORY},
    "temp": {"view": ("number", VIEWS), "history_s": HISTORY},
    "ram": {"view": ("number", VIEWS), "history_s": HISTORY},
    "disk": {"view": ("bar", choice("number", "bar", "ring")), "mount": ("/", text(64, 1))},
    "net": {"iface": ("auto", text(64, 1)), "show": ("both", choice("both", "up", "down")),
            "view": ("number", choice("number", "history")), "history_s": HISTORY},
    "uptime": {},
    "clock": {"h24": (True, boolean), "seconds": (True, boolean),
              "date": ("short", choice("none", "short", "long")), "tz": ("device", timezone)},
    "text": {"content": ("", text(200)), "align": ("left", choice("left", "center", "right")),
             "tracking": (0, integer(-2, 10))},
    "image": {"asset": ("", asset_or_none), "fit": ("cover", choice("cover", "contain")),
              "pos_x": (50, integer(0, 100)), "pos_y": (50, integer(0, 100))},
    "weather": {"place": (HANOI, place), "units": ("c", choice("c", "f"))},
    "hermes": {"show": ("both", choice("task", "status", "both")), "stale_s": (120, integer(30, 3600))},
    "data": {"key": ("", matching(DATA_KEY)), "format": ("text", choice("text", "number", "percent")),
             "label": ("", text(24)), "stale_min": (60, integer(1, 1440))},
}

STYLE = {"color": color, "warn_at": number, "font": font, "size": integer(10, 96), "card": boolean}

BACKGROUNDS = {
    "color": {"color": ("#0B1016", color)},
    "gradient": {"from": ("#0B1016", color), "to": ("#141B23", color), "angle": (180, integer(0, 359))},
    "image": {"asset": (None, asset), "fit": ("cover", choice("cover", "contain")), "dim": (40, integer(0, 80))},
}


class _Errors(list):
    def add(self, path: str, code: str) -> None:
        self.append({"path": path, "code": code})


def _object(raw, allowed, path: str, errors: _Errors) -> dict:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        errors.add(path, "schema")
        return {}
    for key in raw:
        if key not in allowed:
            errors.add(f"{path}.{key}" if path else str(key), "schema")
    return raw


def _fields(raw, spec: dict, path: str, errors: _Errors, extra=()) -> dict:
    raw = _object(raw, set(spec) | set(extra), path, errors)
    result = {}
    for key, (default, check) in spec.items():
        value = raw.get(key, default)
        code = check(value)
        if code:
            errors.add(f"{path}.{key}", code)
        result[key] = copy.deepcopy(value)
    return result


def _theme(raw, errors: _Errors) -> dict:
    raw = _object(raw, {"background", "palette", "fonts", "card"}, "theme", errors)
    background = raw.get("background", {"kind": "color"})
    kind = background.get("kind") if isinstance(background, dict) else None
    if isinstance(kind, str) and kind in BACKGROUNDS:
        parsed = {"kind": kind, **_fields(background, BACKGROUNDS[kind], "theme.background", errors, ("kind",))}
    else:
        errors.add("theme.background", "schema")
        parsed = {"kind": "color", "color": "#0B1016"}
    return {
        "background": parsed,
        "palette": _fields(raw.get("palette"), {k: (v, color) for k, v in PALETTE.items()}, "theme.palette", errors),
        "fonts": _fields(raw.get("fonts"), {k: (v, font) for k, v in FONTS.items()}, "theme.fonts", errors),
        "card": _fields(raw.get("card"), {"fill": (CARD["fill"], boolean), "radius": (CARD["radius"], integer(0, 16)),
                                          "border": (CARD["border"], integer(0, 3))}, "theme.card", errors),
    }


def _widget(raw, path: str, size, seen: set, errors: _Errors) -> dict | None:
    if not isinstance(raw, dict):
        errors.add(path, "schema")
        return None
    _object(raw, {"id", "type", "x", "y", "w", "h", "style", "props"}, path, errors)
    ident = raw.get("id")
    if matching(ID)(ident):
        errors.add(f"{path}.id", "id")
    elif ident in seen:
        errors.add(f"{path}.id", "duplicate_id")
    else:
        seen.add(ident)
    kind = raw.get("type")
    if not isinstance(kind, str) or kind not in PROPS:
        errors.add(f"{path}.type", "type")
        return None
    rect = {}
    for key in ("x", "y", "w", "h"):
        value = raw.get(key)
        if integer(1, 99)(value):
            errors.add(f"{path}.{key}", "range")
            return None
        rect[key] = value
    if size and (rect["x"] + rect["w"] - 1 > size[0] or rect["y"] + rect["h"] - 1 > size[1]):
        errors.add(path, "bounds")
    style = _object(raw.get("style"), STYLE, f"{path}.style", errors)
    for key, value in style.items():
        if key in STYLE and (code := STYLE[key](value)):
            errors.add(f"{path}.style.{key}", code)
    return {"id": ident, "type": kind, **rect, "style": dict(style),
            "props": _fields(raw.get("props"), PROPS[kind], f"{path}.props", errors)}


def _overlaps(a: dict, b: dict) -> bool:
    return (a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"]
            and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"])


def parse_design(raw) -> Design:
    errors = _Errors()
    if not isinstance(raw, dict):
        raise DesignError([{"path": "", "code": "schema"}])
    _object(raw, {"schema", "orientation", "grid", "theme", "pages"}, "", errors)
    if raw.get("schema") != 1 or isinstance(raw.get("schema"), bool):
        errors.add("schema", "schema")
    orientation = raw.get("orientation")
    size = GRID.get(orientation) if isinstance(orientation, str) else None
    if size is None:
        errors.add("orientation", "orientation")
    grid = _fields(raw.get("grid"), {"gap": (5, integer(0, 10))}, "grid", errors, ("margin",))
    theme = _theme(raw.get("theme"), errors)
    raw_pages = raw.get("pages")
    pages = []
    if not isinstance(raw_pages, list) or not raw_pages:
        errors.add("pages", "schema")
        raw_pages = []
    elif len(raw_pages) > MAX_PAGES:
        errors.add("pages", "too_many")
        raw_pages = []
    page_ids, widget_ids = set(), set()
    for index, page in enumerate(raw_pages):
        path = f"pages[{index}]"
        if not isinstance(page, dict):
            errors.add(path, "schema")
            continue
        _object(page, {"id", "name", "rotate_s", "widgets"}, path, errors)
        ident = page.get("id")
        if matching(ID)(ident):
            errors.add(f"{path}.id", "id")
        elif ident in page_ids:
            errors.add(f"{path}.id", "duplicate_id")
        else:
            page_ids.add(ident)
        head = _fields({k: page[k] for k in ("name", "rotate_s") if k in page},
                       {"name": ("", text(24)), "rotate_s": (20, integer(5, 3600))}, path, errors)
        raw_widgets = page.get("widgets", [])
        widgets = []
        if not isinstance(raw_widgets, list):
            errors.add(f"{path}.widgets", "schema")
        elif len(raw_widgets) > MAX_WIDGETS:
            errors.add(f"{path}.widgets", "too_many")
        else:
            for position, item in enumerate(raw_widgets):
                where = f"{path}.widgets[{position}]"
                widget = _widget(item, where, size, widget_ids, errors)
                if widget is None:
                    continue
                if any(_overlaps(widget, other) for other in widgets):
                    errors.add(where, "overlap")
                widgets.append(widget)
        pages.append({"id": ident, **head, "widgets": widgets})
    if errors:
        raise DesignError(list(errors))
    return {"schema": 1, "orientation": orientation, "grid": grid, "theme": theme, "pages": pages}


def widget_rect(widget: dict, gap: int) -> tuple[int, int, int, int]:
    """(left, top, width, height) in screen pixels (C1)."""
    return ((widget["x"] - 1) * CELL + gap // 2, (widget["y"] - 1) * CELL + gap // 2,
            widget["w"] * CELL - gap, widget["h"] * CELL - gap)


# --- overrides (C3) ---------------------------------------------------------

WIDGET_TARGETS = {"hidden": boolean, "style.color": color, "style.font": font,
                  "props.content": text(200), "props.place": place, "props.asset": asset}
PROP_OWNERS = {"props.content": {"text"}, "props.place": {"weather"}, "props.asset": {"image"}}


def _widgets(design: Design) -> dict:
    return {w["id"]: w for page in design["pages"] for w in page["widgets"]}


def _target(key: str):
    """('theme', section, name) | ('widget', id, field) | None."""
    parts = key.split(".")
    if parts[0] == "theme":
        known = {"palette": PALETTE, "fonts": FONTS}
        if len(parts) == 3 and parts[1] in known and parts[2] in known[parts[1]]:
            return ("theme", parts[1], parts[2])
        return None
    field = ".".join(parts[1:])
    if ID.fullmatch(parts[0]) and field in WIDGET_TARGETS:
        return ("widget", parts[0], field)
    return None


def _override_error(widgets: dict, key: str, value) -> str | None:
    target = _target(key)
    if target is None:
        return "schema"
    if target[0] == "theme":
        return color(value) if target[1] == "palette" else font(value)
    widget = widgets.get(target[1])
    owners = PROP_OWNERS.get(target[2])
    if widget is not None and owners and widget["type"] not in owners:
        return "type"
    return WIDGET_TARGETS[target[2]](value)


def validate_overrides(design: Design, overrides) -> list[dict]:
    if not isinstance(overrides, dict):
        return [{"path": "", "code": "schema"}]
    widgets = _widgets(design)
    return [{"path": key, "code": code} for key, value in overrides.items()
            if (code := _override_error(widgets, key, value))]


def orphans(design: Design, overrides: dict) -> list[str]:
    widgets = _widgets(design)
    return [key for key in overrides
            if (target := _target(key)) and target[0] == "widget" and target[1] not in widgets]


def apply_overrides(design: Design, overrides: dict) -> Design:
    """A copy with overrides applied; invalid and orphan keys are ignored."""
    result = copy.deepcopy(design)
    widgets = _widgets(result)
    hidden = set()
    for key, value in (overrides or {}).items():
        if _override_error(widgets, key, value):
            continue
        scope, name, field = _target(key)
        if scope == "theme":
            result["theme"][name][field] = value
        elif name in widgets:
            if field == "hidden":
                if value:
                    hidden.add(name)
            else:
                section, prop = field.split(".")
                widgets[name][section][prop] = copy.deepcopy(value)
    for page in result["pages"]:
        page["widgets"] = [w for w in page["widgets"] if w["id"] not in hidden]
    return result
