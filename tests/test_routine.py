"""Offline native-receipt orchestration and scheduler contract regressions."""

import copy
import json
import sys
from datetime import UTC, datetime, timedelta
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest

from module import routine
from module.main import validate_routine_report


class OfflineDevice:
    serial = "offline"

    def game_running(self):
        return True

    def screenshot(self):
        pytest.fail("Orchestration tests must not access a real device")

    def tap(self, *args):
        pytest.fail("Orchestration tests must not send device inputs")


def row(title="login", current=1, total=1, status="claimed", **kwargs):
    return {"key": title, "title": title, "current": current, "total": total,
            "remaining": total - current, "status": status, "verified": True,
            "points": 20, "evidence": {"observed": True}, **kwargs}


def activity(points=100, rows=None, **kwargs):
    rows = rows or [row()]
    return {"ok": points == 100, "done": points == 100, "read_ok": True,
            "reason": "activity_complete" if points == 100 else "pending_requirements",
            "final_page": "world", "coverage": {"complete": True},
            "points": {"current": points, "total": 100, "verified": True},
            "tasks": rows, "pending": [r for r in rows if r["status"] != "claimed"],
            "rewards": [{"threshold": n, "verified": True,
                         "state": "claimed" if n <= points else "locked"}
                        for n in (20, 40, 60, 80, 100)], **kwargs}


def receipt(**kwargs):
    return {"ok": True, "completed": True, "verified": True, "reason": "observed",
            "final_page": "world", "evidence": {"states": [], "actions": []}, **kwargs}


def pass_receipt(**kwargs):
    return receipt(completed=False, exhausted=True, claim_requested=True,
                   tasks={"daily": {}, "weekly": {}, "season": {}},
                   rewards={"claim_verified": True}, **kwargs)


def home_receipt(now, **kwargs):
    return receipt(completed=False, collected=["building"],
                   after={"page": "home_hub", "food": [25, 100]},
                   progress={"version": 1, "serial": "offline", "in_flight": None,
                             "collect_after": (now + timedelta(minutes=30)).isoformat()},
                   deferred=[{"task": "production", "reason": "production_panel_unverified"}],
                   **kwargs)


def orders_receipt(now, **kwargs):
    return receipt(completed=False, coverage=["bottom", "top"], deferred=[], locked=[],
                   pending=[{"status": "insufficient", "verified": True, "owned": 10, "required": 20}],
                   after={"page": "home_orders", "coins": 31290, "count": [1, 15], "issues": []},
                   next_run=(now + timedelta(minutes=30)).isoformat(), **kwargs)


@pytest.fixture
def rig(monkeypatch):
    now = datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0)
    monkeypatch.setattr(routine, "_now", lambda: now)
    monkeypatch.setattr(routine, "_monthly_hook", lambda: None)
    config = SimpleNamespace(task="DailyRoutine", RoutineSettings=SimpleNamespace(),
                             routine_state={}, routine_progress={},
                             routine_checkpoint=Mock(), routine_save_state=Mock())
    mocks = {}
    defaults = {"recover_to_world": receipt(), "run_activity": activity(),
                "run_mail_rewards": receipt(), "run_daily_sign_in": receipt(),
                "run_home_maintenance": home_receipt(now), "run_home_trade": orders_receipt(now),
                "run_battle_pass": pass_receipt(), "record_metrics": None}
    for name, result in defaults.items():
        mock = Mock(side_effect=lambda *a, _result=result, **kw: copy.deepcopy(_result))
        monkeypatch.setattr(routine, name, mock)
        mocks[name] = mock
    monkeypatch.setattr(routine.combat, "run_combat", Mock(side_effect=AssertionError("unexpected combat")))
    monkeypatch.setattr(routine.combat, "resume_combat", Mock(side_effect=AssertionError("unexpected resume")),
                        raising=False)
    monkeypatch.setattr(routine.combat, "reconcile_combat_spend", Mock(side_effect=AssertionError("unexpected readback")),
                        raising=False)
    monkeypatch.setattr(routine.combat, "navigate_from_world", Mock(side_effect=AssertionError("unexpected navigation")))
    return SimpleNamespace(config=config, device=OfflineDevice(), mocks=mocks, now=now)


def execute(rig, kind="daily"):
    rig.config.task = "WeeklyRoutine" if kind == "weekly" else "DailyRoutine"
    result = routine.Routine(rig.config, rig.device).run()
    assert validate_routine_report(result) is result
    json.dumps(result, allow_nan=False)
    return result


def results(report):
    return {r["task"]: r for r in report["results"]}


@pytest.mark.parametrize("kind", ["daily", "weekly"])
def test_native_pass_sweep_in_both_routines_without_completing_shared_tasks(rig, kind):
    report = execute(rig, kind)
    assert report["ok"] and report["completed"]
    assert f"{kind}_activity" in report["required"]
    assert "battle_pass_collect" in report["required"]
    rig.mocks["run_battle_pass"].assert_called_once_with(rig.device)
    assert len(rig.mocks["run_activity"].call_args_list) == 2
    assert all(c.kwargs == {"claim": True, "goal_only": True} for c in rig.mocks["run_activity"].call_args_list)
    actual = results(report)
    assert not actual["battle_pass"]["completed"]
    assert actual["battle_pass_collect"]["completed"]
    assert actual["battle_pass_collect"]["evidence"]["actor"] == actual["battle_pass"]["evidence"]
    assert all(c.args[0]["task"] != "battle_pass" for c in rig.config.routine_checkpoint.call_args_list)


def test_default_daily_collects_and_submits_with_separate_native_partial_receipts(rig):
    report = execute(rig)
    actual = results(report)
    assert report["completed"]
    assert not actual["home_maintenance"]["completed"] and not actual["home_trade"]["completed"]
    assert actual["home_collection"]["completed"] and actual["home_orders"]["completed"]
    assert actual["home_orders"]["evidence"]["actor"]["pending"][0]["status"] == "insufficient"
    assert rig.mocks["run_home_trade"].call_args.kwargs["max_orders"] == 8
    assert {"mail_rewards", "sign_in", "home_collection", "home_orders"} <= set(report["required"])


@pytest.mark.parametrize("points", [0, 40, 60, 99])
def test_all_actors_ok_never_substitutes_for_real_activity100(rig, points):
    rig.mocks["run_activity"].side_effect = lambda *a, **k: activity(points, [row("login 5 days", 1, 5, "go")])
    report = execute(rig, "weekly")
    assert report["ok"] and not report["completed"] and report["retryable"]
    assert not results(report)["weekly_activity"]["completed"]
    assert all(c.args[0]["task"] != "weekly_activity" for c in rig.config.routine_checkpoint.call_args_list)
    assert datetime.fromisoformat(report["next_run"]) == routine._window("daily")[1]


@pytest.mark.parametrize("status", ["go", "in_progress", "pending", "claimable", "unknown"])
def test_pending_statuses_are_not_lost(rig, status):
    rig.mocks["run_activity"].side_effect = lambda *a, **k: activity(60, [row("login days", 1, 5, status)])
    report = execute(rig, "weekly")
    assert report["pending"][0]["status"] == status


def test_missing_reward_badge_preserves_progress_without_extra_combat_or_false_claim(rig):
    observed = activity(rows=[row("crisis", 2, 3, "go")], read_ok=False, done=False,
                        reason="pending_requirements")
    observed["rewards"][-1].update(state="unknown", verified=False)
    rig.mocks["run_activity"].side_effect = lambda *a, **k: copy.deepcopy(observed)
    report = execute(rig)
    assert report["ok"] and not report["completed"]
    assert results(report)["daily_activity"]["verified"]
    routine.combat.run_combat.assert_not_called()
    rig.mocks["run_battle_pass"].assert_called_once()


def test_stable_visible_progress_survives_native_pixel_jitter_without_full_completion(rig):
    visible = {"page": "daily", "phase": "read", "issues": [], "preview": None,
               "points": {"current": 100, "total": 100, "verified": True},
               "rows": [row("login"), row("stamina", 30, 200, "go")], "rewards": []}
    other = copy.deepcopy(visible)
    visible["rows"][0]["claim_xy"], other["rows"][0]["claim_xy"] = [1180, 186], [1180, 187]
    native = {"ok": False, "done": False, "read_ok": False, "reason": "unconfirmed_page",
              "final_page": "daily", "points": None, "tasks": [], "pending": [],
              "states": [visible, other], "actions": [], "coverage": {"complete": False}}
    rig.mocks["run_activity"].side_effect = lambda *a, **k: copy.deepcopy(native)
    report = execute(rig)
    assert report["ok"] and not report["completed"]
    assert report["final_points"]["current"] == 100
    assert report["activity_after"]["native_receipt"] == native
    assert not results(report)["daily_activity"]["verified"]
    assert any(c.args[2] == {"daily_points": 100} for c in rig.mocks["record_metrics"].call_args_list)
    rig.mocks["run_home_maintenance"].assert_called_once()
    rig.mocks["run_battle_pass"].assert_called_once()
    routine.combat.run_combat.assert_not_called()


@pytest.mark.parametrize("change", ["points", "row", "unverified", "claim_error", "page", "phase"])
def test_partial_activity_dispatch_rejects_inconsistent_or_failed_observations(change):
    frame = {"page": "weekly", "phase": "read", "issues": [], "preview": None,
             "points": {"current": 60, "total": 100, "verified": True},
             "rows": [row("orders", 1, 5, "go")]}
    native = {"reason": "unconfirmed_page", "final_page": "weekly", "states": [frame, copy.deepcopy(frame)]}
    last = native["states"][-1]
    if change == "points":
        last["points"]["current"] = 80
    elif change == "row":
        last["rows"][0]["current"] = 2
    elif change == "unverified":
        last["rows"][0]["verified"] = False
    elif change == "claim_error":
        native["reason"] = "claim_unverified"
    elif change == "page":
        last["page"] = "unknown"
    else:
        last["phase"] = "verify_claim"
    assert routine._visible_activity(native, "weekly") is None


def test_activity_claim_reordering_keeps_verified_points_gain_without_inventing_claim_receipt(rig):
    before = {"points": {"current": 40, "total": 100, "verified": True}}
    after = {"page": "weekly", "phase": "verify_claim", "issues": [], "preview": None,
             "points": {"current": 60, "total": 100, "verified": True},
             "rows": [row("home orders", 1, 5, "go")], "rewards": []}
    native = {"ok": False, "done": False, "read_ok": False, "reason": "claim_unverified",
              "final_page": "weekly", "points": before["points"], "tasks": [], "pending": [],
              "coverage": {"complete": False}, "states": [before, after, copy.deepcopy(after)],
              "actions": [{"name": "claim_row", "outcome": "sent", "source_state_index": 0}]}
    rig.mocks["run_activity"].side_effect = lambda *a, **k: copy.deepcopy(native)
    report = execute(rig, "weekly")
    assert report["ok"] and not report["completed"]
    assert report["final_points"]["current"] == 60
    assert report["activity_after"]["native_receipt"] == native
    assert not results(report)["weekly_activity"]["completed"]
    rig.mocks["run_home_trade"].assert_called_once()
    rig.mocks["run_battle_pass"].assert_called_once()


def test_incomplete_cached_results_are_never_reused(rig):
    rig.config.routine_progress = {name: {"task": name, "completed": True, "verified": False,
                                         "evidence": {"ok": True}}
                                  for name in ("sign_in", "home_orders", "battle_pass", "daily_activity")}
    rig.mocks["run_daily_sign_in"].side_effect = lambda *a, **k: receipt(
        completed=False, reason="deferred_until_reset", next_reset_at=routine._window("daily")[1].isoformat())
    report = execute(rig)
    assert report["ok"] and not report["completed"]
    rig.mocks["run_daily_sign_in"].assert_called_once()
    assert not results(report)["sign_in"]["completed"]
    assert all(c.args[0]["task"] != "sign_in" for c in rig.config.routine_checkpoint.call_args_list)


def test_verified_signin_availability_does_not_claim_future_days(rig):
    native = receipt(completed=False, reason="deferred_until_reset", claimed_this_run=False,
                     after={"page": "sign_in", "layout_verified": True, "claimed_prefix": 5,
                            "ready_day": None, "eligible_claim_detected": False,
                            "days": [{"state": state} for state in ["claimed"]*5 + ["future"]*2]})
    rig.mocks["run_daily_sign_in"].side_effect = lambda *a, **k: copy.deepcopy(native)
    report = execute(rig)
    signin = results(report)["sign_in"]
    assert signin["completed"] and signin["verified"]
    assert signin["evidence"]["scope"] == "available_signin_rewards"
    assert not signin["evidence"]["actor"]["claimed_this_run"]
    assert not signin["evidence"]["actor"]["completed"]


