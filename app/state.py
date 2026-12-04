from dataclasses import dataclass, field, replace
import logging
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Event, Lock
from time import monotonic
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

log = logging.getLogger(__name__)
Panel = Literal["cpu", "ram", "disk", "hermes"]
PANELS = ("cpu", "ram", "disk", "hermes")
Color = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]
MetaKey = Annotated[str, StringConstraints(min_length=1, max_length=32)]
MetaText = Annotated[str, StringConstraints(max_length=160)]


class Theme(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    background: Color = "#0A1017"
    accent: Color = "#50E4CA"
    font_scale: int = Field(100, ge=85, le=120)
    order: tuple[Panel, ...] = Field(PANELS, min_length=4, max_length=4)
    hidden: tuple[Panel, ...] = Field((), max_length=4)

    @model_validator(mode="after")
    def validate_panels(self) -> "Theme":
        if set(self.order) != set(PANELS) or len(set(self.hidden)) != len(self.hidden):
            raise ValueError("Each panel may appear once in each list")
        return self


class AgentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    state: Literal["IDLE", "RUNNING", "THINKING", "ERROR", "OFFLINE"]
    task: str = Field("", max_length=2000)
    meta: dict[MetaKey, MetaText | int | float | bool | None] = Field(default_factory=dict, max_length=16)


class ScreenControl(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    brightness: int | None = Field(None, ge=0, le=100)
    power: bool | None = None

    @model_validator(mode="after")
    def require_change(self) -> "ScreenControl":
        if self.brightness is None and self.power is None:
            raise ValueError("Supply brightness or power")
        return self


@dataclass(frozen=True)
class Snapshot:
    telemetry: dict
    theme: Theme
    agent: AgentUpdate | None
    agent_received: float | None
    brightness: int
    power: bool = True
    name: str = ""
    timezone: str | None = None
    design: dict | None = None
    overrides: dict = field(default_factory=dict)
    schedule: dict | None = None
    history: dict = field(default_factory=dict)
    weather: dict = field(default_factory=dict)
    data: dict = field(default_factory=dict)
    has_hermes: bool = False
    status: dict = field(default_factory=dict)
    screen_override: dict | None = None  # {power, until}: screen_on/off_now


class State:
    def __init__(self, theme_path: Path, brightness: int, name: str = ""):
        self.theme_path = theme_path
        self.changed = Event()
        self._lock = Lock()
        self._theme_lock = Lock()
        try:
            theme = Theme.model_validate_json(theme_path.read_bytes())
        except FileNotFoundError:
            theme = Theme()
        except (ValueError, OSError):
            log.warning("Unable to load theme at %s, using defaults", theme_path, exc_info=True)
            theme = Theme()
        self._snapshot = Snapshot({}, theme, None, None, brightness, name=name)
        self._health: dict = {}

    def snapshot(self) -> Snapshot:
        with self._lock:
            return self._snapshot

    def health(self) -> dict:
        with self._lock:
            return self._health.copy()

    def report_health(self, **fields) -> None:
        with self._lock:
            self._health.update(fields)

    def update(self, *, refresh: bool = True, **fields) -> Snapshot:
        with self._lock:
            self._snapshot = replace(self._snapshot, **fields)
            snapshot = self._snapshot
        if refresh:
            self.changed.set()
        return snapshot

    def receive(self, payload: AgentUpdate) -> None:
        with self._lock:
            self._snapshot = replace(self._snapshot, agent=payload, agent_received=monotonic(), has_hermes=True)
        self.changed.set()

    def save_theme(self, theme: Theme) -> None:
        with self._theme_lock:
            self.theme_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = None
            try:
                with NamedTemporaryFile(dir=self.theme_path.parent, delete=False) as file:
                    temporary = Path(file.name)
                    file.write((theme.model_dump_json(indent=2) + "\n").encode())
                    file.flush()
                    os.fsync(file.fileno())
                os.replace(temporary, self.theme_path)
                temporary = None
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
            self.update(theme=theme)
