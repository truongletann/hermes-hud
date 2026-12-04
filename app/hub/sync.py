"""Pairing (C7) and the adaptive sync loop (C8). One network exchange per step."""
import logging
import secrets
from threading import Event
from time import monotonic

import requests

from app.agent_config import apply_config
from app.hub.assets import BadAsset, fetch_asset, wanted_assets
from app.state import State
from app.store import Store
from app.version import __version__

log = logging.getLogger(__name__)
PAIR_WINDOW_S = 1800
CODE_LIFE_S = 600
PAIR_POLL_S = 10
RELEASE_CHECK_S = 86400
BACKOFF_S = (60, 120, 240, 300)
SLOW_S = 300
OFFER_EVERY_S = 600


class SyncLoop:
    def __init__(self, settings, store: Store, state: State, telemetry_source, commands, client, updater,
                 fallback_design=lambda: None, clock=monotonic):
        self.settings, self.store, self.state = settings, store, state
        self.telemetry_source, self.commands, self.client, self.updater = telemetry_source, commands, client, updater
        self.fallback_design = fallback_design
        self.wake = Event()
        self.hot = False
        self.offline = False
        self.failures = 0
        self.code: str | None = None
        self._nonce: str | None = None
        self._code_at = 0.0
        self._window_start = clock()
        self._release_at: float | None = None
        self._assets: list[str] = []
        self._bad: set[str] = set()
        self._offer_at = 0.0
        self._reload = False

    # --- public ---------------------------------------------------------
    @property
    def paired(self) -> bool:
        return self.store.read_token() is not None

    @property
    def status(self) -> dict:
        paired = self.paired
        hint = None
        if self.settings.hub_enabled and not paired and self.code is None:
            address = self.state.snapshot().telemetry.get("vars", {}).get("ip_lan")
            hint = f"ghép: {address or 'máy này'}:{self.settings.api_port}"
        return {"paired": paired, "offline": paired and self.offline,
                "pairing_code": None if paired else self.code, "pairing_hint": hint}

    def restart_pairing(self, now: float | None = None) -> None:
        self._window_start = monotonic() if now is None else now
        self.code = None
        self.wake.set()

    def reload_config(self) -> None:
        self._reload = True
        self.wake.set()

    def step(self, now: float) -> float:
        """Do at most one exchange; return the seconds to wait before the next."""
        if not self.settings.hub_enabled:
            return 3600
        try:
            token = self.store.read_token()
            delay = self._unpaired(now) if token is None else self._paired(token, now)
        except requests.RequestException as exc:
            log.warning("Hub unreachable: %s", exc)
            delay = self._failed()
        except Exception:
            log.exception("Sync failed")
            delay = self._failed()
        self._publish()
        return delay

    # --- unpaired -------------------------------------------------------
    def _unpaired(self, now: float) -> float:
        if self._release_at is None or now - self._release_at >= RELEASE_CHECK_S:
            self._release_at = now
            status, body = self.client.latest_release()
            if status == 200:
                self.updater.offer(body, auto_update=True)
            return 1
        if self.updater.available and now >= self._offer_at:
            # Quiet hours may start long after the daily check: ask again until it installs.
            self._offer_at = now + OFFER_EVERY_S
            self.updater.offer(self.updater.available, auto_update=True)
        if now - self._window_start >= PAIR_WINDOW_S:
            self.code = None
            return min(600.0, max(1.0, self._release_at + RELEASE_CHECK_S - now))
        if self.code is None or now - self._code_at >= CODE_LIFE_S:
            self._nonce = secrets.token_urlsafe(32)
            status, body = self.client.pair(self._nonce, self.settings.orientation.lower())
            code = body.get("code")
            if status != 200 or not isinstance(code, str):
                self.code = None
                return 60 if status != 429 else SLOW_S
            self.code, self._code_at = code[:12], now
            return PAIR_POLL_S
        status, body = self.client.poll(self._nonce)
        token = body.get("token")
        if status == 200 and isinstance(token, str):
            self.store.write_token(token)
            self.code, self._reload, self.failures, self.offline = None, True, 0, False
            return 0
        if status == 410:
            self.code = None
        return PAIR_POLL_S

    # --- paired ---------------------------------------------------------
    def _paired(self, token: str, now: float) -> float:
        if self._assets:
            return self._fetch_next_asset(token)
        config_rev = 0 if self._reload else self.store.load_config()[0]
        snapshot = self.state.snapshot()
        results = self.commands.results()
        body = {"protocol": 1, "hud_version": __version__, "has_hermes": snapshot.has_hermes,
                "orientation": self.settings.orientation.lower(), "config_rev": config_rev,
                "data_rev": self.store.load_data()[0], "results": results}
        if self.hot:
            body["telemetry"] = self.telemetry_source()
        status, answer = self.client.sync(token, body)
        if status == 401:
            log.warning("The hub no longer knows this machine; waiting to be paired again")
            self.store.clear_token()
            self.hot, self.offline, self.failures = False, False, 0
            self.restart_pairing(now)
            return PAIR_POLL_S
        if status == 400:
            log.error("The hub rejected protocol 1; update this software")
            self.offline = False
            return SLOW_S
        if status == 429:
            return SLOW_S
        if status != 200:
            log.warning("Hub answered HTTP %s", status)
            return self._failed()
        self.failures, self.offline = 0, False
        self.commands.acknowledge([r["id"] for r in results])
        self._apply(answer)
        poll = answer.get("poll_s")
        poll = max(1, min(3600, poll)) if type(poll) is int else 60
        if self._assets:
            return 0
        return min(poll, 5) if self.commands.results() else poll

    def _apply(self, answer: dict) -> None:
        self.hot = answer.get("hot") is True
        config, rev = answer.get("config"), answer.get("config_rev")
        if isinstance(config, dict) and type(rev) is int:
            self.store.save_config(rev, config)
            self._reload = False
            apply_config(self.state, config, self.fallback_design(), self.settings.device_name)
            self._bad.clear()
        # Every time, so a restart or a cut connection never loses an image for good.
        snapshot = self.state.snapshot()
        self._assets = [sha for sha in wanted_assets(snapshot.design, snapshot.overrides)
                        if sha not in self._bad and not self.store.has_asset(sha)]
        data, data_rev = answer.get("data"), answer.get("data_rev")
        if isinstance(data, dict) and type(data_rev) is int:
            self.store.save_data(data_rev, data)
            self.state.update(data=data)
        commands = answer.get("commands")
        for command in commands if isinstance(commands, list) else []:
            self.commands.run(command)
        release = answer.get("release")
        if isinstance(release, dict):
            saved = self.store.load_config()[1] or {}
            self.updater.offer(release, auto_update=saved.get("auto_update", True) is not False)

    def _fetch_next_asset(self, token: str) -> float:
        sha = self._assets.pop(0)
        try:
            self.store.save_asset(sha, fetch_asset(self.client, token, sha))
            self.state.changed.set()
        except (BadAsset, requests.HTTPError) as exc:
            log.warning("Skipping image: %s", exc)
            self._bad.add(sha)  # retried when the configuration changes
        return 0 if self._assets else 1

    def _failed(self) -> float:
        delay = BACKOFF_S[min(self.failures, len(BACKOFF_S) - 1)]
        self.failures += 1
        self.offline = True
        return delay

    def _publish(self) -> None:
        status = self.status
        overlay = {**self.state.snapshot().status, "offline": status["offline"], "pairing": status["pairing_code"],
                   "pairing_hint": status["pairing_hint"]}
        if overlay != self.state.snapshot().status:
            self.state.update(status=overlay)

    def run(self, stop: Event) -> None:
        while not stop.is_set():
            delay = self.step(monotonic())
            self.wake.wait(delay)
            self.wake.clear()
