import logging
import signal
from datetime import datetime, timezone
from threading import Thread
from time import monotonic, time

import psutil
import uvicorn
from pydantic import ValidationError

from app.api import create_api
from app.config import ROOT, Settings
from app.renderer import Dashboard, FONT_PATH, font
from app.screen_manager import ScreenManager
from app.state import State
from app.telemetry import collect

log = logging.getLogger("hermes_hud")


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run(settings: Settings) -> int:
    font(12)
    theme_path = ROOT / settings.theme_path
    state = State(theme_path, settings.brightness)
    dashboard = Dashboard(settings.orientation, settings.frame_size, settings.heartbeat_timeout)
    screen = ScreenManager(settings)
    stop = False

    def request_stop(_signal, _frame):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    state.report_health(
        status="simulated" if settings.simulate else "waiting_for_screen",
        serial_port=None, screen_revision=settings.screen_revision, orientation=settings.orientation,
        last_render_at=None, last_lcd_update_at=None, screen_error=None,
    )
    server = uvicorn.Server(uvicorn.Config(
        create_api(settings, state, dashboard), host=settings.api_host, port=settings.api_port,
        timeout_graceful_shutdown=3, proxy_headers=False,
    ))
    api_thread = Thread(target=server.run, name="hermes-web", daemon=True)
    api_thread.start()
    psutil.cpu_percent()
    next_sample = 0.0
    try:
        while not stop:
            if not api_thread.is_alive():
                log.error("Web server stopped")
                return 1
            state.changed.clear()
            now = monotonic()
            if now >= next_sample:
                state.update(telemetry=collect(), refresh=False)
                next_sample = monotonic() + 2
            snapshot = state.snapshot()
            frame = dashboard.render(snapshot)
            state.report_health(last_render_at=timestamp())
            pushed = screen.update(frame, snapshot.brightness, snapshot.power)
            if pushed:
                state.report_health(last_lcd_update_at=timestamp())
            state.report_health(
                status=("simulated" if settings.simulate else "ok" if screen.connected else "waiting_for_screen"),
                serial_port=screen.port, screen_error=screen.error,
            )
            if not stop:
                delay = min(1.0 - time() % 1.0, next_sample - monotonic())
                state.changed.wait(max(0, delay))
    finally:
        server.should_exit = True
        screen.close()
        api_thread.join(timeout=5)
    return 0


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        settings = Settings()
    except ValidationError as exc:
        for error in exc.errors(include_input=False, include_url=False, include_context=False):
            location = ".".join(str(field) for field in error["loc"]).upper()
            log.error("Configuration %s: %s", location, error["msg"])
        return 2
    try:
        return run(settings)
    except OSError as exc:
        if not FONT_PATH.is_file():
            log.error("Missing font. Run bash setup.sh to fetch the bundled assets.")
            return 2
        log.error("Application I/O error: %s", exc, exc_info=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
