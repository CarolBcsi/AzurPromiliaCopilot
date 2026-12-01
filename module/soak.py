"""Read-only, sampled soak evidence. No scheduler/device imports or control calls.

Acceptance covers this observer's sampling contract, not all release criteria.
Missing samples, stale clocks and interruptions cannot count as healthy uptime.
"""

from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import http.client
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import time
from urllib.parse import urlsplit
import uuid
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
CHINA = ZoneInfo("Asia/Shanghai")
MIN_SECONDS = 24 * 60 * 60
MAX_BYTES = 8 * 1024 * 1024
TASKS = {"daily": "DailyRoutine", "weekly": "WeeklyRoutine"}
BAD_STATES = {"fatal", "failed", "blocked", "uncertain", "takeover", "human_takeover"}
BAD_REASONS = {"routine_takeover_latched", "supervisor_lost", "process_disappeared"}
WAIT_STATES = {"retry", "deferred", "cooldown", "pending", "waiting_material", "waiting_next_run"}
RECEIPT_KEYS = ("status", "reason", "error_type", "fatal", "human_takeover", "retryable",
                "ok", "completed", "next_run", "attempt", "failures")
RESET_KEYS = ("period", "requested_at", "started_at", "stop_requested",
              "ready_for_startup", "startup_complete", "reason")


class PollError(ValueError):
    """An observer-generated diagnostic code, safe to persist without response text."""


def stamp(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
        return parsed if parsed.tzinfo is not None else None
    except ValueError:
        return None


def period(at, kind="daily"):
    day = (at.astimezone(CHINA) - timedelta(hours=4)).date()
    if kind == "weekly":
        day -= timedelta(days=day.weekday())
    return day.isoformat()


def pick(value, keys):
    return {key: value[key] for key in keys if key in value} if isinstance(value, dict) else {}


def endpoint(url):
    """Pin localhost to an IP; never resolve hostnames, proxy, or follow redirects."""
    if not isinstance(url, str) or any(c.isspace() or ord(c) < 32 for c in url):
        raise ValueError("URL must be a loopback HTTP /api/status URL")
    parsed = urlsplit(url)
    host = parsed.hostname
    if (parsed.scheme != "http" or not host or parsed.username is not None
            or parsed.password is not None or parsed.path != "/api/status"
            or parsed.query or parsed.fragment):
        raise ValueError("URL must be a loopback HTTP /api/status URL without credentials or query")
    host = "127.0.0.1" if host == "localhost" else host
    if "%" in host or not ipaddress.ip_address(host).is_loopback:
        raise ValueError("URL host must be a literal loopback IP or localhost")
    port = parsed.port if parsed.port is not None else 80
    if not 1 <= port <= 65535:
        raise ValueError("Invalid dashboard port")
    return host, port


def fetch_status(url, timeout):
    host, port = endpoint(url)
    with closing(http.client.HTTPConnection(host, port, timeout=timeout)) as conn:
        conn.request("GET", "/api/status", headers={"Accept": "application/json", "Cache-Control": "no-cache"})
        response = conn.getresponse()
        if response.status != 200:
            raise PollError("http_status_" + str(response.status))
        body = response.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise PollError("status_too_large")
        return json.loads(body, parse_constant=reject_constant)


def reject_constant(_value):
    raise PollError("nonfinite_json")


@dataclass(frozen=True)
class Options:
    serial: str
    url: str = "http://127.0.0.1:22467/api/status"
    duration: float = MIN_SECONDS
    interval: float = 30
    timeout: float = 5
    root: Path = ROOT
    output: Path | None = None

    def validate(self):
        endpoint(self.url)
        match = re.fullmatch(r"127\.0\.0\.1:([1-9]\d{0,4})", self.serial)
        if not match or not 1 <= int(match[1]) <= 65535:
            raise ValueError("Serial must be 127.0.0.1:<port>")
        for key in ("duration", "interval", "timeout"):
            value = getattr(self, key)
            if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                raise ValueError(key + " must be finite and positive seconds")
        if self.interval > 60 or self.timeout > self.interval:
            raise ValueError("interval must be <=60 seconds and timeout <=interval")
        self.output_path()

    def output_path(self):
        root = Path(self.root).resolve()
        runs = root / "runs"
        path = self.output or Path("runs/soak") / (
            datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:8])
        path = Path(path)
        path = path if path.is_absolute() else root / path
        resolved = path.resolve()
        if runs.is_symlink() or runs not in resolved.parents:
            raise ValueError("output must be a new directory below this repository's ignored runs/")
        return resolved


