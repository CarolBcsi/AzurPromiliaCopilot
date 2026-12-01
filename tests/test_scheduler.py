"""Headless Alasio integration, with simulated Android observations and no ADB."""
import json
import importlib.util
import signal
import subprocess
import sys
import time as wall_time
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from types import ModuleType

import pytest
import msgspec
from alasio.backend.worker.bridge import BackendBridge
from alasio.base.background import BackgroundManager
from alasio.base.exception import RequestHumanTakeover
from alasio.base.scheduler.task_record import TaskRecord
from alasio.base.scheduler import scheduler as framework
from alasio.base.scheduler.scheduler import SchedulerStop
from alasio.config.base import config_task
from alasio.config.entry import mod_scheduler
from alasio.config.table.config import AlasioConfigTable
from alasio.config.table.key import AlasioKeyTable
from alasio.ext import env
from alasio.ext.path import PathStr

from module import lifecycle, main, map_task, monthly_card, rewards
from module.config.config import Config
from module.config.routine.routine_model import RoutineSettings
from module.main import CHINA, ROUTINES, Scheduler, reset_window, validate_routine_report


def action(name='claim_reward'):
    return {'task': name, 'completed': True, 'verified': True,
            'evidence': {'before': 'claimable', 'after': 'claimed'}}


def completed_report():
    return {'ok': True, 'completed': True, 'reason': 'verified',
            'required': ['claim_reward'], 'results': [action()]}


@pytest.fixture
def wall(monkeypatch):
    now = [datetime(2026, 12, 1, 0, 32, tzinfo=CHINA)]

    class ClockDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            value = now[0]
            return value.astimezone(tz) if tz else value.astimezone().replace(tzinfo=None)

    monkeypatch.setattr(mod_scheduler, 'datetime', ClockDateTime)
    for module in (main, framework, config_task):
        monkeypatch.setattr(module, 'getnow', lambda: now[0])
    return now


@pytest.fixture
def routine(monkeypatch):
    """Only the incoming routine boundary is simulated; queue/config/ledger are real."""
    module = ModuleType('module.routine')

    class Routine:
        def __init__(self, config, device):
            self.config, self.device = config, device

        def run(self):
            self.device.actions.append(self.config.task)
            return completed_report()

    module.Routine = Routine
    monkeypatch.setitem(sys.modules, 'module.routine', module)
    return Routine


class ReplayDevice:
    serial = 'offline'

    def __init__(self):
        self.page = 'home'
        self.actions = []
        self.crashes = 0

    def foreground_package(self):
        return 'com.manjuu.promilia' if self.game_running() else 'com.android.launcher3'

    def game_running(self):
        return self.page != 'home'

    def launch_game(self):
        self.actions.append('launch')
        self.page = 'title'

    def stop_game(self):
        self.actions.append('stop')
        self.page = 'home'

    def screenshot(self):
        frame = self.page
        if self.crashes and self.page == 'title':
            self.crashes -= 1
            self.page = 'home'
        return frame

    def tap(self, x, y):
        action, self.page = {
            ('title', 640, 555): ('enter', 'world'),
            ('world', 125, 117): ('open', 'map'),
            ('map', 1237, 36): ('close', 'world'),
        }[self.page, x, y]
        self.actions.append(action)


@pytest.fixture
def rig(tmp_path, monkeypatch, wall, routine):
    monkeypatch.setattr(env, 'PROJECT_ROOT', PathStr.new(str(tmp_path)))
    monkeypatch.setenv('APC_SERIAL', '127.0.0.1:15562')
    # Framework table singletons key by config name, not PROJECT_ROOT.
    for cls in (AlasioConfigTable, AlasioKeyTable):
        monkeypatch.setattr(cls, '_singleton_instances', {})
    clock = [0.0]

    def sleep(seconds):
        clock[0] += seconds

    def observe(frame):
        return {'page': frame, 'confidence': 1.0, 'reason': 'matched'}

    monkeypatch.setattr(lifecycle, 'classify', observe)
    monkeypatch.setattr(map_task, 'classify', observe)
    monkeypatch.setattr(monthly_card, 'detect_monthly_card', lambda frame: {
        **observe(frame), 'identity_verified': False, 'layout_verified': False,
        'claim_button': 'unknown', 'claim_box': None, 'received': False, 'dismiss_box': None})
    monkeypatch.setattr(rewards, 'detect_rewards', lambda frame: {
        **observe(frame), 'close_visible': False})
    monkeypatch.setattr(lifecycle, 'ensure_world', partial(lifecycle.ensure_world, clock=lambda: clock[0], sleep=sleep))
    monkeypatch.setattr(map_task, 'run_round_trip', partial(map_task.run_round_trip, sleep=sleep))
    scheduler, device = Scheduler('apc_replay'), ReplayDevice()
    monkeypatch.setattr(scheduler, 'create_device', lambda: device)
    assert not BackendBridge().inited
    # Alasio normally creates a worker process per scheduler and closes its background manager.
    for cls in (BackgroundManager, TaskRecord):
        monkeypatch.setattr(cls, '_singleton_instance', None)
    BackendBridge().scheduler_stopping.clear()
    return scheduler, device


def test_schedule_defaults_to_daily_and_keeps_map_diagnostic(rig, wall):
    scheduler, device = rig
    assert not Config('apc_replay', 'MapRoundTrip').Scheduler.Enable
    result = scheduler.run_schedule(interval_minutes=17)
    assert (result['completed'], result['reason']) == (1, 'max_runs')
    assert result['last_run']['lifecycle']['reason'] == 'world_confirmed'
    assert device.actions == ['launch', 'enter', 'DailyRoutine']
    config = Config('apc_replay', 'MapRoundTrip')
    assert not config.Scheduler.Enable and config.MapSettings.IntervalMinutes == 17
    daily = Config('apc_replay', 'DailyRoutine')
    assert daily.Scheduler.Enable
    assert daily.Scheduler.ServerUpdate == '04:00'
    assert daily.Scheduler.NextRun == wall[0].replace(hour=4, minute=0)
    assert not BackendBridge().inited


@pytest.mark.parametrize('sig', [signal.SIGINT, signal.SIGTERM])
def test_signal_wakes_real_scheduler_wait(rig, monkeypatch, sig):
    scheduler, device = rig
    bridge = BackendBridge()
    original = bridge.send_worker_state
    previous_handler = signal.getsignal(sig)

    def notify(state):
        if state == 'scheduler-waiting':
            signal.raise_signal(sig)
        return original(state)

    monkeypatch.setattr(bridge, 'send_worker_state', notify)
    result = scheduler.run_schedule(max_runs=None)
    assert (result['completed'], result['reason']) == (2, sig.name)
    assert device.actions == ['launch', 'enter', 'DailyRoutine', 'WeeklyRoutine']
    assert signal.getsignal(sig) == previous_handler and not bridge.scheduler_stopping.is_set()


def test_second_cycle_after_game_only_idle(rig, monkeypatch, wall):
    scheduler, device = rig
    Config('apc_replay', 'DailyRoutine').RoutineSettings.IdleAction = 'stop_game'
    Config('apc_replay', 'WeeklyRoutine').Scheduler.Enable = False
    bridge = BackendBridge()
    original = bridge.send_worker_state
    states = []

    def notify(state):
        states.append(state)
        if state == 'scheduler-waiting':
            # Advance the framework's wait clock only after idle was actually entered.
            due = Config('apc_replay', 'DailyRoutine').Scheduler.NextRun
            assert due > wall[0]
            wall[0] = due.replace(microsecond=999999)
        return original(state)

    monkeypatch.setattr(bridge, 'send_worker_state', notify)
    result = scheduler.run_schedule(interval_minutes=5, max_runs=2)
    assert result['completed'] == 2 and result['reason'] == 'max_runs'
    assert states == ['scheduler-waiting', 'running']
    assert device.actions == ['launch', 'enter', 'DailyRoutine', 'stop', 'launch', 'enter', 'DailyRoutine']


def test_takeover_reaches_headless_cli(rig):
    scheduler, device = rig
    scheduler.ledger.save_actor_state('127.0.0.1:15562', '_reset_restart', {
        'period': '2026-11-30', 'ready_for_startup': True, 'stop_requested': True})
    device.page = 'login'
    with pytest.raises(RequestHumanTakeover) as error:
        scheduler.run_schedule()
    assert json.loads(str(error.value))['final_page'] == 'login'
    assert not device.actions


@pytest.mark.parametrize('crashes', [1, 2])
def test_crash_recovery_budget(rig, crashes):
    scheduler, device = rig
    device.crashes = crashes
    if crashes == 1:
        result = scheduler.run_once('MapRoundTrip')
        assert result['lifecycle']['recovered_from']['final_page'] == 'home'
        assert device.actions.count('open') == 1
    else:
        with pytest.raises(RequestHumanTakeover):
            scheduler.run_once('MapRoundTrip')
        assert 'open' not in device.actions
    assert device.actions.count('stop') == 1


def test_on_demand_hooks_do_not_run_map_or_change_schedule(rig):
    scheduler, device = rig
    config = Config('apc_replay', 'MapRoundTrip')
    before = config.Scheduler.NextRun
    assert scheduler.run_once('RestartGame')['ok']
    assert scheduler.run_once('GotoMain')['ok']
    assert scheduler.run_once('StopGame')['ok']
    for task in ('RestartDevice', 'StopDevice'):
        with pytest.raises(RequestHumanTakeover, match='unsupported'):
            scheduler.run_once(task)
    assert device.actions == ['stop', 'launch', 'enter', 'stop']
    assert Config('apc_replay', 'MapRoundTrip').Scheduler.NextRun == before


@pytest.mark.parametrize(('task', 'stamp', 'period', 'next_reset'), [
    ('DailyRoutine', '2026-12-01T00:32:00+08:00', '2026-11-30', '2026-12-01T04:00:00+08:00'),
    ('DailyRoutine', '2026-12-01T03:59:59+08:00', '2026-11-30', '2026-12-01T04:00:00+08:00'),
    ('DailyRoutine', '2026-12-01T04:00:00+08:00', '2026-12-01', '2026-12-02T04:00:00+08:00'),
    ('WeeklyRoutine', '2026-11-30T03:59:59+08:00', '2026-11-23', '2026-11-30T04:00:00+08:00'),
    ('WeeklyRoutine', '2026-11-30T04:00:00+08:00', '2026-11-30', '2026-12-07T04:00:00+08:00'),
    ('WeeklyRoutine', '2026-12-06T23:59:59+08:00', '2026-11-30', '2026-12-07T04:00:00+08:00'),
    ('DailyRoutine', '2026-12-31T20:00:00+00:00', '2027-01-01', '2027-01-02T04:00:00+08:00'),
])
def test_reset_calendar(task, stamp, period, next_reset):
    now = datetime.fromisoformat(stamp)
    expected = (period, datetime.fromisoformat(next_reset))
    assert reset_window(task, now) == expected
    assert reset_window(task, now.astimezone(timezone.utc)) == expected


def test_observed_reset_countdown():
    now = datetime(2026, 12, 1, 0, 32, tzinfo=CHINA)
    assert reset_window('DailyRoutine', now)[1] - now == timedelta(hours=3, minutes=28)


def test_both_routines_schedule_independently(rig, wall):
    scheduler, device = rig
    result = scheduler.run_schedule(max_runs=2)
    assert result['completed'] == 2
    assert device.actions == ['launch', 'enter', *ROUTINES]
    for task in ROUTINES:
        config = Config('apc_replay', task)
        period, reset = reset_window(task, wall[0])
        assert config.Scheduler.NextRun == reset
        row = scheduler.ledger.get('127.0.0.1:15562', task, period)
        assert row['status'] == 'completed' and row['attempts'] == 1
        assert row['progress']['claim_reward']['verified'] is True


def test_restart_does_not_force_completed_tasks_due(rig, monkeypatch, wall):
    scheduler, device = rig
    scheduler.run_once('DailyRoutine')
    scheduler.run_once('WeeklyRoutine')
    before = list(device.actions)
    # Simulate stale editable queue dates after evidence was committed.
    Config('apc_replay', 'DailyRoutine').Scheduler.NextRun = wall[0]
    other = Scheduler('apc_replay')
    monkeypatch.setattr(other, 'create_device', lambda: pytest.fail('Completed periods must not touch device'))

    def stop_on_wait(state):
        if state == 'scheduler-waiting':
            signal.raise_signal(signal.SIGTERM)

    monkeypatch.setattr(BackendBridge(), 'send_worker_state', stop_on_wait)
    result = other.run_schedule()
    assert result['completed'] == 0 and result['reason'] == 'SIGTERM'
    assert device.actions == before
    assert Config('apc_replay', 'DailyRoutine').Scheduler.NextRun == reset_window('DailyRoutine', wall[0])[1]


