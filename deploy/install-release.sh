#!/usr/bin/env bash
# First install (or reinstall) of an already verified package. Called by cai.sh.
# Usage: install-release.sh <unpacked package dir> <version>
set -euo pipefail

source_dir="$(cd -- "$1" && pwd -P)"
version="$2"
# shellcheck source=deploy/lib.sh
source "$source_dir/deploy/lib.sh"
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Phiên bản không hợp lệ: $version" >&2; exit 2; }

legacy_unit="$UNITS/turzx-custom.service"
legacy_home=""
if [[ -f "$legacy_unit" ]]; then
    legacy_home="$(sed -n 's/^WorkingDirectory=//p' "$legacy_unit" | head -n 1)"
    legacy_home="${legacy_home//%%/%}"
fi

mkdir -p "$BASE" "$ETC"

# Old layout in place: keep the code as a release to fall back on.
if [[ -f "$BASE/main.py" && ! -d "$BASE/releases" ]]; then
    mkdir -p "$BASE/releases/legacy"
    for item in "$BASE"/* "$BASE"/.[!.]*; do
        [[ -e "$item" ]] || continue
        case "${item##*/}" in
            releases | data | .env) continue ;;
        esac
        mv -- "$item" "$BASE/releases/legacy/"
    done
    ln -s ../../.env "$BASE/releases/legacy/.env"
    ln -s ../../data "$BASE/releases/legacy/data"
    swap_current releases/legacy
fi

mkdir -p "$BASE/releases" "$BASE/data"

# Old install somewhere else (cloned by hand): bring its settings along.
if [[ -n "$legacy_home" && "$PREFIX$legacy_home" != "$BASE" && -d "$PREFIX$legacy_home" ]]; then
    if [[ ! -e "$BASE/.env" && -f "$PREFIX$legacy_home/.env" ]]; then
        install -m 0640 "$PREFIX$legacy_home/.env" "$BASE/.env"
    fi
    if [[ ! -e "$BASE/data/theme.json" && -f "$PREFIX$legacy_home/data/theme.json" ]]; then
        install -m 0600 "$PREFIX$legacy_home/data/theme.json" "$BASE/data/theme.json"
    fi
fi

target="$BASE/releases/$version"
if [[ "$(current_release)" != "releases/$version" ]]; then
    rm -rf -- "$target"
    cp -r -- "$source_dir" "$target"
    chmod -R go+rX,go-w "$target"
    build_release "$target"
fi

if [[ ! -e "$BASE/.env" ]]; then
    (
        umask 077
        python3 -I - "$target/.env.example" "$BASE/.env" <<'PY'
import secrets
import sys
from pathlib import Path

text = Path(sys.argv[1]).read_text(encoding="utf-8")
text = text.replace("API_KEY=\n", f"API_KEY={secrets.token_urlsafe(32)}\n")
text = text.replace("WEB_PASSWORD=\n", f"WEB_PASSWORD={secrets.token_urlsafe(24)}\n")
Path(sys.argv[2]).write_text(text, encoding="utf-8")
PY
    )
fi
chmod 0640 "$BASE/.env"
if [[ -z "$PREFIX" ]]; then
    chown -R root:root "$BASE/releases"
    chown root:hermes-hud "$BASE/.env"
    chown -R hermes-hud:hermes-hud "$BASE/data"
fi
chmod 0700 "$BASE/data"

# Only now that the new build exists: two services cannot share the screen.
if [[ -f "$legacy_unit" ]]; then
    systemctl disable --now turzx-custom.service || true
    rm -f -- "$legacy_unit"
fi

previous="$(current_release)"
swap_current "releases/$version"
install_root_copies "$target"
mkdir -p "$UNITS"
install -m 0644 "$target/deploy/$SERVICE" "$target/deploy/hermes-hud-update.path" \
    "$target/deploy/hermes-hud-update.service" "$UNITS/"
systemctl daemon-reload
systemctl enable "$SERVICE" hermes-hud-update.path
systemctl restart "$SERVICE"
systemctl start hermes-hud-update.path

if ! wait_healthy "$version"; then
    echo "Dịch vụ không lên với bản $version." >&2
    if [[ -n "$previous" && "$previous" != "releases/$version" ]]; then
        swap_current "$previous"
        systemctl restart "$SERVICE"
        echo "Đã quay về $previous." >&2
    fi
    exit 1
fi
prune_releases
echo "Đã cài Hermes HUD $version."
