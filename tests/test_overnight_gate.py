import json
from datetime import datetime, timedelta
from pathlib import Path

from dev_tools.overnight_gate import evaluate_soak_gate, format_markdown_report, main


def _fmt(dt: datetime) -> str:
    return dt.strftime('%Y-%m-%d %H:%M:%S.000')


def _make_run_lines(start: datetime, task: str, duration_s: int = 30, extra=()):
    lines = [f'{_fmt(start)} | INFO | Scheduler: Start task `{task}`']
    for offset_s, level, msg in extra:
        lines.append(f'{_fmt(start + timedelta(seconds=offset_s))} | {level} | {msg}')
    end = start + timedelta(seconds=duration_s)
    lines.append(f'{_fmt(end)} | INFO | Scheduler: End task `{task}`')
    return lines


def _write_clean_overnight_logs(log_dir: Path):
    """Build two daily log files spanning 22:00 -> 06:30 across 04:00 server day rollover."""
    day1 = []
    day2 = []
    t0 = datetime(2026, 12, 5, 22, 0, 0)
    for hour in range(0, 9):
        ts = t0 + timedelta(hours=hour)
        # Skip exact 04:00:00, run at 04:05:00 post-rollover
        if ts.hour == 4:
            ts = ts + timedelta(minutes=5)
        target = day1 if ts.day == 5 else day2
        target.extend(_make_run_lines(ts, 'Dungeon', 45))
        target.extend(_make_run_lines(ts + timedelta(minutes=2), 'DailyQuest', 20))
        target.extend(_make_run_lines(ts + timedelta(minutes=4), 'Freebies', 25, extra=[
            (5, 'INFO', 'Journey claim JOURNEY_CHEST_970'),
            (10, 'WARNING', '发现异色/特殊头目 异色森彩灵蝶'),
            (11, 'INFO', 'Shiny OnePush alert sent: 已零攻击保护并留存打码截图'),
            (12, 'INFO', '[StarlinkCards] [white, blue, chromatic]'),
            (13, 'INFO', 'Skip 1000091 chromatic card'),
        ]))

    (log_dir / '2026-12-05_apc.txt').write_text('\n'.join(day1) + '\n', encoding='utf-8')
    (log_dir / '2026-12-06_apc.txt').write_text('\n'.join(day2) + '\n', encoding='utf-8')


