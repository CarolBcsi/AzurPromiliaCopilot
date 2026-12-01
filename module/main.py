import fcntl
import json
import os
import signal
import sqlite3
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from functools import cached_property
from pathlib import Path
from threading import current_thread, main_thread
from zoneinfo import ZoneInfo

from alasio.backend.worker.bridge import BackendBridge
from alasio.base.exception import RequestHumanTakeover
from alasio.base.scheduler.scheduler import SchedulerError, SchedulerStop
from alasio.base.state import TaskState
from alasio.base.timer import getnow
from alasio.config.table.scan import validate_config_name
from alasio.ext import env
from alasio.logger import logger

from module.config._index.task_entry import TaskEntryGenerated
from module.config.config import Config


ROUTINES = ('DailyRoutine', 'WeeklyRoutine')
CHINA = ZoneInfo('Asia/Shanghai')
STOP_GRACE_SECONDS = 3.0


class _WorkerCancelled(BaseException):
    """Escape actor Exception handlers without turning shutdown into a failed action."""


class _StopAwareDevice:
    def __init__(self, device):
        self._device = device

    def __getattr__(self, name):
        value = getattr(self._device, name)
        if not callable(value):
            return value

        def guarded(*args, **kwargs):
            if BackendBridge().scheduler_stopping.is_set():
                raise _WorkerCancelled
            result = value(*args, **kwargs)
            if BackendBridge().scheduler_stopping.is_set():
                raise _WorkerCancelled
            return result

        return guarded


def reset_window(task, now):
    """Return the period key and exclusive end, independent of the host timezone."""
    if task not in ROUTINES or now.tzinfo is None:
        raise ValueError('Expected a routine name and a timezone-aware datetime')
    day = (now.astimezone(CHINA) - timedelta(hours=4)).date()
    days = 1
    if task == 'WeeklyRoutine':
        day -= timedelta(days=day.weekday())
        days = 7
    return day.isoformat(), datetime.combine(day + timedelta(days=days), time(4), CHINA)


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _verified_result(result):
    return (isinstance(result, dict) and isinstance(result.get('task'), str)
            and bool(result['task'].strip()) and result.get('completed') is True
            and result.get('verified') is True
            and isinstance(result.get('evidence'), (dict, list)) and bool(result['evidence']))


def _explicit_uncertainty(report):
    uncertain = report.get('uncertain')
    return (isinstance(uncertain, dict) and isinstance(uncertain.get('action'), str)
            and bool(uncertain['action'].strip()) and uncertain.get('effect') in ('financial', 'irreversible')
            and isinstance(uncertain.get('evidence'), (dict, list)) and bool(uncertain['evidence']))


def _retry_is_guarded(report):
    """Current failure receipts can veto retry; old results are not current hazards."""
    sensitive = {'purchase', 'buy', 'payment', 'checkout', 'refill', 'revive',
                 'auth', 'authentication', 'authorization', 'oauth', 'sso', 'captcha', 'otp', 'login',
                 'invalid', 'config', 'configuration', 'irreversible', 'uncertain'}
    guarded_reasons = {'resource_spend_unverified', 'limit_spend_unverified',
                       'native_auto_counters_unverified', 'ongoing_combat_or_result',
                       'combat_ongoing', 'combat_approach_ongoing', 'combat_cutscene_ongoing',
                       'combat_popup_ongoing', 'combat_settlement_ongoing', 'combat_reward_pending',
                       'combat_unconfirmed', 'battle_state_unconfirmed', 'native_auto_unconfirmed',
                       'native_auto_stalled', 'battle_state_timeout'}
    active_combat = {'battle', 'arena_approach', 'cutscene', 'victory', 'settlement', 'mvp',
                     'score', 'result', 'auto_collect', 'combat_battle', 'combat_arena_approach',
                     'combat_cutscene', 'combat_victory', 'combat_settlement', 'combat_mvp',
                     'combat_score', 'combat_result', 'combat_auto_collect', 'combat_unconfirmed'}
    pending = [report]
    while pending:
        receipt = pending.pop()
        if receipt.get('uncertain') is not None:
            return True
        reason = receipt.get('reason', '')
        code = reason.partition(':')[0] if isinstance(reason, str) else ''
        tokens = set(code.replace('-', '_').split('_'))
        if (tokens & sensitive or code in guarded_reasons
                or {'resume', 'unsupported'} <= tokens and tokens & {'combat', 'battle'}):
            return True
        for field in ('final_page', 'page'):
            page = receipt.get(field, '')
            if isinstance(page, str) and (page in active_combat or set(page.split('_')) & sensitive):
                return True
        if 'stage_id' in receipt or receipt.get('task') in ('combat', 'crisis'):
            # Observation before entry is retryable; an unadopted fight or a
            # possibly spent resource is not. Never refund persisted reservations.
            if any(type(receipt.get(key)) is not int or receipt[key] != 0
                   for key in ('attempts', 'resource_reserved', 'resource_spent_verified')):
                return True
            if 'victories' in receipt and (type(receipt['victories']) is not int or receipt['victories'] != 0):
                return True
        # Routine wraps its failing actor under evidence. Do not descend into
        # successful results, dispatch history, states or reserved budget state.
        for key in ('evidence', 'actor', 'receipt', 'native_receipt', 'recovery', 'failure'):
            child = receipt.get(key)
            if isinstance(child, dict):
                pending.append(child)
    return False


