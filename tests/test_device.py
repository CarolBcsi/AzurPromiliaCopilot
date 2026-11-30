import io
import struct
import subprocess
from collections import deque

import numpy as np
import pytest
from PIL import Image

from alasio.base.cache import cached_on_screenshot
from alasio.device.base import DeviceBase
from module.device import PromiliaDevice


FIRST, SECOND = "127.0.0.1:15562", "127.0.0.1:5555"
PACKAGE = "com.manjuu.promilia"
ACTIVITY = f"{PACKAGE}/com.unity3d.player.UnityPlayerActivity"
START = ("shell", "am", "start", "-W", "-n", ACTIVITY)
PIDOF = ("shell", "pidof", PACKAGE)
CHECK = ("shell", "dumpsys", "window", "displays")
RAW = ("exec-out", "screencap")
PNG = (*RAW, "-p")
FOCUS = b"mCurrentFocus=Window{abc u0 com.manjuu.promilia/.Game}"
DISPLAY = b"""  Display: mDisplayId=0 (organized)
    init=1280x720 320dpi cur=1280x720 app=1280x624
    mCurrentFocus=Window{abc u0 com.manjuu.promilia/.Game}
    mOverrideConfig={ winConfig={ mRotation=undefined } }
    DisplayRotation
      mRotation=0 mDeferredRotationPauseCount=0
  Display: mDisplayId=2
    init=720x1280 320dpi cur=720x1280 app=720x1280
    mCurrentFocus=Window{def u0 other.pkg/.Activity}
    mRotation=1 mDeferredRotationPauseCount=0
"""


@pytest.fixture
def expect_adb(monkeypatch):
    """Match every subprocess in order; an unexpected adb never reaches a device."""
    pending = deque()

    def run(argv, *, stdin, capture_output, check, timeout):
        assert pending, f"unexpected command: {argv}"
        expected, response = pending.popleft()
        assert argv == expected
        assert stdin == subprocess.DEVNULL and capture_output and check and timeout > 0
        if argv[3:] == list(START):
            assert timeout == 30
        if isinstance(response, Exception):
            raise response
        return subprocess.CompletedProcess(argv, 0, stdout=response)

    def expect(serial, *exchanges):
        for args, data in exchanges:
            pending.append((["adb", "-s", serial, *args], data))

    monkeypatch.setattr(subprocess, "run", run)
    yield expect
    assert not pending, "missing expected adb command"


def raw(pixel=(1, 82, 203, 17)):
    return struct.pack("<4I", 1280, 720, 1, 1) + bytes(pixel) * (1280 * 720)


def png(size=(1280, 720)):
    stream = io.BytesIO()
    Image.new("RGBA", size, (55, 9, 222, 0)).save(stream, "PNG")
    return stream.getvalue()


@pytest.mark.parametrize("serial", [
    None, "", "auto", "127.0.0.1", "192.0.2.1:5555", "-d", "127.0.0.1:0",
    "127.0.0.1:65536", "127.0.0.1:5555\n", "127.0.0.1:1;id",
])
def test_reject_invalid_serial(serial, expect_adb):
    with pytest.raises(ValueError, match="serial"):
        PromiliaDevice(serial)


class Observer:
    def __init__(self, device):
        self.device = device

    @cached_on_screenshot
    def first_pixel(self):
        return tuple(self.device.image[0, 0])


def test_raw_image_and_alasio_caches_belong_to_one_device(expect_adb):
    a, b = PromiliaDevice(FIRST), PromiliaDevice(SECOND)
    assert isinstance(a, DeviceBase) and a.config is not b.config
    assert a.config.Emulator_Serial == a.serial == FIRST
    assert b.config.Emulator_Serial == b.serial == SECOND
    assert a.config.config is b.config.config is None
    expect_adb(FIRST, (CHECK, DISPLAY), (RAW, raw()))
    expect_adb(SECOND, (CHECK, DISPLAY), (RAW, raw((9, 8, 7, 6))))
    frame, other = a.screenshot(), b.screenshot()
    assert frame is a.image and a._image_time > 0
    assert frame.dtype == np.uint8 and frame.shape == (720, 1280, 3)
    assert frame.flags.c_contiguous
    watch_a, watch_b = Observer(a), Observer(b)
    assert watch_a.first_pixel == (1, 82, 203)
    assert watch_b.first_pixel == (9, 8, 7)
    expect_adb(FIRST, (CHECK, DISPLAY), (RAW, raw((4, 5, 6, 1))))
    a.screenshot()
    assert "first_pixel" not in vars(watch_a) and watch_a.first_pixel == (4, 5, 6)
    assert vars(watch_b)["first_pixel"] == (9, 8, 7) and b.image is other


