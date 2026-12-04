#!/usr/bin/env bash
# Shared by install-release.sh and apply-update.sh (both run as root).
# HUD_PREFIX relocates every system path; it is only used by the tests.
# shellcheck disable=SC2034  # variables are used by the scripts that source this

PREFIX="${HUD_PREFIX:-}"
BASE="$PREFIX/opt/hermes-hud"
ETC="$PREFIX/etc/hermes-hud"
LIBDIR="$PREFIX/usr/local/lib/hermes-hud"
UNITS="$PREFIX/etc/systemd/system"
HEALTH_SECONDS="${HUD_HEALTH_SECONDS:-60}"
SERVICE=hermes-hud.service

# Anything under data/ belongs to the agent: touch it as that user, so a
# planted symlink can never make root read or write somewhere else.
as_agent() {
    if (( EUID == 0 )) && [[ -z "$PREFIX" ]]; then
        runuser -u hermes-hud -- "$@"
    else
        "$@"
    fi
}

build_release() { # <release dir>
    python3 -m venv "$1/.venv" && "$1/.venv/bin/python" -m pip install -q -r "$1/requirements.txt"
}

current_release() {
    if [[ -L "$BASE/current" ]]; then readlink "$BASE/current"; fi
}

swap_current() { # <target, e.g. releases/2.0.1>
    ln -sfn "$1" "$BASE/current.new" && mv -T "$BASE/current.new" "$BASE/current"
}

env_value() { # <name> <default>
    local line
    line="$(grep -E "^$1=" "$BASE/.env" 2>/dev/null | tail -n 1 || true)"
    line="${line#*=}"
    line="${line%$'\r'}"
    printf '%s' "${line:-$2}"
}

wait_healthy() { # <version>
    local host port key deadline
    host="$(env_value API_HOST 127.0.0.1)"
    [[ "$host" == "0.0.0.0" ]] && host=127.0.0.1
    port="$(env_value API_PORT 8765)"
    key="$(env_value API_KEY "")"
    deadline=$((SECONDS + HEALTH_SECONDS))
    while (( SECONDS <= deadline )); do
        # The key goes through stdin so it never shows up in the process list.
        if printf 'X-API-Key: %s\n' "$key" | curl -sf --max-time 3 -H @- "http://$host:$port/health" 2>/dev/null \
            | grep -q "\"version\": *\"$1\""; then
            return 0
        fi
        sleep 1
    done
    return 1
}

prune_releases() { # keep the three newest, always including the current one
    local current kept=1 name
    current="$(current_release)"
    while IFS= read -r name; do
        [[ "releases/$name" == "$current" ]] && continue
        kept=$((kept + 1))
        (( kept > 3 )) && rm -rf -- "${BASE:?}/releases/$name"
    done < <(ls -1t "$BASE/releases")
    return 0
}

install_root_copies() { # <release dir>
    local file
    mkdir -p "$LIBDIR"
    for file in apply-update.sh lib.sh; do
        install -m 0755 "$1/deploy/$file" "$LIBDIR/.$file.new"
        mv -f "$LIBDIR/.$file.new" "$LIBDIR/$file"
    done
}
