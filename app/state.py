from dataclasses import dataclass, field, replace
from threading import Event, Lock
from time import monotonic
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

MetaKey = Annotated[str, StringConstraints(min_length=1, max_length=32)]
MetaText = Annotated[str, StringConstraints(max_length=160)]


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
    def __init__(self, brightness: int, name: str = ""):
        self.changed = Event()
        self._lock = Lock()
        self._snapshot = Snapshot({}, None, None, brightness, name=name)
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
