"""Systemd adapters for the existing dashboard and token-owned continuous schedule."""
import argparse
import http.client
import importlib
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path


def settings(env):
    root = Path(env.get("APC_ROOT", str(Path(__file__).resolve().parents[2])))
    serial = env.get("APC_SERIAL", "127.0.0.1:15562")
    raw_port = env.get("APC_PORT", "22467")
    if not root.is_absolute():
        raise ValueError("APC_ROOT must be absolute")
    if not re.fullmatch(r"127\.0\.0\.1:[1-9][0-9]{0,4}", serial) or int(serial.split(":")[1]) > 65535:
        raise ValueError("APC_SERIAL must be an explicit loopback port")
    if not re.fullmatch(r"[0-9]+", raw_port) or not 1 <= int(raw_port) <= 65535:
        raise ValueError("APC_PORT must be 1..65535")
    return root.resolve(), serial, int(raw_port)


def notify_ready():
    address = os.environ.get("NOTIFY_SOCKET")
    if address:
        if address.startswith("@"):
            address = "\0" + address[1:]
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.connect(address)
            sock.sendall(b"READY=1")


def serve(d, root, serial, port, shutdown):
    supervisor = d.Supervisor(root, serial, True)
    with d.file_lock(supervisor.directory / "daemon-dashboard.lock", blocking=False):
        server = d.DashboardServer(("127.0.0.1", port), root, serial, True)
        ready_path = supervisor.directory / "daemon-dashboard.json"
        record = {"process": d.proc_identity(os.getpid()), "serial": serial,
                  "port": port, "csrf": server.csrf}
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .1})
        try:
            d.atomic_json(ready_path, record)
            thread.start()
            notify_ready()
            print(f"APC daemon dashboard: http://127.0.0.1:{port}/", flush=True)
            while not shutdown.wait(1):
                if not thread.is_alive():
                    raise RuntimeError("Dashboard HTTP loop stopped")
        finally:
            if thread.is_alive():
                server.shutdown()
                thread.join(timeout=3)
            server.server_close()
            if d.read_json(ready_path) == record:
                ready_path.unlink(missing_ok=True)


