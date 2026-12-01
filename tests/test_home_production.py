"""Offline production replay and immutable-frame tests; no device/ADB access."""

import copy
import hashlib
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest
from PIL import Image

from module import home_production as production

NOW = datetime(2026, 12, 1, 13, tzinfo=UTC)
ROOT = Path(__file__).resolve().parents[1]
STORE = Path(os.environ.get("APC_CAPTURE_STORE", ROOT.parent / "state/script-assets"))
BUILDINGS = "3568c2185afe8ea477696e610f20ec92ef23a2b3a2463b4a29a0bd6481f9938e"
COOKING = "983b1f21612420759deb19710dec7031ee707d4f4b45a4bbcaa64aa223346a97"
DEBITED = "6dee6afd58773fddaf23ec40483cb598c840eff8624b43bd74822c03bc9b66e0"
FINISHED = "327b4420160fd26035c1134734b51807561efb707e96941e8e0ed224bd29a256"
COLLECTING = "25cdc819564d7685bfc5da3e402a662aa8ee33482e2b7a8018549f386fe93a67"
COLLECTED = "adc117a4f2bcd45a81c7a19c5dfce6daf9d0131869856267384433360b985714"
LIVE_READY = "9b4900bf9fc08353d6e3da5d2b0058971a5f2a511200a66b606507f7bc534a32"


class Replay:
    serial = "offline"

    def __init__(self, observations, *, tap_error=False):
        self.observations = iter(copy.deepcopy(observations))
        self.taps = []
        self.tap_error = tap_error

    def screenshot(self):
        obs = next(self.observations)
        if isinstance(obs, Exception):
            raise obs
        return obs

    def tap(self, *xy):
        self.taps.append(xy)
        if self.tap_error is True or self.tap_error == len(self.taps):
            raise RuntimeError("delivery uncertain")


def page(name, **kwargs):
    return {"page": name, "reason": "matched", **kwargs}


def cooking(**kwargs):
    return page("production_cooking", recipe=production.BISCUIT, recipe_verified=True,
                quantity=1, materials=[{"key": "biscuit_material", "owned": 9, "required": 4}],
                owned_product=0, queues=[{"slot": i, "status": "idle"} for i in range(1, 5)],
                duration_seconds=6, queue_verified=True, start_visible=True) | kwargs


def ready(*, wheat=5, stock=0, collect_visible=True):
    obs = cooking(materials=[{"key": "biscuit_material", "owned": wheat, "required": 4}], owned_product=stock)
    obs["queues"][0] = {"slot": 1, "status": "ready", "recipe": production.BISCUIT,
                        "count": [1, 1], "collect_visible": collect_visible}
    return obs


def idle(*, wheat=5, stock=0):
    return cooking(materials=[{"key": "biscuit_material", "owned": wheat, "required": 4}], owned_product=stock)


def settings(*, quantity=1, **kwargs):
    return {"queues": [{"building": "cooking", "recipe": production.BISCUIT, "quantity": quantity}],
            "material_reserve": 0, "max_material": 4, "max_output": 1, **kwargs}


def state(**kwargs):
    return {"version": 1, "task": "home_production", "serial": "offline",
            "in_flight": None, "jobs": [], "next_run": None, **kwargs}


def twice(*observations):
    return [copy.deepcopy(obs) for obs in observations for _ in range(2)]


def run(monkeypatch, observations, *, device=None, **kwargs):
    monkeypatch.setattr(production, "detect_production", lambda obs: obs)
    device = device or Replay(observations)
    result = production.run_home_production(device, now=lambda: NOW, sleep=lambda _: None, **kwargs)
    json.dumps(result, allow_nan=False)
    return result, device


def capture(digest):
    path = STORE / "originals" / (digest + ".png")
    if not path.is_file():
        pytest.skip("private immutable capture unavailable")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB"))


def test_observed_entry_chain_and_verified_cycle(monkeypatch):
    saved = []
    result, device = run(monkeypatch, twice(page("world"), page("main_menu", home_entry=True),
                         page("home_hub"), page("production_buildings"), cooking(),
                         idle(), ready(), ready(stock=1, collect_visible=False), idle(stock=1)),
                         settings=settings(), checkpoint=saved.append)
    assert device.taps == [(60, 46), (373, 648), (175, 430), (540, 515), production.START, production.COLLECT]
    assert result["ok"] and result["status"] == "completed" and result["verified"] and result["completed"]
    assert result["pending"] == []
    assert len(result["started"]) == len(result["collected"]) == 1
    assert result["next_run"] == (NOW+timedelta(minutes=5)).isoformat()
    assert saved[-1]["last_observation"]["quantity"] == 1
    assert saved[-1]["next_run"] == result["next_run"]
    assert saved[0]["in_flight"]["kind"] == "start"
    assert saved[1]["in_flight"] is None and saved[1]["jobs"][0]["status"] == "ready"
    assert saved[2]["in_flight"]["kind"] == "collect"
    assert saved[3]["jobs"][0]["status"] == "collected" and saved[3]["in_flight"] is None


def test_empty_configuration_never_opens_or_starts_recipe(monkeypatch):
    result, device = run(monkeypatch, twice(page("production_buildings")))
    assert device.taps == [] and result["pending"] == [] and not result["verified"]


@pytest.mark.parametrize("config", [[], {"purchase": True}, {"refresh": True}, {"material_reserve": True},
                                   {"queues": {}}, {"Enabled": 1}, {"Recipe": "unknown"},
                                   settings(quantity=True), settings(quantity=101), {"max_material": -1},
                                   {"max_output": 100001}, {"max_material": float("inf")}, {"max_output": True}])
def test_invalid_settings_rejected_before_device_access(config):
    with pytest.raises(ValueError):
        production.run_home_production(Replay([]), settings=config)


def test_frozen_settings_contract_has_conservative_defaults():
    assert production._settings(None) == {"queues": [], "material_reserve": 0, "max_material": 4,
                                          "max_output": 1, "product_target": None}


@pytest.mark.parametrize("value", [-1, True, 1.0, "20", None, float("inf"), float("nan")])
def test_product_target_invalid_values_fail_before_device_access(value):
    with pytest.raises(ValueError, match="product_target"):
        production.run_home_production(Replay([]), settings=settings(product_target=value))


@pytest.mark.parametrize("stock,target", [(20, 20), (21, 20), (0, 0)])
def test_product_target_sufficient_stock_never_starts(monkeypatch, stock, target):
    result, device = run(monkeypatch, twice(idle(stock=stock)), settings=settings(product_target=target))
    assert result["completed"] and result["verified"] and result["reason"] == "product_target_reached"
    assert result["pending"] == [] and result["started"] == [] and device.taps == []
    assert result["budget_used"] == {"material": 0, "output": 0}
    assert result["satisfied"][0]["owned_product"] == stock
    assert result["next_run"] == result["progress"]["next_run"]


