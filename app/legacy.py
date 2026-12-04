"""Turn the pre-2.0 theme.json (colours, panel order, hidden) into a design."""
from app.design.model import COLOR, parse_design

PANELS = ("cpu", "ram", "disk", "hermes")


def _widget(ident, kind, x, y, w, h, props=None, style=None):
    return {"id": ident, "type": kind, "x": x, "y": y, "w": w, "h": h, "props": props or {}, "style": style or {}}


def _light(background: str) -> bool:
    channels = (int(background[i:i + 2], 16) for i in (1, 3, 5))
    return sum(a * b for a, b in zip(channels, (0.2126, 0.7152, 0.0722))) >= 142


def _panel(name: str, x: int, y: int, w: int, h: int) -> dict:
    if name == "hermes":
        return _widget("hermes", "hermes", x, y, w, h)
    return _widget(name, name, x, y, w, h, {"view": "bar"})


def _rows(panels: list[str], landscape: bool) -> list[list[str]]:
    """Landscape keeps neighbouring metrics side by side, as the old screen did."""
    rows: list[list[str]] = []
    for name in panels:
        if landscape and rows and name != "hermes" and rows[-1][0] != "hermes":
            rows[-1].append(name)
        else:
            rows.append([name])
    return rows


def legacy_theme_to_design(theme: dict, orientation: str) -> dict:
    theme = theme if isinstance(theme, dict) else {}
    background = theme.get("background")
    background = background if isinstance(background, str) and COLOR.fullmatch(background) else "#0A1017"
    accent = theme.get("accent")
    accent = accent if isinstance(accent, str) and COLOR.fullmatch(accent) else "#50E4CA"
    order = [p for p in theme.get("order", PANELS) if p in PANELS]
    order = list(dict.fromkeys(order + list(PANELS)))
    hidden = set(theme.get("hidden", ()))
    landscape = orientation.lower() == "landscape"
    columns, total = (12, 8) if landscape else (8, 12)
    left = columns - columns // 3 if landscape else columns
    widgets = [
        _widget("title", "text", 1, 1, left, 1, {"content": "{ten_may}"}, {"card": False, "size": 13}),
        _widget("clock", "clock", 1, 2, columns, 2, {"date": "none"}, {"card": False}),
    ]
    if landscape:
        widgets.append(_widget("ip", "text", left + 1, 1, columns - left, 1, {"content": "{ip_lan}", "align": "right"},
                               {"card": False, "size": 11}))
    rows = _rows([p for p in order if p not in hidden], landscape)
    metric_rows = sum(1 for row in rows if row != ["hermes"])
    y = 4
    for row in rows:
        height = max(1, total - 3 - 2 * metric_rows) if row == ["hermes"] else 2
        width = columns // len(row)
        for index, name in enumerate(row):
            widgets.append(_panel(name, 1 + index * width, y, width, height))
        y += height
    palette = {"accent": accent}
    if _light(background):
        palette.update(text="#0A1017", muted="#42515E", card="#E7ECF0")
    return parse_design({
        "schema": 1, "orientation": orientation.lower(),
        "theme": {"background": {"kind": "color", "color": background}, "palette": palette},
        "pages": [{"id": "main", "name": "Tổng quan", "widgets": widgets}],
    })
