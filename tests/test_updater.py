import base64
from datetime import datetime
import hashlib
import json

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from app.hub.updater import Updater, in_window
from app.state import State
from app.store import Store

PACKAGE = b"a release tarball"
KEY = Ed25519PrivateKey.generate()
NOON = datetime(2026, 12, 7, 12, 0)
NIGHT = datetime(2026, 12, 7, 3, 30)


class Client:
    def __init__(self):
        self.downloads = []

    def download(self, path, limit):
        self.downloads.append(path)
        return PACKAGE


def release(version="2.1.0", **extra):
    return {"version": version, "sha256": hashlib.sha256(PACKAGE).hexdigest(),
            "sig": base64.b64encode(KEY.sign(PACKAGE)).decode(),
            "url": f"/releases/hermes-hud-{version}.tar.gz", **extra}


def make(tmp_path, now=NOON):
    public = tmp_path / "pub.pem"
    public.write_bytes(KEY.public_key().public_bytes(serialization.Encoding.PEM,
                                                     serialization.PublicFormat.SubjectPublicKeyInfo))
    store = Store(tmp_path)
    client = Client()
    updater = Updater(store, client, State(tmp_path / "theme.json", 45), current="2.0.0", public_key=public,
                      clock=lambda: now)
    return updater, client, store.data_dir / "update"


def test_good_release_becomes_a_request(tmp_path):
    updater, _, directory = make(tmp_path)
    updater.request(release(), command_id="c1")
    request = json.loads((directory / "request.json").read_text())
    assert request["version"] == "2.1.0" and request["sig"] == release()["sig"]
    assert (directory / request["file"]).read_bytes() == PACKAGE
    assert updater.installing() == "2.1.0" and updater.result() is None


@pytest.mark.parametrize("change,reason", [
    ({"sig": base64.b64encode(b"0" * 64).decode()}, "bad_signature"), ({"sig": "###"}, "bad_signature"),
    ({"sha256": "0" * 64}, "bad_hash"), ({"url": "https://evil.test/x"}, "bad_url"),
    ({"version": "2.1.0; rm -rf /"}, "bad_version"),
])
def test_tampered_release_is_refused(tmp_path, change, reason):
    updater, _, directory = make(tmp_path)
    updater.request({**release(), **change}, command_id="c1")
    assert not (directory / "request.json").exists()
    outcome = updater.result()
    assert (outcome["status"], outcome["reason"], outcome["command_id"]) == ("failed", reason, "c1")
    assert updater.result() is None


def test_placeholder_key_refuses_everything(tmp_path):
    updater, _, directory = make(tmp_path)
    updater.public_key.write_text("PLACEHOLDER")
    updater.request(release())
    assert updater.result()["reason"] == "bad_signature"


def test_auto_update_waits_for_quiet_hours(tmp_path):
    updater, client, directory = make(tmp_path)
    updater.offer(release(), auto_update=True)
    assert client.downloads == [] and updater.available["version"] == "2.1.0"
    updater.clock = lambda: NIGHT
    updater.offer(release(), auto_update=True)
    assert (directory / "request.json").exists()


def test_urgent_installs_at_once_and_off_never_does(tmp_path):
    updater, client, _ = make(tmp_path, NIGHT)
    updater.offer(release(), auto_update=False)
    assert client.downloads == []
    updater.clock = lambda: NOON
    updater.offer(release(urgent=True), auto_update=False)
    assert len(client.downloads) == 1


@pytest.mark.parametrize("version", ["2.0.0", "1.9.9", "junk"])
def test_never_downgrades_by_itself(tmp_path, version):
    updater, client, _ = make(tmp_path, NIGHT)
    updater.offer(release(version, urgent=True), auto_update=True)
    assert client.downloads == []


def test_a_failed_package_is_not_retried_automatically(tmp_path):
    updater, client, _ = make(tmp_path, NIGHT)
    broken = {**release(), "sig": base64.b64encode(b"0" * 64).decode()}
    updater.offer(broken, auto_update=True)
    updater.offer(broken, auto_update=True)
    assert len(client.downloads) == 1


def test_result_from_the_root_updater_maps_to_the_command(tmp_path):
    updater, _, directory = make(tmp_path)
    updater.request(release(), command_id="c7")
    (directory / "result.json").write_text(json.dumps({"version": "2.1.0", "status": "done"}))
    assert updater.result()["command_id"] == "c7"


def test_window():
    off = {"rules": [{"days": [0], "from": "01:00", "to": "06:00", "action": "off"}]}
    assert in_window(off, datetime(2026, 12, 7, 1, 30)) and not in_window(off, datetime(2026, 12, 7, 7, 0))
    assert not in_window(off, datetime(2026, 12, 8, 3, 30))  # the off rule defines the window
    assert in_window(None, NIGHT) and not in_window(None, NOON)