class TestOvernightSoakGate:
    def test_clean_8h_soak_across_day_rollover_passes_with_zero_false_positives(self, tmp_path: Path):
        _write_clean_overnight_logs(tmp_path)
        report = evaluate_soak_gate(log_dir=tmp_path, window_hours=8.0, require_day_rollover=True)

        assert report.passed is True
        assert report.day_rollover_survived is True
        assert report.day_rollover_boundaries == ['2026-12-06 04:00:00']
        assert report.safety_violations == []
        for task_name in ('Dungeon', 'DailyQuest', 'Freebies'):
            res = report.tasks[task_name]
            assert res.ready_to_enable is True
            assert res.completion_rate == 1.0
            assert res.game_stuck_errors == 0
            assert res.too_many_click_errors == 0
            assert res.unhandled_tracebacks == 0

        md = format_markdown_report(report)
        assert 'PASS' in md
        assert '`Freebies`' in md

    def test_stuck_too_many_click_and_traceback_fail_only_offending_task(self, tmp_path: Path):
        lines = []
        base = datetime(2026, 12, 6, 3, 0, 0)
        # Clean task across 04:00
        lines.extend(_make_run_lines(base, 'DailyQuest', 20))
        lines.extend(_make_run_lines(base + timedelta(hours=2), 'DailyQuest', 20))

        # Task with GameStuckError (does not print End task)
        stuck_ts = base + timedelta(minutes=10)
        lines.append(f'{_fmt(stuck_ts)} | INFO | Scheduler: Start task `HomeCook`')
        lines.append(f'{_fmt(stuck_ts + timedelta(seconds=15))} | ERROR | GameStuckError: Unknown ui page')

        # Task with GameTooManyClickError
        click_ts = base + timedelta(minutes=20)
        lines.append(f'{_fmt(click_ts)} | INFO | Scheduler: Start task `Shop`')
        lines.append(f'{_fmt(click_ts + timedelta(seconds=10))} | ERROR | GameTooManyClickError: SHOP_FREE_CLAIM')

        # Task with multi-line Python traceback
        tb_ts = base + timedelta(minutes=30)
        lines.append(f'{_fmt(tb_ts)} | INFO | Scheduler: Start task `KiboDuel`')
        lines.append(f'{_fmt(tb_ts + timedelta(seconds=5))} | ERROR | Traceback (most recent call last):')
        lines.append('  File "tasks/kiboduel/duel.py", line 10, in run')
        lines.append('ValueError: bad ocr')
        lines.append(f'{_fmt(tb_ts + timedelta(seconds=6))} | INFO | Scheduler: End task `KiboDuel`')

        (tmp_path / '2026-12-06_apc.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')

        report = evaluate_soak_gate(log_dir=tmp_path, window_hours=8.0, require_day_rollover=True)
        assert report.passed is False
        assert report.tasks['DailyQuest'].ready_to_enable is True
        assert report.tasks['HomeCook'].ready_to_enable is False
        assert report.tasks['HomeCook'].game_stuck_errors == 1
        assert report.tasks['Shop'].ready_to_enable is False
        assert report.tasks['Shop'].too_many_click_errors == 1
        assert report.tasks['KiboDuel'].ready_to_enable is False
        assert report.tasks['KiboDuel'].unhandled_tracebacks == 1
        assert report.tasks['KiboDuel'].completed == 0

        # Gating specifically on DailyQuest passes!
        dq_gate = evaluate_soak_gate(
            log_dir=tmp_path, window_hours=8.0, require_day_rollover=True, target_tasks=['DailyQuest']
        )
        assert dq_gate.passed is True

    def test_rolling_window_ignores_old_errors_and_checks_rollover_requirement(self, tmp_path: Path):
        lines = []
        # Old error 12 hours before end
        old = datetime(2026, 12, 5, 18, 0, 0)
        lines.append(f'{_fmt(old)} | INFO | Scheduler: Start task `Dungeon`')
        lines.append(f'{_fmt(old + timedelta(seconds=10))} | ERROR | GameStuckError: old')

        # Clean 4-hour daytime window (06:00 -> 10:00, does NOT cross 04:00)
        for h in (6, 7, 8, 9, 10):
            lines.extend(_make_run_lines(datetime(2026, 12, 6, h, 0, 0), 'Dungeon', 30))

        (tmp_path / '2026-12-06_apc.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')

        # With require_day_rollover=True -> fails because 04:00 wasn't crossed
        r_req = evaluate_soak_gate(log_dir=tmp_path, window_hours=8.0, require_day_rollover=True)
        assert r_req.passed is False
        assert r_req.tasks['Dungeon'].game_stuck_errors == 0
        assert any('day_rollover' in b for b in r_req.blockers)

        # With require_day_rollover=False -> passes cleanly
        r_no = evaluate_soak_gate(log_dir=tmp_path, window_hours=8.0, require_day_rollover=False)
        assert r_no.passed is True
        assert r_no.tasks['Dungeon'].ready_to_enable is True

    def test_completion_rate_threshold(self, tmp_path: Path):
        lines = []
        t = datetime(2026, 12, 6, 1, 0, 0)
        # 19 clean runs + 1 interrupted run (no End task before next Start) = 95.0%
        for i in range(19):
            lines.extend(_make_run_lines(t + timedelta(minutes=15 * i), 'Home', 20))
        lines.append(f'{_fmt(t + timedelta(minutes=15 * 19))} | INFO | Scheduler: Start task `Home`')
        lines.extend(_make_run_lines(t + timedelta(minutes=15 * 20), 'DailyQuest', 20))

        (tmp_path / '2026-12-06_apc.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')

        r95 = evaluate_soak_gate(
            log_dir=tmp_path, window_hours=8.0, min_completion_rate=0.95,
            require_day_rollover=True, target_tasks=['Home'],
        )
        assert r95.tasks['Home'].completion_rate == 0.95
        assert r95.passed is True

        r96 = evaluate_soak_gate(
            log_dir=tmp_path, window_hours=8.0, min_completion_rate=0.96,
            require_day_rollover=True, target_tasks=['Home'],
        )
        assert r96.passed is False

    def test_safety_invariant_violations_fail_gate(self, tmp_path: Path):
        t = datetime(2026, 12, 6, 3, 50, 0)
        lines = []
        # 1. Shiny attacked
        lines.extend(_make_run_lines(t, 'KiboFarm', 20, extra=[
            (5, 'WARNING', '发现异色/特殊头目 异色森彩灵蝶'),
            (8, 'INFO', 'Combat start: attacking target'),
        ]))
        # 2. 1000091 rainbow card thrown
        lines.extend(_make_run_lines(t + timedelta(minutes=15), 'KiboCatch', 20, extra=[
            (5, 'INFO', 'Card selected: 1000091 幻彩的星结卡'),
        ]))
        # 3. 5-star selector box claimed
        lines.extend(_make_run_lines(t + timedelta(minutes=25), 'Freebies', 20, extra=[
            (5, 'INFO', 'Journey claim JOURNEY_CHEST_300 时光留驻之约 1520901'),
        ]))
        (tmp_path / '2026-12-06_apc.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')

        report = evaluate_soak_gate(log_dir=tmp_path, window_hours=8.0, require_day_rollover=True)
        assert report.passed is False
        rules = {v.rule for v in report.safety_violations}
        assert rules == {'shiny_attacked', 'rainbow_card_thrown', 'selector_box_claimed'}
        assert all(not r.ready_to_enable for r in report.tasks.values())

    def test_cli_writes_json_and_markdown_reports(self, tmp_path: Path):
        log_dir = tmp_path / 'logs'
        log_dir.mkdir()
        _write_clean_overnight_logs(log_dir)
        json_out = tmp_path / 'gate.json'
        md_out = tmp_path / 'gate.md'

        rc = main([
            '--log-dir', str(log_dir),
            '--window-hours', '8',
            '--json-out', str(json_out),
            '--md-out', str(md_out),
        ])
        assert rc == 0
        payload = json.loads(json_out.read_text(encoding='utf-8'))
        assert payload['passed'] is True
        assert payload['day_rollover_survived'] is True
        assert 'DailyQuest' in payload['tasks']
        assert '# APC Overnight Endurance Soak Gate Report' in md_out.read_text(encoding='utf-8')
