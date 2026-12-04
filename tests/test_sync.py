import hashlib
from types import SimpleNamespace

import pytest
import requests

from app.design.templates import load_template
from app.hub.client import HubClient
from app.hub.sync import SyncLoop
from app.state import State
from app.store import Store

IMAGE = b"not-really-a-png"
SHA = hashlib.sha256(IMAGE).hexdigest()


class FakeHub:
    def __init__(self):
        self.calls = []
        self.answers = {}
        self.down = False

    def _answer(self, name, *args, default=(200, {})):
        if self.down:
            raise requests.ConnectionError("down")
        self.calls.append((name, *args))
        queued = self.answers.get(name)
        return queued.pop(0) if queued else default

    def pair(self, nonce, orientation):
        return self._answer("pair", nonce, default=(200, {"code": "K7Q4M2", "expires_in": 600}))

    def poll(self, nonce):
        return self._answer("poll", nonce, default=(202, {}))

    def sync(self, token, body):
        return self._answer("sync", token, body, default=(200, {"poll_s": 60}))

    def latest_release(self):
        return self._answer("release", default=(404, {}))

    def asset(self, token, sha):
        return self._answer("asset", sha, default=IMAGE)


class FakeCommands:
    def __init__(self):
        self.ran, self.pending, self.acked = [], [], []

    def run(self, command):
        self.ran.append(command)
        self.pending.append({"id": command["id"], "status": "done", "result": ""})

    def results(self):
        return list(self.pending)

    def acknowledge(self, ids):
        self.acked += ids
        self.pending = [r for r in self.pending if r["id"] not in ids]


class FakeUpdater:
    def __init__(self):
        self.offers = []

    def offer(self, release, auto_update):
        self.offers.append((release, auto_update))


def make(tmp_path, enabled=True):
    settings = SimpleNamespace(hub_enabled=enabled, orientation="LANDSCAPE", api_port=8765, device_name="host")
    store, state = Store(tmp_path), State(tmp_path / "theme.json", 45)
    state.update(telemetry={"vars": {"ip_lan": "192.168.1.24"}})
    hub, commands, updater = FakeHub(), FakeCommands(), FakeUpdater()
    loop = SyncLoop(settings, store, state, lambda: {"cpu": 1}, commands, hub, updater, clock=lambda: 0.0)
    return SimpleNamespace(loop=loop, store=store, state=state, hub=hub, commands=commands, updater=updater)


def names(hub):
    return [call[0] for call in hub.calls]


def test_pairing_window(tmp_path):
    t = make(tmp_path)
    assert t.loop.step(0) == 1 and names(t.hub) == ["release"]
    assert t.loop.step(1) == 10 and t.loop.status["pairing_code"] == "K7Q4M2"
    assert t.state.snapshot().status["pairing"] == "K7Q4M2"
    assert t.loop.step(11) == 10 and names(t.hub)[-1] == "poll"
    t.loop.step(601)
    assert names(t.hub)[-1] == "pair"
    first, second = [call[1] for call in t.hub.calls if call[0] == "pair"]
    assert first != second and len(first) >= 43
    count = len(t.hub.calls)
    assert t.loop.step(1801) == 600
    assert t.loop.step(2401) == 600 and len(t.hub.calls) == count
    assert t.loop.status["pairing_hint"] == "ghép: 192.168.1.24:8765" and t.loop.status["pairing_code"] is None
    t.loop.step(86401)
    assert names(t.hub)[-1] == "release"
    t.loop.restart_pairing(86500)
    t.loop.step(86500)
    assert names(t.hub)[-1] == "pair"


def test_claim_then_first_sync_asks_for_everything(tmp_path):
    t = make(tmp_path)
    t.hub.answers["poll"] = [(200, {"device_id": "d1", "token": "hud_d_secret"})]
    t.loop.step(0)
    t.loop.step(1)
    assert t.loop.step(11) == 0 and t.store.read_token() == "hud_d_secret"
    assert t.loop.step(11) == 60
    _, token, body = t.hub.calls[-1]
    assert token == "hud_d_secret"
    assert body["protocol"] == 1 and body["config_rev"] == 0 and body["data_rev"] == 0 and "telemetry" not in body
    assert t.state.snapshot().status["pairing"] is None


