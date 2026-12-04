import logging
import signal
from datetime import datetime, timezone
from threading import Event, Thread
from time import monotonic, time

import psutil
import uvicorn
from pydantic import ValidationError

from app.agent_config import LocalDesign, apply_config
from app.api import create_api
from app.config import Settings, load_settings
from app.design.fonts import font, font_path
from app.design.raster import AssetStore
from app.hub.client import HubClient
from app.hub.commands import EXIT_RESTART, Commands
from app.hub.sync import SyncLoop
from app.hub.updater import Updater
from app.history import History
from app.renderer import Renderer, local_now
from app.screen_manager import ScreenManager
from app.state import State
from app.store import Store
from app.telemetry import Collector, telemetry_payload
from app.weather import Weather

log = logging.getLogger("hermes_hud")


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def weather_places(design: dict, overrides: dict) -> list[dict]:
    return [overrides.get(f"{w['id']}.props.place", w["props"]["place"])
            for page in design["pages"] for w in page["widgets"] if w["type"] == "weather"]


def watch_weather(weather: Weather, state: State, renderer: Renderer, stop: Event) -> None:
    """Network calls stay off the render loop."""
    while not stop.is_set():
        snapshot = state.snapshot()
        try:
            weather.refresh(weather_places(renderer.design(snapshot), snapshot.overrides))
            state.update(weather=weather.view(), refresh=False)
        except Exception:
            log.exception("Weather refresh failed")
        stop.wait(30)


def run(settings: Settings) -> int:
    font("mono", 12)
    theme_path = settings.hermes_hud_home / settings.theme_path
    store = Store(settings.hermes_hud_home)
    state = State(settings.brightness, name=settings.device_name)
    renderer = Renderer(settings.orientation, settings.frame_size, settings.heartbeat_timeout,
                        AssetStore(store.assets_dir))
    local = LocalDesign(store, settings.orientation, theme_path)
    design, overrides = local.compose()
    apply_config(state, store.load_config()[1], design, settings.device_name, overrides)
    has_hermes = bool(store.read_json("flags.json", {}).get("has_hermes"))
    state.update(data=store.load_data()[1], has_hermes=has_hermes, refresh=False)
    collector, history, weather = Collector(), History(), Weather()
    client = HubClient(settings.hub_url)
    updater = Updater(store, client, state, clock=lambda: local_now(state.snapshot().timezone))
    commands = Commands(store, state, renderer, client, updater)
    shown = {"page": "", "on": True}

    def reading() -> dict:
        snapshot = state.snapshot()
        layout_input = renderer.snapshot(snapshot)
        return telemetry_payload(layout_input["sys"], layout_input["hermes"], snapshot.weather,
                                 renderer.design(snapshot), shown["page"], shown["on"])

    sync = SyncLoop(settings, store, state, reading, commands, client, updater, fallback_design=lambda: local.compose()[0])
    commands.on_reload = sync.reload_config
    server = uvicorn.Server(uvicorn.Config(
        create_api(settings, state, renderer, local, sync), host=settings.api_host, port=settings.api_port,
        timeout_graceful_shutdown=3, proxy_headers=False,
    ))
    api_thread = Thread(target=server.run, name="hermes-web", daemon=True)
    api_thread.start()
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
    stopping = Event()
    Thread(target=watch_weather, args=(weather, state, renderer, stopping), name="hud-weather", daemon=True).start()
    Thread(target=sync.run, args=(stopping,), name="hud-sync", daemon=True).start()
    psutil.cpu_percent()
    next_sample = 0.0
    frame = None
    try:
        while not stop:
            if not api_thread.is_alive():
                log.error("Web server stopped")
                return 1
            state.changed.clear()
            now = monotonic()
            if now >= next_sample:
                reading = collector.collect()
                history.push(reading["sys"])
                state.update(telemetry=reading, history=history.view(), refresh=False)
                next_sample = monotonic() + 2
            snapshot = state.snapshot()
            if snapshot.has_hermes and not has_hermes:
                has_hermes = True
                try:
                    store.write_json("flags.json", {"has_hermes": True})
                except OSError:
                    log.warning("Could not remember that Hermes is present", exc_info=True)
            try:
                installing = updater.installing()
                if installing != snapshot.status.get("updating"):
                    snapshot = state.update(status={**snapshot.status, "updating": installing}, refresh=False)
                frame = renderer.frame(snapshot)
                shown.update(page=frame.page, on=frame.power)
                state.report_health(last_render_at=timestamp())
            except Exception:
                log.exception("Render failed; keeping the last frame")
            pushed = frame is not None and screen.update(frame.image, frame.brightness, frame.power)
            if pushed:
                state.report_health(last_lcd_update_at=timestamp())
            state.report_health(
                status=("simulated" if settings.simulate else "ok" if screen.connected else "waiting_for_screen"),
                serial_port=screen.port, screen_error=screen.error,
            )
            if commands.restart_requested.is_set():
                log.info("Restart requested by the hub")
                return EXIT_RESTART
            if not stop:
                delay = min(1.0 - time() % 1.0, next_sample - monotonic())
                state.changed.wait(max(0, delay))
    finally:
        stopping.set()
        sync.wake.set()
        server.should_exit = True
        screen.close()
        api_thread.join(timeout=5)
    return 0


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        settings = load_settings()
    except ValidationError as exc:
        for error in exc.errors(include_input=False, include_url=False, include_context=False):
            location = ".".join(str(field) for field in error["loc"]).upper()
            log.error("Configuration %s: %s", location, error["msg"])
        return 2
    try:
        return run(settings)
    except OSError as exc:
        if not font_path("mono").is_file():
            log.error("Missing fonts in assets/fonts. Reinstall the package.")
            return 2
        log.error("Application I/O error: %s", exc, exc_info=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