def test_activity_goal_receipt_requires_two_independent_confirmations():
    report = activity()
    report.update(tasks=[], goal_verified=True, coverage={"complete": False, "scope": "activity_goal"},
                  states=[{**activity(), "phase": phase} for phase in ("read", "confirm_goal")])
    assert routine._activity_done(report)
    report["states"].pop()
    assert not routine._activity_done(report)


@pytest.mark.parametrize("field,value", [("coverage", ["top"]), ("deferred", [{"reason": "order_limit"}]),
                                        ("pending", [{"status": "ready", "verified": True}]),
                                        ("pending", [{"status": "insufficient", "verified": False}])])
def test_partial_or_unreadable_orders_cannot_complete_daily_scope(rig, field, value):
    native = orders_receipt(rig.now)
    native[field] = value
    rig.mocks["run_home_trade"].side_effect = lambda *a, **k: copy.deepcopy(native)
    report = execute(rig)
    assert not report["completed"] and not results(report)["home_orders"]["completed"]
    assert datetime.fromisoformat(report["next_run"]) == rig.now + timedelta(minutes=30)


def test_home_after_observation_alone_does_not_prove_collection(rig):
    native = home_receipt(rig.now)
    native.update(collected=[], progress={"in_flight": None, "collect_after": None})
    rig.mocks["run_home_maintenance"].side_effect = lambda *a, **k: copy.deepcopy(native)
    report = execute(rig)
    assert not results(report)["home_collection"]["completed"]


@pytest.mark.parametrize("limit,expected", [(0, None), (1, 1), (8, 8), (15, 8)])
def test_home_actor_limits_respected(rig, limit, expected):
    rig.config.RoutineSettings.MaxOrders = limit
    report = execute(rig)
    if expected is None:
        rig.mocks["run_home_trade"].assert_not_called()
        assert "home_orders" not in report["required"]
    else:
        assert rig.mocks["run_home_trade"].call_args.kwargs["max_orders"] == expected


def test_disabled_options_do_not_dispatch_or_claim_completion(rig):
    rig.config.RoutineSettings = SimpleNamespace(MailRewards=False, SignIn=False,
                                                 HomeMaintenance=False, HomeTrade=False)
    report = execute(rig)
    assert set(report["required"]) == {"daily_activity", "battle_pass_collect"}
    for name in ("run_mail_rewards", "run_daily_sign_in", "run_home_maintenance", "run_home_trade"):
        rig.mocks[name].assert_not_called()


def test_home_inflight_reconciled_before_generic_recovery_and_state_is_isolated(rig):
    original = {"version": 1, "serial": "offline", "in_flight": {"kind": "collect", "receipt_seen": False}}
    trade = {"version": 1, "serial": "offline", "in_flight": None}
    rig.config.routine_state = {"home_maintenance": copy.deepcopy(original), "home_trade": trade}
    events = []

    def collect(device, progress, checkpoint):
        events.append("reconcile")
        assert progress == original
        progress["in_flight"] = None
        checkpoint(progress)
        return home_receipt(rig.now)

    rig.mocks["run_home_maintenance"].side_effect = collect
    rig.mocks["recover_to_world"].side_effect = lambda *a, **k: events.append("recovery") or receipt()
    report = execute(rig)
    assert report["completed"] and events[:2] == ["reconcile", "recovery"]
    assert rig.mocks["run_home_maintenance"].call_count == 1
    assert rig.config.routine_save_state.call_args.args[0] == "home_maintenance"
    assert rig.config.routine_state["home_maintenance"]["in_flight"] is None
    assert rig.mocks["run_home_trade"].call_args.kwargs["progress"] == trade
    assert original["in_flight"]["receipt_seen"] is False


def test_missing_state_store_stops_before_home_input(rig):
    del rig.config.routine_save_state
    report = execute(rig)
    assert not report["ok"] and report["reason"] == "actor_state_store_unavailable"
    rig.mocks["run_home_maintenance"].assert_not_called()


def test_known_shortage_keeps_weekly_goal_pending_until_resource_retry(rig):
    observed = activity(60, [row("home orders", 3, 5, "go")])
    rig.mocks["run_activity"].side_effect = lambda *a, **k: copy.deepcopy(observed)
    report = execute(rig, "weekly")
    assert report["ok"] and not report["completed"]
    assert datetime.fromisoformat(report["next_run"]) == rig.now + timedelta(minutes=30)
    rig.mocks["run_home_trade"].assert_called_once()


def test_completed_weekly_skips_unnecessary_upkeep_and_combat(rig):
    rig.mocks["run_activity"].side_effect = lambda *a, **k: activity(rows=[row("home orders", 1, 5, "go")])
    assert execute(rig, "weekly")["completed"]
    rig.mocks["run_home_trade"].assert_not_called()
    rig.mocks["run_home_maintenance"].assert_not_called()


def test_combat_uses_known_stage_budget_and_fresh_progress_without_claiming(rig, monkeypatch):
    initial = activity(60, [row("crisis", 2, 3, "go")])
    after = activity(80, [row("crisis", 3, 3, "claimable")])
    final = activity(100, [row("crisis", 3, 3)])
    observations = iter([initial, initial, initial, after, final])
    rig.mocks["run_activity"].side_effect = lambda *a, **k: copy.deepcopy(next(observations))
    navigation = routine.combat.navigate_from_world
    navigation.side_effect = lambda *a, **k: receipt(final_page="ready")
    monkeypatch.setattr(routine.combat, "combat_capabilities", lambda stage: {"supported": True})

    def fight(device, config, recheck_progress):
        assert (config.stage_id, config.max_fights, config.resource_cap) == (routine.STAGE, 1, 1)
        assert config.difficulty == 2
        before, fresh = recheck_progress(device), recheck_progress(device)
        assert before["current"] == 2 and fresh["current"] == 3
        assert before["period"] == fresh["period"] == routine._window("weekly")[0]
        assert fresh["evidence"]["activity"]["points"]["current"] == 80
        return receipt(before=before, after=fresh)

    routine.combat.run_combat.side_effect = fight
    report = execute(rig, "weekly")
    assert report["completed"] and navigation.call_count == 3
    assert [c.kwargs["claim"] for c in rig.mocks["run_activity"].call_args_list] == [True, True, False, False, True]


def test_actual_combat_missing_calibration_is_pending_without_navigation(rig, monkeypatch):
    monkeypatch.setattr(routine.combat, "run_combat", _NATIVE_COMBAT)
    monkeypatch.setattr(routine.combat, "combat_capabilities", lambda stage: {
        "supported": False, "reason": "capture_calibration_required", "missing": ["approach_verification"]})
    rig.mocks["run_activity"].side_effect = lambda *a, **k: activity(60, [row("crisis", 2, 3, "go")])
    report = execute(rig, "weekly")
    assert report["ok"] and not report["completed"]
    native = results(report)["crisis"]["evidence"]
    assert native["reason"] == "capture_calibration_required" and native["attempts"] == 0
    assert report["next_run"] == routine._window("daily")[1].isoformat()


# Capture the real actor before the fixture replaces its dispatch boundary.
_NATIVE_COMBAT = routine.combat.run_combat
_NATIVE_RESUME = routine.combat.resume_combat
_NATIVE_SPEND_READBACK = routine.combat.reconcile_combat_spend


@pytest.mark.parametrize("option,value", [("CrisisEnabled", False), ("NativeAutoBattle", False),
                                         ("CrisisMaxRuns", 0)])
def test_combat_resource_policy_disables_input(rig, option, value):
    setattr(rig.config.RoutineSettings, option, value)
    rig.mocks["run_activity"].side_effect = lambda *a, **k: activity(60, [row("crisis", 2, 3, "go")])
    assert not execute(rig, "weekly")["completed"]
    routine.combat.run_combat.assert_not_called()


def test_upkeep_progress_reread_prevents_unneeded_combat(rig):
    rig.mocks["run_activity"].side_effect = [activity(80, [row("crisis", 2, 3, "go")]), activity(), activity()]
    assert execute(rig)["completed"]
    routine.combat.run_combat.assert_not_called()


def test_metrics_observed_only_and_native_points_are_not_replaced_by_defaults(rig):
    report = execute(rig)
    values = [call.args[2] for call in rig.mocks["record_metrics"].call_args_list]
    assert report["completed"]
    assert {"daily_points": 100} in values and {"food": 25} in values and {"coins": 31290} in values
    assert all("gold_tickets" not in v and "battlepass_level" not in v for v in values)
    assert all(type(value) in (int, float) for item in values for value in item.values())


def test_metrics_include_zero_resources_and_pass_xp_but_omit_unverified_tickets(rig):
    controller = routine.Routine(rig.config, rig.device)
    native = receipt(evidence={"states": [
        {"resource": {"verified": False, "kind": "crisis_gold_ticket", "current": 8}},
        {"resource": {"verified": True, "kind": "crisis_gold_ticket", "current": 0}},
        {"page": "battle_pass_rewards", "level": 9, "xp": [0, 1000]}]})
    controller.metrics(native)
    assert rig.mocks["record_metrics"].call_args.args == (
        "offline", "daily", {"gold_tickets": 0, "battlepass_level": 9,
                              "battlepass_exp": 0, "battlepass_exp_total": 1000})


def test_telemetry_io_failure_does_not_repeat_verified_claims(rig):
    rig.mocks["record_metrics"].side_effect = OSError("read-only telemetry")
    report = execute(rig)
    assert report["completed"] and report["metrics_errors"]


def test_monthly_hook_is_optional_and_native_receipt_is_preserved(rig, monkeypatch):
    hook = Mock(return_value=receipt())
    monkeypatch.setattr(routine, "_monthly_hook", lambda: hook)
    report = execute(rig)
    assert report["completed"] and "monthly_card" in report["required"]
    hook.assert_called_once_with(rig.device)
    assert results(report)["monthly_card"]["evidence"] == hook.return_value


def test_missing_monthly_dependency_is_not_mistaken_for_absent_optional_hook(monkeypatch):
    def missing(name):
        raise ModuleNotFoundError("broken dependency", name="missing_dependency")
    monkeypatch.setattr(routine.importlib, "import_module", missing)
    with pytest.raises(ModuleNotFoundError):
        routine._monthly_hook()


def test_monthly_hook_export_contract(monkeypatch):
    module = ModuleType("module.monthly_card")
    module.run_monthly_card = Mock()
    monkeypatch.setitem(sys.modules, "module.monthly_card", module)
    assert routine._monthly_hook() is module.run_monthly_card


def test_recovery_failure_preserves_retryability_without_claims_or_permanent_latch(rig):
    rig.mocks["recover_to_world"].side_effect = lambda *a, **k: receipt(
        ok=False, verified=False, reason="combat_ongoing", final_page="combat_battle", retryable=True)
    report = execute(rig)
    assert not report["ok"] and not report["completed"] and report["retryable"]
    assert "uncertain" not in report
    rig.mocks["run_activity"].assert_not_called()
    rig.mocks["run_battle_pass"].assert_not_called()


def test_partial_battle_pass_progress_is_pending_not_discarded(rig):
    partial = pass_receipt(ok=False, verified=False, verified_claims=1,
                           reason="reward_claim_unverified")
    partial["exhausted"] = False
    rig.mocks["run_battle_pass"].side_effect = lambda *a, **k: copy.deepcopy(partial)
    report = execute(rig)
    assert report["ok"] and not report["completed"]
    assert results(report)["battle_pass"]["evidence"]["verified_claims"] == 1
    assert not results(report)["battle_pass_collect"]["completed"]
    assert results(report)["daily_activity"]["completed"]


def test_observed_empty_pass_tasks_unknown_badge_recovers_and_defers_without_false_completion(rig):
    observed = pass_receipt(ok=False, verified=False, reason="tasks_not_exhausted",
                            final_page="battle_pass_tasks", claim_attempts=0,
                            next_check_at=(rig.now + timedelta(minutes=5)).isoformat())
    observed["exhausted"] = False
    observed["tasks"] = {tab: {"before": None, "after": {
        "page": "battle_pass_tasks", "ledger_verified": True, "claim_button": "unknown",
        "cards": [{"status": "claimed", "progress": None},
                  {"status": "in_progress", "progress": [30, 100]}]}}
        for tab in ("daily", "weekly", "season")}
    rig.mocks["run_battle_pass"].side_effect = lambda *a, **k: copy.deepcopy(observed)
    report = execute(rig)
    assert report["ok"] and not report["completed"]
    assert results(report)["daily_activity"]["completed"]
    assert results(report)["battle_pass"]["evidence"] == observed
    assert not results(report)["battle_pass_collect"]["completed"]
    assert report["next_run"] == observed["next_check_at"]
    assert rig.mocks["recover_to_world"].call_count == 2
    assert report["recoveries"][-1]["after"] == "battle_pass"