@pytest.mark.parametrize('report', [
    None, True, {}, {'ok': True},
    {**completed_report(), 'ok': 1},
    {**completed_report(), 'required': [], 'results': []},
    {**completed_report(), 'required': ['claim_reward', 'unfinished_action']},
    {**completed_report(), 'results': [action(), action()]},
    {**completed_report(), 'results': [{**action(), 'verified': False}]},
    {**completed_report(), 'results': [{**action(), 'evidence': {}}]},
    {**completed_report(), 'results': [{**action(), 'evidence': 'clicked'}]},
    {**completed_report(), 'results': [{**action(), 'completed': False}]},
    {**completed_report(), 'extra': float('nan')},
])
def test_invalid_completion_is_never_accepted(report):
    with pytest.raises(RequestHumanTakeover, match='invalid_routine_report'):
        validate_routine_report(report)


def test_invalid_report_stops_without_delaying_or_latching(rig, routine, monkeypatch):
    scheduler, _ = rig
    before = Config('apc_replay', 'DailyRoutine').Scheduler.NextRun
    monkeypatch.setattr(routine, 'run', lambda self: {'ok': True})
    with pytest.raises(RequestHumanTakeover, match='invalid_routine_report'):
        scheduler.run_schedule()
    assert Config('apc_replay', 'DailyRoutine').Scheduler.NextRun == before
    with pytest.raises(RequestHumanTakeover, match='invalid_routine_report'):
        scheduler.run_once()
    monkeypatch.setattr(routine, 'run', lambda self: completed_report())
    assert scheduler.run_once()['completed']


def test_retry_progress_and_budget_survive_new_scheduler(rig, routine, monkeypatch, wall):
    scheduler, device = rig
    partial_report = {'ok': False, 'completed': False, 'retryable': True, 'reason': 'transport_error',
                      'required': ['claim_reward', 'claim_weekly'], 'results': [action()]}
    observed = []

    def incomplete(self):
        observed.append(dict(self.config.routine_progress))
        self.config.routine_checkpoint(action())
        # A routine cannot advance its own queue behind the validator's back.
        self.config.task_delay(minute=1440)
        return partial_report

    monkeypatch.setattr(routine, 'run', incomplete)
    for attempt in range(1, 4):
        current = Scheduler('apc_replay')
        monkeypatch.setattr(current, 'create_device', lambda: device)
        current.config.init_task('DailyRoutine')
        assert current._run_task('DailyRoutine') is True
        delay = 15 if attempt < 3 else 60
        assert Config('apc_replay', 'DailyRoutine').Scheduler.NextRun == wall[0] + timedelta(minutes=delay)
        row = current.ledger.get('127.0.0.1:15562', 'DailyRoutine', reset_window('DailyRoutine', wall[0])[0])
        assert row['attempts'] == row['failures'] == attempt
        wall[0] += timedelta(minutes=15)
    assert observed == [{}, {'claim_reward': action()}, {'claim_reward': action()}]
    result = scheduler.run_once()
    assert result['cached'] and result['status'] == 'deferred' and not result['completed']
    wall[0] = row['next_run']
    result = scheduler.run_once()
    assert result['attempt'] == 4 and result['failures'] == 1 and result['status'] == 'retry'


def test_retry_wait_is_not_bypassed_by_run_once(rig, routine, monkeypatch, wall):
    scheduler, device = rig
    calls = []

    def incomplete(self):
        calls.append(self.config.task)
        return {**completed_report(), 'completed': False, 'retryable': True}

    monkeypatch.setattr(routine, 'run', incomplete)
    scheduler.run_once()
    result = scheduler.run_once()
    assert result['cached'] and not result['completed']
    assert calls == ['DailyRoutine']
    scheduler._reconcile_routines()
    assert Config('apc_replay', 'DailyRoutine').Scheduler.NextRun == wall[0] + timedelta(minutes=15)


def test_verified_partial_then_complete(rig, routine, monkeypatch, wall):
    scheduler, device = rig

    def partial_then_complete(self):
        results = list(self.config.routine_progress.values())
        if not results:
            self.config.routine_checkpoint(action('first'))
            return {'ok': True, 'completed': False, 'retryable': True, 'reason': 'waiting',
                    'required': ['first', 'second'], 'results': [action('first')]}
        assert results == [action('first')]
        return {'ok': True, 'completed': True, 'reason': 'verified',
                'required': ['first', 'second'], 'results': results + [action('second')]}

    monkeypatch.setattr(routine, 'run', partial_then_complete)
    assert not scheduler.run_once()['completed']
    wall[0] += timedelta(minutes=15)
    other = Scheduler('apc_replay')
    monkeypatch.setattr(other, 'create_device', lambda: device)
    other.config.init_task('DailyRoutine')
    assert other._run_task('DailyRoutine')
    assert Config('apc_replay', 'DailyRoutine').Scheduler.NextRun == reset_window('DailyRoutine', wall[0])[1]
    assert not hasattr(other.config, 'routine_checkpoint')


def test_interrupted_action_resumes_without_acknowledgement(rig, routine, monkeypatch, wall):
    scheduler, device = rig

    def interrupted(self):
        self.config.routine_checkpoint(action())
        raise SchedulerStop

    monkeypatch.setattr(routine, 'run', interrupted)
    with pytest.raises(SchedulerStop):
        scheduler.run_once()
    row = scheduler.ledger.get('127.0.0.1:15562', 'DailyRoutine', reset_window('DailyRoutine', wall[0])[0])
    assert row['status'] == 'interrupted' and row['progress'] == {'claim_reward': action()}
    assert not row['report']['completed']

    def recovered(self):
        assert self.config.routine_progress == {'claim_reward': action()}
        return completed_report()

    monkeypatch.setattr(routine, 'run', recovered)
    assert scheduler.run_once()['completed']


def test_unknown_state_does_not_latch_across_reset(rig, routine, monkeypatch, wall):
    scheduler, device = rig
    monkeypatch.setattr(routine, 'run', lambda self: {**completed_report(), 'human_takeover': True})
    with pytest.raises(RequestHumanTakeover):
        scheduler.run_once()
    wall[0] += timedelta(days=8)
    monkeypatch.setattr(routine, 'run', lambda self: completed_report())
    assert scheduler.run_once()['completed']


def test_attempt_crossing_reset_does_not_complete_new_period(rig, routine, monkeypatch, wall):
    scheduler, _ = rig
    wall[0] = datetime(2026, 12, 1, 3, 59, 59, tzinfo=CHINA)

    def crossing(self):
        wall[0] += timedelta(seconds=2)
        return completed_report()

    monkeypatch.setattr(routine, 'run', crossing)
    assert scheduler.run_once()['period'] == '2026-11-30'
    scheduler._reconcile_routines()
    assert Config('apc_replay', 'DailyRoutine').Scheduler.NextRun <= wall[0]
    assert scheduler.run_once()['period'] == '2026-12-01'


def test_new_period_clears_progress_and_attempt_count(rig, routine, monkeypatch, wall):
    scheduler, _ = rig
    observed = []

    def run(self):
        observed.append(dict(self.config.routine_progress))
        return completed_report()

    monkeypatch.setattr(routine, 'run', run)
    scheduler.run_once()
    wall[0] = reset_window('DailyRoutine', wall[0])[1]
    result = scheduler.run_once()
    assert observed == [{}, {}] and result['attempt'] == 1


def test_ledger_is_scoped_to_device(rig, monkeypatch):
    scheduler, device = rig
    scheduler.run_once()
    monkeypatch.setenv('APC_SERIAL', '127.0.0.1:15563')
    scheduler.run_once()
    assert device.actions.count('DailyRoutine') == 2


def test_disable_is_respected_and_empty_queue_is_error(rig):
    scheduler, device = rig
    for task in ROUTINES:
        Config('apc_replay', task).Scheduler.Enable = False
    with pytest.raises(RequestHumanTakeover, match='No task'):
        scheduler.run_schedule()
    assert not device.actions
    assert not Config('apc_replay', 'MapRoundTrip').Scheduler.Enable


def test_scheduled_map_remains_available_without_routine_credit(rig, wall):
    scheduler, device = rig
    for task in ROUTINES:
        Config('apc_replay', task).Scheduler.Enable = False
    Config('apc_replay', 'MapRoundTrip').Scheduler.Enable = True
    assert scheduler.run_schedule(interval_minutes=17)['completed'] == 1
    assert device.actions == ['launch', 'enter', 'open', 'close']
    assert Config('apc_replay', 'MapRoundTrip').Scheduler.NextRun == wall[0] + timedelta(minutes=17)
    assert scheduler.ledger.get('127.0.0.1:15562', 'DailyRoutine', '2026-11-30') is None


def test_scheduled_restart_advances_hook_only(rig, wall):
    scheduler, device = rig
    before = Config('apc_replay', 'DailyRoutine').Scheduler.NextRun
    scheduler.config.init_task('RestartGame')
    assert scheduler._run_task('RestartGame')
    assert Config('apc_replay', 'RestartGame').Scheduler.NextRun == reset_window('DailyRoutine', wall[0])[1]
    assert Config('apc_replay', 'DailyRoutine').Scheduler.NextRun == before
    assert device.actions == ['stop', 'launch', 'enter']


def test_stop_before_dispatch_never_touches_device(rig):
    scheduler, device = rig
    bridge = BackendBridge()
    bridge.scheduler_stopping.set()
    try:
        with pytest.raises(SchedulerStop):
            scheduler.run_once()
    finally:
        bridge.scheduler_stopping.clear()
    assert not device.actions


def test_busy_worker_cannot_replay_or_acknowledge(rig):
    scheduler, device = rig
    with scheduler.ledger.lock():
        with pytest.raises(RequestHumanTakeover, match='routine_worker_busy'):
            scheduler.run_once()
        with pytest.raises(RequestHumanTakeover, match='routine_worker_busy'):
            scheduler.acknowledge_takeover('DailyRoutine')
    assert not device.actions


def test_missing_incoming_routine_fails_before_device(rig, monkeypatch):
    scheduler, device = rig
    monkeypatch.setitem(sys.modules, 'module.routine', None)
    with pytest.raises(RequestHumanTakeover, match='ModuleNotFoundError'):
        scheduler.run_schedule()
    assert not device.actions


def test_safe_incomplete_retries_in_real_queue_without_success_credit(rig, routine, monkeypatch, wall):
    scheduler, device = rig
    Config('apc_replay', 'WeeklyRoutine').Scheduler.Enable = False
    calls = []

    def run(self):
        calls.append(self.config.routine_period)
        if len(calls) == 1:
            return {**completed_report(), 'completed': False, 'retryable': True}
        return completed_report()

    def advance(state):
        if state == 'scheduler-waiting':
            assert scheduler._headless.completed == 0
            wall[0] = Config('apc_replay', 'DailyRoutine').Scheduler.NextRun + timedelta(seconds=1)

    monkeypatch.setattr(routine, 'run', run)
    monkeypatch.setattr(BackendBridge(), 'send_worker_state', advance)
    result = scheduler.run_schedule()
    assert result['completed'] == 1 and len(calls) == 2
    assert result['last_run']['attempt'] == 2


def test_unearned_future_queue_time_cannot_skip_work(rig, wall):
    scheduler, device = rig
    Config('apc_replay', 'DailyRoutine').Scheduler.NextRun = wall[0] + timedelta(days=90)
    result = scheduler.run_schedule()
    assert result['completed'] == 1 and device.actions[-1] == 'DailyRoutine'


def test_serial_settings_keep_legacy_fallback_and_environment_priority(rig, monkeypatch):
    scheduler, _ = rig
    monkeypatch.delenv('APC_SERIAL')
    config = Config('apc_replay', 'MapRoundTrip')
    config.MapSettings.Serial = '127.0.0.1:15563'
    assert scheduler._configured_serial() == '127.0.0.1:15563'
    Config('apc_replay', 'DailyRoutine').RoutineSettings.Serial = '127.0.0.1:15564'
    scheduler.config.release()
    assert scheduler._configured_serial() == '127.0.0.1:15564'
    monkeypatch.setenv('APC_SERIAL', '127.0.0.1:15565')
    assert scheduler._configured_serial() == '127.0.0.1:15565'