def _pre_entry_limit_failure(report, actor_states):
    actor = report if report.get('task') == 'combat' else report.get('evidence')
    if (not isinstance(actor, dict) or actor.get('task') != 'combat'
            or actor.get('reason') != report.get('reason')
            or actor.get('final_page') not in ('ready', 'setup')
            or any(type(actor.get(key)) is not int or actor[key] != 0 for key in (
                'attempts', 'victories', 'resource_reserved', 'resource_spent_verified'))):
        return False
    evidence = actor.get('evidence')
    if not isinstance(evidence, dict) or evidence.get('actions') != []:
        return False
    if (any(value.get('in_flight') is not None for value in (report, actor, evidence))
            or evidence.get('progress', []) != [] or evidence.get('resource_receipts', []) != []):
        return False
    states = evidence.get('states', [])
    if not isinstance(states, list) or any(
            not isinstance(state, dict) or state.get('page') not in ('ready', 'setup') for state in states):
        return False
    # Navigation has its own action history; only the current combat receipt and
    # its durable budget can prove that no entry or reward input was dispatched.
    action = report.get('action')
    if actor_states is not None and isinstance(action, str):
        state = actor_states.get(action)
        if state is None:
            return not action.startswith('native_auto:')
        if (not isinstance(state, dict) or 'in_flight' not in state or state['in_flight'] is not None
                or any(type(state.get(key)) is not int or state[key] != 0 for key in (
                    'attempts_reserved', 'runs_verified', 'resource_reserved', 'resource_spent_verified'))):
            return False
    return True


def _transient_failure(report, *, actor_states=None):
    """Retry observation/transport failures, never infer uncertainty from a lost reply."""
    if not isinstance(report, dict) or _retry_is_guarded(report):
        return False
    reason = report.get('reason', '')
    if not isinstance(reason, str):
        return False
    if reason.partition(':')[0] == 'limit_unverified':
        return reason == 'limit_unverified:weekly_claims' and _pre_entry_limit_failure(report, actor_states)
    if report.get('retryable') is True:
        return True
    # These are fresh-observation failures, not claim/spend verification.
    # In particular, do not generalize this to '*_unverified' or all timeouts.
    if (reason in ('unconfirmed_page', 'stale_observation')
            or reason.endswith('_ocr_unconfirmed') and len(reason) > len('_ocr_unconfirmed')
            or reason.startswith('navigation_') and reason.endswith('_unknown_page_timeout')):
        return True
    if reason in ('timeout', 'transport_timeout', 'transport_error', 'connection_lost'):
        return True
    if reason == 'deadline':
        return report.get('final_page') in ('loading', 'pre_world_load', 'title', 'home', 'stopping')
    if reason in ('routine_exception', 'screenshot_error', 'tap_error', 'foreground_package_error',
                  'game_running_error', 'launch_game_error', 'stop_game_error', 'scroll_error',
                  'scroll_list_error', 'lifecycle_error'):
        errors = {'TimeoutError', 'TimeoutExpired', 'ConnectionError', 'ConnectionResetError',
                  'ConnectionAbortedError', 'BrokenPipeError', 'CalledProcessError'}

        def observed_error(value):
            if isinstance(value, dict):
                error_type = value.get('error_type')
                return (isinstance(error_type, str) and error_type in errors
                        or any(observed_error(v) for v in value.values()))
            return isinstance(value, list) and any(observed_error(v) for v in value)

        return observed_error(report)
    return False


def _failure_report(exc):
    if isinstance(exc, RequestHumanTakeover):
        try:
            report = json.loads(str(exc))
            if isinstance(report, dict):
                return report
        except ValueError:
            pass
    report = {'ok': False, 'completed': False, 'reason': 'routine_exception',
              'error_type': type(exc).__name__}
    if isinstance(exc, (TimeoutError, ConnectionError, subprocess.TimeoutExpired)):
        report['retryable'] = True
    return report


def _report_next_run(report):
    value = report.get('next_run')
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError('next_run must be a timezone-aware ISO datetime string')
    target = datetime.fromisoformat(value)
    if target.tzinfo is None:
        raise ValueError('next_run requires an explicit timezone')
    return target


def _login_popup_handler(config):
    """Use shared task preferences even when a manual hook has no routine binding."""
    if config.task in ROUTINES:
        enabled = config.RoutineSettings.MonthlyCard
        signin_enabled = getattr(config.RoutineSettings, 'SignIn', False)
    else:
        config.config_cache()
        enabled = config.cross_get('DailyRoutine', 'RoutineSettings', 'MonthlyCard', default=True)
        signin_enabled = config.cross_get('DailyRoutine', 'RoutineSettings', 'SignIn', default=True)
    if enabled:
        from module.monthly_card import handle_monthly_card
    if signin_enabled:
        from module.rewards import handle_login_signin
    if not (enabled or signin_enabled):
        return enabled, None

    def handler(device, observed_frame=None, *, login_context=False):
        if enabled:
            receipt = handle_monthly_card(device, observed_frame=observed_frame,
                                          login_context=login_context)
            if receipt.get('handled') is True or receipt.get('ok') is not True:
                return receipt
        if signin_enabled:
            return handle_login_signin(device, observed_frame=observed_frame)
        return receipt

    return enabled, handler


def validate_routine_report(report):
    """Fail closed: returning normally is not proof of task or claim completion."""
    try:
        _json(report)
        if not isinstance(report, dict):
            raise ValueError('report must be an object')
        if type(report.get('ok')) is not bool or type(report.get('completed')) is not bool:
            raise ValueError('ok and completed must be booleans')
        if not isinstance(report.get('reason'), str) or not report['reason'].strip():
            raise ValueError('reason is required')
        _report_next_run(report)
        if report.get('uncertain') is not None and not _explicit_uncertainty(report):
            raise ValueError('uncertainty requires an identified irreversible action and evidence')
        if _explicit_uncertainty(report) and report['completed']:
            raise ValueError('uncertain actions cannot be marked complete')
        required, results = report.get('required'), report.get('results')
        if (not isinstance(required, list) or not required
                or any(not isinstance(name, str) or not name.strip() for name in required)
                or len(set(required)) != len(required) or not isinstance(results, list)):
            raise ValueError('required must be a nonempty unique manifest; results must be a list')
        seen = set()
        for result in results:
            if (not isinstance(result, dict) or not isinstance(result.get('task'), str)
                    or not result['task'].strip() or result['task'] in seen
                    or type(result.get('completed')) is not bool
                    or type(result.get('verified')) is not bool):
                raise ValueError('invalid or duplicate action result')
            seen.add(result['task'])
            if result['completed'] and not _verified_result(result):
                raise ValueError('completed action lacks verified observation evidence')
        verified = {result['task'] for result in results if _verified_result(result)}
        if report['completed'] and (not report['ok'] or not set(required).issubset(verified)):
            raise ValueError('completion does not cover every required action')
    except (TypeError, ValueError, OverflowError) as exc:
        raise RequestHumanTakeover(_json({'ok': False, 'reason': 'invalid_routine_report',
                                         'detail': str(exc)})) from exc
    return report


