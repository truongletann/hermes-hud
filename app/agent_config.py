"""Put stored (or newly received) configuration into the running State."""
import json
import logging
from pathlib import Path

from app.design.model import DesignError, parse_design, validate_overrides
from app.legacy import legacy_theme_to_design
from app.schedule import validate_schedule
from app.state import State
from app.store import Store

log = logging.getLogger(__name__)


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
    store.write_json("local.json", design)
    return design


def apply_config(state: State, config: dict | None, fallback: dict | None, device_name: str) -> None:
    """Apply a hub config (C8). Anything invalid keeps its safe default."""
    config = config or {}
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
