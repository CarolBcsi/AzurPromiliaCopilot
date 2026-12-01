"""Planning and checkpoint contract tests. No device or ADB access."""

import copy
import inspect
import json
import os
from dataclasses import FrozenInstanceError, asdict
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from module import home_food as food


def policy(**changes):
    return food.FoodConfig(**{"max_batch": 20, **changes})


def test_conservative_config_is_json_native_and_immutable():
    config = food.FoodConfig()
    assert asdict(config) == {
        "automatic_refill": False, "target_ratio": 0.8, "target_satiety": None,
        "food_reserve_per_item": 0, "allowed_items": ("bread",), "max_stack": 100,
        "max_units": 20, "max_batch": 1, "max_actions": 1}
    json.dumps(asdict(config), allow_nan=False)
    with pytest.raises(FrozenInstanceError):
        config.automatic_refill = True


@pytest.mark.parametrize("field,value", [
    ("automatic_refill", 1), ("automatic_refill", "false"), ("automatic_refill", None),
    ("target_ratio", True), ("target_ratio", "0.8"), ("target_ratio", None),
    ("target_ratio", -0.1), ("target_ratio", 1.01), ("target_ratio", float("nan")),
    ("target_ratio", float("inf")), ("target_ratio", float("-inf")),
    ("food_reserve_per_item", -1), ("food_reserve_per_item", True),
    ("food_reserve_per_item", 1.0), ("max_batch", 0), ("max_batch", -1),
    ("max_batch", True), ("max_batch", 2.5), ("max_actions", 0),
    ("max_actions", True), ("max_actions", "1"),
    ("max_stack", -1), ("max_stack", True), ("max_units", -1), ("max_units", 1.5),
    ("target_satiety", -1), ("target_satiety", True), ("target_satiety", 500.0),
    ("target_satiety", "500"), ("target_satiety", float("nan")),
    ("allowed_items", []), ("allowed_items", ()), ("allowed_items", ("bread", "bread")),
    ("allowed_items", ("unknown",)),
])
def test_invalid_config(field, value):
    with pytest.raises(ValueError, match=field):
        food.FoodConfig(**{field: value})


@pytest.mark.parametrize("counter", [None, [], {}, "25/11800", [25], [1, 2, 3],
                                     [True, 100], [1, False], [1.0, 100], [1, 0],
                                     [-1, 10], [11, 10], [float("nan"), 100]])
def test_unknown_or_invalid_food_stock_never_becomes_zero_inventory(counter):
    assert food.FoodStock.from_counter(counter) is None


def test_food_stock_accepts_native_home_counter():
    assert food.FoodStock.from_counter([25, 11800]) == food.FoodStock(25, 11800)
    assert food.FoodStock.from_counter((0, 100)) == food.FoodStock(0, 100)


@pytest.mark.parametrize("ratio,capacity,target", [(0, 100, 0), (1, 100, 100),
                                                  (0.8, 11800, 9440), (0.8, 101, 81),
                                                  (0.07, 100, 7)])
def test_target_rounding(ratio, capacity, target):
    assert food.FoodStock(0, capacity).target(policy(target_ratio=ratio)) == target


@pytest.mark.parametrize("absolute,capacity,expected", [(500, 12400, 500), (500, 100, 100),
                                                       (0, 12400, 0), (12400, 12400, 12400),
                                                       (None, 12400, 9920)])
def test_absolute_target_overrides_ratio_and_clamps_to_capacity(absolute, capacity, expected):
    config = food.FoodConfig(target_satiety=absolute)
    assert food.FoodStock(0, capacity).target(config) == expected


def test_bohr_home_food_contract_mapping():
    config = food.FoodConfig(automatic_refill=True, target_satiety=500,
                             food_reserve_per_item=0, max_units=100, max_stack=100,
                             allowed_items=("bread",), max_actions=1)
    assert config.automatic_refill and config.target_satiety == 500
    assert config.food_reserve_per_item == 0 and config.max_units == config.max_stack == 100
    assert config.allowed_items == ("bread",) and config.max_actions == 1
    assert food.FoodStock(175, 12400).target(config) == 500
    assert food.feeding_quantity(food.FoodStock(500, 12400), owned=1,
                                 food_per_item=25, config=config) == 0


