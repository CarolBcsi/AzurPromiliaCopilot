"""Loopback APC dashboard. No device imports or inputs in the HTTP process.

Run: .venv/bin/python dashboard.py --serial 127.0.0.1:15562 --allow-control
schedule runs without a deadline; unattended24h explicitly limits it to 24 hours.
Metrics: runs/metrics.jsonl, {time: ISO8601 with zone, serial, kind, values}.
Only measured, finite nonnegative values belong in this stream; omit unknowns.
Values: daily_points, weekly_points, gold_tickets, coins, food,
wheat, biscuits, wheat_seeds, weekly_claims,
battlepass_level, battlepass_exp, battlepass_exp_total, battlepass_missing_tasks,
battlepass_missing_rewards. Unknown battle pass fields remain pending.
"""
import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
import secrets
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parent
TASKS = {"daily": "DailyRoutine", "weekly": "WeeklyRoutine"}
RESOURCES = ("stamina", "gold_tickets", "coins", "food", "wheat", "biscuits", "wheat_seeds", "weekly_claims")
BATTLEPASS = ("level", "exp", "exp_total", "missing_tasks", "missing_rewards")
METRICS = ("daily_points", "weekly_points", *RESOURCES,
           *("battlepass_" + key for key in BATTLEPASS))
OPERATIONS = {"daily_activity": "observe_claim", "weekly_activity": "observe_claim",
              "mail_rewards": "claim", "sign_in": "claim", "battle_pass": "observe_claim",
              "battle_pass_collect": "observe_claim", "monthly_card": "claim",
              "home_collection": "collect", "home_maintenance": "collect",
              "home_orders": "trade", "home_trade": "trade", "crisis": "combat",
              "home_food": "feed", "home_farm": "seed", "home_production": "produce"}
TTL_SECONDS = 24 * 60 * 60
CLI_ACTIONS = ("all", "daily", "weekly", "start", "stop-game", "restart-game",
               "map-round-trip", "activity", "mail", "home", "battle-pass")
HOOK_ACTIONS = {"restart-device": "RestartDevice", "stop-device": "StopDevice"}
CONTROL_ACTIONS = (*CLI_ACTIONS, *HOOK_ACTIONS, "schedule", "unattended24h")
COMMAND_TYPES = {**{key: "routine" for key in ("all", "daily", "weekly", "schedule")},
                 **{key: "lifecycle" for key in ("start", "stop-game", "restart-game", "RestartDevice", "StopDevice")},
                 "activity": "observe_claim", "mail": "claim", "home": "collect_trade",
                 "battle-pass": "observe_claim", "map-round-trip": "navigation"}
ACTIVE = {"starting", "running", "stopping"}
SENSITIVE = re.compile(
    r"password|passwd|secret|token|authorization|cookie|otp|phone|mobile|login|"
    r"\b(?:sms|email|account|uid)\b|密码|口令|验证码|手机号|手机号码|登录|令牌|账号|邮箱", re.I)


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def serial_value(value):
    if not re.fullmatch(r"127\.0\.0\.1:[1-9][0-9]{0,4}", value or ""):
        raise ValueError("An explicit loopback APC serial is required")
    if int(value.rsplit(":", 1)[1]) > 65535:
        raise ValueError("Invalid APC port")
    return value


def timestamp(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.timestamp() if parsed.tzinfo else None
    except (ValueError, TypeError, AttributeError, OverflowError):
        return None


def number(value):
    try:
        return value if type(value) in (float, int) and math.isfinite(value) and value >= 0 else None
    except OverflowError:
        return None


def safe_code(value):
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,79}", value) else None


def redact(line):
    line = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", str(line))
    if (SENSITIVE.search(line) or re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", line)
            or re.search(r"screenshot|data:image|base64|https?://|\.(png|jpe?g|webp)\b|截图", line, re.I)):
        return "[敏感日志已隐藏]"
    line = re.sub(r"(?<!\d)(?:\+?\d[ -]?){7,}(?!\d)", "[已隐藏]", line)
    return "".join(c for c in line if c in "\t " or ord(c) >= 32)[:1000]


def read_json(path, default=None):
    try:
        if path.is_symlink() or path.stat().st_size > 8_000_000:
            return default
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError):
        return default


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as out:
            name = out.name
            json.dump(value, out, ensure_ascii=True, allow_nan=False)
            out.flush()
            os.fsync(out.fileno())
        os.replace(name, path)
    finally:
        if name and os.path.exists(name):
            os.unlink(name)


