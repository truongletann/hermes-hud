"""Images a configuration needs, downloaded once and checked against their hash."""
import hashlib

from app.design.model import ASSET


class BadAsset(ValueError):
    pass


def wanted_assets(design: dict | None, overrides: dict) -> list[str]:
    found = []
    if design:
        background = design["theme"]["background"]
        if background["kind"] == "image":
            found.append(background["asset"])
        found += [w["props"]["asset"] for page in design["pages"] for w in page["widgets"] if w["type"] == "image"]
    found += [value for key, value in overrides.items() if key.endswith(".props.asset")]
    return list(dict.fromkeys(sha for sha in found if isinstance(sha, str) and ASSET.fullmatch(sha)))


def fetch_asset(client, token: str, sha: str) -> bytes:
    content = client.asset(token, sha)
    if hashlib.sha256(content).hexdigest() != sha:
        raise BadAsset(f"Asset {sha} does not match its hash")
    return content
