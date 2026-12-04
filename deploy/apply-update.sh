#!/usr/bin/env bash
# Root side of an update (started by hermes-hud-update.path). The agent only
# asks; nothing it wrote is trusted until the signature checks out here.
set -euo pipefail

# shellcheck source=deploy/lib.sh
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib.sh"

update="$BASE/data/update"
max_bytes=$((21 * 1024 * 1024))
version=""
sha=""
work="$(mktemp -d)"

report() { # <done|failed> [reason]
    # shellcheck disable=SC2016  # expanded by the inner sh
    printf '{"version": "%s", "status": "%s", "reason": "%s", "sha256": "%s"}\n' "$version" "$1" "${2:-}" "${sha:-}" |
        as_agent sh -c 'cat > "$1.tmp" && mv -f "$1.tmp" "$1"' _ "$update/result.json"
}

finish() {
    as_agent rm -f -- "$update/request.json" || true
    rm -rf -- "$work"
}

fail() {
    echo "Cập nhật thất bại: $1" >&2
    report failed "$1"
    exit 1
}

[[ -f "$update/request.json" ]] || { rm -rf -- "$work"; exit 0; }
trap finish EXIT

as_agent head -c 65536 -- "$update/request.json" >"$work/request.json" || fail bad_request
read -r wanted sha sig < <(python3 -I - "$work/request.json" <<'PY' || true
import json
import re
import sys

with open(sys.argv[1], encoding="utf-8") as file:
    request = json.load(file)
version, sha, sig = request["version"], request["sha256"], request["sig"]
assert re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version)
assert re.fullmatch(r"[0-9a-f]{64}", sha)
assert re.fullmatch(r"[A-Za-z0-9+/=]{1,200}", sig)
print(version, sha, sig)
PY
) || fail bad_request
[[ -n "${sig:-}" ]] || fail bad_request
version="$wanted"

if [[ "$(current_release)" == "releases/$version" ]]; then
    report "done"
    exit 0
fi

# The file name comes from the validated version, never from the request.
as_agent head -c "$max_bytes" -- "$update/staging/hermes-hud-$version.tar.gz" >"$work/package.tar.gz" || fail bad_request
printf '%s  %s\n' "$sha" "$work/package.tar.gz" | sha256sum -c --status || fail bad_hash
printf '%s' "$sig" | base64 -d >"$work/package.sig" || fail bad_signature
openssl pkeyutl -verify -pubin -inkey "$ETC/release.pub" -rawin \
    -in "$work/package.tar.gz" -sigfile "$work/package.sig" >/dev/null 2>&1 || fail bad_signature

python3 -I - "$work/package.tar.gz" "$work/unpacked" "hermes-hud-$version" <<'PY' || fail bad_archive
import posixpath
import sys
import tarfile

archive, target, top = sys.argv[1:4]


def inside(path):
    return path == top or path.startswith(top + "/")


with tarfile.open(archive, "r:gz") as tar:
    members = tar.getmembers()
    for member in members:
        name = member.name
        if name.startswith("/") or ".." in name.split("/") or not inside(posixpath.normpath(name)):
            raise SystemExit(f"unsafe path {name}")
        if member.issym():
            link = posixpath.normpath(posixpath.join(posixpath.dirname(name), member.linkname))
            if member.linkname.startswith("/") or not inside(link):
                raise SystemExit(f"unsafe link {name}")
        elif member.islnk():
            if not inside(posixpath.normpath(member.linkname)):
                raise SystemExit(f"unsafe link {name}")
        elif not (member.isfile() or member.isdir()):
            raise SystemExit(f"unsupported member {name}")
        member.mode &= 0o755
    tar.extractall(target, members=members)
PY

source_dir="$work/unpacked/hermes-hud-$version"
[[ -f "$source_dir/main.py" && -f "$source_dir/deploy/lib.sh" ]] || fail bad_archive

previous="$(current_release)"
target="$BASE/releases/$version"
rm -rf -- "$target"
mkdir -p "$BASE/releases"
cp -r -- "$source_dir" "$target"
chmod -R go+rX,go-w "$target"
if ! build_release "$target"; then
    rm -rf -- "$target"
    fail build_failed
fi

swap_current "releases/$version"
systemctl restart "$SERVICE" || true
if ! wait_healthy "$version"; then
    [[ -n "$previous" ]] && swap_current "$previous"
    systemctl restart "$SERVICE" || true
    rm -rf -- "$target"
    fail unhealthy
fi
report "done"
prune_releases
install_root_copies "$target"
