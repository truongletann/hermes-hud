#!/usr/bin/env bash
# Create the release signing key once (WSL, the owner's machine).
set -euo pipefail

key="${HUD_RELEASE_KEY:-$HOME/.config/core47/hud-release.key}"
if [[ -e "$key" ]]; then
    echo "Khoá đã có tại $key, không ghi đè." >&2
    exit 1
fi
umask 077
mkdir -p "$(dirname -- "$key")"
openssl genpkey -algorithm ed25519 -out "$key"
echo "Khoá bí mật: $key (sao lưu vào trình quản lý mật khẩu)."
echo "Dán khoá công khai này vào deploy/cai.sh và app/hub/release_pub.pem rồi commit:"
openssl pkey -in "$key" -pubout
