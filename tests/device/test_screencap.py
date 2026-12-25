import struct

import numpy as np
import pytest
from alasio.adb.protocol.const import AdbStreamTimeout

from module.device import connection, screenshot
from module.device.screenshot import SCREENCAP_FIRST, SCREENCAP_TIMEOUT, Screenshot
from module.exception import EmulatorNotRunningError
from tasks.combat.controller import FrameGrabber

PICTURE = struct.pack('<III', 2, 1, 1) + bytes([10, 20, 30, 255, 40, 50, 60, 255])


@pytest.fixture
def device(monkeypatch):
    """
    A device whose screencaps take the seconds of `costs`, the ones that take longer than the limit hang (#80)
    """
    main = Screenshot.__new__(Screenshot)
    main.costs, main.limits, main.reconnects, main.now = [], [], 0, 0.

    def once(cmd, timeout, patience):
        main.limits.append(timeout)
        cost = main.costs.pop(0) if main.costs else 0.2
        main.now += min(cost, timeout)
        if cost > timeout:
            raise AdbStreamTimeout('Timeout when receiving stream until close')
        return PICTURE

    def reconnect():
        main.reconnects += 1

    main.adb_exec_out_once = once
    main.adb_reconnect = reconnect
    main.serial = 'fake'
    monkeypatch.setattr(screenshot.time, 'perf_counter', lambda: main.now)
    monkeypatch.setattr(connection.time, 'sleep', lambda seconds: None)
    return main


def test_first_picture_has_the_whole_time(device):
    # How slow the device is, is not known yet
    device.costs = [8.]
    assert np.array_equal(device.screenshot_adb(), [[[10, 20, 30], [40, 50, 60]]])
    assert device.limits == [SCREENCAP_TIMEOUT] and not device.reconnects


def test_hanging_picture_is_given_up_early(device):
    device.screenshot_adb()
    start = device.now
    device.costs = [99.]
    device.screenshot_adb()
    assert device.limits[1:] == [SCREENCAP_FIRST, SCREENCAP_TIMEOUT] and device.reconnects == 1
    assert device.now - start < 5


def test_slow_moment_is_no_failure(device):
    # Longer than the first limit, the second try has the whole time
    device.screenshot_adb()
    device.costs = [6., 6.]
    device.screenshot_adb()
    assert device.reconnects == 1
    # and the next one is not given up before that any more
    device.costs = [6.]
    device.screenshot_adb()
    assert device.reconnects == 1


def test_slow_device_keeps_its_time(device):
    device.costs = [0.8] * 30
    for _ in range(30):
        device.screenshot_adb()
    assert device.limits[-1] == pytest.approx(8.) and not device.reconnects


def test_dead_device(device):
    device.costs = [99.] * 5
    with pytest.raises(EmulatorNotRunningError):
        device.screenshot_adb()
    assert device.reconnects == connection.RETRY_TRIES - 1


def test_png_does_not_replace_the_thread(device):
    # A device whose raw pixels cannot be read, noticed during a fight: its screenshots still come from the thread
    commands = []

    def screencap(cmd):
        commands.append(cmd)
        return b'?'
    device.screencap = screencap
    device.screenshot_adb_png = lambda: screencap('png')
    grabber = FrameGrabber(device.screenshot_adb)
    device.screenshot_method = grabber.next
    assert device.screenshot_adb() == b'?' and device.screenshot_adb() == b'?'
    assert device.screenshot_method == grabber.next
    assert commands == ['screencap', 'png', 'png']