def receipt_nodes(value, depth=0):
    """Only current documented containers; previous/recovered_from are historical."""
    if depth > 12:
        return
    if isinstance(value, list):
        for child in value:
            yield from receipt_nodes(child, depth + 1)
    elif isinstance(value, dict):
        yield value
        for key in ("routine", "routines", "report", "failure", "schedule", "last_run",
                    "runs", "results", "evidence", "daily", "weekly", "maintenance", "orders"):
            if key in value:
                yield from receipt_nodes(value[key], depth + 1)


def read_evidence(root, serial, at, since=None):
    """Read current ledger decisions and reports since observer start, without writes."""
    root = Path(root)
    result = {"rows": [], "periods": [], "resets": [], "receipts": [], "warnings": []}

    def extract(report, source, *, current_row=False):
        for node in receipt_nodes(report):
            kind = node.get("kind")
            if kind in TASKS and isinstance(node.get("period"), str):
                result["periods"].append({"source": source, "kind": kind, "period": node["period"]})
            receipt = pick(node, RECEIPT_KEYS)
            uncertain = node.get("uncertain")
            if isinstance(uncertain, dict) and uncertain.get("effect") in {"financial", "irreversible"}:
                receipt["financial_uncertainty"] = True
            # The row's decision supersedes old report/native failures retained for recovery.
            if receipt and not current_row:
                result["receipts"].append({"source": source, **receipt})
            reset = node.get("reset_restart")
            if isinstance(reset, dict):
                result["resets"].append({"source": source, **pick(reset, RESET_KEYS)})

    path = root / "config" / ("apc_" + serial.rsplit(":", 1)[1] + ".routine.sqlite3")
    if path.is_file() and not path.is_symlink():
        try:
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=.2)) as db:
                db.execute("PRAGMA query_only=ON")
                db.row_factory = sqlite3.Row
                rows = db.execute(
                    "SELECT task,period,status,attempts,next_run,report FROM routine WHERE serial=? "
                    "AND ((task='DailyRoutine' AND period=?) OR (task='WeeklyRoutine' AND period=?) "
                    "OR status='uncertain') LIMIT 100", (serial, period(at), period(at, "weekly")))
                for row in rows:
                    item = dict(row)
                    raw = item.pop("report")
                    source = "ledger:" + item["task"] + ":" + item["period"]
                    result["rows"].append({"source": source, **item})
                    if len(raw) > MAX_BYTES:
                        raise ValueError("ledger_report_too_large")
                    extract(json.loads(raw, parse_constant=reject_constant), source, current_row=True)
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='actor_state'").fetchone():
                    row = db.execute("SELECT state FROM actor_state WHERE serial=? AND actor='_reset_restart'",
                                     (serial,)).fetchone()
                    if row and len(row[0]) <= MAX_BYTES:
                        state = json.loads(row[0], parse_constant=reject_constant)
                        if isinstance(state, dict):
                            result["resets"].append({"source": "ledger:actor_state:_reset_restart",
                                                     **pick(state, RESET_KEYS)})
        except (sqlite3.Error, OSError, ValueError, TypeError):
            result["warnings"].append("ledger_unavailable_or_invalid")
    else:
        result["warnings"].append("ledger_missing")
    try:
        paths = sorted((p for p in (root / "runs").glob("*.json")
                        if not p.is_symlink() and (since is None or p.stat().st_mtime >= since.timestamp())),
                       key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        paths = []
        result["warnings"].append("reports_unavailable")
    if len(paths) > 200:
        result["warnings"].append("reports_scan_limited")
    for path in paths[:200]:
        try:
            if path.is_symlink() or path.stat().st_size > MAX_BYTES:
                continue
            with path.open(encoding="utf-8") as handle:
                raw = handle.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                continue
            report = json.loads(raw, parse_constant=reject_constant)
            if not isinstance(report, dict) or report.get("serial") != serial:
                continue
            report_at = stamp(report.get("time")) or datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
            if (report_at > at or (since is not None and report_at < since)
                    or (since is None and period(report_at) != period(at))):
                continue
            source = "report:" + path.name
            before = len(result["receipts"])
            extract(report, source)
            for receipt in result["receipts"][before:]:
                receipt["report_at"] = report_at.isoformat()
        except (OSError, ValueError, TypeError):
            result["warnings"].append("report_unavailable_or_invalid")
    return result


def status_snapshot(raw, serial, observed_at, interval):
    if not isinstance(raw, dict) or raw.get("serial") != serial:
        raise PollError("status_serial_mismatch")
    server = stamp(raw.get("server_time"))
    if server is None or not -5 <= (observed_at - server).total_seconds() <= max(5, interval * 2):
        raise PollError("status_clock_stale_or_invalid")
    if not isinstance(raw.get("supervisor"), dict) or not isinstance(raw.get("routines"), dict):
        raise PollError("status_schema_invalid")
    # Dashboard logs and CSRF capability tokens are deliberately not persisted.
    return pick(raw, ("serial", "server_time", "supervisor", "routines", "resources", "battlepass",
                      "queue", "next_run", "next_task", "recent_runs", "history", "warnings", "last_run"))


class Assessment:
    def __init__(self, options, since=None):
        self.options = options
        self.since = since
        self.samples = self.successes = self.missed = 0
        self.failures = {}
        self.unknown = {}
        self.waits = Counter()
        self.warnings = Counter()
        self.gaps = []
        self.crossings = []
        self.previous = None
        self.first = self.last = None
        self.segment = self.longest = self.covered = 0.0
        self.identity = None
        self.server_time = None

    def finding(self, target, key, sample):
        item = target.setdefault(key, {"code": key, "count": 0, "first_sequence": sample["sequence"]})
        item.update(count=item["count"] + 1, last_sequence=sample["sequence"])

    @staticmethod
    def has_period(sample, kind, expected):
        summary = sample["status"].get("routines", {}).get(kind, {})
        if (isinstance(summary, dict) and summary.get("period") == expected
                and summary.get("source") in {"ledger", "run"}):
            return True
        return (any(row.get("task") == TASKS[kind] and row.get("period") == expected
                    for row in sample["evidence"].get("rows", []))
                or any(row.get("kind") == kind and row.get("period") == expected
                       for row in sample["evidence"].get("periods", [])))

    def record(self, sample):
        self.samples += 1
        self.first = self.first or sample["observed_at"]
        self.last = sample["observed_at"]
        self.missed += sample.get("missed_polls", 0)
        self.warnings.update(sample.get("evidence", {}).get("warnings", []))
        if not sample["ok"]:
            self.finding(self.unknown, "poll_failed:" + sample.get("error", "unknown"), sample)
            self.previous = None
            self.segment = 0
            return
        self.successes += 1
        status = sample["status"]
        at = stamp(sample["observed_at"])
        server = stamp(status["server_time"])
        stale_clock = self.server_time is not None and server <= self.server_time
        if stale_clock:
            self.finding(self.unknown, "server_clock_not_advancing", sample)
            self.segment = 0
        else:
            self.server_time = server
        if self.previous is not None:
            previous = self.previous
            elapsed = sample["elapsed_seconds"] - previous["elapsed_seconds"]
            wall = (at - stamp(previous["observed_at"])).total_seconds()
            clean = (0 < elapsed <= self.options.interval * 1.5 and wall > 0
                     and abs(wall - elapsed) <= max(2, self.options.interval * .1)
                     and not sample.get("missed_polls") and not stale_clock)
            if not clean:
                self.gaps.append({"before_sequence": previous["sequence"], "after_sequence": sample["sequence"],
                                  "monotonic_seconds": elapsed, "wall_seconds": wall,
                                  "reason": "server_clock_not_advancing" if stale_clock else "sample_or_clock_gap"})
                self.segment = 0
            else:
                self.segment += elapsed
                self.covered += elapsed
                self.longest = max(self.longest, self.segment)
                if period(at) != period(stamp(previous["observed_at"])):
                    boundary = datetime.fromisoformat(period(at)).replace(hour=4, tzinfo=CHINA)
                    self.crossings.append({"at": boundary.isoformat(), "period": period(at),
                                           "sequence": sample["sequence"],
                                           "daily_before_observed": self.has_period(
                                               previous, "daily", period(stamp(previous["observed_at"]))),
                                           "daily_after_observed": False, "restart_receipt": None,
                                           "weekly_boundary": boundary.weekday() == 0,
                                           "weekly_before_period": period(stamp(previous["observed_at"]), "weekly"),
                                           "weekly_after_period": period(at, "weekly"),
                                           "weekly_before_observed": self.has_period(
                                               previous, "weekly", period(stamp(previous["observed_at"]), "weekly")),
                                           "weekly_after_observed": False})
        self.previous = None if stale_clock else sample
        supervisor = status["supervisor"]
        required = {"status", "mode", "owned", "pid", "supervisor_pid", "external_busy"}
        if not required <= supervisor.keys():
            self.finding(self.unknown, "scheduler_ownership_fields_missing", sample)
        elif not (supervisor["status"] == "running" and supervisor["mode"] in {"schedule", "unattended24h"}
                  and supervisor["owned"] is True and supervisor["external_busy"] is False
                  and all(type(supervisor[k]) is int and supervisor[k] > 0 for k in ("pid", "supervisor_pid"))):
            self.finding(self.failures, "scheduler_not_running_owned_and_live", sample)
        else:
            identity = (supervisor["pid"], supervisor["supervisor_pid"], supervisor.get("started_at"))
            if self.identity is not None and identity != self.identity:
                self.finding(self.failures, "scheduler_identity_changed", sample)
            self.identity = identity
        ledger_rows = sample["evidence"].get("rows", [])
        ledger_sources = {row.get("source") for row in ledger_rows if row.get("source")}
        current_rows = {(row.get("task"), row.get("period")) for row in ledger_rows}
        receipts = [supervisor, *ledger_rows]
        # Also honor row authority when replaying samples written before receipt narrowing.
        receipts.extend(row for row in sample["evidence"].get("receipts", [])
                        if row.get("source") not in ledger_sources or "report_at" in row)
        cutoff = self.since or stamp(self.first)
        for item in status.get("recent_runs", []) + status.get("history", []):
            if isinstance(item, dict):
                report_at = stamp(item.get("ended_at", item.get("time")))
                if report_at and cutoff <= report_at <= at:
                    receipts.append(item)
        for kind, row in status["routines"].items():
            if isinstance(row, dict) and (row.get("status") == "uncertain"
                                         or kind in TASKS and row.get("period") == period(at, kind)):
                if row.get("source") == "run":
                    report_at = stamp(row.get("time"))
                    if report_at and cutoff <= report_at <= at:
                        receipts.append(row)
                    continue
                if (TASKS.get(kind), row.get("period")) not in current_rows:
                    receipts.append(row)
                # Operations may be old native receipts under a current retry/running decision.
        for receipt in receipts:
            if "report_at" in receipt:
                report_at = stamp(receipt["report_at"])
                if report_at is None or not cutoff <= report_at <= at:
                    continue
            state, reason = receipt.get("status"), receipt.get("reason")
            if (state in BAD_STATES or reason in BAD_REASONS | BAD_STATES or receipt.get("fatal") is True
                    or receipt.get("human_takeover") is True
                    or receipt.get("financial_uncertainty") is True
                    or receipt.get("error_type") == "RequestHumanTakeover"):
                self.finding(self.failures, "unsafe_state:" + str(state or reason or "takeover"), sample)
            if state in WAIT_STATES or receipt.get("retryable") is True:
                self.waits[state or "retryable"] += 1
        for crossing in self.crossings:
            if self.has_period(sample, "daily", crossing["period"]):
                crossing["daily_after_observed"] = True
            if self.has_period(sample, "weekly", crossing["weekly_after_period"]):
                crossing["weekly_after_observed"] = True
            for reset in sample["evidence"].get("resets", []):
                requested, started = stamp(reset.get("requested_at")), stamp(reset.get("started_at"))
                if (reset.get("period") == crossing["period"] and requested and started
                        and stamp(crossing["at"]) <= requested <= started <= at
                        and reset.get("ready_for_startup") is True and reset.get("startup_complete") is True
                        and ((reset.get("stop_requested") is True and reset.get("reason") == "reset_stop_confirmed")
                             or (reset.get("stop_requested") is False
                                 and reset.get("reason") == "cold_start_after_reset"))):
                    crossing["restart_receipt"] = reset

    def report(self, *, finished=False, termination="observer_in_progress"):
        continuity = (finished and termination == "duration_reached" and not self.gaps and not self.missed
                      and self.samples == self.successes and self.longest >= MIN_SECONDS)
        reset_ok = bool(self.crossings) and all(c["daily_before_observed"] and c["daily_after_observed"]
                                              and c["restart_receipt"] for c in self.crossings)
        checks = {
            "continuous_24h": "pass" if continuity else "incomplete",
            "scheduler_and_safety": "fail" if self.failures else "incomplete" if self.unknown or not self.samples else "pass",
            "reset_0400": "pass" if reset_ok else "incomplete",
        }
        verdict = ("incomplete" if not continuity else "failed" if self.failures else
                   "incomplete" if self.unknown or not reset_ok else "accepted")
        return {"schema_version": 1, "scope": "sampled_production_soak", "status": verdict,
                "accepted": verdict == "accepted", "finished": finished, "termination": termination,
                "serial": self.options.serial, "url": self.options.url,
                "started_at": self.first, "ended_at": self.last,
                "evidence_since": self.since.isoformat() if self.since else self.first,
                "policy": {"required_continuous_seconds": MIN_SECONDS,
                           "requested_duration_seconds": self.options.duration,
                           "interval_seconds": self.options.interval,
                           "request_timeout_seconds": self.options.timeout,
                           "maximum_sample_gap_seconds": self.options.interval * 1.5,
                           "reset_timezone": "Asia/Shanghai", "reset_local_time": "04:00"},
                "observation": {"samples": self.samples, "successful_polls": self.successes,
                                "failed_polls": self.samples - self.successes, "missed_polls": self.missed,
                                "covered_seconds": self.covered, "longest_continuous_seconds": self.longest,
                                "gaps": self.gaps},
                "checks": checks, "reset_crossings": self.crossings,
                "failures": list(self.failures.values()), "unknowns": list(self.unknown.values()),
                "retry_cooldown_observations": dict(self.waits), "evidence_warnings": dict(self.warnings),
                "duplicate_spend": {"status": "unproven", "proven_absent": False,
                                    "reason": "Snapshots and aggregate balances are not a complete spend audit."},
                "limitations": ["Sampling cannot rule out events between polls or prove task-thread progress.",
                                "Liveness is dashboard-reported worker and supervisor process liveness.",
                                "Weekly period observations do not prove weekly budget correctness.",
                                "Acceptance is not full-release signoff or proof of no duplicate spending.",
                                "No final report, or finished=false, means an incomplete observation."]}


def write_report(directory, report):
    path = directory / "report.json.tmp"
    with path.open("w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=True, allow_nan=False, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    path.replace(directory / "report.json")


def run_observer(options, *, fetch=fetch_status, evidence=read_evidence,
                 monotonic=time.monotonic, now=lambda: datetime.now(timezone.utc), sleep=time.sleep):
    """Run only on explicit CLI invocation; dependency injection keeps tests inert."""
    options.validate()
    output = options.output_path()
    output.mkdir(parents=True, mode=0o700, exist_ok=False)
    since = now()
    assessment = Assessment(options, since=since)
    write_report(output, assessment.report())
    start = monotonic()
    deadline = start
    end = start + options.duration
    termination = "duration_reached"
    try:
        with (output / "samples.ndjson").open("x", encoding="utf-8") as samples:
            while True:
                sleep(max(0, deadline - monotonic()))
                began = monotonic()
                sample = {"sequence": assessment.samples + 1, "ok": False,
                          "missed_polls": max(0, int((began - deadline) // options.interval))}
                try:
                    raw = fetch(options.url, options.timeout)
                    at = now()
                    received = monotonic()
                    sample.update(observed_at=at.isoformat(), elapsed_seconds=received - start,
                                  request_seconds=received - began)
                    if received - began > options.timeout:
                        raise PollError("request_exceeded_timeout")
                    sample["status"] = status_snapshot(raw, options.serial, at, options.interval)
                    sample["evidence"] = evidence(options.root, options.serial, at, since=since)
                    sample["ok"] = True
                except (OSError, ValueError, TypeError, http.client.HTTPException) as exc:
                    sample["error"] = str(exc) if isinstance(exc, PollError) else type(exc).__name__
                if "observed_at" not in sample:
                    sample.update(observed_at=now().isoformat(), elapsed_seconds=monotonic() - start,
                                  request_seconds=monotonic() - began)
                # Persist the sample before permitting it to contribute to acceptance.
                samples.write(json.dumps(sample, ensure_ascii=True, allow_nan=False) + "\n")
                samples.flush()
                os.fsync(samples.fileno())
                assessment.record(sample)
                write_report(output, assessment.report())
                if assessment.samples == 1:
                    # Measure the requested span between observations, not before the first HTTP response.
                    end = start + sample["elapsed_seconds"] + options.duration
                if sample["elapsed_seconds"] >= end - start:
                    break
                deadline = min(end, deadline + (sample["missed_polls"] + 1) * options.interval)
    except KeyboardInterrupt:
        termination = "interrupted"
    except Exception as exc:
        termination = "observer_error:" + type(exc).__name__
    report = assessment.report(finished=True, termination=termination)
    write_report(output, report)
    return output, report
