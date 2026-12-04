import requests

from app.weather import Weather


class Response:
    def __init__(self, temp):
        self.temp = temp

    def raise_for_status(self):
        pass

    def json(self):
        return {"current": {"temperature_2m": self.temp, "weather_code": 3}}


def test_caches_for_fifteen_minutes_and_survives_errors():
    now = [0.0]
    answers = [Response(19.5), requests.ConnectionError("down"), Response(21.0)]
    calls = []

    def fetch(url, params, timeout):
        calls.append(params)
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    weather = Weather(fetch=fetch, clock=lambda: now[0])
    assert weather.get(21.03, 105.85) == {"temp_c": 19.5, "code": 3, "age_s": 0}
    now[0] = 600
    assert weather.get(21.03, 105.85)["age_s"] == 600 and len(calls) == 1
    now[0] = 901
    assert weather.get(21.03, 105.85) == {"temp_c": 19.5, "code": 3, "age_s": 901}
    now[0] = 1100
    assert weather.get(21.03, 105.85) == {"temp_c": 21.0, "code": 3, "age_s": 0}
    assert calls[0]["latitude"] == "21.03"


def test_at_most_four_places_and_unused_ones_are_dropped():
    weather = Weather(fetch=lambda url, params, timeout: Response(1), clock=lambda: 0.0)
    weather.refresh([{"lat": n, "lon": 0} for n in range(6)])
    assert len(weather.view()) == 4
    weather.refresh([{"lat": 0, "lon": 0}])
    assert list(weather.view()) == ["0.00,0.00"]
