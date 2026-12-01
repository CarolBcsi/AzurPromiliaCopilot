"""Pinned, control-only scrcpy transport. Installation is always explicit."""

import contextlib
import hashlib
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading
import time


VERSION = "3.3.4"
DIGEST = "8588238c9a5a00aa542906b6ec7e6d5541d9ffb9b5d0f6e1bc0e365e2303079e"
SERVER = Path(__file__).resolve().parents[1] / "state/tools/scrcpy-server"
REMOTE = f"/data/local/tmp/apc-scrcpy-server-{VERSION}.jar"
CONTROL = threading.BoundedSemaphore(1)


def server_path():
    """An explicit override never falls back to another installation."""
    override = os.environ.get("APC_SCRCPY_SERVER")
    return Path(override).expanduser() if override is not None else SERVER


def _verified_server():
    path = server_path()
    message = (
        f"Missing or invalid scrcpy {VERSION} server: {path}. "
        "Install with .venv/bin/python tools/fetch_scrcpy.py "
        "or set APC_SCRCPY_SERVER to a verified server file."
    )
    try:
        with path.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
    except OSError as exc:
        raise ValueError(message) from exc
    if digest != DIGEST:
        raise ValueError(message)
    return path


def _stop_process(process):
    process.terminate()
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


@contextlib.contextmanager
def session(device):
    """Yield one control socket; close it, stop the server and remove forwarding.

    The device supplies an explicit serial and adb(*args, timeout=...) method.
    No input is retried and no server is downloaded by this module.
    """
    server = _verified_server()
    if not CONTROL.acquire(blocking=False):
        raise ValueError("Screen control is busy")
    port = process = stream = None
    try:
        device.adb("push", str(server), REMOTE)
        scid = f"{secrets.randbits(31):08x}"
        port = int(device.adb("forward", "tcp:0", "localabstract:scrcpy_" + scid))
        process = subprocess.Popen([
            "adb", "-s", device.serial, "shell", f"CLASSPATH={REMOTE}", "app_process", "/",
            "com.genymobile.scrcpy.Server", VERSION, f"scid={scid}", "tunnel_forward=true",
            "audio=false", "video=false", "control=true", "clipboard_autosync=false",
            "cleanup=false", "send_device_meta=false",
        ], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 7
        while process.poll() is None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            stream = socket.create_connection(("127.0.0.1", port), timeout=min(2, remaining))
            if stream.recv(1) == b"\0":
                break
            stream.close()
            stream = None
            time.sleep(0.08)
        if stream is None or process.poll() is not None:
            raise ValueError("Android could not start scrcpy control")
        stream.settimeout(8)
        yield stream
    finally:
        # Attempt every cleanup even if one fails, without masking a gesture error.
        error = sys.exception()
        cleanup = []
        if stream is not None:
            cleanup.append(stream.close)
        if process is not None:
            cleanup.append(lambda: _stop_process(process))
        if port is not None:
            cleanup.append(lambda: subprocess.run(
                ["adb", "-s", device.serial, "forward", "--remove", f"tcp:{port}"],
                capture_output=True, timeout=4, check=False,
            ))
        cleanup.append(CONTROL.release)
        for callback in cleanup:
            try:
                callback()
            except BaseException as exc:
                if error is None:
                    error = exc
                else:
                    error.add_note(f"scrcpy cleanup failed: {exc!r}")
        if error is not None and sys.exception() is None:
            raise error