@pytest.mark.parametrize("current,capacity,owned,value,changes,expected", [
    (0, 100, 8, 10, {}, 8),
    (0, 100, 20, 10, {}, 0),
    (0, 100, 3, 10, {"max_batch": 2}, 3),
    (0, 100, 3, 10, {}, 3),
    (0, 100, 3, 10, {"food_reserve_per_item": 3}, 0),
    (0, 100, 3, 10, {"food_reserve_per_item": 1}, 0),
    (0, 100, 1, 10, {"food_reserve_per_item": 0}, 1),
    (80, 100, 20, 10, {}, 0),
    (79, 100, 2, 10, {}, 2),
    (75, 100, 20, 30, {}, 0),
    (0, 100, 20, 30, {"target_ratio": 1}, 0),
    (100, 100, 20, 10, {}, 0),
    (0, 100, 20, 10, {"target_ratio": 0}, 0),
    (25, 12400, 21, 25, {}, 0),
    (25, 12400, 21, 25, {"max_units": 100}, 21),
    (25, 12400, 21, 25, {"max_units": 100, "max_stack": 20}, 0),
])
def test_feeding_bound(current, capacity, owned, value, changes, expected):
    assert food.feeding_quantity(food.FoodStock(current, capacity), owned=owned,
                                 food_per_item=value, config=policy(**changes)) == expected


@pytest.mark.parametrize("field,value", [("owned", None), ("owned", -1), ("owned", True),
                                        ("owned", "20"), ("food_per_item", None),
                                        ("food_per_item", 0), ("food_per_item", -1),
                                        ("food_per_item", True), ("food_per_item", 1.5)])
def test_feeding_requires_known_integer_quantity_and_value(field, value):
    args = {"owned": 20, "food_per_item": 10, "config": policy(), field: value}
    assert food.feeding_quantity(food.FoodStock(0, 100), **args) == 0


def test_unknown_stock_does_not_authorize_feeding():
    assert food.feeding_quantity(None, owned=20, food_per_item=10, config=policy()) == 0


def test_planning_is_not_an_enable_flag_or_claim_of_ui_support():
    for enabled in (False, True):
        config = policy(automatic_refill=enabled)
        assert food.feeding_quantity(food.FoodStock(0, 100), owned=8,
                                     food_per_item=10, config=config) == 8


def test_cooking_uses_every_ingredient_and_individual_reserve():
    owned, costs = {"grain": 20, "fruit": 7}, {"grain": 3, "fruit": 2}
    before = copy.deepcopy((owned, costs))
    assert food.cooking_quantity(requested=20, owned=owned, costs=costs,
                                 config=policy(food_reserve_per_item=1)) == 3
    assert food.cooking_quantity(requested=2, owned=owned, costs=costs, config=policy()) == 2
    assert food.cooking_quantity(requested=20, owned=owned, costs=costs,
                                 config=policy(max_batch=1)) == 1
    assert (owned, costs) == before


@pytest.mark.parametrize("changes", [
    {"requested": True}, {"requested": -1}, {"requested": 0}, {"requested": 1.5},
    {"owned": None}, {"owned": {}}, {"owned": {"grain": 20}},
    {"owned": {"grain": 20, "fruit": None}}, {"owned": {"grain": 20, "fruit": True}},
    {"owned": {"grain": 20, "fruit": 1}}, {"costs": None}, {"costs": {}},
    {"costs": {"grain": 0}}, {"costs": {"grain": -1}}, {"costs": {"grain": True}},
    {"costs": {"grain": 1.0}}, {"costs": {"": 1}}, {"costs": {"grain": 1, "missing": 1}},
])
def test_cooking_never_invents_stock_or_costs(changes):
    args = {"requested": 20, "owned": {"grain": 20, "fruit": 7},
            "costs": {"grain": 3, "fruit": 2}, "config": policy(), **changes}
    assert food.cooking_quantity(**args) == 0


