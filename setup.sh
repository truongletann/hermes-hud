#!/usr/bin/env bash
# Local development only: a .venv and a .env next to the checkout.
# Installing on a real machine: deploy/cai.sh (signed releases), see README.
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
cd -- "$root"

if [[ ! -x .venv/bin/python ]] || ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
    python3 -m venv .venv
fi
.venv/bin/python -m pip install -r requirements.txt -r requirements-dev.txt

if [[ ! -e .env ]]; then
    python3 - <<'PY'
from pathlib import Path
import os
import secrets

contents = Path(".env.example").read_text(encoding="utf-8")
contents = contents.replace("API_KEY=\n", f"API_KEY={secrets.token_urlsafe(32)}\n")
contents = contents.replace("WEB_PASSWORD=\n", f"WEB_PASSWORD={secrets.token_urlsafe(24)}\n")
with os.fdopen(os.open(".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
    file.write(contents)
PY
fi
echo "Setup complete. Set SIMULATE=true in .env to run without a screen: .venv/bin/python main.py"