def test_shared_routine_config_bounds_and_map_preservation(rig):
    daily = Config('apc_replay', 'DailyRoutine')
    daily.RoutineSettings.RetryMinutes = 25
    assert Config('apc_replay', 'WeeklyRoutine').RoutineSettings.RetryMinutes == 25
    assert Config('apc_replay', 'MapRoundTrip').MapSettings.IntervalMinutes == 60
    daily.RoutineSettings.MaxAttempts = 99
    assert Config('apc_replay', 'DailyRoutine').RoutineSettings.MaxAttempts == 3


def test_generated_weekly_editor_writes_shared_settings():
    root = Path(__file__).resolve().parents[1]
    config = json.loads((root / 'module/config/routine/routine_config.json').read_text())
    settings = config['card-WeeklyRoutine-RoutineSettings']['RoutineSettings']
    assert all(arg['task'] == 'DailyRoutine' for arg in settings.values())


@pytest.mark.parametrize('status', ['running', 'interrupted', 'takeover'])
@pytest.mark.parametrize('cross_reset', [False, True])
def test_old_interruptions_never_require_manual_ack(rig, wall, status, cross_reset):
    scheduler, device = rig
    period, reset = reset_window('DailyRoutine', wall[0])
    scheduler.ledger.save(dict(serial='127.0.0.1:15562', task='DailyRoutine', period=period,
                               status=status, attempts=9, progress={},
                               report={'reason': 'interrupted'}, next_run=None))
    if cross_reset:
        wall[0] = reset
    scheduler._reconcile_routines()
    assert Config('apc_replay', 'DailyRoutine').Scheduler.NextRun <= wall[0]
    result = scheduler.run_once()
    assert result['completed'] and device.actions[-1] == 'DailyRoutine'
    assert result['attempt'] == (1 if cross_reset else 10)


@pytest.mark.parametrize('exc', [TimeoutError(), ConnectionResetError(),
                                subprocess.TimeoutExpired(['adb', 'shell'], 10)])
def test_transient_transport_returns_retry_not_takeover(rig, routine, monkeypatch, wall, exc):
    scheduler, _ = rig

    def fail(self):
        raise exc

    monkeypatch.setattr(routine, 'run', fail)
    result = scheduler.run_once()
    assert not result['completed'] and result['status'] == 'retry'
    assert result['failures'] == 1 and not result['human_takeover']
    assert datetime.fromisoformat(result['next_run']) == wall[0] + timedelta(minutes=15)


def test_wrapped_lifecycle_transport_retries(rig, monkeypatch, wall):
    scheduler, device = rig
    monkeypatch.setattr(lifecycle, 'ensure_world', lambda device: {
        'ok': False, 'human_takeover': True, 'reason': 'screenshot_error', 'final_page': 'unknown',
        'evidence': [{'operation': 'screenshot', 'error_type': 'TimeoutExpired'}]})
    result = scheduler.run_once()
    assert result['status'] == 'retry' and not result['completed']
    assert not device.actions


def test_known_loading_timeout_retries_but_unknown_ui_stops(rig, monkeypatch):
    scheduler, device = rig
    monkeypatch.setattr(lifecycle, 'ensure_world', lambda device: {
        'ok': False, 'reason': 'deadline', 'final_page': 'loading'})
    assert scheduler.run_once()['status'] == 'retry'
    # A separate routine has no prior backoff and must reject this unknown UI.
    monkeypatch.setattr(lifecycle, 'ensure_world', lambda device: {
        'ok': False, 'reason': 'unknown_page_timeout', 'final_page': 'unknown'})
    with pytest.raises(RequestHumanTakeover, match='unknown_page_timeout'):
        scheduler.run_once('WeeklyRoutine')
    assert not device.actions


def test_three_failures_cool_down_then_resume_in_real_queue(rig, routine, monkeypatch, wall):
    scheduler, _ = rig
    Config('apc_replay', 'WeeklyRoutine').Scheduler.Enable = False
    # The fake wall clock jumps minutes; real framework sleeps only half a second.
    monkeypatch.setattr(TaskRecord, 'EXECUTION_WINDOW', 0.1)
    calls, waits = [], []

    def run(self):
        calls.append(self.config.task)
        if len(calls) <= 3:
            raise TimeoutError()
        return completed_report()

    def advance(state):
        if state == 'scheduler-waiting':
            assert scheduler._headless.completed == 0
            due = Config('apc_replay', 'DailyRoutine').Scheduler.NextRun
            waits.append(due - wall[0])
            wall[0] = due + timedelta(seconds=1)

    monkeypatch.setattr(routine, 'run', run)
    monkeypatch.setattr(BackendBridge(), 'send_worker_state', advance)
    result = scheduler.run_schedule()
    assert result['completed'] == 1 and result['last_run']['attempt'] == 4
    assert waits == [timedelta(minutes=15), timedelta(minutes=15), timedelta(minutes=60)]
    assert not result['pending'] and len(calls) == 4


def test_pending_work_is_not_a_failed_recovery_or_completion(rig, routine, monkeypatch, wall):
    scheduler, device = rig
    monkeypatch.setattr(routine, 'run', lambda self: {
        'ok': True, 'completed': False, 'reason': 'insufficient_owned_materials',
        'required': ['home_orders'], 'results': [{'task': 'home_orders', 'completed': False,
        'verified': True, 'evidence': {'materials': 'insufficient'}}]})
    for _ in range(5):
        result = scheduler.run_once()
        assert result['status'] == 'pending' and not result['completed']
        wall[0] += timedelta(minutes=15)
    row = scheduler.ledger.get('127.0.0.1:15562', 'DailyRoutine', result['period'])
    assert row['attempts'] == 5 and row['failures'] == 0
    assert row['status'] == 'pending'


def test_only_evidenced_irreversible_uncertainty_latches(rig, routine, monkeypatch, wall):
    scheduler, device = rig
    uncertain = {'action': 'irreversible_test_action', 'effect': 'irreversible',
                 'evidence': {'request_sent': True, 'confirmation': 'unavailable'}}
    monkeypatch.setattr(routine, 'run', lambda self: {
        **completed_report(), 'ok': False, 'completed': False, 'uncertain': uncertain})
    with pytest.raises(RequestHumanTakeover):
        scheduler.run_once()
    before = list(device.actions)
    wall[0] += timedelta(days=8)
    with pytest.raises(RequestHumanTakeover, match='routine_takeover_latched'):
        scheduler.run_once()
    assert device.actions == before
    scheduler.acknowledge_takeover('DailyRoutine')
    monkeypatch.setattr(routine, 'run', lambda self: completed_report())
    assert scheduler.run_once()['completed']


@pytest.mark.parametrize('uncertain', [True, {}, {'action': 'claim'},
    {'action': 'claim', 'effect': 'normal_resource', 'evidence': {'reply': 'lost'}},
    {'action': 'claim', 'effect': 'irreversible', 'evidence': {}}])
def test_unsubstantiated_uncertainty_never_becomes_persistent_latch(rig, routine, monkeypatch, uncertain):
    scheduler, _ = rig
    monkeypatch.setattr(routine, 'run', lambda self: {
        **completed_report(), 'completed': False, 'uncertain': uncertain})
    with pytest.raises(RequestHumanTakeover, match='invalid_routine_report'):
        scheduler.run_once()
    monkeypatch.setattr(routine, 'run', lambda self: completed_report())
    assert scheduler.run_once()['completed']


def test_default_round_runs_both_real_entries_and_never_map(rig):
    scheduler, device = rig
    result = scheduler.run_routines()
    assert result['ok'] and result['completed']
    assert result['completed_tasks'] == list(ROUTINES) and not result['pending']
    assert device.actions == ['launch', 'enter', *ROUTINES]
    assert scheduler.run_routines()['completed']
    assert device.actions == ['launch', 'enter', *ROUTINES]


def test_default_round_reports_actor_completion_separately_from_pending(rig, routine, monkeypatch):
    scheduler, device = rig

    def run(self):
        self.device.actions.append(self.config.task)
        if self.config.task == 'WeeklyRoutine':
            return {**completed_report(), 'completed': False, 'reason': 'requirements_pending'}
        return completed_report()

    monkeypatch.setattr(routine, 'run', run)
    result = scheduler.run_routines()
    assert result['ok'] and not result['completed']
    assert result['completed_tasks'] == ['DailyRoutine']
    assert result['pending'] == ['WeeklyRoutine']
    assert result['results']['WeeklyRoutine']['status'] == 'pending'
    assert device.actions == ['launch', 'enter', *ROUTINES]


def test_default_round_continues_weekly_after_safe_daily_failure(rig, routine, monkeypatch):
    scheduler, _ = rig

    def run(self):
        if self.config.task == 'DailyRoutine':
            raise ConnectionError()
        return completed_report()

    monkeypatch.setattr(routine, 'run', run)
    result = scheduler.run_routines()
    assert not result['ok'] and not result['completed']
    assert result['completed_tasks'] == ['WeeklyRoutine'] and result['pending'] == ['DailyRoutine']


def test_ledger_schema_upgrade_preserves_old_verified_progress(rig):
    scheduler, _ = rig
    scheduler.run_once()
    with scheduler.ledger.connect() as db:
        db.execute('ALTER TABLE routine DROP COLUMN failures')
    scheduler.__dict__.pop('ledger')
    row = scheduler.ledger.get('127.0.0.1:15562', 'DailyRoutine', '2026-11-30')
    assert row['failures'] == 0 and row['progress'] == {'claim_reward': action()}
    assert scheduler.run_once()['cached']


def test_transient_idle_stop_failure_does_not_kill_scheduler(rig, monkeypatch):
    scheduler, device = rig
    Config('apc_replay', 'DailyRoutine').RoutineSettings.IdleAction = 'stop_game'
    stops = []

    def stop():
        stops.append('stop')
        raise subprocess.TimeoutExpired(['adb', 'shell', 'am', 'force-stop'], 10)

    def waiting(state):
        if state == 'scheduler-waiting':
            signal.raise_signal(signal.SIGTERM)

    monkeypatch.setattr(device, 'stop_game', stop)
    monkeypatch.setattr(BackendBridge(), 'send_worker_state', waiting)
    result = scheduler.run_schedule(max_runs=None)
    assert result['reason'] == 'SIGTERM' and result['completed'] == 2
    assert stops == ['stop']


def test_disabled_default_round_never_claims_completion(rig):
    scheduler, device = rig
    for task in ROUTINES:
        Config('apc_replay', task).Scheduler.Enable = False
    result = scheduler.run_routines()
    assert not result['ok'] and not result['completed'] and not result['results']
    assert not device.actions


def test_sparse_transient_exception_is_normalized_for_round_result(rig, routine, monkeypatch):
    scheduler, _ = rig

    def fail(self):
        raise RequestHumanTakeover(json.dumps({'reason': 'transport_error'}))

    monkeypatch.setattr(routine, 'run', fail)
    result = scheduler.run_routines()
    assert result['pending'] == list(ROUTINES) and not result['completed'] and not result['ok']
    assert all(report['status'] == 'retry' for report in result['results'].values())


def test_human_takeover_cannot_leak_completed_true(rig, routine, monkeypatch):
    scheduler, _ = rig
    monkeypatch.setattr(routine, 'run', lambda self: {**completed_report(), 'human_takeover': True})
    with pytest.raises(RequestHumanTakeover) as error:
        scheduler.run_once()
    report = json.loads(str(error.value))
    assert report['completed'] is False and report['ok'] is False and report['status'] == 'blocked'


ROUTINE_DEFAULTS = {
    'MailRewards': True, 'SignIn': True, 'HomeMaintenance': True, 'HomeTrade': True,
    'MonthlyCard': True, 'BattlePass': True,
    'CrisisEnabled': True, 'CrisisDifficulty': 2, 'CrisisMaxRuns': 1,
    'ActivityTarget': 100, 'MaxOrders': 8, 'NativeAutoBattle': True,
}


def test_actual_routine_settings_defaults_and_shared_binding(rig):
    for task in ROUTINES:
        settings = Config('apc_replay', task).RoutineSettings
        for name, expected in ROUTINE_DEFAULTS.items():
            value = getattr(settings, name)
            assert value == expected and type(value) is type(expected)
    weekly = Config('apc_replay', 'WeeklyRoutine').RoutineSettings
    for name, value in ROUTINE_DEFAULTS.items():
        if type(value) is bool:
            setattr(weekly, name, False)
    weekly.CrisisMaxRuns = 0
    weekly.MaxOrders = 15
    daily = Config('apc_replay', 'DailyRoutine').RoutineSettings
    assert daily.MaxOrders == 15 and daily.CrisisMaxRuns == 0
    for name, value in ROUTINE_DEFAULTS.items():
        if type(value) is bool:
            assert getattr(daily, name) is False


