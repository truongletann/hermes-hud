from dataclasses import replace
from io import BytesIO
import logging
import secrets
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from starlette.staticfiles import StaticFiles

from app.config import ROOT, Settings
from app.renderer import Dashboard
from app.state import AgentUpdate, ScreenControl, Snapshot, State, Theme

log = logging.getLogger(__name__)
WEB_ROOT = ROOT / "app" / "web"


def screen_status(snapshot: Snapshot) -> dict:
    return {"brightness": snapshot.brightness, "power": snapshot.power}


def create_api(settings: Settings, state: State, dashboard: Dashboard) -> FastAPI:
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
        return state.health()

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

    @api.get("/settings/theme", dependencies=[Depends(web_auth)])
    def theme():
        return {
            "theme": state.snapshot().theme,
            "defaults": Theme(),
            "width": dashboard.frame_size[0],
            "height": dashboard.frame_size[1],
        }

    @api.put("/settings/theme", dependencies=[Depends(web_auth), Depends(settings_write)])
    def update_theme(theme: Theme):
        try:
            state.save_theme(theme)
        except OSError:
            log.exception("Could not save theme")
            raise HTTPException(500, "Could not save theme") from None
        return theme

    @api.post("/settings/preview", dependencies=[Depends(web_auth), Depends(settings_write)])
    def preview(theme: Theme):
        frame = dashboard.render(replace(state.snapshot(), theme=theme))
        image = BytesIO()
        frame.save(image, "PNG", compress_level=3)
        return Response(image.getvalue(), media_type="image/png")

    return api
