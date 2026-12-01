from collections import deque
import hashlib
import importlib.util
import io
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
from types import ModuleType, SimpleNamespace
import urllib.request

import pytest

from module import scrcpy
from tools import fetch_scrcpy


SERIAL = "127.0.0.1:15562"
SERVER_BYTES = b"synthetic server for offline tests"


@pytest.fixture(autouse=True)
def no_external_access(monkeypatch, tmp_path):
    def forbidden(*args, **kwargs):
        pytest.fail(f"unexpected process or network access: {args}")

    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    monkeypatch.delenv("APC_SCRCPY_SERVER", raising=False)
    monkeypatch.setattr(scrcpy, "SERVER", tmp_path / "state/tools/scrcpy-server")
    monkeypatch.setattr(scrcpy, "CONTROL", threading.BoundedSemaphore(1))


@pytest.fixture
def valid_server(monkeypatch):
    scrcpy.SERVER.parent.mkdir(parents=True)
    scrcpy.SERVER.write_bytes(SERVER_BYTES)
    monkeypatch.setattr(scrcpy, "DIGEST", hashlib.sha256(SERVER_BYTES).hexdigest())
    return scrcpy.SERVER


@pytest.fixture
def rig(monkeypatch, valid_server):
    state = SimpleNamespace(
        events=[], now=0.0, errors={}, channels=[], replies=deque([b"\0"]),
        exit_code=None, forward=b"12345\n", wait_timeout=False,
    )

    def event(name, *args):
        state.events.append((name, *args))
        if name in state.errors:
            raise state.errors[name]

    class Process:
        def poll(self):
            return state.exit_code

        def terminate(self):
            event("terminate")

        def wait(self, timeout=None):
            event("wait", timeout)
            if state.wait_timeout and timeout is not None:
                raise subprocess.TimeoutExpired("adb", timeout)

        def kill(self):
            event("kill")

    class Channel:
        def __init__(self):
            self.closed = False

        def recv(self, count):
            event("recv", count)
            assert count == 1
            reply = state.replies.popleft() if state.replies else b""
            if isinstance(reply, BaseException):
                raise reply
            return reply

        def settimeout(self, timeout):
            event("settimeout", timeout)

        def close(self):
            self.closed = True
            event("close")

    def adb(*args, timeout=4):
        event(args[0], args, timeout)
        return state.forward if args[0] == "forward" else b""

    def popen(args, **kwargs):
        event("popen", args, kwargs)
        return Process()

    def run(args, **kwargs):
        event("remove", args, kwargs)
        return SimpleNamespace(returncode=0)

    def connect(address, timeout):
        event("connect", address, timeout)
        channel = Channel()
        state.channels.append(channel)
        return channel

    def sleep(delay):
        state.now += delay

    monkeypatch.setattr(scrcpy.subprocess, "Popen", popen)
    monkeypatch.setattr(scrcpy.subprocess, "run", run)
    monkeypatch.setattr(scrcpy.socket, "create_connection", connect)
    monkeypatch.setattr(scrcpy.secrets, "randbits", lambda bits: 0x1234 if bits == 31 else None)
    monkeypatch.setattr(scrcpy, "time", SimpleNamespace(monotonic=lambda: state.now, sleep=sleep))
    state.device = SimpleNamespace(serial=SERIAL, adb=adb)
    return state


def assert_slot_released():
    assert scrcpy.CONTROL.acquire(blocking=False)
    scrcpy.CONTROL.release()


def test_pinned_server():
    assert scrcpy.VERSION == "3.3.4"
    assert scrcpy.DIGEST == "8588238c9a5a00aa542906b6ec7e6d5541d9ffb9b5d0f6e1bc0e365e2303079e"
    assert scrcpy.REMOTE == "/data/local/tmp/apc-scrcpy-server-3.3.4.jar"


def test_isolated_touch_import_needs_no_parent_bridge_or_server(monkeypatch, tmp_path):
    project = tmp_path / "standalone"
    package_dir = project / "module"
    package_dir.mkdir(parents=True)
    package = ModuleType("_isolated_apc")
    package.__path__ = [str(package_dir)]
    monkeypatch.setitem(sys.modules, package.__name__, package)
    before = sys.path[:]
    for name in ("scrcpy", "touch"):
        path = package_dir / f"{name}.py"
        shutil.copyfile(Path(scrcpy.__file__).with_name(path.name), path)
        spec = importlib.util.spec_from_file_location(f"{package.__name__}.{name}", path)
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, spec.name, module)
        spec.loader.exec_module(module)
        setattr(package, name, module)
    assert package.touch.scrcpy is package.scrcpy
    assert package.scrcpy.SERVER == project / "state/tools/scrcpy-server"
    assert not package.scrcpy.SERVER.exists()
    assert not (tmp_path / "live.py").exists()
    assert sys.path == before