@pytest.mark.parametrize(('name', 'value'), [
    ('CrisisDifficulty', 1), ('CrisisDifficulty', 3), ('CrisisDifficulty', True),
    ('CrisisMaxRuns', -1), ('CrisisMaxRuns', 6), ('CrisisMaxRuns', 1.5),
    ('ActivityTarget', 99), ('ActivityTarget', 101), ('ActivityTarget', False),
    ('MaxOrders', -1), ('MaxOrders', 16), ('MaxOrders', True),
    *[(name, 'true') for name, value in ROUTINE_DEFAULTS.items() if type(value) is bool],
])
def test_routine_settings_reject_unsupported_values(name, value):
    with pytest.raises(msgspec.ValidationError):
        msgspec.convert({name: value}, type=RoutineSettings)


@pytest.mark.parametrize(('name', 'value'), [
    ('CrisisDifficulty', 2), ('ActivityTarget', 100),
    ('CrisisMaxRuns', 0), ('CrisisMaxRuns', 5), ('MaxOrders', 0), ('MaxOrders', 15),
])
def test_routine_settings_accept_supported_boundaries(name, value):
    settings = msgspec.convert({name: value}, type=RoutineSettings)
    assert getattr(settings, name) == value


def test_generated_editors_expose_all_actual_shared_settings():
    root = Path(__file__).resolve().parents[1]
    schema = json.loads((root / 'module/config/routine/routine_config.json').read_text())
    for task in ROUTINES:
        settings = schema[f'card-{task}-RoutineSettings']['RoutineSettings']
        for name, default in ROUTINE_DEFAULTS.items():
            assert settings[name]['task'] == 'DailyRoutine'
            assert settings[name]['value'] == default
        for name, low, high in [('CrisisDifficulty', 2, 2), ('ActivityTarget', 100, 100),
                                ('CrisisMaxRuns', 0, 5), ('MaxOrders', 0, 15)]:
            assert (settings[name]['ge'], settings[name]['le']) == (low, high)


def no_payable_upkeep():
    return {'task': 'home_trade', 'completed': True, 'verified': True,
            'evidence': {'scope': 'today_payable_orders', 'coverage': ['top', 'bottom'],
                         'actor': {'ok': True, 'completed': False, 'status': 'pending',
                                   'pending': [{'status': 'insufficient', 'owned': 107, 'required': 200}],
                                   'payable_orders': 0, 'unreadable_rows': 0}}}


def test_no_payable_orders_can_complete_daily_upkeep_but_not_weekly_goal(rig, routine, monkeypatch):
    scheduler, _ = rig

    def run(self):
        if self.config.task == 'DailyRoutine':
            return {'ok': True, 'completed': True, 'reason': 'today_verified',
                    'required': ['daily_activity', 'home_trade'],
                    'results': [action('daily_activity'), no_payable_upkeep()]}
        return {'ok': True, 'completed': False, 'reason': 'weekly_materials_pending',
                'required': ['weekly_activity'], 'results': [no_payable_upkeep(),
                    {'task': 'weekly_activity', 'completed': False, 'verified': True,
                     'evidence': {'points': 40, 'target': 100}}]}

    monkeypatch.setattr(routine, 'run', run)
    result = scheduler.run_routines()
    assert result['completed_tasks'] == ['DailyRoutine'] and result['pending'] == ['WeeklyRoutine']
    assert result['results']['WeeklyRoutine']['status'] == 'pending'
    assert result['results']['WeeklyRoutine']['results'][0]['evidence']['actor']['completed'] is False


def test_completed_weekly_goal_allows_optional_pending_upkeep():
    report = {'ok': True, 'completed': True, 'reason': 'weekly_verified',
              'required': ['weekly_activity'], 'results': [action('weekly_activity'),
                  {'task': 'home_trade', 'completed': False, 'verified': True,
                   'evidence': {'reason': 'owned_materials_insufficient'}}]}
    assert validate_routine_report(report)['completed']
    report['results'] = [no_payable_upkeep()]
    with pytest.raises(RequestHumanTakeover, match='completion does not cover'):
        validate_routine_report(report)


def test_raw_actor_checkpoint_survives_restart_reset_and_daily_weekly_switch(rig, routine, monkeypatch, wall):
    scheduler, device = rig
    state = {'version': 1, 'serial': device.serial,
             'in_flight': {'kind': 'collect', 'key': 'building', 'receipt_seen': False},
             'collect_after': None}

    def interrupted(self):
        self.config.routine_save_state('home_maintenance', state)
        state['in_flight']['receipt_seen'] = True  # must not mutate persisted state
        raise SchedulerStop

    monkeypatch.setattr(routine, 'run', interrupted)
    with pytest.raises(SchedulerStop):
        scheduler.run_once()
    prior = scheduler.ledger.get('127.0.0.1:15562', 'DailyRoutine', '2026-11-30')
    assert not prior['progress'] and not prior['report']['completed']
    assert not hasattr(scheduler.config, 'routine_state')
    wall[0] = reset_window('DailyRoutine', wall[0])[1]
    other = Scheduler('apc_replay')
    monkeypatch.setattr(other, 'create_device', lambda: device)

    def resume(self):
        saved = self.config.routine_state['home_maintenance']
        assert saved['in_flight']['receipt_seen'] is False
        assert self.config.routine_progress == {}
        saved['in_flight'] = None
        self.config.routine_save_state('home_maintenance', saved)
        return completed_report()

    monkeypatch.setattr(routine, 'run', resume)
    assert other.run_once('WeeklyRoutine')['completed']
    assert other.ledger.actor_states('127.0.0.1:15562')['home_maintenance']['in_flight'] is None
    assert other.ledger.actor_states('127.0.0.1:15563') == {}


def test_actor_managed_resume_does_not_force_world_navigation(rig, routine, monkeypatch):
    from module import home_tasks

    scheduler, device = rig
    device.page = 'home_harvest'
    scheduler.ledger.save_actor_state('127.0.0.1:15562', '_reset_restart', {
        'period': '2026-11-30', 'ready_for_startup': True, 'startup_complete': True})
    state = {'version': 1, 'serial': device.serial,
             'in_flight': {'kind': 'collect', 'key': 'building', 'receipt_seen': False},
             'collect_after': None}
    scheduler.ledger.save_actor_state('127.0.0.1:15562', 'home_maintenance', state)
    harvest = {'page': 'home_harvest', 'reason': 'matched', 'close_visible': True,
               'reward_verified': True, 'sections': [
                   {'category': 'production', 'quantities': [3], 'quantity_verified': True, 'status': 'harvested'}]}
    hub = {'page': 'home_hub', 'reason': 'matched', 'close_visible': True,
           'food': [100, 100], 'baskets': {'building': 'entry_visible'}}
    frames = iter([harvest, harvest, hub, hub])
    taps = []
    monkeypatch.setattr(device, 'screenshot', lambda: next(frames))
    monkeypatch.setattr(device, 'tap', lambda x, y: taps.append((x, y)))
    monkeypatch.setattr(home_tasks, 'detect_home', lambda frame: frame)
    monkeypatch.setattr(routine, 'manages_lifecycle', True, raising=False)
    monkeypatch.setattr(scheduler, 'GotoMain', lambda: pytest.fail('Actor panel must resume directly'))

    def resume(self):
        actor = home_tasks.run_home_maintenance(self.device, sleep=lambda _: None,
            progress=self.config.routine_state.get('home_maintenance'),
            checkpoint=partial(self.config.routine_save_state, 'home_maintenance'), return_world=False)
        assert actor['ok'] and actor['progress']['in_flight'] is None
        assert not actor['collected']
        return {'ok': True, 'completed': False, 'reason': 'upkeep_reconciled_activity_pending',
                'required': ['daily_activity'], 'results': [
                    {'task': 'home_maintenance', 'completed': False, 'verified': True, 'evidence': actor}]}

    monkeypatch.setattr(routine, 'run', resume)
    report = scheduler.run_once()
    assert report['status'] == 'pending' and not report['completed']
    assert taps == [home_tasks.HARVEST_CLOSE]
    assert scheduler.ledger.actor_states('127.0.0.1:15562')['home_maintenance']['in_flight'] is None


def test_actor_managed_routine_can_request_normal_startup(rig, routine, monkeypatch):
    scheduler, device = rig
    monkeypatch.setattr(routine, 'manages_lifecycle', True, raising=False)

    def run(self):
        lifecycle = self.config.routine_startup()
        return {**completed_report(), 'lifecycle': lifecycle}

    monkeypatch.setattr(routine, 'run', run)
    result = scheduler.run_once()
    assert result['completed'] and result['lifecycle']['reason'] == 'world_confirmed'
    assert device.actions == ['launch', 'enter']


@pytest.mark.parametrize(('actor', 'state'), [('', {}), ('home_trade', None),
                                           ('home_trade', {'counter': float('nan')})])
def test_raw_checkpoint_validation_cannot_mark_completion(rig, actor, state):
    scheduler, _ = rig
    with pytest.raises((ValueError, TypeError)):
        scheduler.ledger.save_actor_state('127.0.0.1:15562', actor, state)
    assert not scheduler.ledger.actor_states('127.0.0.1:15562')


@pytest.mark.parametrize('task', ROUTINES)
def test_known_shortage_honors_reported_next_reset_without_failure(rig, routine, monkeypatch, wall, task):
    scheduler, device = rig
    # Weekly work can depend on resources replenished by the next daily reset.
    target = reset_window('DailyRoutine', wall[0])[1]
    monkeypatch.setattr(routine, 'run', lambda self: {
        'ok': True, 'completed': False, 'reason': 'owned_materials_insufficient',
        'required': ['activity_goal'], 'next_run': target.isoformat(), 'results': [
            {'task': 'activity_goal', 'completed': False, 'verified': True,
             'evidence': {'points': 40, 'target': 100}}, no_payable_upkeep()]})
    scheduler.config.init_task(task)
    assert scheduler._run_task(task)
    row = scheduler.ledger.get('127.0.0.1:15562', task, reset_window(task, wall[0])[0])
    assert row['status'] == 'pending' and row['failures'] == 0
    assert row['next_run'] == target and not row['report']['completed']
    assert Config('apc_replay', task).Scheduler.NextRun == target
    other = Scheduler('apc_replay')
    monkeypatch.setattr(other, 'create_device', lambda: pytest.fail('Backoff must survive restart'))
    other._reconcile_routines()
    assert Config('apc_replay', task).Scheduler.NextRun == target
    assert other.run_once(task)['cached']


@pytest.mark.parametrize('task', ROUTINES)
def test_reported_pending_time_cannot_skip_reset(rig, routine, monkeypatch, wall, task):
    scheduler, _ = rig
    monkeypatch.setattr(routine, 'run', lambda self: {
        **completed_report(), 'completed': False,
        'next_run': (wall[0] + timedelta(days=30)).isoformat()})
    report = scheduler.run_once(task)
    assert datetime.fromisoformat(report['next_run']) == reset_window(task, wall[0])[1]


def test_stale_pending_time_uses_poll_delay_not_immediate_loop(rig, routine, monkeypatch, wall):
    scheduler, _ = rig
    monkeypatch.setattr(routine, 'run', lambda self: {
        **completed_report(), 'completed': False, 'next_run': wall[0].isoformat()})
    report = scheduler.run_once()
    assert datetime.fromisoformat(report['next_run']) == wall[0] + timedelta(minutes=15)


@pytest.mark.parametrize('next_run', ['tomorrow', '2026-12-01T04:00:00', 1, {}])
def test_invalid_pending_time_is_rejected(next_run):
    with pytest.raises(RequestHumanTakeover, match='invalid_routine_report'):
        validate_routine_report({**completed_report(), 'completed': False, 'next_run': next_run})


def test_known_shortage_waits_in_real_queue_instead_of_stopping_as_failure(rig, routine, monkeypatch, wall):
    scheduler, _ = rig
    Config('apc_replay', 'WeeklyRoutine').Scheduler.Enable = False
    target = reset_window('DailyRoutine', wall[0])[1]
    monkeypatch.setattr(routine, 'run', lambda self: {
        **completed_report(), 'completed': False, 'reason': 'resource_exhausted',
        'next_run': target.isoformat()})

    def waiting(state):
        if state == 'scheduler-waiting':
            assert Config('apc_replay', 'DailyRoutine').Scheduler.NextRun == target
            signal.raise_signal(signal.SIGTERM)

    monkeypatch.setattr(BackendBridge(), 'send_worker_state', waiting)
    result = scheduler.run_schedule(max_runs=None)
    assert result['completed'] == 0 and result['pending'] == ['DailyRoutine']
    assert result['reason'] == 'SIGTERM' and result['results']['DailyRoutine']['status'] == 'pending'


