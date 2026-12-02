import logging
import os
from pathlib import Path
from threading import Lock
from time import monotonic

from PIL import Image, ImageChops
import serial
from serial.tools.list_ports import comports

from app.config import Settings
from driver.lcd_comm import Orientation
from driver.lcd_comm_rev_a import LcdCommRevA
from driver.lcd_comm_rev_b import LcdCommRevB
from driver.lcd_comm_rev_c import LcdCommRevC

log = logging.getLogger(__name__)


class ManagedSerial:
    """Keep reconnects between frames and propagate all I/O failures."""

    def openSerial(self):
        self.lcd_serial = serial.Serial(
            self.com_port, 115200, timeout=0.5, write_timeout=1.0, rtscts=True,
            exclusive=True if os.name == "posix" else None,
        )

    def WriteLine(self, line: bytes):
        self.serial_write(line)

    def ReadData(self, readSize: int):
        return self.serial_read(readSize)


class RevisionA(ManagedSerial, LcdCommRevA):
    pass


class RevisionB(ManagedSerial, LcdCommRevB):
    pass


class RevisionC(ManagedSerial, LcdCommRevC):
    pass


DRIVERS = {"A": RevisionA, "B": RevisionB, "C": RevisionC}
IO_ERRORS = (OSError, AssertionError, IndexError)


def identity(stat) -> tuple[int, int, int]:
    return stat.st_dev, stat.st_ino, stat.st_rdev


def changed_regions(previous: Image.Image, current: Image.Image) -> list[tuple[int, int, int, int]]:
    difference = ImageChops.difference(previous, current)
    width, height = current.size
    step = (height + 5) // 6
    regions = []
    for top in range(0, height, step):
        box = difference.crop((0, top, width, min(top + step, height))).getbbox()
        if box:
            left, y0, right, y1 = box
            regions.append((left, y0 + top, right, y1 + top))
    return regions


class ScreenManager:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._driver_type = DRIVERS[settings.screen_revision]
        self._lock = Lock()
        self._driver = None
        self._device_identity = None
        self._last_frame = None
        self._applied_controls = None
        self._retry_at = 0.0
        self.port: str | None = None
        self.error: str | None = None

    @property
    def connected(self) -> bool:
        return self._driver is not None

    def _detect(self) -> str | None:
        if self.settings.serial_port.upper() != "AUTO":
            return self.settings.serial_port
        if self.settings.screen_revision == "C":
            # Sleeping C devices can re-enumerate. Try one short wake per retry.
            ports = comports()
            awake = self._driver_type._get_awake_com_port(ports)
            if awake:
                return awake
            for port in ports:
                if port.serial_number in {"USB7INCH", "CT21INCH", "CT88INCH"} or (port.vid, port.pid) == (0x1A86, 0xCA21):
                    with serial.Serial(port.device, 115200, timeout=0.5, rtscts=True):
                        pass
                    return None
        else:
            known = self._driver_type.auto_detect_com_port()
            if known:
                return known
        candidates = sorted(device for pattern in ("ttyACM*", "ttyUSB*") for device in Path("/dev").glob(pattern))
        if len(candidates) > 1:
            raise OSError("Multiple USB serial devices found. Set SERIAL_PORT in .env")
        return str(candidates[0]) if candidates else None

    def _connect(self) -> None:
        self.port = self._detect()
        if self.port is None:
            raise OSError("Waiting for a USB serial screen")
        self._driver = self._driver_type(com_port=self.port, display_width=self.settings.native_size[0],
                                         display_height=self.settings.native_size[1])
        if os.name == "posix":
            self._device_identity = identity(os.fstat(self._driver.lcd_serial.fileno()))
        self._driver.InitializeComm()
        self._driver.SetOrientation(Orientation[self.settings.orientation])
        if (self._driver.get_width(), self._driver.get_height()) != self.settings.frame_size:
            raise OSError("Detected screen resolution differs from the configured 3.5-inch profile")
        self.error = None
        log.info("Connected revision %s on %s", self.settings.screen_revision, self.port)

    def _disconnect(self) -> None:
        if self._driver is not None:
            try:
                self._driver.closeSerial()
            except OSError:
                log.debug("Serial close failed", exc_info=True)
        self._driver = None
        self._device_identity = None
        self._last_frame = None
        self._applied_controls = None

    def _control(self, brightness: int, power: bool) -> None:
        old_brightness, old_power = self._applied_controls or (None, None)
        if not power:
            if old_power is not False:
                if self.settings.screen_revision == "C":
                    # Keep revision C on USB while its backlight is out.
                    self._driver.SetBrightness(0)
                else:
                    self._driver.ScreenOff()
                self._last_frame = None
        else:
            if old_power is not True:
                self._driver.ScreenOn()
            if old_power is not True or brightness != old_brightness:
                self._driver.SetBrightness(brightness)
        self._applied_controls = brightness, power

    def _push(self, frame: Image.Image) -> bool:
        if self._last_frame is None:
            self._driver.DisplayPILImage(frame)
        else:
            regions = changed_regions(self._last_frame, frame)
            if not regions:
                return False
            # C requests a serial reply after every bitmap, so combine its changes.
            if self.settings.screen_revision == "C" and len(regions) > 1:
                regions = [(min(box[0] for box in regions), min(box[1] for box in regions),
                            max(box[2] for box in regions), max(box[3] for box in regions))]
            area = sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in regions)
            if area >= frame.width * frame.height * 0.60:
                self._driver.DisplayPILImage(frame)
            else:
                for box in regions:
                    self._driver.DisplayPILImage(frame.crop(box), x=box[0], y=box[1])
        self._last_frame = frame.copy()
        return True

    def update(self, frame: Image.Image, brightness: int, power: bool) -> bool:
        if self.settings.simulate:
            return False
        with self._lock:
            try:
                if self._driver is None:
                    if monotonic() < self._retry_at:
                        return False
                    self._connect()
                elif self._device_identity is not None and identity(os.stat(self.port)) != self._device_identity:
                    raise OSError("USB serial port changed")
                self._control(brightness, power)
                return self._push(frame) if power else False
            except IO_ERRORS as exc:
                error = str(exc) or "The screen did not complete the serial operation"
                if self.error != error:
                    log.warning("LCD %s: %s", self.port or "AUTO", error)
                self.error = error
                self._disconnect()
                self._retry_at = monotonic() + 3.0
                return False

    def close(self) -> None:
        with self._lock:
            try:
                if self._driver is not None:
                    # Blank off-screen content as well, so a later wake starts clean.
                    try:
                        self._driver.DisplayPILImage(Image.new("RGB", self.settings.frame_size))
                    finally:
                        self._driver.ScreenOff()
            except IO_ERRORS:
                log.warning("LCD was unavailable during shutdown", exc_info=True)
            finally:
                self._disconnect()
