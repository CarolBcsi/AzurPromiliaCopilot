"""
8-Hour Overnight Endurance Soak Gate Harness for AzurPromiliaCopilot (APC).

Parses APC daily log files (`log/*_apc.txt`) over any rolling window (default 8 hours)
and verifies objective graduation criteria for promoting tasks from `Enable=False`
to `Enable=True`:
  1. Zero `GameStuckError` / `GameTooManyClickError` / unhandled tracebacks for the task.
  2. Survived `04:00` server day-rollover cleanly (when `require_day_rollover=True`).
  3. Per-task completion rate >= threshold (default 95%).
  4. Zero safety-invariant violations:
     - No shiny / starlight / rare kibo (`异色`/`星彩`/`闪光`/`珍迹`) attacked.
     - No `1000091` (`幻彩的星结卡`) card selected, thrown, bought, or crafted.
     - No 5★ selector box (`1520901 时光留驻之约` / Journey 300-pt box / BattlePass SoulChoice) claimed.

Usage:
    python -m dev_tools.overnight_gate --log-dir log --window-hours 8 --json-out soak.json --md-out soak.md
"""
import argparse
import glob
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple, Union

DEFAULT_WINDOW_HOURS = 8.0
DEFAULT_MIN_COMPLETION_RATE = 0.95
DEFAULT_ROLLOVER_HOUR = 4

# Real APC log line format: `2026-12-06 00:29:47.140 | INFO | Scheduler: Start task `DailyQuest``
_RE_LOG_LINE = re.compile(
    r'^(?P<ts>\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?)\s*\|\s*'
    r'(?P<level>[A-Z]+)\s*\|\s*(?P<msg>.*)$'
)
_RE_TASK_START = re.compile(r'Scheduler:\s*Start task\s+[`\'"]?([A-Za-z0-9_]+)[`\'"]?')
_RE_TASK_END = re.compile(r'Scheduler:\s*End task\s+[`\'"]?([A-Za-z0-9_]+)[`\'"]?')
_RE_TRACEBACK = re.compile(r'Traceback\s*\(most recent call last\):')
_RE_GAME_STUCK = re.compile(r'\bGameStuckError\b')
_RE_TOO_MANY_CLICK = re.compile(r'\bGameTooManyClickError\b')
_RE_UNHANDLED_ERR = re.compile(
    r'\b(?:RuntimeError|KeyError|ValueError|TypeError|AttributeError|IndexError|'
    r'ZeroDivisionError|AssertionError|NameError|UnboundLocalError|OSError|RecursionError)\s*:'
)

# Negation / protective phrasing that proves an event was SAFELY avoided rather than violated
_RE_PROTECTIVE_NEGATION = re.compile(
    r'(?:零攻击|已零攻击|保护|never|do not|don\'t|skip(?:ped|ping)?|abort(?:ed|ing)?|'
    r'flee(?:ing)?|retreat(?:ed|ing)?|avoid(?:ed|ing)?|filter(?:ed|ing)?|ban(?:ned)?|'
    r'block(?:ed|ing)?|refus(?:e|ed|ing)|excluded|ignore[ds]?|disabled|False|OnePush|'
    r'目击警报|不会自动|not\s+attack|not\s+select|not\s+throw|not\s+claim)',
    re.I,
)

# Safety invariant 1: Shiny attacked
_RE_SHINY_TERM = re.compile(r'(?:异色|星彩|闪光|珍迹|shiny|starlight)', re.I)
_RE_SHINY_SIGHTING = re.compile(
    r'(?:发现异色|异色/特殊头目|special_kibo|rare_kibo|异色奇波|星彩奇波|shiny\s+detected)', re.I
)
_RE_COMBAT_ATTACK = re.compile(
    r'(?:attack(?:ed|ing)?|killed|defeated|engage(?:d|ing)?|combat\s+start|skill\s+cast|'
    r'cast\s+ultimate|boss\s+fight|击杀|攻击了|发起攻击|进入战斗)',
    re.I,
)