@pytest.mark.parametrize("damage", [
    lambda data: data[:15], lambda data: data[:-1], lambda data: data + b"\0",
    lambda data: data[:12] + data[16:],  # legacy header, not Android 13
    lambda data: struct.pack("<II", 720, 1280) + data[8:],
])
def test_bad_raw_frame_does_not_replace_cached_image(expect_adb, damage):
    device = PromiliaDevice(FIRST)
    previous = np.zeros((1, 1, 3), dtype=np.uint8)
    device.set_image(previous)
    stamp, epoch = device._image_time, device._screenshot_epoch
    expect_adb(FIRST, (CHECK, DISPLAY), (RAW, damage(raw())))
    with pytest.raises(ValueError):
        device.screenshot()
    assert device.image is previous
    assert (device._image_time, device._screenshot_epoch) == (stamp, epoch)


@pytest.mark.parametrize("unsupported", [
    struct.pack("<4I", 1280, 720, 4, 1), subprocess.CalledProcessError(1, "screencap"),
])
def test_auto_remembers_png_only_for_this_instance(expect_adb, unsupported):
    device = PromiliaDevice(FIRST)
    encoded = png()
    expect_adb(FIRST, (CHECK, DISPLAY), (RAW, unsupported), (CHECK, DISPLAY), (PNG, encoded),
               (CHECK, DISPLAY), (PNG, encoded))
    for _ in range(2):
        image = device.screenshot()
        assert image is device.image and image.shape == (720, 1280, 3)
        assert tuple(image[0, 0]) == (55, 9, 222)
    expect_adb(SECOND, (CHECK, DISPLAY), (RAW, raw()))
    PromiliaDevice(SECOND).screenshot()


def test_explicit_modes(expect_adb):
    expect_adb(FIRST, (CHECK, DISPLAY), (PNG, png()))
    assert tuple(PromiliaDevice(FIRST, screenshot_mode="png").screenshot()[0, 0]) == (55, 9, 222)
    expect_adb(FIRST, (CHECK, DISPLAY), (PNG, png((720, 1280))))
    with pytest.raises(ValueError, match="1280x720"):
        PromiliaDevice(FIRST, screenshot_mode="png").screenshot()
    expect_adb(FIRST, (CHECK, DISPLAY), (RAW, struct.pack("<4I", 1280, 720, 3, 1)))
    with pytest.raises(RuntimeError, match="pixel format"):
        PromiliaDevice(FIRST, screenshot_mode="raw").screenshot()
    with pytest.raises(ValueError, match="screenshot_mode"):
        PromiliaDevice(FIRST, screenshot_mode="invalid")


@pytest.mark.parametrize("report", [
    DISPLAY.replace(FOCUS, b"mCurrentFocus=null"),
    DISPLAY.replace(FOCUS, FOCUS.replace(b"promilia/", b"promilia.other/")),
    DISPLAY.replace(FOCUS, FOCUS + b"\n    mCurrentFocus=null"),
    DISPLAY.replace(b"cur=1280x720", b"cur=720x1280"),
    DISPLAY.replace(b"cur=1280x720", b"app=1280x720"),
    DISPLAY.replace(b"mRotation=0 ", b"mRotation=2 "),
    DISPLAY.replace(b"mRotation=0 ", b""),
    DISPLAY.replace(b"mDisplayId=0", b"mDisplayId=3"),
    DISPLAY.replace(b"mDisplayId=2", b"mDisplayId=0"),
])
def test_unsafe_display_blocks_screenshot_tap_and_drag(expect_adb, report):
    device = PromiliaDevice(FIRST)
    expect_adb(FIRST, (CHECK, report), (CHECK, report), (CHECK, report))
    with pytest.raises(RuntimeError):
        device.screenshot()
    with pytest.raises(RuntimeError):
        device.tap(10, 20)
    with pytest.raises(RuntimeError):
        device.joystick_drag(0, 80, 500)


def test_tap_rechecks_focus_after_screenshot(expect_adb):
    device = PromiliaDevice(FIRST)
    expect_adb(FIRST, (CHECK, DISPLAY), (RAW, raw()), (CHECK, DISPLAY.replace(FOCUS, b"mCurrentFocus=null")))
    device.screenshot()
    with pytest.raises(RuntimeError, match="not focused"):
        device.tap(10, 20)


@pytest.mark.parametrize(("x", "y"), [(0, 0), (np.int32(1279), 719)])
def test_tap_valid_bounds(expect_adb, x, y):
    expect_adb(SECOND, (CHECK, DISPLAY), (("shell", "input", "-d", "0", "tap", str(x), str(y)), b""))
    PromiliaDevice(SECOND).tap(x, y)


@pytest.mark.parametrize(("x", "y"), [(-1, 0), (0, -1), (1280, 0), (0, 720), (1.2, 0), (0, True)])
def test_tap_invalid_bounds_send_nothing(expect_adb, x, y):
    with pytest.raises(ValueError, match="coordinates"):
        PromiliaDevice(FIRST).tap(x, y)


