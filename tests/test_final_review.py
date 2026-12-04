"""Failure paths found by the final branch review."""
import json
import os
from pathlib import Path
import time

import requests

from app.agent_config import local_design
from app.design.templates import load_template
from app.store import Store
from test_api import WRITE, AUTH, make as make_api
from test_sync import IMAGE, SHA, make as make_sync
from test_updater import NIGHT, NOON, make as make_updater, release

ROOT = Path(__file__).resolve().parents[1]


def test_a_package_the_root_updater_rejected_is_not_retried(tmp_path):
    updater, client, directory = make_updater(tmp_path, NIGHT)
    updater.offer(release(), auto_update=True)
    (directory / "request.json").unlink()
    (directory / "result.json").write_text(json.dumps(
        {"version": "2.1.0", "status": "failed", "reason": "unhealthy", "sha256": release()["sha256"]}))
    updater.offer(release(), auto_update=True)
    assert len(client.downloads) == 1
    assert updater.result()["reason"] == "unhealthy"
    updater.offer(release(), auto_update=True)
    assert len(client.downloads) == 1


def test_a_request_nobody_picks_up_expires(tmp_path):
    updater, _, directory = make_updater(tmp_path, NOON)
    updater.request(release(), command_id="c1")
    old = time.time() - 3600
    os.utime(directory / "request.json", (old, old))
    assert updater.installing() is None and not (directory / "request.json").exists()
    assert (updater.result() or {})["command_id"] == "c1"


def test_unpaired_machine_installs_when_the_window_opens(tmp_path):
    t = make_sync(tmp_path)
    t.hub.answers["release"] = [(200, {"version": "9.0.0"})]
    t.updater.available = None

    def offer(release, auto_update):
        t.updater.offers.append((release, auto_update))
        t.updater.available = release

    t.updater.offer = offer
    for now in (0, 1, 700, 1400):
        t.loop.step(now)
    assert len(t.updater.offers) >= 3


def test_missing_images_are_fetched_again(tmp_path):
    design = load_template("tong-quan")
    design["theme"]["background"] = {"kind": "image", "asset": SHA, "fit": "cover", "dim": 0}
    t = make_sync(tmp_path)
    t.store.write_token("tok")
    t.state.update(design=design)  # as after a restart: the config is known, the image is not
    t.loop.step(0)
    original = t.hub.asset
    t.hub.asset = lambda token, sha: (_ for _ in ()).throw(requests.ConnectionError("cut"))
    t.loop.step(1)
    t.hub.asset = original
    t.loop.step(100)
    t.loop.step(100)
    assert t.store.has_asset(SHA) and t.hub.calls[-1] == ("asset", SHA) and IMAGE


def test_full_disk_does_not_stop_the_start(tmp_path, monkeypatch):
    theme = tmp_path / "theme.json"
    theme.write_text(json.dumps({"background": "#000000"}))
    store = Store(tmp_path)

    def full(*args):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(store, "write_json", full)
    assert local_design(store, "PORTRAIT", theme) is not None
    assert "except OSError" in (ROOT / "main.py").read_text(encoding="utf-8").split('"has_hermes": True})')[1][:200]


def test_hub_turned_off_unlocks_the_lan_page(tmp_path):
    t = make_api(tmp_path, hub_enabled=False)
    t.sync.paired = True
    assert t.client.get("/settings/design", auth=AUTH).json()["paired"] is False
    assert t.client.put("/settings/design", auth=AUTH, headers=WRITE, json={}).status_code == 200


def test_old_service_goes_only_after_the_new_build():
    script = (ROOT / "deploy" / "install-release.sh").read_text(encoding="utf-8")
    assert script.index('build_release "$target"') < script.index("disable --now turzx-custom.service")