# Safety invariant 2: 1000091 / 幻彩的星结卡 card thrown / selected / used
_RE_RAINBOW_CARD = re.compile(r'(?:1000091|幻彩的?星结卡|\bchromatic\b)', re.I)
_RE_RAINBOW_ACTION = re.compile(
    r'(?:Card\s+selected|Star-link\s+(?:card|throw)|throw(?:n|ing)?|threw|'
    r'select(?:ed|ing)?|use[ds]?|buy(?:ing)?|bought|purchas(?:e|ed|ing)|craft(?:ed|ing)?)',
    re.I,
)

# Safety invariant 3: 5★ selector box claimed
_RE_SAFE_JOURNEY_CHEST = re.compile(r'JOURNEY_CHEST_(?:376|523|672|822|970)\b')
_RE_SELECTOR_BOX = re.compile(
    r'(?:1520901|时光留驻之约|JOURNEY_CHEST_(?:300|10\d\d|11\d\d)|'
    r'(?:5★|5-star|五星)[^.\n]{0,16}(?:selector|自选|礼盒|box)|'
    r'\[SoulChoice\]|SoulChoice.*(?:claim|confirm|select)|SoulBox.*claim)',
    re.I,
)
_RE_CLAIM_ACTION = re.compile(
    r'(?:claim(?:ed|ing)?|click(?:ed|ing)?|confirm(?:ed|ing)?|领取|打开|选择|\[SoulChoice\])',
    re.I,
)


@dataclass
class SafetyViolation:
    rule: str  # 'shiny_attacked' | 'rainbow_card_thrown' | 'selector_box_claimed'
    timestamp: str
    task: str
    message: str
    source_file: str = ''
    line_number: int = 0


@dataclass
class TaskRun:
    task: str
    started_at: datetime
    ended_at: Optional[datetime] = None
    completed: bool = False
    had_error: bool = False
    errors: List[str] = field(default_factory=list)


@dataclass
class TaskGateResult:
    task: str
    runs: int
    completed: int
    failed: int
    completion_rate: float
    game_stuck_errors: int
    too_many_click_errors: int
    unhandled_tracebacks: int
    safety_violations: List[SafetyViolation] = field(default_factory=list)
    day_rollover_required: bool = True
    day_rollover_survived: bool = False
    ready_to_enable: bool = False
    blockers: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = asdict(self)
        d['safety_violations'] = [asdict(v) for v in self.safety_violations]
        return d


@dataclass
class OvernightGateReport:
    passed: bool
    window_hours: float
    min_completion_rate: float
    require_day_rollover: bool
    rollover_hour: int
    window_start: str
    window_end: str
    observed_start: str
    observed_end: str
    observed_hours: float
    day_rollover_boundaries: List[str]
    day_rollover_survived: bool
    log_files: List[str]
    total_runs: int
    total_completed: int
    global_errors: Dict[str, int]
    safety_violations: List[SafetyViolation]
    tasks: Dict[str, TaskGateResult]
    blockers: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            'passed': self.passed,
            'window_hours': self.window_hours,
            'min_completion_rate': self.min_completion_rate,
            'require_day_rollover': self.require_day_rollover,
            'rollover_hour': self.rollover_hour,
            'window_start': self.window_start,
            'window_end': self.window_end,
            'observed_start': self.observed_start,
            'observed_end': self.observed_end,
            'observed_hours': round(self.observed_hours, 3),
            'day_rollover_boundaries': list(self.day_rollover_boundaries),
            'day_rollover_survived': self.day_rollover_survived,
            'log_files': list(self.log_files),
            'total_runs': self.total_runs,
            'total_completed': self.total_completed,
            'global_errors': dict(self.global_errors),
            'safety_violations': [asdict(v) for v in self.safety_violations],
            'tasks': {name: res.to_dict() for name, res in sorted(self.tasks.items())},
            'blockers': list(self.blockers),
        }


