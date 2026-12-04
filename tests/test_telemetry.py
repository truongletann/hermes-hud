from collections import namedtuple
import json

from app import telemetry
from app.design.templates import load_template
from app.history import History

Counter = namedtuple("Counter", "bytes_sent bytes_recv")
Partition = namedtuple("Partition", "mountpoint fstype")
Usage = namedtuple("Usage", "used total")


def test_net_rates_between_two_readings(monkeypatch):
    readings = iter([{"enp1s0": Counter(1000, 5000), "lo": Counter(0, 0), "veth1": Counter(0, 0)},
                     {"enp1s0": Counter(3000, 9000), "lo": Counter(9, 9), "veth1": Counter(9, 9)}])
    monkeypatch.setattr(telemetry.psutil, "net_io_counters", lambda pernic: next(readings))
    times = iter([10.0, 12.0])
    collector = telemetry.Collector(clock=lambda: next(times))
    assert collector._rates("enp1s0") == {"enp1s0": [0, 0]}
    assert collector._rates("enp1s0") == {"enp1s0": [1000, 2000]}


def test_only_real_mounts(monkeypatch):
    monkeypatch.setattr(telemetry.psutil, "disk_partitions", lambda all: [
        Partition("/", "ext4"), Partition("/data", "ext4"), Partition("/snap/core", "squashfs"),
        Partition("/boot/efi", "vfat"), Partition("/mnt/ram", "tmpfs")])
    monkeypatch.setattr(telemetry.psutil, "disk_usage", lambda mount: Usage(1, 2))
    assert list(telemetry.disks()) == ["/", "/data"]


def test_collect_shape():
    reading = telemetry.Collector().collect()
    assert set(reading["sys"]) == {"cpu", "cores", "freq", "temp", "ram", "disks", "net", "uptime_s"}
    assert set(reading["vars"]) == {"ip_lan", "ip_tailscale", "hostname"}


def test_history_is_capped_and_drops_gone_interfaces():
    history = History()
    for n in range(400):
        history.push({"cpu": n, "temp": None, "ram": [1, 4], "net": {"a": [n, 2 * n], "b": [1, 1]}})
    history.push({"cpu": 1, "temp": 40, "ram": [1, 4], "net": {"a": [5, 6]}})
    view = history.view()
    assert len(view["cpu"]) == 300 and view["cpu"][-1] == 1 and view["ram"][-1] == 25
    assert view["temp"] == [40] and list(view["net_up"]) == ["a"] and view["net_down"]["a"][-1] == 6


def test_compact_telemetry_stays_under_two_kilobytes():
    sys = {"cpu": 99.987, "temp": 88.88, "ram": [15_999_999_999, 16_000_000_000],
           "disks": {f"/srv/a-very-long-mount-point-name-{n}" * 3: [10**12, 10**13] for n in range(8)},
           "net": {f"enp{n}s0f1np1-long-name": [10**9, 10**9] for n in range(6)}, "uptime_s": 10**7}
    sys["disks"]["/"] = [1, 2]
    hermes = {"state": "RUNNING", "task": "việc rất dài " * 200, "age_s": 3}
    weather = {f"{n}.00,{n}.00": {"temp_c": 19.4, "code": 51, "age_s": 100} for n in range(4)}
    design = load_template("tong-quan")
    payload = telemetry.telemetry_payload(sys, hermes, weather, design, "main", True)
    assert len(json.dumps(payload, ensure_ascii=False).encode()) <= 2048
    assert list(payload["disks"]) == ["/"] and len(payload["net"]) == 1
    assert payload["screen"] == "on" and payload["page"] == "main"
