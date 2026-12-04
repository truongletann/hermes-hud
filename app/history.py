"""Recent samples for the history views (one every step_s seconds, newest last)."""
from collections import deque


class History:
    def __init__(self, max_s: int = 600, step_s: int = 2):
        self.size = max_s // step_s
        self._single = {key: deque(maxlen=self.size) for key in ("cpu", "temp", "ram")}
        self._net = {"net_up": {}, "net_down": {}}

    def push(self, sys: dict) -> None:
        ram = sys.get("ram") or [0, 0]
        values = {"cpu": sys.get("cpu"), "temp": sys.get("temp"), "ram": ram[0] * 100 / ram[1] if ram[1] else None}
        for key, value in values.items():
            if value is not None:
                self._single[key].append(round(value, 1))
        nets = sys.get("net") or {}
        for index, key in enumerate(("net_up", "net_down")):
            series = self._net[key]
            for name in [n for n in series if n not in nets]:
                del series[name]
            for name, rates in nets.items():
                series.setdefault(name, deque(maxlen=self.size)).append(rates[index])

    def view(self) -> dict:
        result = {key: list(values) for key, values in self._single.items()}
        for key, series in self._net.items():
            result[key] = {name: list(values) for name, values in series.items()}
        return result