@pytest.mark.parametrize("change", ["attempted", "claimable", "unreadable", "missing_tab"])
def test_pass_pending_normalization_never_masks_unknown_claims(change):
    native = {"reason": "tasks_not_exhausted", "final_page": "battle_pass_tasks", "claim_attempts": 0,
              "tasks": {tab: {"after": {"ledger_verified": True,
                                       "cards": [{"status": "in_progress", "progress": [1, 5]}]}}
                        for tab in ("daily", "weekly", "season")}}
    if change == "attempted":
        native["claim_attempts"] = 1
    elif change == "missing_tab":
        del native["tasks"]["season"]
    elif change == "unreadable":
        native["tasks"]["daily"]["after"]["ledger_verified"] = False
    else:
        native["tasks"]["daily"]["after"]["cards"][0]["status"] = "claimable"
    assert not routine._pass_observed_pending(native)


def test_malformed_activity_stops_without_completion_or_further_dispatch(rig):
    rig.mocks["run_activity"].side_effect = lambda *a, **k: activity(
        read_ok=False, coverage={"complete": False}, reason="list_unreadable")
    report = execute(rig)
    assert not report["ok"] and not report["completed"]
    rig.config.routine_checkpoint.assert_not_called()
    rig.mocks["run_home_trade"].assert_not_called()


def test_real_home_receipt_reconciliation_precedes_recovery(rig, monkeypatch):
    from module import home_tasks

    hub = {"page": "home_hub", "reason": "matched", "close_visible": True,
           "food": [25, 100], "baskets": {"building": "entry_visible"}}
    harvest = {"page": "home_harvest", "reason": "matched", "close_visible": True,
               "reward_verified": True, "sections": [{"category": "production", "status": "harvested"}]}
    world = {"page": "world", "reason": "matched"}
    frames = iter([harvest, harvest, hub, hub, world, world])
    taps = []
    rig.device = SimpleNamespace(serial="offline", screenshot=lambda: copy.deepcopy(next(frames)),
                                 tap=lambda *xy: taps.append(xy))
    monkeypatch.setattr(home_tasks, "detect_home", lambda frame: frame)
    rig.config.routine_state = {"home_maintenance": {
        "version": 1, "serial": "offline", "collect_after": None,
        "in_flight": {"kind": "collect", "key": "building", "receipt_seen": False}}}
    rig.mocks["run_home_maintenance"].side_effect = lambda device, **kwargs: home_tasks.run_home_maintenance(
        device, sleep=lambda _: None, now=lambda: rig.now, **kwargs)

    def recovery(device):
        assert taps == [home_tasks.HARVEST_CLOSE, home_tasks.CLOSE]
        assert rig.config.routine_state["home_maintenance"]["in_flight"] is None
        return receipt()

    rig.mocks["recover_to_world"].side_effect = recovery
    report = execute(rig)
    assert report["completed"]
    assert not results(report)["home_maintenance"]["completed"]
    assert results(report)["home_collection"]["completed"]
    saved = [call.args[1] for call in rig.config.routine_save_state.call_args_list]
    assert saved[0]["in_flight"]["receipt_seen"] is True
    assert saved[-1]["in_flight"] is None


@pytest.mark.parametrize("kind", ["daily", "weekly"])
def test_real_scheduler_consumes_native_routine_and_schedules_pending(rig, monkeypatch, tmp_path, kind):
    from alasio.backend.worker.bridge import BackendBridge
    from alasio.base.background import BackgroundManager
    from alasio.base.scheduler.task_record import TaskRecord
    from alasio.config.table.config import AlasioConfigTable
    from alasio.config.table.key import AlasioKeyTable
    from alasio.ext import env
    from alasio.ext.path import PathStr

    from module import main

    monkeypatch.setattr(env, "PROJECT_ROOT", PathStr.new(str(tmp_path)))
    monkeypatch.setenv("APC_SERIAL", "127.0.0.1:15562")
    monkeypatch.setattr(main, "getnow", lambda: rig.now)
    for cls in (AlasioConfigTable, AlasioKeyTable):
        monkeypatch.setattr(cls, "_singleton_instances", {})
    for cls in (BackgroundManager, TaskRecord):
        monkeypatch.setattr(cls, "_singleton_instance", None)
    BackendBridge().scheduler_stopping.clear()
    scheduler = main.Scheduler("routine_native_replay")
    monkeypatch.setattr(scheduler, "create_device", lambda: rig.device)
    rig.mocks["run_activity"].side_effect = lambda *a, **k: activity(60, [row("login 5 days", 1, 5, "go")])
    task = "WeeklyRoutine" if kind == "weekly" else "DailyRoutine"
    scheduler.ledger.save_actor_state("127.0.0.1:15562", "_reset_restart", {
        "period": routine._window("daily")[0], "ready_for_startup": True, "startup_complete": True})
    pending = scheduler.run_once(task)
    assert pending["status"] == "pending" and not pending["completed"]
    assert datetime.fromisoformat(pending["next_run"]) == routine._window("daily")[1]
    record = scheduler.ledger.get("127.0.0.1:15562", task, pending["period"])
    assert record["failures"] == 0
    assert "battle_pass" not in record["progress"]
    assert task.replace("Routine", "").lower() + "_activity" not in record["progress"]
    assert record["progress"]["battle_pass_collect"]["evidence"]["actor"]["completed"] is False


def test_unreturned_actor_cannot_checkpoint_or_continue(rig):
    rig.mocks["run_mail_rewards"].side_effect = lambda *a, **k: receipt(final_page="mail")
    report = execute(rig)
    assert not report["ok"] and report["retryable"]
    assert report["reason"] == "actor_not_returned_to_world"
    assert not results(report)["mail_rewards"]["completed"]
    rig.mocks["run_daily_sign_in"].assert_not_called()
    rig.config.routine_checkpoint.assert_not_called()


def test_explicit_uncertainty_never_checkpoints_completion(rig):
    uncertain = {"action": "unexpected_payment", "effect": "financial", "evidence": {"sent": True}}
    rig.mocks["run_mail_rewards"].side_effect = lambda *a, **k: receipt(uncertain=uncertain)
    report = execute(rig)
    assert report["uncertain"] == uncertain and not report["completed"]
    rig.config.routine_checkpoint.assert_not_called()


@pytest.mark.parametrize("change", [{"ok": False}, {"verified": False}, {"final_page": "world"}])
def test_native_crisis_navigation_requires_verified_selected_stage(rig, change):
    native = {**receipt(final_page="ready"), **change}
    routine.combat.navigate_from_world.side_effect = lambda *a, **k: native
    controller = routine.Routine(rig.config, rig.device)
    config = routine.combat.CombatConfig(routine.STAGE, "crisis", 1, 1, difficulty=2)
    with pytest.raises(routine._Stop) as caught:
        controller.enter_crisis(config)
    assert caught.value.receipt == native
    assert controller.dispatches == [{"task": "crisis_navigation", "phase": "run", "evidence": native}]
    rig.config.routine_checkpoint.assert_not_called()


@pytest.mark.parametrize("status", ["claimed", "claimable", "go", "in_progress"])
def test_verified_weekly_crisis_three_of_three_never_navigates_or_fights(rig, status):
    observed = activity(60, [row("\u5b8c\u62103\u6b21\u5371\u673a\u8ba8\u4f10", 3, 3, status),
                             row("login 5 days", 1, 5, "in_progress")])
    rig.mocks["run_activity"].side_effect = lambda *a, **k: copy.deepcopy(observed)
    report = execute(rig, "weekly")
    assert report["ok"] and not report["completed"]
    routine.combat.run_combat.assert_not_called()
    routine.combat.navigate_from_world.assert_not_called()
    assert all(d["task"] != "crisis" for d in report["dispatches"])
    rig.mocks["run_battle_pass"].assert_called_once()


def test_fresh_three_of_three_overrides_earlier_incomplete_crisis_snapshot(rig):
    before = activity(40, [row("crisis", 2, 3, "go")])
    after = activity(60, [row("crisis", 3, 3), row("login 5 days", 1, 5, "in_progress")])
    rig.mocks["run_activity"].side_effect = [before, after, after]
    report = execute(rig, "weekly")
    assert report["ok"] and not report["completed"]
    routine.combat.run_combat.assert_not_called()
    routine.combat.navigate_from_world.assert_not_called()
    activity_calls = [d for d in report["dispatches"] if d["task"] == "weekly_activity"]
    assert [d["phase"] for d in activity_calls] == ["before", "before_combat", "after"]
    assert [d["evidence"]["points"]["current"] for d in activity_calls] == [40, 60, 60]


def test_dispatch_receipts_are_appended_in_order_and_are_independent_copies(rig):
    shared = receipt()
    rig.mocks["run_mail_rewards"].side_effect = lambda *a, **k: shared
    report = execute(rig)
    assert [d["task"] for d in report["dispatches"]] == [
        "recovery", "daily_activity", "mail_rewards", "sign_in", "home_maintenance",
        "home_trade", "battle_pass", "daily_activity"]
    assert len({r["task"] for r in report["results"]}) == len(report["results"])
    shared["completed"] = False
    mail = next(d for d in report["dispatches"] if d["task"] == "mail_rewards")
    assert mail["evidence"]["completed"]


def test_actor_exception_retains_all_prior_dispatches_and_verified_results(rig):
    rig.mocks["run_home_trade"].side_effect = TimeoutError("private transport detail")
    report = execute(rig)
    assert not report["ok"] and not report["completed"] and report["retryable"]
    assert report["action"] == "home_trade"
    assert report["dispatches"][-1]["task"] == "home_trade"
    assert report["dispatches"][-1]["evidence"]["error_type"] == "TimeoutError"
    assert results(report)["home_collection"]["completed"]
    assert not results(report)["home_trade"]["completed"]
    assert "private transport detail" not in json.dumps(report)
    rig.mocks["run_battle_pass"].assert_not_called()


def test_activity_failure_is_retained_after_successful_upkeep_and_pass(rig):
    broken = activity(read_ok=False, done=False, reason="points_unreadable")
    broken["points"] = None
    rig.mocks["run_activity"].side_effect = [activity(), broken]
    report = execute(rig)
    assert not report["ok"] and not report["completed"]
    assert report["dispatches"][-1] == {"task": "daily_activity", "phase": "after", "evidence": broken}
    assert results(report)["battle_pass_collect"]["completed"]
    assert results(report)["home_collection"]["completed"]
    assert results(report)["daily_activity"]["evidence"] == broken
    assert not results(report)["daily_activity"]["completed"]


def test_scheduler_cancellation_escapes_dispatch_without_failure_conversion(rig):
    rig.mocks["run_mail_rewards"].side_effect = routine.SchedulerStop
    with pytest.raises(routine.SchedulerStop):
        execute(rig)


def test_startup_monthly_receipt_is_included_without_dispatching_it_again(rig, monkeypatch):
    native = receipt(handled=True)
    rig.config.routine_startup_results = [{"task": "monthly_card", "completed": True,
                                          "verified": True, "evidence": native}]
    hook = Mock(side_effect=AssertionError("startup monthly claim must not be repeated"))
    monkeypatch.setattr(routine, "_monthly_hook", lambda: hook)
    report = execute(rig)
    assert report["completed"]
    assert report["dispatches"][0] == {"task": "monthly_card", "phase": "startup", "evidence": native}
    assert results(report)["monthly_card"]["evidence"] == native
    hook.assert_not_called()


def test_monthly_absence_is_not_reward_completion_or_an_unfulfillable_requirement(rig, monkeypatch):
    hook = Mock(return_value=receipt(handled=False, completed=False, verified=False, reason="not_monthly_popup"))
    monkeypatch.setattr(routine, "_monthly_hook", lambda: hook)
    report = execute(rig)
    assert report["completed"]
    assert "monthly_card" not in report["required"]
    assert not results(report)["monthly_card"]["completed"]
    assert any(d["task"] == "monthly_card" for d in report["dispatches"])
    assert all(c.args[0]["task"] != "monthly_card" for c in rig.config.routine_checkpoint.call_args_list)


def test_monthly_current_handler_export_is_supported(monkeypatch):
    module = ModuleType("module.monthly_card")
    module.handle_monthly_card = Mock()
    monkeypatch.setitem(sys.modules, "module.monthly_card", module)
    assert routine._monthly_hook() is module.handle_monthly_card