class RoutineLedger:
    """Durable action evidence and attempt state, separate from editable queue times."""

    def __init__(self, config_name):
        error = validate_config_name(config_name)
        if error:
            raise ValueError(error)
        self.path = Path(str(env.PROJECT_ROOT)) / 'config' / f'{config_name}.routine.sqlite3'
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('''CREATE TABLE IF NOT EXISTS routine (
                serial TEXT NOT NULL, task TEXT NOT NULL, period TEXT NOT NULL,
                status TEXT NOT NULL, attempts INTEGER NOT NULL,
                progress TEXT NOT NULL, report TEXT NOT NULL, next_run TEXT,
                failures INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (serial, task, period))''')
            if 'failures' not in {row['name'] for row in db.execute('PRAGMA table_info(routine)')}:
                db.execute('ALTER TABLE routine ADD COLUMN failures INTEGER NOT NULL DEFAULT 0')
            db.execute('''CREATE TABLE IF NOT EXISTS actor_state (
                serial TEXT NOT NULL, actor TEXT NOT NULL, state TEXT NOT NULL,
                PRIMARY KEY (serial, actor))''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @contextmanager
    def lock(self):
        # The CLI also locks the device, but GUI/on-demand callers may coexist.
        with self.path.with_suffix('.lock').open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RequestHumanTakeover('routine_worker_busy') from exc
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    @staticmethod
    def decode(row):
        if row is None:
            return None
        row = dict(row)
        for key in ('progress', 'report'):
            row[key] = json.loads(row[key])
        if row['next_run']:
            row['next_run'] = datetime.fromisoformat(row['next_run'])
        return row

    def get(self, serial, task, period):
        with self.connect() as db:
            return self.decode(db.execute('SELECT * FROM routine WHERE serial=? AND task=? AND period=?',
                                          (serial, task, period)).fetchone())

    def blocked(self, serial, task):
        with self.connect() as db:
            return self.decode(db.execute(
                "SELECT * FROM routine WHERE serial=? AND task=? AND status='uncertain' "
                'ORDER BY period DESC LIMIT 1', (serial, task)).fetchone())

    def save(self, row):
        values = {'failures': 0, **row, 'progress': _json(row['progress']), 'report': _json(row['report']),
                  'next_run': row['next_run'].isoformat() if row['next_run'] else None}
        with self.connect() as db:
            db.execute('''INSERT INTO routine
                (serial, task, period, status, attempts, progress, report, next_run, failures) VALUES
                (:serial, :task, :period, :status, :attempts, :progress, :report, :next_run, :failures)
                ON CONFLICT(serial, task, period) DO UPDATE SET
                status=excluded.status, attempts=excluded.attempts, progress=excluded.progress,
                report=excluded.report, next_run=excluded.next_run, failures=excluded.failures''', values)

    def actor_states(self, serial):
        with self.connect() as db:
            return {row['actor']: json.loads(row['state']) for row in db.execute(
                'SELECT actor, state FROM actor_state WHERE serial=?', (serial,))}

    def save_actor_state(self, serial, actor, state):
        if not isinstance(actor, str) or not actor.strip() or not isinstance(state, dict):
            raise ValueError('Actor checkpoints require an action ID and a JSON object')
        value = _json(state)
        with self.connect() as db:
            db.execute('''INSERT INTO actor_state VALUES (?, ?, ?)
                ON CONFLICT(serial, actor) DO UPDATE SET state=excluded.state''', (serial, actor, value))

    def reset_restart(self, serial, period):
        state = self.actor_states(serial).get('_reset_restart', {})
        return state if state.get('period') == period else None


@dataclass
class _HeadlessRun:
    limit: int | None
    completed: int = 0
    last_run: dict | None = None
    error: Exception | None = None
    reason: str = 'stopped'
    results: dict = field(default_factory=dict)


class Scheduler(TaskEntryGenerated):
    _hooks = frozenset({'GotoMain', 'RestartGame', 'StopGame', 'RestartDevice', 'StopDevice'})
    _headless = None

    def create_config(self):
        error = validate_config_name(self.config_name)
        if error:
            raise ValueError(error)
        return Config(self.config_name)

    def create_device(self):
        serial = self._configured_serial()
        # The adapter validates both sources against the same loopback/port rules.
        from module.device import PromiliaDevice
        return PromiliaDevice(serial)

    def _configured_serial(self):
        self.config.config_cache()
        serial = os.environ.get('APC_SERIAL')
        if serial is None:
            serial = self.config.cross_get('DailyRoutine', 'RoutineSettings', 'Serial')
            if not serial:
                serial = self.config.cross_get('MapRoundTrip', 'MapSettings', 'Serial')
        if not serial:
            raise ValueError('Set APC_SERIAL, RoutineSettings.Serial or MapSettings.Serial explicitly')
        return serial

    @cached_property
    def ledger(self):
        return RoutineLedger(self.config_name)

    @cached_property
    def device(self):
        return _StopAwareDevice(self.create_device())

    @staticmethod
    def _checked(report):
        if report['ok'] is not True:
            raise RequestHumanTakeover(json.dumps(report, ensure_ascii=False))
        return report

    @staticmethod
    def _check_stop():
        if BackendBridge().scheduler_stopping.is_set():
            raise SchedulerStop

    @contextmanager
    def _stop_signals(self):
        bridge = BackendBridge()
        if (getattr(self, '_signals_installed', False) or bridge.inited
                or current_thread() is not main_thread()):
            yield
            return
        if signal.getitimer(signal.ITIMER_REAL) != (0.0, 0.0):
            raise RuntimeError('APC shutdown watchdog requires an unused real-time signal timer')
        handlers = {}
        self._signals_installed = True

        def stop(signum, frame):
            if self._headless is not None:
                self._headless.reason = signal.Signals(signum).name
            if not bridge.scheduler_stopping.is_set():
                bridge.scheduler_stopping.set()
                signal.setitimer(signal.ITIMER_REAL, STOP_GRACE_SECONDS)

        def cancel(signum, frame):
            raise _WorkerCancelled

        try:
            for sig, handler in ((signal.SIGINT, stop), (signal.SIGTERM, stop), (signal.SIGALRM, cancel)):
                handlers[sig] = signal.signal(sig, handler)
            yield
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            for sig, handler in handlers.items():
                signal.signal(sig, handler)
            self._signals_installed = False
            bridge.scheduler_stopping.clear()

    def _reset_restart(self, serial, period):
        """Issue at most one reset force-stop; later attempts observe, never resend."""
        state = self.ledger.reset_restart(serial, period)
        if state and state.get('ready_for_startup'):
            return state
        self._check_stop()
        if state is None:
            running = self.device.game_running()
            state = {'period': period, 'requested_at': getnow().isoformat(),
                     'stop_requested': running, 'ready_for_startup': not running,
                     'reason': 'reset_restart_requested' if running else 'cold_start_after_reset'}
            # Commit intent before input. A crash/lost transport reply cannot
            # authorize another force-stop in the same reset period.
            self.ledger.save_actor_state(serial, '_reset_restart', state)
            if running:
                self.device.stop_game()
        if not state['ready_for_startup']:
            if self.device.game_running():
                raise RequestHumanTakeover(_json({
                    'ok': False, 'completed': False, 'retryable': True,
                    'reason': 'reset_stop_unconfirmed', 'reset_restart': state}))
            state.update(ready_for_startup=True, reason='reset_stop_confirmed')
            self.ledger.save_actor_state(serial, '_reset_restart', state)
        return state

    def RestartGame(self):
        return self.GotoMain(restart=True)

    def GotoMain(self, *, popup_handler=None, restart=False):
        self._check_stop()
        from module.lifecycle import classify, ensure_world
        from module.recovery import detect_recovery, recover_to_world
        if type(restart) is not bool:
            raise ValueError('restart must be a boolean')
        if popup_handler is None:
            _, popup_handler = _login_popup_handler(self.config)
        popup_reports = []
        login_source = None

        def popup(device, observed_frame=None):
            self._check_stop()
            result = popup_handler(device, observed_frame=observed_frame,
                                   login_context=login_source is not None)
            signin = result.get('task') == 'daily_sign_in'
            continuation = (
                signin and result.get('needs_continuation') is True
                and result.get('final_page') in ('events', 'main_menu', 'reward_receipt')
                or not signin and result.get('pending_startup_continuation') is True
                and result.get('dismissal_verified') is True and result.get('final_page') == 'sign_in')
            if (result.get('handled') is True and result.get('ok') is True
                    and (result.get('verified') is not True or not result.get('evidence')
                         or result.get('final_page') != 'world' and not continuation
                         or not signin and (result.get('completed') is not True
                                            or result.get('receipt_verified') is not True))):
                result = {**result, 'ok': False, 'reason': 'startup_popup_unverified'}
            if result.get('handled') is True or result.get('ok') is not True:
                popup_reports.append(result)
            return result

        def finish(report):
            if login_source is not None:
                report = {**report, 'startup_login_context': login_source}
            for receipt in popup_reports:
                key = 'sign_in' if receipt.get('task') == 'daily_sign_in' else 'monthly_card'
                report = {**report, key: receipt}
            return self._checked(report)

        class StartupContinuation(BaseException):
            # Leave lifecycle's observation loop without misreporting a transport
            # error or waiting on a known non-world startup continuation.
            pass

        class PopupDevice:
            # Delegate every guarded operation. The callback receives the real
            # adapter so its confirmation screenshots cannot recurse into us.
            def __init__(self, device):
                self._device = device
                self._last_frame = None

            def __getattr__(self, name):
                return getattr(self._device, name)

            def launch_game(self):
                nonlocal login_source
                result = self._device.launch_game()
                login_source = 'launch_game'
                return result

            def tap(self, x, y):
                nonlocal login_source
                was_title = self._last_frame is not None and classify(self._last_frame)['page'] == 'title'
                result = self._device.tap(x, y)
                if was_title:
                    login_source = 'start_title'
                return result

            def screenshot(self):
                frame = self._device.screenshot()
                pending = False
                for _ in range(3):
                    result = popup(self._device, observed_frame=frame)
                    if result.get('ok') is not True:
                        raise RuntimeError('monthly_popup_failed')
                    if result.get('handled') is not True:
                        if pending:
                            raise StartupContinuation
                        self._last_frame = frame
                        return frame
                    frame = self._device.screenshot()
                    if result.get('final_page') == 'world':
                        self._last_frame = frame
                        return frame
                    pending = True
                raise StartupContinuation

        lifecycle_device = PopupDevice(self.device) if popup_handler is not None else self.device
        try:
            if not restart and self.device.foreground_package() == 'com.manjuu.promilia':
                try:
                    frame = lifecycle_device.screenshot()
                except RuntimeError:
                    if popup_reports and popup_reports[-1].get('ok') is not True:
                        return finish({**popup_reports[-1], 'reason': 'startup_popup_unverified'})
                    raise
                observed = detect_recovery(frame)
                if observed.get('page') not in ('unknown', 'loading', 'title', 'world'):
                    return finish(recover_to_world(self.device))
            report = ensure_world(lifecycle_device, restart=True) if restart else ensure_world(lifecycle_device)
        except StartupContinuation:
            return finish(recover_to_world(self.device))
        # A return to HOME plus a missing process is positive evidence of an exit.
        # Never restart for an unknown UI, external auth activity, or a live background game.
        if (not restart and not report['ok'] and report.get('final_page') == 'home'
                and report['reason'] in {'unexpected_foreground', 'deadline'}
                and not self.device.game_running()):
            self._check_stop()
            if self.config.task in ROUTINES:
                # Retry from the observed stopped process without issuing a
                # second reset force-stop in this period.
                return finish({**report, 'retryable': True})
            try:
                retry = ensure_world(lifecycle_device, restart=True)
            except StartupContinuation:
                return finish(recover_to_world(self.device))
            report = {**retry, 'recovered_from': report}
        return finish(report)

    def _routine_startup(self):
        """Launch normally; a recognized monthly popup may finish world entry."""
        enabled, handler = _login_popup_handler(self.config)
        if enabled:
            from module.monthly_card import detect_monthly_card, run_monthly_card
        options = {'popup_handler': handler} if handler is not None else {}
        try:
            report = self.GotoMain(**options)
        except RequestHumanTakeover as exc:
            failure = _failure_report(exc)
            if (not enabled or failure.get('monthly_card') is not None or failure.get('sign_in') is not None
                    or failure.get('reason') not in ('deadline', 'unknown_page_timeout', 'unsupported_page')
                    or failure.get('final_page') not in ('unknown', 'monthly_card', 'monthly_card_received')):
                raise
            self._check_stop()
            frame = self.device.screenshot()
            observed = detect_monthly_card(frame)
            login_context = failure.get('startup_login_context') in ('launch_game', 'start_title')
            explicit_monthly = (observed.get('page') in ('monthly_card', 'monthly_card_received')
                                and observed.get('identity_verified') is True
                                and observed.get('layout_verified') is True)
            login_bundle = (login_context and observed.get('page') == 'login_reward_bundle'
                            and observed.get('bundle_verified') is True
                            and observed.get('layout_verified') is True)
            if not (explicit_monthly or login_bundle):
                raise
            receipt = run_monthly_card(self.device, observed_frame=frame, login_context=login_context)
            report = {**receipt, 'monthly_card': receipt, 'startup_recovered_from': failure}
            if (receipt.get('ok') is True and receipt.get('pending_startup_continuation') is True
                    and receipt.get('receipt_verified') is True and receipt.get('dismissal_verified') is True):
                report = {**self.GotoMain(**options), 'monthly_card': receipt, 'startup_recovered_from': failure}
        for key in ('monthly_card', 'sign_in'):
            receipt = report.get(key)
            if receipt is None:
                continue
            pending = (receipt.get('pending_startup_continuation') is True if key == 'monthly_card'
                       else receipt.get('needs_continuation') is True)
            returned = receipt.get('final_page') == 'world' or (
                pending and report.get('ok') is True and report.get('final_page') == 'world')
            if (receipt.get('ok') is not True or receipt.get('handled') is not True
                    or receipt.get('verified') is not True or not returned or not receipt.get('evidence')
                    or key == 'monthly_card' and (receipt.get('completed') is not True
                                                  or receipt.get('receipt_verified') is not True)):
                raise RequestHumanTakeover(_json({
                    'ok': False, 'completed': False, 'reason': key + '_startup_unverified',
                    key: receipt, 'lifecycle': report}))
            if receipt.get('completed') is not True:
                continue
            if pending:
                receipt = {**receipt, 'post_popup_page': receipt['final_page'], 'final_page': 'world',
                           'pending_startup_continuation': False, 'needs_continuation': False,
                           'evidence': {**receipt['evidence'], 'startup_continuation': {
                               'ok': report['ok'], 'final_page': report['final_page'],
                               'sign_in': report.get('sign_in') if key == 'monthly_card' else None}}}
            result = {'task': key, 'completed': True, 'verified': True, 'evidence': receipt}
            results = getattr(self.config, 'routine_startup_results', None)
            checkpoint = getattr(self.config, 'routine_checkpoint', None)
            if self.config.task in ROUTINES and isinstance(results, list) and callable(checkpoint):
                results.append(result)
                checkpoint(result)
        return report

    def StopGame(self):
        self._check_stop()
        self.device.stop_game()
        if self.device.game_running():
            return self._checked({'ok': False, 'reason': 'stop_unconfirmed', 'events': [{'action': 'stop_game'}]})
        return {'ok': True, 'reason': 'game_stopped', 'events': [{'action': 'stop_game'}]}

    def StopDevice(self):
        return self._checked({'ok': False, 'reason': 'device_stop_unsupported', 'events': []})

    def RestartDevice(self):
        return self._checked({'ok': False, 'reason': 'device_restart_unsupported', 'events': []})

    def MapRoundTrip(self):
        lifecycle = self.GotoMain()
        self._check_stop()
        try:
            report = super().MapRoundTrip()
        except RequestHumanTakeover as exc:
            # The map task carries JSON observations on refusal. Preserve both phases.
            try:
                report = json.loads(str(exc))
            except ValueError:
                report = None
            if not isinstance(report, dict):
                report = {'reason': str(exc)}
            raise RequestHumanTakeover(json.dumps({**report, 'ok': False, 'lifecycle': lifecycle},
                                                  ensure_ascii=False)) from exc
        return {**report, 'lifecycle': lifecycle}

    def DailyRoutine(self):
        return self._routine('DailyRoutine')

    def WeeklyRoutine(self):
        return self._routine('WeeklyRoutine')

    def acknowledge_takeover(self, task):
        """Resolve only an evidenced irreversible uncertainty, not ordinary interruption."""
        if task not in ROUTINES:
            raise ValueError(f'Not a routine: {task!r}')
        serial = self._configured_serial()
        with self.ledger.lock():
            while row := self.ledger.blocked(serial, task):
                row.update(status='retry', failures=0, next_run=getnow())
                self.ledger.save(row)
            self.config.cross_set(task, 'Scheduler', 'NextRun', getnow())

    def retry_now(self, task):
        """Make unfinished work due without clearing attempts, budgets, or uncertainty."""
        if task not in ROUTINES:
            raise ValueError(f'Not a routine: {task!r}')
        self._check_stop()
        with self.ledger.lock():
            self.config.release()
            self.config.init_task()
            serial = self._configured_serial()
            blocked = self.ledger.blocked(serial, task)
            if blocked:
                raise RequestHumanTakeover(_json({
                    'ok': False, 'reason': 'routine_takeover_latched', 'task': task,
                    'period': blocked['period'], 'previous': blocked['report']}))
            now = getnow()
            period, _ = reset_window(task, now)
            row = self.ledger.get(serial, task, period)
            if row and row['status'] == 'completed':
                return {'ok': True, 'task': task, 'period': period, 'changed': False,
                        'reason': 'already_completed', 'next_run': row['next_run'].isoformat()}
            if row:
                row.update(status='retry', next_run=now)
                row['report'].update(completed=False, status='retry', next_run=now.isoformat())
                self.ledger.save(row)
            self.config.cross_set(task, 'Scheduler', 'NextRun', now)
        return {'ok': True, 'task': task, 'period': period, 'changed': True,
                'reason': 'retry_requested', 'next_run': now.isoformat()}

    def _routine(self, task):
        with self.ledger.lock():
            return self._routine_locked(task)

    def _routine_locked(self, task):
        now = getnow()
        period, reset = reset_window(task, now)
        serial = self._configured_serial()
        blocked = self.ledger.blocked(serial, task)
        if blocked:
            raise RequestHumanTakeover(_json({'ok': False, 'reason': 'routine_takeover_latched',
                                             'task': task, 'period': blocked['period'],
                                             'previous': blocked['report']}))
        row = self.ledger.get(serial, task, period)
        if row and row['status'] == 'completed':
            return {**row['report'], 'cached': True}
        if row and row['status'] in ('pending', 'retry', 'deferred') and row['next_run'] and row['next_run'] > now:
            return {**row['report'], 'cached': True}
        if row is None:
            row = dict(serial=serial, task=task, period=period, status='retry', attempts=0,
                       progress={}, report={}, next_run=None, failures=0)
        if row['status'] == 'deferred':
            row['failures'] = 0
        self._check_stop()
        row.update(status='running', attempts=row['attempts'] + 1, next_run=None, report={})
        self.ledger.save(row)
        config = self.config

        def checkpoint(result):
            if not _verified_result(result):
                raise RequestHumanTakeover('Cannot checkpoint an unverified action')
            # A serialized copy prevents the routine from mutating saved evidence.
            row['progress'][result['task']] = json.loads(_json(result))
            self.ledger.save(row)
            config.routine_progress[result['task']] = json.loads(_json(result))
            self._check_stop()

        def save_state(actor, state):
            # In-flight observations survive resets but never count as completed
            # work. Daily/weekly actors reconcile the same underlying account.
            self.ledger.save_actor_state(serial, actor, state)
            config.routine_state[actor] = json.loads(_json(state))

        config.routine_period = period
        config.routine_progress = json.loads(_json(row['progress']))
        config.routine_checkpoint = checkpoint
        config.routine_state = self.ledger.actor_states(serial)
        config.routine_save_state = save_state
        config.routine_startup = self._routine_startup
        config.routine_startup_results = []
        config.routine_stop_event = BackendBridge().scheduler_stopping
        config.routine_reset_restart = None
        try:
            # Missing incoming modules must fail before any device interaction.
            from module.routine import Routine
            if not callable(getattr(Routine, 'run', None)):
                raise RequestHumanTakeover('Routine.run is unavailable')
            if task == 'DailyRoutine':
                config.routine_reset_restart = self._reset_restart(serial, period)
            managed = getattr(Routine, 'manages_lifecycle', False) is True
            startup = config.routine_reset_restart
            needs_startup = (not managed or startup is not None and not startup.get('startup_complete')
                             or not self.device.game_running())
            lifecycle = self._routine_startup() if needs_startup else None
            if startup is not None and lifecycle is not None:
                startup.update(startup_complete=True, started_at=getnow().isoformat())
                self.ledger.save_actor_state(serial, '_reset_restart', startup)
            self._check_stop()
            report = validate_routine_report(getattr(super(), task)())
            report = {**report, 'period': period, 'attempt': row['attempts']}
            if config.routine_reset_restart is not None:
                report['reset_restart'] = config.routine_reset_restart
            if lifecycle is not None:
                report['lifecycle'] = lifecycle
            row['report'] = report
            for result in report['results']:
                if _verified_result(result):
                    checkpoint(result)
            if _explicit_uncertainty(report):
                raise RequestHumanTakeover(_json(report))
            if not report['ok'] or report.get('human_takeover'):
                raise RequestHumanTakeover(_json(report))
            finished = getnow()
            row['failures'] = 0
            if report['completed']:
                row.update(status='completed', next_run=reset)
            else:
                target = _report_next_run(report)
                if target is None or target <= finished:
                    target = finished + timedelta(minutes=config.RoutineSettings.RetryMinutes)
                row.update(status='pending', next_run=min(reset, target))
            report['status'] = row['status']
            report['next_run'] = row['next_run'].isoformat()
            self.ledger.save(row)
            return report
        except (_WorkerCancelled, SchedulerStop, KeyboardInterrupt) as exc:
            if getattr(self, '_signals_installed', False):
                signal.setitimer(signal.ITIMER_REAL, 0)
            # Routine snapshots reconcile ordinary claims/resources on resumption.
            uncertain = _explicit_uncertainty(row['report'])
            status = 'uncertain' if uncertain else 'interrupted'
            row.update(status=status, next_run=None if uncertain else getnow(), report={
                **row['report'], 'ok': False, 'completed': False, 'reason': status, 'status': status,
                'period': period, 'attempt': row['attempts']})
            self.ledger.save(row)
            if self._headless is not None:
                self._headless.results[task] = row['report']
                self._headless.last_run = row['report']
            if isinstance(exc, _WorkerCancelled):
                raise SchedulerStop from exc
            raise
        except Exception as exc:
            failure = _failure_report(exc)
            failure.update(ok=False, completed=False, period=period, attempt=row['attempts'])
            if _explicit_uncertainty(failure):
                row.update(status='uncertain', next_run=None)
            elif _transient_failure(failure, actor_states=config.routine_state):
                row['failures'] += 1
                exhausted = row['failures'] >= config.RoutineSettings.MaxAttempts
                delay = config.RoutineSettings.RetryMinutes
                if exhausted:
                    delay = max(delay, config.RoutineSettings.RetryCooldownMinutes)
                row.update(status='deferred' if exhausted else 'retry',
                           next_run=min(reset, getnow() + timedelta(minutes=delay)))
                failure.update(retryable=True, human_takeover=False, failures=row['failures'])
            else:
                # Unknown UI/invalid reports stop this run, but are not an
                # indefinite cross-reset latch. A new run observes again.
                row.update(status='blocked', next_run=None)
            failure['status'] = row['status']
            failure['next_run'] = row['next_run'].isoformat() if row['next_run'] else None
            row['report'] = failure
            self.ledger.save(row)
            if row['status'] in ('retry', 'deferred'):
                return failure
            raise RequestHumanTakeover(_json(row['report'])) from exc
        finally:
            for name in ('routine_period', 'routine_progress', 'routine_checkpoint',
                         'routine_state', 'routine_save_state', 'routine_startup',
                         'routine_stop_event', 'routine_reset_restart', 'routine_startup_results'):
                config.__dict__.pop(name, None)

    def _dispatch(self, task):
        self._check_stop()
        # Re-read the selected serial per dispatch; readiness and map use the same adapter.
        self.__dict__.pop('device', None)
        config = self.config
        config.runner_owns_delay = True
        try:
            return getattr(self, task)()
        except _WorkerCancelled as exc:
            raise SchedulerStop from exc
        finally:
            config.runner_owns_delay = False

    def run_once(self, task='DailyRoutine'):
        """Run one task; routine decisions persist NextRun for CLI/dashboard consistency."""
        if task not in self._hooks and task not in self.config.get_all_tasks():
            raise ValueError(f'Unknown scheduled task: {task!r}')
        self.config.release()
        # Internal idle hooks have no task-specific scheduler group.
        self.config.init_task(task if task in self.config.mod.task_index_data() else '')
        with self._stop_signals():
            report = self._dispatch(task)
            if task in ROUTINES:
                row = self.ledger.get(self._configured_serial(), task, report['period'])
                self.config.task_delay(target=row['next_run'], task=task)
            return report

    def run_routines(self):
        """One non-waiting CLI round of both enabled routines, with explicit pending work."""
        results = {}
        for task in ROUTINES:
            self.config.release()
            self.config.init_task(task)
            if not self.config.Scheduler.Enable:
                continue
            report = self.run_once(task)
            results[task] = report
            row = self.ledger.get(self._configured_serial(), task, report['period'])
            self.config.task_delay(target=row['next_run'], task=task)
        completed = [task for task, report in results.items() if report['completed']]
        pending = [task for task in results if task not in completed]
        return {'ok': bool(results) and all(report['ok'] for report in results.values()),
                'completed': bool(results) and not pending, 'completed_tasks': completed,
                'pending': pending, 'results': results,
                'next_runs': {task: report['next_run'] for task, report in results.items()}}

    def schedule_status(self):
        """JSON-safe queue/ledger status without constructing or contacting a device."""
        self.config.release()
        self.config.init_task()
        now = getnow()
        serial = self._configured_serial()
        tasks = {}
        for task in ROUTINES:
            period, reset = reset_window(task, now)
            row = self.ledger.get(serial, task, period)
            enabled = self.config.is_task_enabled(task)
            target = row['next_run'] if row and row['next_run'] else self.config.cross_get(
                task, 'Scheduler', 'NextRun')
            tasks[task] = {'enabled': enabled, 'period': period,
                           'status': row['status'] if row else 'not_started',
                           'completed': bool(row and row['status'] == 'completed'),
                           'next_run': target.isoformat(), 'reset_at': reset.isoformat()}
        return {'serial': serial, 'time': now.isoformat(), 'tasks': tasks,
                'reset_restart': self.ledger.reset_restart(serial, reset_window('DailyRoutine', now)[0])}

    def run_schedule(self, interval_minutes=None, *, max_runs=1):
        """Run the real queue without discarding completion or retry state.

        interval_minutes is retained for the CLI's diagnostic map setting only.
        Daily and weekly routines always use the China reset calendar.
        """
        if interval_minutes is not None and (type(interval_minutes) is not int or not 5 <= interval_minutes <= 1440):
            raise ValueError('interval_minutes must be an integer from 5 to 1440')
        if max_runs is not None and (type(max_runs) is not int or max_runs < 1):
            raise ValueError('max_runs must be a positive integer or None')
        bridge = BackendBridge()
        if bridge.inited or self._headless is not None or current_thread() is not main_thread():
            raise RuntimeError('run_schedule requires a standalone CLI on the main thread')
        state = _HeadlessRun(limit=max_runs)
        self._headless = state
        try:
            bridge.scheduler_stopping.clear()
            config = self.config
            config.release()
            if interval_minutes is not None:
                config.cross_set('MapRoundTrip', 'MapSettings', 'IntervalMinutes', interval_minutes)
            with self._stop_signals():
                try:
                    self.run()
                except _WorkerCancelled:
                    self._on_scheduler_stop()
        finally:
            bridge.scheduler_stopping.clear()
            self._headless = None
        if state.error is not None:
            raise state.error
        return {'ok': True, 'reason': state.reason, 'completed': state.completed, 'last_run': state.last_run,
                'pending': [task for task, report in state.results.items() if not report.get('completed', True)],
                'results': state.results,
                'next_runs': {task: data['next_run'] for task, data in self.schedule_status()['tasks'].items()
                              if data['enabled']}}

    def _task_loop(self):
        try:
            self._check_stop()
            self._reconcile_routines()
            return super()._task_loop()
        except SchedulerStop:
            raise
        except RequestHumanTakeover as exc:
            if self._headless is not None:
                self._headless.error = exc
            raise SchedulerError from exc
        except SchedulerError as exc:
            # Alasio's GUI loop reports failures over the backend and returns normally.
            # A headless caller has no pipe, so surface the error after normal shutdown.
            if self._headless is not None:
                self._headless.error = exc.__cause__ or exc.__context__ or exc
            raise
        except Exception as exc:
            if self._headless is not None:
                self._headless.error = exc
            logger.exception(exc)
            raise SchedulerError from exc

    def _reconcile_routines(self):
        """Recover queue writes after crashes; stale future dates cannot hide unfinished work."""
        self.config.release()
        self.config.init_task()
        now = getnow()
        for task in ROUTINES:
            if not self.config.is_task_enabled(task):
                continue
            serial = self._configured_serial()
            blocked = self.ledger.blocked(serial, task)
            if blocked:
                raise RequestHumanTakeover(_json({'ok': False, 'reason': 'routine_takeover_latched',
                                                 'task': task, 'previous': blocked['report']}))
            period, _ = reset_window(task, now)
            row = self.ledger.get(serial, task, period)
            target = (row['next_run'] if row and row['status'] in ('completed', 'pending', 'retry', 'deferred')
                      and row['next_run'] else now)
            current = self.config.cross_get(task, 'Scheduler', 'NextRun')
            if current != target and (row or current > now):
                self.config.cross_set(task, 'Scheduler', 'NextRun', target)

    def _run_task(self, task):
        try:
            report = self._dispatch(task)
            if task == 'MapRoundTrip':
                self._checked(report)
                self.config.task_delay(minute=self.config.MapSettings.IntervalMinutes)
            elif task in ROUTINES:
                period = report.get('period')
                row = self.ledger.get(self._configured_serial(), task, period)
                if not row or row['next_run'] is None:
                    raise RequestHumanTakeover('Routine has no verified scheduling decision')
                self.config.task_delay(target=row['next_run'])
                if self._headless is not None:
                    self._headless.results[task] = report
                    self._headless.last_run = report
                if not report['completed']:
                    # Alasio's bool records dispatch handling, not actor completion.
                    # Bounded retry/pending decisions must not trip its failure stop.
                    return True
            elif task in {'RestartGame', 'RestartDevice'}:
                # Scheduled restart hooks must not remain due and spin forever.
                self.config.task_delay(target=reset_window('DailyRoutine', getnow())[1], task=task)
            if task in (*ROUTINES, 'MapRoundTrip'):
                if self._headless is not None:
                    state = self._headless
                    state.completed += 1
                    state.last_run = report
                    if state.completed == state.limit:
                        if state.reason == 'stopped':
                            state.reason = 'max_runs'
                        BackendBridge().scheduler_stopping.set()
        except SchedulerStop:
            raise
        except RequestHumanTakeover as exc:
            logger.warning(str(exc))
            raise SchedulerError from exc
        except Exception as exc:
            logger.exception(exc)
            raise SchedulerError from exc
        return True

    def _on_task_switch(self, task):
        # No device is needed for startup, idle or shutdown notifications.
        TaskState.reset_all_subclasses()
        self._send_scheduler_running(task)

    def _on_idle(self):
        self.__dict__.pop('device', None)
        self._on_task_switch(None)

    def _on_game_stop(self):
        # The custom adapter has no obligation to implement preview hooks.
        device = self.__dict__.get('device')
        notify = getattr(device, 'backend_send_preview_stop', None)
        if notify is not None:
            notify()

    def _wait_future(self, task, future):
        # Alasio clears memory-only overrides at the start of each scheduler iteration.
        group = 'MapSettings' if task == 'MapRoundTrip' else 'RoutineSettings'
        source = 'MapRoundTrip' if task == 'MapRoundTrip' else 'DailyRoutine'
        self.config.override(Optimization_WhenTaskQueueEmpty=self.config.cross_get(source, group, 'IdleAction'))
        try:
            return super()._wait_future(task, future)
        except SchedulerError as exc:
            if not _transient_failure(_failure_report(exc.__cause__ or exc)):
                raise
            # An optional idle action gets one attempt. A transport outage does
            # not invalidate completed work or stop the next scheduled snapshot.
            logger.warning('Transient idle action failure; wait without further device input')
            self.config.override(Optimization_WhenTaskQueueEmpty='stay_there')
            return super()._wait_future(task, future)
