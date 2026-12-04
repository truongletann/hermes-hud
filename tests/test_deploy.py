"""Drive the installer and the root updater inside HUD_PREFIX with stub tools."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(os.name != "posix" or not shutil.which("openssl"), reason="needs bash and openssl")

KEY = Ed25519PrivateKey.generate()
PUBLIC = KEY.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)

STUBS = {
    "systemctl": 'echo "$@" >> "$STUB_LOG"',
    "apt-get": ":",
    "useradd": ":",
    "usermod": ":",
    "id": "exit 0",
    # venv/pip are stubbed; everything else goes to the real interpreter.
    "python3": f'''if [[ "$1" == "-m" && "$2" == "venv" ]]; then
  mkdir -p "$3/bin"; printf '#!/bin/sh\\nexit 0\\n' > "$3/bin/python"; chmod +x "$3/bin/python"; exit 0
fi
exec {sys.executable} "$@"''',
    # /health reports whatever `current` points at, unless that release is marked sick.
    "curl": '''out=""; url=""
while (( $# )); do case "$1" in -o) out="$2"; shift ;; -H) shift ;; --max-time) shift ;; http*) url="$1" ;; esac; shift; done
case "$url" in
  */health) cat >/dev/null; cur="$HUD_PREFIX/opt/hermes-hud/current"
    [[ -f "$cur/sick" ]] && exit 22
    printf '{"status": "ok", "version": "%s"}' "$(basename "$(readlink "$cur")")" ;;
  *) cp "$STUB_HUB/${url##*/}" "$out" ;;
esac''',
}


def package(directory: Path, version: str, extra: dict | None = None) -> bytes:
    """A release tarball made from the real deploy scripts."""
    files = {"main.py": b"print()\n", "requirements.txt": b"", ".env.example": (ROOT / ".env.example").read_bytes()}
    for path in (ROOT / "deploy").iterdir():
        files[f"deploy/{path.name}"] = path.read_bytes()
    files.update(extra or {})
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, content in files.items():
            info = tarfile.TarInfo(name if name.startswith("..") else f"hermes-hud-{version}/{name}")
            info.size, info.mode = len(content), 0o755
            tar.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


def signed(content: bytes) -> dict:
    return {"sha256": hashlib.sha256(content).hexdigest(), "sig": base64.b64encode(KEY.sign(content)).decode()}


class Machine:
    def __init__(self, tmp: Path):
        self.prefix, self.hub, self.bin = tmp / "root", tmp / "hub", tmp / "bin"
        for directory in (self.prefix, self.hub, self.bin):
            directory.mkdir()
        for name, body in STUBS.items():
            (self.bin / name).write_text(f"#!/usr/bin/env bash\n{body}\n")
            (self.bin / name).chmod(0o755)
        (tmp / "pub.pem").write_bytes(PUBLIC)
        self.log = tmp / "systemctl.log"
        self.env = {"PATH": f"{self.bin}:/usr/bin:/bin", "HUD_PREFIX": str(self.prefix), "STUB_HUB": str(self.hub),
                    "STUB_LOG": str(self.log), "HUD_HUB": "http://hub.test", "HUD_PUBKEY_FILE": str(tmp / "pub.pem"),
                    "HUD_HEALTH_SECONDS": "1", "HOME": str(tmp)}
        self.base = self.prefix / "opt" / "hermes-hud"

    def publish(self, version: str, content: bytes, **override):
        manifest = {"version": version, "url": f"/releases/hermes-hud-{version}.tar.gz", **signed(content), **override}
        (self.hub / "latest").write_text(json.dumps(manifest))
        (self.hub / f"hermes-hud-{version}.tar.gz").write_bytes(content)

    def run(self, script: Path):
        return subprocess.run(["bash", str(script)], env=self.env, capture_output=True, text=True, timeout=60)

    def install(self, version="2.0.0"):
        self.publish(version, package(self.hub, version))
        result = self.run(ROOT / "deploy" / "cai.sh")
        assert result.returncode == 0, result.stderr
        return result

    def request(self, release: str, content: bytes, **override):
        staging = self.base / "data" / "update" / "staging"
        staging.mkdir(parents=True, exist_ok=True)
        (staging / f"hermes-hud-{release}.tar.gz").write_bytes(content)
        body = {"version": release, "file": f"staging/hermes-hud-{release}.tar.gz", **signed(content), **override}
        (self.base / "data" / "update" / "request.json").write_text(json.dumps(body))

    def update(self):
        result = self.run(self.prefix / "usr" / "local" / "lib" / "hermes-hud" / "apply-update.sh")
        outcome = json.loads((self.base / "data" / "update" / "result.json").read_text())
        assert not (self.base / "data" / "update" / "request.json").exists()
        return result, outcome

    def current(self):
        return os.readlink(self.base / "current")


@pytest.fixture
def machine(tmp_path):
    return Machine(tmp_path)


def test_fresh_install(machine):
    machine.install()
    assert machine.current() == "releases/2.0.0"
    env = (machine.base / ".env").read_text()
    assert "API_KEY=\n" not in env and "WEB_PASSWORD=\n" not in env
    assert (machine.prefix / "etc" / "hermes-hud" / "release.pub").read_bytes() == PUBLIC
    assert (machine.prefix / "etc" / "systemd" / "system" / "hermes-hud-update.path").is_file()
    assert "restart hermes-hud.service" in machine.log.read_text()


def test_upgrades_the_old_layout_in_place(machine):
    machine.base.mkdir(parents=True)
    (machine.base / "main.py").write_text("old")
    (machine.base / ".env").write_text("API_KEY=keepme-keepme-keepme\n")
    (machine.base / "data").mkdir()
    (machine.base / "data" / "theme.json").write_text('{"accent": "#FF0000"}')
    units = machine.prefix / "etc" / "systemd" / "system"
    units.mkdir(parents=True)
    (units / "turzx-custom.service").write_text("WorkingDirectory=/opt/hermes-hud\n")
    machine.install()
    assert (machine.base / "releases" / "legacy" / "main.py").read_text() == "old"
    assert "keepme" in (machine.base / ".env").read_text()
    assert (machine.base / "data" / "theme.json").exists()
    assert not (units / "turzx-custom.service").exists()
    assert "disable --now turzx-custom.service" in machine.log.read_text()


@pytest.mark.parametrize("override", [{"sha256": "0" * 64}, {"sig": base64.b64encode(b"x" * 64).decode()},
                                      {"url": "/releases/../x"}])
def test_installer_refuses_a_tampered_package(machine, override):
    machine.publish("2.0.0", package(machine.hub, "2.0.0"), **override)
    assert machine.run(ROOT / "deploy" / "cai.sh").returncode != 0
    assert not (machine.base / "releases").exists()


def test_good_update(machine):
    machine.install()
    machine.request("2.0.1", package(machine.hub, "2.0.1"))
    result, outcome = machine.update()
    assert result.returncode == 0, result.stderr
    assert outcome["status"] == "done" and machine.current() == "releases/2.0.1"


@pytest.mark.parametrize("override,reason", [
    ({"sha256": "0" * 64}, "bad_hash"), ({"sig": base64.b64encode(b"x" * 64).decode()}, "bad_signature"),
    ({"version": "2.0.1/../.."}, "bad_request"),
])
def test_update_refuses_tampering(machine, override, reason):
    machine.install()
    machine.request("2.0.1", package(machine.hub, "2.0.1"), **override)
    result, outcome = machine.update()
    assert result.returncode != 0 and outcome["reason"] == reason
    assert machine.current() == "releases/2.0.0" and not (machine.base / "releases" / "2.0.1").exists()


def test_path_traversal_member_is_rejected(machine):
    machine.install()
    machine.request("2.0.1", package(machine.hub, "2.0.1", {"../evil": b"x"}))
    _, outcome = machine.update()
    assert outcome["reason"] == "bad_archive" and not list(machine.prefix.parent.rglob("evil"))


def test_unhealthy_release_rolls_back(machine):
    machine.install()
    machine.request("2.0.1", package(machine.hub, "2.0.1", {"sick": b"1"}))
    _, outcome = machine.update()
    assert (outcome["status"], outcome["reason"]) == ("failed", "unhealthy")
    assert machine.current() == "releases/2.0.0"


def test_keeps_three_releases(machine):
    machine.install()
    for version in ("2.0.1", "2.0.2", "2.0.3"):
        machine.request(version, package(machine.hub, version))
        assert machine.update()[1]["status"] == "done"
    kept = sorted(p.name for p in (machine.base / "releases").iterdir())
    assert len(kept) == 3 and "2.0.3" in kept


def test_release_script_signs_what_it_builds(tmp_path):
    key = tmp_path / "release.key"
    env = {**os.environ, "HUD_RELEASE_KEY": str(key), "HUD_DIST": str(tmp_path / "dist"), "HUD_DRY_RUN": "1"}
    made = subprocess.run(["bash", str(ROOT / "scripts" / "release-keygen.sh")], env=env, capture_output=True, text=True)
    assert made.returncode == 0 and "BEGIN PUBLIC KEY" in made.stdout
    again = subprocess.run(["bash", str(ROOT / "scripts" / "release-keygen.sh")], env=env, capture_output=True)
    assert again.returncode != 0
    version = (ROOT / "app" / "version.py").read_text().split('"')[1]
    built = subprocess.run(["bash", str(ROOT / "scripts" / "release.sh"), version], env=env, capture_output=True,
                           text=True)
    assert built.returncode == 0, built.stderr
    name = f"hermes-hud-{version}.tar.gz"
    manifest = json.loads((tmp_path / "dist" / f"{name}.json").read_text())
    public = serialization.load_pem_private_key(key.read_bytes(), None).public_key()
    public.verify(base64.b64decode(manifest["sig"]), (tmp_path / "dist" / name).read_bytes())
    assert "hud__releases" in built.stdout


def test_shellcheck():
    tool = shutil.which("shellcheck") or str(Path(sys.executable).with_name("shellcheck"))
    if not Path(tool).exists():
        pytest.skip("shellcheck is not installed")
    scripts = [*(ROOT / "deploy").glob("*.sh"), *(ROOT / "scripts").glob("*.sh"), ROOT / "setup.sh"]
    result = subprocess.run([tool, "-x", *map(str, scripts)], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout
