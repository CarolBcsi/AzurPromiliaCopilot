"""Offline CLI policy, persistence and dispatch contracts for home actors."""

import fcntl
import importlib
import inspect
import json
import sqlite3
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, create_autospec

import pytest

import apc
from module.routine import invoke_home_actor

COMMANDS = ("home-food", "home-production", "home-farm")
SERIAL = "127.0.0.1:15562"
CONFIG_NAME = "apc_15562"


@pytest.fixture
def rig(monkeypatch, tmp_path):
    from alasio.config.table.config import AlasioConfigTable
    from alasio.config.table.key import AlasioKeyTable
    from alasio.db.conn import SQLITE_POOL
    from alasio.ext import env
    from alasio.ext.path import PathStr

    from module import device, main, metrics, recovery

    monkeypatch.setattr(apc, "ROOT", tmp_path)
    monkeypatch.setattr(env, "PROJECT_ROOT", PathStr.new(str(tmp_path)))
    monkeypatch.setenv("APC_SERIAL", SERIAL)
    for table in (AlasioConfigTable, AlasioKeyTable):
        monkeypatch.setattr(table, "_singleton_instances", {})

    databases = set()

    def temporary_database(file):
        path = Path(str(file)).resolve()
        assert path.is_relative_to(tmp_path), f"Database outside temporary fixture: {path}"
        databases.add(path)
        return file

    # Guard new connections and reuse of any cached Alasio connection.
    connect, get_pool = sqlite3.connect, SQLITE_POOL.get_pool
    monkeypatch.setattr(sqlite3, "connect", lambda database, *a, **kw: connect(
        temporary_database(database), *a, **kw))
    monkeypatch.setattr(SQLITE_POOL, "get_pool", lambda file: get_pool(temporary_database(file)))
    ledger = main.RoutineLedger(CONFIG_NAME)
    events = []
    held = False
    lock = main.RoutineLedger.lock
    load = main.RoutineLedger.actor_states
    save = main.RoutineLedger.save_actor_state

    @contextmanager
    def checked_lock(self):
        nonlocal held
        with lock(self):
            assert not held
            held = True
            events.append("lock")
            try:
                yield
            finally:
                events.append("unlock")
                held = False

    def checked_load(self, serial):
        assert held
        events.append("load")
        return load(self, serial)

    def checked_save(self, serial, actor, state):
        assert held
        events.append("save")
        return save(self, serial, actor, state)

    monkeypatch.setattr(main.RoutineLedger, "lock", checked_lock)
    monkeypatch.setattr(main.RoutineLedger, "actor_states", checked_load)
    monkeypatch.setattr(main.RoutineLedger, "save_actor_state", checked_save)
    monkeypatch.setattr(main, "Scheduler", Mock(side_effect=AssertionError("unexpected scheduler")))
    offline = SimpleNamespace(serial=SERIAL)
    factory = Mock(return_value=offline)
    monkeypatch.setattr(device, "PromiliaDevice", factory)
    monkeypatch.setattr(recovery, "recover_to_world", Mock(side_effect=AssertionError("unexpected recovery")))
    observed = Mock(wraps=metrics.observed_values)
    recorded = Mock()
    monkeypatch.setattr(metrics, "observed_values", observed)
    monkeypatch.setattr(metrics, "record_metrics", recorded)

    def dispatch(command):
        monkeypatch.setattr(sys, "argv", ["apc.py", "--serial", SERIAL, command])
        return apc.execute(apc.cli(), [])

    return SimpleNamespace(ledger=ledger, databases=databases, events=events, device=offline, factory=factory,
                           dispatch=dispatch, observed=observed, recorded=recorded,
                           states=lambda: load(main.RoutineLedger(CONFIG_NAME), SERIAL),
                           seed=lambda actor, state: save(ledger, SERIAL, actor, state))


@pytest.mark.parametrize("pooled", [False, True])
def test_fixture_rejects_databases_outside_its_temporary_root(rig, tmp_path, pooled):
    from alasio.db.conn import SQLITE_POOL

    outside = tmp_path.parent / (tmp_path.name + ".sqlite3")
    with pytest.raises(AssertionError, match="Database outside temporary fixture"):
        (SQLITE_POOL.get_pool if pooled else sqlite3.connect)(outside)
    assert not outside.exists()


@pytest.mark.parametrize("command", (*COMMANDS, "home"))
def test_home_commands_parse_without_policy_overrides(monkeypatch, command):
    monkeypatch.setattr(sys, "argv", ["apc.py", "--serial", SERIAL, command])
    args = apc.cli()
    assert vars(args) == {"serial": SERIAL, "command": command}


@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize("flags", [
    ["--enable"], ["--enabled"], ["--force"], ["--automatic-refill"],
    ["--quantity", "999"], ["--max-units", "999"], ["--material-reserve", "0"],
    ["--resource-cap", "999"], ["--queues", "[]"],
])
def test_home_commands_reject_policy_overrides(monkeypatch, command, flags):
    monkeypatch.setattr(sys, "argv", ["apc.py", command, *flags])
    with pytest.raises(SystemExit) as exc:
        apc.cli()
    assert exc.value.code == 2


def actor_boundary(monkeypatch, *, enabled=True, operation=None):
    from module import routine

    policy = Mock(return_value={"Enabled": enabled})
    invoke = create_autospec(invoke_home_actor,
                             side_effect=operation or AssertionError("unexpected actor dispatch"))
    monkeypatch.setattr(routine, "home_actor_policy", policy)
    monkeypatch.setattr(routine, "invoke_home_actor", invoke)
    return policy, invoke


@pytest.mark.parametrize("command", COMMANDS)
def test_disabled_policy_never_constructs_device_or_changes_inflight(rig, monkeypatch, command):
    actor = apc.HOME_ACTORS[command]
    inflight = {"in_flight": {"action": "uncertain_spend"}}
    rig.seed(actor, inflight)
    policy, invoke = actor_boundary(monkeypatch, enabled=False)

    result = rig.dispatch(command)

    config, requested_actor = policy.call_args.args
    assert (config.config_name, config.task, requested_actor) == (CONFIG_NAME, "DailyRoutine", actor)
    assert result["report"]["status"] == "disabled"
    assert result["report"]["reason"] == "home_actor_disabled"
    assert result["ok"] and not result["completed"]
    assert rig.states()[actor] == inflight
    assert rig.events == ["lock", "unlock"]
    rig.factory.assert_not_called()
    invoke.assert_not_called()
    rig.recorded.assert_called_once_with(SERIAL, command, {})


@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize("ok,completed", [(True, True), (True, False), (False, False)])
def test_dispatch_loads_shared_state_and_checkpoints_before_input(rig, monkeypatch, command, ok, completed):
    actor = apc.HOME_ACTORS[command]
    previous = {"version": 1, "task": actor, "serial": SERIAL,
                "in_flight": {"action": "uncertain_spend"}, "reserved": 1}
    rig.seed(actor, previous)
    other = {"in_flight": {"action": "submit_order"}}
    rig.seed("home_trade", other)
    report = {"task": actor, "ok": ok, "completed": completed,
              "uncertain": {"action": "readback"} if not ok else None,
              "evidence": {"states": [{"page": "home_hub", "food": [25, 100]}]}}

    def operation(config, requested_actor, device, progress, checkpoint):
        assert (config.config_name, config.task, requested_actor) == (CONFIG_NAME, "DailyRoutine", actor)
        assert device is rig.device
        assert progress == previous
        assert rig.events == ["lock", "load"]
        assert not inspect.iscoroutinefunction(checkpoint)
        snapshot = {**progress, "in_flight": None, "reserved": 2}
        assert checkpoint(snapshot) is None
        # A separate connection must see the commit before the actor can send input.
        assert rig.states()[actor] == snapshot
        snapshot["reserved"] = 999
        assert rig.states()[actor]["reserved"] == 2
        return report

    policy, invoke = actor_boundary(monkeypatch, operation=operation)
    result = rig.dispatch(command)

    assert result == {"serial": SERIAL, "report": report, "ok": ok, "completed": completed}
    assert rig.events == ["lock", "load", "save", "unlock"]
    assert rig.states()["home_trade"] == other
    rig.factory.assert_called_once_with(SERIAL)
    invoke.assert_called_once()
    policy.assert_called_once()
    rig.observed.assert_called_once_with(report)
    rig.recorded.assert_called_once_with(SERIAL, command, {"food": 25})


@pytest.mark.parametrize("command", COMMANDS)
def test_interrupted_actor_resumes_durable_intent_on_next_invocation(rig, monkeypatch, command):
    actor = apc.HOME_ACTORS[command]
    intent = {"version": 1, "task": actor, "serial": SERIAL,
              "in_flight": {"action": "spend", "reserved": 1}}

    def interrupted(config, requested_actor, device, progress, checkpoint):
        assert progress is None
        checkpoint(intent)
        raise KeyboardInterrupt

    actor_boundary(monkeypatch, operation=interrupted)
    with pytest.raises(KeyboardInterrupt):
        rig.dispatch(command)
    assert rig.states()[actor] == intent

    def resumed(config, requested_actor, device, progress, checkpoint):
        assert progress == intent
        return {"ok": False, "completed": False, "reason": "reconciliation_required"}

    actor_boundary(monkeypatch, operation=resumed)
    result = rig.dispatch(command)
    assert not result["ok"] and not result["completed"]
    assert rig.states()[actor] == intent
    assert rig.events == ["lock", "load", "save", "unlock", "lock", "load", "unlock"]


@pytest.mark.parametrize("command", COMMANDS)
def test_shared_routine_lock_prevents_device_or_actor_dispatch(rig, monkeypatch, command):
    from alasio.base.exception import RequestHumanTakeover

    policy, invoke = actor_boundary(monkeypatch)
    with rig.ledger.path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(RequestHumanTakeover, match="routine_worker_busy"):
            rig.dispatch(command)
    assert rig.events == []
    rig.factory.assert_not_called()
    policy.assert_not_called()
    invoke.assert_not_called()


@pytest.mark.parametrize("command", COMMANDS)
def test_failed_checkpoint_cannot_authorize_actor_input(rig, monkeypatch, command):
    from module.main import RoutineLedger

    def operation(config, requested_actor, device, progress, checkpoint):
        checkpoint({"in_flight": {"action": "spend"}})
        pytest.fail("failed persistence must not authorize input")

    actor_boundary(monkeypatch, operation=operation)
    monkeypatch.setattr(RoutineLedger, "save_actor_state", Mock(side_effect=OSError("disk full")))
    with pytest.raises(OSError, match="disk full"):
        rig.dispatch(command)
    assert rig.events == ["lock", "load", "unlock"]
    assert rig.states() == {}


def test_metrics_failure_does_not_discard_native_receipt(rig, monkeypatch):
    report = {"ok": True, "completed": False, "reason": "pending",
              "evidence": {"states": [{"page": "home_hub", "food": [25, 100]}]}}
    actor_boundary(monkeypatch, operation=lambda *args, **kwargs: report)
    rig.recorded.side_effect = OSError("metrics unavailable")
    result = rig.dispatch("home-food")
    assert result["report"] is report
    assert result["ok"] and not result["completed"]
    assert result["metrics_error"] == "OSError"


@pytest.mark.parametrize("actor,group,values", [
    ("home_food", "HomeFood", {"TargetSatiety": 600, "FoodReserve": 2, "MaxUnits": 3}),
    ("home_production", "HomeProduction", {"TargetCycles": 1, "TargetStock": 7, "MaxMaterial": 3,
                                           "MaterialReserve": 2, "MaxOutput": 1}),
    ("home_farm", "HomeFarm", {"TargetSeeds": 3, "MaterialReserve": 2, "MaxPerPeriod": 4}),
])
@pytest.mark.parametrize("enabled", [False, True])
def test_real_helper_uses_saved_daily_policy_and_durable_state(rig, monkeypatch, actor, group, values, enabled):
    from module import routine
    from module.config.config import Config

    assert routine.invoke_home_actor is invoke_home_actor
    monkeypatch.setattr(routine, "_now", lambda: datetime(2026, 12, 1, 6, tzinfo=UTC))
    saved = Config(CONFIG_NAME, "DailyRoutine")
    saved.RoutineSettings.Serial = "127.0.0.1:16666"
    policy = getattr(saved, group)
    for key, value in {"Enabled": enabled, **values}.items():
        setattr(policy, key, value)
    saved.release()
    before = routine.home_actor_policy(Config(CONFIG_NAME, "DailyRoutine"), actor)
    previous = {"version": 1, "task": actor, "serial": SERIAL,
                "in_flight": {"action": "uncertain_spend"}}
    rig.seed(actor, previous)
    expected = {"ok": True, "completed": False, "reason": "observed"}
    native_module = importlib.import_module("module." + actor)

    def operation(device, *, progress, checkpoint, config=None, settings=None):
        assert device.serial == SERIAL
        assert progress == previous
        assert rig.events == ["lock", "load"]
        if actor == "home_food":
            assert isinstance(config, native_module.FoodConfig)
            assert config.automatic_refill is True
            assert config.target_satiety == 600
            assert config.food_reserve_per_item == 2
            assert config.max_units == config.max_stack == 3
            assert config.allowed_items == ("bread",)
            assert config.max_actions == 1
        elif actor == "home_production":
            assert settings == {"queues": [{"building": "cooking", "recipe": native_module.BISCUIT,
                                            "quantity": 1}],
                                "material_reserve": 2, "max_material": 3, "max_output": 1,
                                "product_target": values["TargetStock"]}
            assert type(settings["product_target"]) is int
        else:
            assert settings == {"queues": [{"seed": "wheat", "quantity": 3}],
                                "material_reserve": 2, "max_per_period": 4, "period_id": "2026-12-01"}
        state = {**progress, "in_flight": None}
        assert checkpoint(state) is None
        assert rig.states()[actor] == state
        return expected

    native = create_autospec(getattr(native_module, "run_" + actor), side_effect=operation)
    monkeypatch.setattr(native_module, "run_" + actor, native)
    result = rig.dispatch(actor.replace("_", "-"))

    assert routine.home_actor_policy(Config(CONFIG_NAME, "DailyRoutine"), actor) == before
    assert rig.databases == {apc.ROOT / "config" / (CONFIG_NAME + ".db"), rig.ledger.path}
    if enabled:
        assert result["report"] is expected
        native.assert_called_once()
        rig.factory.assert_called_once_with(SERIAL)
        assert rig.events == ["lock", "load", "save", "unlock"]
    else:
        assert result["report"]["status"] == "disabled"
        native.assert_not_called()
        rig.factory.assert_not_called()
        assert rig.states()[actor] == previous
        assert rig.events == ["lock", "unlock"]


@pytest.mark.parametrize("actor,group", [("home_food", "HomeFood"), ("home_production", "HomeProduction")])
def test_invalid_saved_policy_fails_before_device_access(rig, monkeypatch, actor, group):
    import msgspec

    from module.config import config

    monkeypatch.setattr(config, "Config", Mock(return_value=SimpleNamespace(
        **{group: SimpleNamespace(Enabled=1)})))
    with pytest.raises(msgspec.ValidationError):
        rig.dispatch(actor.replace("_", "-"))
    assert rig.events == ["lock", "unlock"]
    rig.factory.assert_not_called()


def test_legacy_home_still_dispatches_maintenance_and_trade(rig, monkeypatch):
    from module import home_tasks, recovery

    maintenance = Mock(return_value={"ok": True, "completed": False, "collected": ["building"]})
    orders = Mock(return_value={"ok": True, "completed": False, "submitted": 1})
    monkeypatch.setattr(home_tasks, "run_home_maintenance", maintenance)
    monkeypatch.setattr(home_tasks, "run_home_trade", orders)

    result = rig.dispatch("home")

    recovery.recover_to_world.assert_not_called()
    assert maintenance.call_args.args == orders.call_args.args == (rig.device,)
    assert maintenance.call_args.kwargs["progress"] is orders.call_args.kwargs["progress"] is None
    assert callable(maintenance.call_args.kwargs["checkpoint"])
    assert callable(orders.call_args.kwargs["checkpoint"])
    assert orders.call_args.kwargs["max_orders"] == 8
    assert result["report"] == {"maintenance": maintenance.return_value, "orders": orders.return_value}
    assert result["ok"] and not result["completed"]
    assert rig.events == ["lock", "load", "unlock"]


def legacy_policy(*, maintenance=True, trade=True, maximum=8):
    from module.config.config import Config

    config = Config(CONFIG_NAME, "DailyRoutine")
    config.RoutineSettings.HomeMaintenance = maintenance
    config.RoutineSettings.HomeTrade = trade
    config.RoutineSettings.MaxOrders = maximum
    config.release()


def test_legacy_home_persists_each_shared_actor_before_next_input(rig, monkeypatch):
    from module import home_tasks

    initial = {"version": 2, "serial": SERIAL, "in_flight": {"kind": "collect", "receipt_seen": False}}
    rig.seed("home_maintenance", initial)
    rig.seed("home_trade", {"version": 2, "serial": SERIAL, "in_flight": None, "old_orders": True})
    calls = []

    def maintenance(device, *, progress, checkpoint):
        calls.append("maintenance")
        assert progress == initial and device is rig.device
        seen = {**progress, "in_flight": {"kind": "collect", "receipt_seen": True}}
        checkpoint(seen)
        assert rig.states()["home_maintenance"] == seen
        checkpoint({**progress, "in_flight": None, "last_harvest": [16, 92, 92, 2, 3]})
        return {"ok": True, "completed": False}

    def trade(device, *, progress, checkpoint, max_orders):
        calls.append("orders")
        assert rig.states()["home_maintenance"]["in_flight"] is None
        assert progress["old_orders"] and max_orders == 3
        flight = {**progress, "in_flight": {"kind": "fulfill"}}
        checkpoint(flight)
        assert rig.states()["home_trade"] == flight
        flight["in_flight"]["kind"] = "mutated"
        assert rig.states()["home_trade"]["in_flight"]["kind"] == "fulfill"
        checkpoint({**progress, "in_flight": None})
        return {"ok": True, "completed": False}

    legacy_policy(maximum=3)
    monkeypatch.setattr(home_tasks, "run_home_maintenance", maintenance)
    monkeypatch.setattr(home_tasks, "run_home_trade", trade)
    result = rig.dispatch("home")
    assert result["ok"] and calls == ["maintenance", "orders"]
    assert rig.events == ["lock", "load", "save", "save", "save", "save", "unlock"]
    assert rig.states()["home_maintenance"]["last_harvest"] == [16, 92, 92, 2, 3]


@pytest.mark.parametrize("maintenance,trade,maximum", [(False, False, 8), (False, True, 0),
                                                       (True, False, 8), (False, True, 2), (True, True, 15)])
def test_legacy_home_honors_saved_enables_and_native_order_limit(rig, monkeypatch, maintenance, trade, maximum):
    from module import home_tasks

    legacy_policy(maintenance=maintenance, trade=trade, maximum=maximum)
    collect = Mock(return_value={"ok": True, "completed": False})
    orders = Mock(return_value={"ok": True, "completed": False})
    monkeypatch.setattr(home_tasks, "run_home_maintenance", collect)
    monkeypatch.setattr(home_tasks, "run_home_trade", orders)
    result = rig.dispatch("home")
    assert result["ok"] and not result["completed"]
    assert collect.call_count == int(maintenance)
    assert orders.call_count == int(trade and maximum > 0)
    if orders.called:
        assert orders.call_args.kwargs["max_orders"] == min(8, maximum)
    assert rig.factory.call_count == int(maintenance or trade and maximum > 0)


@pytest.mark.parametrize("report", [{"ok": False, "reason": "harvest_reward_unverified"},
                                   {"ok": True, "human_takeover": True},
                                   {"ok": True, "uncertain": {"kind": "collect"}}])
def test_legacy_home_stops_before_trade_when_maintenance_blocks(rig, monkeypatch, report):
    from module import home_tasks

    monkeypatch.setattr(home_tasks, "run_home_maintenance", Mock(return_value=report))
    orders = Mock(side_effect=AssertionError("must not leave an uncertain receipt"))
    monkeypatch.setattr(home_tasks, "run_home_trade", orders)
    result = rig.dispatch("home")
    assert not result["ok"] and result["report"]["maintenance"] == report
    orders.assert_not_called()


def test_legacy_home_success_without_durable_intent_clear_cannot_run_trade(rig, monkeypatch):
    from module import home_tasks

    initial = {"in_flight": {"kind": "collect", "receipt_seen": False}}
    rig.seed("home_maintenance", initial)
    monkeypatch.setattr(home_tasks, "run_home_maintenance", Mock(return_value={"ok": True}))
    orders = Mock(side_effect=AssertionError("pending owner must finish first"))
    monkeypatch.setattr(home_tasks, "run_home_trade", orders)
    result = rig.dispatch("home")
    assert not result["ok"] and result["report"]["maintenance"]["reason"] == "actor_reconciliation_required"
    assert rig.states()["home_maintenance"] == initial
    orders.assert_not_called()


def test_legacy_home_pending_trade_reconciles_before_maintenance_navigation(rig, monkeypatch):
    from module import home_tasks

    pending = {"in_flight": {"kind": "fulfill"}}
    rig.seed("home_trade", pending)
    calls = []

    def trade(device, *, progress, checkpoint, max_orders):
        assert progress == pending
        calls.append("trade")
        checkpoint({"in_flight": None})
        return {"ok": True}

    def maintenance(device, **kwargs):
        assert calls == ["trade"] and rig.states()["home_trade"]["in_flight"] is None
        calls.append("maintenance")
        return {"ok": True}

    monkeypatch.setattr(home_tasks, "run_home_trade", trade)
    monkeypatch.setattr(home_tasks, "run_home_maintenance", maintenance)
    assert rig.dispatch("home")["ok"] and calls == ["trade", "maintenance"]