def test_reset_restarts_running_game_once_before_daily_and_not_weekly(rig, wall):
    scheduler, device = rig
    device.page = 'world'
    result = scheduler.run_once()
    assert device.actions == ['stop', 'launch', 'enter', 'DailyRoutine']
    assert result['reset_restart']['stop_requested'] is True
    state = scheduler.ledger.reset_restart('127.0.0.1:15562', '2026-11-30')
    assert state['ready_for_startup'] and state['reason'] == 'reset_stop_confirmed'
    scheduler.run_once('WeeklyRoutine')
    scheduler.run_once('DailyRoutine')
    assert device.actions.count('stop') == 1
    wall[0] = datetime(2026, 12, 1, 4, tzinfo=CHINA)
    scheduler.run_once('DailyRoutine')
    assert device.actions.count('stop') == 2
    scheduler.run_once('DailyRoutine')
    assert device.actions.count('stop') == 2


def test_cold_start_counts_as_reset_start_without_redundant_stop(rig):
    scheduler, device = rig
    result = scheduler.run_once()
    assert result['reset_restart']['reason'] == 'cold_start_after_reset'
    assert result['reset_restart']['stop_requested'] is False
    assert device.actions == ['launch', 'enter', 'DailyRoutine']


def test_pending_retry_and_worker_restart_never_repeat_reset_restart(rig, routine, monkeypatch, wall):
    scheduler, device = rig
    device.page = 'world'
    monkeypatch.setattr(routine, 'run', lambda self: {**completed_report(), 'completed': False})
    scheduler.run_once()
    wall[0] += timedelta(minutes=15)
    other = Scheduler('apc_replay')
    monkeypatch.setattr(other, 'create_device', lambda: device)
    other.run_once()
    assert device.actions.count('stop') == device.actions.count('launch') == 1


def test_restart_stop_intent_survives_lost_ack_without_resend(rig, monkeypatch, wall):
    scheduler, device = rig
    device.page = 'world'
    stop = device.stop_game

    def lost_reply():
        stop()
        raise subprocess.TimeoutExpired(['adb', 'force-stop'], 15)

    monkeypatch.setattr(device, 'stop_game', lost_reply)
    result = scheduler.run_once()
    assert result['status'] == 'retry' and not result['completed']
    assert device.actions == ['stop']
    wall[0] += timedelta(minutes=15)
    other = Scheduler('apc_replay')
    monkeypatch.setattr(other, 'create_device', lambda: device)
    assert other.run_once()['completed']
    assert device.actions == ['stop', 'launch', 'enter', 'DailyRoutine']


def test_unconfirmed_reset_stop_waits_instead_of_busy_restarts(rig, monkeypatch, wall):
    scheduler, device = rig
    device.page = 'world'
    monkeypatch.setattr(device, 'stop_game', lambda: device.actions.append('stop-unconfirmed'))
    first = scheduler.run_once()
    assert first['status'] == 'retry'
    wall[0] += timedelta(minutes=15)
    second = scheduler.run_once()
    assert second['status'] == 'retry' and second['failures'] == 2
    assert device.actions == ['stop-unconfirmed']


def test_reset_marker_is_per_device(rig, monkeypatch):
    scheduler, device = rig
    device.page = 'world'
    scheduler.run_once()
    monkeypatch.setenv('APC_SERIAL', '127.0.0.1:15563')
    scheduler.run_once()
    assert device.actions.count('stop') == 2


def test_continuous_worker_finishes_daily_then_retries_weekly_and_runs_next_reset(rig, routine, monkeypatch, wall):
    scheduler, device = rig
    calls = []
    waits = []
    monkeypatch.setattr(TaskRecord, 'EXECUTION_WINDOW', 0.1)

    def run(self):
        calls.append(self.config.task)
        if self.config.task == 'WeeklyRoutine':
            return {**completed_report(), 'completed': False, 'reason': 'materials_pending',
                    'next_run': (wall[0] + timedelta(hours=1)).isoformat()}
        return completed_report()

    def advance(state):
        if state != 'scheduler-waiting':
            return
        waits.append(wall[0])
        if len(waits) == 1:
            wall[0] += timedelta(hours=1, seconds=1)
        elif len(waits) == 2:
            wall[0] = datetime(2026, 12, 1, 4, 0, 1, tzinfo=CHINA)
        else:
            signal.raise_signal(signal.SIGTERM)

    monkeypatch.setattr(routine, 'run', run)
    monkeypatch.setattr(BackendBridge(), 'send_worker_state', advance)
    result = scheduler.run_schedule(max_runs=None)
    assert result['completed'] == 2 and result['pending'] == ['WeeklyRoutine']
    assert calls.count('DailyRoutine') == 2 and calls.count('WeeklyRoutine') >= 2
    assert device.actions.count('stop') == 1
    assert result['reason'] == 'SIGTERM'
    assert Config('apc_replay', 'DailyRoutine').Scheduler.NextRun == datetime(2026, 12, 2, 4, tzinfo=CHINA)


@pytest.mark.parametrize('point', ['device_call', 'actor_sleep'])
@pytest.mark.parametrize('sig', [signal.SIGTERM, signal.SIGINT])
def test_worker_cancel_is_bounded_and_not_swallowed_by_actor_handlers(rig, routine, monkeypatch, sig, point):
    scheduler, device = rig
    monkeypatch.setattr(main, 'STOP_GRACE_SECONDS', 0.05)
    caught = []
    previous_handlers = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM, signal.SIGALRM)}

    def run(self):
        self.config.routine_checkpoint(action())
        signal.raise_signal(sig)
        try:
            if point == 'device_call':
                self.device.tap(1, 1)
            else:
                wall_time.sleep(5)
        except Exception:
            caught.append('swallowed')
        return completed_report()

    monkeypatch.setattr(routine, 'run', run)
    start = wall_time.monotonic()
    result = scheduler.run_schedule(max_runs=None)
    assert wall_time.monotonic() - start < 1.5
    assert result['reason'] == sig.name and result['completed'] == 0
    assert not caught
    row = scheduler.ledger.get('127.0.0.1:15562', 'DailyRoutine', '2026-11-30')
    assert row['status'] == 'interrupted' and row['progress'] == {'claim_reward': action()}
    assert not row['report']['completed']
    assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)
    assert all(signal.getsignal(s) == handler for s, handler in previous_handlers.items())
    assert not BackendBridge().scheduler_stopping.is_set()


def test_cli_run_once_persists_next_run_for_dashboard_queue(rig, wall):
    scheduler, _ = rig
    result = scheduler.run_once()
    assert Config('apc_replay', 'DailyRoutine').Scheduler.NextRun == datetime.fromisoformat(result['next_run'])


def test_cancel_after_restart_preserves_once_flag(rig, routine, monkeypatch, wall):
    scheduler, device = rig
    device.page = 'world'

    def cancel(self):
        signal.raise_signal(signal.SIGTERM)
        self.device.screenshot()

    monkeypatch.setattr(routine, 'run', cancel)
    with pytest.raises(SchedulerStop):
        scheduler.run_once()
    monkeypatch.setattr(routine, 'run', lambda self: completed_report())
    other = Scheduler('apc_replay')
    monkeypatch.setattr(other, 'create_device', lambda: device)
    assert other.run_once()['completed']
    assert device.actions.count('stop') == 1


def test_reset_startup_observed_monthly_receipt_is_checkpointed_before_routine(rig, routine, monkeypatch):
    scheduler, device = rig
    module = ModuleType('module.monthly_card')
    calls = []
    original_tap = device.tap

    def tap(x, y):
        original_tap(x, y)
        if (x, y) == (640, 555):
            device.page = 'monthly_card'

    def monthly(device, observed_frame=None, *, login_context=False):
        if observed_frame != 'monthly_card':
            return {'ok': True, 'handled': False, 'completed': False, 'verified': False}
        calls.append('monthly_card')
        assert login_context
        assert device.screenshot() == 'monthly_card'
        device._device.page = 'world'
        return {'ok': True, 'handled': True, 'completed': True, 'verified': True,
                'receipt_verified': True, 'final_page': 'world',
                'evidence': {'before': 'monthly_card', 'after': 'world', 'reward_confirmed': True}}

    def run(self):
        receipts = self.config.routine_startup_results
        assert len(receipts) == 1 and receipts[0]['task'] == 'monthly_card'
        assert self.config.routine_progress['monthly_card'] == receipts[0]
        return {**completed_report(), 'required': ['claim_reward', 'monthly_card'],
                'results': [action(), *receipts]}

    module.run_monthly_card = monthly
    module.handle_monthly_card = monthly
    module.detect_monthly_card = lambda frame: {
        'page': frame, 'identity_verified': frame == 'monthly_card',
        'layout_verified': frame == 'monthly_card'}
    monkeypatch.setitem(sys.modules, 'module.monthly_card', module)
    monkeypatch.setattr(device, 'tap', tap)
    monkeypatch.setattr(routine, 'run', run)
    result = scheduler.run_once()
    assert result['completed'] and result['reset_restart']['startup_complete']
    assert result['lifecycle']['monthly_card']['completed']
    assert scheduler.run_once()['cached'] and calls == ['monthly_card']


@pytest.mark.parametrize('enabled', [False, True])
@pytest.mark.parametrize('reason', ['unknown_page_timeout', 'deadline'])
def test_unobserved_monthly_popup_is_never_claimed_from_restart_flag(rig, monkeypatch, enabled, reason):
    scheduler, _device = rig
    Config('apc_replay', 'DailyRoutine').RoutineSettings.MonthlyCard = enabled
    module = ModuleType('module.monthly_card')
    calls = []

    def unobserved(device):
        calls.append('monthly')
        return {'ok': True, 'completed': False, 'verified': True, 'evidence': {'page': 'unknown'}}

    module.run_monthly_card = unobserved
    module.handle_monthly_card = lambda device, observed_frame=None, login_context=False: {
        'ok': True, 'handled': False, 'completed': False, 'verified': False}
    module.detect_monthly_card = lambda frame: {
        'page': 'unknown', 'identity_verified': False, 'layout_verified': False}
    monkeypatch.setitem(sys.modules, 'module.monthly_card', module)
    monkeypatch.setattr(lifecycle, 'ensure_world', lambda device, **kwargs: {
        'ok': False, 'reason': reason, 'final_page': 'unknown'})
    with pytest.raises(RequestHumanTakeover):
        scheduler.run_once()
    row = scheduler.ledger.get('127.0.0.1:15562', 'DailyRoutine', '2026-11-30')
    assert not row['report']['completed'] and 'monthly_card' not in row['progress']
    assert calls == []


def test_schedule_status_and_dashboard_readers_share_ledger_and_queue(rig, monkeypatch, wall):
    import dashboard

    _, device = rig
    scheduler = Scheduler('apc_15562')
    monkeypatch.setattr(scheduler, 'create_device', lambda: device)
    result = scheduler.run_routines()
    status = scheduler.schedule_status()
    assert set(result['next_runs']) == set(ROUTINES)
    assert status['tasks']['DailyRoutine']['enabled'] is True
    assert status['tasks']['DailyRoutine']['next_run'] == result['next_runs']['DailyRoutine']
    root = Path(str(env.PROJECT_ROOT))
    supervisor = dashboard.Supervisor(root, '127.0.0.1:15562')
    data = dashboard.DashboardData(root, supervisor)
    assert len(data.ledger()) == 2
    assert {row['task'] for row in data.queue()} == set(ROUTINES)
    assert all(row['report']['completed'] for row in data.ledger())
    assert supervisor.command('unattended24h')[-2:] == ['schedule', '--forever']
    monkeypatch.setattr(scheduler, 'create_device', lambda: pytest.fail('status must not contact device'))
    scheduler.__dict__.pop('device', None)
    assert scheduler.schedule_status()['reset_restart']['startup_complete']


def test_apc_default_all_uses_both_routines_and_persists_queue(rig, monkeypatch):
    import apc

    scheduler, device = rig
    monkeypatch.setattr(main, 'Scheduler', lambda name: scheduler)
    monkeypatch.setattr(apc, 'ROOT', Path(str(env.PROJECT_ROOT)))
    monkeypatch.setattr(sys, 'argv', ['apc.py', '--serial', '127.0.0.1:15562'])
    args = apc.cli()
    assert args.command == 'all'
    trace = []
    result = apc.execute(args, trace)
    assert result['completed'] and result['ok']
    assert [row['task'] for row in trace] == list(ROUTINES)
    for row in trace:
        assert Config('apc_replay', row['task']).Scheduler.NextRun == datetime.fromisoformat(row['next_run'])
    assert device.actions == ['launch', 'enter', *ROUTINES]