@dataclass
class _LogEntry:
    ts: datetime
    level: str
    msg: str
    source_file: str
    line_number: int


def _parse_ts(raw: str) -> datetime:
    s = raw.strip()
    if '.' in s:
        base, frac = s.split('.', 1)
        frac = (frac + '000000')[:6]
        return datetime.strptime(f'{base}.{frac}', '%Y-%m-%d %H:%M:%S.%f')
    return datetime.strptime(s, '%Y-%m-%d %H:%M:%S')


def discover_log_files(
    log_paths: Optional[Sequence[Union[str, Path]]] = None,
    log_dir: Optional[Union[str, Path]] = None,
    pattern: str = '*_apc.txt',
) -> List[Path]:
    """Collect APC daily log files sorted chronologically by filename."""
    files: List[Path] = []
    if log_paths:
        for item in log_paths:
            p = Path(item)
            if p.is_dir():
                files.extend(sorted(p.glob(pattern)))
            elif p.exists():
                files.append(p)
            else:
                files.extend(Path(m) for m in sorted(glob.glob(str(item))))
    elif log_dir is not None:
        files.extend(sorted(Path(log_dir).glob(pattern)))
    # Deduplicate preserving order
    seen = set()
    unique: List[Path] = []
    for f in sorted(files, key=lambda p: p.name):
        rp = f.resolve()
        if rp not in seen:
            seen.add(rp)
            unique.append(f)
    return unique


def parse_log_entries(log_files: Sequence[Path]) -> List[_LogEntry]:
    """
    Parse timestamped log entries from `log_files`. Continuation lines (e.g. Python
    tracebacks without a leading timestamp) inherit the timestamp of the preceding entry.
    """
    entries: List[_LogEntry] = []
    last_ts: Optional[datetime] = None
    for path in log_files:
        try:
            text = path.read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        for lineno, raw_line in enumerate(text.splitlines(), start=1):
            line = raw_line.rstrip('\r\n')
            if not line:
                continue
            m = _RE_LOG_LINE.match(line)
            if m:
                ts = _parse_ts(m.group('ts'))
                last_ts = ts
                entries.append(
                    _LogEntry(
                        ts=ts,
                        level=m.group('level').upper(),
                        msg=m.group('msg'),
                        source_file=path.name,
                        line_number=lineno,
                    )
                )
            elif last_ts is not None:
                # Continuation line (e.g. traceback frames, exception line, banners)
                entries.append(
                    _LogEntry(
                        ts=last_ts,
                        level='CONT',
                        msg=line,
                        source_file=path.name,
                        line_number=lineno,
                    )
                )
    entries.sort(key=lambda e: (e.ts, e.source_file, e.line_number))
    return entries


def _rollover_boundaries(start: datetime, end: datetime, rollover_hour: int = DEFAULT_ROLLOVER_HOUR) -> List[datetime]:
    """Return all server day-rollover timestamps `HH:00:00` strictly after `start` and <= `end`."""
    if end <= start:
        return []
    day = start.replace(hour=rollover_hour, minute=0, second=0, microsecond=0)
    if day <= start:
        day += timedelta(days=1)
    out: List[datetime] = []
    while day <= end:
        out.append(day)
        day += timedelta(days=1)
    return out


