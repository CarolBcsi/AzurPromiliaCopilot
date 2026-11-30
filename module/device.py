"""ADB device for Promilia's native-landscape script720 profile."""
import io
from numbers import Integral
import re
import struct
import subprocess

import cv2
import numpy as np
from PIL import Image

from alasio.device.base import DeviceBase
from alasio.device.config import DeviceConfig


_SIZE = (1280, 720)
_JOYSTICK_CENTER = (200, 533)
_JOYSTICK_RADIUS = 80
_PACKAGE = "com.manjuu.promilia"
_COMPONENT = f"{_PACKAGE}/com.unity3d.player.UnityPlayerActivity"
_HEADER = struct.Struct("<IIII")  # Android 13: width, height, format, dataspace


class _UnsupportedRaw(RuntimeError):
    pass


def _raw_rgb(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise _UnsupportedRaw("screencap returned PNG instead of raw pixels")
    if len(data) < _HEADER.size:
        raise ValueError("incomplete raw screencap header")
    width, height, fmt, _dataspace = _HEADER.unpack_from(data)
    if (width, height) != _SIZE:
        raise ValueError(f"expected a 1280x720 screenshot, got {width}x{height}")
    if fmt != 1:  # HAL_PIXEL_FORMAT_RGBA_8888
        raise _UnsupportedRaw(f"unsupported raw screencap pixel format {fmt}")
    if len(data) != _HEADER.size + width * height * 4:
        raise ValueError("incorrect raw RGBA screencap length")
    rgba = np.frombuffer(data, dtype=np.uint8, offset=_HEADER.size).reshape(height, width, 4)
    return cv2.cvtColor(rgba, cv2.COLOR_RGBA2RGB)


def _png_rgb(data):
    with Image.open(io.BytesIO(data), formats=("PNG",)) as frame:
        if frame.size != _SIZE or frame.n_frames != 1:
            raise ValueError("expected one 1280x720 PNG screenshot")
        return np.array(frame.convert("RGB"))


def _focused_package(display: str) -> str | None:
    focus = re.findall(r"(?m)^[ \t]*mCurrentFocus=(.*)$", display)
    if len(focus) != 1:
        return None
    match = re.fullmatch(r"Window\{\S+ u\d+ ([A-Za-z0-9_.]+)/[^\s}]+\}", focus[0].strip())
    return match[1] if match else None


class PromiliaDevice(DeviceBase):
    """One explicit loopback transport. Auto mode prefers raw, then remembers PNG."""

    def __init__(self, serial: str, *, screenshot_mode: str = "auto"):
        port = isinstance(serial, str) and re.fullmatch(r"127\.0\.0\.1:([1-9][0-9]{0,4})", serial)
        if not port or int(port[1]) > 65535:
            raise ValueError("serial must be 127.0.0.1:PORT (1..65535)")
        if screenshot_mode not in ("auto", "raw", "png"):
            raise ValueError("screenshot_mode must be auto, raw, or png")
        config = DeviceConfig()
        # Standalone device: initialize local fields without broadcasting to an account.
        object.__setattr__(config, "Emulator_Serial", serial)
        object.__setattr__(config, "Emulator_ScreenshotMethod", "ADB")
        object.__setattr__(config, "Emulator_ControlMethod", "ADB")
        super().__init__(config)
        self._serial = serial
        self._screenshot_mode = screenshot_mode

    @property
    def serial(self) -> str:
        return self._serial

    def _adb(self, *args: str, timeout: int = 15) -> bytes:
        return subprocess.run(
            ["adb", "-s", self.serial, *args], stdin=subprocess.DEVNULL,
            capture_output=True, check=True, timeout=timeout,
        ).stdout

    def _default_display(self) -> str:
        report = self._adb("shell", "dumpsys", "window", "displays").decode("utf-8", "replace")
        parts = re.split(r"(?m)^[ \t]*Display: mDisplayId=(\d+)\b", report)
        default = [body for ident, body in zip(parts[1::2], parts[2::2]) if ident == "0"]
        return default[0] if len(default) == 1 else ""

    def foreground_package(self) -> str | None:
        """Read display 0's focused package, or None during an ambiguous transition."""
        return _focused_package(self._default_display())

    def game_running(self) -> bool:
        try:
            pids = self._adb("shell", "pidof", _PACKAGE).split()
        except subprocess.CalledProcessError as exc:
            # Toybox pidof exits 1 without diagnostics when nothing matches.
            if exc.returncode == 1 and not (exc.stdout or exc.stderr):
                return False
            raise
        if not all(re.fullmatch(rb"[1-9][0-9]*", pid) for pid in pids):
            raise RuntimeError("invalid PID in pidof response")
        return bool(pids)

    def launch_game(self) -> None:
        """Wait for Activity Manager to start Unity, not for the game UI to load."""
        self.on_idle()
        raw = self._adb("shell", "am", "start", "-W", "-n", _COMPONENT, timeout=30)
        report = raw.decode("utf-8", "replace").strip()
        lines = report.splitlines()
        if "Status: ok" not in lines or f"Activity: {_COMPONENT}" not in lines:
            raise RuntimeError(f"Promilia launch not confirmed: {report}")

    def stop_game(self) -> None:
        self.on_idle()
        self._adb("shell", "am", "force-stop", "--user", "current", _PACKAGE)

    def assert_target(self) -> None:
        body = self._default_display()
        if _focused_package(body) != _PACKAGE:
            raise RuntimeError(f"{_PACKAGE} is not focused on display 0")
        # cur is the rotated logical size. wm size alone reports the unrotated panel.
        sizes = re.findall(r"(?m)^[ \t]*init=\d+x\d+\b[^\n]*?\bcur=(\d+x\d+)\b", body)
        rotations = re.findall(r"(?m)^[ \t]*mRotation=(\S+)[ \t]+mDeferredRotationPauseCount=\d+\b", body)
        if sizes != ["1280x720"] or rotations not in (["0"], ["ROTATION_0"]):
            raise RuntimeError(f"expected display 0 at 1280x720, rotation 0; got {sizes}, {rotations}")

    def screenshot(self) -> np.ndarray:
        self.assert_target()
        if self._screenshot_mode == "png":
            image = _png_rgb(self._adb("exec-out", "screencap", "-p"))
        else:
            try:
                image = _raw_rgb(self._adb("exec-out", "screencap"))
            except (_UnsupportedRaw, subprocess.CalledProcessError):
                if self._screenshot_mode != "auto":
                    raise
                self.assert_target()
                image = _png_rgb(self._adb("exec-out", "screencap", "-p"))
                self._screenshot_mode = "png"
        self.set_image(image)
        return image

    def tap(self, x: int, y: int) -> None:
        for value, limit in zip((x, y), _SIZE):
            if isinstance(value, bool) or not isinstance(value, Integral) or not 0 <= value < limit:
                raise ValueError("tap needs integer coordinates inside the 1280x720 display")
        self.assert_target()
        self._adb("shell", "input", "-d", "0", "tap", str(int(x)), str(int(y)))

    def joystick_drag(self, dx: int, dy: int, duration_ms: int) -> None:
        """Swipe from neutral by a nonzero screen-space offset; release at the endpoint."""
        if any(isinstance(v, bool) or not isinstance(v, Integral) for v in (dx, dy, duration_ms)):
            raise ValueError("joystick offsets and duration must be integers")
        dx, dy, duration_ms = int(dx), int(dy), int(duration_ms)
        if not 0 < dx * dx + dy * dy <= _JOYSTICK_RADIUS ** 2:
            raise ValueError(f"joystick offset must be nonzero and within {_JOYSTICK_RADIUS} pixels")
        if not 100 <= duration_ms <= 1200:
            raise ValueError("joystick duration must be 100..1200 ms")
        x, y = _JOYSTICK_CENTER
        self.assert_target()
        self._adb("shell", "input", "-d", "0", "swipe",
                  str(x), str(y), str(x + dx), str(y + dy), str(duration_ms))

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 650) -> None:
        for value, limit in zip((x1, y1, x2, y2), (*_SIZE, *_SIZE)):
            if isinstance(value, bool) or not isinstance(value, Integral) or not 0 <= value < limit:
                raise ValueError("swipe coordinates must be inside 1280x720")
        if type(duration_ms) is not int or not 150 <= duration_ms <= 2000:
            raise ValueError("swipe duration must be 150..2000 ms")
        self.assert_target()
        self._adb("shell", "input", "-d", "0", "swipe",
                  *(str(int(v)) for v in (x1, y1, x2, y2, duration_ms)))