def test_monthly_and_pass_options_are_respected(rig, monkeypatch):
    rig.config.RoutineSettings.MonthlyCard = False
    rig.config.RoutineSettings.BattlePass = False
    hook = Mock(side_effect=AssertionError("disabled monthly hook"))
    monkeypatch.setattr(routine, "_monthly_hook", hook)
    report = execute(rig)
    assert report["completed"]
    assert "battle_pass_collect" not in report["required"] and "monthly_card" not in report["required"]
    rig.mocks["run_battle_pass"].assert_not_called()
    hook.assert_not_called()


@pytest.mark.parametrize("limit,remaining", [(1, 4), (3, 4), (5, 4), (5, 1)])
def test_native_combat_config_respects_budget_and_observed_remaining_runs(rig, monkeypatch, limit, remaining):
    rig.config.RoutineSettings.CrisisMaxRuns = limit
    rig.config.task = "WeeklyRoutine"
    monkeypatch.setattr(routine.combat, "combat_capabilities", lambda stage: {"supported": True})
    routine.combat.navigate_from_world.side_effect = lambda *a, **k: receipt(final_page="ready")
    native = receipt(completed=False, verified=False, reason="fight_limit", final_page="ready")
    routine.combat.run_combat.side_effect = lambda *a, **k: copy.deepcopy(native)
    controller = routine.Routine(rig.config, rig.device)
    controller.crisis(activity(60, [row("crisis", 1, remaining + 1, "go")]))
    call = routine.combat.run_combat.call_args
    config = call.args[1]
    assert config.stage_id == routine.STAGE and config.difficulty == 2
    assert config.max_fights == min(limit, remaining)
    assert config.resource_cap == limit and config.reserve == 0 and config.multiplier == 1
    assert config.navigate is False and callable(call.kwargs["recheck_progress"])
    assert controller.dispatches[-2]["evidence"] == native
    assert not results(controller.report())["crisis"]["completed"]
    rig.config.routine_checkpoint.assert_not_called()


def test_observed_ticket_exhaustion_defers_without_failure_or_completion(rig, monkeypatch):
    observed = activity(60, [row("crisis", 2, 3, "go")])
    rig.mocks["run_activity"].side_effect = lambda *a, **k: copy.deepcopy(observed)
    monkeypatch.setattr(routine.combat, "combat_capabilities", lambda stage: {"supported": True})
    routine.combat.navigate_from_world.side_effect = lambda *a, **k: receipt(final_page="ready")
    native = receipt(completed=False, verified=False, reason="resource_exhausted", final_page="ready",
                     attempts=0, resource_reserved=0,
                     evidence={"states": [{"page": "ready", "resource": {
                         "kind": "crisis_gold_ticket", "current": 0, "verified": True}}], "actions": []})
    routine.combat.run_combat.side_effect = lambda *a, **k: copy.deepcopy(native)
    report = execute(rig, "weekly")
    assert report["ok"] and not report["completed"] and "uncertain" not in report
    assert report["next_run"] == routine._window("daily")[1].isoformat()
    assert results(report)["crisis"]["evidence"] == native
    assert any(c.args[2] == {"gold_tickets": 0} for c in rig.mocks["record_metrics"].call_args_list)
    rig.mocks["run_battle_pass"].assert_called_once()
    assert all(c.args[0]["task"] != "crisis" for c in rig.config.routine_checkpoint.call_args_list)


def test_unregistered_material_requirement_is_not_substituted_with_crisis(rig):
    observed = activity(80, [row("\u6d88\u8017200\u70b9\u539f\u521d\u4e4b\u6d41", 30, 200, "go")])
    rig.mocks["run_activity"].side_effect = lambda *a, **k: copy.deepcopy(observed)
    report = execute(rig)
    assert report["ok"] and not report["completed"]
    assert report["pending"] == observed["pending"]
    routine.combat.navigate_from_world.assert_not_called()
    routine.combat.run_combat.assert_not_called()
    assert report["final_points"]["current"] == 80


def test_unrecognized_reward_popup_stops_further_dispatch_without_false_completion(rig):
    native = activity(60, [row("crisis", 3, 3)], ok=False, done=False, read_ok=False,
                      reason="reward_claim_unverified", final_page="unknown",
                      coverage={"top": True, "bottom": True, "complete": False},
                      actions=[{"name": "inspect_reward", "outcome": "sent", "args": [778, 640]}],
                      states=[{"page": "unknown", "phase": "verify_reward"}] * 2)
    rig.mocks["run_activity"].side_effect = lambda *a, **k: copy.deepcopy(native)
    report = execute(rig, "weekly")
    assert not report["ok"] and not report["completed"]
    assert report["reason"] == "reward_claim_unverified" and "uncertain" not in report
    assert report["dispatches"][-1]["evidence"] == native
    assert results(report)["weekly_activity"]["evidence"] == native
    rig.mocks["recover_to_world"].assert_called_once()
    for name in ("run_mail_rewards", "run_daily_sign_in", "run_home_maintenance",
                 "run_home_trade", "run_battle_pass"):
        rig.mocks[name].assert_not_called()
    routine.combat.run_combat.assert_not_called()
    rig.config.routine_checkpoint.assert_not_called()


def native_fight(stage, cost=1, **changes):
    return receipt(stage_id=stage, final_page="ready", attempts=1, victories=1,
                   resource_reserved=cost, resource_spent_verified=cost,
                   evidence={"states": [{"page": "victory", "verified": True}] * 2,
                             "actions": [{"name": "exit_result", "outcome": "exit_verified"}]}, **changes)


@pytest.fixture
def stages(rig, monkeypatch):
    registry = {}

    def add(stage="ore_ii", *, name="NativeAutoOreII", cost=1, supported=True,
            mode="material", multipliers=None, **settings):
        registry[stage] = {"config_group": name, "difficulty": "II", "supported_difficulties": ["II"],
                           "supported_multipliers": multipliers or [1], "resource": "stamina", "cost": cost,
                           "mode": mode, "supported": supported, "reason": "calibrated" if supported else
                           "capture_calibration_required", "default_schedule": "daily",
                           "schedule_choices": ["daily", "weekly"], "default_enabled": False}
        group = SimpleNamespace(**{"Enabled": True, "Schedule": "daily", "Priority": 100,
                                   "Difficulty": "II", "MaxRuns": 1, "ResourceCap": cost,
                                   "Reserve": 0, "Multiplier": 1, **settings})
        setattr(rig.config, name, group)
        return "native_auto:" + name

    monkeypatch.setattr(routine.combat, "stage_registry", lambda: copy.deepcopy(registry))
    routine.combat.run_combat.side_effect = lambda device, config: native_fight(
        config.stage_id, registry[config.stage_id]["cost"] * config.multiplier)
    return SimpleNamespace(add=add, registry=registry)


def test_native_plan_filters_schedule_and_runs_in_priority_order(rig, stages):
    late = stages.add("late", name="NativeAutoLate", Priority=20)
    early = stages.add("early", name="NativeAutoEarly", Priority=10)
    weekly = stages.add("weekly", name="NativeAutoWeekly", Schedule="weekly", Priority=0)
    disabled = stages.add("disabled", name="NativeAutoDisabled", Enabled=False)
    report = execute(rig)
    assert report["completed"]
    assert [call.args[1].stage_id for call in routine.combat.run_combat.call_args_list] == ["early", "late"]
    assert early in report["required"] and late in report["required"]
    assert weekly not in report["required"] and disabled not in report["required"]
    for call in routine.combat.run_combat.call_args_list:
        config = call.args[1]
        assert config.navigate and config.progress_key is None and config.max_runs == config.max_fights == 1
    assert [d["task"] for d in report["dispatches"]].index(late) < [d["task"] for d in report["dispatches"]].index(
        "battle_pass")


def test_native_plan_is_explicit_work_even_when_activity_already100(rig, stages):
    task = stages.add(MaxRuns=3, ResourceCap=3)
    report = execute(rig)
    assert report["completed"] and routine.combat.run_combat.call_count == 3
    state = rig.config.routine_state[task]
    assert state["runs_verified"] == state["attempts_reserved"] == state["resource_reserved"] == 3
    assert results(report)[task]["completed"]
    stages_saved = [call.args[0] for call in rig.config.routine_checkpoint.call_args_list if call.args[0]["task"] == task]
    assert stages_saved and all(r["evidence"]["state"]["runs_verified"] == 3 for r in stages_saved)
    routine.combat.run_combat.reset_mock()
    again = execute(rig)
    assert again["completed"]
    routine.combat.run_combat.assert_not_called()
    assert len(again["dispatches"]) < len(report["dispatches"])


def test_native_intent_is_durable_before_each_dispatch(rig, stages):
    task = stages.add(cost=20, Reserve=60, MaxRuns=2, ResourceCap=80, Multiplier=2, multipliers=[1, 2])
    checks = []

    def fight(device, config):
        state = rig.config.routine_state[task]
        checks.append(copy.deepcopy(state))
        assert state["in_flight"]["cost"] == 40
        assert rig.config.routine_save_state.call_args.args == (task, state)
        assert config.resource_cap == 40 and config.reserve == 60 and config.multiplier == 2
        return native_fight("ore_ii", 40)

    routine.combat.run_combat.side_effect = fight
    assert execute(rig)["completed"]
    assert [state["resource_reserved"] for state in checks] == [40, 80]
    assert [state["runs_verified"] for state in checks] == [0, 1]


def test_native_resource_budget_does_not_restart_on_retry_or_new_ledger_reader(rig, stages, monkeypatch, tmp_path):
    from alasio.ext import env
    from alasio.ext.path import PathStr

    from module.main import RoutineLedger

    monkeypatch.setattr(env, "PROJECT_ROOT", PathStr.new(str(tmp_path)))
    ledger = RoutineLedger("native_budget_replay")
    rig.config.routine_save_state = lambda actor, state: ledger.save_actor_state("offline", actor, state)
    task = stages.add(MaxRuns=3, ResourceCap=2)
    first = execute(rig)
    assert first["ok"] and not first["completed"]
    assert routine.combat.run_combat.call_count == 2
    assert first["next_run"] == routine._window("daily")[1].isoformat()
    assert results(first)[task]["evidence"]["state"]["runs_verified"] == 2
    rig.config.routine_state = RoutineLedger("native_budget_replay").actor_states("offline")
    routine.combat.run_combat.reset_mock()
    second = execute(rig)
    assert second["ok"] and not second["completed"]
    routine.combat.run_combat.assert_not_called()
    assert rig.config.routine_state[task]["resource_reserved"] == 2
    assert all(c.args[0]["task"] != task for c in rig.config.routine_checkpoint.call_args_list)


def test_native_timeout_keeps_reservation_and_verified_partial_progress(rig, stages):
    task = stages.add(MaxRuns=2, ResourceCap=2)
    routine.combat.run_combat.side_effect = [native_fight("ore_ii"), TimeoutError("lost reply")]
    first = execute(rig)
    assert not first["ok"] and first["retryable"]
    state = rig.config.routine_state[task]
    assert state["runs_verified"] == 1 and state["attempts_reserved"] == state["resource_reserved"] == 2
    assert state["in_flight"] is not None
    routine.combat.run_combat.reset_mock()
    second = execute(rig)
    assert second["ok"] and not second["completed"]
    routine.combat.run_combat.assert_not_called()
    assert rig.config.routine_state[task]["in_flight"] is None
    assert rig.config.routine_state[task]["interruptions"]
    assert results(second)[task]["evidence"]["state"]["runs_verified"] == 1


def test_native_cancellation_leaves_budget_reserved_without_victory(rig, stages):
    class Cancelled(BaseException):
        pass

    task = stages.add()
    routine.combat.run_combat.side_effect = Cancelled
    with pytest.raises(Cancelled):
        execute(rig)
    state = rig.config.routine_state[task]
    assert state["resource_reserved"] == state["attempts_reserved"] == 1 and state["runs_verified"] == 0
    routine.combat.run_combat.reset_mock()
    report = execute(rig)
    assert report["ok"] and not report["completed"]
    routine.combat.run_combat.assert_not_called()


def test_native_no_entry_shortage_refunds_intent_but_never_completes(rig, stages):
    task = stages.add()
    shortage = receipt(stage_id="ore_ii", completed=False, verified=False, final_page="ready",
                       reason="resource_exhausted", attempts=0, victories=0,
                       resource_reserved=0, resource_spent_verified=0)
    routine.combat.run_combat.side_effect = lambda *a, **k: copy.deepcopy(shortage)
    report = execute(rig)
    assert report["ok"] and not report["completed"]
    state = rig.config.routine_state[task]
    assert state["runs_verified"] == state["attempts_reserved"] == state["resource_reserved"] == 0
    assert not results(report)[task]["completed"]
    routine.combat.run_combat.side_effect = lambda *a, **k: native_fight("ore_ii")
    assert execute(rig)["completed"]


