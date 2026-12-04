from dataclasses import replace
from io import BytesIO
import logging
import secrets
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from starlette.staticfiles import StaticFiles

from app.agent_config import LocalDesign
from app.config import ROOT, Settings
from app.renderer import Renderer
from app.state import AgentUpdate, ScreenControl, Snapshot, State
from app.version import __version__

log = logging.getLogger(__name__)
WEB_ROOT = ROOT / "app" / "web"
Color = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]
Ident = Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{1,16}$")]
WIDGET_NAMES = {"cpu": "CPU", "ram": "RAM", "disk": "Ổ đĩa", "temp": "Nhiệt độ", "net": "Mạng", "hermes": "Hermes Agent",
                "clock": "Đồng hồ", "uptime": "Thời gian chạy", "weather": "Thời tiết", "image": "Ảnh", "text": "Chữ",
                "data": "Dữ liệu"}
TEXT_NAMES = {"title": "Tiêu đề", "ip": "Địa chỉ IP"}


class Palette(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Color
    muted: Color
    accent: Color
    warn: Color
    card: Color


class LocalSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field("", max_length=200)
    background: Color | None = None
    palette: Palette | None = None
    hidden: list[Ident] = Field(default_factory=list, max_length=24)


def screen_status(snapshot: Snapshot) -> dict:
    return {"brightness": snapshot.brightness, "power": snapshot.power}


def create_api(settings: Settings, state: State, renderer: Renderer, local: LocalDesign, sync) -> FastAPI:
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    api.mount("/settings/assets", StaticFiles(directory=WEB_ROOT / "assets"), name="settings-assets")
    basic = HTTPBasic(auto_error=False)
    expected_key = settings.api_key.get_secret_value().encode()
    expected_name = settings.web_username.encode()
    expected_password = settings.web_password.get_secret_value().encode()

    def api_auth(x_api_key: Annotated[str | None, Header()] = None) -> None:
        if not secrets.compare_digest((x_api_key or "").encode(), expected_key):
            raise HTTPException(401, "Invalid or missing API key")

    def web_auth(credentials: Annotated[HTTPBasicCredentials | None, Depends(basic)]) -> None:
        if credentials:
            matches_name = secrets.compare_digest(credentials.username.encode(), expected_name)
            matches_password = secrets.compare_digest(credentials.password.encode(), expected_password)
            if matches_name and matches_password:
                return
        raise HTTPException(401, "Login required", headers={"WWW-Authenticate": 'Basic realm="Hermes HUD"'})

    def settings_write(request: Request) -> None:
        if request.headers.get("x-settings-request") != "1":
            raise HTTPException(403, "Missing settings request header")

    @api.middleware("http")
    async def response_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' blob:; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        return response

    @api.get("/", include_in_schema=False)
    def root():
        return RedirectResponse("/settings")

    @api.get("/health", dependencies=[Depends(api_auth)])
    def health():
        return {**state.health(), "version": __version__}

    @api.post("/api/status", status_code=202, dependencies=[Depends(api_auth)])
    def update_status(payload: AgentUpdate):
        state.receive(payload)
        return {"accepted": True}

    @api.post("/api/screen/brightness", status_code=202, dependencies=[Depends(api_auth)])
    @api.put("/settings/screen", status_code=202, dependencies=[Depends(web_auth), Depends(settings_write)])
    def update_screen(payload: ScreenControl):
        return screen_status(state.update(**payload.model_dump(exclude_none=True)))

    @api.get("/settings", dependencies=[Depends(web_auth)])
    def settings_page():
        return FileResponse(WEB_ROOT / "settings.html")

    @api.get("/settings/screen", dependencies=[Depends(web_auth)])
    def get_screen():
        return screen_status(state.snapshot())

    def editor_view() -> dict:
        saved = local.settings()
        design, overrides = local.compose(saved)
        background = design["theme"]["background"]
        widgets = [{"id": w["id"], "name": TEXT_NAMES.get(w["id"]) or WIDGET_NAMES[w["type"]],
                    "hidden": w["id"] in saved.get("hidden", [])}
                   for page in design["pages"] for w in page["widgets"]]
        palette = {key: overrides.get(f"theme.palette.{key}", value)
                   for key, value in design["theme"]["palette"].items()}
        status = sync.status
        return {
            "paired": locked(), "hub_enabled": settings.hub_enabled, "hub_url": settings.hub_url,
            "pairing_code": status["pairing_code"], "version": __version__,
            "width": renderer.frame_size[0], "height": renderer.frame_size[1],
            "title": saved.get("title", ""), "palette": palette,
            "background": background.get("color", "#0B1016"), "widgets": widgets,
        }

    def locked() -> bool:
        return settings.hub_enabled and sync.paired

    def require_unpaired() -> None:
        if locked():
            raise HTTPException(409, "Paired with the hub; edit this screen there")

    @api.get("/settings/design", dependencies=[Depends(web_auth)])
    def get_design():
        return editor_view()

    @api.put("/settings/design", dependencies=[Depends(web_auth), Depends(settings_write), Depends(require_unpaired)])
    def update_design(payload: LocalSettings):
        try:
            local.save(payload.model_dump(exclude_none=True), state, settings.device_name)
        except OSError:
            log.exception("Could not save settings")
            raise HTTPException(500, "Could not save settings") from None
        return editor_view()

    @api.post("/settings/preview", dependencies=[Depends(web_auth), Depends(settings_write)])
    def preview(payload: LocalSettings | None = None):
        snapshot = state.snapshot()
        if payload is not None and not locked():
            design, overrides = local.compose(payload.model_dump(exclude_none=True))
            snapshot = replace(snapshot, design=design, overrides=overrides, schedule=None, screen_override=None)
        image = BytesIO()
        renderer.frame(snapshot).image.save(image, "PNG", compress_level=3)
        return Response(image.getvalue(), media_type="image/png")

    @api.post("/settings/pair", status_code=202,
              dependencies=[Depends(web_auth), Depends(settings_write), Depends(require_unpaired)])
    def pair():
        if not settings.hub_enabled:
            raise HTTPException(404, "The hub is turned off (HUB_ENABLED=false)")
        sync.restart_pairing()
        return {"accepted": True}

    return api