@pytest.mark.parametrize("kind", ["missing", "directory", "wrong_hash"])
def test_invalid_server_fails_before_device_access(kind):
    if kind == "directory":
        scrcpy.SERVER.mkdir(parents=True)
    elif kind == "wrong_hash":
        scrcpy.SERVER.parent.mkdir(parents=True)
        scrcpy.SERVER.write_bytes(b"not the pinned server")
    with pytest.raises(ValueError, match=r"tools/fetch_scrcpy\.py"):
        with scrcpy.session(SimpleNamespace()):
            pytest.fail("invalid server must not yield")
    assert_slot_released()


def test_override_is_checked_at_session_time_without_fallback(monkeypatch, valid_server, tmp_path):
    override = tmp_path / "other-server"
    monkeypatch.setenv("APC_SCRCPY_SERVER", str(override))
    assert scrcpy.server_path() == override
    with pytest.raises(ValueError, match="other-server"):
        with scrcpy.session(SimpleNamespace()):
            pytest.fail("missing override must not fall back")
    override.write_bytes(SERVER_BYTES)
    assert scrcpy._verified_server() == override


@pytest.mark.parametrize("serial", [SERIAL, "127.0.0.1:5555"])
def test_control_only_startup_and_ordered_cleanup(rig, serial, valid_server):
    rig.device.serial = serial
    with scrcpy.session(rig.device) as channel:
        assert channel is rig.channels[0]
        assert not channel.closed
        assert not scrcpy.CONTROL.acquire(blocking=False)
    events = rig.events
    assert events[:2] == [
        ("push", ("push", str(valid_server), scrcpy.REMOTE), 4),
        ("forward", ("forward", "tcp:0", "localabstract:scrcpy_00001234"), 4),
    ]
    assert events[2] == ("popen", [
        "adb", "-s", serial, "shell", f"CLASSPATH={scrcpy.REMOTE}", "app_process", "/",
        "com.genymobile.scrcpy.Server", "3.3.4", "scid=00001234", "tunnel_forward=true",
        "audio=false", "video=false", "control=true", "clipboard_autosync=false",
        "cleanup=false", "send_device_meta=false",
    ], {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL})
    assert events[3:6] == [("connect", ("127.0.0.1", 12345), 2), ("recv", 1), ("settimeout", 8)]
    assert events[-4:] == [
        ("close",), ("terminate",), ("wait", 2),
        ("remove", ["adb", "-s", serial, "forward", "--remove", "tcp:12345"],
         {"capture_output": True, "timeout": 4, "check": False}),
    ]
    assert channel.closed
    assert_slot_released()


def test_busy_session_never_touches_device_or_releases_owners_slot(rig):
    with scrcpy.session(rig.device):
        before = rig.events[:]
        with pytest.raises(ValueError, match="busy"):
            with scrcpy.session(rig.device):
                pytest.fail("busy session must not yield")
        assert rig.events == before
        assert not scrcpy.CONTROL.acquire(blocking=False)
    assert_slot_released()


@pytest.mark.parametrize("stage", ["push", "forward", "popen", "connect", "recv", "settimeout"])
@pytest.mark.parametrize("failure", [OSError("startup failed"), KeyboardInterrupt()])
def test_startup_failure_cleans_all_acquired_resources(rig, stage, failure):
    rig.errors[stage] = failure
    with pytest.raises(type(failure)) as caught:
        with scrcpy.session(rig.device):
            pytest.fail("failed startup must not yield")
    assert caught.value is failure
    names = [event[0] for event in rig.events]
    assert ("remove" in names) == (stage not in ("push", "forward"))
    assert ("terminate" in names) == (stage in ("connect", "recv", "settimeout"))
    assert all(channel.closed for channel in rig.channels)
    assert_slot_released()


def test_invalid_forward_port_does_not_start_process(rig):
    rig.forward = b"not a port"
    with pytest.raises(ValueError):
        with scrcpy.session(rig.device):
            pytest.fail("invalid forwarding must not yield")
    assert [event[0] for event in rig.events] == ["push", "forward"]
    assert_slot_released()


def test_handshake_retries_close_unready_sockets(rig):
    rig.replies = deque([b"", b"x", b"\0"])
    with scrcpy.session(rig.device) as channel:
        assert channel is rig.channels[-1]
        assert len(rig.channels) == 3
        assert all(previous.closed for previous in rig.channels[:-1])
        assert rig.now == pytest.approx(0.16)
    assert all(channel.closed for channel in rig.channels)
    assert_slot_released()


@pytest.mark.parametrize("exited", [False, True])
def test_startup_deadline_or_process_exit_never_yields(rig, exited):
    rig.replies.clear()
    rig.exit_code = 1 if exited else None
    with pytest.raises(ValueError, match="start scrcpy control"):
        with scrcpy.session(rig.device):
            pytest.fail("failed handshake must not yield")
    assert rig.now < 7.1
    if not exited:
        assert rig.now >= 7
    assert all(channel.closed for channel in rig.channels)
    assert [event[0] for event in rig.events][-3:] == ["terminate", "wait", "remove"]
    assert_slot_released()


def test_terminated_process_is_killed_after_timeout(rig):
    rig.wait_timeout = True
    with scrcpy.session(rig.device):
        pass
    assert [event[0] for event in rig.events][-6:] == ["close", "terminate", "wait", "kill", "wait", "remove"]
    assert ("wait", None) in rig.events
    assert_slot_released()