@pytest.mark.parametrize("actor,state", [("home_farm", {"in_flight": {"kind": "deposit"}}),
                                         ("home_food", {"in_flight": {"kind": "feed"}}),
                                         ("home_production", {"in_flight": None, "jobs": [{"status": "ready"}]}),
                                         ("home_maintenance", {"in_flight": {"kind": "collect"}}),
                                         ("home_trade", {"in_flight": {"kind": "fulfill"}})])
def test_legacy_home_never_navigates_over_disabled_or_foreign_pending_actor(rig, actor, state):
    legacy_policy(maintenance=False, trade=False)
    rig.seed(actor, state)
    result = rig.dispatch("home")
    assert not result["ok"] and rig.states()[actor] == state
    rig.factory.assert_not_called()


def test_legacy_home_multiple_pending_owners_fail_closed(rig):
    for actor in ("home_maintenance", "home_trade"):
        rig.seed(actor, {"in_flight": {"kind": "unknown"}})
    result = rig.dispatch("home")
    assert not result["ok"]
    assert result["report"]["maintenance"]["reason"] == "multiple_pending_home_actors"
    rig.factory.assert_not_called()


def test_legacy_home_interruption_resumes_shared_checkpoint(rig, monkeypatch):
    from module import home_tasks

    pending = {"in_flight": {"kind": "collect", "receipt_seen": False}}

    def interrupted(device, *, progress, checkpoint):
        checkpoint(pending)
        raise KeyboardInterrupt

    monkeypatch.setattr(home_tasks, "run_home_maintenance", interrupted)
    with pytest.raises(KeyboardInterrupt):
        rig.dispatch("home")
    assert rig.states()["home_maintenance"] == pending
    resumed = Mock(return_value={"ok": False, "reason": "harvest_reward_unverified"})
    monkeypatch.setattr(home_tasks, "run_home_maintenance", resumed)
    assert not rig.dispatch("home")["ok"]
    assert resumed.call_args.kwargs["progress"] == pending


def test_legacy_home_failed_checkpoint_prevents_receipt_dismissal(rig, monkeypatch):
    from module import home_tasks, main

    def maintenance(device, *, progress, checkpoint):
        checkpoint({"in_flight": {"kind": "collect", "receipt_seen": True}})
        pytest.fail("must not authorize dismissal after failed persistence")

    monkeypatch.setattr(home_tasks, "run_home_maintenance", maintenance)
    monkeypatch.setattr(main.RoutineLedger, "save_actor_state", Mock(side_effect=OSError("disk full")))
    with pytest.raises(OSError, match="disk full"):
        rig.dispatch("home")
    assert rig.states() == {}


def test_legacy_home_shared_lock_prevents_any_actor_or_device(rig):
    from alasio.base.exception import RequestHumanTakeover

    with rig.ledger.path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(RequestHumanTakeover, match="routine_worker_busy"):
            rig.dispatch("home")
    rig.factory.assert_not_called()


@pytest.mark.parametrize("command", COMMANDS)
def test_main_keeps_device_lock_for_home_commands(rig, monkeypatch, command):
    records = apc.ROOT / "runs"
    records.mkdir()
    execute = Mock(side_effect=AssertionError("must not dispatch while device is locked"))
    monkeypatch.setattr(apc, "execute", execute)
    monkeypatch.setattr(sys, "argv", ["apc.py", "--serial", SERIAL, command])
    with (records / (SERIAL.replace(":", "-") + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(SystemExit, match="Another APC worker"):
            apc.main()
    execute.assert_not_called()
    rig.factory.assert_not_called()


@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize("ok,completed", [(True, True), (True, False), (False, False)])
def test_main_records_actor_receipt_and_exit_status(rig, monkeypatch, capsys, command, ok, completed):
    report = {"task": command.replace("-", "_"), "ok": ok, "completed": completed,
              "reason": "observed" if ok else "unconfirmed", "evidence": {"states": []}}
    monkeypatch.setattr(apc, "execute", Mock(return_value={
        "serial": SERIAL, "report": report, "ok": ok, "completed": completed}))
    monkeypatch.setattr(sys, "argv", ["apc.py", "--serial", SERIAL, command])

    assert apc.main() == (0 if ok else 1)

    records = list((apc.ROOT / "runs").glob("*.json"))
    assert len(records) == 1
    stored = json.loads(records[0].read_text())
    assert stored["command"] == command
    assert stored["report"] == report
    assert stored["ok"] is ok and stored["completed"] is completed
    assert json.loads(capsys.readouterr().out.splitlines()[0]) == stored
