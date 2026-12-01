"""Offline soak fixtures only: no dashboard server, scheduler, ADB, or real sleeps."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import signal
import sqlite3

import pytest

from module import soak as s
from tools import soak as cli


SERIAL = "127.0.0.1:15562"
START = datetime(2026, 11, 30, 19, 59, tzinfo=timezone.utc)


def options(tmp_path=None, **kwargs):
    return s.Options(SERIAL, root=tmp_path or Path("/unused"), output=Path("runs/soak/test"), **kwargs)


def snapshot(at, **supervisor):
    return {"serial": SERIAL, "server_time": at.isoformat(), "csrf": "do-not-save",
            "supervisor": {"status": "running", "mode": "schedule", "owned": True,
                           "pid": 101, "supervisor_pid": 100, "external_busy": False,
                           "started_at": START.isoformat(), **supervisor},
            "routines": {kind: {"kind": kind, "period": s.period(at, kind), "status": "pending",
                                "source": "ledger", "next_run": (at + timedelta(minutes=5)).isoformat()}
                         for kind in s.TASKS}, "logs": [{"text": "not-persisted"}]}


def evidence(at):
    boundary = datetime.fromisoformat(s.period(at)).replace(hour=4, tzinfo=s.CHINA)
    return {"rows": [], "receipts": [], "warnings": [], "resets": [
        {"source": "ledger:actor_state:_reset_restart", "period": s.period(at),
         "requested_at": boundary.isoformat(), "started_at": boundary.isoformat(),
         "ready_for_startup": True, "startup_complete": True,
         "stop_requested": True, "reason": "reset_stop_confirmed"}]}


def sample(elapsed, sequence, *, at=None, **supervisor):
    at = at or START + timedelta(seconds=elapsed)
    return {"sequence": sequence, "ok": True, "elapsed_seconds": elapsed,
            "observed_at": at.isoformat(), "status": snapshot(at, **supervisor),
            "evidence": evidence(at), "missed_polls": 0}


def full_assessment(mutate=None):
    assessment = s.Assessment(options(interval=60))
    for sequence, elapsed in enumerate(range(0, s.MIN_SECONDS + 1, 60), 1):
        row = sample(elapsed, sequence)
        if mutate:
            mutate(row)
        assessment.record(row)
    return assessment


def final(assessment):
    return assessment.report(finished=True, termination="duration_reached")


def test_full_24h_crossing_accepts_only_observation_not_spend_proof():
    report = final(full_assessment())
    assert report["status"] == "accepted"
    assert report["observation"]["longest_continuous_seconds"] == 86400
    assert report["checks"]["reset_0400"] == "pass"
    assert report["reset_crossings"][0]["at"] == "2026-12-01T04:00:00+08:00"
    assert report["duplicate_spend"] == {
        "status": "unproven", "proven_absent": False,
        "reason": "Snapshots and aggregate balances are not a complete spend audit."}


def test_short_run_not_accepted_even_when_requested_duration_reached():
    assessment = s.Assessment(options(duration=30))
    assessment.record(sample(0, 1))
    assessment.record(sample(30, 2))
    assert final(assessment)["status"] == "incomplete"


@pytest.mark.parametrize("monotonic,wall", [(86400, 86400), (30, 86400), (30, -30)])
def test_wall_gaps_suspend_and_clock_reversal_do_not_count(monotonic, wall):
    assessment = s.Assessment(options())
    assessment.record(sample(0, 1))
    assessment.record(sample(monotonic, 2, at=START + timedelta(seconds=wall)))
    report = final(assessment)
    assert report["observation"]["covered_seconds"] == 0
    assert report["observation"]["gaps"]
    assert report["status"] == "incomplete"
    assert report["reset_crossings"] == []


@pytest.mark.parametrize("fault", ["error", "missed", "stale_clock"])
def test_missing_or_untrustworthy_sample_invalidates_whole_run(fault):
    def mutate(row):
        if row["sequence"] == 10:
            if fault == "error":
                row.update(ok=False, error="TimeoutError")
            elif fault == "missed":
                row["missed_polls"] = 1
            else:
                row["status"]["server_time"] = START.isoformat()
    report = final(full_assessment(mutate))
    assert report["status"] == "incomplete"
    if fault == "error":
        assert report["observation"]["failed_polls"] == 1


def test_disjoint_segments_are_never_summed_for_24h():
    assessment = s.Assessment(options(interval=60))
    for index in range(1443):
        row = sample(index * 60, index + 1)
        if index == 720:
            row.update(ok=False, error="TimeoutError")
        assessment.record(row)
    report = final(assessment)
    assert report["observation"]["covered_seconds"] == 86400
    assert report["observation"]["longest_continuous_seconds"] < 86400
    assert report["status"] == "incomplete"


@pytest.mark.parametrize("change", [
    {"status": "stopped"}, {"owned": False}, {"pid": None}, {"supervisor_pid": None},
    {"mode": "daily"}, {"external_busy": True}, {"reason": "supervisor_lost"},
    {"pid": 999},
])
def test_scheduler_ownership_liveness_and_identity_are_required(change):
    def mutate(row):
        if row["sequence"] == 100:
            row["status"]["supervisor"].update(change)
    report = final(full_assessment(mutate))
    assert report["status"] == "failed"
    assert report["failures"]


@pytest.mark.parametrize("receipt", [
    {"status": "blocked"}, {"status": "uncertain"}, {"fatal": True}, {"human_takeover": True},
    {"error_type": "RequestHumanTakeover"}, {"reason": "routine_takeover_latched"},
])
def test_explicit_hazards_fail(receipt):
    def mutate(row):
        if row["sequence"] == 100:
            row["evidence"]["receipts"].append(receipt)
    assert final(full_assessment(mutate))["status"] == "failed"


def test_retries_cooldowns_and_failed_transient_receipts_are_observations():
    def mutate(row):
        row["status"]["routines"]["daily"].update(status="deferred", reason="screenshot_error")
        row["evidence"]["receipts"].extend([
            {"status": "retry", "ok": False, "retryable": True, "human_takeover": False},
            {"status": "cooldown", "ok": False}, {"status": "waiting_material"}])
    report = final(full_assessment(mutate))
    assert report["status"] == "accepted"
    assert set(report["retry_cooldown_observations"]) >= {"deferred", "retry", "cooldown", "waiting_material"}


def test_historical_failures_not_current_but_new_reports_are():
    def mutate(row):
        row["evidence"]["receipts"].append({"status": "blocked", "report_at": (START-timedelta(days=1)).isoformat()})
        row["status"]["recent_runs"] = [{"reason": "fatal", "time": (START-timedelta(seconds=1)).isoformat()}]
    assert final(full_assessment(mutate))["status"] == "accepted"
    assessment = s.Assessment(options())
    row = sample(30, 1)
    row["status"]["recent_runs"] = [{"reason": "fatal", "time": row["observed_at"]}]
    assessment.record(row)
    assert final(assessment)["failures"]


@pytest.mark.parametrize("fault", ["missing", "metrics_only", "stale", "intent_only", "future", "no_before"])
def test_reset_calendar_alone_or_incomplete_receipts_cannot_pass(fault):
    def mutate(row):
        if fault == "missing":
            row["evidence"]["resets"] = []
        elif fault == "metrics_only":
            row["status"]["routines"]["daily"]["source"] = "metrics"
        elif fault == "no_before" and row["elapsed_seconds"] < 60:
            row["status"]["routines"]["daily"]["source"] = None
        elif fault == "stale":
            row["evidence"]["resets"][0]["period"] = "2026-01-01"
        elif fault == "intent_only":
            row["evidence"]["resets"][0]["startup_complete"] = False
        elif fault == "future":
            row["evidence"]["resets"][0]["started_at"] = "2030-01-01T00:00:00+08:00"
    assert final(full_assessment(mutate))["status"] == "incomplete"


def test_monday_calendar_and_boundary_requires_samples_on_both_sides():
    before = datetime(2026, 11, 29, 19, 59, tzinfo=timezone.utc)
    after = before + timedelta(minutes=1)
    assert s.period(before, "weekly") == "2026-11-23"
    assert s.period(after, "weekly") == "2026-11-30"
    assessment = s.Assessment(options(interval=60))
    assessment.record(sample(0, 1, at=before))
    assessment.record(sample(60, 2, at=after))
    assert final(assessment)["reset_crossings"][0]["weekly_boundary"] is True
    assessment = s.Assessment(options(interval=60))
    assessment.record(sample(0, 1, at=after))
    assert final(assessment)["reset_crossings"] == []


def test_interrupted_or_running_observer_never_accepted_after_24h():
    assessment = full_assessment()
    assert assessment.report()["status"] == "incomplete"
    assert assessment.report(finished=True, termination="interrupted")["status"] == "incomplete"


@pytest.mark.parametrize("url", [
    "http://example.com/api/status", "http://192.168.1.1/api/status", "http://0.0.0.0/api/status",
    "http://127.0.0.1/api/control", "http://127.0.0.1/", "https://127.0.0.1/api/status",
    "http://127.0.0.1/api/status?x=y", "http://127.0.0.1/api/status#fragment",
    "http://user:secret@127.0.0.1/api/status", "http://127.0.0.1:0/api/status",
    "http://localhost.evil/api/status", "http://[::ffff:192.168.1.1]/api/status",
    "http://127.0.0.1\n/api/status", "file:///api/status",
])
def test_only_exact_loopback_status_endpoint(url):
    with pytest.raises(ValueError):
        s.endpoint(url)


def test_localhost_is_pinned_and_ipv6_loopback_supported():
    assert s.endpoint("http://localhost:22467/api/status") == ("127.0.0.1", 22467)
    assert s.endpoint("http://[::1]:22467/api/status") == ("::1", 22467)


@pytest.mark.parametrize("status,body", [(302, b"{}"), (503, b"{}"), (200, b"NaN"), (200, b"x" * (s.MAX_BYTES+1))])
def test_http_never_redirects_or_uses_proxy_and_rejects_bad_response(monkeypatch, status, body):
    calls = []

    class Connection:
        def __init__(self, host, port, timeout):
            calls.append((host, port, timeout))

        def request(self, method, path, headers):
            calls.append((method, path))

        def getresponse(self):
            return self

        def read(self, length):
            return body[:length]

        def close(self):
            calls.append("closed")

    Connection.status = status
    monkeypatch.setattr(s.http.client, "HTTPConnection", Connection)
    monkeypatch.setenv("HTTP_PROXY", "http://external.invalid:9999")
    with pytest.raises(ValueError):
        s.fetch_status("http://localhost:22467/api/status", 5)
    assert calls == [("127.0.0.1", 22467, 5), ("GET", "/api/status"), "closed"]


@pytest.mark.parametrize("kwargs", [{"duration": 0}, {"duration": float("inf")}, {"interval": 61},
                                    {"timeout": 31}, {"interval": -1}, {"timeout": float("nan")}])
def test_invalid_timing_rejected(kwargs):
    with pytest.raises(ValueError):
        options(**kwargs).validate()


def test_status_is_serial_scoped_fresh_and_omits_capabilities():
    raw = snapshot(START)
    value = s.status_snapshot(raw, SERIAL, START, 30)
    assert "csrf" not in value and "logs" not in value
    with pytest.raises(ValueError):
        s.status_snapshot(raw, "127.0.0.1:15563", START, 30)
    with pytest.raises(ValueError):
        s.status_snapshot(raw, SERIAL, START + timedelta(minutes=5), 30)


def create_ledger(root, at):
    path = root / "config/apc_15562.routine.sqlite3"
    path.parent.mkdir()
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE routine (serial, task, period, status, attempts, next_run, report)")
        db.execute("CREATE TABLE actor_state (serial, actor, state)")
        for serial, state in ((SERIAL, "retry"), ("127.0.0.1:15563", "blocked")):
            db.execute("INSERT INTO routine VALUES (?,?,?,?,?,?,?)", (
                serial, "DailyRoutine", s.period(at), state, 2, at.isoformat(),
                json.dumps({"status": state, "retryable": True, "previous": {"human_takeover": True}})))
            db.execute("INSERT INTO actor_state VALUES (?,?,?)", (
                serial, "_reset_restart", json.dumps(evidence(at)["resets"][0])))
    return path


def test_local_ledger_reads_are_scoped_read_only_and_skip_historical_containers(tmp_path):
    path = create_ledger(tmp_path, START)
    before = path.read_bytes()
    result = s.read_evidence(tmp_path, SERIAL, START)
    assert len(result["rows"]) == 1
    assert result["rows"][0]["status"] == "retry"
    assert len(result["resets"]) == 1
    assert not any(row.get("human_takeover") for row in result["receipts"])
    assert path.read_bytes() == before
    assert sorted(p.name for p in path.parent.iterdir()) == [path.name]


def test_missing_ledger_does_not_create_user_state_and_reports_can_supply_reset(tmp_path):
    at = START + timedelta(minutes=2)
    runs = tmp_path / "runs"
    runs.mkdir()
    (runs / "actual.json").write_text(json.dumps({"serial": SERIAL, "time": at.isoformat(),
        "routines": [{"kind": "daily", "period": s.period(at), "reset_restart": evidence(at)["resets"][0]}]}))
    (runs / "other.json").write_text(json.dumps({"serial": "127.0.0.1:15563", "reset_restart": {"secret": True}}))
    (runs / "partial.json").write_text('{"serial":')
    result = s.read_evidence(tmp_path, SERIAL, at)
    assert len(result["resets"]) == 1
    assert result["resets"][0]["source"] == "report:actual.json"
    assert result["periods"] == [{"source": "report:actual.json", "kind": "daily", "period": s.period(at)}]
    assert "report_unavailable_or_invalid" in result["warnings"]
    assert not (tmp_path / "config").exists()


class Clock:
    def __init__(self):
        self.seconds = 0

    def monotonic(self):
        return self.seconds

    def now(self):
        return START + timedelta(seconds=self.seconds)

    def sleep(self, seconds):
        self.seconds += seconds


def run_fake(tmp_path, *, clock=None, fetch=None, **kwargs):
    clock = clock or Clock()
    return s.run_observer(options(tmp_path, **kwargs), fetch=fetch or (lambda *_: snapshot(clock.now())),
                          evidence=lambda _root, _serial, at, since=None: evidence(at),
                          now=clock.now, monotonic=clock.monotonic, sleep=clock.sleep)


def test_runner_writes_ndjson_and_report_without_real_io(tmp_path):
    output, report = run_fake(tmp_path, duration=60)
    rows = [json.loads(line) for line in (output / "samples.ndjson").read_text().splitlines()]
    assert len(rows) == 3
    assert all(row["ok"] for row in rows)
    assert "do-not-save" not in (output / "samples.ndjson").read_text()
    assert json.loads((output / "report.json").read_text()) == report
    assert report["status"] == "incomplete"
    with pytest.raises(FileExistsError):
        run_fake(tmp_path, duration=60)


def test_request_latency_does_not_shorten_requested_observation(tmp_path, monkeypatch):
    clock = Clock()

    def fetch(*_):
        clock.seconds += 2
        return snapshot(clock.now())

    monkeypatch.setattr(s.os, "fsync", lambda _fd: None)
    _, report = run_fake(tmp_path, clock=clock, fetch=fetch, duration=86400, interval=60)
    assert report["status"] == "accepted"
    assert report["observation"]["longest_continuous_seconds"] >= 86400


def test_interrupt_keeps_final_incomplete_report_and_all_prior_samples(tmp_path):
    clock = Clock()

    def fetch(*_):
        if clock.seconds >= 60:
            raise KeyboardInterrupt
        return snapshot(clock.now())

    output, report = run_fake(tmp_path, clock=clock, fetch=fetch, duration=86400)
    assert report["termination"] == "interrupted"
    assert report["status"] == "incomplete"
    assert len((output / "samples.ndjson").read_text().splitlines()) == 2


def test_poll_failure_recorded_and_later_success_does_not_erase_it(tmp_path):
    clock = Clock()

    def fetch(*_):
        if clock.seconds == 30:
            raise TimeoutError("sensitive response text must not be written")
        return snapshot(clock.now())

    output, report = run_fake(tmp_path, clock=clock, fetch=fetch, duration=90)
    assert report["observation"]["failed_polls"] == 1
    assert report["observation"]["longest_continuous_seconds"] == 30
    assert "sensitive" not in (output / "samples.ndjson").read_text()


def test_slow_evidence_is_not_mistaken_for_status_sample_time(tmp_path):
    clock = Clock()

    def slow_evidence(_root, _serial, at, since=None):
        clock.seconds += 90
        return evidence(at)

    output, report = s.run_observer(options(tmp_path, duration=120),
        fetch=lambda *_: snapshot(clock.now()), evidence=slow_evidence,
        now=clock.now, monotonic=clock.monotonic, sleep=clock.sleep)
    rows = [json.loads(line) for line in (output / "samples.ndjson").read_text().splitlines()]
    assert rows[0]["elapsed_seconds"] == 0
    assert rows[1]["elapsed_seconds"] == 90
    assert report["observation"]["missed_polls"] > 0
    assert report["observation"]["gaps"]
    assert report["status"] == "incomplete"


def test_abrupt_exit_leaves_only_incomplete_checkpoint(tmp_path):
    clock = Clock()

    def fetch(*_):
        if clock.seconds >= 60:
            raise SystemExit(9)
        return snapshot(clock.now())

    with pytest.raises(SystemExit):
        run_fake(tmp_path, clock=clock, fetch=fetch, duration=86400)
    report = json.loads((tmp_path / "runs/soak/test/report.json").read_text())
    assert report["finished"] is False
    assert report["status"] == "incomplete"
    assert report["observation"]["samples"] == 2


def test_cold_start_after_reset_is_explicit_not_claimed_as_force_stop():
    def mutate(row):
        row["evidence"]["resets"][0].update(stop_requested=False, reason="cold_start_after_reset")
    report = final(full_assessment(mutate))
    assert report["status"] == "accepted"
    assert report["reset_crossings"][0]["restart_receipt"]["stop_requested"] is False


def test_ledgerless_reset_receipt_without_matching_period_stays_incomplete():
    def mutate(row):
        row["status"]["routines"]["daily"].update(period=None, source=None)
    assert final(full_assessment(mutate))["status"] == "incomplete"


def test_actual_report_periods_support_reset_when_dashboard_only_has_metrics():
    def mutate(row):
        daily = row["status"]["routines"]["daily"]
        daily["source"] = "metrics"
        row["evidence"]["periods"] = [{"source": "report:daily.json", "kind": "daily", "period": daily["period"]}]
    assert final(full_assessment(mutate))["status"] == "accepted"


def test_sigterm_handler_finalizes_incomplete_report(tmp_path, monkeypatch):
    real_run = s.run_observer
    clock = Clock()

    def fetch(*_):
        if clock.seconds >= 30:
            signal.getsignal(signal.SIGTERM)(signal.SIGTERM, None)
        return snapshot(clock.now())

    def fake_run(opts):
        return real_run(opts, fetch=fetch, evidence=lambda _root, _serial, at, since=None: evidence(at),
                        now=clock.now, monotonic=clock.monotonic, sleep=clock.sleep)

    monkeypatch.setattr(s, "run_observer", fake_run)
    assert cli.main(["--serial", SERIAL, "--root", str(tmp_path), "--output", "runs/soak/test"]) == 130
    report = json.loads((tmp_path / "runs/soak/test/report.json").read_text())
    assert report["termination"] == "interrupted"
    assert report["status"] == "incomplete"


def test_outputs_cannot_escape_ignored_runs_or_follow_escape_symlink(tmp_path):
    with pytest.raises(ValueError):
        replace(options(tmp_path), output=Path("config/soak")).validate()
    (tmp_path / "runs").symlink_to(tmp_path / "outside", target_is_directory=True)
    with pytest.raises(ValueError):
        options(tmp_path).validate()


def test_cli_contract_and_exit_codes_are_inert(tmp_path, monkeypatch, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])
    assert exc.value.code == 0
    assert "--duration" in capsys.readouterr().out
    saved = signal.getsignal(signal.SIGTERM)
    for status, termination, code in [("accepted", "duration_reached", 0), ("failed", "duration_reached", 1),
                                      ("incomplete", "duration_reached", 2), ("incomplete", "interrupted", 130)]:
        monkeypatch.setattr(s, "run_observer", lambda _options: (
            tmp_path, {"status": status, "termination": termination}))
        assert cli.main(["--serial", SERIAL, "--root", str(tmp_path)]) == code
        assert signal.getsignal(signal.SIGTERM) == saved


def report_file(root, name, at, report, *, modified_at=None):
    path = root / "runs" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"serial": SERIAL, "time": at.isoformat(), "routine": report}))
    modified = (modified_at or at).timestamp()
    os.utime(path, (modified, modified))
    return path


@pytest.mark.parametrize("state", ["running", "pending", "retry", "deferred", "completed"])
def test_prestart_bad_report_and_superseded_receipts_do_not_override_current_ledger(tmp_path, monkeypatch, state):
    path = create_ledger(tmp_path, START)
    bad = {"status": "blocked", "human_takeover": True, "error_type": "RequestHumanTakeover",
           "reason": "unconfirmed_page", "evidence": {"status": "uncertain", "human_takeover": True}}
    with sqlite3.connect(path) as db:
        db.execute("UPDATE routine SET status=?,report=? WHERE serial=?", (state, json.dumps(bad), SERIAL))
    before = path.read_bytes()
    old_at = START - timedelta(seconds=1)
    old = report_file(tmp_path, "old.json", old_at, bad)
    # Copying/touching an old report cannot turn its embedded event time into a new failure.
    report_file(tmp_path, "old-touched.json", old_at, bad, modified_at=START)
    original_open = Path.open

    def guarded_open(self, *args, **kwargs):
        assert self != old, "Pre-start files must be excluded before opening"
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded_open)
    observed = s.read_evidence(tmp_path, SERIAL, START, since=START)
    assert observed["receipts"] == []
    assert observed["rows"][0]["status"] == state
    assert path.read_bytes() == before
    row = sample(0, 1)
    row["evidence"] = observed
    row["status"]["routines"]["daily"].update(
        source="metrics", status="blocked", reason="unconfirmed_page", operations=[bad])
    assessment = s.Assessment(options(), since=START)
    assessment.record(row)
    assert final(assessment)["checks"]["scheduler_and_safety"] == "pass"
    assert final(assessment)["failures"] == []


@pytest.mark.parametrize("state", ["blocked", "uncertain"])
def test_current_unsafe_ledger_row_fails_even_with_healthy_report_and_dashboard(tmp_path, state):
    path = create_ledger(tmp_path, START)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE routine SET status=?, report=? WHERE serial=?",
                   (state, json.dumps({"ok": True, "completed": True, "status": "completed"}), SERIAL))
    observed = s.read_evidence(tmp_path, SERIAL, START, since=START)

    def mutate(row):
        if row["sequence"] == 1:
            row["evidence"] = observed

    report = final(full_assessment(mutate))
    assert report["status"] == "failed"
    assert any(f["code"] == "unsafe_state:" + state for f in report["failures"])


def test_new_poststart_harvest_failure_is_an_event_even_after_ledger_recovers(tmp_path):
    path = create_ledger(tmp_path, START + timedelta(seconds=60))
    at = START + timedelta(seconds=30)
    report_file(tmp_path, "new-harvest-failure.json", at, {
        "status": "blocked", "reason": "harvest_reward_unverified", "human_takeover": True})
    with sqlite3.connect(path) as db:
        db.execute("UPDATE routine SET status='running',report='{}' WHERE serial=?", (SERIAL,))
    # The report predates today's 04:00 reset but occurred after this observer started.
    observed = s.read_evidence(tmp_path, SERIAL, START + timedelta(seconds=60), since=START)
    assert observed["rows"][0]["status"] == "running"
    failures = [r for r in observed["receipts"] if r.get("status") == "blocked"]
    assert len(failures) == 1
    assert failures[0]["report_at"] == at.isoformat()

    def mutate(row):
        if row["sequence"] == 2:
            row["evidence"]["receipts"] = observed["receipts"]

    assessment = full_assessment(mutate)
    report = final(assessment)
    assert report["status"] == "failed"
    assert report["failures"] == [{"code": "unsafe_state:blocked", "count": 1,
                                    "first_sequence": 2, "last_sequence": 2}]


@pytest.mark.parametrize("state", ["running", "pending", "retry"])
def test_replaying_old_sample_uses_current_row_not_nested_ledger_or_dashboard_errors(state):
    def mutate(row):
        current = {"source": "ledger:DailyRoutine:" + s.period(s.stamp(row["observed_at"])),
                   "task": "DailyRoutine", "period": s.period(s.stamp(row["observed_at"])), "status": state}
        row["evidence"]["rows"] = [current]
        row["evidence"]["receipts"] = [
            {"source": current["source"], "status": "blocked", "human_takeover": True}]
        row["status"]["routines"]["daily"].update(
            status="blocked", source="metrics", operations=[{"status": "blocked"}])
        row["status"]["routines"]["weekly"].update(
            status="retry", operations=[{"status": "blocked", "reason": "unconfirmed_page"}])
    assert final(full_assessment(mutate))["status"] == "accepted"


def test_old_run_summary_without_ledger_does_not_count_as_current_hazard():
    def mutate(row):
        row["status"]["routines"]["weekly"].update(
            source="run", status="blocked", time=(START - timedelta(seconds=1)).isoformat())
    assert final(full_assessment(mutate))["status"] == "accepted"


def test_poststart_dashboard_report_remains_failure_after_ledger_recovers():
    def mutate(row):
        if row["sequence"] == 2:
            at = s.stamp(row["observed_at"])
            row["evidence"]["rows"] = [{"task": "DailyRoutine", "period": s.period(at), "status": "running"}]
            row["status"]["routines"]["daily"].update(
                source="run", time=at.isoformat(), status="blocked", reason="harvest_reward_unverified")
    report = final(full_assessment(mutate))
    assert report["status"] == "failed"
    assert report["failures"][0]["first_sequence"] == 2
    assert report["failures"][0]["last_sequence"] == 2


def test_observer_passes_fixed_start_cutoff_even_before_first_response(tmp_path):
    clock = Clock()
    seen = []

    def fetch(*_):
        clock.seconds += 2
        return snapshot(clock.now())

    def collect(_root, _serial, at, since=None):
        seen.append((since, at))
        result = evidence(at)
        if len(seen) == 1:
            result["receipts"] = [{"status": "blocked", "reason": "harvest_reward_unverified",
                                   "report_at": (START + timedelta(seconds=1)).isoformat()}]
        return result

    _, report = s.run_observer(options(tmp_path, duration=60), fetch=fetch, evidence=collect,
                              now=clock.now, monotonic=clock.monotonic, sleep=clock.sleep)
    assert len(seen) >= 3
    assert all(since == START and at > since for since, at in seen)
    assert report["evidence_since"] == START.isoformat()
    assert report["checks"]["scheduler_and_safety"] == "fail"
    assert report["failures"][0]["code"] == "unsafe_state:blocked"
