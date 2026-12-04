import os
from pathlib import Path
import socket
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file_encoding="utf-8")

    hermes_hud_home: Path = ROOT  # installed layout: /opt/hermes-hud
    hub_url: str = "https://hud.core47.xyz"
    hub_enabled: bool = True
    device_name: str = Field(default_factory=lambda: socket.gethostname()[:32])

    serial_port: str = "AUTO"
    screen_revision: Literal["A", "B", "C"] = "A"
    orientation: Literal["PORTRAIT", "LANDSCAPE"] = "PORTRAIT"
    brightness: int = Field(45, ge=0, le=100)
    api_host: str = "0.0.0.0"
    api_port: int = Field(8765, ge=1, le=65535)
    api_key: SecretStr = Field(min_length=16)
    web_username: str = Field("admin", min_length=1, pattern=r"^[!-9;-~]+$")
    web_password: SecretStr = Field(min_length=16)
    heartbeat_timeout: int = Field(60, ge=1, le=86400)
    theme_path: Path = Path("data/theme.json")
    rev_c_height: int = 800
    simulate: bool = False

    @field_validator("rev_c_height")
    @classmethod
    def supported_c_height(cls, height: int) -> int:
        if height not in (480, 800, 1920):
            raise ValueError("Use 480, 800 or 1920")
        return height

    @property
    def native_size(self) -> tuple[int, int]:
        return (480, self.rev_c_height) if self.screen_revision == "C" else (320, 480)

    @property
    def frame_size(self) -> tuple[int, int]:
        width, height = self.native_size
        return (height, width) if self.orientation == "LANDSCAPE" else (width, height)


def load_settings() -> Settings:
    """.env lives next to the data: the checkout, or HERMES_HUD_HOME when installed."""
    return Settings(_env_file=Path(os.environ.get("HERMES_HUD_HOME") or ROOT) / ".env")