def proposal(**changes):
    return {"kind": "feed", "key": "bread", "quantity": 1,
            "owned_before": {"bread": 10}, "consumed": {"bread": 1}, **changes}


def state(**changes):
    return {"version": 1, "task": "home_food", "serial": "offline", "in_flight": None, **changes}


def test_intent_is_json_native_and_durable_before_prepare_returns():
    saved = []
    journal = food.FoodJournal("offline", checkpoint=lambda value: saved.append(json.dumps(value)))
    journal.prepare(**proposal())
    assert json.loads(saved[0]) == journal.progress
    assert journal.progress["in_flight"]["receipt_seen"] is False


def test_checkpoint_is_mandatory_even_for_one_owned_item():
    journal = food.FoodJournal("offline")
    with pytest.raises(RuntimeError, match="checkpoint_required"):
        journal.prepare(**proposal())
    assert journal.progress["in_flight"] is None


def test_noncallable_checkpoint_is_rejected():
    journal = food.FoodJournal("offline", checkpoint=True)
    with pytest.raises(TypeError, match="checkpoint_required"):
        journal.prepare(**proposal())
    assert journal.progress["in_flight"] is None


def test_async_callback_cannot_look_like_a_durable_save():
    async def save(value):
        pass

    journal = food.FoodJournal("offline", checkpoint=save)
    with pytest.raises(TypeError, match="checkpoint_must_be_synchronous"):
        journal.prepare(**proposal())
    assert journal.progress["in_flight"] is None


def test_callable_returning_coroutine_cannot_look_like_a_durable_save():
    async def save(value):
        pass

    journal = food.FoodJournal("offline", checkpoint=lambda value: save(value))
    with pytest.raises(RuntimeError, match="checkpoint_error"):
        journal.prepare(**proposal())
    assert journal.progress["in_flight"] is not None


def test_explicit_checkpoint_rejection_preserves_intent():
    journal = food.FoodJournal("offline", checkpoint=lambda _: False)
    with pytest.raises(RuntimeError, match="checkpoint_error"):
        journal.prepare(**proposal())
    assert journal.progress["in_flight"] is not None


def test_failed_checkpoint_preserves_uncertain_intent_and_never_retries():
    saved = []

    def fail(value):
        saved.append(value)
        raise OSError("save acknowledgement lost")

    journal = food.FoodJournal("offline", checkpoint=fail)
    with pytest.raises(RuntimeError, match="checkpoint_error"):
        journal.prepare(**proposal())
    assert journal.progress == saved[0]
    with pytest.raises(RuntimeError, match="requires_reconciliation"):
        journal.prepare(**proposal())
    assert len(saved) == 1


def test_resume_preserves_uncertain_intent_without_consuming_again():
    saved = []
    first = food.FoodJournal("offline", checkpoint=saved.append)
    first.prepare(**proposal())
    restored = food.FoodJournal("offline", progress=json.loads(json.dumps(saved[0])), checkpoint=saved.append)
    with pytest.raises(RuntimeError, match="requires_reconciliation"):
        restored.prepare(**proposal())
    assert len(saved) == 1


def test_caller_and_callback_cannot_mutate_the_journal():
    original, intent = state(), proposal()

    def mutate(value):
        value["in_flight"] = None

    journal = food.FoodJournal("offline", progress=original, checkpoint=mutate)
    journal.prepare(**intent)
    intent["consumed"]["bread"] = 999
    assert journal.progress["in_flight"]["consumed"] == {"bread": 1}
    assert original == state()


@pytest.mark.parametrize("progress", [[], {}, state(version=True), state(version=2),
                                      state(serial="other"), state(task="home_trade"),
                                      state(in_flight={}), state(in_flight={**proposal(), "receipt_seen": True}),
                                      state(unexpected=object()), state(unexpected=float("nan"))])
def test_invalid_checkpoints_are_not_discarded(progress):
    with pytest.raises(ValueError, match="invalid_checkpoint"):
        food.FoodJournal("offline", progress=progress)


