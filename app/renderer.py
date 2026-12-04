"""State snapshot -> the frame to show: page choice, layout, raster, overlay."""
from dataclasses import dataclass
from datetime import datetime
import logging
from pathlib import Path
from time import monotonic
from zoneinfo import ZoneInfo

from PIL import Image, ImageOps

from app.design.layout import layout
from app.design.model import SCREEN
from app.design.overlay import overlay
from app.design.raster import AssetStore, raster
from app.design.templates import default_design
from app.schedule import evaluate, rotation_page
from app.state import Snapshot

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Frame:
    image: Image.Image
    power: bool
    brightness: int
    page: str


def system_timezone() -> str | None:
    try:
        link = str(Path("/etc/localtime").resolve())
    except OSError:
        return None
    return link.split("zoneinfo/", 1)[1] if "zoneinfo/" in link else None


def local_now(zone: str | None) -> datetime:
    """Naive local time in the configured zone, else the system's."""
    if zone:
        try:
            return datetime.now(ZoneInfo(zone)).replace(tzinfo=None)
        except (KeyError, ValueError, OSError):
            log.warning("Unknown timezone %s", zone)
    return datetime.now()


class Renderer:
    def __init__(self, orientation: str, frame_size: tuple[int, int], heartbeat_timeout: int,
                 assets: AssetStore | None = None):
        self.orientation = orientation.lower()
        self.frame_size = frame_size
        self.heartbeat_timeout = heartbeat_timeout
        self.assets = assets or AssetStore(None)
        self._default = default_design(self.orientation)
        self._rotation_since: tuple[object, float] = (None, 0.0)

    def design(self, state: Snapshot) -> dict:
        """The assigned design, or the built-in one when it does not fit this screen."""
        design = state.design
        return design if design and design["orientation"] == self.orientation else self._default

    def snapshot(self, state: Snapshot, now: datetime | None = None, tick: float | None = None) -> dict:
        """The layout input (contract C6)."""
        tick = monotonic() if tick is None else tick
        hermes = None
        if state.agent is not None and state.agent_received is not None:
            age = max(0, int(tick - state.agent_received))
            status = "OFFLINE" if age >= 2 * self.heartbeat_timeout else state.agent.state
            hermes = {"state": status, "task": state.agent.task[:200], "age_s": age}
        wall = datetime.now().timestamp()
        return {
            "now": (now or local_now(state.timezone)).replace(microsecond=0).isoformat(),
            "tz": state.timezone or system_timezone(),
            "vars": {**state.telemetry.get("vars", {}), "ten_may": state.name},
            "sys": state.telemetry.get("sys", {}),
            "history": state.history,
            "hermes": hermes,
            "has_hermes": state.has_hermes or hermes is not None,
            "data": {key: {"value": entry.get("value"), "age_s": max(0, int(wall - updated))
                           if isinstance(updated := entry.get("updated_at"), (int, float)) else 0}
                     for key, entry in state.data.items() if isinstance(entry, dict)},
            "weather": state.weather,
        }

    def choose(self, state: Snapshot, design: dict, now: datetime, tick: float) -> dict:
        """{mode, page, brightness} from the schedule; rotation when no rule matches."""
        result = evaluate(state.schedule, now)
        pages = {p["id"] for p in design["pages"]}
        start = (state.schedule or {}).get("default_page")
        key = (start, tuple((p["id"], p["rotate_s"]) for p in design["pages"]))
        if self._rotation_since[0] != key:
            self._rotation_since = (key, tick)
        page = result.get("page")
        if page not in pages:
            page = rotation_page(design, start, self._rotation_since[1], tick)
        return {"mode": result["mode"], "page": page, "brightness": result.get("brightness")}

    def render(self, state: Snapshot, design: dict, page: str, now: datetime | None = None,
               tick: float | None = None) -> Image.Image:
        ops = layout(design, page, self.snapshot(state, now, tick), state.overrides)
        image = overlay(raster(ops, SCREEN[self.orientation], self.assets), state.status)
        if image.size != self.frame_size:
            image = ImageOps.pad(image, self.frame_size, method=Image.Resampling.LANCZOS, color="#000000")
        return image

    def frame(self, state: Snapshot, now: datetime | None = None, tick: float | None = None) -> Frame:
        tick = monotonic() if tick is None else tick
        now = now or local_now(state.timezone)
        design = self.design(state)
        choice = self.choose(state, design, now, tick)
        page = choice["page"]
        brightness = state.brightness if choice["brightness"] is None else choice["brightness"]
        power = choice["mode"] != "off"
        override = state.screen_override
        if override and (override["until"] is None or now < override["until"]):
            power = override["power"]
        return Frame(self.render(state, design, page, now, tick), state.power and power, brightness, page)
