"""Dashboard tests: temporary records, real framework config, and inert workers only."""
import http.client
import json
import os
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

import dashboard as d


SERIAL = "127.0.0.1:15562"


def wait_for(predicate, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(.05)
    raise AssertionError("Timed out waiting for isolated worker")


@pytest.fixture
def root(tmp_path):
    (tmp_path / ".venv").symlink_to(d.ROOT / ".venv", target_is_directory=True)
    (tmp_path / "run").write_text(
        f"#!{sys.executable}\n"
        "import signal, sys, time\n"
        "signal.signal(signal.SIGINT, lambda *_: sys.exit(0))\n"
        "signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))\n"
        "print('worker ready', flush=True)\n"
        "print('account=private@example.com', flush=True)\n"
        "time.sleep(60)\n")
    (tmp_path / "run").chmod(0o700)
    yield tmp_path
    sup = d.Supervisor(tmp_path, SERIAL, True)
    state = sup._read_state()
    for key in ("worker", "supervisor"):
        d.signal_owned(state.get(key), signal.SIGKILL)
    if state:
        wait_for(lambda: not d.group_alive(state.get("worker")) and not d.alive(state.get("supervisor")))


@pytest.fixture
def http_server(root):
    # This listener is ephemeral and cannot reach a real APC executable or device.
    server = d.DashboardServer(("127.0.0.1", 0), root, SERIAL, True)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .02})
    thread.start()
    yield server
    server.shutdown()
    server.server_close()
    thread.join(timeout=3)


def request(server, path="/api/status", method="GET", body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=20)
    args = {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{server.server_port}",
            "X-CSRF-Token": server.csrf}
    args.update(headers or {})
    if body is not None and not isinstance(body, (str, bytes)):
        body = json.dumps(body)
    conn.request(method, path, body=body, headers=args)
    response = conn.getresponse()
    result = response.status, dict(response.getheaders()), response.read()
    conn.close()
    return result


def event(root, values, *, serial=SERIAL, at=None, kind="resource"):
    d.append_event(root / "runs/metrics.jsonl", {
        "time": at or d.utcnow(), "serial": serial, "kind": kind, "values": values})


def completed_report(period=None):
    return {"kind": "daily", "period": period or d.period_for("daily", datetime.now(timezone.utc)),
            "ok": True, "completed": True, "reason": "verified", "required": ["daily_activity"],
            "final_points": {"current": 100, "total": 100, "verified": True},
            "results": [{"task": "daily_activity", "completed": True, "verified": True,
                         "evidence": {"points": {"current": 100, "total": 100, "verified": True}}}]}