@pytest.mark.parametrize("missing", ["victories", "exit", "spend", "observed_victory"])
def test_native_only_observed_settled_victories_count(rig, stages, missing):
    task = stages.add()
    native = native_fight("ore_ii")
    if missing == "victories":
        native["victories"] = 0
    elif missing == "exit":
        native["evidence"]["actions"] = []
    elif missing == "spend":
        native["resource_spent_verified"] = 0
    else:
        native["evidence"]["states"] = [{"page": "victory", "verified": False}]
    routine.combat.run_combat.side_effect = lambda *a, **k: copy.deepcopy(native)
    report = execute(rig)
    assert report["ok"] and not report["completed"]
    assert rig.config.routine_state[task]["runs_verified"] == 0
    assert not results(report)[task]["completed"]
    assert all(c.args[0]["task"] != task for c in rig.config.routine_checkpoint.call_args_list)


@pytest.mark.parametrize("field,value", [("attempts", True), ("victories", 2),
                                         ("resource_reserved", 0), ("stage_id", "wrong_stage")])
def test_native_invalid_receipt_cannot_refund_reserved_budget(rig, stages, field, value):
    task = stages.add()
    native = native_fight("ore_ii")
    native[field] = value
    routine.combat.run_combat.side_effect = lambda *a, **k: native
    report = execute(rig)
    assert not report["ok"] and not report["completed"]
    assert report["reason"] == "native_auto_counters_unverified"
    assert rig.config.routine_state[task]["resource_reserved"] == 1


def test_native_period_reset_authorizes_new_budget_without_capture_dates(rig, stages, monkeypatch):
    task = stages.add()
    assert execute(rig)["completed"]
    old_period = rig.config.routine_state[task]["period"]
    next_day = routine._window("daily")[1] + timedelta(seconds=1)
    monkeypatch.setattr(routine, "_now", lambda: next_day)
    rig.now = next_day
    assert execute(rig)["completed"]
    assert routine.combat.run_combat.call_count == 2
    state = rig.config.routine_state[task]
    assert state["period"] != old_period and state["runs_verified"] == 1
    assert state["previous"]["period"] == old_period


def test_native_quota_increase_preserves_already_spent_budget(rig, stages):
    task = stages.add()
    assert execute(rig)["completed"]
    rig.config.NativeAutoOreII.MaxRuns = 2
    second = execute(rig)
    assert not second["completed"] and routine.combat.run_combat.call_count == 1
    rig.config.NativeAutoOreII.ResourceCap = 2
    assert execute(rig)["completed"]
    assert routine.combat.run_combat.call_count == 2
    assert rig.config.routine_state[task]["runs_verified"] == 2


def test_native_schedule_change_cannot_reset_same_period_budget(rig, stages):
    task = stages.add()
    assert execute(rig)["completed"]
    rig.config.NativeAutoOreII.Schedule = "weekly"
    report = execute(rig, "weekly")
    assert report["ok"] and not report["completed"]
    assert routine.combat.run_combat.call_count == 1
    assert results(report)[task]["evidence"]["reason"] == "native_auto_schedule_changed"


def test_native_cached_victory_requires_its_receipt_evidence(rig, stages):
    task = stages.add()
    assert execute(rig)["completed"]
    rig.config.routine_state[task]["receipts"] = []
    again = execute(rig)
    assert not again["ok"] and not again["completed"]
    assert again["reason"] == "invalid_native_auto_checkpoint"
    assert routine.combat.run_combat.call_count == 1


@pytest.mark.parametrize("option,value", [("Difficulty", "III"), ("Multiplier", 2), ("MaxRuns", True),
                                         ("ResourceCap", -1), ("Schedule", "monthly")])
def test_native_unregistered_settings_fail_before_device_input(rig, stages, option, value):
    stages.add(**{option: value})
    report = execute(rig)
    assert not report["ok"] and report["reason"] == "invalid_native_auto_config"
    rig.mocks["recover_to_world"].assert_not_called()
    routine.combat.run_combat.assert_not_called()


@pytest.mark.parametrize("change", [{"MaxRuns": 0}, {"ResourceCap": 0}, {"supported": False}, {"Enabled": False}])
def test_native_zero_disabled_or_unobserved_plans_do_not_spend(rig, stages, change):
    task = stages.add(**change)
    report = execute(rig)
    routine.combat.run_combat.assert_not_called()
    if change in ({"ResourceCap": 0}, {"supported": False}):
        assert not report["completed"] and not results(report)[task]["completed"]
    else:
        assert report["completed"] and task not in report["required"]


@pytest.mark.parametrize("schedule", ["daily", "weekly"])
def test_explicit_crisis_plan_suppresses_legacy_double_grind_across_schedules(rig, stages, schedule):
    task = stages.add(routine.STAGE, name="NativeAutoCrisisHerbsII", mode="crisis", Schedule=schedule)
    rig.mocks["run_activity"].side_effect = lambda *a, **k: activity(60, [row("crisis", 2, 3, "go")])
    report = execute(rig)
    assert report["ok"] and not report["completed"]
    calls = routine.combat.run_combat.call_args_list
    assert len(calls) == (1 if schedule == "daily" else 0)
    assert all(call.args[1].progress_key is None for call in calls)
    assert not any(d["task"] == "crisis" for d in report["dispatches"])
    if schedule == "daily":
        assert results(report)[task]["completed"]


def test_metrics_delegates_to_canonical_observed_extractor(rig, monkeypatch):
    native = {"report": {"nested": "observation"}}
    extract = Mock(return_value={"stamina": 37})
    monkeypatch.setattr(routine, "observed_values", extract)
    routine.Routine(rig.config, rig.device).metrics(native)
    extract.assert_called_once_with({"kind": "daily", **native})
    rig.mocks["record_metrics"].assert_called_once_with("offline", "daily", {"stamina": 37})


@pytest.mark.parametrize("stage_id,group_name,schedule,cost", [
    (routine.STAGE, "NativeAutoCrisisHerbsII", "weekly", 1),
    ("daily_silver_ii", "NativeAutoDailySilverII", "daily", 30),
])
def test_native_real_generated_group_reads_daily_backing_row(
        rig, monkeypatch, tmp_path, stage_id, group_name, schedule, cost):
    from alasio.config.table.config import AlasioConfigTable
    from alasio.config.table.key import AlasioKeyTable
    from alasio.ext import env
    from alasio.ext.path import PathStr

    from module.config.config import Config

    monkeypatch.setattr(env, "PROJECT_ROOT", PathStr.new(str(tmp_path)))
    for cls in (AlasioConfigTable, AlasioKeyTable):
        monkeypatch.setattr(cls, "_singleton_instances", {})
    daily = Config("native_group_binding", "DailyRoutine")
    group = getattr(daily, group_name)
    group.Enabled, group.Schedule, group.MaxRuns, group.ResourceCap = True, schedule, 3, 2 * cost
    target = Config("native_group_binding", "WeeklyRoutine" if schedule == "weekly" else "DailyRoutine")
    controller = routine.Routine(target, rig.device)
    controller.load_native_plan()
    assert len(controller.native_plan) == 1
    plan = controller.native_plan[0]
    assert plan["stage_id"] == stage_id
    assert plan["MaxRuns"] == 3 and plan["ResourceCap"] == 2 * cost and plan["Schedule"] == schedule
    assert plan["task"] in controller.required
    assert controller.planned_crisis is (stage_id == routine.STAGE)


def test_weekly_native_budget_does_not_reset_at_daily_boundary(rig, stages, monkeypatch):
    within_week = routine._window("weekly")[1] - timedelta(days=5)
    monkeypatch.setattr(routine, "_now", lambda: within_week)
    task = stages.add(Schedule="weekly", MaxRuns=2, ResourceCap=1)
    first = execute(rig, "weekly")
    reset = routine._window("weekly")[1].isoformat()
    assert not first["completed"] and first["next_run"] == reset
    daily_reset = routine._window("daily")[1] + timedelta(seconds=1)
    monkeypatch.setattr(routine, "_now", lambda: daily_reset)
    second = execute(rig, "weekly")
    assert not second["completed"] and second["next_run"] == reset
    assert routine.combat.run_combat.call_count == 1
    assert rig.config.routine_state[task]["runs_verified"] == 1


def test_native_multiplier_change_does_not_reinterpret_or_reset_previous_budget(rig, stages):
    task = stages.add(multipliers=[1, 2])
    assert execute(rig)["completed"]
    rig.config.NativeAutoOreII.Multiplier = 2
    rig.config.NativeAutoOreII.MaxRuns = 2
    rig.config.NativeAutoOreII.ResourceCap = 4
    report = execute(rig)
    assert report["ok"] and not report["completed"]
    assert routine.combat.run_combat.call_count == 1
    assert results(report)[task]["evidence"]["reason"] == "native_auto_plan_changed"
    assert rig.config.routine_state[task]["resource_reserved"] == 1


def test_native_global_disable_keeps_enabled_quota_pending(rig, stages):
    task = stages.add()
    rig.config.RoutineSettings.NativeAutoBattle = False
    report = execute(rig)
    assert report["ok"] and not report["completed"]
    assert results(report)[task]["evidence"]["reason"] == "native_auto_disabled"
    routine.combat.run_combat.assert_not_called()


def test_native_uncertain_receipt_cannot_checkpoint_a_victory(rig, stages):
    task = stages.add()
    uncertain = {"action": "unexpected_payment", "effect": "financial", "evidence": {"sent": True}}
    routine.combat.run_combat.side_effect = lambda *a, **k: native_fight("ore_ii", uncertain=uncertain)
    report = execute(rig)
    assert not report["completed"] and report["uncertain"] == uncertain
    assert rig.config.routine_state[task]["runs_verified"] == 0
    assert all(c.args[0]["task"] != task for c in rig.config.routine_checkpoint.call_args_list)


@pytest.mark.parametrize("cap", [29, 30])
def test_daily_silver_ii_contract_spends_only_one_authorized_30_stamina_run(rig, stages, cap):
    task = stages.add("daily_silver_ii", name="NativeAutoDailySilverII", mode="daily_resource",
                      cost=30, ResourceCap=cap)

    def silver(device, config):
        assert config.stage_id == "daily_silver_ii" and config.difficulty == "II"
        assert config.max_runs == 1 and config.resource_cap == 30
        assert config.navigate and config.progress_key is None and config.multiplier == 1
        native = native_fight("daily_silver_ii", 30)
        native["evidence"]["states"].append({"page": "ready", "resource": {
            "kind": "stamina", "current": 270, "cost": 30, "verified": True}})
        return native

    routine.combat.run_combat.side_effect = silver
    report = execute(rig)
    assert report["ok"] and report["completed"] is (cap == 30)
    if cap == 29:
        routine.combat.run_combat.assert_not_called()
        assert results(report)[task]["evidence"]["reason"] == "native_auto_budget_exhausted"
        return
    state = rig.config.routine_state[task]
    assert state["resource_reserved"] == state["resource_spent_verified"] == 30
    assert state["runs_verified"] == 1
    assert any(call.args[2] == {"stamina": 270} for call in rig.mocks["record_metrics"].call_args_list)
    assert execute(rig)["completed"] and routine.combat.run_combat.call_count == 1


def unsettled_native(stage="daily_silver_ii", cost=30):
    return receipt(task="combat", ok=False, completed=False, verified=False, stage_id=stage,
                   reason="native_auto_stalled", final_page="unknown", attempts=1, victories=0,
                   resource_reserved=cost, resource_spent_verified=0,
                   evidence={"states": [
                       {"page": "setup", "stage_id": stage, "verified": True,
                        "resource": {"kind": "stamina", "current": 133, "cost": cost, "verified": True}},
                       {"page": "battle", "stage_id": stage, "verified": True, "auto_status": "on"},
                       {"page": "battle", "stage_id": stage, "verified": True, "auto_status": "on"},
                       {"page": "unknown", "stage_id": stage, "verified": False}],
                       "actions": [{"name": "start", "outcome": "arena_verified", "source_state_index": 0,
                                    "xy": [1065, 671]}],
                       "automatic_mode": {"status": "on", "source_state_index": 2,
                                          "confirmed_frames": 2, "consecutive_frames": 2}})


def settled_resume(previous):
    report = copy.deepcopy(previous)
    report.update(ok=True, completed=True, verified=True, reason="resumed_victory_verified",
                  victories=1, resource_spent_verified=previous["resource_reserved"], final_page="ready")
    report["evidence"]["states"].extend([
        {"page": "victory", "stage_id": report["stage_id"], "verified": True},
        {"page": "victory", "stage_id": report["stage_id"], "verified": True},
        {"page": "ready", "stage_id": report["stage_id"], "verified": True,
         "resource": {"kind": "stamina", "current": 103, "verified": True}}])
    report["evidence"]["actions"].extend([
        {"name": "claim_reward", "outcome": "reward_receipt_verified"},
        {"name": "exit_result", "outcome": "exit_verified"}])
    return report


@pytest.fixture
def resume_case(rig, stages):
    task = stages.add("daily_silver_ii", name="NativeAutoDailySilverII", mode="daily_resource",
                      cost=30, MaxRuns=3, ResourceCap=90)
    controller = routine.Routine(rig.config, rig.device)
    controller.load_native_plan()
    state, _ = controller.native_state(controller.native_plan[0])
    previous = unsettled_native()
    state.update(attempts_reserved=3, resource_reserved=90, runs_verified=2, resource_spent_verified=60,
                 receipts=[native_fight("daily_silver_ii", 30), native_fight("daily_silver_ii", 30),
                           copy.deepcopy(previous)])
    rig.config.routine_state[task] = state
    routine.combat.resume_combat.side_effect = lambda device, config, saved: settled_resume(saved)
    return SimpleNamespace(task=task, state=state, previous=previous)


def test_native_resume_reconciles_third_attempt_before_recovery_without_reserving_more(rig, resume_case):
    events = []

    def resume(device, config, previous):
        events.append("resume")
        state = rig.config.routine_state[resume_case.task]
        assert state["attempts_reserved"] == 3 and state["resource_reserved"] == 90
        assert state["runs_verified"] == 2 and state["resource_spent_verified"] == 60
        assert state["in_flight"]["kind"] == "resume" and state["in_flight"]["receipt_index"] == 2
        assert rig.config.routine_save_state.call_args.args == (resume_case.task, state)
        assert config.stage_id == "daily_silver_ii" and config.difficulty == "II"
        assert config.max_runs == 1 and config.resource_cap == 30 and config.multiplier == 1
        assert config.progress_key is None and previous == resume_case.previous
        rig.mocks["recover_to_world"].assert_not_called()
        rig.mocks["run_mail_rewards"].assert_not_called()
        return settled_resume(previous)

    routine.combat.resume_combat.side_effect = resume
    rig.mocks["recover_to_world"].side_effect = lambda *a, **k: events.append("recovery") or receipt()
    report = execute(rig)
    assert report["completed"] and events[:2] == ["resume", "recovery"]
    state = rig.config.routine_state[resume_case.task]
    assert state["attempts_reserved"] == 3 and state["resource_reserved"] == 90
    assert state["runs_verified"] == 3 and state["resource_spent_verified"] == 90
    assert len(state["receipts"]) == 3 and state["in_flight"] is None
    assert state["receipts"][-1]["attempts"] == 1 and state["receipts"][-1]["resource_reserved"] == 30
    assert state["resume_audit"][0]["previous"] == resume_case.previous
    assert state["resume_audit"][0]["accepted"] is True
    assert report["dispatches"][0]["phase"] == "resume"
    assert results(report)[resume_case.task]["completed"]
    assert any(call.args[2] == {"stamina": 103} for call in rig.mocks["record_metrics"].call_args_list)
    routine.combat.run_combat.assert_not_called()
    routine.combat.navigate_from_world.assert_not_called()
    assert execute(rig)["completed"]
    routine.combat.resume_combat.assert_called_once()
    assert rig.config.routine_state[resume_case.task]["resource_spent_verified"] == 90


def test_native_resume_preserves_marker_through_exception_and_retries_same_attempt(rig, resume_case):
    routine.combat.resume_combat.side_effect = TimeoutError("lost settlement transport")
    first = execute(rig)
    state = copy.deepcopy(rig.config.routine_state[resume_case.task])
    assert not first["ok"] and first["retryable"]
    assert state["in_flight"]["kind"] == "resume"
    assert state["receipts"][-1] == resume_case.previous
    assert state["resource_reserved"] == 90 and state["resource_spent_verified"] == 60
    rig.mocks["recover_to_world"].assert_not_called()
    routine.combat.resume_combat.side_effect = lambda *a, **k: settled_resume(a[2])
    assert execute(rig)["completed"]
    calls = routine.combat.resume_combat.call_args_list
    assert calls[0].args[2] == calls[1].args[2] == resume_case.previous
    assert rig.config.routine_state[resume_case.task]["resource_spent_verified"] == 90
    routine.combat.run_combat.assert_not_called()


def test_native_resume_cancellation_keeps_marker_and_no_completion(rig, resume_case):
    class Cancelled(BaseException):
        pass

    routine.combat.resume_combat.side_effect = Cancelled
    with pytest.raises(Cancelled):
        execute(rig)
    state = rig.config.routine_state[resume_case.task]
    assert state["in_flight"]["kind"] == "resume" and state["runs_verified"] == 2
    assert state["resource_reserved"] == 90 and state["resource_spent_verified"] == 60
    rig.mocks["recover_to_world"].assert_not_called()
    rig.config.routine_checkpoint.assert_not_called()


def test_native_resume_pending_receipt_replaces_last_attempt_and_appends_audit(rig, resume_case):
    pending = copy.deepcopy(resume_case.previous)
    pending["evidence"]["states"].append({"page": "unknown", "stage_id": "daily_silver_ii", "verified": False})
    routine.combat.resume_combat.side_effect = lambda *a, **k: copy.deepcopy(pending)
    first = execute(rig)
    assert not first["ok"] and not first["completed"]
    state = rig.config.routine_state[resume_case.task]
    assert len(state["receipts"]) == 3 and state["receipts"][-1] == pending
    assert state["in_flight"]["kind"] == "resume" and len(state["resume_audit"]) == 1
    assert state["resource_spent_verified"] == 60 and state["resource_reserved"] == 90
    rig.mocks["recover_to_world"].assert_not_called()
    routine.combat.resume_combat.side_effect = lambda device, config, previous: settled_resume(previous)
    assert execute(rig)["completed"]
    assert routine.combat.resume_combat.call_args.args[2] == pending
    state = rig.config.routine_state[resume_case.task]
    assert len(state["resume_audit"]) == 2 and len(state["receipts"]) == 3
    assert state["resource_spent_verified"] == 90 and state["runs_verified"] == 3


@pytest.mark.parametrize("change", ["serial", "period", "schedule", "stage", "multiplier", "resource", "cost",
                                    "cap", "runs", "disabled", "global_disabled", "unsupported", "gap"])
def test_native_resume_rejects_identity_policy_and_budget_mismatches_before_input(rig, resume_case, stages, change):
    state = rig.config.routine_state[resume_case.task]
    if change == "serial":
        state["serial"] = "other"
    elif change == "period":
        state["period"] = (rig.now - timedelta(days=8)).date().isoformat()
    elif change == "schedule":
        state["schedule"] = "weekly"
    elif change == "stage":
        state["stage_id"] = "different_stage"
    elif change == "multiplier":
        state["multiplier"] = 2
    elif change == "resource":
        state["resource"] = "crisis_gold_ticket"
    elif change == "cost":
        state["unit_cost"] = 60
    elif change == "cap":
        rig.config.NativeAutoDailySilverII.ResourceCap = 60
    elif change == "runs":
        rig.config.NativeAutoDailySilverII.MaxRuns = 2
    elif change == "disabled":
        rig.config.NativeAutoDailySilverII.Enabled = False
    elif change == "global_disabled":
        rig.config.RoutineSettings.NativeAutoBattle = False
    elif change == "unsupported":
        stages.registry["daily_silver_ii"]["supported"] = False
    else:
        state["attempts_reserved"] += 1
        state["resource_reserved"] += 30
        rig.config.NativeAutoDailySilverII.MaxRuns = 4
        rig.config.NativeAutoDailySilverII.ResourceCap = 120
    report = execute(rig)
    assert not report["ok"] and not report["completed"]
    routine.combat.resume_combat.assert_not_called()
    routine.combat.run_combat.assert_not_called()
    rig.mocks["recover_to_world"].assert_not_called()
    rig.config.routine_checkpoint.assert_not_called()


@pytest.mark.parametrize("change", ["claim", "purchase", "revive", "bad_profile", "auto_collect", "no_auto",
                                    "unverified_start", "no_start", "auto_index", "wrong_resource",
                                    "receipt_serial", "receipt_stage", "uncertain"])
def test_native_resume_ineligible_receipts_never_authorize_input(rig, resume_case, change):
    native = rig.config.routine_state[resume_case.task]["receipts"][-1]
    if change == "claim":
        native["evidence"]["actions"].append({"name": "claim_reward", "outcome": "unconfirmed"})
    elif change in ("purchase", "revive", "auto_collect"):
        native["evidence"]["states"].append({"page": change, "verified": True})
    elif change == "bad_profile":
        native["reason"] = "stage_difficulty_mismatch"
    elif change == "no_auto":
        native["evidence"].pop("automatic_mode")
    elif change == "unverified_start":
        native["evidence"]["actions"][0]["outcome"] = "unconfirmed"
    elif change == "no_start":
        native["evidence"]["actions"] = []
    elif change == "auto_index":
        native["evidence"]["automatic_mode"]["source_state_index"] = 500
    elif change == "wrong_resource":
        native["evidence"]["states"][0]["resource"]["kind"] = "gold_tickets"
    elif change == "receipt_serial":
        native["serial"] = "wrong"
    elif change == "receipt_stage":
        native["stage_id"] = "wrong"
    else:
        native["uncertain"] = {"action": "purchase", "effect": "financial", "evidence": {"sent": True}}
    report = execute(rig)
    assert not report["ok"] and not report["completed"]
    routine.combat.resume_combat.assert_not_called()
    routine.combat.run_combat.assert_not_called()
    rig.mocks["recover_to_world"].assert_not_called()


@pytest.mark.parametrize("change", ["stage", "serial", "attempts", "refund", "new_start", "truncated",
                                    "regressed_victory", "purchase", "uncertain"])
def test_native_resume_rejects_non_cumulative_reply_without_budget_refund_or_credit(rig, resume_case, change):
    previous = rig.config.routine_state[resume_case.task]["receipts"][-1]
    if change == "regressed_victory":
        previous["victories"] = 1
    resumed = settled_resume(previous)
    if change == "stage":
        resumed["stage_id"] = "other"
    elif change == "serial":
        resumed["serial"] = "other"
    elif change == "attempts":
        resumed["attempts"] = 2
    elif change == "refund":
        resumed["resource_reserved"] = 0
    elif change in ("new_start", "purchase"):
        resumed["evidence"]["actions"].append({"name": "start" if change == "new_start" else change})
    elif change == "truncated":
        resumed["evidence"]["states"] = resumed["evidence"]["states"][1:]
    elif change == "regressed_victory":
        resumed["victories"] = 0
    else:
        resumed["uncertain"] = {"action": "purchase", "effect": "financial", "evidence": {"sent": True}}
    routine.combat.resume_combat.side_effect = lambda *a, **k: copy.deepcopy(resumed)
    report = execute(rig)
    assert not report["ok"] and report["reason"] == "native_auto_resume_unverified"
    state = rig.config.routine_state[resume_case.task]
    assert state["runs_verified"] == 2 and state["resource_spent_verified"] == 60
    assert state["resource_reserved"] == 90 and state["attempts_reserved"] == 3
    assert state["in_flight"]["kind"] == "resume"
    assert state["receipts"][-1] == previous and state["resume_audit"][-1]["accepted"] is False
    rig.mocks["recover_to_world"].assert_not_called()
    rig.config.routine_checkpoint.assert_not_called()
    again = execute(rig)
    assert again["reason"] == "native_auto_resume_audit_unresolved"
    routine.combat.resume_combat.assert_called_once()


def test_native_resume_interrupted_after_claim_is_not_blindly_retried(rig, resume_case):
    partial = copy.deepcopy(resume_case.previous)
    partial["reason"] = "screenshot_error"
    partial["evidence"]["actions"].append({"name": "claim_reward", "outcome": "claim_ui_advanced"})
    routine.combat.resume_combat.side_effect = lambda *a, **k: copy.deepcopy(partial)
    first = execute(rig)
    assert not first["completed"]
    state = rig.config.routine_state[resume_case.task]
    assert state["in_flight"]["kind"] == "resume" and state["receipts"][-1] == partial
    again = execute(rig)
    assert again["reason"] == "native_auto_resume_ineligible"
    routine.combat.resume_combat.assert_called_once()
    rig.mocks["recover_to_world"].assert_not_called()


def test_native_resume_multiple_candidates_stops_before_any_input(rig, resume_case):
    rig.config.routine_state["native_auto:Other"] = copy.deepcopy(resume_case.state)
    report = execute(rig)
    assert report["reason"] == "ambiguous_native_auto_resume"
    routine.combat.resume_combat.assert_not_called()
    rig.mocks["recover_to_world"].assert_not_called()


