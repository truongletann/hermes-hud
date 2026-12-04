from datetime import datetime
from io import BytesIO
from types import SimpleNamespace

from PIL import Image
import pytest

from app.design.templates import load_template
from app.hub.commands import EXIT_RESTART, Commands, encode_shot
from app.renderer import Renderer
from app.state import State
from app.store import Store

NOW = datetime(2026, 12, 7, 12, 0)


class Client:
    def __init__(self):
        self.shots, self.releases, self.status = [], {}, 201

    def post_shot(self, token, command_id, png):
        self.shots.append((token, command_id, png))
        return self.status

    def latest_release(self):
        return (200, self.releases) if self.releases else (404, {})


class Updater:
    current = "2.0.0"
    available = None

    def __init__(self):
        self.requests, self.outcome = [], None

    def request(self, release, command_id=None):
        self.requests.append((release, command_id))

    def result(self):
        outcome, self.outcome = self.outcome, None
        return outcome


def make(tmp_path):
    store, state = Store(tmp_path), State(tmp_path / "theme.json", 45)
    store.write_token("tok")
    renderer = Renderer("LANDSCAPE", (480, 320), 60)
    client, updater, reloads = Client(), Updater(), []
    commands = Commands(store, state, renderer, client, updater, lambda: reloads.append(1), clock=lambda: NOW)
    return SimpleNamespace(store=store, state=state, renderer=renderer, client=client, updater=updater,
                           reloads=reloads, commands=commands)


def command(kind, ident="c1", **args):
    return {"id": ident, "kind": kind, "args": args}


@pytest.mark.parametrize("kind", ["reboot", "shell", None, ["restart_hud"]])
def test_unknown_kinds_are_refused(tmp_path, kind):
    t = make(tmp_path)
    assert t.commands.run(command(kind)) == {"id": "c1", "status": "failed", "result": "unknown_command"}
    assert not t.commands.restart_requested.is_set()


def test_screenshot_posts_a_png(tmp_path):
    t = make(tmp_path)
    assert t.commands.run(command("screenshot"))["status"] == "done"
    token, ident, png = t.client.shots[0]
    assert (token, ident) == ("tok", "c1") and Image.open(BytesIO(png)).size == (480, 320)
    t.client.status = 413
    assert t.commands.run(command("screenshot", "c2"))["result"] == "upload: HTTP 413"


def test_screenshot_too_large():
    noise = Image.effect_noise((1200, 1200), 100).convert("RGB")
    assert encode_shot(noise) is None


def test_screen_override_lasts_until_the_next_boundary(tmp_path):
    t = make(tmp_path)
    design = load_template("dong-ho")
    schedule = {"default_page": "main", "rules": [{"days": [0], "from": "22:00", "to": "23:00", "action": "off"}]}
    t.state.update(design=design, schedule=schedule)
    t.commands.run(command("screen_off_now"))
    assert t.renderer.frame(t.state.snapshot(), NOW, 0).power is False
    assert t.renderer.frame(t.state.snapshot(), datetime(2026, 12, 7, 22, 0), 0).power is False  # off rule
    assert t.renderer.frame(t.state.snapshot(), datetime(2026, 12, 7, 23, 0), 0).power is True
    t.commands.run(command("screen_on_now", "c2"))
    assert t.state.snapshot().screen_override["power"] is True
    assert t.renderer.frame(t.state.snapshot(), NOW, 0).power is True


def test_reload_and_duplicate_delivery(tmp_path):
    t = make(tmp_path)
    t.commands.run(command("reload_config"))
    t.commands.run(command("reload_config"))
    assert t.reloads == [1]
    assert [r["id"] for r in t.commands.results()] == ["c1"]


def test_restart_result_survives_the_restart(tmp_path):
    t = make(tmp_path)
    t.commands.run(command("restart_hud"))
    assert t.commands.restart_requested.is_set() and EXIT_RESTART == 75
    again = make(tmp_path)
    assert again.commands.results() == [{"id": "c1", "status": "done", "result": ""}]
    again.commands.acknowledge(["c1"])
    assert make(tmp_path).commands.results() == []


def test_update_hands_off_to_the_updater(tmp_path):
    t = make(tmp_path)
    t.client.releases = {"version": "2.1.0", "sha256": "x", "sig": "y", "url": "/releases/a"}
    assert t.commands.run(command("update_hud", version="9.9.9"))["result"] == "unknown_version"
    assert t.commands.run(command("update_hud", "c2", version="2.0.0")) == {"id": "c2", "status": "done", "result": "2.0.0"}
    assert t.commands.run(command("update_hud", "c3", version="2.1.0")) is None
    assert t.updater.requests == [(t.client.releases, "c3")]
    t.updater.outcome = {"version": "2.1.0", "status": "failed", "reason": "bad_signature", "command_id": "c3"}
    assert {"id": "c3", "status": "failed", "result": "bad_signature"} in t.commands.results()