@pytest.mark.parametrize("changes", [
    {"kind": "purchase"}, {"kind": "collect"}, {"key": " "}, {"quantity": True},
    {"quantity": 0}, {"consumed": {}}, {"consumed": {"bread": 0}},
    {"consumed": {"bread": 11}}, {"consumed": {"bread": True}},
    {"owned_before": {"bread": None}}, {"owned_before": {"other": 10}},
])
def test_invalid_intent_cannot_reach_checkpoint(changes):
    saved = []
    journal = food.FoodJournal("offline", checkpoint=saved.append)
    with pytest.raises(ValueError, match="invalid_intent"):
        journal.prepare(**proposal(**changes))
    assert saved == [] and journal.progress["in_flight"] is None


def test_no_process_device_shared_config_or_shared_actor_dependency():
    source = inspect.getsource(food)
    for dependency in ("subprocess", "module.device", "module.home_tasks", "module.routine", "module.config"):
        assert dependency not in source


class Replay:
    serial = "offline"

    def __init__(self, observations, *, tap_error=False):
        self.observations = iter(copy.deepcopy(observations))
        self.taps = []
        self.tap_error = tap_error

    def screenshot(self):
        value = next(self.observations)
        if isinstance(value, Exception):
            raise value
        return value

    def tap(self, *xy):
        self.taps.append(xy)
        if self.tap_error:
            raise RuntimeError("delivery uncertain")


def table(*, fed=False, current=None, owned=21):
    items = [] if fed else [{"key": "bread", "owned": owned, "food_per_item": 25,
                            "slot": 0, "xy": [153, 614], "verified": True}]
    items.append({"key": "apple", "owned": 454, "food_per_item": 1,
                  "slot": len(items), "xy": [153+119*len(items), 614], "verified": True})
    return {"page": "home_food", "reason": "matched", "close_visible": True,
            "food": [current if current is not None else (550 if fed else 25), 12400],
            "items": items, "inventory_verified": True, "issues": []}


def twice(*observations):
    return [copy.deepcopy(obs) for obs in observations for _ in range(2)]


def run(monkeypatch, observations, **kwargs):
    monkeypatch.setattr(food, "detect_food", lambda obs: obs)
    device = kwargs.pop("device", None) or Replay(observations)
    kwargs.setdefault("config", food.FoodConfig(automatic_refill=True, max_units=100))
    kwargs.setdefault("return_world", False)
    result = food.run_home_food(device, sleep=lambda _: None,
                                now=lambda: datetime(2026, 12, 1, tzinfo=UTC), **kwargs)
    json.dumps(result, allow_nan=False)
    return result, device


def test_whole_stack_replay_saves_before_input_and_never_taps_shifted_fruit(monkeypatch):
    saved = []
    device = Replay(twice(table(), table(), table(fed=True)))
    tap = device.tap

    def check(*xy):
        assert saved[-1]["in_flight"]["quantity"] == 21
        assert saved[-1]["in_flight"]["before"]["food"] == [25, 12400]
        tap(*xy)

    device.tap = check
    result, device = run(monkeypatch, [], device=device, checkpoint=saved.append)
    assert result["ok"] and result["status"] == "pending" and not result["completed"]
    assert device.taps == [(153, 614)]
    assert result["food"]["units_fed"] == 21 and result["food"]["current"] == 550
    assert result["progress"]["in_flight"] is None
    assert saved[-1]["last_receipt"]["quantity"] == 21


@pytest.mark.parametrize("config", [food.FoodConfig(), food.FoodConfig(automatic_refill=True),
                                     food.FoodConfig(automatic_refill=True, max_units=100,
                                                     food_reserve_per_item=1)])
def test_default_disabled_budget_and_positive_reserve_each_prevent_whole_stack(monkeypatch, config):
    result, device = run(monkeypatch, twice(table()), config=config)
    assert result["ok"] and not result["completed"] and device.taps == []


