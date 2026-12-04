#!/usr/bin/env bash
# Build, sign and publish a release (run by hand in WSL).
# Usage: bash scripts/release.sh <version> [--urgent]
#   HUD_DRY_RUN=1  build and sign only, print the upload commands.
set -euo pipefail

version="${1:-}"
urgent=0
[[ "${2:-}" == "--urgent" ]] && urgent=1
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Usage: release.sh <x.y.z> [--urgent]" >&2; exit 2; }

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd -- "$root"
key="${HUD_RELEASE_KEY:-$HOME/.config/core47/hud-release.key}"
core47="${CORE47_DIR:-$root/../core47-v2}"
dry="${HUD_DRY_RUN:-}"

grep -qx "__version__ = \"$version\"" app/version.py ||
    { echo "app/version.py chưa ghi bản $version." >&2; exit 1; }
[[ -f "$key" ]] || { echo "Không thấy khoá ký $key (chạy scripts/release-keygen.sh)." >&2; exit 1; }
if [[ -z "$dry" ]]; then
    [[ -z "$(git status --porcelain)" ]] || { echo "Còn thay đổi chưa commit." >&2; exit 1; }
    [[ "$(openssl pkey -in "$key" -pubout)" == "$(cat app/hub/release_pub.pem)" ]] ||
        { echo "release_pub.pem không khớp khoá ký." >&2; exit 1; }
fi

out="${HUD_DIST:-$root/dist}"
mkdir -p "$out"
name="hermes-hud-$version.tar.gz"
git archive --format=tar.gz --prefix="hermes-hud-$version/" -o "$out/$name" HEAD
openssl pkeyutl -sign -rawin -inkey "$key" -in "$out/$name" -out "$out/$name.sig"
sha="$(sha256sum "$out/$name" | cut -d' ' -f1)"
sig="$(base64 -w0 "$out/$name.sig")"
printf '{"version": "%s", "sha256": "%s", "sig": "%s", "urgent": %s}\n' "$version" "$sha" "$sig" "$urgent" >"$out/$name.json"

sql="INSERT INTO hud__releases (version, sha256, sig, urgent, created_at) VALUES ('$version', '$sha', '$sig', $urgent, unixepoch() * 1000)"
put=(pnpm exec wrangler r2 object put "core47-hud/hud/releases/$name" --remote --file "$out/$name")
row=(pnpm exec wrangler d1 execute core47-apps --remote --command "$sql")
if [[ -n "$dry" ]]; then
    printf '%q ' "${put[@]}"
    printf '\n'
    printf '%q ' "${row[@]}"
    printf '\n'
    exit 0
fi
cd -- "$core47/apps/hud"
"${put[@]}"
"${row[@]}"
echo "Đã phát hành $version."
