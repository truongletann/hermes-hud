from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest
from pydantic import SecretStr

from app.agent_config import LocalDesign, apply_config
from app.api import create_api
from app.renderer import Renderer
from app.state import State
from app.store import Store

KEY = "0123456789abcdef"
AUTH = ("admin", KEY)
WRITE = {"X-Settings-Request": "1"}


class Sync:
    def __init__(self):
        self.paired = False
        self.restarts = 0

    @property
    def status(self):
        return {"paired": self.paired, "offline": False, "pairing_code": None, "pairing_hint": None}

    def restart_pairing(self):
        self.restarts += 1


def make(tmp_path, hub_enabled=True):
    settings = SimpleNamespace(api_key=SecretStr(KEY), web_username="admin", web_password=SecretStr(KEY),
                               hub_enabled=hub_enabled, hub_url="https://hud.core47.xyz", device_name="host")
    store, state, sync = Store(tmp_path), State(45, "host"), Sync()
    renderer = Renderer("PORTRAIT", (320, 480), 60)
    local = LocalDesign(store, "PORTRAIT", tmp_path / "data" / "theme.json")
    apply_config(state, None, local.compose()[0], "host")
    client = TestClient(create_api(settings, state, renderer, local, sync))
    return SimpleNamespace(client=client, state=state, store=store, sync=sync, local=local)


def test_health_and_status_keep_their_contract(tmp_path):
    t = make(tmp_path)
    t.state.report_health(status="ok", serial_port=None)
    assert t.client.get("/health").status_code == 401
    body = t.client.get("/health", headers={"X-API-Key": KEY}).json()
    assert body == {"status": "ok", "serial_port": None, "version": "2.0.1"}
    sent = t.client.post("/api/status", headers={"X-API-Key": KEY},
                         json={"state": "RUNNING", "task": "x", "meta": {"vps": "CX33"}})
    assert (sent.status_code, sent.json()) == (202, {"accepted": True})
    assert t.state.snapshot().has_hermes


def test_unpaired_edits_title_colours_and_blocks(tmp_path):
    t = make(tmp_path)
    view = t.client.get("/settings/design", auth=AUTH).json()
    assert view["paired"] is False and {w["id"] for w in view["widgets"]} >= {"title", "cpu", "hermes"}
    t.store.save_config(3, {"name": "from the hub"})
    change = {"title": "Nhà bếp", "background": "#000000", "hidden": ["hermes"],
              "palette": {"text": "#FFFFFF", "muted": "#888888", "accent": "#FF0000", "warn": "#FFAA00",
                          "card": "#111111"}}
    assert t.client.put("/settings/design", auth=AUTH, json=change).status_code == 403
    saved = t.client.put("/settings/design", auth=AUTH, headers=WRITE, json=change).json()
    assert saved["title"] == "Nhà bếp" and saved["palette"]["accent"] == "#FF0000"
    snapshot = t.state.snapshot()
    assert snapshot.overrides["hermes.hidden"] is True and snapshot.overrides["title.props.content"] == "Nhà bếp"
    assert snapshot.design["theme"]["background"]["color"] == "#000000"
    assert t.store.load_config() == (0, None)
    assert LocalDesign(t.store, "PORTRAIT", t.store.data_dir / "theme.json").settings()["title"] == "Nhà bếp"
    preview = t.client.post("/settings/preview", auth=AUTH, headers=WRITE, json={"title": "Thử"})
    assert preview.status_code == 200 and preview.content.startswith(b"\x89PNG")


@pytest.mark.parametrize("change", [{"background": "red"}, {"hidden": ["../x"]}, {"title": "a" * 201},
                                    {"order": []}])
def test_rejects_bad_settings(tmp_path, change):
    t = make(tmp_path)
    assert t.client.put("/settings/design", auth=AUTH, headers=WRITE, json=change).status_code == 422


def test_paired_is_read_only(tmp_path):
    t = make(tmp_path)
    t.sync.paired = True
    assert t.client.get("/settings/design", auth=AUTH).json()["paired"] is True
    assert t.client.put("/settings/design", auth=AUTH, headers=WRITE, json={}).status_code == 409
    assert t.client.post("/settings/pair", auth=AUTH, headers=WRITE).status_code == 409
    assert t.client.post("/settings/preview", auth=AUTH, headers={**WRITE, "Content-Type": "application/json"}, content="null").status_code == 200


def test_pair_button_restarts_the_window(tmp_path):
    t = make(tmp_path)
    assert t.client.post("/settings/pair", auth=AUTH, headers=WRITE).status_code == 202
    assert t.sync.restarts == 1
    off = make(tmp_path / "off", hub_enabled=False)
    assert off.client.get("/settings/design", auth=AUTH).json()["hub_enabled"] is False
    assert off.client.post("/settings/pair", auth=AUTH, headers=WRITE).status_code == 404


def test_pages_need_a_login(tmp_path):
    t = make(tmp_path)
    assert t.client.get("/settings").status_code == 401
    page = t.client.get("/settings", auth=AUTH)
    assert page.status_code == 200 and "Ghép với hub" in page.text