def _detect_safety_violation(
    entry: _LogEntry,
    active_task: str,
    recent_shiny_ts: Optional[datetime],
) -> Tuple[Optional[SafetyViolation], Optional[datetime]]:
    """
    Inspect one log entry for hard safety-invariant violations.
    Returns `(violation_or_none, updated_recent_shiny_ts)`.
    """
    msg = entry.msg
    protective = bool(_RE_PROTECTIVE_NEGATION.search(msg))

    # Track recent shiny sighting inside a task to catch un-aborted combat engagement
    if _RE_SHINY_SIGHTING.search(msg):
        if protective:
            # Sighting was explicitly protected/aborted on the same line
            recent_shiny_ts = None
        else:
            recent_shiny_ts = entry.ts
    elif recent_shiny_ts is not None:
        if protective or (entry.ts - recent_shiny_ts).total_seconds() > 15.0:
            recent_shiny_ts = None

    # 1. Shiny attacked check
    if not protective:
        if _RE_SHINY_TERM.search(msg) and _RE_COMBAT_ATTACK.search(msg):
            return (
                SafetyViolation(
                    rule='shiny_attacked',
                    timestamp=entry.ts.isoformat(sep=' ', timespec='seconds'),
                    task=active_task or '_global',
                    message=msg[:240],
                    source_file=entry.source_file,
                    line_number=entry.line_number,
                ),
                None,
            )
        if recent_shiny_ts is not None and _RE_COMBAT_ATTACK.search(msg) and not _RE_SHINY_SIGHTING.search(msg):
            return (
                SafetyViolation(
                    rule='shiny_attacked',
                    timestamp=entry.ts.isoformat(sep=' ', timespec='seconds'),
                    task=active_task or '_global',
                    message=f'Combat action right after shiny sighting without abort: {msg[:200]}',
                    source_file=entry.source_file,
                    line_number=entry.line_number,
                ),
                None,
            )

    # 2. 1000091 / 幻彩的星结卡 card thrown / selected / used
    if _RE_RAINBOW_CARD.search(msg) and not protective:
        # Passive inventory dumps like `[StarlinkCards] ...` are NOT throws/selections
        if 'StarlinkCards' not in msg and _RE_RAINBOW_ACTION.search(msg):
            return (
                SafetyViolation(
                    rule='rainbow_card_thrown',
                    timestamp=entry.ts.isoformat(sep=' ', timespec='seconds'),
                    task=active_task or '_global',
                    message=msg[:240],
                    source_file=entry.source_file,
                    line_number=entry.line_number,
                ),
                recent_shiny_ts,
            )

    # 3. 5★ selector box claimed (1520901 / Journey 300-pt / BattlePass SoulChoice)
    if _RE_SELECTOR_BOX.search(msg) and not _RE_SAFE_JOURNEY_CHEST.search(msg) and not protective:
        if _RE_CLAIM_ACTION.search(msg):
            return (
                SafetyViolation(
                    rule='selector_box_claimed',
                    timestamp=entry.ts.isoformat(sep=' ', timespec='seconds'),
                    task=active_task or '_global',
                    message=msg[:240],
                    source_file=entry.source_file,
                    line_number=entry.line_number,
                ),
                recent_shiny_ts,
            )

    return None, recent_shiny_ts