def test_real_decorated_routine_cold_starts_and_calls_battle_pass_offline(rig, monkeypatch, wall):
    scheduler, device = rig
    path = Path(__file__).resolve().parents[1] / 'module/routine.py'
    spec = importlib.util.spec_from_file_location('offline_routine_integration', path)
    real = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(real)
    monkeypatch.setitem(sys.modules, 'module.routine', real)
    monkeypatch.setattr(real, '_monthly_hook', lambda: None)
    monkeypatch.setattr(real, '_now', lambda: wall[0])
    for name in ('MonthlyCard', 'MailRewards', 'SignIn', 'HomeMaintenance', 'HomeTrade', 'CrisisEnabled'):
        setattr(Config('apc_replay', 'DailyRoutine').RoutineSettings, name, False)
    calls = []
    observation = {'read_ok': True, 'done': True, 'final_page': 'world', 'pending': [],
                   'coverage': {'complete': True},
                   'points': {'current': 100, 'total': 100, 'verified': True},
                   'tasks': [{'key': 'login', 'title': 'login', 'status': 'claimed', 'verified': True,
                              'current': 1, 'total': 1}],
                   'rewards': [{'threshold': n, 'state': 'claimed', 'verified': True} for n in (20, 40, 60, 80, 100)]}

    def recover(device):
        assert device.screenshot() == 'world'
        return {'ok': True, 'final_page': 'world'}

    def activity(device, kind, **kwargs):
        calls.append(kind + '_activity')
        return observation

    def battle_pass(device):
        calls.append('battle_pass')
        return {'ok': True, 'completed': True, 'verified': True, 'exhausted': True,
                'claim_requested': True, 'final_page': 'world',
                'evidence': {'observed': 'all_available_rewards_claimed'}}

    monkeypatch.setattr(real, 'recover_to_world', recover)
    monkeypatch.setattr(real, 'run_activity', activity)
    monkeypatch.setattr(real, 'run_battle_pass', battle_pass)
    monkeypatch.setattr(real, 'record_metrics', lambda *args: None)
    result = scheduler.run_routines()
    assert result['completed'] and result['completed_tasks'] == list(ROUTINES)
    assert calls.count('battle_pass') == 2
    assert calls == ['daily_activity', 'battle_pass', 'daily_activity',
                     'weekly_activity', 'battle_pass', 'weekly_activity']
    assert device.actions == ['launch', 'enter']


def test_monday_reset_restarts_daily_once_and_reopens_weekly_period(rig, wall):
    scheduler, device = rig
    wall[0] = datetime(2026, 11, 30, 3, 59, 59, tzinfo=CHINA)
    first = scheduler.run_routines()
    assert first['results']['WeeklyRoutine']['period'] == '2026-11-23'
    assert first['next_runs']['WeeklyRoutine'] == '2026-11-30T04:00:00+08:00'
    wall[0] += timedelta(seconds=1)
    second = scheduler.run_routines()
    assert second['results']['WeeklyRoutine']['period'] == '2026-11-30'
    assert second['next_runs']['WeeklyRoutine'] == '2026-12-07T04:00:00+08:00'
    assert device.actions.count('stop') == 1
    scheduler.run_routines()
    assert device.actions.count('stop') == 1


def test_independent_routine_enable_switches_are_preserved(rig):
    scheduler, device = rig
    Config('apc_replay', 'DailyRoutine').Scheduler.Enable = False
    result = scheduler.run_routines()
    assert list(result['results']) == ['WeeklyRoutine']
    assert device.actions == ['launch', 'enter', 'WeeklyRoutine']
    status = scheduler.schedule_status()
    assert not status['tasks']['DailyRoutine']['enabled']
    assert status['tasks']['WeeklyRoutine']['enabled']
    assert status['reset_restart'] is None


@pytest.mark.parametrize('reason', [
    'unconfirmed_page', 'stale_observation', 'mail_ocr_unconfirmed', 'signin_ocr_unconfirmed',
    'events_ocr_unconfirmed', 'orders_ocr_unconfirmed', 'harvest_ocr_unconfirmed',
    'hub_ocr_unconfirmed', 'upgrade_ocr_unconfirmed',
    'navigation_route_to_menu_unknown_page_timeout', 'navigation_unknown_page_timeout',
])
def test_safe_observation_failure_is_retryable_without_actor_opt_in(reason):
    for opt_in in ({}, {'retryable': False}):
        assert main._transient_failure({'ok': False, 'reason': reason, 'final_page': 'unknown', **opt_in})


@pytest.mark.parametrize('reason', [
    'unknown_page_timeout', 'navigation_unconfirmed', 'navigation_stage_timeout',
    'resource_spend_unverified', 'limit_spend_unverified:daily_limit', 'native_auto_counters_unverified',
    'claim_unverified', 'unverified_control', 'reward_receipt_unverified',
    'resource_unverified', 'arbitrary_unverified', 'stale_observation_extra',
    'mail_ocr_unconfirmed_extra', 'not_navigation_route_unknown_page_timeout',
    'navigation_unknown_page_timeout_extra', '_ocr_unconfirmed',
])
def test_observation_retry_allowlist_does_not_expand_to_unverified_or_generic_timeouts(reason):
    assert not main._transient_failure({'ok': False, 'reason': reason})


@pytest.mark.parametrize('reason', [
    'purchase', 'purchase_required', 'purchase_ocr_unconfirmed', 'auth_ocr_unconfirmed',
    'navigation_auth_unknown_page_timeout', 'authentication_required', 'login_required',
    'captcha_required', 'oauth_expired', 'payment_pending', 'refill_confirmation', 'revive',
    'invalid_config', 'configuration_error', 'invalid_actor_receipt', 'invalid_routine_report',
    'resource_spend_unverified', 'limit_spend_unverified:daily_limit',
    'native_auto_counters_unverified', 'uncertain_action_requires_reconciliation',
    'combat_ongoing', 'ongoing_combat_or_result', 'battle_resume_unsupported',
])
def test_guarded_reason_vetoes_actor_retryable_flag(reason):
    assert not main._transient_failure({'ok': False, 'reason': reason, 'retryable': True})


@pytest.mark.parametrize('page', [
    'purchase', 'login', 'auth', 'payment', 'battle', 'combat_battle', 'arena_approach',
    'cutscene', 'victory', 'combat_settlement', 'combat_result',
])
def test_observation_failure_on_guarded_page_does_not_restart_actor(page):
    assert not main._transient_failure({'ok': False, 'reason': 'unconfirmed_page',
                                       'final_page': page, 'retryable': True})


@pytest.mark.parametrize('placement', ['outer', 'actor', 'nested_receipt'])
def test_irreversible_uncertainty_vetoes_observation_retry_in_current_failure(placement):
    uncertain = {'action': 'irreversible_action', 'effect': 'irreversible',
                 'evidence': {'sent': True, 'confirmation': 'missing'}}
    report = {'ok': False, 'reason': 'unconfirmed_page', 'retryable': True}
    if placement == 'outer':
        report['uncertain'] = uncertain
    elif placement == 'actor':
        report['evidence'] = {'uncertain': uncertain}
    else:
        report['evidence'] = {'actor': {'uncertain': uncertain}}
    assert not main._transient_failure(report)


def combat_observation_failure(**overrides):
    return {'ok': False, 'reason': 'navigation_route_to_menu_unknown_page_timeout',
            'task': 'combat', 'stage_id': 'silver', 'attempts': 0, 'resource_reserved': 0,
            'resource_spent_verified': 0, 'final_page': 'unknown', **overrides}


def test_pre_entry_combat_navigation_read_can_retry_with_zero_spend_receipt():
    actor = combat_observation_failure()
    report = {'ok': False, 'reason': actor['reason'], 'action': 'silver', 'evidence': actor}
    before = json.dumps(report, sort_keys=True)
    assert main._transient_failure(report)
    assert json.dumps(report, sort_keys=True) == before


def pre_entry_limit_failure(page='ready', name='weekly_claims'):
    # Classification fields from apc_15562 WeeklyRoutine / 2026-11-30.
    actor = combat_observation_failure(
        stage_id='weekly_remnant_darkflame_i', reason='limit_unverified:' + name,
        completed=False, verified=False, victories=0, final_page=page,
        evidence={'states': [{'page': page}, {'page': page}], 'actions': [], 'progress': [],
                  'navigation': [{'evidence': {'actions': [{'name': 'select_difficulty'}]}}]})
    return {'ok': False, 'completed': False, 'retryable': False, 'reason': actor['reason'],
            'kind': 'weekly', 'action': 'native_auto:NativeAutoWeeklyRemnantDarkflameI',
            'required': ['native_auto:NativeAutoWeeklyRemnantDarkflameI'], 'results': [],
            'evidence': actor}


def pre_entry_limit_state():
    return {'attempts_reserved': 0, 'runs_verified': 0, 'resource_reserved': 0,
            'resource_spent_verified': 0, 'in_flight': None}


@pytest.mark.parametrize('page', ['ready', 'setup'])
def test_pre_entry_limit_observation_retries_without_replaying_navigation(page):
    report = pre_entry_limit_failure(page)
    states = {report['action']: pre_entry_limit_state()}
    before = json.dumps((report, states), sort_keys=True)
    assert main._transient_failure(report, actor_states=states)
    assert main._transient_failure(report['evidence'])
    assert json.dumps((report, states), sort_keys=True) == before


@pytest.mark.parametrize('overrides', [
    {'attempts': 1}, {'victories': 1}, {'resource_reserved': 40}, {'resource_spent_verified': 40},
    {'attempts': False}, {'victories': None}, {'resource_reserved': '0'}, {'resource_spent_verified': 0.0},
    {'final_page': 'battle'}, {'final_page': 'victory'}, {'final_page': 'result'}, {'final_page': 'unknown'},
    {'in_flight': {}}, {'reason': 'limit_spend_unverified:weekly_claims'},
])
def test_pre_entry_limit_retry_rejects_entered_or_unconfirmed_receipt(overrides):
    report = pre_entry_limit_failure()
    report['retryable'] = True
    report['evidence'].update(overrides)
    assert not main._transient_failure(report)


@pytest.mark.parametrize('overrides', [
    {'actions': [{'name': 'solo'}]}, {'actions': [{'name': 'start'}]},
    {'actions': [{'name': 'claim_reward', 'outcome': 'sent'}]}, {'actions': [{'name': 'exit_result'}]},
    {'actions': None}, {'actions': {}}, {'in_flight': {}},
    {'progress': [{'damage': 1}]}, {'resource_receipts': [{'cost': 40}]},
    {'states': [{'page': 'battle'}, {'page': 'ready'}]}, {'states': None},
])
def test_pre_entry_limit_retry_rejects_combat_actions_and_spend_evidence(overrides):
    report = pre_entry_limit_failure()
    report['retryable'] = True
    report['evidence']['evidence'].update(overrides)
    assert not main._transient_failure(report)


@pytest.mark.parametrize('field', ['attempts', 'victories', 'resource_reserved', 'resource_spent_verified', 'evidence'])
def test_pre_entry_limit_retry_requires_explicit_zero_receipt(field):
    report = pre_entry_limit_failure()
    report['retryable'] = True
    report['evidence'].pop(field)
    assert not main._transient_failure(report)


@pytest.mark.parametrize('reason', ['limit_unverified', 'limit_unverified:', 'resource_unverified',
                                  'claim_unverified', 'limit_spend_unverified:weekly_claims',
                                  'limit_unverified:daily_limit', 'limit_unverified:unknown'])
def test_pre_entry_limit_retry_does_not_expand_other_verification_failures(reason):
    report = pre_entry_limit_failure()
    report['reason'] = report['evidence']['reason'] = reason
    assert not main._transient_failure(report)


@pytest.mark.parametrize('overrides', [
    {'in_flight': {'attempt': 1, 'cost': 40}}, {'in_flight': {}},
    {'attempts_reserved': 1}, {'runs_verified': 1}, {'resource_reserved': 40},
    {'resource_spent_verified': 40}, {'resource_reserved': False},
])
def test_pre_entry_limit_retry_never_refunds_durable_budget(overrides):
    report = pre_entry_limit_failure()
    state = {**pre_entry_limit_state(), **overrides}
    assert not main._transient_failure(report, actor_states={report['action']: state})
    assert not main._transient_failure(report, actor_states={})


