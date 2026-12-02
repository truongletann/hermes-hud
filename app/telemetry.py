from dataclasses import dataclass
import ipaddress
import socket

import psutil


@dataclass(frozen=True)
class Telemetry:
    cpu: float = 0.0
    temperature: float | None = None
    ram_used: int = 0
    ram_total: int = 0
    ram_percent: float = 0.0
    disk_used: int = 0
    disk_total: int = 0
    disk_percent: float = 0.0
    lan_ip: str | None = None
    tailscale_ip: str | None = None
    has_tailscale: bool = False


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


def network_addresses() -> tuple[str | None, str | None, bool]:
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

    primary = None
    if candidates:
        try:
            # A UDP connect selects an interface via the routing table without sending traffic.
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
                route.connect(("1.1.1.1", 53))
                primary = route.getsockname()[0]
        except OSError:
            pass
        choices = sorted(candidates)
        if primary not in {choice[2] for choice in choices if not choice[0]}:
            primary = choices[0][2]
    return primary, tailscale, "tailscale0" in interfaces


def collect() -> Telemetry:
    ram = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    lan, tailscale, has_tailscale = network_addresses()
    return Telemetry(
        cpu=psutil.cpu_percent(),
        temperature=cpu_temperature(),
        ram_used=ram.total - ram.available,
        ram_total=ram.total,
        ram_percent=ram.percent,
        disk_used=disk.used,
        disk_total=disk.total,
        disk_percent=disk.percent,
        lan_ip=lan,
        tailscale_ip=tailscale,
        has_tailscale=has_tailscale,
    )
