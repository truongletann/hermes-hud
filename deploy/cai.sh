#!/usr/bin/env bash
# Cài hoặc nâng cấp Hermes HUD:  curl -fsSL https://hud.core47.xyz/cai.sh | sudo bash
# Chỉ cài gói phát hành đã ký bằng khoá nhúng dưới đây.
set -euo pipefail

public_key() {
    cat <<'KEY'
-----BEGIN PUBLIC KEY-----
MCowBQYDK2VwAyEAue72DT7ro40H4E/ndgximUDYRT0igQ3x2538RDvgQNc=
-----END PUBLIC KEY-----
KEY
}

main() {
    local prefix="${HUD_PREFIX:-}" hub="${HUD_HUB:-https://hud.core47.xyz}" work version sha sig url
    if [[ -z "$prefix" ]] && (( EUID != 0 )); then
        echo "Chạy bằng quyền root: curl -fsSL $hub/cai.sh | sudo bash" >&2
        exit 1
    fi

    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq </dev/null
    apt-get install -y -qq python3 python3-venv openssl curl ca-certificates </dev/null >/dev/null

    if ! id hermes-hud >/dev/null 2>&1; then
        useradd --system --user-group --home-dir /opt/hermes-hud --shell /usr/sbin/nologin hermes-hud
    fi
    usermod -aG dialout hermes-hud

    work="$(mktemp -d)"
    # shellcheck disable=SC2064
    trap "rm -rf -- '$work'" EXIT

    if [[ -n "$prefix" && -n "${HUD_PUBKEY_FILE:-}" ]]; then
        cp -- "$HUD_PUBKEY_FILE" "$work/release.pub"
    else
        public_key >"$work/release.pub"
    fi

    curl -fsSL --max-time 60 "$hub/api/release/latest" -o "$work/latest.json"
    read -r version sha sig url < <(python3 -I - "$work/latest.json" <<'PY'
import json
import re
import sys

with open(sys.argv[1], encoding="utf-8") as file:
    release = json.load(file)
version, sha, sig, url = (release[key] for key in ("version", "sha256", "sig", "url"))
assert re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version)
assert re.fullmatch(r"[0-9a-f]{64}", sha)
assert re.fullmatch(r"[A-Za-z0-9+/=]{1,200}", sig)
assert url == f"/releases/hermes-hud-{version}.tar.gz"
print(version, sha, sig, url)
PY
    )
    [[ -n "${url:-}" ]] || { echo "Hub trả về thông tin bản phát hành không hợp lệ." >&2; exit 1; }

    curl -fsSL --max-time 600 "$hub$url" -o "$work/package.tar.gz"
    printf '%s  %s\n' "$sha" "$work/package.tar.gz" | sha256sum -c --status ||
        { echo "Gói tải về sai mã băm." >&2; exit 1; }
    printf '%s' "$sig" | base64 -d >"$work/package.sig"
    openssl pkeyutl -verify -pubin -inkey "$work/release.pub" -rawin \
        -in "$work/package.tar.gz" -sigfile "$work/package.sig" >/dev/null 2>&1 ||
        { echo "Chữ ký gói không hợp lệ. Không cài." >&2; exit 1; }

    tar -xzf "$work/package.tar.gz" -C "$work" --no-same-owner
    mkdir -p "$prefix/etc/hermes-hud"
    install -m 0644 "$work/release.pub" "$prefix/etc/hermes-hud/release.pub"
    bash "$work/hermes-hud-$version/deploy/install-release.sh" "$work/hermes-hud-$version" "$version" </dev/null
    echo "Mở http://<IP-máy-này>:8765/settings; mật khẩu là WEB_PASSWORD trong /opt/hermes-hud/.env"
}

# Everything runs from a function so a half-downloaded script does nothing.
main "$@"