def ledger(root, report, *, serial=SERIAL, status="completed", next_run=None):
    path = root / "config/apc_15562.routine.sqlite3"
    path.parent.mkdir(exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE IF NOT EXISTS routine (serial TEXT, task TEXT, period TEXT, status TEXT, "
                   "attempts INTEGER, progress TEXT, report TEXT, next_run TEXT, failures INTEGER)")
        db.execute("INSERT INTO routine VALUES (?,?,?,?,?,?,?,?,?)", (
            serial, "DailyRoutine", report["period"], status, 1, "{}", json.dumps(report), next_run, 0))


def snapshot(root):
    return d.DashboardData(root, d.Supervisor(root, SERIAL)).snapshot()


def test_empty_state_is_unknown_not_zero_and_does_not_create_state(root):
    data = snapshot(root)
    assert all(item["value"] is None for item in data["resources"].values())
    assert all(item["status"] == "pending" for item in data["battlepass"].values())
    assert not data["routines"]["daily"]["completed"]
    assert data["routines"]["daily"]["points"] is None
    assert not (root / "runs").exists()


def test_metrics_scoped_ordered_finite_zero_is_observed(root):
    now = datetime.now(timezone.utc)
    event(root, {"coins": 99}, at=(now-timedelta(minutes=2)).isoformat())
    event(root, {"coins": 0, "food": 2, "battlepass_level": 7, "secret": 999})
    event(root, {"coins": 888}, serial="127.0.0.1:15563")
    event(root, {"coins": 777}, at=(now+timedelta(days=1)).isoformat())
    event(root, {"coins": True, "food": -1, "gold_tickets": "100"})
    with (root / "runs/metrics.jsonl").open("a") as out:
        out.write('{"time":')
    data = snapshot(root)
    assert data["resources"]["coins"]["value"] == 0
    assert data["resources"]["food"]["value"] == 2
    assert data["resources"]["gold_tickets"]["value"] is None
    assert data["battlepass"]["level"]["value"] == 7
    assert data["battlepass"]["missing_tasks"]["value"] is None
    assert "secret" not in json.dumps(data)


def test_current_cli_routines_container_and_operation_types(root):
    report = completed_report()
    d.atomic_json(root / "runs/latest.json", {"serial": SERIAL, "command": "all", "ok": True,
                                             "routines": [{"task": "DailyRoutine", **report}]})
    data = snapshot(root)
    assert data["routines"]["daily"]["points"] == 100
    assert data["routines"]["daily"]["completed"]
    assert data["recent_runs"][0]["operations"][0]["type"] == "observe_claim"


def test_ledger_requires_evidence_and_resets_metrics_without_old_completion(root):
    report = completed_report((datetime.now(timezone.utc)-timedelta(days=3)).date().isoformat())
    ledger(root, report)
    assert snapshot(root)["routines"]["daily"]["historical"]
    event(root, {"daily_points": 0})
    current = snapshot(root)["routines"]["daily"]
    assert current["points"] == 0
    assert not current["completed"] and current["claimed"] is None
    assert not current["historical"]
    report["results"][0]["evidence"] = {}
    assert not d.DashboardData.routine_summary("daily", report, None, None, "run")["completed"]
    assert not d.operation_rows(report)[0]["completed"]


def test_observed_home_values_do_not_include_raw_ocr_or_screenshots(root):
    report = completed_report()
    report["results"].append({"task": "home_orders", "evidence": {"evidence": {"states": [
        {"page": "home_orders", "reason": "matched", "coins": 1234,
         "ocr": "private-account", "screenshot": "/private.png"}]}}})
    d.atomic_json(root / "runs/home.json", {"serial": SERIAL, "command": "daily", "routine": report})
    data = snapshot(root)
    assert data["resources"]["coins"]["value"] == 1234
    assert "private" not in json.dumps(data)


def test_logs_are_scoped_and_redacted(root):
    sup = d.Supervisor(root, SERIAL)
    sup.directory.mkdir(parents=True)
    (sup.directory / "worker.log").write_text("worker ready\nUID 12345\n/private/screenshot.png\nmail@host.test\n")
    (root / "log").mkdir()
    (root / "log/2026_apc.txt").write_text("unrelated private shared output")
    data = snapshot(root)
    text = json.dumps(data["logs"])
    assert "worker ready" in text
    assert "12345" not in text and "screenshot.png" not in text and "mail@" not in text
    assert "unrelated" not in text


def test_oversized_private_line_cannot_leak_through_capture_chunks(root):
    import io

    sup = d.Supervisor(root, SERIAL)
    sup.directory.mkdir(parents=True)
    sup._capture_log(io.BytesIO(b"screenshot=\"" + b"private"*20000 + b"\"\nworker ready\n"))
    text = (sup.directory / "worker.log").read_text()
    assert "private" not in text and "worker ready" in text


def test_failed_single_action_receipt_overrides_cli_envelope_success(root):
    d.atomic_json(root / "runs/mail.json", {"serial": SERIAL, "command": "mail", "ok": True,
        "report": {"ok": False, "reason": "claim_unverified"}})
    row = snapshot(root)["recent_runs"][0]
    assert row["ok"] is False and row["type"] == "claim" and row["reason"] == "claim_unverified"


def test_nonfinite_metrics_and_symlink_are_ignored(root):
    (root / "runs").mkdir()
    (root / "runs/metrics.jsonl").write_text(json.dumps({
        "serial": SERIAL, "time": d.utcnow(), "kind": "daily", "values": {"coins": float("inf")}}))
    assert snapshot(root)["resources"]["coins"]["value"] is None
    private = root / "private.json"
    private.write_text(json.dumps({"serial": SERIAL, "command": "private"}))
    (root / "runs/link.json").symlink_to(private)
    assert not snapshot(root)["recent_runs"]


@pytest.mark.parametrize("value", [None, "", "remote:5555", "127.0.0.1:65536", "127.0.0.1:15562;pwd"])
def test_serial_validation(value):
    with pytest.raises(ValueError):
        d.serial_value(value)


@pytest.mark.parametrize("action", ["all", "daily", "weekly", "start", "restart-game", "stop-game", "mail"])
def test_commands_are_argv_and_serial_precedes_subcommand(root, action):
    assert d.Supervisor(root, SERIAL).command(action) == [str(root / "run"), "--serial", SERIAL, action]


def test_forever_cli_and_invalid_action(root):
    sup = d.Supervisor(root, SERIAL)
    assert sup.command("schedule")[-2:] == ["schedule", "--forever"]
    assert sup.command("unattended24h") == sup.command("schedule")
    with pytest.raises(ValueError):
        sup.command("all;touch /tmp/not-allowed")
    with pytest.raises(PermissionError):
        sup.start("daily")


def test_pid_identity_prevents_reuse_reboot_and_foreign_group_signals(monkeypatch):
    identity = {"pid": 99999, "pgid": 99999, "start": "1", "boot": "boot"}
    calls = []
    monkeypatch.setattr(os, "killpg", lambda *args: calls.append(args))
    monkeypatch.setattr(d, "proc_identity", lambda _: {**identity, "start": "2"})
    assert not d.signal_owned(identity, signal.SIGTERM)
    monkeypatch.setattr(d, "proc_identity", lambda _: {**identity, "boot": "new-boot"})
    assert not d.signal_owned(identity, signal.SIGTERM)
    assert not d.signal_owned({**identity, "pgid": 10}, signal.SIGTERM)
    assert not calls


def test_start_stop_survives_new_supervisor_and_stops_owned_process_group(root):
    sup = d.Supervisor(root, SERIAL, True)
    sup.start("all")
    state = wait_for(lambda: (s if (s := sup._read_state()).get("worker") else None))
    assert state["worker"]["pid"] == state["worker"]["pgid"]
    assert state["supervisor"]["pid"] == state["supervisor"]["pgid"]
    assert state["worker"]["pgid"] != os.getpgrp()
    assert d.timestamp(state["expires_at"]) > time.time()
    with pytest.raises(d.Conflict, match="worker_busy"):
        sup.start("weekly")
    restored = d.Supervisor(root, SERIAL, True)
    assert restored.status()["owned"]
    restored.stop()
    wait_for(lambda: sup._read_state().get("status") == "exited")
    assert not d.group_alive(state["worker"])
    assert sup.status()["pid"] is None
    assert sup._read_state()["reason"] == "stopped"


@pytest.mark.parametrize("mode", ["unattended24h", "daily"])
def test_ttl_stops_inert_worker_without_http_server(root, mode):
    sup = d.Supervisor(root, SERIAL, True, ttl_seconds=1.5)
    sup.start(mode)
    wait_for(lambda: sup._read_state().get("status") == "exited")
    assert sup._read_state()["reason"] == "ttl_expired"
    assert d.timestamp(sup._read_state()["expires_at"]) is not None
    assert not d.group_alive(sup._read_state().get("worker"))


def test_schedule_has_no_expiry_and_restored_owner_can_stop_without_respawn(root, monkeypatch):
    sup = d.Supervisor(root, SERIAL, True, ttl_seconds=.05)
    sup.start("schedule")
    wait_for(lambda: "worker ready" in "\n".join(d.tail_lines(sup.directory / "worker.log")))
    state = sup._read_state()
    assert state["expires_at"] is None
    time.sleep(.15)
    restored = d.Supervisor(root, SERIAL, True)
    monkeypatch.setattr(d.subprocess, "Popen", lambda *a, **k: pytest.fail("Unexpected process launch"))
    status = restored.status()
    assert status["owned"] and status["pid"] == state["worker"]["pid"]
    assert status["expires_at"] is None
    assert restored._read_state()["token"] == state["token"]
    with pytest.raises(d.Conflict, match="worker_busy"):
        restored.start("schedule")
    restored.stop()
    wait_for(lambda: restored._read_state().get("status") == "exited")
    assert restored._read_state()["reason"] == "stopped"
    assert not d.group_alive(state["worker"])


@pytest.mark.parametrize("legacy_expiry", [None, "1970-01-01T00:00:01+00:00"])
def test_schedule_never_gains_a_fallback_deadline_after_days(root, monkeypatch, legacy_expiry):
    import io

    sup = d.Supervisor(root, SERIAL, True)
    sup._save({"serial": SERIAL, "token": "continuous", "mode": "schedule", "status": "starting",
               "started_at": "1970-01-01T00:00:01+00:00", "expires_at": legacy_expiry, "worker": None})
    clock = [1000.0]
    stopped = []

    class Worker:
        pid = 123456789
        returncode = None
        stdout = io.BytesIO()
        polls = 0

        def poll(self):
            self.polls += 1
            if self.polls == 3:
                self.returncode = 0
            return self.returncode

        def wait(self, timeout=None):
            self.returncode = 0
            return 0

    worker = Worker()
    launches = []

    def launch(*args, **kwargs):
        launches.append(args)
        return worker

    monkeypatch.setattr(d.subprocess, "Popen", launch)
    monkeypatch.setattr(d.time, "time", lambda: clock[0])
    monkeypatch.setattr(d.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(d.time, "sleep", lambda _: clock.__setitem__(0, clock[0] + 2*d.TTL_SECONDS))
    monkeypatch.setattr(sup, "_bounded_stop", lambda _: stopped.append(worker.returncode))
    sup.supervise("continuous")
    assert len(launches) == 1 and worker.polls == 3
    assert stopped == [0]  # Final cleanup only, never a TTL stop while running.
    assert sup._read_state()["expires_at"] is None
    assert sup._read_state()["reason"] == "worker_exited"


@pytest.mark.parametrize(("status", "worker", "token"), [
    ("running", {"pid": 0}, "owned"),
    ("starting", {"pid": 0}, "owned"),
    ("running", None, "owned"),
    ("exited", None, "owned"),
    ("starting", None, "stale-token"),
])
def test_replayed_monitor_never_overwrites_or_respawns_owned_worker(root, monkeypatch, status, worker, token):
    sup = d.Supervisor(root, SERIAL, True)
    state = {"serial": SERIAL, "token": "owned", "mode": "schedule", "status": status,
             "expires_at": None, "worker": worker}
    sup._save(state)
    monkeypatch.setattr(d.subprocess, "Popen", lambda *a, **k: pytest.fail("Unexpected process launch"))
    sup.supervise(token)
    assert sup._read_state() == state


@pytest.mark.parametrize("stop_file", [False, True])
def test_continuous_stop_before_monitor_start_never_spawns(root, monkeypatch, stop_file):
    sup = d.Supervisor(root, SERIAL, True)
    sup._save({"serial": SERIAL, "token": "stop", "mode": "schedule",
               "status": "starting" if stop_file else "stopping", "expires_at": None, "worker": None})
    if stop_file:
        d.atomic_json(sup.stop_path, {"token": "stop"})
    monkeypatch.setattr(d.subprocess, "Popen", lambda *a, **k: pytest.fail("Unexpected process launch"))
    sup.supervise("stop")
    assert sup._read_state()["status"] == "exited"
    assert sup._read_state()["reason"] == "stopped_before_start"


def test_external_device_lock_is_never_stopped(root):
    sup = d.Supervisor(root, SERIAL, True)
    with d.file_lock(root / "runs/127.0.0.1-15562.lock"):
        assert sup.status()["external_busy"]
        with pytest.raises(d.Conflict, match="worker_busy"):
            sup.start("daily")
        with pytest.raises(d.Conflict, match="no_owned_worker"):
            sup.stop()


@pytest.mark.parametrize("mode", ["weekly", "schedule"])
def test_dead_supervisor_can_be_stopped_by_independent_reaper(root, mode):
    sup = d.Supervisor(root, SERIAL, True)
    sup.start(mode)
    state = wait_for(lambda: (s if (s := sup._read_state()).get("worker") else None))
    wait_for(lambda: "worker ready" in "\n".join(d.tail_lines(sup.directory / "worker.log")))
    d.signal_owned(state["supervisor"], signal.SIGKILL)
    wait_for(lambda: not d.alive(state["supervisor"]))
    assert sup.status()["reason"] == "supervisor_lost"
    sup.stop()
    wait_for(lambda: sup._read_state().get("status") == "exited")
    assert not d.group_alive(state["worker"])


def test_group_children_are_cleaned_after_leader_exits():
    child = subprocess.Popen([sys.executable, "-c",
        "import subprocess,sys,time; p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); "
        "print(p.pid,flush=True); sys.stdin.readline()"],
        start_new_session=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    identity = d.proc_identity(child.pid)
    try:
        pid = int(child.stdout.readline())
        child.terminate()
        child.wait(timeout=3)
        assert d.group_alive(identity)
        assert d.signal_owned(identity, signal.SIGTERM)
        wait_for(lambda: d.proc_identity(pid) is None)
    finally:
        d.signal_owned(identity, signal.SIGKILL)
        child.kill() if child.poll() is None else None
        child.wait(timeout=3)
        child.stdin.close()
        child.stdout.close()


def test_framework_config_is_persisted_and_shared(root):
    config = d.FrameworkConfig(root, SERIAL)
    before = config.request()
    find = lambda data, task, group, arg: next(f["value"] for f in data["fields"]
        if (f["task"], f["group"], f["arg"]) == (task, group, arg))
    enabled = find(before, "DailyRoutine", "Scheduler", "Enable")
    after = config.request([
        {"task": "DailyRoutine", "group": "Scheduler", "arg": "Enable", "value": not enabled},
        {"task": "WeeklyRoutine", "group": "Scheduler", "arg": "Enable", "value": False},
        {"task": "DailyRoutine", "group": "RoutineSettings", "arg": "MaxOrders", "value": 5}])
    restored = d.FrameworkConfig(root, SERIAL).request()
    assert find(after, "DailyRoutine", "Scheduler", "Enable") is not enabled
    assert find(restored, "DailyRoutine", "RoutineSettings", "MaxOrders") == 5
    import msgspec
    with sqlite3.connect(root / "config/apc_15562.db") as db:
        row = db.execute('SELECT value FROM config WHERE task=? AND "group"=?',
                         ("DailyRoutine", "RoutineSettings")).fetchone()
        assert msgspec.msgpack.decode(row[0])["MaxOrders"] == 5
        assert db.execute('SELECT count(*) FROM config WHERE task=? AND "group"=?',
                          ("WeeklyRoutine", "RoutineSettings")).fetchone()[0] == 0
    assert not (root / "runs").exists()


def test_disabled_task_not_listed_as_next_even_with_ledger(root):
    config = d.FrameworkConfig(root, SERIAL)
    config.request([{"task": task, "group": "Scheduler", "arg": "Enable", "value": False}
                    for task in ("DailyRoutine", "WeeklyRoutine", "MapRoundTrip")])
    ledger(root, completed_report(), next_run=d.utcnow())
    data = d.DashboardData(root, d.Supervisor(root, SERIAL), config).snapshot()
    assert data["next_task"] is None and data["queue"] == []


def test_config_invalid_batch_does_not_partially_save(root):
    config = d.FrameworkConfig(root, SERIAL)
    before = config.request()
    with pytest.raises(ValueError):
        config.request([
            {"task": "DailyRoutine", "group": "Scheduler", "arg": "Enable", "value": False},
            {"task": "DailyRoutine", "group": "RoutineSettings", "arg": "MaxOrders", "value": 500}])
    assert d.FrameworkConfig(root, SERIAL).request() == before


@pytest.mark.parametrize("change", [
    {"task": "Device", "group": "Emulator", "arg": "Serial", "value": "remote"},
    {"task": "DailyRoutine", "group": "RoutineSettings", "arg": "Serial", "value": "remote"},
    {"task": "DailyRoutine", "group": "RoutineSettings", "arg": "MaxOrders", "value": 16},
    {"task": "DailyRoutine", "group": "RoutineSettings", "arg": "MaxOrders", "value": True},
    {"task": "DailyRoutine", "group": "Scheduler", "arg": "Enable", "value": "false"},
    {"task": "DailyRoutine", "group": "Scheduler", "arg": "NextRun", "value": "2026-01-01"}])
def test_config_whitelist_and_types(change):
    with pytest.raises(ValueError):
        d.validate_config_changes([change])


@pytest.mark.parametrize("headers", [
    {"Host": "evil.test"}, {"Origin": "http://evil.test"}, {"X-CSRF-Token": "wrong"},
    {"Sec-Fetch-Site": "cross-site"}, {"Content-Type": "text/plain"}])
def test_csrf_and_dns_rebinding_rejected(http_server, headers):
    assert request(http_server, "/api/control", "POST", {"action": "all"}, headers)[0] == 403
    assert not http_server.supervisor.state_path.exists()


@pytest.mark.parametrize("body", [{"action": "rm -rf /"}, {"action": "all", "serial": "other"},
                                 {"action": []}, [], {}, "{bad"])
def test_invalid_control_body(http_server, body):
    assert request(http_server, "/api/control", "POST", body)[0] == 400


def test_http_read_only_and_private_paths(http_server):
    http_server.supervisor.allow_control = False
    assert request(http_server, "/api/control", "POST", {"action": "all"})[0] == 403
    change = {"task": "DailyRoutine", "group": "Scheduler", "arg": "Enable", "value": False}
    assert request(http_server, "/api/config", "POST", {"changes": [change]})[0] == 403
    for path in ("/../config/apc_15562.db", "/runs/metrics.jsonl", "/assets/private.png", "/generate_icons.py"):
        assert request(http_server, path)[0] == 404


def test_http_status_config_actions_and_headers(http_server):
    status, headers, raw = request(http_server)
    assert status == 200 and json.loads(raw)["serial"] == SERIAL
    assert headers["Cache-Control"] == "no-store"
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert request(http_server, "/api/config")[0] == 200
    change = {"task": "DailyRoutine", "group": "Scheduler", "arg": "Enable", "value": False}
    assert request(http_server, "/api/config", "POST", {"changes": [change]})[0] == 200
    assert request(http_server, "/api/control", "POST", {"action": "daily"})[0] == 202
    assert request(http_server, "/api/control", "POST", {"action": "weekly"})[0] == 409
    assert request(http_server, "/api/control", "POST", {"action": "stop"})[0] == 202
    wait_for(lambda: http_server.supervisor._read_state().get("status") == "exited")


def test_pwa_assets_available_and_no_api_cache(http_server):
    manifest = json.loads(request(http_server, "/manifest.webmanifest")[2])
    assert manifest["display"] == "standalone" and manifest["scope"] == "/"
    assert {s["url"] for s in manifest["shortcuts"]} == {"/#overview", "/#actions", "/#settings"}
    for path in ("/", "/app.js", "/style.css", "/lucide.min.js", "/sw.js", "/apple-touch-icon.png", "/console-sc.woff"):
        assert request(http_server, path)[0] == 200
    from PIL import Image
    import io
    for icon in manifest["icons"]:
        status, _, raw = request(http_server, icon["src"])
        assert status == 200
        with Image.open(io.BytesIO(raw)) as im:
            assert f"{im.width}x{im.height}" == icon["sizes"]
            assert len(im.getcolors(im.width * im.height)) >= 5
    sw = (d.ROOT / "web/sw.js").read_text()
    assert '!SHELL.includes(url.pathname)' in sw and 'event.request.method !== "GET"' in sw
    assert '"/api/' not in sw
    app = (d.ROOT / "web/app.js").read_text()
    assert "innerHTML" not in app and "serviceWorker.register" in app


@pytest.mark.skipif(not os.environ.get("APC_BROWSER_CONTAINER"), reason="Optional existing Chromium test container")
def test_browser_pwa_controls_config_and_mobile(http_server, root, tmp_path):
    """Run pytest in the existing browser's network namespace; never start a container."""
    import base64

    event(root, {"coins": 1234, "food": 0})
    script = r'''
import json, sys
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

opts = webdriver.ChromeOptions()
for arg in ("--headless=new", "--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server"):
    opts.add_argument(arg)
opts.set_capability("goog:loggingPrefs", {"browser": "ALL"})
with webdriver.Chrome(service=Service("/app/chromedriver"), options=opts) as driver:
    driver.set_script_timeout(20)
    wait = WebDriverWait(driver, 20)
    element = lambda ident: driver.find_element(By.ID, ident)
    driver.get(sys.argv[1])
    wait.until(lambda _: element("connection").text == "已连接")
    wait.until(lambda _: len(driver.find_elements(By.CSS_SELECTOR, "[data-config-index]")) > 10)
    assert driver.execute_async_script("document.fonts.ready.then(() => arguments[0](document.fonts.check('16px \"APC SC\"','蓝色星原资源监控')))")
    assert element("coins").text == "1,234" and element("food").text == "0"
    assert element("battlepass-state").text == "待观测"
    assert element("gold_tickets").text == "待观测"
    assert driver.execute_async_script("navigator.serviceWorker.ready.then(() => arguments[0](true));")
    wait.until(lambda _: driver.execute_script("return !!navigator.serviceWorker.controller"))
    keys = driver.execute_async_script("caches.open('apc-shell-v1').then(c=>c.keys()).then(k=>arguments[0](k.map(x=>new URL(x.url).pathname)))")
    assert "/" in keys and not any(k.startswith("/api/") for k in keys)
    shots = {}
    for name, width, height in (("desktop",1280,900), ("mobile",390,844), ("narrow",320,740)):
        driver.set_window_size(width, height)
        assert driver.execute_script("return document.documentElement.scrollWidth <= innerWidth"), name
        assert driver.execute_script("return document.querySelectorAll('svg.lucide').length > 15"), name
        assert driver.execute_script("const c=document.querySelector('#chart'); const p=c.getContext('2d').getImageData(0,0,c.width,c.height).data; return p.some((v,i)=>i%4===3 && v>0)")
        shots[name] = driver.get_screenshot_as_base64()
    driver.set_window_size(1280,900)
    driver.find_element(By.CSS_SELECTOR, 'a[href="#settings"]').click()
    checkbox = driver.find_element(By.CSS_SELECTOR, '[data-config-index="0"]')
    old = checkbox.is_selected()
    checkbox.click()
    element("save-config").click()
    wait.until(lambda _: "已保存至" in element("config-status").text)
    element("reload-config").click()
    wait.until(lambda _: "已读取" in element("config-status").text)
    assert driver.find_element(By.CSS_SELECTOR, '[data-config-index="0"]').is_selected() != old
    shots["settings"] = driver.get_screenshot_as_base64()
    herbs = driver.find_element(By.CSS_SELECTOR, '[data-stage-id="crisis_herbs_ii"]')
    wind = driver.find_element(By.CSS_SELECTOR, '[data-stage-id="crisis_wind_iii"]')
    assert "可用" in herbs.text and "不可用" in wind.text
    assert herbs.find_element(By.CSS_SELECTOR, 'input[type="checkbox"]').is_enabled()
    assert not wind.find_element(By.CSS_SELECTOR, 'input[type="checkbox"]').is_enabled()
    for name, width, height in (("mobile-settings",390,844), ("narrow-settings",320,740)):
        driver.set_window_size(width, height)
        assert driver.execute_script("return document.documentElement.scrollWidth <= innerWidth"), name
        assert driver.execute_script("const t=document.querySelector('#settings-title'); return t.getBoundingClientRect().height < 30"), name
        assert driver.execute_script("const t=document.querySelector('#settings-title').getBoundingClientRect(); const b=document.querySelector('#save-config').getBoundingClientRect(); return t.right <= b.left || t.bottom <= b.top"), name
        shots[name] = driver.get_screenshot_as_base64()
        driver.execute_script("arguments[0].scrollIntoView({block:'start'})", herbs)
        shots[name + "-stages"] = driver.get_screenshot_as_base64()
        driver.execute_script("window.scrollTo(0,0)")
    driver.set_window_size(1280,900)
    driver.find_element(By.CSS_SELECTOR, 'a[href="#actions"]').click()
    driver.find_element(By.CSS_SELECTOR, '[data-action="mail"]').click()
    wait.until(lambda _: "PID" in element("process").text)
    assert not element("start").is_enabled()
    element("stop").click()
    wait.until(lambda _: element("process-state").text == "已退出")
    driver.find_element(By.CSS_SELECTOR, 'a[href="#records"]').click()
    element("history-tab").click()
    assert element("history-panel").is_displayed()
    driver.find_element(By.CSS_SELECTOR, 'a[href="#overview"]').click()
    driver.execute_cdp_cmd("Network.enable", {})
    driver.execute_cdp_cmd("Network.emulateNetworkConditions", {"offline":True,"latency":0,"downloadThroughput":0,"uploadThroughput":0})
    driver.refresh()
    wait.until(lambda _: element("connection").text == "连接中断")
    assert not element("start").is_enabled() and not element("stop").is_enabled()
    assert element("coins").text == "待观测"
    driver.execute_cdp_cmd("Network.emulateNetworkConditions", {"offline":False,"latency":0,"downloadThroughput":-1,"uploadThroughput":-1})
    errors = [x for x in driver.get_log("browser") if x["level"] == "SEVERE"
              and ("Uncaught" in x["message"] or "Content Security Policy" in x["message"])]
    assert not errors, errors
    print(json.dumps({"screenshots": shots, "cache": keys}))
'''
    result = subprocess.run(["docker", "exec", os.environ["APC_BROWSER_CONTAINER"], "python", "-c", script,
                             f"http://127.0.0.1:{http_server.server_port}/"],
                            capture_output=True, text=True, timeout=100, check=False)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    for name, encoded in report["screenshots"].items():
        (tmp_path / (name + ".png")).write_bytes(base64.b64decode(encoded))
    print("Dashboard screenshots:", tmp_path)