def test_changed_pre_input_frames_never_consume(monkeypatch):
    result, device = run(monkeypatch, twice(table(), table(owned=20)), checkpoint=lambda _: None)
    assert result["reason"] == "food_changed_before_input" and device.taps == []


def test_one_fresh_frame_cannot_authorize_consumption(monkeypatch):
    result, device = run(monkeypatch, twice(table()) + [table(), OSError("capture failed")],
                         checkpoint=lambda _: None)
    assert result["reason"] == "screenshot_error" and device.taps == []


def test_runner_requires_durable_checkpoint_before_input(monkeypatch):
    result, device = run(monkeypatch, twice(table(), table()))
    assert result["reason"] == "checkpoint_required" and device.taps == []


@pytest.mark.parametrize("max_units,max_stack", [(0, 0), (0, 100), (100, 0)])
def test_zero_budget_disables_before_screenshots_or_navigation(monkeypatch, max_units, max_stack):
    config = food.FoodConfig(automatic_refill=True, target_satiety=500,
                             max_units=max_units, max_stack=max_stack)
    result, device = run(monkeypatch, [], config=config, return_world=True)
    assert result["ok"] and result["status"] == "disabled" and result["disabled"]
    assert not result["completed"] and not result["verified"] and not result["retryable"]
    assert result["reason"] == "food_budget_disabled" and result["next_run"] is None
    assert device.taps == [] and result["evidence"] == {"states": [], "actions": []}


def test_zero_budget_keeps_unresolved_intent_without_input(monkeypatch):
    flight = {**proposal(), "receipt_seen": False}
    original = state(in_flight=flight)
    result, device = run(monkeypatch, [], progress=original,
                         config=food.FoodConfig(automatic_refill=True, max_units=0, max_stack=0))
    assert result["reason"] == "uncertain_action_requires_reconciliation"
    assert result["progress"] == original and device.taps == []
    assert result["evidence"] == {"states": [], "actions": []}


def test_absolute_target_drives_runner_completion(monkeypatch):
    result, device = run(monkeypatch, twice(table(current=500, owned=1)),
                         config=food.FoodConfig(automatic_refill=True, target_satiety=500,
                                                max_units=100, max_stack=100))
    assert result["completed"] and result["food"]["target"] == 500
    assert result["pending"] == [] and device.taps == []


def test_runner_checkpoint_failure_prevents_input(monkeypatch):
    def fail(_):
        raise OSError("disk error")

    result, device = run(monkeypatch, twice(table(), table()), checkpoint=fail)
    assert result["reason"] == "checkpoint_error" and device.taps == []
    assert result["progress"]["in_flight"] is not None