def test_native_resume_missing_incoming_api_is_retryable_and_preserves_receipt(rig, resume_case, monkeypatch):
    monkeypatch.delattr(routine.combat, "resume_combat")
    before = copy.deepcopy(rig.config.routine_state)
    report = execute(rig)
    assert report["reason"] == "native_auto_resume_unavailable" and report["retryable"]
    assert rig.config.routine_state == before
    rig.mocks["recover_to_world"].assert_not_called()


def test_native_resume_period_change_during_settlement_cannot_complete_new_period(rig, resume_case, monkeypatch):
    reset = routine._window("daily")[1]

    def resume(device, config, previous):
        monkeypatch.setattr(routine, "_now", lambda: reset + timedelta(seconds=1))
        return settled_resume(previous)

    routine.combat.resume_combat.side_effect = resume
    report = execute(rig)
    assert report["reason"] == "native_auto_period_changed" and not report["completed"]
    state = rig.config.routine_state[resume_case.task]
    assert state["period"] == resume_case.state["period"]
    assert state["resource_spent_verified"] == 90 and state["runs_verified"] == 3
    rig.config.routine_checkpoint.assert_not_called()
    rig.mocks["recover_to_world"].assert_not_called()


def test_native_resume_restart_uses_durable_replacement_once(rig, resume_case, monkeypatch, tmp_path):
    from alasio.ext import env
    from alasio.ext.path import PathStr

    from module.main import RoutineLedger

    monkeypatch.setattr(env, "PROJECT_ROOT", PathStr.new(str(tmp_path)))
    ledger = RoutineLedger("resume_native_replay")
    rig.config.routine_save_state = lambda actor, state: ledger.save_actor_state("offline", actor, state)
    routine.combat.resume_combat.side_effect = TimeoutError("lost reply")
    assert not execute(rig)["completed"]
    rig.config.routine_state = RoutineLedger("resume_native_replay").actor_states("offline")
    assert rig.config.routine_state[resume_case.task]["in_flight"]["kind"] == "resume"
    routine.combat.resume_combat.side_effect = lambda *a, **k: settled_resume(a[2])
    assert execute(rig)["completed"]
    rig.config.routine_state = RoutineLedger("resume_native_replay").actor_states("offline")
    assert execute(rig)["completed"]
    assert routine.combat.resume_combat.call_count == 2
    assert rig.config.routine_state[resume_case.task]["resource_spent_verified"] == 90


def test_main_signin_availability_scope_survives_native_resume(rig, resume_case):
    signin = receipt(completed=False, reason="deferred_until_reset", after={
        "page": "sign_in", "layout_verified": True, "claimed_prefix": 2, "ready_day": None,
        "eligible_claim_detected": False, "days": [{"state": "claimed"}] * 2 + [{"state": "future"}] * 5})
    rig.mocks["run_daily_sign_in"].side_effect = lambda *a, **k: copy.deepcopy(signin)
    report = execute(rig)
    assert report["completed"]
    result = results(report)["sign_in"]
    assert result["completed"] and result["evidence"] == {"scope": "available_signin_rewards", "actor": signin}


def test_real_resume_engine_claims_existing_win_without_entry_then_reconciles_ledger(rig, resume_case, monkeypatch):
    timer = [0.0]
    stage = "daily_silver_ii"
    victory = {"page": "victory", "stage_id": stage, "verified": True, "reason": "matched", "multiplier": 1,
               "resource": {"kind": "stamina", "current": 136, "cost": 30, "verified": True}}
    result = {"page": "result", "stage_id": stage, "verified": True, "reason": "matched"}
    ready = {"page": "ready", "stage_id": stage, "verified": True, "reason": "matched",
             "resource": {"kind": "stamina", "current": 106, "cost": 30, "verified": True}}
    frames = iter([victory] * 2 + [result] * 2 + [ready] * 4)
    device = SimpleNamespace(serial="offline", screenshot=Mock(side_effect=lambda: copy.deepcopy(next(frames))),
                             tap=Mock())
    rig.device = device
    monkeypatch.setattr(routine.combat, "read_combat", lambda image, *a, **k: copy.deepcopy(image))

    def sleep(seconds):
        timer[0] += seconds

    def resume(device, config, previous):
        return _NATIVE_RESUME(device, config, previous, sleep=sleep, monotonic=lambda: timer[0])

    routine.combat.resume_combat.side_effect = resume
    report = execute(rig)
    assert report["completed"], report
    assert [call.args for call in device.tap.call_args_list] == [(995, 535), (800, 668)]
    state = rig.config.routine_state[resume_case.task]
    assert state["resource_reserved"] == 90 and state["attempts_reserved"] == 3
    assert state["resource_spent_verified"] == 90 and state["runs_verified"] == 3
    native = state["receipts"][-1]
    assert native["reason"] == "resumed_attempt_verified" and native["attempts"] == 1
    assert native["resource_spent_verified"] == native["resource_reserved"] == 30
    assert native["evidence"]["resource_receipts"][-1]["before_claim"] == 136
    assert state["in_flight"] is None
    assert native["evidence"]["actions"][0] == resume_case.previous["evidence"]["actions"][0]
    routine.combat.navigate_from_world.assert_not_called()
    routine.combat.run_combat.assert_not_called()
    assert report["dispatches"][0]["phase"] == "resume" and report["dispatches"][1]["task"] == "recovery"


def claimed_unread_native():
    previous = unsettled_native()
    previous.update(reason="unconfirmed_page", victories=1)
    victory = {"page": "victory", "stage_id": "daily_silver_ii", "verified": True, "multiplier": 1,
               "resource": {"kind": "stamina", "current": 107, "cost": 30, "verified": True}}
    result = {"page": "result", "stage_id": "daily_silver_ii", "verified": True}
    previous["evidence"]["states"].extend([copy.deepcopy(victory), copy.deepcopy(victory),
                                          copy.deepcopy(result), copy.deepcopy(result),
                                          {"page": "unknown", "stage_id": "daily_silver_ii", "verified": False}])
    previous["evidence"]["actions"].extend([
        {"name": "claim_reward", "xy": [995, 535], "outcome": "reward_receipt_verified", "source_state_index": 5},
        {"name": "exit_result", "xy": [800, 668], "outcome": "unconfirmed", "source_state_index": 7}])
    return previous


def spend_readback_receipt(previous):
    report = copy.deepcopy(previous)
    report.update(ok=True, completed=True, verified=True, reason="spend_readback_verified",
                  resource_spent_verified=30, final_page="ready")
    ready = {"page": "ready", "stage_id": "daily_silver_ii", "verified": True, "reason": "matched",
             "resource": {"kind": "stamina", "current": 77, "cost": 30, "verified": True}}
    report["evidence"]["states"].extend([copy.deepcopy(ready), copy.deepcopy(ready)])
    report["evidence"]["actions"][-1]["outcome"] = "exit_verified"
    report["evidence"]["resource_receipts"] = [{"before_claim": 107, "after": 77, "cost": 30,
                                               "regenerated": 0, "allowance": 0}]
    return report


@pytest.fixture
def readback_case(rig, stages):
    task = stages.add("daily_silver_ii", name="NativeAutoDailySilverII", mode="daily_resource",
                      cost=30, MaxRuns=4, ResourceCap=120)
    controller = routine.Routine(rig.config, rig.device)
    controller.load_native_plan()
    state, _ = controller.native_state(controller.native_plan[0])
    previous = claimed_unread_native()
    state.update(attempts_reserved=4, resource_reserved=120, runs_verified=3, resource_spent_verified=90,
                 receipts=[native_fight("daily_silver_ii", 30) for _ in range(3)] + [copy.deepcopy(previous)])
    rig.config.routine_state[task] = state
    routine.combat.reconcile_combat_spend.side_effect = lambda device, config, saved: spend_readback_receipt(saved)
    return SimpleNamespace(task=task, state=state, previous=previous)


def test_spend_readback_precedes_recovery_and_never_uses_claim_resume(rig, readback_case):
    assert routine.Routine.native_spend_readback_eligible(readback_case.previous, readback_case.state)
    assert not routine.Routine.native_resume_eligible(readback_case.previous, readback_case.state)

    def readback(device, config, previous):
        saved = rig.config.routine_state[readback_case.task]
        assert saved["in_flight"]["kind"] == "spend_readback" and saved["in_flight"]["receipt_index"] == 3
        assert saved["attempts_reserved"] == 4 and saved["resource_reserved"] == 120
        assert saved["runs_verified"] == 3 and saved["resource_spent_verified"] == 90
        assert device.serial == rig.device.serial and not hasattr(device, "tap")
        assert not hasattr(device, "swipe") and not hasattr(device, "launch_game")
        assert config.stage_id == "daily_silver_ii" and config.resource_cap == 30
        assert config.max_runs == 1 and config.navigate is False and config.progress_key is None
        rig.mocks["recover_to_world"].assert_not_called()
        rig.mocks["run_mail_rewards"].assert_not_called()
        return spend_readback_receipt(previous)

    routine.combat.reconcile_combat_spend.side_effect = readback
    report = execute(rig)
    assert report["completed"]
    state = rig.config.routine_state[readback_case.task]
    assert state["resource_reserved"] == 120 and state["attempts_reserved"] == 4
    assert state["resource_spent_verified"] == 120 and state["runs_verified"] == 4
    assert state["in_flight"] is None and len(state["receipts"]) == 4
    assert state["resume_audit"][-1]["kind"] == "spend_readback"
    assert state["resume_audit"][-1]["previous"] == readback_case.previous
    assert report["dispatches"][0]["phase"] == "spend_readback"
    assert report["dispatches"][1]["task"] == "recovery"
    assert any(call.args[2] == {"stamina": 77} for call in rig.mocks["record_metrics"].call_args_list)
    routine.combat.resume_combat.assert_not_called()
    routine.combat.run_combat.assert_not_called()
    routine.combat.navigate_from_world.assert_not_called()
    assert execute(rig)["completed"]
    routine.combat.reconcile_combat_spend.assert_called_once()
    assert rig.config.routine_state[readback_case.task]["resource_spent_verified"] == 120


def test_main_can_apply_readback_only_without_dispatching_remaining_seven_run_plan(rig, readback_case):
    rig.config.NativeAutoDailySilverII.MaxRuns = 7
    rig.config.NativeAutoDailySilverII.ResourceCap = 210
    controller = routine.Routine(rig.config, rig.device)
    controller.load_native_plan()
    controller.resume_native_attempt()
    state = rig.config.routine_state[readback_case.task]
    assert state["runs_verified"] == 4 and state["resource_spent_verified"] == 120
    assert state["resource_reserved"] == 120 and state["attempts_reserved"] == 4
    assert not results(controller.report())[readback_case.task]["completed"]
    rig.mocks["recover_to_world"].assert_not_called()
    rig.mocks["run_activity"].assert_not_called()
    routine.combat.run_combat.assert_not_called()
    routine.combat.resume_combat.assert_not_called()
    assert rig.config.NativeAutoDailySilverII.MaxRuns == 7


@pytest.mark.parametrize("page", ["unknown", "ready", "setup", "world", "result"])
def test_spend_readback_can_find_pending_claim_on_already_returned_page(rig, readback_case, page):
    rig.config.routine_state[readback_case.task]["receipts"][-1]["final_page"] = page
    assert execute(rig)["completed"]
    routine.combat.reconcile_combat_spend.assert_called_once()
    routine.combat.resume_combat.assert_not_called()


def test_spend_readback_exception_preserves_pending_marker_and_does_not_repeat_claim(rig, readback_case):
    routine.combat.reconcile_combat_spend.side_effect = TimeoutError("resource OCR reply lost")
    report = execute(rig)
    assert not report["completed"] and report["retryable"]
    state = rig.config.routine_state[readback_case.task]
    assert state["in_flight"]["kind"] == "spend_readback" and state["resource_spent_verified"] == 90
    assert state["receipts"][-1] == readback_case.previous
    rig.mocks["recover_to_world"].assert_not_called()
    routine.combat.reconcile_combat_spend.side_effect = lambda *a, **k: spend_readback_receipt(a[2])
    assert execute(rig)["completed"]
    assert routine.combat.reconcile_combat_spend.call_count == 2
    routine.combat.resume_combat.assert_not_called()
    assert rig.config.routine_state[readback_case.task]["resource_reserved"] == 120