def test_config_assets_data_commands_and_hot(tmp_path):
    t = make(tmp_path)
    t.store.write_token("tok")
    design = load_template("tong-quan")
    design["theme"]["background"] = {"kind": "image", "asset": SHA, "fit": "cover", "dim": 0}
    t.hub.answers["sync"] = [(200, {
        "poll_s": 5, "hot": True, "config_rev": 4, "config": {"name": "Bàn", "design": {"doc": design}},
        "data_rev": 2, "data": {"k": {"value": "1", "updated_at": 0}},
        "commands": [{"id": "c1", "kind": "reload_config", "args": {}}],
        "release": {"version": "2.0.1"}})]
    assert t.loop.step(0) == 0  # an image is still to be fetched
    assert t.state.snapshot().name == "Bàn" and t.state.snapshot().data["k"]["value"] == "1"
    assert [c["id"] for c in t.commands.ran] == ["c1"] and t.updater.offers[0][1] is True
    assert t.loop.step(0) == 1 and t.store.has_asset(SHA)
    assert t.loop.step(1) == 60
    body = t.hub.calls[-1][2]
    assert body["telemetry"] == {"cpu": 1} and body["config_rev"] == 4 and body["data_rev"] == 2
    assert t.commands.acked == ["c1"]


def test_corrupt_download_is_never_stored(tmp_path):
    t = make(tmp_path)
    t.store.write_token("tok")
    design = load_template("tong-quan")
    design["theme"]["background"] = {"kind": "image", "asset": SHA, "fit": "cover", "dim": 0}
    t.hub.answers["sync"] = [(200, {"poll_s": 60, "config_rev": 1, "config": {"design": {"doc": design}}})]
    t.hub.answers["asset"] = [b"tampered"]
    t.loop.step(0)
    t.loop.step(0)
    assert not t.store.has_asset(SHA)


def test_backoff_offline_and_recovery(tmp_path):
    t = make(tmp_path)
    t.store.write_token("tok")
    t.hub.down = True
    assert [t.loop.step(n) for n in range(5)] == [60, 120, 240, 300, 300]
    assert t.loop.status["offline"] and t.state.snapshot().status["offline"]
    t.hub.down = False
    assert t.loop.step(6) == 60 and not t.state.snapshot().status["offline"]
    t.hub.down = True
    assert t.loop.step(7) == 60


@pytest.mark.parametrize("status,delay", [(400, 300), (429, 300), (500, 60)])
def test_error_answers(tmp_path, status, delay):
    t = make(tmp_path)
    t.store.write_token("tok")
    t.hub.answers["sync"] = [(status, {"error": "protocol"})]
    assert t.loop.step(0) == delay and t.loop.paired


def test_unauthorised_forgets_the_token_and_keeps_the_design(tmp_path):
    t = make(tmp_path)
    t.store.write_token("tok")
    t.state.update(design=load_template("dong-ho"))
    t.hub.answers["sync"] = [(401, {})]
    assert t.loop.step(5000) == 10 and not t.loop.paired
    assert t.state.snapshot().design == load_template("dong-ho")
    t.loop.step(5001)
    t.loop.step(5002)
    assert names(t.hub)[-1] == "pair"


def test_disabled_hub_is_silent(tmp_path):
    t = make(tmp_path, enabled=False)
    assert t.loop.step(0) == 3600 and t.hub.calls == []
    assert t.loop.status["pairing_hint"] is None


def test_client_sends_token_in_header_and_nonce_in_body():
    seen = []

    class Session:
        headers = {}

        def request(self, method, url, headers, timeout, allow_redirects, **kwargs):
            seen.append((method, url, headers, kwargs))
            return SimpleNamespace(status_code=202, json=lambda: {})

    client = HubClient("https://hub.test/", Session())
    client.poll("n" * 43)
    client.sync("tok", {})
    assert seen[0][1] == "https://hub.test/api/agent/pair/poll" and seen[0][3]["json"] == {"nonce": "n" * 43}
    assert seen[1][2] == {"Authorization": "Bearer tok"} and "tok" not in seen[1][1]