def test_product_target_collects_existing_output_even_above_target(monkeypatch):
    saved = []
    result, device = run(monkeypatch, twice(ready(stock=20), idle(stock=21)),
                         settings=settings(product_target=20, max_material=0, max_output=0), checkpoint=saved.append)
    assert result["completed"] and result["reason"] == "product_target_reached"
    assert device.taps == [production.COLLECT] and result["started"] == [] and len(result["collected"]) == 1
    assert saved[0]["in_flight"]["kind"] == "collect" and result["budget_used"] == {"material": 0, "output": 0}


def test_product_target_collection_reaches_target_without_refill(monkeypatch):
    result, device = run(monkeypatch, twice(ready(stock=19), idle(stock=20)),
                         settings=settings(product_target=20), checkpoint=lambda _: None)
    assert result["completed"] and result["reason"] == "product_target_reached"
    assert device.taps == [production.COLLECT] and result["started"] == []


def test_product_target_rechecked_after_each_new_unit(monkeypatch):
    result, device = run(monkeypatch, twice(idle(wheat=9, stock=19), ready(stock=19), idle(stock=20)),
                         settings=settings(quantity=3, product_target=20, max_material=12, max_output=3),
                         checkpoint=lambda _: None)
    assert result["completed"] and result["reason"] == "product_target_reached"
    assert device.taps == [production.START, production.COLLECT]
    assert result["budget_used"] == {"material": 4, "output": 1}


def test_product_target_does_not_override_cycle_or_invocation_budgets(monkeypatch):
    result, device = run(monkeypatch, twice(cooking(), ready(), idle(stock=1)),
                         settings=settings(quantity=2, product_target=20), checkpoint=lambda _: None)
    assert result["verified"] and not result["completed"] and result["satisfied"] == []
    assert device.taps == [production.START, production.COLLECT]
    assert result["pending"][0]["reason"] == "material_budget_exhausted"


def test_product_target_cannot_suppress_uncertain_start_reconciliation(monkeypatch):
    first, _ = run(monkeypatch, [], device=Replay(twice(idle(wheat=9, stock=20)), tap_error=True),
                   settings=settings(), checkpoint=lambda _: None)
    result, device = run(monkeypatch, twice(idle(stock=20), ready(stock=20), idle(stock=21)),
                         settings=settings(product_target=20), progress=first["progress"], checkpoint=lambda _: None)
    assert result["completed"] and result["progress"]["in_flight"] is None
    assert len(result["started"]) == len(result["collected"]) == 1 and device.taps == [production.COLLECT]
    assert result["budget_used"] == {"material": 4, "output": 1}


def test_product_target_cannot_suppress_uncertain_collect_reconciliation(monkeypatch):
    first, _ = run(monkeypatch, [], device=Replay(twice(idle(wheat=9, stock=19), ready(stock=19)), tap_error=2),
                   settings=settings(), checkpoint=lambda _: None)
    result, device = run(monkeypatch, twice(ready(stock=20, collect_visible=False), idle(stock=20)),
                         settings=settings(product_target=20), progress=first["progress"], checkpoint=lambda _: None)
    assert result["completed"] and result["progress"]["in_flight"] is None and device.taps == []
    assert len(result["collected"]) == 1 and result["reason"] == "product_target_reached"


def test_product_target_never_clears_an_unconfirmed_action(monkeypatch):
    first, _ = run(monkeypatch, [], device=Replay(twice(idle(wheat=9, stock=20)), tap_error=True),
                   settings=settings(), checkpoint=lambda _: None)
    result, device = run(monkeypatch, [idle(wheat=9, stock=20)]*(production._POLLS+2),
                         settings=settings(product_target=20), progress=first["progress"], checkpoint=lambda _: None)
    assert result["reason"] == "unconfirmed_page" and not result["verified"] and device.taps == []
    assert result["progress"]["in_flight"] == first["progress"]["in_flight"]


def test_product_target_retained_ready_job_is_collected_first(monkeypatch):
    saved = []
    run(monkeypatch, twice(idle(wheat=9, stock=20), ready(stock=20), idle(stock=21)),
        settings=settings(), checkpoint=saved.append)
    result, device = run(monkeypatch, twice(ready(stock=20), idle(stock=21)),
                         settings=settings(product_target=20), progress=saved[1], checkpoint=lambda _: None)
    assert result["completed"] and device.taps == [production.COLLECT]
    assert result["progress"]["jobs"][0]["status"] == "collected"
    assert result["budget_used"] == {"material": 4, "output": 1}


def test_product_target_collects_existing_job_during_cooldown_without_new_start(monkeypatch):
    first, _ = run(monkeypatch, twice(idle(stock=20)), settings=settings(product_target=20), checkpoint=lambda _: None)
    saved = []
    result, device = run(monkeypatch, twice(ready(stock=20), idle(stock=21)),
                         settings=settings(product_target=20), progress=first["progress"], checkpoint=saved.append)
    assert result["completed"] and device.taps == [production.COLLECT]
    assert saved[0]["in_flight"]["kind"] == "collect" and not saved[0]["cycle"]["complete"]
    assert result["next_run"] == first["next_run"] and result["progress"]["cycle"]["complete"]


def test_product_target_still_blocks_new_starts_after_period_expires(monkeypatch):
    first, _ = run(monkeypatch, twice(idle(stock=20)), settings=settings(product_target=20), checkpoint=lambda _: None)
    first["progress"]["next_run"] = (NOW-timedelta(seconds=1)).isoformat()
    result, device = run(monkeypatch, twice(idle(stock=20)), settings=settings(product_target=20),
                         progress=first["progress"], checkpoint=lambda _: None)
    assert result["completed"] and result["reason"] == "product_target_reached" and device.taps == []


@pytest.mark.parametrize("stock", [None, "20", True])
def test_product_target_requires_verified_stock_before_satisfied(monkeypatch, stock):
    result, device = run(monkeypatch, twice(idle(stock=stock)), settings=settings(product_target=20))
    assert not result["verified"] and result["satisfied"] == [] and device.taps == []
    assert result["pending"][0]["reason"] == "materials_or_quantity_unverified"


@pytest.mark.parametrize("bad", [{}, [], state(version=True), state(serial="other"),
                                state(task="home_food"), state(jobs={}),
                                state(next_run="2026-12-01T10:00:00"), state(next_run="tomorrow")])