def test_spend_readback_mismatch_stays_pending_and_retries_readonly(rig, readback_case):
    mismatch = copy.deepcopy(readback_case.previous)
    mismatch.update(reason="resource_spend_unverified", final_page="ready")
    ready = {"page": "ready", "stage_id": "daily_silver_ii", "verified": True,
             "resource": {"kind": "stamina", "current": 107, "cost": 30, "verified": True}}
    mismatch["evidence"]["states"].extend([ready, copy.deepcopy(ready)])
    routine.combat.reconcile_combat_spend.side_effect = lambda *a, **k: copy.deepcopy(mismatch)
    report = execute(rig)
    assert not report["completed"]
    state = rig.config.routine_state[readback_case.task]
    assert state["runs_verified"] == 3 and state["resource_spent_verified"] == 90
    assert state["in_flight"]["kind"] == "spend_readback"
    assert state["receipts"][-1] == mismatch
    routine.combat.reconcile_combat_spend.side_effect = lambda *a, **k: spend_readback_receipt(a[2])
    assert execute(rig)["completed"]
    assert len(rig.config.routine_state[readback_case.task]["resume_audit"]) == 2
    routine.combat.resume_combat.assert_not_called()


@pytest.mark.parametrize("change", ["claim_unverified", "no_exit", "duplicate_exit", "result_unverified",
                                    "claim_index", "no_victory", "wrong_resource", "uncertain", "purchase",
                                    "start_unverified", "wrong_serial", "bad_profile"])
def test_spend_readback_strict_history_gate_blocks_input(rig, readback_case, change):
    native = rig.config.routine_state[readback_case.task]["receipts"][-1]
    if change == "claim_unverified":
        native["evidence"]["actions"][-2]["outcome"] = "claim_ui_advanced"
    elif change == "no_exit":
        native["evidence"]["actions"].pop()
    elif change == "duplicate_exit":
        native["evidence"]["actions"].append(copy.deepcopy(native["evidence"]["actions"][-1]))
    elif change == "result_unverified":
        native["evidence"]["states"][6]["verified"] = False
    elif change == "claim_index":
        native["evidence"]["actions"][-2]["source_state_index"] = -1
    elif change == "no_victory":
        native["victories"] = 0
    elif change == "wrong_resource":
        native["evidence"]["states"][5]["resource"]["kind"] = "gold_tickets"
    elif change == "uncertain":
        native["uncertain"] = {"action": "purchase", "effect": "financial", "evidence": {"sent": True}}
    elif change == "purchase":
        native["evidence"]["states"][-1]["page"] = "purchase"
    elif change == "start_unverified":
        native["evidence"]["actions"][0]["outcome"] = "unconfirmed"
    elif change == "wrong_serial":
        native["serial"] = "other"
    else:
        native["reason"] = "stage_difficulty_mismatch"
    report = execute(rig)
    assert not report["completed"] and report["reason"] == "native_auto_resume_ineligible"
    routine.combat.reconcile_combat_spend.assert_not_called()
    routine.combat.resume_combat.assert_not_called()
    rig.mocks["recover_to_world"].assert_not_called()


@pytest.mark.parametrize("change", ["serial", "period", "schedule", "stage", "cap", "multiplier"])
def test_spend_readback_reuses_same_identity_period_and_budget_guards(rig, readback_case, change):
    state = rig.config.routine_state[readback_case.task]
    if change == "serial":
        state["serial"] = "other"
    elif change == "period":
        state["period"] = (rig.now - timedelta(days=8)).date().isoformat()
    elif change == "schedule":
        state["schedule"] = "weekly"
    elif change == "stage":
        state["stage_id"] = "other"
    elif change == "cap":
        rig.config.NativeAutoDailySilverII.ResourceCap = 90
    else:
        state["multiplier"] = 2
    report = execute(rig)
    assert not report["ok"] and not report["completed"]
    routine.combat.reconcile_combat_spend.assert_not_called()
    routine.combat.resume_combat.assert_not_called()
    rig.mocks["recover_to_world"].assert_not_called()


@pytest.mark.parametrize("change", ["new_action", "changed_claim", "wrong_balance", "different_frames",
                                    "no_fresh_frames", "wrong_stage", "wrong_cost", "wrong_proof", "attempts", "refund"])
def test_spend_readback_rejects_non_readonly_or_unverified_cumulative_reply(rig, readback_case, change):
    native = spend_readback_receipt(readback_case.previous)
    if change == "new_action":
        native["evidence"]["actions"].append({"name": "claim_reward", "outcome": "reward_receipt_verified"})
    elif change == "changed_claim":
        native["evidence"]["actions"][-2]["xy"] = [1, 2]
    elif change == "wrong_balance":
        for frame in native["evidence"]["states"][-2:]:
            frame["resource"]["current"] = 107
    elif change == "different_frames":
        native["evidence"]["states"][-2]["resource"]["current"] = 78
    elif change == "no_fresh_frames":
        native["evidence"]["states"] = native["evidence"]["states"][:-2]
    elif change == "wrong_stage":
        native["evidence"]["states"][-1]["stage_id"] = "other"
    elif change == "wrong_cost":
        native["evidence"]["states"][-1]["resource"]["cost"] = 60
    elif change == "wrong_proof":
        native["evidence"]["resource_receipts"][0]["cost"] = 60
    elif change == "attempts":
        native["attempts"] = 2
    else:
        native["resource_reserved"] = 0
    routine.combat.reconcile_combat_spend.side_effect = lambda *a, **k: copy.deepcopy(native)
    report = execute(rig)
    assert not report["completed"] and report["reason"] == "native_auto_resume_unverified"
    state = rig.config.routine_state[readback_case.task]
    assert state["runs_verified"] == 3 and state["resource_spent_verified"] == 90
    assert state["resource_reserved"] == 120 and state["attempts_reserved"] == 4
    assert state["receipts"][-1] == readback_case.previous
    assert state["in_flight"]["kind"] == "spend_readback"
    assert state["resume_audit"][-1]["accepted"] is False
    routine.combat.resume_combat.assert_not_called()
    rig.mocks["recover_to_world"].assert_not_called()
    rig.config.routine_checkpoint.assert_not_called()


def test_spend_readback_device_rejects_attempted_input(rig, readback_case):
    def unsafe(device, config, previous):
        device.tap(995, 535)

    routine.combat.reconcile_combat_spend.side_effect = unsafe
    report = execute(rig)
    assert not report["completed"] and report["evidence"]["error_type"] == "AttributeError"
    assert rig.config.routine_state[readback_case.task]["in_flight"]["kind"] == "spend_readback"
    assert rig.config.routine_state[readback_case.task]["resource_spent_verified"] == 90
    routine.combat.resume_combat.assert_not_called()
    rig.mocks["recover_to_world"].assert_not_called()


def test_spend_readback_can_upgrade_recorded_claim_resume_but_never_downgrade(rig, resume_case):
    partial = copy.deepcopy(resume_case.previous)
    claimed = claimed_unread_native()
    partial.update(victories=1, reason="unconfirmed_page", evidence=claimed["evidence"])
    routine.combat.resume_combat.side_effect = lambda *a, **k: copy.deepcopy(partial)
    assert not execute(rig)["completed"]
    assert rig.config.routine_state[resume_case.task]["in_flight"]["kind"] == "resume"
    routine.combat.reconcile_combat_spend.side_effect = lambda *a, **k: spend_readback_receipt(a[2])
    assert execute(rig)["completed"]
    routine.combat.resume_combat.assert_called_once()
    routine.combat.reconcile_combat_spend.assert_called_once()
    assert [entry["kind"] for entry in rig.config.routine_state[resume_case.task]["resume_audit"]] == [
        "resume", "spend_readback"]


def test_spend_readback_missing_api_does_not_fall_back_to_claim_resume(rig, readback_case, monkeypatch):
    monkeypatch.delattr(routine.combat, "reconcile_combat_spend")
    before = copy.deepcopy(rig.config.routine_state)
    report = execute(rig)
    assert report["reason"] == "native_auto_spend_readback_unavailable" and report["retryable"]
    assert rig.config.routine_state == before
    routine.combat.resume_combat.assert_not_called()
    rig.mocks["recover_to_world"].assert_not_called()


def test_spend_readback_survives_ledger_restart_and_commits_delta_once(rig, readback_case, monkeypatch, tmp_path):
    from alasio.ext import env
    from alasio.ext.path import PathStr

    from module.main import RoutineLedger

    monkeypatch.setattr(env, "PROJECT_ROOT", PathStr.new(str(tmp_path)))
    ledger = RoutineLedger("spend_readback_replay")
    rig.config.routine_save_state = lambda actor, state: ledger.save_actor_state("offline", actor, state)
    routine.combat.reconcile_combat_spend.side_effect = TimeoutError("read interrupted")
    assert not execute(rig)["completed"]
    rig.config.routine_state = RoutineLedger("spend_readback_replay").actor_states("offline")
    assert rig.config.routine_state[readback_case.task]["in_flight"]["kind"] == "spend_readback"
    routine.combat.reconcile_combat_spend.side_effect = lambda *a, **k: spend_readback_receipt(a[2])
    assert execute(rig)["completed"]
    rig.config.routine_state = RoutineLedger("spend_readback_replay").actor_states("offline")
    assert execute(rig)["completed"]
    assert routine.combat.reconcile_combat_spend.call_count == 2
    state = rig.config.routine_state[readback_case.task]
    assert state["resource_reserved"] == state["resource_spent_verified"] == 120
    assert state["attempts_reserved"] == state["runs_verified"] == 4
    routine.combat.resume_combat.assert_not_called()


def test_spend_readback_cancellation_cannot_clear_marker_or_credit_win(rig, readback_case):
    class Cancelled(BaseException):
        pass

    routine.combat.reconcile_combat_spend.side_effect = Cancelled
    with pytest.raises(Cancelled):
        execute(rig)
    state = rig.config.routine_state[readback_case.task]
    assert state["in_flight"]["kind"] == "spend_readback"
    assert state["resource_reserved"] == 120 and state["resource_spent_verified"] == 90
    assert state["runs_verified"] == 3
    rig.mocks["recover_to_world"].assert_not_called()
    rig.config.routine_checkpoint.assert_not_called()


def test_spend_readback_cannot_credit_new_period_if_reset_occurs_during_read(rig, readback_case, monkeypatch):
    reset = routine._window("daily")[1]

    def readback(device, config, previous):
        monkeypatch.setattr(routine, "_now", lambda: reset + timedelta(seconds=1))
        return spend_readback_receipt(previous)

    routine.combat.reconcile_combat_spend.side_effect = readback
    report = execute(rig)
    assert not report["completed"] and report["reason"] == "native_auto_period_changed"
    state = rig.config.routine_state[readback_case.task]
    assert state["period"] == readback_case.state["period"]
    assert state["resource_spent_verified"] == 120 and state["runs_verified"] == 4
    rig.config.routine_checkpoint.assert_not_called()
    rig.mocks["recover_to_world"].assert_not_called()


def test_real_spend_readback_engine_updates_budget_using_only_two_screenshots(rig, readback_case, monkeypatch):
    timer = [0.0]
    ready = {"page": "ready", "stage_id": "daily_silver_ii", "verified": True, "reason": "matched",
             "resource": {"kind": "stamina", "current": 77, "cost": 30, "verified": True}}
    device = SimpleNamespace(serial="offline", screenshot=Mock(side_effect=lambda: copy.deepcopy(ready)), tap=Mock())
    rig.device = device
    monkeypatch.setattr(routine.combat, "read_combat", lambda image, *a, **k: copy.deepcopy(image))

    def sleep(seconds):
        timer[0] += seconds

    def readback(device, config, previous):
        assert not hasattr(device, "tap")
        return _NATIVE_SPEND_READBACK(device, config, previous, sleep=sleep, monotonic=lambda: timer[0])

    routine.combat.reconcile_combat_spend.side_effect = readback
    controller = routine.Routine(rig.config, rig.device)
    controller.load_native_plan()
    controller.resume_native_attempt()
    device.tap.assert_not_called()
    assert device.screenshot.call_count == 2
    rig.mocks["recover_to_world"].assert_not_called()
    routine.combat.resume_combat.assert_not_called()
    routine.combat.run_combat.assert_not_called()
    state = rig.config.routine_state[readback_case.task]
    assert state["runs_verified"] == state["attempts_reserved"] == 4
    assert state["resource_spent_verified"] == state["resource_reserved"] == 120
    assert len(state["receipts"]) == 4 and state["in_flight"] is None
    native = state["receipts"][-1]
    assert native["reason"] == "reconciled_spend_verified"
    assert native["evidence"]["spend_reconciliation"]["read_only"] is True
    assert native["evidence"]["actions"][-1]["outcome"] == "exit_verified"
    assert native["evidence"]["actions"][:-1] == readback_case.previous["evidence"]["actions"][:-1]
    controller.resume_native_attempt()
    routine.combat.reconcile_combat_spend.assert_called_once()
    assert rig.config.routine_state[readback_case.task]["resource_spent_verified"] == 120
