from collections import deque
from contextlib import contextmanager
from pathlib import Path
import socket
import struct
import subprocess
import sys
import threading
from types import SimpleNamespace

import numpy as np
import pytest

from module.device import PromiliaDevice
from module import touch


PACKAGE = "com.manjuu.promilia"
FIRST, SECOND = "127.0.0.1:15562", "127.0.0.1:5555"
FRAME = struct.Struct(">BBQiiHHHII")


@pytest.fixture(autouse=True)
def no_device_access(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail(f"unexpected device access: {args}")

    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)


@pytest.fixture
def rig(monkeypatch):
    state = SimpleNamespace(
        now=0.0, events=[], sent=[], focuses=deque(), replies=deque([b""]),
        focus_times=[], sleeps=[], send_errors={}, sleep_error=None,
        guard_error=None, open_error=None, focus_delay=0.0,
    )

    def sleep(delay):
        state.sleeps.append(delay)
        if state.sleep_error is not None:
            error, state.sleep_error = state.sleep_error, None
            raise error
        state.now += delay

    class Channel:
        def sendall(self, data):
            frame = FRAME.unpack(data)
            state.sent.append((state.now, frame))
            state.events.append(frame[1])
            if frame[1] in state.send_errors:
                raise state.send_errors[frame[1]]

        def settimeout(self, timeout):
            assert 0 < timeout <= 0.3
            self.timeout = timeout

        def shutdown(self, how):
            assert how == socket.SHUT_WR
            state.events.append("shutdown")

        def recv(self, size):
            assert size == 4096
            state.events.append("recv")
            response = state.replies.popleft()
            if isinstance(response, BaseException):
                raise response
            return response

    @contextmanager
    def session(adapter, *, control):
        assert control is True
        state.events.append(("open", adapter.serial))
        if state.open_error:
            raise state.open_error
        try:
            yield Channel()
        finally:
            state.events.append("close")

    def guard(self):
        state.events.append("guard")
        if state.guard_error:
            raise state.guard_error

    def focused(self):
        state.events.append("focus")
        state.focus_times.append(state.now)
        state.now += state.focus_delay
        response = state.focuses.popleft() if state.focuses else PACKAGE
        if isinstance(response, BaseException):
            raise response
        return response

    monkeypatch.setattr(touch, "time", SimpleNamespace(monotonic=lambda: state.now, sleep=sleep))
    monkeypatch.setattr(touch._bridge(), "session", session)
    monkeypatch.setattr(PromiliaDevice, "assert_target", guard)
    monkeypatch.setattr(PromiliaDevice, "foreground_package", focused)
    state.device = PromiliaDevice(FIRST)
    return state


def test_bridge_is_explicit_cached_and_does_not_change_import_path(monkeypatch):
    before = sys.path[:]
    monkeypatch.setitem(sys.modules, "live", SimpleNamespace())
    bridge = touch._bridge()
    assert bridge is touch._bridge()
    assert Path(bridge.__file__).resolve() == Path(__file__).resolve().parents[2] / "live.py"
    assert bridge.SERVER.name == "scrcpy-server"
    assert bridge.REMOTE.endswith("3.3.4.jar")
    assert sys.path == before


@pytest.mark.parametrize("serial", [FIRST, SECOND])
def test_session_adapter_uses_actual_device_and_explicit_serial(monkeypatch, serial):
    device = PromiliaDevice(serial)
    calls = []

    def adb(self, *args, timeout=15):
        calls.append((self, self.serial, args, timeout))
        return b"12345\n"

    monkeypatch.setattr(PromiliaDevice, "_adb", adb)
    adapter = touch._SessionDevice(device)
    assert adapter.serial == serial
    assert adapter.adb("forward", "tcp:0", "localabstract:scrcpy_test", timeout=4) == b"12345\n"
    assert adapter.adb("push", "server", "/data/local/tmp/server") == b"12345\n"
    assert calls == [
        (device, serial, ("forward", "tcp:0", "localabstract:scrcpy_test"), 4),
        (device, serial, ("push", "server", "/data/local/tmp/server"), 4),
    ]


@pytest.mark.parametrize("serial", [FIRST, SECOND])
@pytest.mark.parametrize("dx,dy,seconds", [(0, -80, 0.01), (-54, 72, 5), (90, 0, 0.7),
                                          (np.int8(-48), np.int8(64), np.float64(0.6))])
