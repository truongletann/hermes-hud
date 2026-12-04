"""Everything the agent remembers, under <home>/data (atomic writes)."""
import json
import logging
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

log = logging.getLogger(__name__)


def atomic_write(path: Path, content: bytes, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as file:  # created 0600
            temporary = Path(file.name)
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class Store:
    def __init__(self, home: Path):
        self.home = Path(home)
        self.data_dir = self.home / "data"
        self.assets_dir = self.data_dir / "assets"
        self.assets_dir.mkdir(parents=True, exist_ok=True)

    def read_json(self, name: str, default):
        """The stored object, or `default` when missing or damaged."""
        path = self.data_dir / name
        try:
            value = json.loads(path.read_bytes())
        except FileNotFoundError:
            return default
        except (OSError, ValueError):
            log.warning("Ignoring unreadable %s", path, exc_info=True)
            return default
        if not isinstance(value, type(default)) and default is not None:
            log.warning("Ignoring unexpected content in %s", path)
            return default
        return value

    def write_json(self, name: str, value) -> None:
        atomic_write(self.data_dir / name, (json.dumps(value, ensure_ascii=False, indent=1) + "\n").encode())

    def delete(self, name: str) -> None:
        (self.data_dir / name).unlink(missing_ok=True)

    # hub configuration and pushed data
    def load_config(self) -> tuple[int, dict | None]:
        saved = self.read_json("config.json", {})
        config = saved.get("config")
        if not isinstance(config, dict):
            return 0, None
        rev = saved.get("config_rev")
        return rev if type(rev) is int else 0, config

    def save_config(self, rev: int, config: dict) -> None:
        self.write_json("config.json", {"config_rev": rev, "config": config})

    def load_data(self) -> tuple[int, dict]:
        saved = self.read_json("data.json", {})
        rev, data = saved.get("data_rev"), saved.get("data")
        if type(rev) is not int or not isinstance(data, dict):
            return 0, {}
        return rev, data

    def save_data(self, rev: int, data: dict) -> None:
        self.write_json("data.json", {"data_rev": rev, "data": data})

    # device token
    def read_token(self) -> str | None:
        try:
            return (self.data_dir / "token").read_text(encoding="ascii").strip() or None
        except (OSError, UnicodeDecodeError):
            return None

    def write_token(self, token: str) -> None:
        atomic_write(self.data_dir / "token", token.encode("ascii"))

    def clear_token(self) -> None:
        self.delete("token")

    # downloaded images
    def has_asset(self, sha: str) -> bool:
        return (self.assets_dir / sha).is_file()

    def save_asset(self, sha: str, content: bytes) -> None:
        atomic_write(self.assets_dir / sha, content, 0o644)
