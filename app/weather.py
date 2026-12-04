"""Current weather from Open-Meteo (no key), refreshed every 15 minutes."""
import logging
from threading import Lock
from time import monotonic

import requests

from app.design.widgets.media import place_key

log = logging.getLogger(__name__)
URL = "https://api.open-meteo.com/v1/forecast"
REFRESH_S = 900
RETRY_S = 120
MAX_PLACES = 4


class Weather:
    def __init__(self, fetch=requests.get, clock=monotonic):
        self._fetch, self._clock, self._lock = fetch, clock, Lock()
        self._readings: dict[str, tuple[float, float, int]] = {}  # key -> read at, temp, code
        self._due: dict[str, float] = {}

    def refresh(self, places: list[dict]) -> None:
        """Fetch the places that are due. Errors keep the last value."""
        unique = {place_key(place): place for place in places}
        wanted = dict(list(unique.items())[:MAX_PLACES])
        with self._lock:
            for store in (self._readings, self._due):
                for key in [k for k in store if k not in wanted]:
                    del store[key]
        for key, place in wanted.items():
            now = self._clock()
            if now < self._due.get(key, 0):
                continue
            try:
                response = self._fetch(URL, params={
                    "latitude": f"{place['lat']:.2f}", "longitude": f"{place['lon']:.2f}",
                    "current": "temperature_2m,weather_code"}, timeout=10)
                response.raise_for_status()
                current = response.json()["current"]
                reading = (now, float(current["temperature_2m"]), int(current["weather_code"]))
            except (requests.RequestException, ValueError, KeyError, TypeError):
                log.warning("Weather for %s is unavailable", key, exc_info=True)
                self._due[key] = now + RETRY_S
                continue
            with self._lock:
                self._readings[key] = reading
            self._due[key] = now + REFRESH_S

    def view(self) -> dict:
        now = self._clock()
        with self._lock:
            return {key: {"temp_c": temp, "code": code, "age_s": int(now - at)}
                    for key, (at, temp, code) in self._readings.items()}

    def get(self, lat: float, lon: float) -> dict | None:
        place = {"lat": lat, "lon": lon}
        self.refresh([place])
        return self.view().get(place_key(place))