@pytest.mark.parametrize("stage", ["close", "terminate", "wait", "kill", "remove"])
@pytest.mark.parametrize("failure", [OSError("gesture failed"), KeyboardInterrupt(), None])
def test_cleanup_failure_does_not_skip_other_cleanup_or_mask_gesture(rig, stage, failure):
    cleanup_error = OSError(f"{stage} failed")
    rig.errors[stage] = cleanup_error
    rig.wait_timeout = stage == "kill"
    expected = failure if failure is not None else cleanup_error
    with pytest.raises(type(expected)) as caught:
        with scrcpy.session(rig.device):
            if failure is not None:
                raise failure
    assert caught.value is expected
    if failure is not None:
        assert f"{stage} failed" in caught.value.__notes__[-1]
    names = [event[0] for event in rig.events]
    assert "close" in names and "terminate" in names and "remove" in names
    assert_slot_released()


def test_fetch_downloads_only_official_pinned_server_and_installs_atomically(monkeypatch, tmp_path):
    destination = tmp_path / "server"
    destination.write_bytes(b"old server")
    monkeypatch.setattr(scrcpy, "DIGEST", hashlib.sha256(SERVER_BYTES).hexdigest())
    calls = []

    class Response(io.BytesIO):
        def read(self, count):
            assert destination.read_bytes() == b"old server"
            return super().read(min(count, 7))

    def download(url, timeout):
        calls.append((url, timeout))
        return Response(SERVER_BYTES)

    replace = Path.replace
    replacements = []

    def atomic_replace(source, target):
        assert source.parent == target.parent
        assert source.read_bytes() == SERVER_BYTES
        assert target.read_bytes() == b"old server"
        replacements.append((source, target))
        return replace(source, target)

    monkeypatch.setattr(fetch_scrcpy.urllib.request, "urlopen", download)
    monkeypatch.setattr(Path, "replace", atomic_replace)
    assert fetch_scrcpy.fetch_server(destination) == destination
    assert calls == [("https://github.com/Genymobile/scrcpy/releases/download/v3.3.4/scrcpy-server-v3.3.4", 60)]
    assert len(replacements) == 1
    assert destination.read_bytes() == SERVER_BYTES
    assert list(tmp_path.iterdir()) == [destination]


@pytest.mark.parametrize("failure", ["hash", "network", "read", "replace", "interrupt"])
@pytest.mark.parametrize("existing", [False, True])
def test_failed_fetch_preserves_destination_and_removes_temporary(monkeypatch, tmp_path, failure, existing):
    destination = tmp_path / "server"
    if existing:
        destination.write_bytes(b"old server")
    monkeypatch.setattr(scrcpy, "DIGEST", hashlib.sha256(SERVER_BYTES).hexdigest())

    class Response(io.BytesIO):
        def read(self, count):
            if failure == "read":
                raise OSError("read failed")
            if failure == "interrupt":
                raise KeyboardInterrupt()
            return super().read(count)

    def download(*args, **kwargs):
        if failure == "network":
            raise OSError("network failed")
        return Response(b"untrusted bytes" if failure == "hash" else SERVER_BYTES)

    def replace(*args):
        raise OSError("replace failed")

    monkeypatch.setattr(fetch_scrcpy.urllib.request, "urlopen", download)
    if failure == "replace":
        monkeypatch.setattr(Path, "replace", replace)
    expected = KeyboardInterrupt if failure == "interrupt" else ValueError if failure == "hash" else OSError
    with pytest.raises(expected):
        fetch_scrcpy.fetch_server(destination)
    assert list(tmp_path.iterdir()) == ([destination] if existing else [])
    if existing:
        assert destination.read_bytes() == b"old server"


@pytest.mark.parametrize("override", [False, True])
def test_fetch_default_matches_runtime_path(monkeypatch, tmp_path, override):
    if override:
        monkeypatch.setenv("APC_SCRCPY_SERVER", str(tmp_path / "custom/server"))
    monkeypatch.setattr(scrcpy, "DIGEST", hashlib.sha256(SERVER_BYTES).hexdigest())
    monkeypatch.setattr(fetch_scrcpy.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(SERVER_BYTES))
    assert fetch_scrcpy.fetch_server() == scrcpy.server_path()
    assert scrcpy._verified_server() == scrcpy.server_path()


def test_fetch_cli_output_and_failure(monkeypatch, tmp_path, capsys):
    destination = tmp_path / "custom-server"
    monkeypatch.setattr(scrcpy, "DIGEST", hashlib.sha256(SERVER_BYTES).hexdigest())
    monkeypatch.setattr(fetch_scrcpy.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(SERVER_BYTES))
    assert fetch_scrcpy.main(["--output", str(destination)]) == 0
    assert str(destination) in capsys.readouterr().out
    monkeypatch.setattr(fetch_scrcpy.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"invalid"))
    assert fetch_scrcpy.main(["--output", str(destination)]) == 1
    assert "SHA-256 mismatch" in capsys.readouterr().err
    assert destination.read_bytes() == SERVER_BYTES