def test_invalid_checkpoint_never_taps(monkeypatch, bad):
    result, device = run(monkeypatch, [], progress=bad)
    assert result["reason"] == "invalid_checkpoint" and device.taps == []


def test_unresolved_intent_survives_and_prevents_repeating(monkeypatch):
    progress = state(in_flight={"kind": "start", "recipe": production.BISCUIT})
    result, device = run(monkeypatch, [], progress=progress)
    assert result["reason"] == "uncertain_action_requires_reconciliation"
    assert result["progress"] == progress and device.taps == []
    assert result["progress"] is not progress


@pytest.mark.parametrize("obs,expected", [
    (cooking(materials=[]), "materials_or_quantity_unverified"),
    (cooking(quantity=2), "materials_or_quantity_unverified"),
    (cooking(materials=[{"key": "biscuit_material", "owned": 3, "required": 4}]), "insufficient_owned_materials"),
    (cooking(recipe="unseen recipe"), "recipe_panel_not_captured"),
])
def test_unverified_or_insufficient_recipe_never_spends(monkeypatch, obs, expected):
    result, device = run(monkeypatch, twice(obs), settings=settings())
    assert result["pending"][0]["reason"] == expected and device.taps == []


def test_material_budget_prevents_spending_even_when_owned(monkeypatch):
    result, device = run(monkeypatch, twice(cooking()), settings=settings(max_material=3))
    assert result["pending"][0]["reason"] == "material_budget_exhausted" and device.taps == []


def test_checkpoint_exception_is_reported(monkeypatch):
    def fail(_):
        raise OSError("disk full")

    result, device = run(monkeypatch, twice(cooking()), checkpoint=fail)
    assert result["reason"] == "checkpoint_error" and device.taps == []


def test_async_checkpoint_is_rejected(monkeypatch):
    async def save(_):
        return None

    result, _ = run(monkeypatch, twice(cooking()), checkpoint=save)
    assert result["reason"] == "checkpoint_error"


def test_checkpoint_receives_detached_copy(monkeypatch):
    def mutate(progress):
        progress["last_observation"]["materials"][0]["owned"] = 99999

    result, _ = run(monkeypatch, twice(cooking()), checkpoint=mutate)
    assert result["progress"]["last_observation"]["materials"][0]["owned"] == 9


def test_ambiguous_frames_never_tap(monkeypatch):
    result, device = run(monkeypatch, [page("unknown")]*production._POLLS, settings=settings())
    assert result["reason"] == "unconfirmed_page" and device.taps == []


def test_screenshot_failure_is_reported(monkeypatch):
    result, device = run(monkeypatch, [OSError("capture failed")])
    assert result["reason"] == "screenshot_error" and device.taps == []


def test_both_frames_must_agree(monkeypatch):
    result, device = run(monkeypatch, [cooking(quantity=1), cooking(quantity=2)]*10, settings=settings())
    assert result["reason"] == "unconfirmed_page" and device.taps == []


def test_irreversible_input_requires_checkpoint(monkeypatch):
    result, device = run(monkeypatch, twice(cooking()), settings=settings())
    assert result["reason"] == "checkpoint_required" and device.taps == []
    assert result["progress"]["in_flight"] is None


@pytest.mark.parametrize("mode", ["raises", "false", "async"])
def test_failed_write_ahead_prevents_start(monkeypatch, mode):
    def save(_):
        if mode == "raises":
            raise OSError("disk error")
        return False

    async def async_save(_):
        return None

    result, device = run(monkeypatch, twice(cooking()), settings=settings(),
                         checkpoint=async_save if mode == "async" else save)
    assert result["reason"] == "checkpoint_error" and device.taps == []
    assert result["progress"]["in_flight"]["kind"] == "start"


@pytest.mark.parametrize("kind,observation", [("start", cooking()), ("collect", ready())])
def test_freshness_slow_checkpoint_preserves_intent_without_input(monkeypatch, kind, observation):
    clock, saved = [100.0], []
    monkeypatch.setattr(production.time, "monotonic", lambda: clock[0])

    def save(progress):
        saved.append(progress)
        clock[0] += production._MAX_FRAME_AGE+0.001

    result, device = run(monkeypatch, twice(observation), settings=settings(), checkpoint=save)
    assert result["reason"] == "stale_source" and device.taps == []
    assert result["evidence"]["actions"] == []
    assert result["progress"]["in_flight"] == saved[0]["in_flight"]
    assert result["progress"]["in_flight"]["kind"] == kind
    # Even though this process knows it did not tap, a restart cannot assume
    # that an older write-ahead intent was never delivered.
    again, resumed = run(monkeypatch, [observation]*(production._POLLS+2), settings=settings(),
                         progress=result["progress"], checkpoint=lambda _: None)
    assert again["reason"] == "unconfirmed_page" and resumed.taps == []
    assert again["progress"]["in_flight"] == saved[0]["in_flight"]


def test_freshness_slow_start_commit_prevents_collection(monkeypatch):
    clock, saved = [100.0], []
    monkeypatch.setattr(production.time, "monotonic", lambda: clock[0])

    def save(progress):
        saved.append(progress)
        if len(saved) == 2:
            clock[0] += production._MAX_FRAME_AGE+0.001

    result, device = run(monkeypatch, twice(cooking(), ready()), settings=settings(), checkpoint=save)
    assert result["reason"] == "stale_source" and device.taps == [production.START]
    assert result["progress"]["in_flight"] is None
    assert result["progress"]["jobs"][0]["status"] == "ready"
    assert len(saved) == 2


@pytest.mark.parametrize("stage,delay", [("screenshot", 10.001), ("ocr", 10.001), ("ocr", 6.0)])
def test_freshness_slow_identical_frames_do_not_authorize_input(monkeypatch, stage, delay):
    clock = [100.0]
    monkeypatch.setattr(production.time, "monotonic", lambda: clock[0])

    class SlowReplay(Replay):
        def screenshot(self):
            obs = super().screenshot()
            if stage == "screenshot":
                clock[0] += delay
            return obs

    def detect(obs):
        if stage == "ocr":
            clock[0] += delay
        return obs

    monkeypatch.setattr(production, "detect_production", detect)
    saved = []
    device = SlowReplay([cooking()]*production._POLLS)
    result = production.run_home_production(device, settings=settings(), checkpoint=saved.append,
                                            now=lambda: NOW, sleep=lambda _: None)
    assert result["reason"] == "unconfirmed_page" and device.taps == [] and saved == []
    assert result["progress"]["in_flight"] is None


