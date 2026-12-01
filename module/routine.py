"""Reset-aware routines. Native receipts are evidence, not dispatch booleans.

Optional monthly hook: run_monthly_card(device) or handle_monthly_card(device).
An absent popup never proves a received reward. Metrics use
record_metrics(serial, kind, values) with numeric observations, never defaults.
"""

import copy
import importlib
import inspect
import math
import re
import unicodedata
from datetime import UTC, datetime, timedelta

from alasio.base.scheduler.scheduler import SchedulerStop
from alasio.base.scheduler.task_entry import alasio_task

from module import combat
from module.activity import run_activity
from module.battle_pass import run_battle_pass
from module.home_tasks import run_home_maintenance, run_home_trade
from module.metrics import observed_values, record_metrics
from module.rewards import run_daily_sign_in, run_mail_rewards

STAGE = "crisis_herbs_ii"
PENDING = {"pending", "in_progress", "go", "claimable", "unknown"}
HOME_ACTOR_GROUPS = {"home_food": "HomeFood", "home_farm": "HomeFarm", "home_production": "HomeProduction"}


def _now():
    return datetime.now(UTC)


def home_actor_policy(config, actor):
    """Shared CLI/routine policy, validated against the generated config model."""
    import msgspec

    from module.config.routine import routine_model

    if actor not in HOME_ACTOR_GROUPS:
        raise ValueError("unknown_home_actor")
    group = HOME_ACTOR_GROUPS[actor]
    model = getattr(routine_model, group)
    defaults = model()
    configured = getattr(config, group, defaults)
    values = {key: getattr(configured, key, getattr(defaults, key)) for key in model.__struct_fields__}
    validated = msgspec.convert(values, model)
    return {key: getattr(validated, key) for key in model.__struct_fields__}


def invoke_home_actor(config, actor, device, *, progress=None, checkpoint=None):
    """Policy-bound native dispatch shared by the CLI and routine.

    The caller owns the ledger lock, lifecycle and recovery. No completion or
    inventory is inferred here; the native receipt is returned unchanged.
    """
    policy = home_actor_policy(config, actor)
    if not policy["Enabled"]:
        return {"task": actor, "ok": True, "completed": False, "verified": False,
                "status": "disabled", "reason": "home_actor_disabled", "final_page": "unknown",
                "serial": str(device.serial), "progress": copy.deepcopy(progress),
                "evidence": {"policy": policy, "states": [], "actions": []}}
    if not callable(checkpoint) or inspect.iscoroutinefunction(checkpoint):
        raise ValueError("actor_state_store_unavailable")

    def save(state):
        if not isinstance(state, dict):
            raise ValueError("invalid_actor_checkpoint")
        result = checkpoint(copy.deepcopy(state))
        if inspect.isawaitable(result):
            if inspect.iscoroutine(result):
                result.close()
            raise ValueError("checkpoint_must_be_synchronous")
        if result is False:
            raise ValueError("checkpoint_rejected")

    kwargs = {"progress": copy.deepcopy(progress), "checkpoint": save}
    if actor == "home_food":
        from module.home_food import FoodConfig, run_home_food
        limit = policy["MaxUnits"]
        return run_home_food(device, config=FoodConfig(
            automatic_refill=limit > 0, target_satiety=policy["TargetSatiety"],
            food_reserve_per_item=policy["FoodReserve"], allowed_items=("bread",),
            max_units=max(1, limit), max_stack=max(1, limit), max_actions=1), **kwargs)
    if actor == "home_production":
        from module.home_production import BISCUIT, run_home_production
        return run_home_production(device, settings={
            "queues": [{"building": "cooking", "recipe": BISCUIT, "quantity": policy["TargetCycles"]}]
                      if policy["TargetCycles"] else [],
            "material_reserve": policy["MaterialReserve"],
            "max_material": policy["MaxMaterial"], "max_output": policy["MaxOutput"],
            "product_target": policy["TargetStock"]}, **kwargs)
    from module.home_farm import run_home_farm
    maximum = policy["MaxPerPeriod"]
    return run_home_farm(device, settings={
        "queues": [{"seed": "wheat", "quantity": policy["TargetSeeds"]}]
                  if policy["TargetSeeds"] and maximum else [],
        "material_reserve": policy["MaterialReserve"], "max_per_period": max(1, maximum),
        "period_id": _window("daily")[0]}, **kwargs)


def _window(kind):
    from module.main import reset_window
    return reset_window("WeeklyRoutine" if kind == "weekly" else "DailyRoutine", _now())


def _production_collection_pending(state):
    # This is an ownership hint, not validation of a job or its collection.
    if not isinstance(state, dict):
        return False
    jobs = state.get("jobs", [])
    return not isinstance(jobs, list) or any(
        not isinstance(job, dict) or job.get("status") != "collected" for job in jobs)


def recover_to_world(device):
    from module import recovery
    function = getattr(recovery, "recover_to_world", None) or recovery.recovery_to_world
    return function(device)


def _monthly_hook():
    try:
        module = importlib.import_module("module.monthly_card")
    except ModuleNotFoundError as exc:
        if exc.name != "module.monthly_card":
            raise
        return None
    return getattr(module, "run_monthly_card", None) or getattr(module, "handle_monthly_card", None)


def _future(value):
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        return None
    return stamp if stamp.tzinfo is not None and stamp > _now() else None


def _number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _route(row):
    title = unicodedata.normalize("NFKC", row.get("title", row.get("key", ""))).lower()
    for name, pattern in (
        ("login", r"\u767b[\u5f55\u9646]|log\s*in"),
        ("home_trade", r"\u8ba2\u5355|orders?"),
        ("home_maintenance", r"\u5bb6\u56ed.*\u6536|\u6536.*\u5bb6\u56ed|home.*collect|collect.*home"),
        ("crisis", r"\u5371\u673a\u8ba8\u4f10|crisis"),
    ):
        if re.search(pattern, title):
            return name
    return "unsupported"


def _inventory(report):
    points = report.get("points") or {}
    rows = report.get("tasks", [])
    return (report.get("coverage", {}).get("complete") is True and bool(rows)
            and all(row.get("verified") is True for row in rows)
            and points.get("verified") is True and _number(points.get("current"))
            and points.get("total") == 100)


def _activity_done(report):
    rewards = report.get("rewards", [])
    from module.activity import goal_verified
    goal_frames = [ob for ob in report.get("states", [])
                   if ob.get("phase") in {"read", "confirm_goal"} and "rewards" in ob]
    goal = (report.get("goal_verified") is True and report.get("coverage", {}).get("scope") == "activity_goal"
            and len(goal_frames) >= 2 and all(goal_verified(ob) for ob in goal_frames[-2:]))
    return (report.get("done") is True and report.get("read_ok") is True
            and (goal or _inventory(report)) and report["points"]["current"] == 100
            and {r.get("threshold") for r in rewards} == {20, 40, 60, 80, 100}
            and all(r.get("verified") is True and r.get("state") == "claimed" for r in rewards)
            and not any(r.get("status") == "claimable" for r in report["tasks"]))


def _needs_points(report):
    points = report.get("points") or {}
    return points.get("verified") is True and _number(points.get("current")) and points["current"] < 100


