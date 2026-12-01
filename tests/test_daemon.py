"""Offline deployment tests. All supervisor workers are inert temporary scripts."""
import fcntl
import http.client
import os
import pwd
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import dashboard as d
from deploy.systemd import daemon
from deploy.systemd.install import install

SERIAL = "127.0.0.1:15562"
SOURCE = Path(__file__).resolve().parents[1]
HELPER = SOURCE / "deploy/systemd/daemon.py"


def wait_for(predicate, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(.05)
    raise AssertionError("Timed out waiting for isolated daemon")


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "backend"
    root.mkdir()
    (root / ".venv").symlink_to(SOURCE / ".venv", target_is_directory=True)
    (root / "dashboard.py").write_text((SOURCE / "dashboard.py").read_text())
    (root / "run").write_text(
        f"#!{sys.executable}\n"
        "import fcntl, pathlib, signal, sys, time\n"
        "serial = sys.argv[sys.argv.index('--serial') + 1]\n"
        "path = pathlib.Path('runs') / (serial.replace(':', '-') + '.lock')\n"
        "path.parent.mkdir(exist_ok=True)\n"
        "lock = path.open('a')\n"
        "fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
        "with pathlib.Path('launches').open('a') as out: out.write('launch\\n')\n"
        "signal.signal(signal.SIGINT, lambda *_: sys.exit(0))\n"
        "signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))\n"
        "time.sleep(120)\n")
    (root / "run").chmod(0o700)
    (root / "deploy/systemd").mkdir(parents=True)
    (root / "deploy/systemd/daemon.py").write_text(HELPER.read_text())
    yield root
    sup = d.Supervisor(root, SERIAL, True)
    state = sup._read_state()
    for key in ("worker", "supervisor"):
        d.signal_owned(state.get(key), signal.SIGKILL)
    wait_for(lambda: not d.group_alive(state.get("worker")) and not d.alive(state.get("supervisor")))


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def stop_process(child):
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=30)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=3)


