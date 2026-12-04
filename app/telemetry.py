"""Machine readings in the shape of the contract's snapshot (C6 sys + vars)."""
from datetime import datetime, timezone
import ipaddress
import json
import socket
from time import monotonic, time

import psutil

VIRTUAL = ("docker", "br-", "veth", "virbr", "lo")
SKIP_FS = {"squashfs", "overlay", "tmpfs", "devtmpfs", "iso9660"}
SKIP_MOUNTS = ("/snap", "/boot", "/run", "/var/lib/docker")
MAX_DISKS, MAX_IFACES, MAX_BYTES = 8, 6, 2048


def cpu_temperature() -> float | None:
    read_sensors = getattr(psutil, "sensors_temperatures", None)
    if read_sensors is None:
        return None
    try:
        sensors = read_sensors()
    except OSError:
        return None

    for reading in sensors.get("coretemp", ()):
        if "package" in reading.label.lower():
            return reading.current
    for sensor in ("coretemp", "cpu_thermal", "x86_pkg_temp"):
        readings = sensors.get(sensor, ())
        if readings:
            return max(reading.current for reading in readings)
    return None


def network_addresses() -> tuple[str | None, str | None, str | None]:
    """(LAN address, Tailscale address, LAN interface name)."""
    interfaces = psutil.net_if_addrs()
    stats = psutil.net_if_stats()
    tailscale = None
    candidates = []
    for name, addresses in interfaces.items():
        if name == "tailscale0":
            tailscale = next((addr.address for addr in addresses if addr.family == socket.AF_INET), None)
            continue
        if name not in stats or not stats[name].isup:
            continue
        for addr in addresses:
            if addr.family != socket.AF_INET:
                continue
            address = ipaddress.IPv4Address(addr.address)
            if not (address.is_loopback or address.is_link_local or address.is_unspecified):
                virtual = name.startswith(("docker", "br-", "veth", "tun", "wg", "virbr"))
                candidates.append((virtual, name, addr.address))

    if not candidates:
        return None, tailscale, None
    primary = None
    try:
        # A UDP connect selects an interface via the routing table without sending traffic.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
            route.connect(("1.1.1.1", 53))
            primary = route.getsockname()[0]
    except OSError:
        pass
    choices = sorted(candidates)
    chosen = next((c for c in choices if c[2] == primary and not c[0]), choices[0])
    return chosen[2], tailscale, chosen[1]


def cpu_mhz() -> int | None:
    """Current clock, or None where the machine does not report it."""
    try:
        freq = psutil.cpu_freq()
    except (OSError, NotImplementedError):
        return None
    return round(freq.current) if freq and freq.current else None


def disks() -> dict:
    mounts = ["/"]
    try:
        for part in psutil.disk_partitions(all=False):
            if part.fstype not in SKIP_FS and not part.mountpoint.startswith(SKIP_MOUNTS) and part.mountpoint not in mounts:
                mounts.append(part.mountpoint)
    except OSError:
        pass
    result = {}
    for mount in mounts[:MAX_DISKS]:
        try:
            usage = psutil.disk_usage(mount)
        except OSError:
            continue
        if usage.total:
            result[mount] = [usage.used, usage.total]
    return result


class Collector:
    """Keeps the previous network counters so rates can be computed."""

    def __init__(self, clock=monotonic):
        self._clock = clock
        self._previous: tuple[float, dict] | None = None

    def _rates(self, primary: str | None) -> dict:
        """{iface: [up bytes/s, down bytes/s]}, the default-route interface first."""
        now = self._clock()
        counters = psutil.net_io_counters(pernic=True)
        before, self._previous = self._previous, (now, counters)
        names = [n for n in counters if not n.startswith(VIRTUAL)]
        names.sort(key=lambda n: (n != primary, n != "tailscale0", n))
        result = {}
        for name in names[:MAX_IFACES]:
            old = before[1].get(name) if before else None
            elapsed = now - before[0] if before else 0
            if old and elapsed > 0:
                result[name] = [max(0, round((counters[name].bytes_sent - old.bytes_sent) / elapsed)),
                                max(0, round((counters[name].bytes_recv - old.bytes_recv) / elapsed))]
            else:
                result[name] = [0, 0]
        return result

    def collect(self) -> dict:
        ram = psutil.virtual_memory()
        lan, tailscale, primary = network_addresses()
        return {
            "sys": {
                "cpu": psutil.cpu_percent(),
                "cores": psutil.cpu_count(logical=False) or psutil.cpu_count(),
                "freq": cpu_mhz(),
                "temp": cpu_temperature(),
                "ram": [ram.total - ram.available, ram.total],
                "disks": disks(),
                "net": self._rates(primary),
                "uptime_s": max(0, int(time() - psutil.boot_time())),
            },
            "vars": {"ip_lan": lan, "ip_tailscale": tailscale, "hostname": socket.gethostname()},
        }


def _used(design: dict, kind: str, prop: str) -> list[str]:
    return [w["props"][prop] for page in design["pages"] for w in page["widgets"] if w["type"] == kind]


def telemetry_payload(sys: dict, hermes: dict | None, weather: dict, design: dict, page: str, screen_on: bool) -> dict:
    """The compact reading sent to the hub while it is watching (C8, at most 2 KB)."""
    all_disks, all_nets = sys.get("disks") or {}, sys.get("net") or {}
    mounts = [m for m in dict.fromkeys(["/", *_used(design, "disk", "mount")]) if m in all_disks]
    names = [n for n in dict.fromkeys([*list(all_nets)[:1], *_used(design, "net", "iface")]) if n in all_nets]

    def build(mount_limit, name_limit, task_limit, place_limit):
        return {
            "cpu": round(sys.get("cpu") or 0, 1),
            "cores": sys.get("cores"),
            "freq": sys.get("freq"),
            "temp": None if sys.get("temp") is None else round(sys["temp"], 1),
            "ram": sys.get("ram"),
            "disks": {m: all_disks[m] for m in mounts[:mount_limit]},
            "net": {n: all_nets[n] for n in names[:name_limit]},
            "uptime_s": sys.get("uptime_s"),
            "hermes": None if hermes is None else {**hermes, "task": hermes.get("task", "")[:task_limit]},
            "weather": dict(list(weather.items())[:place_limit]),
            "page": page,
            "screen": "on" if screen_on else "off",
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }

    for limits in ((8, 6, 200, 4), (4, 3, 120, 4), (2, 2, 80, 2), (1, 1, 40, 0)):
        payload = build(*limits)
        if len(json.dumps(payload, ensure_ascii=False).encode()) <= MAX_BYTES:
            break
    return payload
