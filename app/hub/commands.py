"""The fixed command list (contract C9). Nothing else is ever executed."""
from io import BytesIO
import logging
from threading import Event

import requests

from app.renderer import local_now
from app.schedule import next_boundary

log = logging.getLogger(__name__)
EXIT_RESTART = 75
MAX_SHOT = 300 * 1024
PENDING = "pending-results.json"


def encode_shot(image) -> bytes | None:
    """PNG of at most 300 KB, or None."""
    for options in ({"compress_level": 6}, {"optimize": True}):
        buffer = BytesIO()
        image.save(buffer, "PNG", **options)
        if buffer.tell() <= MAX_SHOT:
            return buffer.getvalue()
    return None


class Commands:
    def __init__(self, store, state, renderer, client, updater, on_reload=lambda: None, clock=None):
        self.store, self.state, self.renderer = store, state, renderer
        self.client, self.updater, self.on_reload = client, updater, on_reload
        self.clock = clock or (lambda: local_now(state.snapshot().timezone))
        self.restart_requested = Event()

    # results survive a restart until the hub has received them
    def _pending(self) -> list[dict]:
        saved = self.store.read_json(PENDING, [])
        return [r for r in saved if isinstance(r, dict) and isinstance(r.get("id"), str)]

    def _record(self, result: dict) -> None:
        self.store.write_json(PENDING, [r for r in self._pending() if r["id"] != result["id"]] + [result])

    def results(self) -> list[dict]:
        update = self.updater.result()
        if update and update.get("command_id"):
            self._record({"id": update["command_id"], "status": update["status"],
                          "result": str(update.get("reason") or update.get("version") or "")[:500]})
        return self._pending()[:20]

    def acknowledge(self, ids: list[str]) -> None:
        if ids:
            self.store.write_json(PENDING, [r for r in self._pending() if r["id"] not in ids])

    def run(self, command) -> dict | None:
        """Run one command; None when the result arrives later (updates)."""
        if not isinstance(command, dict) or not isinstance(command.get("id"), str):
            return None
        ident, kind = command["id"][:64], command.get("kind")
        if any(r["id"] == ident for r in self._pending()):
            return None  # delivered twice
        args = command.get("args") if isinstance(command.get("args"), dict) else {}
        handler = {
            "restart_hud": self._restart, "update_hud": self._update, "screenshot": self._screenshot,
            "screen_off_now": lambda i, a: self._screen(False), "screen_on_now": lambda i, a: self._screen(True),
            "reload_config": self._reload,
        }.get(kind if isinstance(kind, str) else "")
        try:
            outcome = handler(ident, args) if handler else ("failed", "unknown_command")
        except requests.RequestException as exc:
            outcome = ("failed", f"network: {exc}")
        except Exception as exc:
            log.exception("Command %s failed", kind)
            outcome = ("failed", f"error: {exc}")
        if outcome is None:
            return None
        result = {"id": ident, "status": outcome[0], "result": outcome[1][:500]}
        self._record(result)
        return result

    def _restart(self, ident, args):
        self.restart_requested.set()  # the main loop exits 75; systemd starts us again
        return "done", ""

    def _reload(self, ident, args):
        self.on_reload()
        return "done", ""

    def _screen(self, power: bool):
        snapshot = self.state.snapshot()
        self.state.update(screen_override={"power": power,
                                           "until": next_boundary(snapshot.schedule, self.clock())})
        return "done", ""

    def _screenshot(self, ident, args):
        png = encode_shot(self.renderer.frame(self.state.snapshot()).image)
        if png is None:
            return "failed", "too_large"
        token = self.store.read_token()
        status = self.client.post_shot(token, ident, png) if token else 401
        return ("done", "") if 200 <= status < 300 else ("failed", f"upload: HTTP {status}")

    def _update(self, ident, args):
        version = args.get("version")
        if version == self.updater.current:
            return "done", version
        release = self.updater.available
        if not release or release.get("version") != version:
            status, body = self.client.latest_release()
            release = body if status == 200 else None
        if not release or release.get("version") != version:
            return "failed", "unknown_version"
        self.updater.request(release, command_id=ident)
        return None