def _visible_activity(report, kind):
    """Two fresh semantic reads authorize dispatch, never whole-list completion."""
    if report.get("reason") not in {"unconfirmed_page", "claim_unverified"} or report.get("final_page") != kind:
        return None
    frames = report.get("states", [])[-2:]
    if len(frames) != 2:
        return None
    signatures = []
    for frame in frames:
        points = frame.get("points") or {}
        rows = frame.get("rows", [])
        if (frame.get("page") != kind or frame.get("issues") or frame.get("preview")
                or points.get("verified") is not True or not _number(points.get("current"))
                or points.get("total") != 100 or not rows
                or any(r.get("verified") is not True for r in rows)):
            return None
        signatures.append((frame.get("phase"), points["current"], points["total"],
                           [(r.get("key"), r.get("current"), r.get("total"), r.get("status"), r.get("points"))
                            for r in rows]))
    if signatures[0] != signatures[1]:
        return None
    if report["reason"] == "claim_unverified":
        actions = report.get("actions", [])
        action = actions[-1] if actions else {}
        index = action.get("source_state_index")
        states = report.get("states", [])
        if (action.get("name") != "claim_row" or action.get("outcome") != "sent"
                or type(index) is not int or not 0 <= index < len(states) - 2
                or frames[-1].get("phase") != "verify_claim"):
            return None
        before = states[index].get("points") or {}
        if (before.get("verified") is not True or not _number(before.get("current"))
                or before.get("total") != frames[-1]["points"]["total"]
                or before["current"] >= frames[-1]["points"]["current"]):
            return None
    return frames[-1]


def _pass_observed_pending(report):
    if (report.get("reason") not in {"tasks_not_exhausted", "task_claim_control_unconfirmed",
                                     "reward_claim_control_unconfirmed"}
            or report.get("final_page") not in {"battle_pass_tasks", "battle_pass_rewards"}
            or report.get("claim_attempts") != 0 or report.get("error_type")):
        return False
    tasks = report.get("tasks") or {}
    if set(tasks) != {"daily", "weekly", "season"}:
        return False
    for entry in tasks.values():
        page = entry.get("after") or entry.get("before") or {}
        if page.get("ledger_verified") is not True or not page.get("cards"):
            return False
        for card in page["cards"]:
            if card.get("status") == "claimed":
                continue
            progress = card.get("progress")
            if (card.get("status") != "in_progress" or not isinstance(progress, (list, tuple))
                    or len(progress) != 2 or any(type(n) is not int for n in progress)
                    or not 0 <= progress[0] < progress[1]):
                return False
    return True


def _signin_available(report):
    if (not isinstance(report, dict) or report.get("ok") is not True
            or report.get("verified") is not True or report.get("final_page") != "world"
            or report.get("uncertain") is not None or report.get("human_takeover") is True):
        return False
    after = report.get("after")
    if not isinstance(after, dict):
        return False
    days, prefix = after.get("days"), after.get("claimed_prefix")
    return (after.get("page") == "sign_in" and after.get("layout_verified") is True
            and type(prefix) is int and 0 < prefix <= 7
            and isinstance(days, list) and len(days) == 7
            and "ready_day" in after and after["ready_day"] is None
            and after.get("eligible_claim_detected") is False
            and all(isinstance(day, dict) for day in days)
            and [day.get("state") for day in days] == ["claimed"]*prefix + ["future"]*(7-prefix))


class _Stop(Exception):
    def __init__(self, action, receipt):
        self.action, self.receipt = action, receipt


class _CombatReadbackDevice:
    """The readback actor gets observations, never input or navigation methods."""

    def __init__(self, device):
        self._device = device
        self.serial = device.serial

    def screenshot(self):
        return self._device.screenshot()