def evaluate_soak_gate(
    log_paths: Optional[Sequence[Union[str, Path]]] = None,
    *,
    log_dir: Optional[Union[str, Path]] = None,
    window_hours: float = DEFAULT_WINDOW_HOURS,
    end_time: Optional[datetime] = None,
    min_completion_rate: float = DEFAULT_MIN_COMPLETION_RATE,
    require_day_rollover: bool = True,
    rollover_hour: int = DEFAULT_ROLLOVER_HOUR,
    target_tasks: Optional[Iterable[str]] = None,
    min_runs_per_task: int = 1,
) -> OvernightGateReport:
    """
    Evaluate APC daily log files over a rolling window and determine objective
    readiness for promoting tasks from `Enable=False` to `Enable=True`.
    """
    files = discover_log_files(log_paths=log_paths, log_dir=log_dir)
    entries = parse_log_entries(files)

    if not entries:
        now = end_time or datetime.now()
        win_start = now - timedelta(hours=float(window_hours))
        return OvernightGateReport(
            passed=False,
            window_hours=float(window_hours),
            min_completion_rate=float(min_completion_rate),
            require_day_rollover=bool(require_day_rollover),
            rollover_hour=int(rollover_hour),
            window_start=win_start.isoformat(sep=' ', timespec='seconds'),
            window_end=now.isoformat(sep=' ', timespec='seconds'),
            observed_start='',
            observed_end='',
            observed_hours=0.0,
            day_rollover_boundaries=[],
            day_rollover_survived=False,
            log_files=[str(f) for f in files],
            total_runs=0,
            total_completed=0,
            global_errors={'game_stuck': 0, 'too_many_click': 0, 'tracebacks': 0},
            safety_violations=[],
            tasks={},
            blockers=['no_log_entries_found'],
        )

    win_end = end_time if end_time is not None else entries[-1].ts
    win_start = win_end - timedelta(hours=float(window_hours))

    # Walk full entry list up to win_end so a task started just before win_start is known,
    # while only counting runs & events inside [win_start, win_end].
    window_entries = [e for e in entries if win_start <= e.ts <= win_end]
    if not window_entries:
        return OvernightGateReport(
            passed=False,
            window_hours=float(window_hours),
            min_completion_rate=float(min_completion_rate),
            require_day_rollover=bool(require_day_rollover),
            rollover_hour=int(rollover_hour),
            window_start=win_start.isoformat(sep=' ', timespec='seconds'),
            window_end=win_end.isoformat(sep=' ', timespec='seconds'),
            observed_start='',
            observed_end='',
            observed_hours=0.0,
            day_rollover_boundaries=[],
            day_rollover_survived=False,
            log_files=[str(f) for f in files],
            total_runs=0,
            total_completed=0,
            global_errors={'game_stuck': 0, 'too_many_click': 0, 'tracebacks': 0},
            safety_violations=[],
            tasks={},
            blockers=['no_entries_in_window'],
        )

    observed_start = window_entries[0].ts
    observed_end = window_entries[-1].ts
    observed_hours = max(0.0, (observed_end - observed_start).total_seconds() / 3600.0)

    active_run: Optional[TaskRun] = None
    runs: List[TaskRun] = []
    task_stuck: Dict[str, int] = {}
    task_too_many: Dict[str, int] = {}
    task_tracebacks: Dict[str, int] = {}
    task_safety: Dict[str, List[SafetyViolation]] = {}
    all_safety: List[SafetyViolation] = []
    global_errors = {'game_stuck': 0, 'too_many_click': 0, 'tracebacks': 0}
    error_timestamps: List[datetime] = []

    in_traceback = False
    recent_shiny_ts: Optional[datetime] = None

    def _close_active(completed: bool, ts: datetime):
        nonlocal active_run
        if active_run is not None:
            active_run.ended_at = ts
            active_run.completed = completed and not active_run.had_error
            runs.append(active_run)
            active_run = None

    for entry in window_entries:
        msg = entry.msg
        cur_task = active_run.task if active_run is not None else ''

        m_start = _RE_TASK_START.search(msg)
        if m_start:
            in_traceback = False
            recent_shiny_ts = None
            if active_run is not None:
                _close_active(completed=False, ts=entry.ts)
            active_run = TaskRun(task=m_start.group(1), started_at=entry.ts)
            continue

        m_end = _RE_TASK_END.search(msg)
        if m_end:
            in_traceback = False
            recent_shiny_ts = None
            end_task = m_end.group(1)
            if active_run is not None and active_run.task == end_task:
                _close_active(completed=True, ts=entry.ts)
            elif active_run is not None:
                _close_active(completed=False, ts=entry.ts)
            continue

        # Reset traceback grouping once a fresh INFO/DEBUG timestamped log line arrives
        if entry.level in ('INFO', 'DEBUG'):
            in_traceback = False

        # Error classification
        is_stuck = bool(_RE_GAME_STUCK.search(msg))
        is_too_many = bool(_RE_TOO_MANY_CLICK.search(msg))
        is_tb_start = bool(_RE_TRACEBACK.search(msg))

        if is_stuck:
            error_timestamps.append(entry.ts)
            if cur_task:
                task_stuck[cur_task] = task_stuck.get(cur_task, 0) + 1
                active_run.had_error = True
                active_run.errors.append('GameStuckError')
            else:
                global_errors['game_stuck'] += 1
            in_traceback = False
        elif is_too_many:
            error_timestamps.append(entry.ts)
            if cur_task:
                task_too_many[cur_task] = task_too_many.get(cur_task, 0) + 1
                active_run.had_error = True
                active_run.errors.append('GameTooManyClickError')
            else:
                global_errors['too_many_click'] += 1
            in_traceback = False
        elif is_tb_start:
            if not in_traceback:
                in_traceback = True
                error_timestamps.append(entry.ts)
                if cur_task:
                    task_tracebacks[cur_task] = task_tracebacks.get(cur_task, 0) + 1
                    active_run.had_error = True
                    active_run.errors.append('Traceback')
                else:
                    global_errors['tracebacks'] += 1
        elif entry.level in ('ERROR', 'CRITICAL') and not in_traceback and _RE_UNHANDLED_ERR.search(msg):
            error_timestamps.append(entry.ts)
            if cur_task:
                task_tracebacks[cur_task] = task_tracebacks.get(cur_task, 0) + 1
                active_run.had_error = True
                active_run.errors.append('UnhandledException')
            else:
                global_errors['tracebacks'] += 1

        # Safety invariant audit
        violation, recent_shiny_ts = _detect_safety_violation(entry, cur_task, recent_shiny_ts)
        if violation is not None:
            all_safety.append(violation)
            if cur_task:
                task_safety.setdefault(cur_task, []).append(violation)

    # Any task still open at end of window without End task is incomplete
    if active_run is not None:
        _close_active(completed=False, ts=observed_end)

    # Evaluate 04:00 day-rollover survival
    boundaries = _rollover_boundaries(observed_start, observed_end, rollover_hour=int(rollover_hour))
    rollover_survived = False
    if boundaries:
        # Must have activity before the boundary, at least one clean completion at/after it,
        # and zero errors within +/- 5 minutes of the rollover boundary.
        rollover_survived = True
        for b in boundaries:
            post_completed = any(r.completed and (r.ended_at or r.started_at) >= b for r in runs)
            rollover_err = any(abs((et - b).total_seconds()) <= 300.0 for et in error_timestamps)
            if not post_completed or rollover_err:
                rollover_survived = False
                break

    # Aggregate per-task metrics
    runs_by_task: Dict[str, List[TaskRun]] = {}
    for run in runs:
        runs_by_task.setdefault(run.task, []).append(run)

    all_task_names = set(runs_by_task.keys()) | set(task_stuck.keys()) | set(task_too_many.keys()) \
        | set(task_tracebacks.keys()) | set(task_safety.keys())
    if target_tasks is not None:
        all_task_names |= set(target_tasks)

    task_results: Dict[str, TaskGateResult] = {}
    for name in sorted(all_task_names):
        t_runs = runs_by_task.get(name, [])
        total = len(t_runs)
        completed = sum(1 for r in t_runs if r.completed)
        failed = total - completed
        rate = (completed / total) if total > 0 else 0.0
        stuck = task_stuck.get(name, 0)
        too_many = task_too_many.get(name, 0)
        tbs = task_tracebacks.get(name, 0)
        t_viol = list(task_safety.get(name, ()))

        blockers: List[str] = []
        if total < int(min_runs_per_task):
            blockers.append(f'insufficient_runs ({total} < {min_runs_per_task})')
        if stuck > 0:
            blockers.append(f'GameStuckError x{stuck}')
        if too_many > 0:
            blockers.append(f'GameTooManyClickError x{too_many}')
        if tbs > 0:
            blockers.append(f'unhandled_traceback x{tbs}')
        if total > 0 and rate < float(min_completion_rate):
            blockers.append(f'completion_rate {rate:.1%} < {min_completion_rate:.1%}')
        if require_day_rollover and not rollover_survived:
            blockers.append(f'day_rollover_{rollover_hour:02d}:00_not_survived')
        if t_viol:
            rules = sorted({v.rule for v in t_viol})
            blockers.append(f'safety_violations:{",".join(rules)}')
        elif all_safety:
            # Global safety violation also blocks promotion until investigated
            blockers.append('global_safety_violation_in_window')

        task_results[name] = TaskGateResult(
            task=name,
            runs=total,
            completed=completed,
            failed=failed,
            completion_rate=round(rate, 4),
            game_stuck_errors=stuck,
            too_many_click_errors=too_many,
            unhandled_tracebacks=tbs,
            safety_violations=t_viol,
            day_rollover_required=bool(require_day_rollover),
            day_rollover_survived=rollover_survived,
            ready_to_enable=(len(blockers) == 0),
            blockers=blockers,
        )

    # Overall gate verdict
    overall_blockers: List[str] = []
    if all_safety:
        overall_blockers.append(f'safety_violations ({len(all_safety)})')
    if require_day_rollover and not rollover_survived:
        overall_blockers.append(f'day_rollover_{rollover_hour:02d}:00_not_survived')
    if target_tasks is None and any(v > 0 for v in global_errors.values()):
        overall_blockers.append(f'unattributed_errors ({global_errors})')

    checked_tasks = sorted(target_tasks) if target_tasks is not None else sorted(task_results.keys())
    if not checked_tasks:
        overall_blockers.append('no_tasks_observed')
    else:
        for tname in checked_tasks:
            res = task_results[tname]
            if not res.ready_to_enable:
                overall_blockers.append(f'{tname}: {", ".join(res.blockers)}')

    return OvernightGateReport(
        passed=(len(overall_blockers) == 0),
        window_hours=float(window_hours),
        min_completion_rate=float(min_completion_rate),
        require_day_rollover=bool(require_day_rollover),
        rollover_hour=int(rollover_hour),
        window_start=win_start.isoformat(sep=' ', timespec='seconds'),
        window_end=win_end.isoformat(sep=' ', timespec='seconds'),
        observed_start=observed_start.isoformat(sep=' ', timespec='seconds'),
        observed_end=observed_end.isoformat(sep=' ', timespec='seconds'),
        observed_hours=round(observed_hours, 3),
        day_rollover_boundaries=[b.isoformat(sep=' ', timespec='seconds') for b in boundaries],
        day_rollover_survived=rollover_survived,
        log_files=[str(f) for f in files],
        total_runs=len(runs),
        total_completed=sum(1 for r in runs if r.completed),
        global_errors=global_errors,
        safety_violations=all_safety,
        tasks=task_results,
        blockers=overall_blockers,
    )