@pytest.mark.parametrize("delay,allowed", [(10.0, True), (10.001, False), (-0.001, False)])
def test_freshness_precheckpoint_boundary(monkeypatch, delay, allowed):
    clock, saved = [100.0], []
    monkeypatch.setattr(production.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(production, "detect_production", lambda obs: obs)
    device = Replay(twice(cooking(), ready()))
    actor = production._Run(device, None, saved.append, lambda: NOW, lambda _: None, "test")
    actor.validate()
    actor.progress["cycle"] = {"settings_key": "test", "started": [], "complete": False}
    obs = actor.observe({"production_cooking"})
    clock[0] += delay
    if allowed:
        actor.act("start", obs, settings()["queues"][0])
        assert device.taps == [production.START] and len(saved) == 2
    else:
        with pytest.raises(production._Stop, match="stale_source"):
            actor.act("start", obs, settings()["queues"][0])
        assert device.taps == [] and saved == [] and actor.progress["in_flight"] is None


def test_freshness_navigation_never_uses_an_expired_source(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(production.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(production, "detect_production", lambda obs: obs)
    device = Replay(twice(page("production_buildings")))
    actor = production._Run(device, None, None, lambda: NOW, lambda _: None, "test")
    actor.observe({"production_buildings"})
    clock[0] += production._MAX_FRAME_AGE+0.001
    with pytest.raises(production._Stop, match="stale_source"):
        actor.navigate("open_cooking", production.COOKING_ENTRY, {"production_cooking"})
    assert device.taps == []


def test_freshness_includes_ocr_and_checkpoint_time_together(monkeypatch):
    clock, saved = [100.0], []
    monkeypatch.setattr(production.time, "monotonic", lambda: clock[0])

    def detect(obs):
        clock[0] += 3
        return obs

    def save(progress):
        saved.append(progress)
        clock[0] += 8

    monkeypatch.setattr(production, "detect_production", detect)
    device = Replay(twice(cooking()))
    result = production.run_home_production(device, settings=settings(), checkpoint=save,
                                            now=lambda: NOW, sleep=lambda _: None)
    assert result["reason"] == "stale_source" and device.taps == []
    assert result["progress"]["in_flight"] == saved[0]["in_flight"]


def test_freshness_predicate_latency_cannot_validate_stale_pair(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(production.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(production, "detect_production", lambda obs: obs)
    device = Replay([cooking()]*production._POLLS)
    actor = production._Run(device, None, None, lambda: NOW, lambda _: None, "test")

    def slow_predicate(_):
        clock[0] += production._MAX_FRAME_AGE+0.001
        return True

    with pytest.raises(production._Stop, match="unconfirmed_page"):
        actor.observe({"production_cooking"}, slow_predicate)
    assert actor.last is actor.last_capture_at is None and device.taps == []


def test_material_debit_alone_does_not_confirm_start(monkeypatch):
    result, device = run(monkeypatch, twice(cooking())+[idle()]*production._POLLS,
                         settings=settings(), checkpoint=lambda _: None)
    assert result["reason"] == "unconfirmed_page" and device.taps == [production.START]
    assert result["progress"]["in_flight"]["kind"] == "start"
    assert not result["verified"] and result["started"] == []


def test_inventory_growth_alone_does_not_confirm_collection(monkeypatch):
    transition = ready(stock=1, collect_visible=False)
    result, device = run(monkeypatch, twice(cooking(), ready())+[transition]*production._POLLS,
                         settings=settings(), checkpoint=lambda _: None)
    assert result["reason"] == "unconfirmed_page" and device.taps == [production.START, production.COLLECT]
    assert result["progress"]["in_flight"]["kind"] == "collect"
    assert result["collected"] == []


@pytest.mark.parametrize("bad", [ready(wheat=9), ready(wheat=4), ready(stock=1)])
def test_queue_progress_requires_exact_material_debit_and_same_stock(monkeypatch, bad):
    result, device = run(monkeypatch, twice(cooking())+[bad]*production._POLLS,
                         settings=settings(), checkpoint=lambda _: None)
    assert result["reason"] == "unconfirmed_page" and device.taps == [production.START]


@pytest.mark.parametrize("bad", [idle(stock=0), idle(stock=2), idle(wheat=4, stock=1)])
def test_idle_slot_requires_exact_product_increase_and_unchanged_materials(monkeypatch, bad):
    result, device = run(monkeypatch, twice(cooking(), ready())+[bad]*production._POLLS,
                         settings=settings(), checkpoint=lambda _: None)
    assert result["reason"] == "unconfirmed_page" and device.taps == [production.START, production.COLLECT]


def test_uncertain_start_reconciles_without_second_start(monkeypatch):
    first, device = run(monkeypatch, [], device=Replay(twice(cooking()), tap_error=True),
                        settings=settings(), checkpoint=lambda _: None)
    assert first["reason"] == "tap_error" and device.taps == [production.START]
    result, resumed = run(monkeypatch, twice(idle(), ready(), ready(stock=1, collect_visible=False), idle(stock=1)),
                          progress=first["progress"], settings=settings(), checkpoint=lambda _: None)
    assert result["completed"] and resumed.taps == [production.COLLECT]
    assert len(result["progress"]["jobs"]) == 1
    assert first["progress"]["in_flight"]["kind"] == "start"


def test_uncertain_start_with_unchanged_or_transient_screen_never_repeats(monkeypatch):
    first, _ = run(monkeypatch, [], device=Replay(twice(cooking()), tap_error=True),
                   settings=settings(), checkpoint=lambda _: None)
    result, device = run(monkeypatch, [idle()]*(production._POLLS+2), progress=first["progress"],
                         settings=settings(), checkpoint=lambda _: None)
    assert result["reason"] == "unconfirmed_page" and device.taps == []
    assert result["progress"]["in_flight"] == first["progress"]["in_flight"]


def test_uncertain_collect_reconciles_without_second_collect_or_refill(monkeypatch):
    first, _ = run(monkeypatch, [], device=Replay(twice(cooking(), ready()), tap_error=2),
                   settings=settings(), checkpoint=lambda _: None)
    assert first["reason"] == "tap_error" and first["progress"]["in_flight"]["kind"] == "collect"
    result, device = run(monkeypatch, twice(ready(stock=1, collect_visible=False), idle(stock=1)),
                         progress=first["progress"], settings=settings(), checkpoint=lambda _: None)
    assert result["completed"] and device.taps == [] and len(result["collected"]) == 1


def missed_collection(monkeypatch):
    first, _ = run(monkeypatch, [], device=Replay(twice(cooking(), ready()), tap_error=2),
                   settings=settings(), checkpoint=lambda _: None)
    progress = first["progress"]
    progress["in_flight"]["at"] = (NOW-timedelta(seconds=6)).isoformat()
    return progress


def test_unchanged_ready_collection_retries_with_same_durable_job(monkeypatch):
    progress = missed_collection(monkeypatch)
    saved = []
    result, device = run(monkeypatch, twice(ready(), idle(stock=1)), progress=progress,
                         settings=settings(), checkpoint=saved.append)
    assert result["completed"] and device.taps == [production.COLLECT]
    assert saved[0]["in_flight"]["deliveries"] == 2
    assert saved[0]["in_flight"]["before"] == progress["in_flight"]["before"]
    assert saved[0]["in_flight"]["job_id"] == progress["in_flight"]["job_id"]
    assert result["progress"]["in_flight"] is None and len(result["collected"]) == 1
    assert result["budget_used"] == {"material": 4, "output": 1}
    assert result["evidence"]["actions"][0]["outcome"] == "collect_verified"


def test_legacy_collect_intent_counts_original_delivery(monkeypatch):
    progress = missed_collection(monkeypatch)
    progress["in_flight"].pop("deliveries")
    saved = []
    result, device = run(monkeypatch, twice(ready(), idle(stock=1)), progress=progress,
                         settings=settings(), checkpoint=saved.append)
    assert result["completed"] and device.taps == [production.COLLECT]
    assert saved[0]["in_flight"]["deliveries"] == 2


def test_collection_retry_lost_ack_reconciles_without_another_delivery(monkeypatch):
    saved = []
    first, device = run(monkeypatch, [], device=Replay(twice(ready()), tap_error=True),
                        progress=missed_collection(monkeypatch), settings=settings(), checkpoint=saved.append)
    assert first["reason"] == "tap_error" and device.taps == [production.COLLECT]
    assert saved[0]["in_flight"]["deliveries"] == 2
    result, resumed = run(monkeypatch, twice(idle(stock=1)), progress=saved[0],
                          settings=settings(), checkpoint=lambda _: None)
    assert result["completed"] and resumed.taps == []


@pytest.mark.parametrize("bad", [ready(wheat=4), ready(stock=1), ready(collect_visible=False), idle(),
                                 ready() | {"recipe_verified": False}])
def test_collection_retry_rejects_changed_or_incomplete_evidence(monkeypatch, bad):
    progress = missed_collection(monkeypatch)
    result, device = run(monkeypatch, [bad]*(production._POLLS+2), progress=progress,
                         settings=settings(), checkpoint=lambda _: None)
    assert not result["completed"] and device.taps == []
    assert result["progress"]["in_flight"] == progress["in_flight"]


def test_collection_retry_delivery_limit_survives_restart(monkeypatch):
    progress = missed_collection(monkeypatch)
    progress["in_flight"]["deliveries"] = production._MAX_COLLECT_DELIVERIES
    result, device = run(monkeypatch, twice(ready()), progress=progress,
                         settings=settings(), checkpoint=lambda _: None)
    assert result["reason"] == "collection_delivery_limit" and device.taps == []
    assert result["progress"]["in_flight"] == progress["in_flight"]


@pytest.mark.parametrize("age", [-10, 0, 4.999])
def test_collection_retry_waits_after_last_delivery(monkeypatch, age):
    progress = missed_collection(monkeypatch)
    progress["in_flight"]["deliveries"] = 2
    progress["in_flight"]["last_delivery_at"] = (NOW-timedelta(seconds=age)).isoformat()
    result, device = run(monkeypatch, [ready()]*(production._POLLS+2), progress=progress,
                         settings=settings(), checkpoint=lambda _: None)
    assert result["reason"] == "unconfirmed_page" and device.taps == []


@pytest.mark.parametrize("count", [0, -1, 4, True, 1.0, "1"])
def test_invalid_delivery_count_cannot_reset_retry_budget(monkeypatch, count):
    progress = missed_collection(monkeypatch)
    progress["in_flight"]["deliveries"] = count
    result, device = run(monkeypatch, [], progress=progress, settings=settings())
    assert result["reason"] == "uncertain_action_requires_reconciliation" and device.taps == []


@pytest.mark.parametrize("failure", ["write", "stale"])
def test_collection_retry_persists_attempt_before_input(monkeypatch, failure):
    progress = missed_collection(monkeypatch)
    clock, saved = [100.0], []
    monkeypatch.setattr(production.time, "monotonic", lambda: clock[0])

    def save(state):
        saved.append(state)
        if failure == "write":
            raise OSError("acknowledgement lost")
        clock[0] += production._MAX_FRAME_AGE+1

    result, device = run(monkeypatch, twice(ready()), progress=progress,
                         settings=settings(), checkpoint=save)
    assert result["reason"] == ("checkpoint_error" if failure == "write" else "stale_source")
    assert device.taps == [] and saved[0]["in_flight"]["deliveries"] == 2


@pytest.mark.parametrize("fail_on", [2, 4])
def test_commit_failure_preserves_intent_and_resume_is_idempotent(monkeypatch, fail_on):
    saved = []

    def save(progress):
        saved.append(progress)
        if len(saved) == fail_on:
            raise OSError("acknowledgement lost after write")

    first, device = run(monkeypatch, twice(cooking(), ready(), idle(stock=1)),
                        settings=settings(), checkpoint=save)
    assert first["reason"] == "checkpoint_error"
    assert first["progress"]["in_flight"]["kind"] == ("start" if fail_on == 2 else "collect")
    replay = twice(ready(), idle(stock=1)) if fail_on == 2 else twice(idle(stock=1))
    result, resumed = run(monkeypatch, replay, progress=first["progress"],
                          settings=settings(), checkpoint=lambda _: None)
    assert result["completed"]
    assert resumed.taps == ([production.COLLECT] if fail_on == 2 else [])
    assert len(device.taps)+len(resumed.taps) == 2
    # The candidate which may already be on disk is equally safe to resume.
    result, resumed = run(monkeypatch, replay, progress=saved[-1], settings=settings(), checkpoint=lambda _: None)
    assert result["completed"] and production.START not in resumed.taps


def test_collect_existing_finished_job_before_refill(monkeypatch):
    result, device = run(monkeypatch, twice(ready(), idle(stock=1), ready(wheat=1, stock=1), idle(wheat=1, stock=2)),
                         settings=settings(), checkpoint=lambda _: None)
    assert result["completed"] and device.taps == [production.COLLECT, production.START, production.COLLECT]
    assert len(result["started"]) == 1 and len(result["collected"]) == 2


def test_collect_existing_job_then_defer_insufficient_materials(monkeypatch):
    result, device = run(monkeypatch, twice(ready(wheat=1), idle(wheat=1, stock=1)),
                         settings=settings(), checkpoint=lambda _: None)
    assert result["verified"] and not result["completed"] and device.taps == [production.COLLECT]
    assert result["pending"][0]["reason"] == "insufficient_owned_materials"


def test_transient_completed_queue_without_basket_is_not_recollected(monkeypatch):
    result, device = run(monkeypatch, [ready(stock=1, collect_visible=False)]*(production._POLLS+2),
                         settings=settings(), checkpoint=lambda _: None)
    assert result["reason"] == "unconfirmed_page" and device.taps == []


def test_animated_basket_waits_for_two_positive_frames_after_start(monkeypatch):
    hidden = ready(collect_visible=False)
    saved = []
    result, device = run(monkeypatch, twice(cooking(), hidden)+[ready(), hidden, ready(), ready()]+twice(idle(stock=1)),
                         settings=settings(), checkpoint=saved.append)
    assert result["completed"] and device.taps == [production.START, production.COLLECT]
    assert saved[1]["jobs"][0]["ready_observation"]["queues"][0]["collect_visible"] is False
    assert saved[2]["in_flight"]["before"]["queues"][0]["collect_visible"] is True


def test_animated_basket_retained_live_job_resumes_without_start(monkeypatch):
    saved = []
    first, _ = run(monkeypatch, twice(idle(wheat=5))+[ready(wheat=1, collect_visible=False)]*(production._POLLS+2),
                   settings=settings(product_target=20), checkpoint=saved.append)
    assert first["reason"] == "unconfirmed_page" and first["progress"]["in_flight"] is None
    result, device = run(monkeypatch, twice(ready(wheat=1, collect_visible=False))+
                         [ready(wheat=1), ready(wheat=1, collect_visible=False), ready(wheat=1), ready(wheat=1)]+
                         twice(idle(wheat=1, stock=1)), settings=settings(product_target=20),
                         progress=first["progress"], checkpoint=lambda _: None)
    assert result["completed"] and device.taps == [production.COLLECT]
    assert result["progress"]["jobs"][0]["id"] == first["progress"]["jobs"][0]["id"]
    assert result["budget_used"] == {"material": 4, "output": 1}


@pytest.mark.parametrize("changed", [ready(wheat=4), ready(stock=1), cooking(),
                                     ready() | {"recipe_verified": False}])
def test_animated_basket_wait_never_accepts_changed_counters_or_identity(monkeypatch, changed):
    result, device = run(monkeypatch, twice(ready(collect_visible=False))+[changed]*production._POLLS,
                         settings=settings(), checkpoint=lambda _: None)
    assert result["reason"] == "unconfirmed_page" and device.taps == []
    assert result["progress"]["in_flight"] is None


def test_animated_basket_glyph_captures_and_negative_controls():
    for digest in (FINISHED, LIVE_READY):
        frame = capture(digest)
        assert production._collect_visible(frame)
        assert not production._collect_visible((frame.astype(float)*0.45).astype(np.uint8))
    for digest in (COOKING, COLLECTING, COLLECTED):
        assert not production._collect_visible(capture(digest))
    blank = np.zeros((720, 1280, 3), dtype=np.uint8)
    blank[373:398, 302:329] = 255
    assert not production._collect_visible(blank)


def test_animated_basket_live_ready_detection():
    obs = production.detect_production(capture(LIVE_READY))
    assert obs["recipe_verified"] and obs["owned_product"] == 0
    assert obs["materials"] == [{"key": "biscuit_material", "owned": 1, "required": 4}]
    assert obs["queues"][0] == {"slot": 1, "status": "ready", "recipe": production.BISCUIT,
                                "count": [1, 1], "collect_visible": True}


def test_completed_cycle_cooldown_does_not_drift_or_repeat(monkeypatch):
    first, _ = run(monkeypatch, twice(cooking(), ready(), idle(stock=1)), settings=settings(), checkpoint=lambda _: None)
    result, device = run(monkeypatch, twice(idle(stock=1)), settings=settings(), checkpoint=lambda _: None,
                         progress=first["progress"])
    assert device.taps == [] and result["pending"][0]["reason"] == "production_check_not_due"
    assert result["next_run"] == result["progress"]["next_run"] == first["next_run"]


def test_reconciled_intent_counts_against_current_invocation_caps(monkeypatch):
    first, _ = run(monkeypatch, [], device=Replay(twice(cooking()), tap_error=True),
                   settings=settings(quantity=2, max_material=8, max_output=2), checkpoint=lambda _: None)
    result, device = run(monkeypatch, twice(ready(), idle(stock=1)), settings=settings(quantity=2),
                         progress=first["progress"], checkpoint=lambda _: None)
    assert result["pending"][0]["reason"] == "material_budget_exhausted" and device.taps == [production.COLLECT]
    assert result["budget_used"] == {"material": 4, "output": 1}


@pytest.mark.parametrize("snapshot", [1, 3])
@pytest.mark.parametrize("budget,reason", [
    ({"max_material": 4, "max_output": 2}, "material_budget_exhausted"),
    ({"max_material": 8, "max_output": 1}, "output_budget_exhausted"),
])
def test_retained_committed_jobs_charge_budget_before_any_refill(monkeypatch, snapshot, budget, reason):
    saved = []
    run(monkeypatch, twice(cooking(), ready(), idle(stock=1)), settings=settings(), checkpoint=saved.append)
    progress = saved[snapshot]
    assert progress["in_flight"] is None and not progress["cycle"]["complete"]
    observations = twice(ready(), idle(stock=1)) if snapshot == 1 else twice(idle(stock=1))
    result, device = run(monkeypatch, observations, settings=settings(quantity=2, **budget),
                         progress=progress, checkpoint=lambda _: None)
    assert result["verified"] and not result["completed"]
    assert result["pending"][0]["reason"] == reason
    assert result["budget_used"] == {"material": 4, "output": 1}
    assert device.taps == ([production.COLLECT] if snapshot == 1 else [])


def test_retained_complete_job_does_not_double_charge(monkeypatch):
    saved = []
    run(monkeypatch, twice(cooking(), ready(), idle(stock=1)), settings=settings(), checkpoint=saved.append)
    result, device = run(monkeypatch, twice(ready(), idle(stock=1), ready(wheat=1, stock=1), idle(wheat=1, stock=2)),
                         settings=settings(quantity=2, max_material=8, max_output=2),
                         progress=saved[1], checkpoint=lambda _: None)
    assert result["completed"] and result["budget_used"] == {"material": 8, "output": 2}
    assert device.taps == [production.COLLECT, production.START, production.COLLECT]


@pytest.mark.parametrize("current", [ready(wheat=4), ready(stock=1)])
def test_retained_ready_job_requires_its_verified_counters(monkeypatch, current):
    saved = []
    run(monkeypatch, twice(cooking(), ready(), idle(stock=1)), settings=settings(), checkpoint=saved.append)
    result, device = run(monkeypatch, twice(current), settings=settings(), progress=saved[1], checkpoint=lambda _: None)
    assert result["reason"] == "retained_job_counters_changed" and device.taps == []
    assert result["progress"]["jobs"][0]["status"] == "ready"
    assert result["budget_used"] == {"material": 4, "output": 1}


def test_retained_ready_job_missing_from_screen_blocks_refill(monkeypatch):
    saved = []
    run(monkeypatch, twice(cooking(), ready(), idle(stock=1)), settings=settings(), checkpoint=saved.append)
    result, device = run(monkeypatch, twice(idle(stock=1)), settings=settings(quantity=2),
                         progress=saved[1], checkpoint=lambda _: None)
    assert result["reason"] == "stored_job_not_reconciled" and device.taps == []


@pytest.mark.parametrize("corruption", ["origin", "counters", "cycle", "accounting"])
def test_invalid_retained_state_fails_before_navigation(monkeypatch, corruption):
    saved = []
    run(monkeypatch, twice(cooking(), ready(), idle(stock=1)), settings=settings(), checkpoint=saved.append)
    progress = saved[1]
    if corruption == "origin":
        progress["jobs"][0]["origin"] = "ignored"
    elif corruption == "counters":
        del progress["jobs"][0]["ready_observation"]
    elif corruption == "cycle":
        del progress["cycle"]
    else:
        progress["cycle"]["started"] = []
    result, device = run(monkeypatch, [], settings=settings(), progress=progress)
    assert result["reason"] == "invalid_checkpoint" and device.taps == []


def test_uncertain_start_reports_reserved_budget_and_durable_deadline(monkeypatch):
    saved = []
    result, device = run(monkeypatch, [], device=Replay(twice(cooking()), tap_error=True),
                         settings=settings(), checkpoint=saved.append)
    assert result["reason"] == "tap_error" and device.taps == [production.START]
    assert result["budget_used"] == {"material": 4, "output": 1}
    assert result["next_run"] == result["progress"]["next_run"] == saved[0]["next_run"]
    assert saved[0]["next_run"] == (NOW+timedelta(minutes=5)).isoformat()


def test_empty_requests_reconcile_existing_intent_without_new_spend(monkeypatch):
    first, _ = run(monkeypatch, [], device=Replay(twice(cooking()), tap_error=True),
                   settings=settings(), checkpoint=lambda _: None)
    result, device = run(monkeypatch, twice(page("production_buildings"), ready()),
                         settings={}, progress=first["progress"], checkpoint=lambda _: None)
    assert device.taps == [production.COOKING_ENTRY] and result["progress"]["in_flight"] is None
    assert result["pending"][0]["reason"] == "retained_job_requires_collection"
    assert not result["progress"]["cycle"]["complete"]
    assert result["budget_used"] == {"material": 4, "output": 1}


def test_ready_job_survives_expired_period_without_refill(monkeypatch):
    saved = []
    run(monkeypatch, twice(cooking(), ready(), idle(stock=1)), settings=settings(), checkpoint=saved.append)
    progress = saved[1]
    progress["cycle"]["complete"] = True
    progress["next_run"] = (NOW-timedelta(seconds=1)).isoformat()
    result, device = run(monkeypatch, twice(ready(), idle(stock=1)), settings=settings(),
                         progress=progress, checkpoint=lambda _: None)
    assert result["completed"] and device.taps == [production.COLLECT]
    assert result["budget_used"] == {"material": 4, "output": 1}


def test_finished_period_deadline_allows_one_new_bounded_cycle(monkeypatch):
    first, _ = run(monkeypatch, twice(cooking(), ready(), idle(stock=1)),
                   settings=settings(), checkpoint=lambda _: None)
    first["progress"]["next_run"] = (NOW-timedelta(seconds=1)).isoformat()
    result, device = run(monkeypatch, twice(idle(stock=1), ready(wheat=1, stock=1), idle(wheat=1, stock=2)),
                         settings=settings(), progress=first["progress"], checkpoint=lambda _: None)
    assert result["completed"] and device.taps == [production.START, production.COLLECT]
    assert result["budget_used"] == {"material": 4, "output": 1}
    assert len(result["progress"]["cycle"]["started"]) == 1


@pytest.mark.parametrize("config,reason", [(settings(max_material=0), "material_budget_exhausted"),
                                          (settings(max_output=0), "output_budget_exhausted")])
def test_zero_budgets_never_spend(monkeypatch, config, reason):
    result, device = run(monkeypatch, twice(cooking()), settings=config, checkpoint=lambda _: None)
    assert result["pending"][0]["reason"] == reason and device.taps == []


def test_multiple_cycles_use_observed_one_unit_starts_and_persist_budget(monkeypatch):
    result, device = run(monkeypatch, twice(cooking(), ready(), idle(stock=1),
                         ready(wheat=1, stock=1), idle(wheat=1, stock=2)),
                         settings=settings(quantity=2, max_material=8, max_output=2), checkpoint=lambda _: None)
    assert result["completed"] and device.taps == [production.START, production.COLLECT]*2
    assert len(result["progress"]["cycle"]["started"]) == 2


@pytest.mark.parametrize("config,reason", [
    (settings(quantity=2, max_material=7, max_output=2), "material_budget_exhausted"),
    (settings(quantity=2, max_material=8, max_output=1), "output_budget_exhausted"),
])
def test_cycle_caps_are_cumulative(monkeypatch, config, reason):
    result, device = run(monkeypatch, twice(cooking(), ready(), idle(stock=1)), settings=config, checkpoint=lambda _: None)
    assert result["verified"] and not result["completed"] and device.taps == [production.START, production.COLLECT]
    assert result["pending"][0]["reason"] == reason


def test_owned_quantity_checks_every_material():
    rows = [{"key": "a", "owned": 20, "required": 4}, {"key": "b", "owned": 7, "required": 2}]
    assert production.owned_quantity(rows, requested=100, reserve=1) == 3
    assert production.owned_quantity(rows, requested=2) == 2
    assert production.owned_quantity(rows+rows, requested=2) == 0
    assert production.owned_quantity([], requested=2) == 0
    assert production.owned_quantity([{"key": "x", "owned": 5, "required": 0}], requested=2) == 0
    assert production.owned_quantity([{"key": "x", "owned": True, "required": 1}], requested=2) == 0


def test_asset_crops_match_immutable_sources():
    manifest = json.loads((production.ASSETS / "anchors.json").read_text())
    for name, spec in manifest.items():
        source = capture(spec["sha256"])
        x0, y0, x1, y1 = spec["box"]
        with Image.open(production.ASSETS / (name+".png")) as image:
            assert np.array_equal(np.asarray(image.convert("RGB")), source[y0:y1, x0:x1])


def test_real_building_overview_is_not_production_success():
    obs = production.detect_production(capture(BUILDINGS))
    assert obs["page"] == "production_buildings"
    assert [b["status"] for b in obs["buildings"]] == ["idle", "working", "working", "idle", "idle", "working"]
    assert obs["collect_ready"] is None and not obs["queue_verified"]


def test_real_biscuit_recipe_counters_and_empty_queue():
    obs = production.detect_production(capture(COOKING))
    assert obs["page"] == "production_cooking" and obs["recipe"] == production.BISCUIT
    assert obs["recipe_verified"] and obs["quantity"] == 1 and obs["owned_product"] == 0
    assert obs["materials"] == [{"key": "biscuit_material", "owned": 9, "required": 4}]
    assert all(q["status"] == "idle" for q in obs["queues"])
    assert obs["duration_seconds"] == 6 and obs["start_visible"]


@pytest.mark.parametrize("digest,wheat,stock,status,basket", [
    (DEBITED, 5, 0, "idle", None), (FINISHED, 5, 0, "ready", True),
    (COLLECTING, 5, 1, "ready", False), (COLLECTED, 5, 1, "idle", None),
])
def test_real_lifecycle_states(digest, wheat, stock, status, basket):
    obs = production.detect_production(capture(digest))
    assert obs["page"] == "production_cooking" and obs["owned_product"] == stock
    assert obs["materials"] == [{"key": "biscuit_material", "owned": wheat, "required": 4}]
    assert obs["queues"][0]["status"] == status
    assert obs["queues"][0].get("collect_visible") is basket
    if status == "ready":
        assert obs["queues"][0]["count"] == [1, 1] and obs["queues"][0]["recipe"] == production.BISCUIT


def test_real_capture_lifecycle_replay():
    device = Replay(twice(*(capture(digest) for digest in (COOKING, DEBITED, FINISHED, COLLECTING, COLLECTED))))
    saved = []
    result = production.run_home_production(device, settings=settings(), now=lambda: NOW,
                                            sleep=lambda _: None, checkpoint=saved.append)
    assert result["completed"] and result["verified"] and result["pending"] == []
    assert device.taps == [production.START, production.COLLECT]
    assert saved[0]["in_flight"]["before"]["materials"][0]["owned"] == 9
    assert saved[2]["in_flight"]["before"]["owned_product"] == 0
    assert saved[-1]["last_observation"]["owned_product"] == 1
    assert saved[-1]["jobs"][0]["status"] == "collected"


@pytest.mark.parametrize("digest,wheat", [
    ("74adb62214b0e8b51e5b5ced40c4289e626f08cd3d6505e45613f3ceba201df4", 72),
    ("64d9e1a03f5bcd53a1c0a9c5bf4986547ebb20c0ac14eef87b459be071025cc5", 68),
    ("ad68b0f5fccb93226b0ab9705163d51db84962eca4a98793308cc645091a516d", 76),
    ("ff5d20455ed8cc12770cedab758acf0208b71c73aeb518546adf2ef4e5dbc518", 1),
    ("a6e8fc831e0de6f391e81f334e185fcfc7f71360f1d1e050dc7b583e7ef2ca78", 64),
    ("f9d320692e361baab91139c01f7d188c16fa93aeab43ae5374c4d79046e9a001", 56),
])
def test_real_wheat_slash_does_not_become_a_digit(digest, wheat):
    frame = capture(digest)
    obs = production.detect_production(frame)
    assert obs["materials"] == [{"key": "biscuit_material", "owned": wheat, "required": 4}]


@pytest.mark.parametrize("readings,expected", [
    (["7274", "72/4", "72/4"], (72, 4)),
    (["68/4", "68/4", "68/4"], (68, 4)),
    (["72/4", "72/4", "12/4"], None),
    ([None, None, "72/4"], None),
    ([None, "72/0", "72/0"], None),
    (["72/5", "72/5", "72/5"], (72, 5)),
])
def test_material_counter_fallback_requires_matching_complete_reads(monkeypatch, readings, expected):
    frame = np.full((720, 1280, 3), 255, dtype=np.uint8)
    frame[271:281, 875:905] = 80
    values = iter(readings)
    monkeypatch.setattr(production, "_line", lambda *args: next(values))
    assert production._material_counter(frame) == expected


@pytest.mark.parametrize("color", [80, [240, 90, 60]])
def test_material_counter_cannot_crop_away_a_leading_digit(monkeypatch, color):
    frame = np.full((720, 1280, 3), 255, dtype=np.uint8)
    frame[271:281, 875:905] = 80
    frame[275, 855] = color
    crops = []

    def read(rgb, box):
        crops.append(rgb.copy())
        return "172/4"

    monkeypatch.setattr(production, "_line", read)
    assert production._material_counter(frame) == (172, 4)
    assert len(crops) == 3 and all(crop.shape[1] == 54 for crop in crops)
    assert np.array_equal(crops[0][6, 2], frame[275, 855])
    assert all(np.array_equal(crop[6, 2], [0, 0, 0]) for crop in crops[1:])


@pytest.mark.parametrize("pixel", [None, (269, 875), (284, 875), (275, 845), (275, 939)])
def test_material_counter_blank_or_clipped_glyphs_reject_before_ocr(monkeypatch, pixel):
    frame = np.full((720, 1280, 3), 255, dtype=np.uint8)
    if pixel:
        frame[pixel] = 80
    read = Mock(return_value="72/4")
    monkeypatch.setattr(production, "_line", read)
    assert production._material_counter(frame) is None
    read.assert_not_called()


def test_modal_veil_never_matches_production_controls():
    frame = (capture(COOKING).astype(float)*0.45).astype(np.uint8)
    assert production.detect_production(frame)["page"] not in ("production_cooking", "production_buildings")


@pytest.mark.parametrize("frame", [None, np.zeros((720, 1280, 3)), np.zeros((360, 640, 3), dtype=np.uint8)])
def test_invalid_frame_is_rejected(frame):
    assert production.detect_production(frame) == {"page": "unknown", "reason": "invalid_rgb"}