def test_pre_entry_limit_retry_is_bounded_and_preserves_checkpoint(rig, routine, monkeypatch, wall):
    scheduler, device = rig
    failure = pre_entry_limit_failure()
    state = pre_entry_limit_state()
    scheduler.ledger.save_actor_state('127.0.0.1:15562', failure['action'], state)
    calls = []

    def run(self):
        calls.append(self.config.task)
        return json.loads(json.dumps(failure))

    monkeypatch.setattr(routine, 'run', run)
    for count, minutes in enumerate((15, 15, 60), 1):
        result = scheduler.run_once('WeeklyRoutine')
        assert result['status'] == ('deferred' if count == 3 else 'retry')
        assert result['failures'] == count and not result['completed']
        assert result['retryable'] and not result['human_takeover']
        due = wall[0] + timedelta(minutes=minutes)
        assert Config('apc_replay', 'WeeklyRoutine').Scheduler.NextRun == due
        assert scheduler.run_once('WeeklyRoutine')['cached']
        assert len(calls) == count
        assert scheduler.ledger.actor_states('127.0.0.1:15562')[failure['action']] == state
        wall[0] = due + timedelta(seconds=1)
    assert device.actions == ['launch', 'enter']


@pytest.mark.parametrize('overrides', [{'in_flight': {'attempt': 1, 'cost': 40}}, {'resource_reserved': 40}])
def test_pre_entry_limit_retry_blocks_unreconciled_saved_state(rig, routine, monkeypatch, overrides):
    scheduler, _ = rig
    failure = pre_entry_limit_failure()
    state = {**pre_entry_limit_state(), **overrides}
    scheduler.ledger.save_actor_state('127.0.0.1:15562', failure['action'], state)
    monkeypatch.setattr(routine, 'run', lambda self: failure)
    with pytest.raises(RequestHumanTakeover):
        scheduler.run_once('WeeklyRoutine')
    row = scheduler.ledger.get('127.0.0.1:15562', 'WeeklyRoutine', '2026-11-30')
    assert row['status'] == 'blocked' and row['next_run'] is None
    assert scheduler.ledger.actor_states('127.0.0.1:15562')[failure['action']] == state


@pytest.mark.parametrize('overrides', [
    {'attempts': 1}, {'resource_reserved': 20}, {'resource_spent_verified': 20},
    {'attempts': None}, {'resource_reserved': '0'}, {'resource_spent_verified': False},
    {'final_page': 'battle'}, {'reason': 'resource_spend_unverified'},
])
def test_observation_failure_never_adopts_spent_or_unconfirmed_battle(overrides):
    actor = combat_observation_failure(**overrides)
    assert not main._transient_failure({'ok': False, 'reason': 'stale_observation',
                                       'retryable': True, 'evidence': actor})


def test_current_guard_is_not_inferred_from_completed_dispatch_history():
    old = combat_observation_failure(attempts=1, resource_reserved=20, reason='runs_verified')
    report = {'ok': False, 'reason': 'mail_ocr_unconfirmed',
              'results': [{'task': 'silver', 'completed': True, 'verified': True, 'evidence': old}],
              'dispatches': [{'evidence': old}],
              'evidence': {'reason': 'mail_ocr_unconfirmed', 'final_page': 'mail'}}
    assert main._transient_failure(report)


def test_observation_failure_retries_then_cools_down_in_real_queue(rig, routine, monkeypatch, wall):
    scheduler, device = rig
    monkeypatch.setattr(TaskRecord, 'EXECUTION_WINDOW', 0.1)
    state = {'period': '2026-11-30', 'attempts_reserved': 1, 'resource_reserved': 20,
             'runs_verified': 0, 'in_flight': {'attempt': 1, 'cost': 20}}
    scheduler.ledger.save_actor_state('127.0.0.1:15562', 'silver_budget', state)
    failures = ['unconfirmed_page', 'stale_observation', 'navigation_route_to_menu_unknown_page_timeout']
    calls, waits = [], []

    def run(self):
        calls.append(self.config.task)
        if self.config.task == 'WeeklyRoutine':
            return completed_report()
        attempt = calls.count('DailyRoutine')
        if attempt <= len(failures):
            reason = failures[attempt - 1]
            return {'ok': False, 'completed': False, 'reason': reason,
                    'required': ['read_account_state'], 'results': [],
                    'evidence': combat_observation_failure(reason=reason)}
        return completed_report()

    def advance(worker_state):
        if worker_state == 'scheduler-waiting':
            # Weekly completion did not stop the queue; daily has no success credit.
            assert scheduler._headless.completed == 1
            row = scheduler.ledger.get('127.0.0.1:15562', 'DailyRoutine', '2026-11-30')
            assert row['failures'] == len(waits) + 1 and not row['report']['completed']
            assert row['status'] == ('deferred' if row['failures'] == 3 else 'retry')
            due = Config('apc_replay', 'DailyRoutine').Scheduler.NextRun
            waits.append(due - wall[0])
            wall[0] = due + timedelta(seconds=1)

    monkeypatch.setattr(routine, 'run', run)
    monkeypatch.setattr(BackendBridge(), 'send_worker_state', advance)
    result = scheduler.run_schedule(max_runs=2)
    assert result['completed'] == 2 and result['reason'] == 'max_runs'
    assert calls == ['DailyRoutine', 'WeeklyRoutine', 'DailyRoutine', 'DailyRoutine', 'DailyRoutine']
    assert waits == [timedelta(minutes=15), timedelta(minutes=15), timedelta(minutes=60)]
    assert scheduler.ledger.actor_states('127.0.0.1:15562')['silver_budget'] == state
    assert device.actions == ['launch', 'enter']


def test_wrapped_actor_observation_exception_uses_existing_retry_schedule(rig, routine, monkeypatch, wall):
    scheduler, _ = rig

    def fail(self):
        raise RequestHumanTakeover(json.dumps({'ok': False, 'reason': 'orders_ocr_unconfirmed',
                                              'evidence': {'page': 'unknown'}}))

    monkeypatch.setattr(routine, 'run', fail)
    report = scheduler.run_once()
    assert report['status'] == 'retry' and not report['completed']
    assert Config('apc_replay', 'DailyRoutine').Scheduler.NextRun == wall[0] + timedelta(minutes=15)


def test_pending_spent_battle_stops_without_another_attempt_or_budget_reset(rig, routine, monkeypatch):
    scheduler, _ = rig
    calls = []
    state = {'attempts_reserved': 1, 'resource_reserved': 20, 'runs_verified': 0,
             'in_flight': {'attempt': 1, 'cost': 20}}
    scheduler.ledger.save_actor_state('127.0.0.1:15562', 'silver_budget', state)

    def fail(self):
        calls.append(self.config.task)
        return {'ok': False, 'completed': False, 'reason': 'unconfirmed_page', 'retryable': True,
                'required': ['silver'], 'results': [],
                'evidence': combat_observation_failure(reason='unconfirmed_page', attempts=1,
                                                       resource_reserved=20, final_page='battle')}

    monkeypatch.setattr(routine, 'run', fail)
    with pytest.raises(RequestHumanTakeover):
        scheduler.run_schedule(max_runs=None)
    assert calls == ['DailyRoutine']
    assert scheduler.ledger.actor_states('127.0.0.1:15562')['silver_budget'] == state
    row = scheduler.ledger.get('127.0.0.1:15562', 'DailyRoutine', '2026-11-30')
    assert row['status'] == 'blocked' and row['next_run'] is None


def test_mail_open_menu_animation_report_is_not_globally_retryable():
    # Saved run 20261130T211438: the rewards actor must allow its known
    # source-world animation, not weaken scheduler handling of unexpected UI.
    actor = {'task': 'mail_rewards', 'ok': False, 'completed': False,
             'reason': 'unexpected_page', 'final_page': 'world',
             'evidence': {'states': [{'phase': 'world', 'page': 'world'},
                                     {'phase': 'world', 'page': 'world'},
                                     {'phase': 'menu', 'page': 'world'}],
                          'actions': [{'name': 'open_menu', 'outcome': 'sent'}]}}
    assert not main._transient_failure(actor)
    assert not main._transient_failure({'ok': False, 'reason': 'unexpected_page',
                                       'action': 'mail_rewards', 'retryable': False, 'evidence': actor})


@pytest.mark.parametrize('page', ['purchase', 'login', 'auth', 'battle'])
def test_current_nested_observation_guard_precedes_retry_flag(page):
    report = {'ok': False, 'reason': 'unconfirmed_page', 'retryable': True,
              'evidence': {'page': page}}
    assert not main._transient_failure(report)


def test_unreconciled_victory_is_not_a_zero_cost_read_failure():
    actor = combat_observation_failure(victories=1)
    assert not main._transient_failure(actor)


@pytest.fixture
def login_popup_chain(rig, monkeypatch, wall):
    """Real popup controllers with observed-state doubles, never screenshots/ADB."""
    scheduler, device = rig

    def monthly_observation(frame):
        return {'page': frame if frame in ('home', 'title', 'world', 'login_reward_bundle') else 'unknown',
                'reason': 'mock_contract', 'identity_verified': False,
                'layout_verified': frame == 'login_reward_bundle',
                'bundle_verified': frame == 'login_reward_bundle',
                'profile': 'login_90_1_20' if frame == 'login_reward_bundle' else None,
                'bundle': {'red_gems': 90, 'stamina_item': 1, 'bread': 20},
                'claim_button': 'unknown', 'claim_box': None,
                'received': frame == 'login_reward_bundle', 'dismiss_box': None}

    def signin_observation(frame):
        if frame not in ('signin_ready', 'signin_claimed'):
            return {'page': frame if frame in ('world', 'title') else 'unknown', 'reason': 'mock_contract'}
        claimed = frame == 'signin_claimed'
        return {'page': 'sign_in', 'reason': 'mock_contract', 'layout_verified': True,
                'close_visible': True, 'claimed_prefix': int(claimed), 'all_claimed': False,
                'ready_day': None if claimed else 1, 'eligible_claim_detected': not claimed,
                'today_claimed_detected': claimed,
                'days': [{'state': 'claimed' if claimed else 'ready', 'tick': claimed,
                          'highlight': not claimed}] + [
                              {'state': 'locked', 'tick': False, 'highlight': False} for _ in range(6)]}

    original_tap = device.tap

    def tap(x, y):
        if device.page == 'title':
            original_tap(x, y)
            device.page = 'login_reward_bundle'
        elif device.page == 'login_reward_bundle':
            assert (x, y) == (640, 670)
            device.actions.append('dismiss_monthly')
            device.page = 'signin_ready'
        elif device.page == 'signin_ready':
            assert (x, y) == (rewards._SIGNIN_DAYS[0], 605)
            device.actions.append('claim_signin')
            device.page = 'signin_claimed'
        else:
            assert device.page == 'signin_claimed' and (x, y) == rewards._CLOSE
            device.actions.append('close_signin')
            device.page = 'world'

    monkeypatch.setattr(device, 'tap', tap)
    monkeypatch.setattr(monthly_card, 'detect_monthly_card', monthly_observation)
    monkeypatch.setattr(monthly_card, '_templates', lambda: {
        'login_safe_dismiss': ({'box': [560, 650, 720, 690]}, None)})
    monkeypatch.setattr(rewards, 'detect_rewards', signin_observation)
    monkeypatch.setattr(monthly_card, 'handle_monthly_card', partial(
        monthly_card.handle_monthly_card, sleep=lambda _: None, clock=lambda: wall[0].timestamp()))
    monkeypatch.setattr(rewards, 'handle_login_signin', partial(rewards.handle_login_signin, sleep=lambda _: None))
    return scheduler, device


