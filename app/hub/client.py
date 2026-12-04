"""The hub's HTTP API (contract C7, C8, C10). Network errors raise RequestException."""
import requests

from app.version import __version__

TIMEOUT = 15
MAX_ASSET = 2 * 1024 * 1024
MAX_PACKAGE = 20 * 1024 * 1024


class HubClient:
    def __init__(self, base_url: str, session: requests.Session | None = None):
        self.base = base_url.rstrip("/")
        self.session = session or requests.Session()
        self.session.headers["User-Agent"] = f"hermes-hud/{__version__}"

    def _json(self, method: str, path: str, *, token: str | None = None, **kwargs) -> tuple[int, dict]:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        response = self.session.request(method, self.base + path, headers=headers, timeout=TIMEOUT,
                                        allow_redirects=False, **kwargs)
        try:
            body = response.json()
        except ValueError:
            body = {}
        return response.status_code, body if isinstance(body, dict) else {}

    def pair(self, nonce: str, orientation: str) -> tuple[int, dict]:
        return self._json("POST", "/api/agent/pair",
                          json={"nonce": nonce, "hud_version": __version__, "orientation": orientation})

    def poll(self, nonce: str) -> tuple[int, dict]:
        return self._json("POST", "/api/agent/pair/poll", json={"nonce": nonce})

    def sync(self, token: str, body: dict) -> tuple[int, dict]:
        return self._json("POST", "/api/agent/sync", token=token, json=body)

    def latest_release(self) -> tuple[int, dict]:
        return self._json("GET", "/api/release/latest")

    def download(self, path: str, limit: int, token: str | None = None) -> bytes:
        """A file from the hub, refusing anything larger than `limit` bytes."""
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        with self.session.get(self.base + path, headers=headers, timeout=TIMEOUT, stream=True,
                              allow_redirects=False) as response:
            if response.status_code != 200:
                raise requests.HTTPError(f"HTTP {response.status_code} for {path}")
            content = bytearray()
            for chunk in response.iter_content(65536):
                content.extend(chunk)
                if len(content) > limit:
                    raise requests.HTTPError(f"{path} is larger than {limit} bytes")
        return bytes(content)

    def asset(self, token: str, sha: str) -> bytes:
        return self.download(f"/api/agent/asset/{sha}", MAX_ASSET, token)

    def post_shot(self, token: str, command_id: str, png: bytes) -> int:
        response = self.session.post(
            self.base + "/api/agent/shot", data=png, timeout=TIMEOUT, allow_redirects=False,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "image/png", "X-Command-Id": command_id})
        return response.status_code