class Routine:
    manages_lifecycle = True

    def __init__(self, config, device):
        self.config, self.device = config, device
        self.kind = "weekly" if config.task == "WeeklyRoutine" else "daily"
        self.results = []
        self.dispatches = []
        self.initial = self.final = None
        self.monthly = _monthly_hook() if self.option("MonthlyCard", True) else None
        self.required = [self.kind + "_activity"]
        if self.option("BattlePass", True):
            self.required.append("battle_pass_collect")
        if self.kind == "daily":
            for task, option in (("mail_rewards", "MailRewards"), ("sign_in", "SignIn"),
                                 ("home_collection", "HomeMaintenance"), ("home_orders", "HomeTrade")):
                if self.option(option, True) and (task != "home_orders" or self.option("MaxOrders", 8) > 0):
                    self.required.append(task)
        self.receipts = {}
        self.metrics_errors = []
        self.recoveries = []
        self.native_plan = []
        self.planned_crisis = False
        self.home_policies = {}

    def option(self, name, fallback):
        return getattr(self.config.RoutineSettings, name, fallback)

    def dispatch(self, task, operation, *args, phase="run", **kwargs):
        """Keep every native receipt; results remains main's unique task manifest."""
        try:
            report = operation(*args, **kwargs)
        except SchedulerStop:
            raise
        except Exception as exc:
            from module.main import _failure_report
            report = _failure_report(exc)
            self.dispatches.append({"task": task, "phase": phase, "evidence": copy.deepcopy(report)})
            self.put(task, report, completed=False)
            raise _Stop(task, report) from exc
        if not isinstance(report, dict):
            failure = {"ok": False, "completed": False, "verified": False,
                       "reason": "invalid_actor_receipt", "received_type": type(report).__name__}
            self.dispatches.append({"task": task, "phase": phase, "evidence": failure})
            self.put(task, failure, completed=False)
            raise _Stop(task, failure)
        self.dispatches.append({"task": task, "phase": phase, "evidence": copy.deepcopy(report)})
        return report

    def recover(self, after):
        report = self.dispatch("recovery", recover_to_world, self.device, phase=after)
        self.recoveries.append({"after": after, "receipt": report})
        return report

    def enter_crisis(self, config):
        report = self.dispatch("crisis_navigation", combat.navigate_from_world, self.device, config)
        self.metrics(report)
        if (report.get("ok") is not True or report.get("verified") is not True
                or report.get("final_page") not in {"ready", "setup"}):
            raise _Stop("crisis_navigation", report)
        return report

    def load_native_plan(self):
        groups = set()
        for stage_id, spec in combat.stage_registry().items():
            name = spec.get("config_group")
            if not name:
                continue
            group = getattr(self.config, name, None)
            if group is None or getattr(group, "Enabled", False) is not True:
                continue
            task = "native_auto:" + name
            values = {key: getattr(group, key, None) for key in (
                "Schedule", "Priority", "Difficulty", "MaxRuns", "ResourceCap", "Reserve", "Multiplier")}
            valid = (name not in groups and values["Schedule"] in ("daily", "weekly")
                     and all(type(values[key]) is int and values[key] >= 0
                             for key in ("Priority", "MaxRuns", "ResourceCap", "Reserve"))
                     and values["Difficulty"] in spec.get("supported_difficulties", [spec["difficulty"]])
                     and type(values["Multiplier"]) is int
                     and values["Multiplier"] in spec.get("supported_multipliers", [1])
                     and type(spec.get("cost")) is int and spec["cost"] > 0
                     and isinstance(spec.get("resource"), str) and bool(spec["resource"]))
            if not valid:
                raise _Stop(task, {"ok": False, "reason": "invalid_native_auto_config",
                                   "stage_id": stage_id, "config_group": name})
            groups.add(name)
            # An explicit crisis plan owns its budget, even in the other schedule.
            # The legacy activity helper must not silently add runs to that plan.
            if spec.get("mode") == "crisis":
                self.planned_crisis = True
            if values["Schedule"] != self.kind or values["MaxRuns"] == 0:
                continue
            self.required.append(task)
            self.native_plan.append({"task": task, "stage_id": stage_id, "spec": spec, **values})
        self.native_plan.sort(key=lambda plan: (plan["Priority"], plan["task"]))

    def save_native_state(self, task, state):
        save = getattr(self.config, "routine_save_state", None)
        states = getattr(self.config, "routine_state", None)
        if not callable(save) or not isinstance(states, dict):
            raise _Stop(task, {"ok": False, "reason": "actor_state_store_unavailable"})
        save(task, copy.deepcopy(state))
        states[task] = copy.deepcopy(state)

    def native_state(self, plan, *, recover_interrupted=True):
        period, reset = _window(self.kind)
        identity = {"stage_id": plan["stage_id"], "difficulty": plan["Difficulty"],
                    "multiplier": plan["Multiplier"], "resource": plan["spec"]["resource"],
                    "unit_cost": plan["spec"]["cost"] * plan["Multiplier"]}
        state = copy.deepcopy(getattr(self.config, "routine_state", {}).get(plan["task"]))
        if state is not None:
            counters = ("attempts_reserved", "resource_reserved", "runs_verified", "resource_spent_verified")
            if (not isinstance(state, dict) or state.get("version") != 1
                    or state.get("serial") != str(self.device.serial)
                    or any(type(state.get(k)) is not int or state[k] < 0 for k in counters)
                    or state["runs_verified"] > state["attempts_reserved"]
                    or state["resource_spent_verified"] > state["resource_reserved"]
                    or not isinstance(state.get("receipts"), list)
                    or any(not isinstance(r, dict) for r in state["receipts"])
                    or type(state.get("unit_cost")) is not int or state["unit_cost"] <= 0
                    or not isinstance(state.get("period"), str) or "in_flight" not in state
                    or (state["in_flight"] is not None and not isinstance(state["in_flight"], dict))):
                raise _Stop(plan["task"], {"ok": False, "reason": "invalid_native_auto_checkpoint"})
            try:
                reset_at = datetime.fromisoformat(state["reset_at"])
                valid_reset = reset_at.tzinfo is not None
            except (KeyError, TypeError, ValueError):
                valid_reset = False
            if (not valid_reset or state["runs_verified"] != sum(
                    self.native_victory(receipt, state) for receipt in state["receipts"])):
                raise _Stop(plan["task"], {"ok": False, "reason": "invalid_native_auto_checkpoint"})
            same_window = state.get("schedule") == self.kind and state["period"] == period
            if not same_window and _future(state.get("reset_at")):
                return state, "native_auto_schedule_changed"
            if same_window:
                if any(state.get(k) != v for k, v in identity.items()):
                    return state, "native_auto_plan_changed"
                # Recovery has already verified world. Keep an interrupted
                # reservation spent, without inventing a victory for its input.
                if recover_interrupted and state["in_flight"] is not None:
                    if state["in_flight"].get("kind") in {"resume", "spend_readback"}:
                        raise _Stop(plan["task"], {"ok": False, "retryable": True,
                                                   "reason": "native_auto_resume_required"})
                    state.setdefault("interruptions", []).append(state["in_flight"])
                    state["in_flight"] = None
                    self.save_native_state(plan["task"], state)
                return state, None
        previous = None if state is None else {k: state.get(k) for k in (
            "period", "schedule", "attempts_reserved", "resource_reserved", "runs_verified", "in_flight")}
        return {"version": 1, "serial": str(self.device.serial), "period": period,
                "schedule": self.kind, "reset_at": reset.isoformat(), **identity,
                "attempts_reserved": 0, "resource_reserved": 0, "runs_verified": 0,
                "resource_spent_verified": 0, "in_flight": None, "receipts": [], "previous": previous}, None

    @staticmethod
    def native_resume_pending(state):
        if not isinstance(state, dict):
            return False
        flight = state.get("in_flight")
        if isinstance(flight, dict) and flight.get("kind") in {"resume", "spend_readback"}:
            return True
        # A new attempt without a durable reply cannot adopt an older failure.
        if flight is not None:
            return False
        receipts = state.get("receipts")
        report = receipts[-1] if isinstance(receipts, list) and receipts else {}
        evidence = report.get("evidence") if isinstance(report, dict) else None
        actions = evidence.get("actions", []) if isinstance(evidence, dict) else []
        receipt_exit = (isinstance(actions, list)
                        and any(isinstance(a, dict) and a.get("name") == "claim_reward"
                                and a.get("outcome") == "reward_receipt_verified" for a in actions)
                        and any(isinstance(a, dict) and a.get("name") == "exit_result" for a in actions))
        return (isinstance(report, dict) and report.get("attempts") == 1
                and report.get("resource_spent_verified") == 0 and report.get("completed") is not True
                and (receipt_exit or report.get("final_page") not in {"world", "ready", "setup"}))

    @staticmethod
    def native_spend_readback_eligible(report, state):
        profile = combat._profiles().get(state["stage_id"], {})
        limit_failures = {"limit_spend_unverified:" + name for name in profile.get("limits", {})}
        if (report.get("task") != "combat" or report.get("stage_id") != state["stage_id"]
                or report.get("serial", state["serial"]) != state["serial"]
                or report.get("ok") is not False or report.get("completed") is not False
                or report.get("verified") is not False or report.get("uncertain") is not None
                or report.get("reason") not in {"unconfirmed_page", "stale_observation", "screenshot_error",
                                                "detection_error", "resource_spend_unverified", "exit_result_error",
                                                *limit_failures}
                or report.get("final_page") not in {"unknown", "world", "ready", "setup", "result"}
                or any(type(report.get(k)) is not int for k in (
                    "attempts", "victories", "resource_reserved", "resource_spent_verified"))
                or report["attempts"] != 1 or report["victories"] != 1
                or report["resource_reserved"] != state["unit_cost"] or report["resource_spent_verified"] != 0):
            return False
        evidence = report.get("evidence") or {}
        if not isinstance(evidence, dict) or evidence.get("resource_receipts"):
            return False
        states, actions = evidence.get("states"), evidence.get("actions")
        if (not isinstance(states, list) or not isinstance(actions, list) or not actions
                or any(not isinstance(ob, dict) or ob.get("stage_id") != state["stage_id"]
                       or ob.get("page") in {"purchase", "revive", "defeat", "resource_empty", "auto_collect"}
                       for ob in states)
                or any(not isinstance(a, dict) or a.get("name") not in {
                    "solo", "start", "enable_auto", "approach_hold", "claim_reward", "advance_mvp",
                    "advance_score", "exit_result"} for a in actions)):
            return False
        starts = [a for a in actions if a["name"] == "start"]
        claims = [a for a in actions if a["name"] == "claim_reward"]
        exits = [a for a in actions if a["name"] == "exit_result"]
        if (len(starts) != 1 or len(claims) != 1 or len(exits) != 1 or exits[0] != actions[-1]
                or starts[0].get("outcome") != "arena_verified"
                or claims[0].get("outcome") != "reward_receipt_verified"
                or exits[0].get("outcome") not in {"unconfirmed", "sent", "exit_verified"}):
            return False
        start, claim, exit_index = (a.get("source_state_index") for a in (starts[0], claims[0], exits[0]))
        if (any(type(i) is not int for i in (start, claim, exit_index))
                or not 0 <= start < claim < exit_index < len(states)
                or states[start].get("page") != "setup" or states[start].get("verified") is not True):
            return False
        for index, page in ((claim, "victory"), (exit_index, "result")):
            if any(ob.get("page") != page or ob.get("verified") is not True for ob in states[index - 1:index + 1]):
                return False
        resource = states[claim].get("resource") or {}
        return (resource.get("verified") is True and resource.get("kind") == state["resource"]
                and states[claim - 1].get("resource") == resource
                and resource.get("cost") == state["unit_cost"]
                and type(resource.get("current")) is int and resource["current"] >= state["unit_cost"]
                and states[claim].get("multiplier", 1) == state["multiplier"])

    @staticmethod
    def native_resume_eligible(report, state):
        cost, stage = state["unit_cost"], state["stage_id"]
        if (report.get("task") != "combat" or report.get("ok") is not False or report.get("verified") is not False
                or report.get("stage_id") != stage or report.get("serial", state["serial"]) != state["serial"]
                or report.get("completed") is not False or report.get("uncertain") is not None
                or report.get("reason") not in {"native_auto_stalled", "battle_state_timeout", "fight_timeout",
                                                "unconfirmed_page", "stale_observation", "screenshot_error",
                                                "detection_error", "battle_state_unconfirmed"}
                or report.get("final_page") not in {"unknown", "battle", "cutscene", "victory"}
                or any(type(report.get(k)) is not int for k in (
                    "attempts", "victories", "resource_reserved", "resource_spent_verified"))
                or report["attempts"] != 1 or report["victories"] not in (0, 1)
                or report["resource_reserved"] != cost or report["resource_spent_verified"] != 0):
            return False
        evidence = report.get("evidence") or {}
        if not isinstance(evidence, dict):
            return False
        states, actions = evidence.get("states"), evidence.get("actions")
        auto = evidence.get("automatic_mode") or {}
        if (not isinstance(states, list) or not isinstance(actions, list) or not actions
                or evidence.get("resource_receipts")
                or any(not isinstance(ob, dict) or ob.get("stage_id") != stage
                       or ob.get("page") in {"purchase", "revive", "defeat", "resource_empty", "auto_collect",
                                             "settlement", "mvp", "score", "result"}
                       for ob in states)
                or any(not isinstance(action, dict) or action.get("name") not in {
                    "solo", "start", "enable_auto", "approach_hold"} for action in actions)
                or not isinstance(auto, dict) or auto.get("status") != "on"):
            return False
        starts = [a for a in actions if a["name"] == "start"]
        if len(starts) != 1 or starts[0].get("outcome") != "arena_verified":
            return False
        start_index, auto_index = starts[0].get("source_state_index"), auto.get("source_state_index")
        if (type(start_index) is not int or type(auto_index) is not int
                or not 0 <= start_index < auto_index < len(states)
                or states[start_index].get("page") != "setup" or states[start_index].get("verified") is not True):
            return False
        if (any(ob.get("page") in {"ready", "setup", "world"} for ob in states[start_index + 1:])
                or sum(ob.get("page") == "battle" and ob.get("verified") is True and ob.get("auto_status") == "on"
                       for ob in states[start_index + 1:auto_index + 1]) < 2):
            return False
        resource = states[start_index].get("resource") or {}
        frame_count = auto.get("confirmed_frames", auto.get("consecutive_frames"))
        battle = states[auto_index]
        return (resource.get("verified") is True and resource.get("kind") == state["resource"]
                and type(resource.get("current")) is int and resource["current"] >= cost
                and resource.get("cost") in {cost, cost // state["multiplier"]}
                and type(frame_count) is int and frame_count >= 2
                and battle.get("page") == "battle" and battle.get("verified") is True
                and battle.get("auto_status") == "on")

    def resume_native_attempt(self):
        candidates = [(task, state) for task, state in getattr(self.config, "routine_state", {}).items()
                      if task.startswith("native_auto:") and self.native_resume_pending(state)]
        if not candidates:
            return
        if len(candidates) != 1:
            raise _Stop("native_auto_resume", {"ok": False, "reason": "ambiguous_native_auto_resume"})
        task, raw = candidates[0]
        plan = next((p for p in self.native_plan if p["task"] == task), None)
        if (plan is None or not self.option("NativeAutoBattle", True)
                or plan["spec"].get("supported") is not True):
            raise _Stop(task, {"ok": False, "reason": "native_auto_resume_not_enabled"})
        if (raw.get("serial") != str(self.device.serial) or raw.get("schedule") != self.kind
                or raw.get("period") != _window(self.kind)[0]):
            raise _Stop(task, {"ok": False, "reason": "native_auto_resume_identity_mismatch"})
        state, changed = self.native_state(plan, recover_interrupted=False)
        receipts = state["receipts"]
        if changed or not receipts:
            raise _Stop(task, {"ok": False, "reason": changed or "native_auto_resume_receipt_missing"})
        audit = state.get("resume_audit", [])
        if (not isinstance(audit, list) or any(not isinstance(entry, dict) for entry in audit)
                or any(entry.get("receipt_index") == len(receipts) - 1 and entry.get("accepted") is not True
                       for entry in audit)):
            raise _Stop(task, {"ok": False, "reason": "native_auto_resume_audit_unresolved"})
        previous = receipts[-1]
        kind = "spend_readback" if self.native_spend_readback_eligible(previous, state) else "resume"
        if kind == "resume" and not self.native_resume_eligible(previous, state):
            raise _Stop(task, {"ok": False, "reason": "native_auto_resume_ineligible", "actor": previous})
        totals = (("attempts_reserved", "attempts"), ("resource_reserved", "resource_reserved"),
                  ("resource_spent_verified", "resource_spent_verified"))
        if (any(any(type(r.get(key)) is not int or r[key] < 0 for r in receipts)
                or state[total] != sum(r[key] for r in receipts) for total, key in totals)
                or state["attempts_reserved"] > plan["MaxRuns"]
                or state["resource_reserved"] > plan["ResourceCap"]):
            raise _Stop(task, {"ok": False, "reason": "native_auto_resume_budget_mismatch"})
        policy = {k: plan[k] for k in ("stage_id", "Schedule", "Difficulty", "Multiplier", "Reserve")}
        flight = state["in_flight"]
        if flight is not None and (not isinstance(flight, dict)
                or flight.get("kind") not in ({"resume", "spend_readback"} if kind == "spend_readback" else {"resume"})
                or flight.get("receipt_index") != len(receipts) - 1
                or flight.get("attempt") != state["attempts_reserved"]
                or flight.get("cost") != state["unit_cost"] or flight.get("plan") != policy):
            raise _Stop(task, {"ok": False, "reason": "native_auto_resume_marker_mismatch"})
        function = "reconcile_combat_spend" if kind == "spend_readback" else "resume_combat"
        resume = getattr(combat, function, None)
        if not callable(resume):
            raise _Stop(task, {"ok": False, "retryable": True, "reason": "native_auto_" + kind + "_unavailable"})
        marker = flight or {
            "receipt_index": len(receipts) - 1, "attempt": state["attempts_reserved"],
            "cost": state["unit_cost"], "plan": policy, "started_at": _now().isoformat()}
        state["in_flight"] = {**marker, "kind": kind}
        self.save_native_state(task, state)
        config = combat.CombatConfig(stage_id=plan["stage_id"], difficulty=plan["Difficulty"], max_runs=1,
                                     resource_cap=state["unit_cost"], reserve=plan["Reserve"],
                                     multiplier=plan["Multiplier"], navigate=kind != "spend_readback", progress_key=None)
        device = _CombatReadbackDevice(self.device) if kind == "spend_readback" else self.device
        report = self.dispatch(task, resume, device, config, copy.deepcopy(previous), phase=kind)
        self.metrics(report)
        self.reconcile_native_resume(plan, state, report)
        if _window(self.kind)[0] != state["period"]:
            raise _Stop(task, {"ok": False, "retryable": True, "reason": "native_auto_period_changed"})
        complete = state["runs_verified"] >= plan["MaxRuns"]
        self.native_result(plan, state, "configured_runs_verified" if complete else report.get(
            "reason", "native_auto_pending"))
        if (report.get("ok") is not True or state["in_flight"] is not None
                or report.get("final_page") not in {"world", "ready", "setup"}):
            raise _Stop(task, report)

    def reconcile_native_resume(self, plan, state, report):
        index = state["in_flight"]["receipt_index"]
        previous = state["receipts"][index]
        cost = state["unit_cost"]
        kind = state["in_flight"]["kind"]
        old_evidence, evidence = previous.get("evidence") or {}, report.get("evidence") or {}
        valid = (report.get("stage_id") == state["stage_id"]
                 and report.get("serial", state["serial"]) == state["serial"]
                 and report.get("uncertain") is None
                 and all(type(report.get(k)) is int for k in (
                     "attempts", "victories", "resource_reserved", "resource_spent_verified"))
                 and report["attempts"] == 1 and report["resource_reserved"] == cost
                 and previous["victories"] <= report["victories"] <= 1
                 and report["resource_spent_verified"] in (0, cost)
                 and report["resource_spent_verified"] >= previous["resource_spent_verified"]
                 and isinstance(evidence, dict))
        if valid:
            # Cumulative evidence must retain the input history. A new start or
            # a truncated reply is not the reserved attempt's reconciliation.
            for key in ("states", "actions"):
                old, new = old_evidence.get(key, []), evidence.get(key)
                if key == "actions" and kind == "spend_readback" and isinstance(new, list):
                    updated = copy.deepcopy(old)
                    if updated and updated[-1].get("name") == "exit_result":
                        updated[-1]["outcome"] = "exit_verified"
                    if new not in (old, updated):
                        valid = False
                    continue
                if not isinstance(new, list) or new[:len(old)] != old:
                    valid = False
            if valid:
                extra = evidence["actions"][len(old_evidence["actions"]):]
                valid = all(isinstance(a, dict) and a.get("name") not in {
                    "start", "solo", "enable_auto", "approach_hold", "purchase", "revive"} for a in extra)
            if valid and kind == "spend_readback" and report["resource_spent_verified"]:
                valid = self.native_spend_readback_verified(previous, report, state)
        state.setdefault("resume_audit", []).append({"receipt_index": index, "at": _now().isoformat(),
                                                    "kind": kind,
                                                    "previous": copy.deepcopy(previous),
                                                    "report": copy.deepcopy(report), "accepted": valid})
        if not valid:
            self.save_native_state(plan["task"], state)
            raise _Stop(plan["task"], {"ok": False, "reason": "native_auto_resume_unverified",
                                       "actor": report, **({"uncertain": report["uncertain"]}
                                                           if report.get("uncertain") is not None else {})})
        state["resource_spent_verified"] += report["resource_spent_verified"] - previous["resource_spent_verified"]
        state["runs_verified"] += int(self.native_victory(report, state)) - int(self.native_victory(previous, state))
        state["receipts"][index] = copy.deepcopy(report)
        if self.native_victory(report, state):
            state["in_flight"] = None
        self.save_native_state(plan["task"], state)

    @staticmethod
    def native_spend_readback_verified(previous, report, state):
        evidence = report["evidence"]
        fresh = evidence["states"][len(previous["evidence"]["states"]):]
        if (report.get("ok") is not True or report.get("completed") is not True
                or report.get("verified") is not True or report.get("final_page") not in {"ready", "setup"}
                or len(fresh) < 2):
            return False
        pair = fresh[-2:]
        for ob in pair:
            if (not isinstance(ob, dict) or ob.get("page") not in {"ready", "setup"}
                    or ob.get("stage_id") != state["stage_id"] or ob.get("verified") is not True):
                return False
            resource = ob.get("resource") or {}
            if (resource.get("verified") is not True or resource.get("kind") != state["resource"]
                    or type(resource.get("current")) is not int or resource["current"] < 0
                    or resource.get("cost") != state["unit_cost"] // state["multiplier"]):
                return False
        if pair[0]["page"] != pair[1]["page"] or pair[0]["resource"] != pair[1]["resource"]:
            return False
        claims = [a for a in previous["evidence"]["actions"] if a["name"] == "claim_reward"]
        before = previous["evidence"]["states"][claims[0]["source_state_index"]]["resource"]["current"]
        after = pair[-1]["resource"]["current"]
        receipts = evidence.get("resource_receipts")
        if not isinstance(receipts, list) or len(receipts) != 1 or not isinstance(receipts[0], dict):
            return False
        proof = receipts[0]
        return (proof.get("before_claim") == before and proof.get("after") == after
                and proof.get("cost") == state["unit_cost"]
                and type(proof.get("allowance")) is int and type(proof.get("regenerated")) is int
                and proof["regenerated"] == after - (before - state["unit_cost"])
                and 0 <= proof["regenerated"] <= proof["allowance"]
                and evidence["actions"][-1].get("outcome") == "exit_verified")

    def native_result(self, plan, state, reason, *, next_run=None):
        complete = reason == "configured_runs_verified" and state["runs_verified"] >= plan["MaxRuns"]
        evidence = {"scope": "configured_native_auto_runs", "stage_id": plan["stage_id"],
                    "target_runs": plan["MaxRuns"], "resource_cap": plan["ResourceCap"],
                    "reason": reason, "state": copy.deepcopy(state)}
        if next_run:
            evidence["next_run"] = next_run
        return self.put(plan["task"], evidence, completed=complete,
                        verified=state["runs_verified"] > 0)

    @staticmethod
    def native_victory(report, state):
        evidence = report.get("evidence") or {}
        if (not isinstance(evidence, dict) or report.get("uncertain") is not None
                or report.get("stage_id") != state["stage_id"]
                or any(type(report.get(key)) is not int for key in (
                    "victories", "attempts", "resource_spent_verified"))
                or report.get("victories") != 1 or report.get("attempts") != 1
                or report.get("resource_spent_verified") != state["unit_cost"]):
            return False
        victories = sum(ob.get("page") == "victory" and ob.get("verified") is True
                        for ob in evidence.get("states", []) if isinstance(ob, dict))
        exited = any(a.get("outcome") == "exit_verified" for a in evidence.get("actions", [])
                     if isinstance(a, dict))
        return victories >= 2 and exited

    def reconcile_native(self, plan, state, report):
        cost = state["unit_cost"]
        keys = ("attempts", "victories", "resource_reserved", "resource_spent_verified")
        if (report.get("stage_id") != plan["stage_id"]
                or any(type(report.get(key)) is not int or report[key] < 0 for key in keys)
                or not 0 <= report["victories"] <= report["attempts"] <= 1
                or report["resource_reserved"] != report["attempts"] * cost
                or report["resource_spent_verified"] not in (0, cost)
                or report["resource_spent_verified"] > report["resource_reserved"]):
            # An invalid/lost reply cannot refund the pre-dispatch reservation.
            state["receipts"].append(copy.deepcopy(report))
            self.save_native_state(plan["task"], state)
            raise _Stop(plan["task"], {"ok": False, "reason": "native_auto_counters_unverified", "actor": report})
        state["attempts_reserved"] -= 1 - report["attempts"]
        state["resource_reserved"] -= cost - report["resource_reserved"]
        state["resource_spent_verified"] += report["resource_spent_verified"]
        if self.native_victory(report, state):
            state["runs_verified"] += 1
        state["in_flight"] = None
        state["receipts"].append(copy.deepcopy(report))
        self.save_native_state(plan["task"], state)

    def run_native_plan(self):
        for plan in self.native_plan:
            task = plan["task"]
            state, changed = self.native_state(plan)
            if changed:
                self.native_result(plan, state, changed, next_run=state["reset_at"])
                continue
            if state["runs_verified"] >= plan["MaxRuns"]:
                self.native_result(plan, state, "configured_runs_verified")
                continue
            if not self.option("NativeAutoBattle", True) or plan["spec"].get("supported") is not True:
                reason = "native_auto_disabled" if not self.option("NativeAutoBattle", True) else plan["spec"].get(
                    "reason", "capture_calibration_required")
                self.native_result(plan, state, reason)
                continue
            while state["runs_verified"] < plan["MaxRuns"]:
                if _window(self.kind)[0] != state["period"]:
                    raise _Stop(task, {"ok": False, "retryable": True, "reason": "native_auto_period_changed"})
                if (state["attempts_reserved"] >= plan["MaxRuns"]
                        or state["resource_reserved"] + state["unit_cost"] > plan["ResourceCap"]):
                    self.native_result(plan, state, "native_auto_budget_exhausted", next_run=state["reset_at"])
                    break
                remaining = plan["ResourceCap"] - state["resource_reserved"]
                config = combat.CombatConfig(stage_id=plan["stage_id"], difficulty=plan["Difficulty"],
                                             max_runs=1, resource_cap=min(remaining, state["unit_cost"]),
                                             reserve=plan["Reserve"], multiplier=plan["Multiplier"],
                                             navigate=True, progress_key=None)
                # Write intent before native navigation or any battle input.
                state["attempts_reserved"] += 1
                state["resource_reserved"] += state["unit_cost"]
                state["in_flight"] = {"attempt": state["attempts_reserved"], "cost": state["unit_cost"],
                                      "started_at": _now().isoformat()}
                self.save_native_state(task, state)
                report = self.dispatch(task, combat.run_combat, self.device, config)
                self.metrics(report)
                self.reconcile_native(plan, state, report)
                complete = state["runs_verified"] >= plan["MaxRuns"]
                self.native_result(plan, state, "configured_runs_verified" if complete else report.get(
                    "reason", "native_auto_pending"), next_run=report.get("next_run"))
                if report.get("uncertain") is not None:
                    raise _Stop(task, report)
                safe_end = report.get("final_page") in ("world", "ready", "setup")
                if not safe_end or (report.get("ok") is not True and report.get("reason") != "defeat"):
                    raise _Stop(task, report)
                recovery = self.recover(task)
                if recovery.get("ok") is not True or recovery.get("final_page") != "world":
                    raise _Stop(task + ":return", recovery)
                if not (report["victories"] == 1 and report["resource_spent_verified"] == state["unit_cost"]
                        and report.get("ok") is True):
                    if (state["attempts_reserved"] >= plan["MaxRuns"]
                            or state["resource_reserved"] + state["unit_cost"] > plan["ResourceCap"]):
                        self.native_result(plan, state, "native_auto_budget_exhausted", next_run=state["reset_at"])
                    break

    def put(self, task, report, *, completed=None, verified=None, scope=None):
        verified = report.get("verified") is True if verified is None else verified
        if completed is None:
            completed = report.get("ok") is True and report.get("completed") is True
        result = {"task": task, "completed": bool(completed and verified), "verified": bool(verified),
                  "evidence": copy.deepcopy(report) if scope is None else
                  {"scope": scope, "actor": copy.deepcopy(report)}}
        self.results = [r for r in self.results if r["task"] != task] + [result]
        if result["completed"]:
            save = getattr(self.config, "routine_checkpoint", None)
            if callable(save):
                save(copy.deepcopy(result))
        return result

    def metrics(self, report):
        values = observed_values({"kind": self.kind, **report})
        if values:
            try:
                record_metrics(str(self.device.serial), self.kind, values)
            except OSError as exc:
                self.metrics_errors.append(type(exc).__name__)

    def accept(self, task, report):
        self.receipts[task] = copy.deepcopy(report)
        self.metrics(report)
        if report.get("uncertain") is not None:
            self.put(task, report, completed=False)
            raise _Stop(task, report)
        if task != "crisis" and report.get("ok") is True and report.get("final_page") != "world":
            self.put(task, report, completed=False)
            raise _Stop(task, {**report, "reason": "actor_not_returned_to_world", "retryable": True})
        self.put(task, report)
        if report.get("ok") is not True:
            # Positive partial claims returned to world are pending, not an
            # irreversible-action latch. Never repeat the input in this attempt.
            partial = (report.get("final_page") == "world"
                       and (report.get("verified") is True or report.get("verified_claims", 0) > 0))
            if task == "battle_pass" and _pass_observed_pending(report):
                recovered = self.recover(task)
                if recovered.get("ok") is not True or recovered.get("final_page") != "world":
                    raise _Stop("battle_pass_recovery", recovered)
                partial = True
            if not partial:
                raise _Stop(task, report)
        return report

    def home(self, actor):
        states = getattr(self.config, "routine_state", {})
        save = getattr(self.config, "routine_save_state", None)
        if not callable(save):
            raise _Stop(actor, {"ok": False, "reason": "actor_state_store_unavailable"})

        def checkpoint(state):
            save(actor, copy.deepcopy(state))
            states[actor] = copy.deepcopy(state)

        kwargs = {"progress": copy.deepcopy(states.get(actor)), "checkpoint": checkpoint}
        if actor == "home_trade":
            limit = self.option("MaxOrders", 8)
            if limit <= 0:
                return None
            report = self.dispatch(actor, run_home_trade, self.device, max_orders=min(8, limit), **kwargs)
        else:
            report = self.dispatch(actor, run_home_maintenance, self.device, **kwargs)
        self.accept(actor, report)
        verified = report.get("ok") is True and report.get("verified") is True
        if actor == "home_maintenance":
            progress = report.get("progress") or {}
            waiting = (_future(progress.get("collect_after")) is not None
                       and progress.get("in_flight") is None)
            blocked = any(r.get("task") == "collect_building" for r in report.get("deferred", []))
            complete = bool(report.get("collected")) or (waiting and not blocked)
            self.put("home_collection", report, completed=complete, verified=verified,
                     scope="available_collect_all")
        else:
            after = report.get("after") or {}
            complete = (set(report.get("coverage", [])) == {"top", "bottom"}
                        and after.get("page") == "home_orders" and not after.get("issues")
                        and all(name in report for name in ("pending", "deferred", "locked"))
                        and not report.get("deferred")
                        and all(r.get("verified") is True and r.get("status") in ("insufficient", "completed")
                                for r in report.get("pending", []))
                        and all(r.get("status") == "locked" for r in report.get("locked", [])))
            self.put("home_orders", report, completed=complete, verified=verified,
                     scope="today_payable_orders")
        return report

    def load_home_plan(self):
        for actor in HOME_ACTOR_GROUPS:
            try:
                policy = home_actor_policy(self.config, actor)
            except (TypeError, ValueError) as exc:
                raise _Stop(actor, {"ok": False, "reason": "invalid_home_actor_policy"}) from exc
            self.home_policies[actor] = policy
            if self.kind == "daily" and policy["Enabled"]:
                self.required.append(actor)

    def home_upkeep(self, actor, *, reconcile=False):
        states = getattr(self.config, "routine_state", None)
        save = getattr(self.config, "routine_save_state", None)
        if not isinstance(states, dict) or not callable(save) or inspect.iscoroutinefunction(save):
            raise _Stop(actor, {"ok": False, "reason": "actor_state_store_unavailable"})

        def checkpoint(state):
            result = save(actor, copy.deepcopy(state))
            if result is False or inspect.isawaitable(result):
                if inspect.iscoroutine(result):
                    result.close()
                raise ValueError("checkpoint_rejected")
            states[actor] = copy.deepcopy(state)

        cache_key = "home_upkeep:" + actor
        cached = states.get(cache_key)
        if not reconcile and isinstance(cached, dict):
            native = cached.get("receipt")
            progress = states.get(actor)
            if (cached.get("version") == 1 and type(cached["version"]) is int
                    and cached.get("serial") == str(self.device.serial) and cached.get("actor") == actor
                    and cached.get("policy") == self.home_policies[actor]
                    and isinstance(native, dict) and native.get("ok") is True
                    and native.get("task") == actor and native.get("serial") == str(self.device.serial)
                    and type(native.get("verified")) is bool and type(native.get("completed")) is bool
                    and native.get("uncertain") is None and native.get("human_takeover") is not True
                    and _future(native.get("next_run")) is not None
                    and isinstance(progress, dict) and "in_flight" in progress
                    and progress["in_flight"] is None and progress == native.get("progress")):
                self.receipts[actor] = copy.deepcopy(native)
                self.dispatches.append({"task": actor, "phase": "not_due", "evidence": copy.deepcopy(native)})
                self.put(actor, native, completed=False, scope="recurring_upkeep")
                return native

        report = self.dispatch(actor, invoke_home_actor, self.config, actor, self.device,
                               progress=copy.deepcopy(states.get(actor)), checkpoint=checkpoint)
        self.receipts[actor] = copy.deepcopy(report)
        self.metrics(report)
        # A verified step can be complete while the recurring daily obligation
        # remains pending. Keep the native completion and before/after intact.
        self.put(actor, report, completed=False, scope="recurring_upkeep")
        if (report.get("task") != actor or report.get("serial") != str(self.device.serial)
                or any(type(report.get(key)) is not bool for key in ("ok", "completed", "verified"))):
            raise _Stop(actor, {"ok": False, "reason": "invalid_actor_receipt", "actor": report})
        if report.get("ok") is not True or report.get("uncertain") is not None or report.get("human_takeover") is True:
            raise _Stop(actor, report)
        progress = report.get("progress")
        saved = states.get(actor, {})
        if (not isinstance(progress, dict) or progress.get("task") != actor
                or progress.get("serial") != str(self.device.serial) or "in_flight" not in progress
                or progress["in_flight"] is not None or not isinstance(saved, dict)
                or saved.get("in_flight") is not None
                or (actor == "home_production" and any(
                    _production_collection_pending(state) for state in (progress, saved)))):
            raise _Stop(actor, {"ok": False, "reason": "actor_reconciliation_required", "actor": report})
        page = report.get("final_page")
        if page not in {"world", "home_hub", "home_food", "home_farm", "farm_seeds",
                        "production_buildings", "production_cooking"}:
            raise _Stop(actor, {"ok": False, "reason": "actor_return_unconfirmed", "actor": report})
        if page != "world":
            recovered = self.recover(actor)
            if recovered.get("ok") is not True or recovered.get("final_page") != "world":
                raise _Stop(actor + "_recovery", recovered)
        cached = {"version": 1, "actor": actor, "serial": str(self.device.serial),
                  "policy": copy.deepcopy(self.home_policies[actor]), "receipt": copy.deepcopy(report)}
        try:
            if actor not in states:
                checkpoint(progress)
            result = save(cache_key, copy.deepcopy(cached))
            if result is False or inspect.isawaitable(result):
                if inspect.iscoroutine(result):
                    result.close()
                raise ValueError("checkpoint_rejected")
        except Exception as exc:
            raise _Stop(actor, {"ok": False, "reason": "checkpoint_error", "actor": report}) from exc
        states[cache_key] = cached
        return report

    def cached_signin(self):
        progress = getattr(self.config, "routine_progress", None)
        if (not isinstance(progress, dict)
                or getattr(self.config, "routine_period", None) != _window(self.kind)[0]):
            return False
        result = progress.get("sign_in")
        if (not isinstance(result, dict) or result.get("task") != "sign_in"
                or result.get("completed") is not True or result.get("verified") is not True):
            return False
        evidence = result.get("evidence")
        if not isinstance(evidence, dict) or evidence.get("scope") != "available_signin_rewards":
            return False
        actor = evidence.get("actor")
        if (not _signin_available(actor) or actor.get("serial") != str(self.device.serial)
                or actor.get("task") != "daily_sign_in" or actor.get("error_type")
                or type(actor.get("completed")) is not bool or actor.get("human_takeover") is not False):
            return False
        prefix = actor["after"]["claimed_prefix"]
        if (actor["after"].get("all_claimed") is not (prefix == 7)
                or any(type(day.get("day")) is not int or day["day"] != index
                       or day.get("number_verified") is not True or day.get("tick") is not (index <= prefix)
                       or type(day.get("highlight")) is not bool
                       for index, day in enumerate(actor["after"]["days"], 1))):
            return False
        # Weekly progress can survive several daily resets. Its ledger period
        # alone cannot date a partial seven-day availability observation.
        reset = _future(actor.get("next_reset_at"))
        if reset != _window("daily")[1]:
            if not (self.kind == "daily" and actor.get("next_reset_at") is None
                    and actor["after"]["claimed_prefix"] == 7):
                return False
        native = actor.get("evidence")
        states = native.get("states") if isinstance(native, dict) else None
        if not isinstance(states, list) or any(not isinstance(state, dict) for state in states):
            return False
        observed = [state for state in states if state.get("phase") == "signin_after"][-2:]
        keys = ("page", "layout_verified", "claimed_prefix", "ready_day", "eligible_claim_detected", "days")
        if len(observed) != 2 or any(not _signin_available({**actor, "after": state})
                                     or any(state.get(key) != actor["after"].get(key) for key in keys)
                                     for state in observed):
            return False
        self.dispatches.append({"task": "sign_in", "phase": "checkpoint", "evidence": copy.deepcopy(actor)})
        self.put("sign_in", actor, completed=True, verified=True, scope="available_signin_rewards")
        return True

    def observe_activity(self, *, claim=True, phase="observe"):
        report = self.dispatch(self.kind + "_activity", run_activity, self.device, self.kind,
                               claim=claim, phase=phase, goal_only=True)
        self.metrics(report)
        visible = _visible_activity(report, self.kind)
        if visible is not None:
            recovered = self.recover(self.kind + "_activity")
            if recovered.get("ok") is not True or recovered.get("final_page") != "world":
                raise _Stop("activity_recovery", recovered)
            return {**report, "native_receipt": report, "observation_scope": "stable_visible_rows_only",
                    "points": visible["points"], "tasks": visible["rows"], "rewards": visible.get("rewards", []),
                    "pending": [r for r in visible["rows"] if r.get("status") != "claimed"],
                    "coverage": {"complete": False}, "ok": False, "done": False, "read_ok": False,
                    "final_page": "world"}
        # read_ok includes reward badges. Verified rows still authorize work
        # while an unrecognized badge remains pending, never claimed.
        usable = report.get("read_ok") is True or (
            _inventory(report) and report.get("reason") == "pending_requirements")
        if not usable or report.get("final_page") != "world":
            raise _Stop(self.kind + "_activity", report)
        return report

    def crisis(self, ledger):
        rows = [r for r in ledger.get("tasks", []) if r.get("verified") is True
                and _route(r) == "crisis" and r.get("status") in {"pending", "in_progress", "go"}
                and type(r.get("current")) is int and type(r.get("total")) is int
                and r["current"] < r["total"]]
        budget = self.option("CrisisMaxRuns", 1)
        if (self.planned_crisis or not rows or not _needs_points(ledger) or not self.option("CrisisEnabled", True)
                or not self.option("NativeAutoBattle", True) or budget <= 0):
            return
        row = rows[0]
        if self.option("CrisisDifficulty", 2) != 2:
            self.accept("crisis", {"ok": True, "completed": False, "verified": False,
                                   "reason": "unsupported_crisis_difficulty", "row": row})
            return
        config = combat.CombatConfig(stage_id=STAGE, difficulty=2, progress_key=row["key"],
                                     max_fights=min(budget, row["total"] - row["current"]), resource_cap=budget)

        def recheck(device):
            recovery = self.recover("crisis_progress")
            if recovery.get("ok") is not True or recovery.get("final_page") != "world":
                raise _Stop("crisis_progress", recovery)
            fresh = self.observe_activity(claim=False, phase="crisis_progress")
            matches = [r for r in fresh["tasks"] if r["key"] == config.progress_key and r.get("verified") is True]
            if len(matches) != 1:
                raise ValueError("crisis_progress_row_missing")
            current = matches[0]
            period = _window(self.kind)[0]
            self.enter_crisis(config)
            return {"key": current["key"], "period": period, "current": current["current"],
                    "total": current["total"], "verified": True, "evidence": {"activity": fresh}}

        # Missing calibration is the native pending receipt, with no UI input.
        supported = combat.combat_capabilities(STAGE)["supported"]
        if supported:
            self.enter_crisis(config)
        report = self.dispatch("crisis", combat.run_combat, self.device, config, recheck_progress=recheck)
        self.accept("crisis", report)
        if supported:
            recovered = self.recover("crisis")
            if recovered.get("ok") is not True or recovered.get("final_page") != "world":
                raise _Stop("crisis_return", recovered)

    def pending(self):
        if self.final is None:
            return []
        return [copy.deepcopy(r) for r in self.final.get("pending", []) if r.get("status") != "claimed"]

    def requirements_next_run(self):
        deadlines = []
        outstanding = [r for r in self.results if r["task"] in self.required and not r["completed"]]
        for result in outstanding:
            if result["task"] == self.kind + "_activity":
                if (not _inventory(self.final) or self.final.get("read_ok") is not True
                        or any(r.get("status") in ("claimable", "unknown") for r in self.pending())):
                    return None
                for row in self.pending():
                    route = _route(row)
                    if route == "login":
                        deadlines.append(_window("daily")[1])
                    else:
                        receipt = self.receipts.get(route, {})
                        stamp = _future(receipt.get("next_run"))
                        if stamp is None and (route == "unsupported" or receipt.get("reason") in {
                                "resource_exhausted", "capture_calibration_required", "unknown_stage",
                                "unsupported_crisis_difficulty", "approach_calibration_required"}):
                            stamp = _window("daily")[1]
                        if stamp is None and ((route == "crisis" and (
                                not self.option("CrisisEnabled", True) or not self.option("NativeAutoBattle", True)
                                or self.option("CrisisMaxRuns", 1) <= 0))
                                or (route == "home_trade" and (not self.option("HomeTrade", True)
                                                             or self.option("MaxOrders", 8) <= 0))
                                or (route == "home_maintenance" and not self.option("HomeMaintenance", True))):
                            stamp = _window("daily")[1]
                        if stamp is None:
                            return None
                        deadlines.append(stamp)
            else:
                receipt = result["evidence"].get("actor", result["evidence"])
                stamp = (_future(receipt.get("next_run")) or _future(receipt.get("next_reset_at"))
                         or _future(receipt.get("next_check_at")))
                if stamp is None:
                    return None
                deadlines.append(stamp)
        return min(deadlines).isoformat() if deadlines else None

    def next_run(self):
        target = self.requirements_next_run()
        deadlines = [_future(target)] if _future(target) else []
        upkeep = [actor for actor in HOME_ACTOR_GROUPS if actor in self.required]
        if upkeep:
            retry = _now() + timedelta(minutes=self.option("RetryMinutes", 15))
            deadlines.extend(_future(self.receipts.get(actor, {}).get("next_run")) or retry for actor in upkeep)
            if target is None:
                deadlines.append(retry)
        return min(deadlines).isoformat() if deadlines else None

    def report(self, failure=None):
        verified = {r["task"] for r in self.results if r["completed"] and r["verified"]}
        complete = failure is None and set(self.required).issubset(verified)
        result = {"ok": failure is None, "completed": complete, "retryable": not complete,
                  "reason": "verified" if complete else "pending_requirements", "kind": self.kind,
                  "required": self.required, "results": self.results, "pending": self.pending(),
                  "initial_points": (self.initial or {}).get("points"),
                  "final_points": (self.final or {}).get("points"),
                  "activity_before": self.initial, "activity_after": self.final,
                  "recoveries": self.recoveries, "dispatches": self.dispatches}
        if not complete and failure is None:
            target = self.next_run()
            if target:
                result["next_run"] = target
        if failure is not None:
            result.update(reason=failure.receipt.get("reason", "action_unverified"),
                          action=failure.action, evidence=failure.receipt,
                          retryable=failure.receipt.get("retryable", False))
            for name in ("uncertain", "error_type"):
                if name in failure.receipt:
                    result[name] = failure.receipt[name]
        if self.metrics_errors:
            result["metrics_errors"] = self.metrics_errors
        return result

    @alasio_task("DailyRoutine")
    @alasio_task("WeeklyRoutine")
    def run(self):
        try:
            self.load_home_plan()
            self.load_native_plan()
            self.resume_native_attempt()
            for result in getattr(self.config, "routine_startup_results", []):
                task, receipt = result["task"], result["evidence"]
                self.dispatches.append({"task": task, "phase": "startup", "evidence": copy.deepcopy(receipt)})
                self.accept(task, receipt)
                if (task == "monthly_card" and self.kind == "daily" and self.option("MonthlyCard", True)
                        and task not in self.required):
                    self.required.append(task)
            # Production owns retained output before collect-all can consume it.
            actor_states = list(getattr(self.config, "routine_state", {}).items())
            actor_states.sort(key=lambda item: item[0] != "home_production")
            for actor, state in actor_states:
                if actor in HOME_ACTOR_GROUPS:
                    if not isinstance(state, dict):
                        raise _Stop(actor, {"ok": False, "reason": "invalid_actor_checkpoint"})
                    if (state.get("in_flight") is not None
                            or (actor == "home_production" and _production_collection_pending(state))):
                        if not self.home_policies[actor]["Enabled"]:
                            raise _Stop(actor, {"ok": False, "retryable": True,
                                                "reason": "actor_reconciliation_disabled", "progress": state})
                        self.home_upkeep(actor, reconcile=True)
                if actor in ("home_maintenance", "home_trade") and state.get("in_flight"):
                    setting = "HomeTrade" if actor == "home_trade" else "HomeMaintenance"
                    if not self.option(setting, True) or (actor == "home_trade" and self.option("MaxOrders", 8) <= 0):
                        raise _Stop(actor, {"ok": False, "retryable": True,
                                            "reason": "actor_reconciliation_disabled", "progress": state})
                    self.home(actor)
            recovery = self.recover("startup")
            if recovery.get("ok") is not True or recovery.get("final_page") != "world":
                raise _Stop("startup_recovery", recovery)
            self.initial = self.observe_activity(phase="before")
            if self.option("MailRewards", True):
                self.accept("mail_rewards", self.dispatch("mail_rewards", run_mail_rewards, self.device))
            if self.option("SignIn", True) and not self.cached_signin():
                signin = self.accept("sign_in", self.dispatch("sign_in", run_daily_sign_in, self.device))
                if _signin_available(signin):
                    self.put("sign_in", signin, completed=True, verified=True,
                             scope="available_signin_rewards")
            if callable(self.monthly) and "monthly_card" not in self.receipts:
                monthly = self.accept("monthly_card", self.dispatch("monthly_card", self.monthly, self.device))
                if self.kind == "daily" and monthly.get("handled") is not False:
                    self.required.append("monthly_card")
            needed = {_route(r) for r in self.initial.get("tasks", [])
                      if r.get("status") in PENDING and r.get("current", 0) < r.get("total", 0)}
            if (self.option("HomeMaintenance", True) and "home_maintenance" not in self.receipts
                    and (self.kind == "daily" or (_needs_points(self.initial) and "home_maintenance" in needed))):
                self.home("home_maintenance")
            if self.kind == "daily":
                for actor, policy in self.home_policies.items():
                    if policy["Enabled"] and actor not in self.receipts:
                        self.home_upkeep(actor)
            if (self.option("HomeTrade", True) and "home_trade" not in self.receipts
                    and (self.kind == "daily" or (_needs_points(self.initial) and "home_trade" in needed))):
                self.home("home_trade")
            self.run_native_plan()
            dispatch = self.observe_activity(phase="before_combat") if _needs_points(self.initial) else self.initial
            self.crisis(dispatch)
            # Shared/free tasks and rewards are swept after all dispatched work.
            if self.option("BattlePass", True):
                battle_pass = self.accept("battle_pass", self.dispatch("battle_pass", run_battle_pass, self.device))
                self.put("battle_pass_collect", battle_pass,
                         completed=(battle_pass.get("ok") is True and battle_pass.get("exhausted") is True
                                    and battle_pass.get("claim_requested") is True
                                    and battle_pass.get("final_page") == "world"),
                         scope="currently_available_shared_tasks_and_rewards")
            self.final = self.observe_activity(phase="after")
            activity_complete = _activity_done(self.final)
            self.put(self.kind + "_activity", self.final, completed=activity_complete,
                     verified=activity_complete or _inventory(self.final))
            return self.report()
        except _Stop as exc:
            if not any(result["task"] == exc.action for result in self.results):
                self.put(exc.action, exc.receipt, completed=False)
            return self.report(exc)
