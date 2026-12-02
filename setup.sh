#!/usr/bin/env bash
set -euo pipefail

skip_apt=false
install_service=false
for option in "$@"; do
    case "$option" in
        --skip-apt) skip_apt=true ;;
        --service) install_service=true ;;
        --help|-h) echo "Usage: bash setup.sh [--skip-apt] [--service]"; exit 0 ;;
        *) echo "Unknown argument: $option" >&2; exit 2 ;;
    esac
done

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
cd -- "$root"

as_root() {
    if (( EUID == 0 )); then
        "$@"
    else
        sudo "$@"
    fi
}

if "$install_service" && (( EUID == 0 )); then
    echo "Run bash setup.sh --service as the account that owns the project." >&2
    exit 2
fi

if ! "$skip_apt"; then
    as_root apt-get update
    as_root apt-get install -y ca-certificates python3 python3-venv
fi

python3 scripts/vendor_assets.py
if [[ ! -x .venv/bin/python ]] || ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
    python3 -m venv .venv
fi
.venv/bin/python -m pip install -r requirements.txt

if [[ ! -e .env ]]; then
    python3 - <<'PY'
from pathlib import Path
import os
import secrets

example = Path(".env.example").read_text(encoding="utf-8")
contents = example.replace("API_KEY=\n", f"API_KEY={secrets.token_urlsafe(32)}\n")
contents = contents.replace("WEB_PASSWORD=\n", f"WEB_PASSWORD={secrets.token_urlsafe(24)}\n")
with os.fdopen(os.open(".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
    file.write(contents)
PY
fi
chmod 600 .env

if "$install_service"; then
    systemd_unit="$(mktemp)"
    trap 'rm -f -- "$systemd_unit"' EXIT
    python3 - "$systemd_unit" <<'PY'
from pathlib import Path
import pwd
import os
import sys

root = str(Path.cwd())
user = pwd.getpwuid(os.getuid()).pw_name
if "\n" in root or "\r" in root:
    raise SystemExit("Project path cannot contain newlines")
working_directory = root.replace("%", "%%")
command_path = working_directory.replace("\\", "\\\\").replace('"', '\\"').replace("$", "$$")
unit = Path("turzx-custom.service").read_text(encoding="utf-8")
unit = unit.replace("WorkingDirectory=/opt/hermes-hud", f"WorkingDirectory={working_directory}")
unit = unit.replace('"/opt/hermes-hud/.venv/bin/python"', f'"{command_path}/.venv/bin/python"')
unit = unit.replace("User=hermes-hud", f"User={user}")
Path(sys.argv[1]).write_text(unit, encoding="utf-8")
PY
    as_root install -m 0644 "$systemd_unit" /etc/systemd/system/turzx-custom.service
    as_root systemctl daemon-reload
    as_root systemctl enable turzx-custom.service
    as_root systemctl restart turzx-custom.service
    echo "Service started. Check status with: systemctl status turzx-custom"
else
    echo "Setup complete. Review .env, then use .venv/bin/python main.py or bash setup.sh --service."
fi
echo "Read your editor password (WEB_PASSWORD) and Hermes webhook key (API_KEY) from .env."
