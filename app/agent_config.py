"""Put stored (or newly received) configuration into the running State."""
import copy
import json
import logging
from pathlib import Path

from app.design.model import DesignError, parse_design, validate_overrides
from app.design.templates import default_design
from app.legacy import legacy_theme_to_design
from app.schedule import validate_schedule
from app.state import State
from app.store import Store

log = logging.getLogger(__name__)
SETTINGS = "local-settings.json"


def local_design(store: Store, orientation: str, theme_path: Path) -> dict | None:
    """The unpaired machine's own design; a pre-2.0 theme is converted once."""
    saved = store.read_json("local.json", {})
    if saved:
        try:
            return parse_design(saved)
        except DesignError:
            log.warning("Ignoring an invalid local design", exc_info=True)
            return None
    try:
        theme = json.loads(theme_path.read_bytes())
    except (OSError, ValueError):
        return None
    design = legacy_theme_to_design(theme, orientation)
    try:
        store.write_json("local.json", design)
    except OSError:
        log.warning("Could not save the converted theme", exc_info=True)
    return design


class LocalDesign:
    """What an unpaired machine shows: a base design plus the LAN page's choices."""

    def __init__(self, store: Store, orientation: str, theme_path: Path):
        self.store = store
        self.base = local_design(store, orientation, theme_path) or default_design(orientation)

    def settings(self) -> dict:
        return self.store.read_json(SETTINGS, {})

    def compose(self, settings: dict | None = None) -> tuple[dict, dict]:
        """(design, overrides) for the saved or the given settings."""
        settings = self.settings() if settings is None else settings
        design = copy.deepcopy(self.base)
        if background := settings.get("background"):
            design["theme"]["background"] = {"kind": "color", "color": background}
        overrides = {f"theme.palette.{key}": value for key, value in (settings.get("palette") or {}).items()}
        if settings.get("title"):
            overrides["title.props.content"] = settings["title"]
        overrides.update({f"{ident}.hidden": True for ident in settings.get("hidden") or []})
        invalid = {error["path"] for error in validate_overrides(design, overrides)}
        return design, {k: v for k, v in overrides.items() if k not in invalid}

    def save(self, settings: dict, state: State, device_name: str) -> None:
        self.store.write_json(SETTINGS, settings)
        self.store.delete("config.json")  # a design left over from the hub gives way
        design, overrides = self.compose(settings)
        apply_config(state, None, design, device_name, overrides)


def apply_config(state: State, config: dict | None, fallback: dict | None, device_name: str,
                 local_overrides: dict | None = None) -> None:
    """Apply a hub config (C8). Anything invalid keeps its safe default."""
    if config is None:
        config = {"overrides": local_overrides or {}}
    design = fallback
    assigned = config.get("design")
    if isinstance(assigned, dict):
        try:
            design = parse_design(assigned.get("doc"))
        except DesignError:
            log.warning("Hub design is invalid; keeping the previous one", exc_info=True)
            design = state.snapshot().design or fallback
    overrides = config.get("overrides")
    overrides = overrides if isinstance(overrides, dict) else {}
    schedule = config.get("schedule")
    if schedule is not None:
        if design is None or validate_schedule(schedule, design):
            log.warning("Ignoring an invalid schedule")
            schedule = None
    if design is not None and overrides:
        for error in validate_overrides(design, overrides):
            overrides = {k: v for k, v in overrides.items() if k != error["path"]}
    name, zone = config.get("name"), config.get("timezone")
    state.update(design=design, overrides=overrides, schedule=schedule,
                 name=name if isinstance(name, str) and name else device_name,
                 timezone=zone if isinstance(zone, str) and zone else None)