@pytest.mark.parametrize(('hook', 'initial'), [
    ('GotoMain', 'home'), ('GotoMain', 'title'), ('RestartGame', 'home'), ('RestartGame', 'world'),
])
def test_manual_hooks_use_real_login_popup_chain_without_routine_attrs(login_popup_chain, monkeypatch, hook, initial):
    scheduler, device = login_popup_chain
    device.page = initial
    reset_state = {'period': '2026-11-30', 'ready_for_startup': True, 'startup_complete': True,
                   'stop_requested': True, 'reason': 'reset_stop_confirmed'}
    scheduler.ledger.save_actor_state('127.0.0.1:15562', '_reset_restart', reset_state)
    before_queue = {task: Config('apc_replay', task).Scheduler.NextRun for task in ROUTINES}
    calls = []
    ensure = lifecycle.ensure_world
    entered = [False]

    def world(device, **kwargs):
        assert not entered[0], 'Popup helpers must not recursively invoke lifecycle'
        entered[0] = True
        calls.append(kwargs)
        try:
            return ensure(device, **kwargs)
        finally:
            entered[0] = False

    monkeypatch.setattr(lifecycle, 'ensure_world', world)
    report = scheduler.run_once(hook)
    assert report['ok'] and report['final_page'] == 'world'
    assert report['startup_login_context'] == 'start_title'
    monthly = report['monthly_card']
    assert monthly['auto_granted'] and monthly['login_context_verified'] and monthly['receipt_verified']
    assert monthly['handled'] and monthly['completed'] and not monthly['claimed_this_run']
    assert monthly['evidence']['states'][0]['bundle'] == {'red_gems': 90, 'stamina_item': 1, 'bread': 20}
    assert report['sign_in']['handled'] and report['sign_in']['completed']
    assert report['sign_in']['claim_day'] == 1 and report['sign_in']['final_page'] == 'world'
    prefix = ['stop', 'launch', 'enter'] if hook == 'RestartGame' else (
        ['enter'] if initial == 'title' else ['launch', 'enter'])
    assert device.actions == prefix + ['dismiss_monthly', 'claim_signin', 'close_signin']
    assert calls == ([{'restart': True}] if hook == 'RestartGame' else [{}])
    assert not hasattr(scheduler.config, 'routine_checkpoint')
    assert not hasattr(scheduler.config, 'routine_startup_results')
    assert scheduler.ledger.reset_restart('127.0.0.1:15562', '2026-11-30') == reset_state
    for task in ROUTINES:
        assert Config('apc_replay', task).Scheduler.NextRun == before_queue[task]
        assert scheduler.ledger.get('127.0.0.1:15562', task, '2026-11-30') is None


@pytest.mark.parametrize('hook', ['GotoMain', 'RestartGame'])
@pytest.mark.parametrize('monthly_enabled', [False, True])
def test_manual_hook_reads_persisted_shared_preferences(rig, monkeypatch, hook, monthly_enabled):
    scheduler, device = rig
    settings = Config('apc_replay', 'DailyRoutine').RoutineSettings
    settings.MonthlyCard = monthly_enabled
    settings.SignIn = not monthly_enabled
    calls = []

    def monthly(*args, **kwargs):
        calls.append('monthly')
        return {'ok': True, 'handled': False}

    def signin(*args, **kwargs):
        calls.append('signin')
        return {'ok': True, 'handled': False}

    monkeypatch.setattr(monthly_card, 'handle_monthly_card', monthly)
    monkeypatch.setattr(rewards, 'handle_login_signin', signin)
    assert scheduler.run_once(hook)['ok']
    assert calls and set(calls) == ({'monthly'} if monthly_enabled else {'signin'})


@pytest.mark.parametrize('hook', ['GotoMain', 'RestartGame'])
def test_manual_hooks_no_popup_options_keep_plain_lifecycle_mock(rig, monkeypatch, hook):
    scheduler, device = rig
    settings = Config('apc_replay', 'DailyRoutine').RoutineSettings
    settings.MonthlyCard = settings.SignIn = False
    calls = []

    def world(adapter, **kwargs):
        assert adapter is scheduler.device
        calls.append(kwargs)
        return {'ok': True, 'reason': 'world_confirmed', 'final_page': 'world'}

    monkeypatch.setattr(lifecycle, 'ensure_world', world)
    monkeypatch.setattr(monthly_card, 'handle_monthly_card', lambda *a, **k: pytest.fail('Monthly disabled'))
    monkeypatch.setattr(rewards, 'handle_login_signin', lambda *a, **k: pytest.fail('Sign-in disabled'))
    assert scheduler.run_once(hook)['ok']
    assert calls == ([{'restart': True}] if hook == 'RestartGame' else [{}])


def test_explicit_restart_failure_never_force_stops_again(rig, monkeypatch):
    scheduler, device = rig
    device.page = 'world'
    device.crashes = 1
    with pytest.raises(RequestHumanTakeover) as error:
        scheduler.run_once('RestartGame')
    assert json.loads(str(error.value))['final_page'] == 'home'
    assert device.actions == ['stop', 'launch']


def test_manual_start_does_not_attribute_existing_generic_bundle_to_login(login_popup_chain):
    scheduler, device = login_popup_chain
    device.page = 'login_reward_bundle'
    with pytest.raises(RequestHumanTakeover):
        scheduler.run_once('GotoMain')
    assert not device.actions


def test_manual_popup_failure_keeps_receipts_and_does_not_retry(rig, monkeypatch):
    scheduler, device = rig
    original_tap = device.tap
    calls = []

    def tap(x, y):
        original_tap(x, y)
        if (x, y) == (640, 555):
            device.page = 'monthly_card'

    def monthly(adapter, observed_frame=None, **kwargs):
        if observed_frame != 'monthly_card':
            return {'ok': True, 'handled': False}
        calls.append('monthly')
        return {'ok': False, 'handled': True, 'completed': False, 'verified': False,
                'reason': 'receipt_unconfirmed', 'final_page': 'monthly_card',
                'evidence': {'observed': 'monthly_card'}}

    monkeypatch.setattr(device, 'tap', tap)
    monkeypatch.setattr(monthly_card, 'handle_monthly_card', monthly)
    with pytest.raises(RequestHumanTakeover) as error:
        scheduler.run_once('RestartGame')
    report = json.loads(str(error.value))
    assert report['monthly_card']['reason'] == 'receipt_unconfirmed'
    assert calls == ['monthly'] and device.actions.count('stop') == 1


@pytest.mark.parametrize('status', ['retry', 'pending', 'deferred', 'blocked', 'interrupted'])
def test_retry_now_only_reschedules_unfinished_work_retaining_all_state(rig, monkeypatch, wall, status):
    scheduler, device = rig
    future = wall[0] + timedelta(hours=2)
    row = dict(serial='127.0.0.1:15562', task='DailyRoutine', period='2026-11-30',
               status=status, attempts=7, failures=3, progress={'claim_reward': action()},
               report={'ok': False, 'completed': False, 'reason': 'old_failure',
                       'status': status, 'next_run': future.isoformat()}, next_run=future)
    scheduler.ledger.save(row)
    actor = {'attempts_reserved': 2, 'resource_reserved': 40, 'in_flight': {'attempt': 2}}
    reset = {'period': '2026-11-30', 'stop_requested': True, 'ready_for_startup': True}
    scheduler.ledger.save_actor_state('127.0.0.1:15562', 'silver_budget', actor)
    scheduler.ledger.save_actor_state('127.0.0.1:15562', '_reset_restart', reset)
    Config('apc_replay', 'DailyRoutine').Scheduler.Enable = False
    Config('apc_replay', 'DailyRoutine').Scheduler.NextRun = future
    before_weekly = Config('apc_replay', 'WeeklyRoutine').Scheduler.NextRun
    monkeypatch.setattr(scheduler, 'create_device', lambda: pytest.fail('retry_now must be device-free'))
    result = scheduler.retry_now('DailyRoutine')
    assert result['changed'] and result['next_run'] == wall[0].isoformat()
    saved = scheduler.ledger.get('127.0.0.1:15562', 'DailyRoutine', '2026-11-30')
    assert saved['status'] == 'retry' and saved['next_run'] == wall[0]
    assert saved['attempts'] == 7 and saved['failures'] == 3 and saved['progress'] == row['progress']
    assert saved['report']['reason'] == 'old_failure' and not saved['report']['completed']
    assert scheduler.ledger.actor_states('127.0.0.1:15562') == {'silver_budget': actor, '_reset_restart': reset}
    config = Config('apc_replay', 'DailyRoutine')
    assert config.Scheduler.NextRun == wall[0] and not config.Scheduler.Enable
    assert Config('apc_replay', 'WeeklyRoutine').Scheduler.NextRun == before_weekly
    assert not device.actions


def test_retry_now_completed_period_is_a_noop(rig):
    scheduler, device = rig
    scheduler.run_once()
    before = scheduler.ledger.get('127.0.0.1:15562', 'DailyRoutine', '2026-11-30')
    actions = list(device.actions)
    result = scheduler.retry_now('DailyRoutine')
    assert not result['changed'] and result['reason'] == 'already_completed'
    assert scheduler.ledger.get('127.0.0.1:15562', 'DailyRoutine', '2026-11-30') == before
    assert device.actions == actions


def test_retry_now_rejects_old_uncertain_latch_without_mutation(rig, wall):
    scheduler, device = rig
    row = dict(serial='127.0.0.1:15562', task='DailyRoutine', period='2026-11-29',
               status='uncertain', attempts=1, failures=0, progress={}, next_run=None,
               report={'ok': False, 'completed': False, 'uncertain': {
                   'action': 'irreversible_action', 'effect': 'irreversible', 'evidence': {'sent': True}}})
    scheduler.ledger.save(row)
    before = Config('apc_replay', 'DailyRoutine').Scheduler.NextRun
    with pytest.raises(RequestHumanTakeover, match='routine_takeover_latched'):
        scheduler.retry_now('DailyRoutine')
    assert scheduler.ledger.get('127.0.0.1:15562', 'DailyRoutine', '2026-11-29') == row
    assert Config('apc_replay', 'DailyRoutine').Scheduler.NextRun == before
    assert not device.actions


def test_retry_now_rejects_busy_worker_and_nonroutine_task(rig):
    scheduler, device = rig
    with scheduler.ledger.lock():
        with pytest.raises(RequestHumanTakeover, match='routine_worker_busy'):
            scheduler.retry_now('DailyRoutine')
    with pytest.raises(ValueError, match='Not a routine'):
        scheduler.retry_now('RestartGame')
    assert not device.actions


def test_retry_now_after_fix_runs_without_resetting_reserved_budget(rig, routine, monkeypatch, wall):
    scheduler, device = rig

    def fail(self):
        self.config.routine_save_state('silver_budget', {'attempts_reserved': 1, 'resource_reserved': 20})
        return {'ok': False, 'completed': False, 'reason': 'unconfirmed_page',
                'required': ['claim_reward'], 'results': []}

    monkeypatch.setattr(routine, 'run', fail)
    assert scheduler.run_once()['status'] == 'retry'
    scheduler.retry_now('DailyRoutine')

    def fixed(self):
        assert self.config.routine_state['silver_budget'] == {'attempts_reserved': 1, 'resource_reserved': 20}
        return completed_report()

    monkeypatch.setattr(routine, 'run', fixed)
    result = scheduler.run_once()
    assert result['completed'] and result['attempt'] == 2
    assert device.actions.count('launch') == 1 and device.actions.count('stop') == 0


@pytest.mark.parametrize(('command', 'stops'), [('start', 0), ('restart-game', 1)])
def test_cli_manual_hooks_capture_login_popup_receipts(login_popup_chain, monkeypatch, command, stops):
    import apc

    scheduler, device = login_popup_chain
    monkeypatch.setattr(main, 'Scheduler', lambda name: scheduler)
    monkeypatch.setattr(apc, 'ROOT', Path(str(env.PROJECT_ROOT)))
    monkeypatch.setattr(sys, 'argv', ['apc.py', '--serial', '127.0.0.1:15562', command])
    result = apc.execute(apc.cli(), [])
    assert result['lifecycle']['ok'] and result['lifecycle']['final_page'] == 'world'
    assert result['lifecycle']['monthly_card']['auto_granted']
    assert result['lifecycle']['sign_in']['completed']
    assert device.actions.count('stop') == stops
    json.dumps(result, allow_nan=False)


def test_retry_now_on_new_period_does_not_modify_prior_history(rig, monkeypatch, wall):
    scheduler, device = rig
    scheduler.run_once()
    prior = scheduler.ledger.get('127.0.0.1:15562', 'DailyRoutine', '2026-11-30')
    old_states = scheduler.ledger.actor_states('127.0.0.1:15562')
    device.actions.clear()
    wall[0] = datetime(2026, 12, 1, 4, tzinfo=CHINA)
    result = scheduler.retry_now('DailyRoutine')
    assert result['changed'] and result['period'] == '2026-12-01'
    assert scheduler.ledger.get('127.0.0.1:15562', 'DailyRoutine', '2026-11-30') == prior
    assert scheduler.ledger.get('127.0.0.1:15562', 'DailyRoutine', '2026-12-01') is None
    assert scheduler.ledger.actor_states('127.0.0.1:15562') == old_states
    assert Config('apc_replay', 'DailyRoutine').Scheduler.NextRun == wall[0]
    assert not device.actions