def append_event(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as out:
        out.write(json.dumps(value, ensure_ascii=True, allow_nan=False) + "\n")
        out.flush()
        os.fsync(out.fileno())


def tail_lines(path, limit=120, max_bytes=128_000):
    try:
        if path.is_symlink():
            return []
        with path.open("rb") as inp:
            size = inp.seek(0, 2)
            inp.seek(max(0, size - max_bytes))
            if size > max_bytes:
                inp.readline()
            return inp.read(max_bytes).decode("utf-8", errors="replace").splitlines()[-limit:]
    except OSError:
        return []


@contextmanager
def file_lock(path, *, blocking=True):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(fd, "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        yield


def proc_identity(pid):
    """PID reuse and reboot must never authorize a signal to another process."""
    try:
        if type(pid) is not int or pid <= 1:
            return None
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        if fields[0] == "Z":
            return None
        return {"pid": pid, "start": fields[19], "pgid": int(fields[2]),
                "boot": Path("/proc/sys/kernel/random/boot_id").read_text().strip()}
    except (OSError, IndexError, ValueError):
        return None


def alive(identity):
    return bool(isinstance(identity, dict) and identity and proc_identity(identity.get("pid")) == identity)


def group_alive(identity):
    """Keep ownership after the leader exits while its session still has children."""
    if not isinstance(identity, dict) or identity.get("pgid") != identity.get("pid"):
        return False
    pid = identity.get("pid")
    if type(pid) is not int or pid <= 1:
        return False
    leader = proc_identity(pid)
    if leader:
        return leader == identity
    try:
        if Path("/proc/sys/kernel/random/boot_id").read_text().strip() != identity["boot"]:
            return False
        for path in Path("/proc").glob("[0-9]*/stat"):
            try:
                fields = path.read_text().rsplit(")", 1)[1].split()
                if (fields[0] != "Z" and int(fields[2]) == pid and int(fields[3]) == pid
                        and int(fields[19]) >= int(identity["start"])):
                    return True
            except (OSError, IndexError, ValueError):
                continue
    except (OSError, KeyError, ValueError):
        pass
    return False


def signal_owned(identity, sig):
    if group_alive(identity):
        try:
            os.killpg(identity["pgid"], sig)
            return True
        except ProcessLookupError:
            pass
    return False


class Conflict(Exception):
    pass


class Supervisor:
    def __init__(self, root, serial, allow_control=False, ttl_seconds=TTL_SECONDS):
        self.root, self.serial = Path(root).resolve(), serial_value(serial)
        self.allow_control = allow_control
        self.ttl_seconds = ttl_seconds
        self.directory = self.root / "runs" / "dashboard" / self.serial.replace(":", "-")
        self.state_path = self.directory / "state.json"
        self.history_path = self.directory / "history.jsonl"
        self.control_lock = self.directory / "control.lock"
        self.stop_path = self.directory / "stop.json"

    def device_busy(self):
        # Probe the exact CLI/ledger locks, never acquire a different device's lock.
        paths = [self.root / "runs" / (self.serial.replace(":", "-") + ".lock"),
                 self.root / "config" / f"apc_{self.serial.rsplit(':', 1)[1]}.routine.lock"]
        for path in paths:
            try:
                with path.open("rb") as lock:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        return True
            except FileNotFoundError:
                continue
            except OSError:
                return True
        return False

    def _read_state(self):
        state = read_json(self.state_path, {})
        return state if isinstance(state, dict) and state.get("serial") == self.serial else {}

    def _save(self, state, *, event=False):
        atomic_json(self.state_path, state)
        if event:
            append_event(self.history_path, {key: state.get(key) for key in
                         ("serial", "mode", "status", "started_at", "ended_at", "reason", "exit_code")})

    def _state(self):
        state = self._read_state()
        if state.get("status") in ACTIVE and not alive(state.get("supervisor")):
            if group_alive(state.get("worker")):
                state.update(reason="supervisor_lost")
            else:
                state.update(status="exited", ended_at=utcnow(), reason="process_disappeared")
                self._save(state, event=True)
        return state

    def status(self):
        # A brand-new read-only dashboard does not create control state.
        if not self.state_path.exists():
            state = {}
        else:
            with file_lock(self.control_lock):
                state = self._state()
        owned = state.get("status") in ACTIVE
        return {**{key: state.get(key) for key in
                   ("status", "mode", "started_at", "ended_at", "reason", "exit_code",
                    "stop_requested_at", "expires_at")},
                "status": state.get("status", "stopped"), "owned": owned,
                "pid": (state.get("worker") or {}).get("pid") if group_alive(state.get("worker")) else None,
                "supervisor_pid": (state.get("supervisor") or {}).get("pid") if alive(state.get("supervisor")) else None,
                "external_busy": self.device_busy() and not owned,
                "control_enabled": self.allow_control}

    def command(self, mode):
        command = [str(self.root / "run"), "--serial", self.serial]
        if mode in ("schedule", "unattended24h"):
            return [*command, "schedule", "--forever"]
        if mode in HOOK_ACTIONS:
            return [str(self.root / ".venv/bin/python"), str(ROOT / "dashboard.py"),
                    "--root", str(self.root), "--serial", self.serial, "--hook", HOOK_ACTIONS[mode]]
        if mode not in CLI_ACTIONS:
            raise ValueError("Invalid action")
        return [*command, mode]

    def start(self, mode):
        if not self.allow_control:
            raise PermissionError("controls_disabled")
        self.command(mode)
        with file_lock(self.control_lock):
            state = self._state()
            if state.get("status") in ACTIVE or self.device_busy():
                raise Conflict("worker_busy")
            if not (self.root / ".venv/bin/python").is_file() or not (self.root / "run").is_file():
                raise Conflict("worker_environment_missing")
            token = secrets.token_hex(24)
            state = dict(serial=self.serial, token=token, mode=mode, status="starting",
                         reason="start_requested", started_at=utcnow(), worker=None,
                         expires_at=None if mode == "schedule" else
                         datetime.fromtimestamp(time.time() + self.ttl_seconds, timezone.utc).isoformat())
            self._save(state)
            try:
                child = subprocess.Popen(
                    [str(self.root / ".venv/bin/python"), str(ROOT / "dashboard.py"),
                     "--root", str(self.root), "--serial", self.serial, "--supervise", token],
                    cwd=self.root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, start_new_session=True,
                    env={**os.environ, "APC_SERIAL": self.serial}, close_fds=True)
                state["supervisor"] = proc_identity(child.pid)
                self._save(state, event=True)
                # Reap only our monitor; it remains independent of HTTP server lifetime.
                threading.Thread(target=child.wait, daemon=True).start()
            except OSError:
                state.update(status="failed", reason="supervisor_launch_failed", ended_at=utcnow())
                self._save(state, event=True)
                raise Conflict("supervisor_launch_failed") from None
        return self.status()

    def stop(self):
        if not self.allow_control:
            raise PermissionError("controls_disabled")
        with file_lock(self.control_lock):
            state = self._state()
            if state.get("status") not in ACTIVE:
                raise Conflict("no_owned_worker")
            state.update(status="stopping", reason="stop_requested", stop_requested_at=utcnow())
            atomic_json(self.stop_path, {"token": state["token"]})
            self._save(state, event=True)
            if not alive(state.get("supervisor")):
                try:
                    monitor = subprocess.Popen(
                        [str(self.root / ".venv/bin/python"), str(ROOT / "dashboard.py"),
                         "--root", str(self.root), "--serial", self.serial, "--reap", state["token"]],
                        cwd=self.root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
                    state["supervisor"] = proc_identity(monitor.pid)
                    self._save(state)
                    threading.Thread(target=monitor.wait, daemon=True).start()
                except OSError:
                    raise Conflict("supervisor_launch_failed") from None
        return {"status": "stopping"}

    def reap(self, token):
        with file_lock(self.directory / "owner.lock"):
            with file_lock(self.control_lock):
                state = self._read_state()
                if state.get("token") != token or state.get("status") != "stopping":
                    return
            self._bounded_stop(state.get("worker"))
            with file_lock(self.control_lock):
                current = self._read_state()
                if current.get("token") == token:
                    current.update(status="exited", reason="stopped", ended_at=utcnow())
                    self._save(current, event=True)

    @staticmethod
    def _bounded_stop(identity):
        for sig, timeout in ((signal.SIGINT, 10), (signal.SIGTERM, 5), (signal.SIGKILL, 2)):
            if not signal_owned(identity, sig):
                return
            deadline = time.monotonic() + timeout
            while group_alive(identity) and time.monotonic() < deadline:
                time.sleep(.1)

    def supervise(self, token):
        with file_lock(self.directory / "owner.lock", blocking=False):
            self._supervise(token)

    def _supervise(self, token):
        child = None
        state = None
        stopped = False
        reason = "worker_exited"
        shutdown = threading.Event()
        handlers = {}
        if threading.current_thread() is threading.main_thread():
            for sig in (signal.SIGINT, signal.SIGTERM):
                handlers[sig] = signal.signal(sig, lambda *_: shutdown.set())
        try:
            with file_lock(self.control_lock):
                state = self._read_state()
                # Only the unclaimed launch request may create a worker. Durable
                # ownership must not turn a monitor restart into a second launch.
                if (state.get("token") != token or state.get("status") not in ACTIVE
                        or state.get("worker") is not None or state.get("status") == "running"):
                    state = None
                    return
                if state.get("status") == "stopping" or read_json(self.stop_path, {}).get("token") == token:
                    reason = "stopped_before_start"
                    return
                expires = None
                if state.get("mode") != "schedule":
                    expires = timestamp(state.get("expires_at"))
                    if expires is None:
                        expires = (timestamp(state.get("started_at")) or time.time()) + self.ttl_seconds
                state["expires_at"] = datetime.fromtimestamp(expires, timezone.utc).isoformat() if expires is not None else None
                deadline = time.monotonic() + max(0, expires - time.time()) if expires is not None else None
                if expires is not None and time.time() >= expires:
                    reason = "ttl_expired"
                    return
                if self.device_busy():
                    reason = "worker_busy"
                    return
                child = subprocess.Popen(self.command(state["mode"]), cwd=self.root,
                                         env={**os.environ, "APC_SERIAL": self.serial, "PYTHONUNBUFFERED": "1"},
                                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, start_new_session=True, close_fds=True)
                state.update(worker=proc_identity(child.pid), status="running", reason="worker_started")
                self._save(state, event=True)
            log_thread = threading.Thread(target=self._capture_log, args=(child.stdout,), daemon=True)
            log_thread.start()
            while child.poll() is None:
                expired = deadline is not None and (time.monotonic() >= deadline or time.time() >= expires)
                if read_json(self.stop_path, {}).get("token") == token or shutdown.is_set() or expired:
                    stopped = True
                    reason = "ttl_expired" if expired else "stopped"
                    with file_lock(self.control_lock):
                        current = self._read_state()
                        current.update(status="stopping", reason=reason)
                        self._save(current, event=True)
                    self._bounded_stop(state["worker"])
                    break
                time.sleep(.25)
            child.wait(timeout=3)
            log_thread.join(timeout=2)
            if not stopped:
                reason = "worker_exited" if child.returncode == 0 else "worker_failed"
        except Exception:
            reason = "supervisor_error"
            if child is not None and state:
                self._bounded_stop(state.get("worker"))
                try:
                    child.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if child is not None and state:
                self._bounded_stop(state.get("worker"))
            for sig, handler in handlers.items():
                signal.signal(sig, handler)
            if state and state.get("token") == token:
                with file_lock(self.control_lock):
                    current = self._read_state()
                    if current.get("token") == token:
                        current.update(status="exited", ended_at=utcnow(), reason=reason,
                                       exit_code=child.returncode if child else None)
                        self._save(current, event=True)

    def _capture_log(self, stream):
        path = self.directory / "worker.log"
        with stream:
            while line := stream.readline(65536):
                oversized = len(line) > 4000
                while len(line) == 65536 and not line.endswith(b"\n"):
                    line = stream.readline(65536)
                clean = "[超长日志已隐藏]" if oversized else redact(line.decode("utf-8", errors="replace"))
                # Never persist unfiltered worker output or phone/login data.
                if path.exists() and path.stat().st_size > 2_000_000:
                    os.replace(path, self.directory / "worker.previous.log")
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
                with os.fdopen(fd, "a", encoding="utf-8") as out:
                    out.write(clean + "\n")


def run_once(root, serial, kind):
    """Private compatibility entry point; execute the same public APC CLI."""
    command = Supervisor(root, serial).command(kind)
    try:
        result = subprocess.run(command, cwd=root,
                                env={**os.environ, "APC_SERIAL": serial},
                                stdin=subprocess.DEVNULL, check=False)
        return result.returncode
    except OSError:
        return 127


def run_hook(root, serial, task):
    """Use the scheduler's lifecycle contract, including explicit unsupported results."""
    if task not in HOOK_ACTIONS.values():
        raise ValueError("Invalid hook")
    os.environ["APC_SERIAL"] = serial
    result = {"serial": serial, "command": task, "ok": False, "time": utcnow()}
    try:
        with file_lock(root / "runs" / (serial.replace(":", "-") + ".lock"), blocking=False):
            from alasio.ext.env import set_project_root
            set_project_root(str(root))
            from module.main import Scheduler
            report = Scheduler("apc_" + serial.rsplit(":", 1)[1]).run_once(task)
            result.update(ok=report.get("ok") is True, lifecycle=report)
    except (Exception, KeyboardInterrupt) as exc:
        result["error_type"] = type(exc).__name__
        try:
            result["failure"] = json.loads(str(exc))
        except ValueError:
            result["reason"] = "lifecycle_error"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S-%fZ")
    atomic_json(root / "runs" / (stamp + "-dashboard.json"), result)
    return 0 if result["ok"] else 1


def config_stages():
    # Generated from combat.stage_registry; HTTP threads never import device code.
    return read_json(ROOT / "module/config/routine/native_auto_stages.json", {})


def config_fields(stages=None):
    """Use generated UI metadata; device identity and secrets are never editable here."""
    stages = config_stages() if stages is None else stages
    stage_groups = {spec["config_group"]: stage_id for stage_id, spec in stages.items()}
    fields = {}
    for nav in ("routine", "map"):
        document = read_json(ROOT / "module/config" / nav / (nav + "_config.json"), {})
        for card in document.values():
            for group in ("Scheduler", "RoutineSettings", "HomeFood", "HomeFarm", "HomeProduction", "MapSettings", *stage_groups):
                for arg, spec in card.get(group, {}).items():
                    if arg == "Serial":
                        continue
                    field = {key: spec[key] for key in ("task", "group", "arg", "dt", "option", "ge", "le") if key in spec}
                    if group in stage_groups:
                        field["stage_id"] = stage_groups[group]
                    fields[(field["task"], group, arg)] = field
    return list(fields.values())


def validate_config_changes(changes, stages=None):
    stages = config_stages() if stages is None else stages
    allowed = {(f["task"], f["group"], f["arg"]): f for f in config_fields(stages)}
    if not isinstance(changes, list) or not 1 <= len(changes) <= len(allowed):
        raise ValueError("invalid_config")
    seen = set()
    for item in changes:
        if not isinstance(item, dict) or set(item) != {"task", "group", "arg", "value"}:
            raise ValueError("invalid_config")
        if any(not isinstance(item[k], str) for k in ("task", "group", "arg")):
            raise ValueError("invalid_config")
        key = (item["task"], item["group"], item["arg"])
        if key not in allowed or key in seen:
            raise ValueError("invalid_config")
        seen.add(key)
        spec, value = allowed[key], item["value"]
        kind = spec["dt"]
        valid = ((kind in ("enable", "checkbox") and type(value) is bool)
                 or (kind == "input-int" and type(value) is int
                     and spec.get("ge", value) <= value <= spec.get("le", value))
                 or (kind == "select" and any(type(value) is type(option) and value == option
                                              for option in spec.get("option", [])))
                 or (kind == "datetime" and timestamp(value) is not None))
        if not valid:
            raise ValueError("invalid_config")
        stage = stages.get(spec.get("stage_id"))
        if stage is not None:
            if item["arg"] == "Enabled" and value is True and not stage.get("supported", False):
                raise ValueError("stage_unavailable")
            if item["arg"] == "Difficulty" and value not in stage.get("supported_difficulties", []):
                raise ValueError("invalid_config")
            if item["arg"] == "Multiplier" and value not in stage.get("supported_multipliers", []):
                raise ValueError("invalid_config")
    return changes


def framework_config(root, serial, changes=None):
    """Executed in a short-lived process, never alongside a device in HTTP threads."""
    from alasio.ext.env import set_project_root
    set_project_root(str(root))
    from alasio.config.entry.model import ConfigSetEvent

    from module.combat import stage_registry
    from module.config.config import Config
    stages = stage_registry()
    config = Config("apc_" + serial.rsplit(":", 1)[1])
    if changes is not None:
        validate_config_changes(changes, stages)
        success, _ = config.mod.config_batch_set(config.config_name,
            [ConfigSetEvent(**item) for item in changes], post_edit=True)
        if not success:
            raise ValueError("config_rejected")
        config.release()
        config.config_cache()
    fields = config_fields(stages)
    for field in fields:
        value = config.cross_get(field["task"], field["group"], field["arg"])
        field["value"] = value.isoformat() if isinstance(value, datetime) else value
    return {"serial": serial, "fields": fields, "stages": stages}


class FrameworkConfig:
    def __init__(self, root, serial):
        self.root, self.serial = Path(root), serial
        self.lock = threading.Lock()
        self.cached, self.cached_at = None, 0

    def request(self, changes=None):
        if changes is not None:
            validate_config_changes(changes)
        with self.lock:
            if changes is None and self.cached is not None and time.monotonic() - self.cached_at < 5:
                return self.cached
            try:
                result = subprocess.run(
                    [str(self.root / ".venv/bin/python"), str(ROOT / "dashboard.py"),
                     "--root", str(self.root), "--serial", self.serial, "--config-io"],
                    input=json.dumps({"changes": changes}), text=True, capture_output=True,
                    timeout=15, cwd=self.root, check=False)
                # The framework may print initialization logs before this final JSON line.
                payload = json.loads(result.stdout.splitlines()[-1])
                if payload.get("error") == "config_rejected" and changes is not None:
                    raise ValueError("config_rejected")
                if result.returncode or "fields" not in payload:
                    raise Conflict("config_unavailable")
            except (OSError, subprocess.TimeoutExpired, IndexError, json.JSONDecodeError):
                raise Conflict("config_unavailable") from None
            self.cached, self.cached_at = payload, time.monotonic()
            return payload


def period_for(kind, instant):
    day = (instant.astimezone(ZoneInfo("Asia/Shanghai")) - timedelta(hours=4)).date()
    if kind == "weekly":
        day -= timedelta(days=day.weekday())
    return day.isoformat()


def report_nodes(value, kind=None, depth=0):
    """Only descend documented report containers, never arbitrary OCR/log payloads."""
    if depth > 8:
        return
    if isinstance(value, list):
        for child in value[:200]:
            yield from report_nodes(child, kind, depth + 1)
    elif isinstance(value, dict):
        kind = value.get("kind") if value.get("kind") in tuple(TASKS) else kind
        if value.get("task") in TASKS.values():
            kind = next(k for k, v in TASKS.items() if v == value["task"])
        if kind and any(key in value for key in ("final_points", "results", "points", "required")):
            yield kind, value
        for key in ("schedule", "routine", "routines", "report", "failure", "last_run", "runs"):
            if key in value:
                yield from report_nodes(value[key], kind, depth + 1)
        results = value.get("results")
        if isinstance(results, dict):
            for key, child in results.items():
                child_kind = next((k for k, v in TASKS.items() if key in (k, v)), kind)
                yield from report_nodes(child, child_kind, depth + 1)
        for child_kind in TASKS:
            if isinstance(value.get(child_kind), dict):
                yield from report_nodes(value[child_kind], child_kind, depth + 1)


def verified_action(result):
    return (isinstance(result, dict) and result.get("completed") is True
            and result.get("verified") is True and isinstance(result.get("evidence"), (dict, list))
            and bool(result["evidence"]) and isinstance(result.get("task"), str))


def operation_rows(report):
    """Expose operation kinds without exposing the underlying OCR evidence."""
    if not isinstance(report, dict):
        return []
    rows = []
    results = report.get("results")
    if isinstance(results, list):
        for result in results[:100]:
            if not isinstance(result, dict) or not isinstance(result.get("task"), str):
                continue
            task = safe_code(result["task"])
            if task is None:
                continue
            rows.append({"task": task, "type": OPERATIONS.get(task, "unknown"),
                         "completed": verified_action(result),
                         "verified": result.get("verified") is True})
            if task in {"home_food", "home_farm", "home_production"}:
                native = result.get("evidence")
                native = native.get("actor", native) if isinstance(native, dict) else {}
                if not isinstance(native, dict):
                    continue
                pending = native.get("pending", [])
                reasons = [safe_code(item.get("reason")) for item in pending if isinstance(item, dict)] \
                    if isinstance(pending, list) else []
                reason = next((value for value in reasons if value), safe_code(native.get("reason")))
                step_complete = (native.get("ok") is True and native.get("completed") is True
                                 and native.get("verified") is True and native.get("uncertain") is None)
                status = ("waiting_next_run" if step_complete else
                          "waiting_material" if reason in {"insufficient_owned_materials", "material_reserve"}
                          else safe_code(native.get("status")))
                rows[-1].update(step_completed=step_complete, status=status, reason=reason,
                                next_run=native.get("next_run") if timestamp(native.get("next_run")) else None)
    elif isinstance(results, dict):
        for child in list(results.values())[:20]:
            rows.extend(operation_rows(child))
    return rows


class DashboardData:
    def __init__(self, root, supervisor, config=None):
        self.root, self.supervisor = Path(root).resolve(), supervisor
        self.serial = supervisor.serial
        self.cache_at, self.cache = 0, None
        self.lock = threading.Lock()
        self.warnings = []
        self.config = config

    def ledger(self):
        path = self.root / "config" / f"apc_{self.serial.rsplit(':', 1)[1]}.routine.sqlite3"
        rows = []
        if not path.exists() or path.is_symlink():
            return rows
        try:
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=.2)) as db:
                db.row_factory = sqlite3.Row
                for row in db.execute("SELECT task,period,status,attempts,progress,report,next_run FROM routine "
                                      "WHERE serial=? ORDER BY period DESC LIMIT 100", (self.serial,)):
                    try:
                        item = dict(row)
                        item.update(report=json.loads(row["report"]), progress=json.loads(row["progress"]))
                        if isinstance(item["report"], dict) and isinstance(item["progress"], dict):
                            rows.append(item)
                    except (TypeError, ValueError):
                        continue
        except sqlite3.Error:
            self.warnings.append("ledger_unavailable")
        return rows

    def queue(self):
        if self.config is not None:
            try:
                settings = {}
                for field in self.config.request()["fields"]:
                    if field["group"] == "Scheduler":
                        settings.setdefault(field["task"], {})[field["arg"]] = field["value"]
                return [{"task": task, "time": values["NextRun"], "enabled": values.get("Enable") is True,
                         "source": "queue"} for task, values in settings.items()
                        if timestamp(values.get("NextRun")) is not None]
            except Conflict:
                self.warnings.append("config_unavailable")
        path = self.root / "config" / f"apc_{self.serial.rsplit(':', 1)[1]}.db"
        if not path.exists() or path.is_symlink():
            return []
        try:
            from msgspec import msgpack
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=.2)) as db:
                rows = db.execute('SELECT task,value FROM config WHERE "group"=?', ("Scheduler",)).fetchall()
            queue = []
            for task, value in rows:
                try:
                    settings = msgpack.decode(value)
                    if not isinstance(settings, dict):
                        continue
                    at = settings.get("NextRun")
                    at = at.isoformat() if isinstance(at, datetime) else at
                    if safe_code(task) and timestamp(at) is not None:
                        queue.append({"task": task, "time": at, "enabled": settings.get("Enable") is not False,
                                      "source": "queue"})
                except (ValueError, TypeError):
                    continue
            return queue
        except (ImportError, sqlite3.Error):
            self.warnings.append("queue_unavailable")
            return []

    def metrics(self):
        events = []
        for line in tail_lines(self.root / "runs/metrics.jsonl", limit=3000, max_bytes=1_500_000):
            try:
                event = json.loads(line)
                if not isinstance(event, dict) or event.get("serial") != self.serial:
                    continue
                at = timestamp(event.get("time"))
                if at is None or at > time.time() + 300 or not isinstance(event.get("values"), dict):
                    continue
                values = {key: number(value) for key, value in event["values"].items() if key in METRICS}
                values = {key: value for key, value in values.items() if value is not None}
                if values and safe_code(event.get("kind")):
                    events.append({"time": event["time"], "kind": safe_code(event.get("kind")), "values": values})
            except (ValueError, TypeError):
                continue
        return sorted(events, key=lambda e: timestamp(e["time"]))[-600:]

    def runs(self):
        records = []
        try:
            paths = sorted((self.root / "runs").glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            return records
        for path in paths[:200]:
            report = read_json(path)
            if isinstance(report, dict) and report.get("serial") == self.serial:
                try:
                    at = timestamp(report.get("time")) or path.stat().st_mtime
                    records.append((datetime.fromtimestamp(at, timezone.utc).isoformat(), report))
                except (OSError, ValueError, OverflowError):
                    continue
        return sorted(records, key=lambda pair: pair[0], reverse=True)

    @staticmethod
    def observed_resources(report):
        """Read only the documented matched home-page numeric observations."""
        values = {}
        actions = report.get("results", [])
        if not isinstance(actions, list):
            return values
        for action in actions:
            if not isinstance(action, dict) or action.get("task") not in (
                    "home_collection", "home_maintenance", "home_orders", "home_trade",
                    "home_food", "home_farm", "home_production"):
                continue
            evidence = action.get("evidence")
            if not isinstance(evidence, dict):
                continue
            evidence = evidence.get("actor", evidence)
            if not isinstance(evidence, dict):
                continue
            evidence = evidence.get("evidence", evidence)
            if not isinstance(evidence, dict) or not isinstance(evidence.get("states"), list):
                continue
            for state in evidence["states"]:
                if not isinstance(state, dict) or state.get("reason") != "matched":
                    continue
                if (state.get("page") == "home_orders" and not state.get("issues")
                        and number(state.get("coins")) is not None):
                    values["coins"] = state["coins"]
                food = state.get("food")
                if (state.get("page") == "home_hub" and isinstance(food, list) and len(food) == 2
                        and number(food[0]) is not None and number(food[1]) is not None and food[0] <= food[1]):
                    values["food"] = food[0]
        return values

    @staticmethod
    def routine_summary(kind, report, row, at, source):
        actions = list((row or {}).get("progress", {}).values())
        actions += list(report.get("results", [])) if isinstance(report.get("results"), list) else []
        actions = list({r["task"]: r for r in actions
                        if isinstance(r, dict) and isinstance(r.get("task"), str)}.values())
        verified = {r["task"] for r in actions if verified_action(r)}
        evidence = next((r.get("evidence") for r in actions if isinstance(r, dict)
                         and r.get("task") == kind + "_activity" and isinstance(r.get("evidence"), dict)), {})
        if report.get("action") == kind + "_activity" and isinstance(report.get("evidence"), dict):
            evidence = report["evidence"]
        points = report.get("final_points", report.get("points", evidence.get("points")))
        if not isinstance(points, dict) or points.get("verified") is not True:
            points = {}
        rewards = evidence.get("rewards", report.get("rewards"))
        claimed = None
        total = None
        if isinstance(rewards, list) and rewards:
            # Unknown reward states cannot be counted as known unclaimed rewards.
            known = [r for r in rewards if isinstance(r, dict) and r.get("verified") is True
                     and r.get("state") in ("claimed", "locked", "claimable") and r.get("evidence")]
            if (len(known) == len(rewards) and all(number(r.get("threshold")) is not None for r in known)
                    and len({r.get("threshold") for r in known}) == len(known)):
                claimed = sum(r["state"] == "claimed" for r in known)
                total = len(known)
        required = report.get("required")
        complete = (report.get("completed") is True and report.get("ok") is True
                    and isinstance(required, list) and bool(required)
                    and all(isinstance(name, str) and name in verified for name in required))
        period = (row or {}).get("period", report.get("period"))
        period = period if isinstance(period, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", period) else None
        return {"kind": kind, "period": period,
                "points": number(points.get("current")), "target": number(points.get("total")),
                "claimed": claimed, "claim_total": total,
                "verified_actions": len(verified) if actions else None,
                "required_actions": len(required) if isinstance(required, list) else None,
                "completed": complete, "status": safe_code((row or {}).get("status", report.get("status"))),
                "reason": safe_code(report.get("reason")), "attempts": (row or {}).get("attempts"),
                "next_run": (row or {}).get("next_run", report.get("next_run")),
                "time": at, "source": source, "operations": operation_rows({"results": actions})}

    def snapshot(self):
        with self.lock:
            if self.cache is None or time.monotonic() - self.cache_at >= 4:
                self.cache = self._read()
                self.cache_at = time.monotonic()
            return {**self.cache, "supervisor": self.supervisor.status(), "server_time": utcnow()}

    def _read(self):
        self.warnings = []
        rows, runs, events = self.ledger(), self.runs(), self.metrics()
        summaries = {}
        for kind, task in TASKS.items():
            row = next((r for r in rows if r["task"] == task), None)
            candidate = None
            for at, run in runs:
                hint = run.get("command") if run.get("command") in tuple(TASKS) else None
                found = [report for k, report in report_nodes(run, hint) if k == kind]
                if found:
                    candidate = (at, found[-1])
                    break
            if row and (not candidate or row["period"] >= (candidate[1].get("period") or "")):
                summaries[kind] = self.routine_summary(kind, row["report"], row, None, "ledger")
            elif candidate:
                summaries[kind] = self.routine_summary(kind, candidate[1], None, candidate[0], "run")
            else:
                summaries[kind] = self.routine_summary(kind, {}, None, None, None)
        counters = {key: {"value": None, "time": None, "status": "pending", "source": None} for key in RESOURCES}
        observations = []
        for at, run in reversed(runs):
            hint = run.get("command") if run.get("command") in tuple(TASKS) else None
            for _kind, report in report_nodes(run, hint):
                observations.append((at, "run", self.observed_resources(report)))
        for row in reversed(rows):
            report = {"results": [*row["progress"].values(), *(
                row["report"].get("results", []) if isinstance(row["report"].get("results"), list) else [])]}
            for key, value in self.observed_resources(report).items():
                counters[key] = {"value": value, "time": None, "status": "observed", "source": "ledger"}
        observations.extend((event["time"], "metrics", event["values"]) for event in events)
        for at, source, values in sorted(observations, key=lambda item: timestamp(item[0])):
            for key in RESOURCES:
                if key in values:
                    counters[key] = {"value": values[key], "time": at, "status": "observed", "source": source}
        battlepass = {key: {"value": None, "time": None, "status": "pending"} for key in BATTLEPASS}
        for event in events:
            for key, value in event["values"].items():
                if key.endswith("_points"):
                    kind = key.split("_")[0]
                    summary = summaries[kind]
                    event_period = period_for(kind, datetime.fromtimestamp(timestamp(event["time"]), timezone.utc))
                    if (not summary["period"] or event_period >= summary["period"]) and (
                            not summary["time"] or timestamp(event["time"]) >= timestamp(summary["time"])):
                        if summary["period"] != event_period:
                            summaries[kind] = summary = self.routine_summary(kind, {}, None, None, None)
                        summary.update(points=value, time=event["time"], period=event_period, source="metrics")
                elif key.startswith("battlepass_"):
                    name = key.removeprefix("battlepass_")
                    if name in battlepass:
                        battlepass[name] = {"value": value, "time": event["time"], "status": "observed"}
        recent = []
        for at, run in runs[:20]:
            inner = next((run[k] for k in ("failure", "routine", "report", "schedule", "walk", "lifecycle")
                          if isinstance(run.get(k), dict)), run)
            receipts = [inner]
            if run.get("command") in ("home", "activity"):
                receipts = [value for key, value in inner.items()
                            if key in ("maintenance", "orders", "daily", "weekly") and isinstance(value, dict)]
            if isinstance(run.get("routines"), list):
                receipts = [r for r in run["routines"] if isinstance(r, dict)]
            failed = next((r for r in receipts if r.get("ok") is False), None)
            if failed is not None:
                inner = failed
            operations = []
            hint = run.get("command") if run.get("command") in tuple(TASKS) else None
            for _kind, report in report_nodes(run, hint):
                operations.extend(operation_rows(report))
            command = safe_code(run.get("command"))
            recent.append({"time": at, "command": command, "ok": run.get("ok") is True and failed is None,
                           "type": COMMAND_TYPES.get(command, "unknown"),
                           "reason": safe_code(inner.get("reason", run.get("reason", run.get("error_type")))),
                           "operations": operations[:100]})
        now = datetime.now(timezone.utc)
        for kind, summary in summaries.items():
            summary["historical"] = summary["period"] != period_for(kind, now)
            if not timestamp(summary.get("next_run")):
                summary["next_run"] = None
        queue = {item["task"]: item for item in self.queue()}
        for kind, summary in summaries.items():
            if summary["next_run"]:
                task = TASKS[kind]
                if task not in queue or queue[task]["enabled"]:
                    queue[task] = {"task": task, "time": summary["next_run"], "source": "ledger", "enabled": True}
        due = sorted((item for item in queue.values() if item["enabled"]), key=lambda item: timestamp(item["time"]))
        history = []
        for line in tail_lines(self.supervisor.history_path, 30):
            try:
                item = json.loads(line)
                if isinstance(item, dict):
                    history.append({key: item.get(key) for key in
                                    ("mode", "status", "started_at", "ended_at", "reason", "exit_code")})
            except ValueError:
                continue
        logs = []
        # Never browse Android/logcat, screenshots, general host logs or config secrets.
        paths = [self.supervisor.directory / "worker.log"]
        for path in paths:
            logs.extend({"source": path.name, "text": redact(line)} for line in tail_lines(path, 60))
        return {"serial": self.serial, "routines": summaries, "resources": counters,
                "battlepass": battlepass,
                "metrics": events, "last_run": recent[0]["time"] if recent else None,
                "queue": due,
                "next_run": due[0]["time"] if due else None, "next_task": due[0] if due else None,
                "recent_runs": recent, "history": history[::-1], "logs": logs[-100:], "warnings": self.warnings}


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, root, serial, allow_control=False):
        if address[0] != "127.0.0.1":
            raise ValueError("Dashboard must bind to 127.0.0.1")
        self.supervisor = Supervisor(root, serial, allow_control)
        self.config = FrameworkConfig(root, serial)
        self.data = DashboardData(root, self.supervisor, self.config)
        self.csrf = secrets.token_urlsafe(32)
        super().__init__(address, DashboardHandler)


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def reply(self, code, value, content_type="application/json; charset=utf-8"):
        body = json.dumps(value, ensure_ascii=True, allow_nan=False).encode() if isinstance(value, dict) else value
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; "
                         "img-src 'self'; connect-src 'self'; worker-src 'self'; manifest-src 'self'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def same_origin(self, post=False):
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        if len(self.headers.get_all("Host", [])) != 1 or host not in hosts:
            return False
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            return False
        if origin is not None and origin != "http://" + host:
            return False
        if post:
            token = self.headers.get("X-CSRF-Token", "")
            return (origin == "http://" + host and self.headers.get_content_type() == "application/json"
                    and token.isascii() and hmac.compare_digest(token, self.server.csrf))
        return True

    def do_GET(self):
        if not self.same_origin():
            return self.reply(403, {"error": "origin_rejected"})
        path = urlsplit(self.path).path
        if path == "/api/status":
            return self.reply(200, {**self.server.data.snapshot(), "csrf": self.server.csrf})
        if path == "/api/config":
            try:
                return self.reply(200, self.server.config.request())
            except Conflict as exc:
                return self.reply(503, {"error": str(exc)})
        assets = {"/": ("index.html", "text/html; charset=utf-8"),
                  "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                  "/style.css": ("style.css", "text/css; charset=utf-8"),
                  "/lucide.min.js": ("lucide.min.js", "text/javascript; charset=utf-8"),
                  "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
                  "/sw.js": ("sw.js", "text/javascript; charset=utf-8"),
                  "/icon-192.png": ("icon-192.png", "image/png"),
                  "/icon-512.png": ("icon-512.png", "image/png"),
                  "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png")}
        assets["/console-sc.woff"] = ("console-sc.woff", "font/woff")
        if path not in assets:
            return self.reply(404, {"error": "not_found"})
        filename, mime = assets[path]
        try:
            self.reply(200, (ROOT / "web" / filename).read_bytes(), mime)
        except OSError:
            self.reply(404, {"error": "asset_missing"})

    def do_POST(self):
        if not self.same_origin(post=True):
            return self.reply(403, {"error": "origin_rejected"})
        if self.path not in ("/api/control", "/api/config"):
            return self.reply(404, {"error": "not_found"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if (not 0 < size <= 16384 or self.headers.get("Transfer-Encoding")
                    or len(self.headers.get_all("Content-Length", [])) != 1):
                return self.reply(400, {"error": "invalid_body"})
            body = json.loads(self.rfile.read(size))
            if self.path == "/api/config":
                if not self.server.supervisor.allow_control:
                    raise PermissionError
                if not isinstance(body, dict) or set(body) != {"changes"}:
                    raise ValueError
                validate_config_changes(body["changes"])
                result = self.server.config.request(body["changes"])
                self.server.data.cache_at = 0
                return self.reply(200, {"ok": True, **result})
            if not isinstance(body, dict) or set(body) != {"action"}:
                raise ValueError
            action = body["action"]
            if action not in (*CONTROL_ACTIONS, "stop"):
                raise ValueError
            result = self.server.supervisor.stop() if action == "stop" else self.server.supervisor.start(action)
            self.reply(202, {"ok": True, "process": result})
        except PermissionError:
            self.reply(403, {"error": "controls_disabled"})
        except Conflict as exc:
            self.reply(409, {"error": str(exc)})
        except (ValueError, TypeError, UnicodeError):
            self.reply(400, {"error": "invalid_body"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", default=os.environ.get("APC_SERIAL", "127.0.0.1:15562"))
    parser.add_argument("--host", choices=["127.0.0.1"], default="127.0.0.1")
    parser.add_argument("--port", type=int, default=22467)
    parser.add_argument("--allow-control", action="store_true")
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    private = parser.add_mutually_exclusive_group()
    private.add_argument("--supervise", help=argparse.SUPPRESS)
    private.add_argument("--reap", help=argparse.SUPPRESS)
    private.add_argument("--once", choices=["daily", "weekly", "all"], help=argparse.SUPPRESS)
    private.add_argument("--hook", choices=list(HOOK_ACTIONS.values()), help=argparse.SUPPRESS)
    private.add_argument("--config-io", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        serial = serial_value(args.serial)
    except ValueError as exc:
        parser.error(str(exc))
    os.umask(0o077)
    root = args.root.resolve()
    if args.config_io:
        try:
            # Alasio initializes TextIO encodings; do not activate stdin's text decoder first.
            request = json.loads(sys.stdin.buffer.read(16385))
            result = framework_config(root, serial, request.get("changes"))
            print(json.dumps(result, ensure_ascii=True, allow_nan=False))
            return 0
        except ValueError:
            print(json.dumps({"error": "config_rejected"}))
            return 1
        except Exception:
            print(json.dumps({"error": "config_unavailable"}))
            return 1
    if args.hook:
        return run_hook(root, serial, args.hook)
    if args.supervise:
        Supervisor(root, serial).supervise(args.supervise)
        return 0
    if args.reap:
        Supervisor(root, serial).reap(args.reap)
        return 0
    if args.once:
        return run_once(root, serial, args.once)
    server = DashboardServer((args.host, args.port), root, serial, args.allow_control)
    print(f"APC dashboard: http://127.0.0.1:{server.server_address[1]} (controls={args.allow_control})", flush=True)
    try:
        server.serve_forever(poll_interval=.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
