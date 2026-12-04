"""Download and verify a signed release, then ask the root updater to install it.

The agent never installs anything itself: it only writes a request that
deploy/apply-update.sh (root) re-verifies with its own copy of the key.
"""
import base64
from datetime import datetime
import hashlib
import logging
from pathlib import Path
import re
from time import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.serialization import load_pem_public_key
import requests

from app.hub.client import MAX_PACKAGE
from app.schedule import _matches
from app.store import atomic_write
from app.version import __version__

log = logging.getLogger(__name__)
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
PUBLIC_KEY = Path(__file__).with_name("release_pub.pem")
REQUEST_LIFE_S = 1800  # the root unit gives up long before this


def in_window(schedule: dict | None, local: datetime, tz: str | None = None) -> bool:
    """Quiet hours: the first `off` rule, else 03:00-05:00 device time."""
    off = next((r for r in (schedule or {}).get("rules", []) if r.get("action") == "off"), None)
    if off is not None:
        return _matches(off, local)
    return 3 <= local.hour < 5


def newer(version: str, than: str) -> bool:
    return tuple(map(int, version.split("."))) > tuple(map(int, than.split(".")))


class Updater:
    def __init__(self, store, client, state=None, current: str = __version__, public_key: Path = PUBLIC_KEY,
                 clock=datetime.now):
        self.store, self.client, self.state = store, client, state
        self.current, self.public_key, self.clock = current, public_key, clock
        self.directory = store.data_dir / "update"
        self.available: dict | None = None

    def offer(self, release, auto_update: bool) -> None:
        """A release the hub told us about: install now, wait for quiet hours, or just remember."""
        if not isinstance(release, dict) or not isinstance(release.get("version"), str):
            return
        version = release["version"]
        if not VERSION.fullmatch(version) or not newer(version, self.current):
            return
        self.available = release
        self._note_failure(self.store.read_json("update/result.json", {}))
        urgent = release.get("urgent") is True
        if not (auto_update or urgent):
            return
        if self.store.read_json("update-failed.json", {}).get("sha256") == release.get("sha256"):
            return  # this exact package already failed; wait for another or a manual command
        if self.installing():
            return
        schedule = self.state.snapshot().schedule if self.state else None
        if urgent or in_window(schedule, self.clock()):
            self.request(release)

    def request(self, release: dict, command_id: str | None = None) -> None:
        version = release.get("version")
        try:
            reason = self._stage(release, command_id)
        except requests.RequestException as exc:
            log.warning("Could not download %s: %s", version, exc)
            reason = "download"
        except (OSError, ValueError, TypeError) as exc:
            log.warning("Could not prepare update %s", version, exc_info=True)
            reason = f"error: {exc}"
        if reason:
            log.warning("Update %s refused: %s", version, reason)
            if reason in ("bad_signature", "bad_hash"):
                self.store.write_json("update-failed.json", {"sha256": release.get("sha256")})
            self._write("result.json", {"version": version, "status": "failed", "reason": reason,
                                        "command_id": command_id})

    def _stage(self, release: dict, command_id: str | None) -> str | None:
        version, url = release.get("version"), release.get("url")
        if not isinstance(version, str) or not VERSION.fullmatch(version):
            return "bad_version"
        name = f"hermes-hud-{version}.tar.gz"
        if url != f"/releases/{name}":
            return "bad_url"
        content = self.client.download(url, MAX_PACKAGE)
        if hashlib.sha256(content).hexdigest() != release.get("sha256"):
            return "bad_hash"
        try:
            key = load_pem_public_key(self.public_key.read_bytes())
            key.verify(base64.b64decode(str(release.get("sig")), validate=True), content)
        except (InvalidSignature, ValueError, TypeError, AttributeError):
            return "bad_signature"
        staging = self.directory / "staging"
        atomic_write(staging / name, content, 0o644)
        for old in staging.iterdir():
            if old.name != name:
                old.unlink(missing_ok=True)
        if command_id:
            self._write("command.json", {"id": command_id, "version": version})
        self._write("request.json", {"version": version, "sha256": release["sha256"], "sig": release["sig"],
                                     "file": f"staging/{name}"})
        return None

    def _write(self, name: str, value: dict) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        self.store.write_json(f"update/{name}", value)

    def installing(self) -> str | None:
        request = self.store.read_json("update/request.json", {})
        version = request.get("version")
        if not isinstance(version, str):
            return None
        try:
            if time() - (self.directory / "request.json").stat().st_mtime > REQUEST_LIFE_S:
                log.warning("Nothing installed update %s; dropping the request", version)
                self.store.delete("update/request.json")
                self._write("result.json", {"version": version, "status": "failed", "reason": "timeout"})
                return None
        except OSError:
            log.warning("Could not check the update request", exc_info=True)
        return version

    def _note_failure(self, outcome: dict) -> None:
        """Remember a package the root updater could not install, so it is not fetched again."""
        if outcome.get("status") == "failed" and isinstance(outcome.get("sha256"), str) and outcome["sha256"]:
            self.store.write_json("update-failed.json", {"sha256": outcome["sha256"]})

    def result(self) -> dict | None:
        """The outcome of the last update, reported once."""
        outcome = self.store.read_json("update/result.json", {})
        if outcome.get("status") not in ("done", "failed"):
            return None
        self._note_failure(outcome)
        command = self.store.read_json("update/command.json", {})
        if not outcome.get("command_id") and command.get("version") == outcome.get("version"):
            outcome["command_id"] = command.get("id")
        for name in ("update/result.json", "update/command.json"):
            self.store.delete(name)
        return outcome