def test_one_channel_down_move_hold_up_and_drain(rig, serial, dx, dy, seconds):
    device = PromiliaDevice(serial)
    assert touch.hold_joystick(device, dx, dy, seconds) is None
    endpoint = (200 + int(dx), 533 + int(dy))
    assert [frame for _, frame in rig.sent] == [
        (2, 0, 0, 200, 533, 1280, 720, 65535, 0, 0),
        (2, 2, 0, *endpoint, 1280, 720, 65535, 0, 0),
        (2, 1, 0, *endpoint, 1280, 720, 0, 0, 0),
    ]
    assert rig.sent[1][0] - rig.sent[0][0] == pytest.approx(0.05)
    assert rig.sent[2][0] - rig.sent[1][0] == pytest.approx(seconds)
    assert rig.events.count(("open", serial)) == rig.events.count("close") == 1
    assert rig.events[:4] == ["guard", "focus", ("open", serial), "focus"]
    assert rig.events[-5:] == [1, "shutdown", "recv", "close", "focus"]
    assert max(rig.sleeps) <= 0.3
    assert max(b - a for a, b in zip(rig.focus_times, rig.focus_times[1:])) <= 0.300001


@pytest.mark.parametrize("dx,dy,seconds", [
    (0, 0, 1), (91, 0, 1), (90, 1, 1), (np.int64(2**62), 1, 1),
    (True, 1, 1), (1, False, 1), (1.5, 2, 1), ("1", 2, 1),
    (1, 0, 0), (1, 0, -1), (1, 0, 5.001), (1, 0, True),
    (1, 0, float("inf")), (1, 0, float("nan")), (1, 0, "1"), (1, 0, None),
])
def test_invalid_arguments_do_not_open_channel_or_query_device(rig, dx, dy, seconds):
    with pytest.raises(ValueError, match="joystick"):
        touch.hold_joystick(rig.device, dx, dy, seconds)
    assert rig.events == []


def test_bad_display_does_not_open_channel(rig):
    rig.guard_error = RuntimeError("wrong display")
    with pytest.raises(RuntimeError, match="wrong display"):
        touch.hold_joystick(rig.device, 80, 0, 1)
    assert rig.events == ["guard"]


@pytest.mark.parametrize("checks", [0, 1, 2, 3, 4])
@pytest.mark.parametrize("lost", [None, "com.android.launcher3", "com.manjuu.promilia.other"])
def test_focus_loss_never_continues_the_hold(rig, checks, lost):
    rig.focuses.extend([PACKAGE] * checks + [lost])
    with pytest.raises(RuntimeError, match="not focused"):
        touch.hold_joystick(rig.device, 0, -80, 2)
    actions = [frame[1] for _, frame in rig.sent]
    if checks < 2:
        assert actions == []
    elif checks == 2:
        assert actions == [0, 1]
        assert rig.sent[-1][1][3:5] == (200, 533)
    else:
        assert actions == [0, 2, 1]
        assert rig.sent[-1][0] == pytest.approx(0.05 + (checks - 2) * 0.3)
    if checks:
        assert rig.events[-1] == "close"


def test_post_guard_reports_focus_loss_after_releasing(rig):
    rig.focuses.extend([PACKAGE] * 3 + [None])
    with pytest.raises(RuntimeError, match="not focused"):
        touch.hold_joystick(rig.device, 80, 0, 0.1)
    assert rig.events[-5:] == [1, "shutdown", "recv", "close", "focus"]


@pytest.mark.parametrize("failure", [OSError("send failed"), KeyboardInterrupt()])
@pytest.mark.parametrize("action", [0, 2])
def test_failed_or_interrupted_send_still_attempts_up(rig, action, failure):
    rig.send_errors[action] = failure
    with pytest.raises(type(failure)) as caught:
        touch.hold_joystick(rig.device, 80, 0, 1)
    assert caught.value is failure
    assert [frame[1] for _, frame in rig.sent] == ([0, 1] if action == 0 else [0, 2, 1])
    assert rig.sent[-1][1][3:5] == ((200, 533) if action == 0 else (280, 533))
    assert rig.events[-4:] == [1, "shutdown", "recv", "close"]


@pytest.mark.parametrize("failure", [OSError("focus read failed"), KeyboardInterrupt()])
def test_focus_read_error_releases_and_preserves_original(rig, failure):
    rig.focuses.extend([PACKAGE] * 3 + [failure])
    with pytest.raises(type(failure)) as caught:
        touch.hold_joystick(rig.device, 80, 0, 1)
    assert caught.value is failure
    assert rig.events[-4:] == [1, "shutdown", "recv", "close"]


