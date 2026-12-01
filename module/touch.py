"""One bounded, continuous joystick contact over the pinned scrcpy bridge."""

from numbers import Integral, Real
import socket
import struct
import sys
import time
from typing import TYPE_CHECKING

from . import scrcpy

if TYPE_CHECKING:
    from .device import PromiliaDevice


_PACKAGE = "com.manjuu.promilia"
_CENTER = (200, 533)
_SIZE = (1280, 720)
_RADIUS = 90
_POLL = 0.3
_IO_TIMEOUT = 0.3
_TOUCH = struct.Struct(">BBQiiHHHII")


class _SessionDevice:
    """Adapt PromiliaDevice to the local control session."""

    def __init__(self, device):
        self.serial = device.serial
        self._adb = device._adb

    def adb(self, *args, timeout=4):
        return self._adb(*args, timeout=timeout)


def _focused(device):
    if device.foreground_package() != _PACKAGE:
        raise RuntimeError(f"{_PACKAGE} is not focused on display 0")


def _touch(channel, action, point):
    channel.sendall(_TOUCH.pack(
        2, action, 0, *point, *_SIZE, 0 if action == 1 else 65535, 0, 0,
    ))


def _release(channel, point):
    deadline = time.monotonic() + _IO_TIMEOUT
    _touch(channel, 1, point)
    # Touch has no ACK. EOF after a write-half-close is the controller drain
    # barrier: the server processes the queued UP before seeing our EOF.
    channel.shutdown(socket.SHUT_WR)
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("scrcpy release drain timed out")
        channel.settimeout(min(_IO_TIMEOUT, remaining))
        if not channel.recv(4096):
            return


def hold_joystick(device: "PromiliaDevice", dx: int, dy: int, seconds: float) -> None:
    """Hold a nonzero pixel offset (radius <= 90) for 0 < seconds <= 5.

    A single pointer goes DOWN at (200, 533), MOVEs once, then stays down.
    Focus loss/uncertainty or any exception aborts the hold and attempts UP.
    Transport failure is reported, never retried as a new gesture.
    """
    if any(isinstance(v, bool) or not isinstance(v, Integral) for v in (dx, dy)):
        raise ValueError("joystick offsets must be integer pixels")
    dx, dy = int(dx), int(dy)
    if not 0 < dx * dx + dy * dy <= _RADIUS ** 2:
        raise ValueError(f"joystick offset must be nonzero and within {_RADIUS} pixels")
    if isinstance(seconds, bool) or not isinstance(seconds, Real) or not 0 < seconds <= 5:
        raise ValueError("joystick seconds must be greater than zero and at most 5")
    seconds = float(seconds)
    endpoint = (_CENTER[0] + dx, _CENTER[1] + dy)

    device.assert_target()
    _focused(device)
    with scrcpy.session(_SessionDevice(device)) as channel:
        channel.settimeout(_IO_TIMEOUT)
        _focused(device)  # Startup may outlive the first focus observation.
        point = _CENTER
        try:
            _touch(channel, 0, point)
            time.sleep(0.05)
            _focused(device)
            point = endpoint
            _touch(channel, 2, point)
            deadline = time.monotonic() + seconds
            while (remaining := deadline - time.monotonic()) > 0:
                time.sleep(min(_POLL, remaining))
                if time.monotonic() < deadline:
                    _focused(device)
        finally:
            error = sys.exception()
            try:
                _release(channel, point)
            except BaseException as release_error:
                if error is None:
                    raise
                error.add_note(f"joystick release failed: {release_error!r}")
    _focused(device)
