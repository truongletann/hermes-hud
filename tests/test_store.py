import os
import stat

from app.agent_config import apply_config
from app.design.templates import load_template
from app.state import State
from app.store import Store


def test_token_is_private_and_atomic(tmp_path):
    store = Store(tmp_path)
    store.write_token("hud_d_abc")
    path = tmp_path / "data" / "token"
    if os.name == "posix" and not str(tmp_path).startswith("/mnt/"):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert store.read_token() == "hud_d_abc"
    assert sorted(p.name for p in path.parent.iterdir()) == ["assets", "token"]
    store.clear_token()
    assert store.read_token() is None


def test_config_and_data_survive_a_restart(tmp_path):
    Store(tmp_path).save_config(7, {"name": "Phòng khách"})
    Store(tmp_path).save_data(3, {"email": {"value": "1", "updated_at": 5}})
    assert Store(tmp_path).load_config() == (7, {"name": "Phòng khách"})
    assert Store(tmp_path).load_data() == (3, {"email": {"value": "1", "updated_at": 5}})


def test_damaged_files_fall_back(tmp_path):
    store = Store(tmp_path)
    (tmp_path / "data" / "config.json").write_text("{not json")
    (tmp_path / "data" / "data.json").write_text("[1]")
    assert store.load_config() == (0, None) and store.load_data() == (0, {})


def test_apply_config(tmp_path):
    state = State(tmp_path / "theme.json", 45)
    design = load_template("tong-quan")
    config = {"name": "Bàn", "timezone": "Europe/Berlin", "design": {"id": "d", "version": 2, "doc": design},
              "overrides": {"cpu.hidden": True, "cpu.x": 1},
              "schedule": {"default_page": "main", "rules": []}}
    apply_config(state, config, None, "host")
    snapshot = state.snapshot()
    assert (snapshot.name, snapshot.timezone, snapshot.design) == ("Bàn", "Europe/Berlin", design)
    assert snapshot.overrides == {"cpu.hidden": True} and snapshot.schedule["default_page"] == "main"
    # a broken design keeps the previous one; a broken schedule is dropped
    apply_config(state, {"design": {"doc": {"schema": 9}}, "schedule": {"rules": 1}}, None, "host")
    assert state.snapshot().design == design and state.snapshot().schedule is None
    assert state.snapshot().name == "host"