def test_slow_checkpoint_invalidates_old_frames_before_input(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(food.time, "monotonic", lambda: clock[0])

    def save(_):
        clock[0] += 11

    result, device = run(monkeypatch, twice(table(), table()), checkpoint=save)
    assert result["reason"] == "stale_source" and device.taps == []
    assert result["progress"]["in_flight"] is not None


def test_checkpoint_failure_after_feed_preserves_reconciliation(monkeypatch):
    saved = []

    def save(value):
        saved.append(value)
        if value["in_flight"] is None:
            raise OSError("save acknowledgement lost")

    result, device = run(monkeypatch, twice(table(), table(), table(fed=True)), checkpoint=save)
    assert result["reason"] == "checkpoint_error" and len(device.taps) == 1
    assert result["progress"]["in_flight"] == saved[0]["in_flight"]
    resumed, retry = run(monkeypatch, twice(table(fed=True)), progress=result["progress"],
                         checkpoint=lambda _: None)
    assert resumed["ok"] and retry.taps == []


def test_whole_stack_respects_remaining_run_budget():
    config = policy(max_units=20)
    stock = food.FoodStock(25, 12400)
    assert food.feeding_quantity(stock, owned=12, food_per_item=25, config=config, remaining_units=8) == 0
    assert food.feeding_quantity(stock, owned=8, food_per_item=25, config=config, remaining_units=8) == 8


def test_world_menu_hub_table_and_verified_return(monkeypatch):
    world = {"page": "world", "reason": "matched"}
    menu = {"page": "main_menu", "reason": "matched", "home_entry": True, "close_visible": True}
    hub = {"page": "home_hub", "reason": "matched", "food_entry": True, "close_visible": True,
           "food": [150, 12400]}
    pending = table(fed=True, current=150)
    result, device = run(monkeypatch, twice(world, menu, hub, pending, hub, menu, world),
                         return_world=True)
    assert result["ok"] and result["final_page"] == "world"
    assert device.taps == [(60, 46), (373, 648), (859, 625), (1237, 36), (1237, 36), (1237, 36)]
    assert result["fed"] == []


def test_live_one_bread_plan_does_not_invent_full_target_refill(monkeypatch):
    before, after = table(current=150, owned=1), table(fed=True, current=175)
    result, device = run(monkeypatch, twice(before, before, after),
                         config=food.FoodConfig(automatic_refill=True), checkpoint=lambda _: None)
    assert result["ok"] and not result["completed"] and result["food"]["units_fed"] == 1
    assert result["food"]["target"] == 9920 and device.taps == [(153, 614)]


def test_one_bread_live_policy_reports_shortage_not_missing_cooking(monkeypatch):
    config = food.FoodConfig(automatic_refill=True, max_units=1, max_actions=1, target_ratio=0.05)
    before, after = table(current=150, owned=1), table(fed=True, current=175)
    saved = []
    result, device = run(monkeypatch, twice(before, before, after), config=config, checkpoint=saved.append)
    assert result["ok"] and result["status"] == "pending" and result["retryable"]
    assert result["food"]["target"] == 620 and result["food"]["units_fed"] == 1
    assert result["food"]["production_dependency"] == "home_production"
    assert result["pending"] == [{"task": "feeding", "reason": "insufficient_eligible_food",
                                  "dependency": "home_production"}]
    assert result["deferred"] == [] and result["cooked"] == []
    assert device.taps == [(153, 614)] and saved[-1]["last_receipt"]["quantity"] == 1
    snapshot = copy.deepcopy(saved[-1])
    again, second = run(monkeypatch, twice(after), config=config,
                        progress=snapshot, checkpoint=saved.append)
    assert again["ok"] and not again["completed"] and second.taps == []
    assert again["fed"] == [] and again["food"]["units_fed"] == 0
    assert again["progress"] == snapshot and snapshot == saved[-1]


@pytest.mark.parametrize("max_units,max_actions", [(2, 3), (100, 1)])
def test_second_whole_stack_never_exceeds_pass_units_or_action_budget(monkeypatch, max_units, max_actions):
    before, after = table(current=150, owned=1), table(fed=True, current=175)
    for obs in (before, after):
        obs["items"][-1].update(key="green_fruit", owned=2)
    config = food.FoodConfig(automatic_refill=True, allowed_items=("bread", "green_fruit"),
                             max_units=max_units, max_actions=max_actions)
    result, device = run(monkeypatch, twice(before, before, after), config=config, checkpoint=lambda _: None)
    assert result["ok"] and not result["completed"]
    assert device.taps == [(153, 614)] and result["food"]["units_fed"] == 1
    assert result["after"]["items"][0]["owned"] == 2
    assert result["deferred"] == []


def test_reconciled_intent_charges_budget_before_any_new_stack(monkeypatch):
    before, after = table(current=150, owned=1), table(fed=True, current=175)
    for obs in (before, after):
        obs["items"][-1].update(key="green_fruit", owned=2)
    config = food.FoodConfig(automatic_refill=True, allowed_items=("bread", "green_fruit"),
                             max_units=2, max_actions=3)
    saved = []
    device = Replay(twice(before, before), tap_error=True)
    result, _ = run(monkeypatch, [], device=device, config=config, checkpoint=saved.append)
    assert result["reason"] == "tap_error"
    resumed, retry = run(monkeypatch, twice(after), config=config,
                         progress=saved[-1], checkpoint=saved.append)
    assert resumed["ok"] and retry.taps == []
    assert resumed["food"]["units_fed"] == 1 and resumed["progress"]["in_flight"] is None


def test_sufficient_food_does_not_defer_external_production(monkeypatch):
    result, device = run(monkeypatch, twice(table(fed=True, current=9920)))
    assert result["completed"] and result["pending"] == result["deferred"] == []
    assert device.taps == []


@pytest.mark.parametrize("before", [{}, {**table(), "items": None}, {**table(), "items": [{}]},
                                    {**table(), "food": [True, 12400]}])
def test_bad_saved_preconditions_stop_before_any_input(monkeypatch, before):
    flight = {**proposal(quantity=21, owned_before={"bread": 21}, consumed={"bread": 21}),
              "receipt_seen": False, "before": before}
    result, device = run(monkeypatch, [], progress=state(in_flight=flight))
    assert result["reason"] == "invalid_checkpoint" and device.taps == []


def test_non_json_checkpoint_returns_serializable_failure(monkeypatch):
    result, device = run(monkeypatch, [], progress=state(extra=float("nan")))
    assert result["reason"] == "invalid_checkpoint" and result["progress_unserializable"]
    assert device.taps == []


def test_lost_tap_ack_can_only_reconcile_not_repeat(monkeypatch):
    device = Replay(twice(table(), table()), tap_error=True)
    saved = []
    result, device = run(monkeypatch, [], device=device, checkpoint=saved.append)
    assert result["reason"] == "tap_error" and len(device.taps) == 1
    resumed, retry = run(monkeypatch, twice(table(fed=True)), progress=saved[-1], checkpoint=saved.append)
    assert resumed["ok"] and len(resumed["fed"]) == 1 and retry.taps == []
    assert resumed["progress"]["in_flight"] is None


@pytest.mark.parametrize("after", [table(), table(current=550), table(fed=True, current=549)])
def test_inventory_removal_and_exact_satiety_delta_both_required(monkeypatch, after):
    result, device = run(monkeypatch, twice(table(), table(), after)+[after]*20, checkpoint=lambda _: None)
    assert result["reason"] == "uncertain_action_requires_reconciliation"
    assert len(device.taps) == 1 and result["progress"]["in_flight"] is not None


def test_stable_unreadable_after_pair_waits_for_two_verified_frames(monkeypatch):
    after = table(fed=True)
    unreadable = copy.deepcopy(after)
    unreadable["items"][0].update(owned=None, verified=False)
    unreadable["inventory_verified"] = False
    result, device = run(monkeypatch, twice(table(), table(), unreadable, after), checkpoint=lambda _: None)
    assert result["ok"] and result["after"] == after
    assert result["progress"]["in_flight"] is None and device.taps == [(153, 614)]


def test_reconcile_postcondition_poll_is_bounded_and_keeps_intent(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(food.time, "monotonic", lambda: clock[0])
    before = table()
    flight = {**proposal(quantity=21, owned_before={"bread": 21}, consumed={"bread": 21}),
              "receipt_seen": False, "before": before}
    unchanged = table(fed=True, current=549)
    device = Replay([unchanged]*100)
    capture = device.screenshot

    def slow_capture():
        clock[0] += 2
        return capture()

    device.screenshot = slow_capture
    original = state(in_flight=flight)
    result, device = run(monkeypatch, [], device=device, progress=original, checkpoint=lambda _: None)
    assert result["reason"] == "uncertain_action_requires_reconciliation"
    assert result["progress"] == original and device.taps == []
    assert len(result["evidence"]["states"]) <= 7


def test_counter_fallback_requires_two_equal_reads_and_no_clipped_digits(monkeypatch):
    rgb = np.zeros((720, 1280, 3), dtype=np.uint8)
    for values, expected in (([None, "456", "456"], 456), ([None, "456", "458"], None),
                             ([None, "456", None], None), (["1234"], 1234)):
        replies = iter(values)
        monkeypatch.setattr(food, "_line", lambda *args, replies=replies: next(replies))
        assert food._owned_count(rgb, 224) == expected
    rgb[656, 234] = 255
    monkeypatch.setattr(food, "_line", lambda *args: None)
    assert food._owned_count(rgb, 224) is None


def test_unknown_overlay_never_confirmed(monkeypatch):
    unknown = {"page": "unknown", "reason": "unrecognized"}
    result, device = run(monkeypatch, twice(table(), table()) + [unknown]*20, checkpoint=lambda _: None)
    assert result["reason"] == "unconfirmed_page" and device.taps == [(153, 614)]


STORE = Path(os.environ.get("APC_CAPTURE_STORE", Path(__file__).resolve().parents[2] / "state/script-assets"))


def capture(name):
    import hashlib

    path = STORE / "captures" / (name + ".json")
    if not path.exists():
        pytest.skip("Private capture store unavailable")
    meta = json.loads(path.read_text())
    data = (STORE / meta["original"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == meta["sha256"]
    with Image.open(STORE / meta["original"]) as image:
        return np.array(image.convert("RGB"))


@pytest.fixture(scope="module")
def actual():
    from module.ocr import OCRUnavailableError, verify_models

    try:
        verify_models()
    except OCRUnavailableError:
        pytest.skip("Pinned OCR is not installed")
    return {name: food.detect_food(capture(name)) for name in (
        "food_hub_before_1796100806386", "food_panel_entry_1796100855889",
        "food_panel_ready_1796100899757", "food_bread_select_1796100950940",
        "food_after_hub_1796101021319")}


def test_actual_loading_is_not_table_ready(actual):
    assert actual["food_panel_entry_1796100855889"]["page"] == "unknown"
    assert actual["food_hub_before_1796100806386"]["food"] == [25, 12400]


def test_actual_item_identity_and_count_follow_shifted_cards(actual):
    before = actual["food_panel_ready_1796100899757"]
    after = actual["food_bread_select_1796100950940"]
    assert before["inventory_verified"] and after["inventory_verified"]
    assert [(row["key"], row["owned"], row["food_per_item"]) for row in before["items"]] == [
        ("bread", 21, 25), ("red_mushroom", 81, 1), ("blueberry", 428, 1),
        ("green_fruit", 2, 1), ("apple", 454, 1)]
    assert after["food"] == [550, 12400]
    assert after["items"][0]["key"] == "red_mushroom" and after["items"][0]["xy"] == [153, 614]
    assert actual["food_after_hub_1796101021319"]["food"] == [550, 12400]


def test_actual_feed_replay(monkeypatch, actual):
    before, after = actual["food_panel_ready_1796100899757"], actual["food_bread_select_1796100950940"]
    result, device = run(monkeypatch, twice(before, before, after), checkpoint=lambda _: None)
    assert result["ok"] and result["food"]["units_fed"] == 21
    assert device.taps == [(153, 614)]


@pytest.mark.parametrize("transform", [lambda a: (a*.5).astype(np.uint8), lambda a: a[:, ::-1],
                                       lambda a: a[::2, ::2], lambda a: (a*.8).astype(np.uint8)])
def test_dimmed_mirrored_wrong_size_never_authorize(transform):
    assert food.detect_food(transform(capture("food_panel_ready_1796100899757")))["page"] == "unknown"


def test_moving_world_background_is_not_part_of_food_identity():
    rgb = capture("food_panel_ready_1796100899757")
    before = food.detect_food(rgb)
    rgb[190:360, 200:1100] = [20, 90, 160]
    assert food.detect_food(rgb) == before


def test_page_title_and_control_glyph_are_both_required(monkeypatch):
    rgb = capture("food_panel_ready_1796100899757")
    original = food._line

    def wrong_title(image, box):
        return "unrelated" if box == (50, 96, 158, 130) else original(image, box)

    monkeypatch.setattr(food, "_line", wrong_title)
    assert food.detect_food(rgb)["page"] == "unknown"
    monkeypatch.setattr(food, "_line", original)
    rgb[20:55, 1220:1256] = 0
    assert food.detect_food(rgb)["page"] == "unknown"