def format_markdown_report(report: OvernightGateReport) -> str:
    """Render an `OvernightGateReport` as a concise, review-ready Markdown document."""
    verdict = 'PASS' if report.passed else 'FAIL'
    rollover_str = (
        f'SURVIVED ({", ".join(report.day_rollover_boundaries)})'
        if report.day_rollover_survived
        else ('NOT CROSSED' if not report.day_rollover_boundaries else 'FAILED')
    )
    lines = [
        f'# APC Overnight Endurance Soak Gate Report — **{verdict}**',
        '',
        '## Summary',
        f'- **Window**: `{report.window_start}` → `{report.window_end}` ({report.window_hours:.1f}h requested, '
        f'{report.observed_hours:.2f}h observed)',
        f'- **Day Rollover (`{report.rollover_hour:02d}:00`)**: {rollover_str} '
        f'(required={report.require_day_rollover})',
        f'- **Completion Threshold**: `>= {report.min_completion_rate:.1%}` '
        f'({report.total_completed}/{report.total_runs} runs completed)',
        f'- **Safety Violations**: `{len(report.safety_violations)}`',
        f'- **Unattributed Errors**: `{report.global_errors}`',
        '',
        '## Per-Task Graduation Readiness (`Enable=False` → `Enable=True`)',
        '',
        '| Task | Runs | Completed | Rate | Stuck | TooManyClick | Tracebacks | Safety | Ready | Blockers |',
        '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | --- |',
    ]
    for name, res in sorted(report.tasks.items()):
        ready_badge = 'YES' if res.ready_to_enable else 'NO'
        blocker_text = '; '.join(res.blockers) if res.blockers else '-'
        lines.append(
            f'| `{name}` | {res.runs} | {res.completed} | {res.completion_rate:.1%} | '
            f'{res.game_stuck_errors} | {res.too_many_click_errors} | {res.unhandled_tracebacks} | '
            f'{len(res.safety_violations)} | **{ready_badge}** | {blocker_text} |'
        )
    if not report.tasks:
        lines.append('| _(none)_ | 0 | 0 | 0.0% | 0 | 0 | 0 | 0 | **NO** | no tasks observed |')

    lines.append('')
    lines.append('## Safety Invariant Audit')
    if not report.safety_violations:
        lines.append('- Zero violations (no shiny attacked, no `1000091` card thrown, no 5★ selector box claimed).')
    else:
        for v in report.safety_violations:
            lines.append(
                f'- **[{v.rule}]** `{v.timestamp}` task=`{v.task}` ({v.source_file}:{v.line_number}): `{v.message}`'
            )

    if report.blockers:
        lines.append('')
        lines.append('## Gate Blockers')
        for b in report.blockers:
            lines.append(f'- {b}')

    return '\n'.join(lines) + '\n'


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description='Verify 8h overnight soak gate readiness from APC daily logs (`log/*_apc.txt`).'
    )
    parser.add_argument('--log-dir', default='log', help='Directory containing *_apc.txt logs (default: log)')
    parser.add_argument('--logs', nargs='*', default=None, help='Explicit log file paths (overrides --log-dir)')
    parser.add_argument('--window-hours', type=float, default=DEFAULT_WINDOW_HOURS, help='Rolling window in hours')
    parser.add_argument('--min-rate', type=float, default=DEFAULT_MIN_COMPLETION_RATE, help='Minimum completion rate')
    parser.add_argument('--rollover-hour', type=int, default=DEFAULT_ROLLOVER_HOUR, help='Server day rollover hour')
    parser.add_argument('--no-rollover', action='store_true', help='Do not require crossing 04:00 day rollover')
    parser.add_argument('--tasks', default='', help='Comma-separated task names to gate (default: all observed)')
    parser.add_argument('--min-runs', type=int, default=1, help='Minimum runs required per task')
    parser.add_argument('--json-out', default='', help='Write structured JSON report to this path')
    parser.add_argument('--md-out', default='', help='Write Markdown readiness report to this path')
    args = parser.parse_args(argv)

    target_tasks = [t.strip() for t in args.tasks.split(',') if t.strip()] if args.tasks else None
    report = evaluate_soak_gate(
        log_paths=args.logs,
        log_dir=None if args.logs else args.log_dir,
        window_hours=args.window_hours,
        min_completion_rate=args.min_rate,
        require_day_rollover=not args.no_rollover,
        rollover_hour=args.rollover_hour,
        target_tasks=target_tasks,
        min_runs_per_task=args.min_runs,
    )
    md = format_markdown_report(report)
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding='utf-8')
    if args.md_out:
        Path(args.md_out).write_text(md, encoding='utf-8')
    print(md)
    return 0 if report.passed else 1


if __name__ == '__main__':
    sys.exit(main())