@pytest.fixture
def server(root):
    port = free_port()
    env = {**os.environ, "APC_ROOT": str(root), "APC_SERIAL": SERIAL, "APC_PORT": str(port)}
    env.pop("NOTIFY_SOCKET", None)
    child = subprocess.Popen([sys.executable, "-E", "-s", "-B", str(HELPER), "dashboard"],
                             env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    keeper = daemon.Keeper(d, root, SERIAL, port, threading.Event())
    def ready():
        try:
            return keeper.request()
        except (OSError, ValueError, RuntimeError, http.client.HTTPException):
            assert child.poll() is None, child.stderr.read().decode()
            return False
    try:
        wait_for(ready)
        yield child, keeper, env
    finally:
        stop_process(child)
        child.stderr.close()


def launched(root, count=1):
    path = root / "launches"
    return path.exists() and len(path.read_text().splitlines()) == count


def test_settings_strict_loopback_and_defaults():
    assert daemon.settings({}) == (Path("/root/redroid-phone/AzurPromiliaCopilot"), SERIAL, 22467)
    for env in ({"APC_ROOT": "relative"}, {"APC_SERIAL": "192.168.1.1:5555"},
                {"APC_SERIAL": "127.0.0.1:65536"}, {"APC_PORT": "0"}, {"APC_PORT": "22467\n"}):
        with pytest.raises(ValueError):
            daemon.settings(env)


def test_installer_stages_only_is_idempotent_and_refuses_overwrite(root, tmp_path, monkeypatch):
    def forbidden(*_args, **_kwargs):
        pytest.fail("Installer must not start a process")
    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    stage = tmp_path / "stage"
    user = pwd.getpwuid(os.getuid()).pw_name
    install(stage, root, user)
    install(stage, root, user)
    env = stage / "etc/apc/apc.env"
    assert 'APC_PORT=22467' in env.read_text()
    assert 'APC_SERIAL=127.0.0.1:15562' in env.read_text()
    assert env.stat().st_mode & 0o777 == 0o600
    for name in ("apc-dashboard", "apc-scheduler"):
        text = (stage / f"etc/systemd/system/{name}.service").read_text()
        assert "Restart=on-failure" in text and "StartLimitBurst=5" in text
        assert "WantedBy=multi-user.target" in text
        assert f"User={user}" in text
        assert "@" not in text
    assert not list(stage.rglob("*.wants"))
    env.write_text("existing config\n")
    with pytest.raises(ValueError, match="Refusing to overwrite"):
        install(stage, root, user)
    assert env.read_text() == "existing config\n"


def test_installer_rejects_bad_inputs_before_writing(root, tmp_path):
    user = pwd.getpwuid(os.getuid()).pw_name
    stage = tmp_path / "stage"
    for extra in ({"port": 0}, {"serial": "localhost:5555"}):
        with pytest.raises(ValueError):
            install(stage, root, user, **extra)
    with pytest.raises(ValueError):
        install(stage, root, "root\nExecStart=/bin/false")
    assert not stage.exists()


def test_notify_uses_systemd_socket_only_when_provided(tmp_path, monkeypatch):
    path = str(tmp_path / "notify.sock")
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as receiver:
        receiver.bind(path)
        receiver.settimeout(1)
        monkeypatch.setenv("NOTIFY_SOCKET", path)
        daemon.notify_ready()
        assert receiver.recv(128) == b"READY=1"


def test_api_schedule_no_ttl_and_owned_shutdown(server, root):
    _child, keeper, _env = server
    assert keeper.start()
    wait_for(lambda: launched(root))
    state = keeper.state()
    assert state["mode"] == "schedule" and state["expires_at"] is None
    assert keeper.owns(state)
    assert keeper.request()["supervisor"]["control_enabled"] is True
    keeper.stop_owned()
    assert keeper.state()["reason"] == "stopped"
    assert not d.group_alive(state["worker"])


@pytest.mark.parametrize("mode", ["all", "schedule"])
def test_foreign_supervisor_never_adopted_or_stopped(server, root, mode):
    _child, keeper, _env = server
    sup = d.Supervisor(root, SERIAL, True)
    sup.start(mode)
    wait_for(lambda: launched(root))
    state = keeper.state()
    assert keeper.start() is False
    keeper.stop_owned()
    assert d.group_alive(state["worker"])
    assert keeper.state()["token"] == state["token"]
    sup.stop()
    wait_for(lambda: not d.group_alive(state["worker"]))


def test_existing_device_flock_prevents_launch(server, root):
    _child, keeper, _env = server
    lockpath = root / "runs" / (SERIAL.replace(":", "-") + ".lock")
    with lockpath.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert keeper.start() is False
        assert not (root / "launches").exists()


def test_stale_receipt_cannot_stop_replacement_ui_task(server, root):
    _child, keeper, _env = server
    assert keeper.start()
    wait_for(lambda: launched(root))
    keeper.stop_owned()
    d.Supervisor(root, SERIAL, True).start("all")
    wait_for(lambda: launched(root, 2))
    state = keeper.state()
    keeper.stop_owned()
    assert keeper.state()["token"] == state["token"]
    assert d.group_alive(state["worker"])
    d.Supervisor(root, SERIAL, True).stop()
    wait_for(lambda: not d.group_alive(state["worker"]))


def test_recover_only_recorded_token_after_keeper_crash(server, root):
    _child, keeper, _env = server
    assert keeper.start()
    wait_for(lambda: launched(root))
    replacement = daemon.Keeper(d, root, SERIAL, keeper.port, threading.Event())
    assert replacement.start()
    assert launched(root)
    assert replacement.receipt == keeper.receipt
    replacement.stop_owned()


def test_lost_supervisor_uses_existing_token_reaper(server, root):
    _child, keeper, _env = server
    assert keeper.start()
    wait_for(lambda: launched(root))
    state = keeper.state()
    d.signal_owned(state["supervisor"], signal.SIGKILL)
    wait_for(lambda: not d.alive(state["supervisor"]))
    assert d.group_alive(state["worker"])
    keeper.stop_owned()
    assert not d.group_alive(state["worker"])
    assert keeper.state()["reason"] == "stopped"


def test_ui_stop_stands_down_keeper_without_relaunch(server, root):
    _child, keeper, env = server
    process = subprocess.Popen([sys.executable, "-E", "-s", "-B", str(HELPER), "schedule"],
                               env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        wait_for(lambda: launched(root))
        keeper.request("POST", "stop")
        assert process.wait(timeout=12) == 0, process.stderr.read().decode()
        assert launched(root)
        assert not keeper.receipt_path.exists()
    finally:
        stop_process(process)
        process.stderr.close()


def test_shutdown_stops_only_recorded_schedule(server, root):
    _child, keeper, env = server
    process = subprocess.Popen([sys.executable, "-E", "-s", "-B", str(HELPER), "schedule"],
                               env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        wait_for(lambda: launched(root))
        state = keeper.state()
        stop_process(process)
        assert process.returncode == 0, process.stderr.read().decode()
        assert not d.group_alive(state["worker"])
        assert launched(root)
    finally:
        stop_process(process)
        process.stderr.close()


def test_dashboard_stop_does_not_stop_ui_owned_supervisor(server, root):
    child, keeper, _env = server
    sup = d.Supervisor(root, SERIAL, True)
    sup.start("all")
    wait_for(lambda: launched(root))
    state = keeper.state()
    stop_process(child)
    assert d.group_alive(state["worker"])
    assert not keeper.ready_path.exists()
    sup.stop()
    wait_for(lambda: not d.group_alive(state["worker"]))


def test_bad_dashboard_identity_never_posts(server):
    _child, keeper, _env = server
    record = d.read_json(keeper.ready_path)
    record["csrf"] = "wrong"
    d.atomic_json(keeper.ready_path, record)
    with pytest.raises(RuntimeError, match="identity mismatch"):
        keeper.start()
    assert not keeper.receipt_path.exists()


def test_duplicate_keeper_is_inert_and_unexpected_worker_exit_is_failure(server, root):
    _child, keeper, env = server
    process = subprocess.Popen([sys.executable, "-E", "-s", "-B", str(HELPER), "schedule"],
                               env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        wait_for(lambda: launched(root))
        duplicate = subprocess.run([sys.executable, "-E", "-s", "-B", str(HELPER), "schedule"],
                                   env=env, capture_output=True, timeout=5, check=False)
        assert duplicate.returncode == 0
        assert launched(root)
        state = keeper.state()
        assert d.group_alive(state["worker"])
        d.signal_owned(state["worker"], signal.SIGTERM)
        assert process.wait(timeout=12) == 1
        assert b"stopped unexpectedly" in process.stderr.read()
        assert not keeper.receipt_path.exists()
        assert launched(root)
    finally:
        stop_process(process)
        process.stderr.close()


def test_dashboard_restart_preserves_owned_schedule_and_rotates_csrf(server, root):
    child, keeper, env = server
    assert keeper.start()
    wait_for(lambda: launched(root))
    state = keeper.state()
    previous_csrf = keeper.request()["csrf"]
    stop_process(child)
    assert d.group_alive(state["worker"])
    replacement = subprocess.Popen([sys.executable, "-E", "-s", "-B", str(HELPER), "dashboard"],
                                   env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        wait_for(lambda: keeper.ready_path.exists())
        assert keeper.request()["csrf"] != previous_csrf
        assert keeper.start()
        assert launched(root)
        assert keeper.state()["token"] == state["token"]
        keeper.stop_owned()
    finally:
        stop_process(replacement)
        replacement.stderr.close()


def test_unavailable_dashboard_has_bounded_grace_and_owned_cleanup(root, monkeypatch):
    keeper = daemon.Keeper(d, root, SERIAL, 22467, threading.Event())
    monkeypatch.setattr(keeper, "start", lambda: True)
    def unavailable(*_args):
        raise RuntimeError("offline")
    monkeypatch.setattr(keeper, "request", unavailable)
    monkeypatch.setattr(keeper.shutdown, "wait", lambda *_: False)
    clock = iter((1, 2, 62))
    monkeypatch.setattr(daemon.time, "monotonic", lambda: next(clock))
    stopped = []
    monkeypatch.setattr(keeper, "stop_owned", lambda: stopped.append(True))
    with pytest.raises(RuntimeError, match="60 seconds"):
        keeper.run()
    assert stopped == [True]


def test_preexisting_shutdown_does_not_launch(root, monkeypatch):
    event = threading.Event()
    event.set()
    keeper = daemon.Keeper(d, root, SERIAL, 22467, event)
    monkeypatch.setattr(keeper, "start", lambda: pytest.fail("must not start during shutdown"))
    assert keeper.run() == 0


def test_launch_failure_is_retryable_not_mistaken_for_busy(server, root):
    _child, keeper, _env = server
    (root / "run").unlink()
    with pytest.raises(RuntimeError, match="HTTP 409"):
        keeper.start()
    assert not keeper.receipt_path.exists()