def test_interrupt_during_down_settle_releases_at_center(rig):
    rig.sleep_error = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        touch.hold_joystick(rig.device, 80, 0, 1)
    assert [frame[1] for _, frame in rig.sent] == [0, 1]
    assert rig.sent[-1][1][3:5] == (200, 533)
    assert rig.events[-4:] == [1, "shutdown", "recv", "close"]


def test_interrupt_while_held_releases_at_endpoint(rig, monkeypatch):
    sleep = touch.time.sleep

    def interrupt(delay):
        if rig.sent[-1][1][1] == 2:
            raise KeyboardInterrupt()
        sleep(delay)

    monkeypatch.setattr(touch.time, "sleep", interrupt)
    with pytest.raises(KeyboardInterrupt):
        touch.hold_joystick(rig.device, -80, 0, 1)
    assert [frame[1] for _, frame in rig.sent] == [0, 2, 1]
    assert rig.sent[-1][1][3:5] == (120, 533)
    assert rig.events[-4:] == [1, "shutdown", "recv", "close"]


@pytest.mark.parametrize("failure", [OSError("broken pipe"), TimeoutError("drain timeout")])
def test_release_failure_is_reported_and_channel_closed(rig, failure):
    if isinstance(failure, TimeoutError):
        rig.replies = deque([failure])
    else:
        rig.send_errors[1] = failure
    with pytest.raises(type(failure)) as caught:
        touch.hold_joystick(rig.device, 80, 0, 0.1)
    assert caught.value is failure
    assert rig.sent[-1][1][1] == 1
    assert rig.events[-1] == "close"


def test_release_failure_does_not_mask_interrupt(rig):
    rig.sleep_error = KeyboardInterrupt()
    rig.send_errors[1] = OSError("broken pipe")
    with pytest.raises(KeyboardInterrupt) as caught:
        touch.hold_joystick(rig.device, 80, 0, 1)
    assert "joystick release failed" in caught.value.__notes__[0]
    assert rig.events[-1] == "close"


def test_pending_device_messages_are_drained_before_close(rig):
    rig.replies = deque([b"pending", b"device message", b""])
    touch.hold_joystick(rig.device, 80, 0, 0.1)
    assert rig.events[-7:] == [1, "shutdown", "recv", "recv", "recv", "close", "focus"]


def test_release_drain_has_one_deadline_even_with_incoming_data(rig, monkeypatch):
    ticks = iter([0.0, 0.2, 0.31])
    monkeypatch.setattr(touch.time, "monotonic", lambda: next(ticks))
    events = []
    channel = SimpleNamespace(
        sendall=lambda data: events.append(FRAME.unpack(data)[1]),
        shutdown=lambda how: events.append(how),
        recv=lambda count: b"still sending",
        settimeout=lambda seconds: events.append(seconds),
    )
    with pytest.raises(TimeoutError, match="release drain"):
        touch._release(channel, (280, 533))
    assert events == [1, socket.SHUT_WR, pytest.approx(0.1)]


def test_release_wire_frame_and_eof_with_real_local_sockets():
    received = bytearray()
    errors = []
    channel, peer = socket.socketpair()
    channel.settimeout(0.3)
    peer.settimeout(0.3)

    def controller():
        try:
            with peer:
                while chunk := peer.recv(8):
                    received.extend(chunk)
                peer.sendall(b"pending device reply")
        except Exception as exc:
            errors.append(exc)

    worker = threading.Thread(target=controller)
    worker.start()
    try:
        with channel:
            touch._release(channel, (200, 453))
    finally:
        worker.join(timeout=1)
    assert not worker.is_alive() and not errors
    assert bytes(received) == FRAME.pack(2, 1, 0, 200, 453, 1280, 720, 0, 0, 0)


def test_busy_or_failed_startup_does_not_send_input(rig):
    rig.open_error = ValueError("Screen control is busy")
    with pytest.raises(ValueError, match="busy"):
        touch.hold_joystick(rig.device, 80, 0, 1)
    assert rig.sent == []


def test_slow_focus_checks_are_charged_to_hold_deadline(rig):
    rig.focus_delay = 0.1
    touch.hold_joystick(rig.device, 80, 0, 1)
    assert rig.sent[-1][0] - rig.sent[1][0] == pytest.approx(1)