def test_joystick_drag_one_guard_and_one_swipe_per_gesture(expect_adb):
    device = PromiliaDevice(SECOND)
    swipe = ("shell", "input", "-d", "0", "swipe", "200", "533")
    expect_adb(SECOND, (CHECK, DISPLAY), ((*swipe, "152", "597", "100"), b""),
               (CHECK, DISPLAY), ((*swipe, "200", "453", "1200"), b""),
               (CHECK, DISPLAY.replace(FOCUS, b"mCurrentFocus=null")))
    device.joystick_drag(np.int8(-48), np.int8(64), 100)
    device.joystick_drag(0, -80, 1200)
    with pytest.raises(RuntimeError, match="not focused"):
        device.joystick_drag(0, -80, 500)


@pytest.mark.parametrize(("dx", "dy", "duration"), [
    (0, 0, 200), (81, 0, 200), (1, -80, 200), (np.int64(2**62), 1, 200),
    (1, 0, 99), (1, 0, 1201), (1.5, 0, 200), (0, True, 200), (1, 0, 200.5),
])
def test_invalid_joystick_drag_sends_nothing(expect_adb, dx, dy, duration):
    with pytest.raises(ValueError, match="joystick"):
        PromiliaDevice(FIRST).joystick_drag(dx, dy, duration)


@pytest.mark.parametrize(("report", "package"), [
    (DISPLAY, PACKAGE),
    (DISPLAY.replace(FOCUS, b"mCurrentFocus=Window{a u0 com.android.launcher3/.Home}")
            .replace(b"cur=1280x720", b"cur=720x1280"), "com.android.launcher3"),
    (DISPLAY.replace(FOCUS, b"mCurrentFocus=null"), None),
    (DISPLAY.replace(FOCUS, FOCUS + b"\n    mCurrentFocus=null"), None),
    (DISPLAY.replace(b"mDisplayId=0", b"mDisplayId=3"), None),
])
def test_foreground_package_is_independent_of_game_readiness(expect_adb, report, package):
    expect_adb(SECOND, (CHECK, report))
    assert PromiliaDevice(SECOND).foreground_package() == package


@pytest.mark.parametrize(("reply", "running"), [
    (b"1820 1821\n", True), (b"1820\n", True),
    (subprocess.CalledProcessError(1, PIDOF, output=b"", stderr=b""), False),
])
def test_game_running_queries_only_game_pid(expect_adb, reply, running):
    expect_adb(SECOND, (PIDOF, reply))
    assert PromiliaDevice(SECOND).game_running() is running


@pytest.mark.parametrize(("reply", "error"), [
    (subprocess.CalledProcessError(1, PIDOF, stderr=b"adb: device offline"), subprocess.CalledProcessError),
    (subprocess.TimeoutExpired(PIDOF, 15), subprocess.TimeoutExpired),
    (b"pidof failed", RuntimeError),
])
def test_game_running_does_not_treat_errors_as_stopped(expect_adb, reply, error):
    expect_adb(FIRST, (PIDOF, reply))
    with pytest.raises(error):
        PromiliaDevice(FIRST).game_running()


def test_launch_and_stop_are_targeted_and_invalidate_stale_frames(expect_adb):
    device = PromiliaDevice(SECOND)
    frame = np.zeros((1, 1, 3), dtype=np.uint8)
    device.set_image(frame)
    output = f"Status: ok\nLaunchState: COLD\nActivity: {ACTIVITY}\nWaitTime: 120\nComplete\n".encode()
    expect_adb(SECOND, (START, output), (("shell", "am", "force-stop", "--user", "current", PACKAGE), b""))
    assert device.launch_game() is None
    assert not device.has_cached_screenshot()
    device.set_image(frame)
    assert device.stop_game() is None
    assert not device.has_cached_screenshot()


@pytest.mark.parametrize("report", [
    b"Error type 3\nError: Activity class does not exist.",
    f"Status: timeout\nActivity: {ACTIVITY}\n".encode(),
    b"Status: ok\nActivity: other.package/.UnityPlayerActivity\n",
    b"Status: ok\n",
])
def test_launch_checks_the_resolved_result_even_on_zero_exit(expect_adb, report):
    expect_adb(FIRST, (START, report))
    with pytest.raises(RuntimeError, match="launch not confirmed"):
        PromiliaDevice(FIRST).launch_game()


def test_launch_timeout_does_not_retry_or_stop_game(expect_adb):
    expect_adb(FIRST, (START, subprocess.TimeoutExpired(START, 30)))
    with pytest.raises(subprocess.TimeoutExpired):
        PromiliaDevice(FIRST).launch_game()