class Keeper:
    def __init__(self, d, root, serial, port, shutdown):
        self.d, self.root, self.serial, self.port, self.shutdown = d, root, serial, port, shutdown
        self.supervisor = d.Supervisor(root, serial, True)
        self.receipt_path = self.supervisor.directory / "daemon-schedule.json"
        self.ready_path = self.supervisor.directory / "daemon-dashboard.json"
        self.receipt = d.read_json(self.receipt_path)
        self.awaiting_takeover = False

    def request(self, method="GET", action=None):
        # A foreign listener at the configured port must not receive control requests.
        ready = self.d.read_json(self.ready_path, {})
        if (not isinstance(ready, dict) or ready.get("serial") != self.serial or ready.get("port") != self.port
                or not self.d.alive(ready.get("process")) or not isinstance(ready.get("csrf"), str)):
            raise RuntimeError("Managed dashboard is not ready")
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            headers = {"Origin": f"http://127.0.0.1:{self.port}", "Content-Type": "application/json",
                       "X-CSRF-Token": ready["csrf"]}
            conn.request(method, "/api/control" if action else "/api/status",
                         json.dumps({"action": action}) if action else None, headers)
            response = conn.getresponse()
            raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise RuntimeError("Oversized dashboard response")
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise TypeError("Invalid dashboard response")
            if response.status == 409 and value.get("error") == "worker_busy":
                raise BlockingIOError("Dashboard already has an owner")
            if response.status != (202 if action else 200):
                raise RuntimeError(f"Dashboard returned HTTP {response.status}")
            if not action and (value.get("serial") != self.serial or value.get("csrf") != ready["csrf"]):
                raise RuntimeError("Dashboard identity mismatch")
            return value
        finally:
            conn.close()

    def owns(self, state):
        return bool(isinstance(self.receipt, dict) and self.receipt.get("token")
                    and state.get("mode") == "schedule" and state.get("serial") == self.serial
                    and all(state.get(key) == self.receipt.get(key)
                            for key in ("token", "serial", "mode", "started_at")))

    def state(self):
        with self.d.file_lock(self.supervisor.control_lock):
            return self.supervisor._read_state()

    def failed_owned(self, state):
        return (self.owns(state) and state.get("status") == "exited"
                and state.get("reason") == "worker_failed"
                and not state.get("stop_requested_at")
                and type(state.get("exit_code")) is int and state["exit_code"] == 1)

    def takeover_exit(self, snapshot, state):
        """Only a live authenticated snapshot of this failed run can justify standing down."""
        if not self.failed_owned(state) or snapshot.get("serial") != self.serial:
            return False
        status = snapshot.get("supervisor")
        if (not isinstance(status, dict) or not state.get("started_at") or not state.get("ended_at")
                or any(status.get(key) != state.get(key) for key in
                       ("status", "mode", "started_at", "ended_at", "reason", "exit_code"))):
            return False
        routines = snapshot.get("routines")
        if not isinstance(routines, dict):
            return False
        for kind in ("daily", "weekly"):
            row = routines.get(kind)
            # Run files may outlive recovery. Only the ledger summary represents the current decision.
            # A metrics overlay retains ledger-only attempts; metrics-only summaries have no attempts.
            # An uncertain transaction remains latched across resets; ordinary blocked rows do not.
            if (isinstance(row, dict)
                    and (row.get("source") == "ledger"
                         or row.get("source") == "metrics" and type(row.get("attempts")) is int
                         and row["attempts"] > 0)
                    and row.get("completed") is False and row.get("next_run") is None
                    and (row.get("status") == "uncertain"
                         or row.get("status") == "blocked" and row.get("historical") is False)):
                self.awaiting_takeover = True
                print(f"Routine {kind} requires human takeover; owned schedule left stopped", flush=True)
                return True
        return False

    def start(self):
        snapshot = self.request()
        state = self.state()
        if self.takeover_exit(snapshot, state):
            return False
        if self.failed_owned(state):
            # Dashboard routine summaries have a four-second cache, unlike supervisor status.
            if self.shutdown.wait(5):
                return False
            snapshot = self.request()
            state = self.state()
            if self.takeover_exit(snapshot, state):
                return False
        status = snapshot["supervisor"]
        if state.get("status") in self.d.ACTIVE:
            if self.owns(state):
                if state.get("expires_at") is not None:
                    raise RuntimeError("Continuous schedule unexpectedly has an expiry")
                return True
            print("Existing supervisor owner left unchanged", flush=True)
            return False
        if self.owns(state) and (state.get("stop_requested_at") or state.get("reason") in ("stopped", "stopped_before_start")):
            return False
        if status.get("external_busy"):
            print("Device lock is held; no schedule started", flush=True)
            return False
        result = self.request("POST", "schedule")["process"]
        with self.d.file_lock(self.supervisor.control_lock):
            state = self.supervisor._read_state()
            if (state.get("mode") != "schedule" or state.get("expires_at") is not None
                    or not state.get("token") or state.get("started_at") != result.get("started_at")
                    or state.get("serial") != self.serial):
                raise RuntimeError("Start receipt mismatch; refusing to adopt a worker")
            self.receipt = {key: state[key] for key in ("token", "serial", "mode", "started_at")}
            self.d.atomic_json(self.receipt_path, self.receipt)
        print("Continuous schedule started through dashboard API", flush=True)
        return True

    def stop_owned(self, timeout=25):
        reaper = None
        with self.d.file_lock(self.supervisor.control_lock):
            state = self.supervisor._read_state()
            if not self.owns(state) or state.get("status") not in self.d.ACTIVE:
                return
            # HTTP stop has no expected-token argument. Compare and enqueue under
            # the same Supervisor lock so a replacement UI task cannot be stopped.
            state.update(status="stopping", reason="stop_requested", stop_requested_at=self.d.utcnow())
            self.d.atomic_json(self.supervisor.stop_path, {"token": self.receipt["token"]})
            self.supervisor._save(state, event=True)
            if not self.d.alive(state.get("supervisor")):
                reaper = subprocess.Popen(
                    [str(self.root / ".venv/bin/python"), str(self.root / "dashboard.py"),
                     "--root", str(self.root), "--serial", self.serial, "--reap", self.receipt["token"]],
                    cwd=self.root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, close_fds=True)
        deadline = time.monotonic() + timeout
        try:
            while time.monotonic() < deadline:
                state = self.state()
                if not self.owns(state) or (state.get("status") not in self.d.ACTIVE
                                            and not self.d.group_alive(state.get("worker"))):
                    return
                time.sleep(.1)
            raise RuntimeError("Owned schedule did not stop within the shutdown budget")
        finally:
            if reaper is not None:
                try:
                    reaper.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    reaper.terminate()
                    try:
                        reaper.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        reaper.kill()
                        reaper.wait()

    def run(self):
        try:
            if self.shutdown.is_set():
                return 0
            if not self.start():
                return 0
            unavailable_since = None
            failed_exit = None
            while not self.shutdown.wait(5):
                try:
                    snapshot = self.request()
                    unavailable_since = None
                except (OSError, TypeError, ValueError, RuntimeError, http.client.HTTPException):
                    unavailable_since = unavailable_since or time.monotonic()
                    if time.monotonic() - unavailable_since >= 60:
                        raise RuntimeError("Dashboard unavailable for 60 seconds") from None
                    continue
                state = self.state()
                if not self.owns(state):
                    print("Schedule replaced; new owner left unchanged", flush=True)
                    return 0
                if state.get("stop_requested_at") or state.get("status") == "stopping" or state.get("reason") in ("stopped", "stopped_before_start"):
                    return 0
                if self.takeover_exit(snapshot, state):
                    return 0
                if self.failed_owned(state) and failed_exit != state.get("ended_at"):
                    failed_exit = state.get("ended_at")
                    continue
                if state.get("status") not in self.d.ACTIVE or not self.d.alive(state.get("supervisor")):
                    raise RuntimeError("Owned scheduler stopped unexpectedly")
            return 0
        finally:
            self.stop_owned()
            # Preserve ownership of the stopped run until its explicit takeover decision is resolved.
            if not self.awaiting_takeover and self.d.read_json(self.receipt_path) == self.receipt:
                self.receipt_path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("dashboard", "schedule"))
    args = parser.parse_args()
    root, serial, port = settings(os.environ)
    os.umask(0o077)
    os.chdir(root)
    sys.path.insert(0, str(root))
    d = importlib.import_module("dashboard")
    shutdown = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: shutdown.set())
    if args.mode == "dashboard":
        serve(d, root, serial, port, shutdown)
        return 0
    supervisor = d.Supervisor(root, serial, True)
    try:
        with d.file_lock(supervisor.directory / "daemon-schedule.lock", blocking=False):
            return Keeper(d, root, serial, port, shutdown).run()
    except BlockingIOError:
        print("Another owner won the start; no duplicate schedule", flush=True)
        return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, TypeError, ValueError, RuntimeError, http.client.HTTPException) as exc:
        print(f"APC daemon: {exc}", file=sys.stderr, flush=True)
        sys.exit(1)
