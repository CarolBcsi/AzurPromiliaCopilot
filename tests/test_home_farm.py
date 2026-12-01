"""Offline farm replay and immutable capture tests. No device or ADB access."""

import copy
import hashlib
import json
import os
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from module import home_farm as farm

ROOT = Path(__file__).resolve().parents[1]
STORE = Path(os.environ.get("APC_CAPTURE_STORE", ROOT.parent / "state/script-assets"))


class Replay:
    serial = "offline"

    def __init__(self, observations, *, fail_tap=None):
        self.observations = iter(copy.deepcopy(observations))
        self.taps = []
        self.fail_tap = fail_tap

    def screenshot(self):
        obs = next(self.observations)
        if isinstance(obs, Exception):
            raise obs
        return obs

    def tap(self, *xy):
        self.taps.append(xy)
        if xy == self.fail_tap:
            raise OSError("delivery uncertain")


def page(name, **kwargs):
    return {"page": name, "reason": "matched", **kwargs}


def warehouse(owned=448, queued=0, **kwargs):
    slots = [{"slot": i, "seed": None, "quantity": 0, "verified": True} for i in range(1, 13)]
    seeds = []
    if queued:
        slots[0] = {"slot": 1, "seed": "wheat", "quantity": queued, "verified": True}
        seeds = [{"slot": 1, "seed": "wheat", "quantity": queued}]
    return page("farm_seeds", destination_verified=True, close_visible=True, seed="wheat",
                icon_verified=True, owned=owned, slots=slots, queue_verified=True, queuedseeds=seeds) | kwargs


def stacked_warehouse(owned, stacks):
    obs = warehouse(owned)
    for slot, quantity in stacks:
        obs["slots"][slot-1] = {"slot": slot, "seed": "wheat", "quantity": quantity, "verified": True}
    obs["queuedseeds"] = [{k: row[k] for k in ("slot", "seed", "quantity")}
                          for row in obs["slots"] if row["seed"] is not None]
    return obs


def popup(quantity=1, owned=448, **kwargs):
    return page("farm_quantity", destination_verified=True, close_visible=True, seed="wheat",
                icon_verified=True, owned=owned, title=farm.WHEAT_TITLE, title_verified=True,
                quantity=quantity, growth_seconds=900, **{"yield": 4}, plus_visible=True,
                deposit_visible=True) | kwargs


def farm_overview(*, ready=True, **kwargs):
    return page("home_farm", seed_entry=True, close_visible=True, collection="ready" if ready else "empty",
                collect_ready=ready, growth_verified=False, experience=464 if ready else 0,
                items=[{"item": "wheat", "quality": q, "quantity": n} for q, n in ((1, 79), (2, 36), (3, 8))]
                if ready else []) | kwargs


def harvest(**kwargs):
    return page("farm_harvest", farm_band_verified=True, close_visible=True, experience=464,
                reward_verified=True, items=[{"item": "wheat", "quality": q, "quantity": n, "extra": i == 3}
                for i, (q, n) in enumerate(((3, 8), (2, 36), (1, 72), (1, 7)))]) | kwargs


def collect_flight(*, receipt=None):
    return state(in_flight={"kind": "collect", "before": farm_overview(), "receipt": receipt})


def collect_frames():
    return twice(farm_overview(), farm_overview(), farm_overview(), harvest(), harvest(),
                 farm_overview(ready=False), warehouse())


def settings(quantity=16, **kwargs):
    return {"queues": [{"seed": "wheat", "quantity": quantity}], "period_id": "period-1",
            "max_per_period": 16, **kwargs}


def state(**kwargs):
    return {"version": 1, "task": "home_farm", "serial": "offline",
            "in_flight": None, "periods": {}, **kwargs}


def intent(quantity=16, **kwargs):
    return {"kind": "deposit", "seed": "wheat", "quantity": quantity, "period_id": "period-1",
            "charged_before": 0, "receipt_seen": False, "reserve": 0, "limit": 16,
            "before": warehouse(), "popup": popup(quantity), **kwargs}


def in_flight(quantity=16):
    return state(in_flight=intent(quantity), periods={"period-1": quantity})


def reserved_fifteen():
    return state(in_flight=intent(15, before=warehouse(383), popup=popup(15, 383),
                                 charged_before=49, reserve=100, limit=64), periods={"period-1": 64})


def twice(*observations):
    return [copy.deepcopy(obs) for obs in observations for _ in range(2)]


def deposit_frames(quantity=16, *, owned=448, after=None):
    return twice(warehouse(owned), warehouse(owned),
                 *(popup(q, owned) for q in range(1, quantity+1)),
                 popup(quantity, owned), popup(quantity, owned),
                 after if after is not None else warehouse(owned-quantity, quantity))


def run(monkeypatch, observations, *, fail_tap=None, **kwargs):
    monkeypatch.setattr(farm, "detect_farm", lambda obs: obs)
    device = Replay(observations, fail_tap=fail_tap)
    result = farm.run_home_farm(device, sleep=lambda _: None, **kwargs)
    json.dumps(result, allow_nan=False)
    return result, device


def capture(name):
    manifest = json.loads((farm.ASSETS / "manifest.json").read_text())
    return captured_original(manifest["sources"][name])


def captured_original(digest):
    path = STORE / "originals" / (digest+".png")
    if not path.is_file():
        pytest.skip("private immutable capture unavailable")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
    with Image.open(path) as image:
        assert image.size == (1280, 720)
        return np.asarray(image.convert("RGB"))


def test_sixteen_deposit_is_bounded_and_write_ahead(monkeypatch):
    saved = []
    result, device = run(monkeypatch, deposit_frames(), settings=settings(), checkpoint=saved.append)
    assert device.taps == [(123, 616)]+[(226, 465)]*15+[(165, 515)]
    assert result["ok"] and result["verified"] and not result["completed"]
    assert result["final_page"] == "farm_seeds"
    assert result["queuedseeds"] == [{"slot": 1, "seed": "wheat", "quantity": 16}]
    assert result["deposited"][0]["quantity"] == 16
    assert result["deposited"][0]["queue_verified"]
    assert "queue_consumed_before_observation" not in result["deposited"][0]
    assert result["collected"] == []
    assert saved[0]["in_flight"] == intent()
    assert saved[0]["periods"] == {"period-1": 16}
    assert result["progress"]["in_flight"] is None
    assert result["progress"]["periods"] == {"period-1": 16}
    assert result["evidence"]["actions"][-1]["outcome"] == "deposit_verified"


def test_navigation_is_guarded_and_defaults_never_spend(monkeypatch):
    result, device = run(monkeypatch, twice(page("world"), page("main_menu", home_entry=True),
                         page("home_hub", close_visible=True)) + [page("home_farm", seed_entry=True)]*8
                         + twice(warehouse()))
    assert device.taps == [(60, 46), (373, 648), (754, 625), (1160, 642)]
    assert result["ok"] and not result["verified"]
    assert result["deposited"] == result["collected"] == []
    assert result["deferred"] == [{"task": "collect", "reason": "farm_collection_unobserved_or_unverified"}]


def test_default_does_not_change_existing_queue(monkeypatch):
    result, device = run(monkeypatch, twice(warehouse(432, 16)))
    assert device.taps == [] and result["queuedseeds"][0]["quantity"] == 16


def test_existing_queue_is_not_replenished_or_removed(monkeypatch):
    result, device = run(monkeypatch, twice(warehouse(432, 16)), settings=settings(), checkpoint=lambda _: None)
    assert device.taps == [] and result["pending"][0]["reason"] == "wheat_already_queued"


@pytest.mark.parametrize("config", [[], {"purchase": True}, {"collect_all": True},
                                   {"automatic_seed_return": False}, {"material_reserve": True},
                                   {"material_reserve": -1}, {"max_per_period": True},
                                   {"max_per_period": 1001}, {"max_per_period": 0}, {"queues": {}},
                                   settings(quantity=0), settings(quantity=True), settings(quantity=17),
                                   settings(period_id=None), settings(period_id=""), settings(period_id=1),
                                   settings(queues=[{"seed": "corn", "quantity": 1}]),
                                   settings(queues=[{"seed": "wheat", "quantity": 1}]*2)])
def test_bad_policy_rejected_without_device_access(config):
    with pytest.raises(ValueError):
        farm.run_home_farm(Replay([]), settings=config)


@pytest.mark.parametrize("bad", [[], {}, state(version=True), state(serial="other"),
                                state(task="home_food"), state(periods=[]), state(periods={"x": True}),
                                state(periods={"x": 1001}), state(in_flight={}),
                                state(in_flight=intent(), periods={"period-1": 15}),
                                state(in_flight=intent(limit=1001), periods={"period-1": 16}),
                                state(in_flight=intent(seed="corn"), periods={"period-1": 16})])
def test_bad_checkpoint_is_preserved_and_never_taps(monkeypatch, bad):
    result, device = run(monkeypatch, [], progress=bad)
    assert result["reason"] == "invalid_checkpoint" and device.taps == []
    assert result["progress"] == bad and result["progress"] is not bad


@pytest.mark.parametrize("bad", [state(extra=float("nan")), state(extra={1, 2}),
                                {"version": False, "extra": float("inf")}])
def test_unserializable_checkpoint_returns_json_blocked_result(monkeypatch, bad):
    result, device = run(monkeypatch, [], progress=bad)
    assert result["reason"] == "invalid_checkpoint" and device.taps == []
    assert result["progress"] is None and result["progress_unserializable"]


@pytest.mark.parametrize("field,value", [("title", "another seed"), ("seed", "corn"),
    ("title_verified", False), ("icon_verified", False), ("destination_verified", False),
    ("owned", None), ("owned", 447), ("quantity", 2), ("quantity", True),
    ("deposit_visible", False), ("plus_visible", False), ("growth_seconds", None), ("yield", 5)])
def test_popup_guards_prevent_deposit(monkeypatch, field, value):
    result, device = run(monkeypatch, twice(warehouse(), warehouse(), popup(**{field: value})),
                         settings=settings(1), checkpoint=lambda _: None)
    assert result["reason"] == "seed_or_quantity_unverified"
    assert device.taps == [(123, 616)]
    assert result["progress"]["in_flight"] is None


@pytest.mark.parametrize("value", [1, 3, None, True])
def test_every_plus_requires_exact_increment(monkeypatch, value):
    result, device = run(monkeypatch, twice(warehouse(), warehouse(), popup(), popup(value)),
                         settings=settings(2), checkpoint=lambda _: None)
    assert result["reason"] == "quantity_transition_unverified"
    assert device.taps == [(123, 616), (226, 465)]


def test_owned_reserve_caps_quantity(monkeypatch):
    result, device = run(monkeypatch, deposit_frames(2), settings=settings(material_reserve=446),
                         checkpoint=lambda _: None)
    assert result["deposited"][0]["quantity"] == 2
    assert device.taps.count((226, 465)) == 1
    assert result["progress"]["last_receipt"]["after"]["owned"] == 446


def test_reserve_exhausted_never_opens_popup(monkeypatch):
    result, device = run(monkeypatch, twice(warehouse()), settings=settings(material_reserve=448))
    assert device.taps == [] and result["pending"][0]["reason"] == "material_reserve"


def test_default_period_limit_is_one(monkeypatch):
    config = settings()
    del config["max_per_period"]
    result, device = run(monkeypatch, deposit_frames(1), settings=config, checkpoint=lambda _: None)
    assert result["deposited"][0]["quantity"] == 1 and device.taps == [(123, 616), (165, 515)]


def test_charge_survives_queue_consumption_and_period_roundtrip(monkeypatch):
    progress = state(periods={"period-1": 16, "period-2": 1})
    result, device = run(monkeypatch, twice(warehouse(432)), progress=progress, settings=settings())
    assert device.taps == [] and result["progress"]["periods"] == progress["periods"]


def test_new_period_has_separate_bounded_allowance(monkeypatch):
    result, _ = run(monkeypatch, deposit_frames(1), progress=state(periods={"old": 16}),
                    settings=settings(1), checkpoint=lambda _: None)
    assert result["progress"]["periods"] == {"old": 16, "period-1": 1}


def test_remaining_period_budget_caps_batch(monkeypatch):
    result, _ = run(monkeypatch, deposit_frames(2), progress=state(periods={"period-1": 14}),
                    settings=settings(), checkpoint=lambda _: None)
    assert result["deposited"][0]["quantity"] == 2 and result["progress"]["periods"]["period-1"] == 16


@pytest.mark.parametrize("maximum", [17, 64, 1000])
def test_larger_period_limit_is_independent_of_batch_size(maximum):
    config = farm._settings(settings(16, max_per_period=maximum))
    assert config["max_per_period"] == maximum and config["queues"][0]["quantity"] == 16
    assert farm.deposit_quantity(owned=2000, requested=16, reserve=100, maximum=maximum, charged=16) == min(16, maximum-16)


def test_per_visit_target_is_not_reduced_by_previous_visits(monkeypatch):
    result, device = run(monkeypatch, deposit_frames(1), progress=state(periods={"period-1": 16}),
                         settings=settings(1, max_per_period=64), checkpoint=lambda _: None)
    assert result["deposited"][0]["quantity"] == 1
    assert result["progress"]["periods"]["period-1"] == 17 and device.taps.count((165, 515)) == 1


def test_repeated_empty_warehouse_batches_stop_at_daily_cap(monkeypatch):
    config = settings(16, max_per_period=64, material_reserve=100)
    progress, owned, deposits = None, 448, 0
    for visit in range(1, 5):
        result, device = run(monkeypatch, deposit_frames(16, owned=owned, after=warehouse(owned-16)),
                             progress=progress, settings=config, checkpoint=lambda _: None)
        assert result["verified"] and result["deposited"][0]["quantity"] == 16
        assert result["deposited"][0]["queue_consumed_before_observation"] is True
        assert result["progress"]["periods"] == {"period-1": 16*visit}
        assert device.taps.count((165, 515)) == 1
        progress, owned = result["progress"], owned-16
        deposits += 1
    capped, device = run(monkeypatch, twice(warehouse(owned)), progress=progress,
                         settings=config, checkpoint=lambda _: None)
    assert capped["ok"] and capped["deposited"] == [] and device.taps == []
    assert capped["progress"]["periods"] == {"period-1": 64} and deposits == 4
    assert owned == 384 and owned >= config["material_reserve"]


def test_larger_budget_never_replenishes_nonempty_queue(monkeypatch):
    result, device = run(monkeypatch, twice(warehouse(432, 1)), progress=state(periods={"period-1": 16}),
                         settings=settings(16, max_per_period=64), checkpoint=lambda _: None)
    assert result["pending"][0]["reason"] == "wheat_already_queued" and device.taps == []
    assert result["progress"]["periods"]["period-1"] == 16


def test_reserve_limits_repeated_batches_before_daily_cap(monkeypatch):
    config = settings(16, max_per_period=64, material_reserve=100)
    progress, owned = None, 120
    for quantity in (16, 4):
        result, device = run(monkeypatch, deposit_frames(quantity, owned=owned, after=warehouse(owned-quantity)),
                             progress=progress, settings=config, checkpoint=lambda _: None)
        assert result["verified"] and result["deposited"][0]["quantity"] == quantity
        assert device.taps.count((165, 515)) == 1
        progress, owned = result["progress"], owned-quantity
    stopped, device = run(monkeypatch, twice(warehouse(owned)), progress=progress,
                          settings=config, checkpoint=lambda _: None)
    assert stopped["pending"][0]["reason"] == "material_reserve" and device.taps == []
    assert owned == 100 and stopped["progress"]["periods"]["period-1"] == 20


def test_maximum_period_ledger_and_last_batch_are_valid(monkeypatch):
    result, device = run(monkeypatch, deposit_frames(16), progress=state(periods={"period-1": 984}),
                         settings=settings(16, max_per_period=1000), checkpoint=lambda _: None)
    assert result["verified"] and result["progress"]["periods"] == {"period-1": 1000}
    assert device.taps.count((165, 515)) == 1
    stopped, device = run(monkeypatch, twice(warehouse(432)), progress=result["progress"],
                          settings=settings(16, max_per_period=1000), checkpoint=lambda _: None)
    assert stopped["ok"] and device.taps == []


def test_replay_preserves_period_budget_larger_than_one_batch(monkeypatch):
    flight = intent(16, charged_before=984, limit=1000)
    progress = state(in_flight=flight, periods={"period-1": 1000})
    result, device = run(monkeypatch, twice(warehouse(432, 16)), progress=progress,
                         settings=settings(16, max_per_period=1000), checkpoint=lambda _: None)
    assert result["verified"] and device.taps == []
    assert result["progress"]["periods"] == {"period-1": 1000}


def test_missing_checkpoint_prevents_any_deposit_input(monkeypatch):
    result, device = run(monkeypatch, twice(warehouse()), settings=settings())
    assert result["reason"] == "checkpoint_required" and device.taps == []


@pytest.mark.parametrize("mode", ["raise", "false", "async", "awaitable"])
def test_checkpoint_failure_never_spends_and_retains_intent(monkeypatch, mode):
    async def asynchronous(_):
        return None

    def save(snapshot):
        if mode == "raise":
            raise OSError("disk full")
        if mode == "false":
            return False
        return asynchronous(snapshot)

    result, device = run(monkeypatch, deposit_frames(1), settings=settings(1),
                         checkpoint=asynchronous if mode == "async" else save)
    assert result["reason"] == "checkpoint_error" and device.taps == [(123, 616)]
    assert result["progress"]["in_flight"] is not None
    assert result["progress"]["periods"] == {"period-1": 1}


def test_callback_mutation_does_not_change_intent(monkeypatch):
    def mutate(snapshot):
        snapshot["in_flight"] = None
        snapshot["periods"].clear()

    result, _ = run(monkeypatch, deposit_frames(), settings=settings(), checkpoint=mutate)
    assert result["verified"] and result["progress"]["periods"] == {"period-1": 16}


def test_write_ahead_happens_before_tap(monkeypatch):
    monkeypatch.setattr(farm, "detect_farm", lambda obs: obs)
    saved = []
    device = Replay(deposit_frames(1))
    original = device.tap

    def tap(*xy):
        if xy == (165, 515):
            assert saved[-1]["in_flight"]["quantity"] == 1
            assert saved[-1]["periods"]["period-1"] == 1
        original(*xy)

    device.tap = tap
    result = farm.run_home_farm(device, settings=settings(1), checkpoint=saved.append, sleep=lambda _: None)
    assert result["verified"]


def test_tap_exception_retains_charge_and_replays_without_input(monkeypatch):
    result, device = run(monkeypatch, deposit_frames(), settings=settings(), checkpoint=lambda _: None,
                         fail_tap=(165, 515))
    assert result["reason"] == "tap_error" and device.taps.count((165, 515)) == 1
    assert result["progress"]["in_flight"] is not None
    resumed, replay = run(monkeypatch, twice(warehouse(432, 16)), settings=settings(),
                          progress=result["progress"], checkpoint=lambda _: None)
    assert resumed["verified"] and replay.taps == []
    assert resumed["progress"]["in_flight"] is None


def test_capture_failure_after_deposit_does_not_clear_intent(monkeypatch):
    frames = deposit_frames(1)[:-2]+[OSError("lost capture")]
    result, device = run(monkeypatch, frames, settings=settings(1), checkpoint=lambda _: None)
    assert result["reason"] == "screenshot_error" and device.taps.count((165, 515)) == 1
    assert result["progress"]["in_flight"] is not None
    resumed, replay = run(monkeypatch, twice(warehouse(447, 1)), progress=result["progress"],
                          checkpoint=lambda _: None)
    assert resumed["verified"] and replay.taps == []


@pytest.mark.parametrize("config", [None, settings(), settings(period_id="new")])
def test_restart_reconciles_old_intent_even_when_disabled_or_new_period(monkeypatch, config):
    original = in_flight()
    result, device = run(monkeypatch, twice(warehouse(432, 16)), progress=original,
                         settings=config, checkpoint=lambda _: None)
    assert result["verified"] and device.taps == []
    assert result["progress"]["periods"] == {"period-1": 16}
    assert original["in_flight"] is not None


@pytest.mark.parametrize("obs,reason", [(warehouse(448), "uncertain_action_requires_reconciliation"),
    (popup(16), "uncertain_action_requires_reconciliation"),
    (warehouse(433, 16), "uncertain_action_requires_reconciliation"),
    (warehouse(432, 17), "debit_observed_queue_unverified")])
def test_ambiguous_intent_never_repeats(monkeypatch, obs, reason):
    original = in_flight()
    result, device = run(monkeypatch, twice(obs), progress=original,
                         settings=settings(), checkpoint=lambda _: None)
    assert result["reason"] == reason and device.taps == []
    assert result["progress"] == original and result["deposited"] == []


def test_fresh_live_debit_with_empty_queue_verifies_only_deposit(monkeypatch):
    saved = []
    result, device = run(monkeypatch, deposit_frames(1, owned=449, after=warehouse(448)),
                         settings=settings(1, max_per_period=1), checkpoint=saved.append)
    assert result["ok"] and result["verified"] and not result["human_takeover"]
    assert result["reason"] == "home_farm_observed"
    assert result["spend_observed"]["quantity"] == 1
    assert result["queuedseeds"] == result["collected"] == []
    receipt = result["deposited"][0]
    assert receipt["quantity"] == 1 and receipt["queue_consumed_before_observation"] is True
    assert not receipt["queue_verified"] and not receipt["growth_verified"] and not receipt["harvest_verified"]
    assert 0 <= receipt["live_elapsed_seconds"] <= farm._MAX_LIVE_DEPOSIT_AGE
    assert result["progress"]["in_flight"] is None and result["progress"]["periods"] == {"period-1": 1}
    assert saved[-1]["last_receipt"] == receipt
    assert "queue_consumed_before_observation" not in saved[0]["in_flight"]
    assert device.taps == [(123, 616), (165, 515)]
    replayed, replay = run(monkeypatch, twice(warehouse(448)), progress=result["progress"],
                          settings=settings(1, max_per_period=1), checkpoint=saved.append)
    assert replayed["ok"] and replay.taps == [] and replayed["deposited"] == []


@pytest.mark.parametrize("delay,accepted", [(0, True), (10, True), (10.01, False), (-1, False)])
@pytest.mark.parametrize("phase", ["tap", "observation"])
def test_live_empty_queue_receipt_deadline_includes_tap_and_observation(monkeypatch, delay, accepted, phase):
    clock = [100.0]
    monkeypatch.setattr(farm.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(farm, "detect_farm", lambda obs: obs)
    device = Replay(deposit_frames(1, owned=449, after=warehouse(448))+twice(warehouse(448)))
    original_tap, original_screenshot = device.tap, device.screenshot

    def tap(*xy):
        original_tap(*xy)
        if xy == (165, 515) and phase == "tap":
            clock[0] += delay

    def screenshot():
        obs = original_screenshot()
        if obs == warehouse(448) and phase == "observation":
            clock[0] = 100.0+delay
        return obs

    device.tap, device.screenshot = tap, screenshot
    result = farm.run_home_farm(device, settings=settings(1), checkpoint=lambda _: None, sleep=lambda _: None)
    assert result["verified"] is accepted
    assert device.taps == [(123, 616), (165, 515)]
    if accepted:
        assert result["deposited"][0]["live_elapsed_seconds"] == delay
    else:
        assert result["reason"] == "debit_observed_queue_unverified"
        assert result["progress"]["in_flight"] is not None and result["deposited"] == []


@pytest.mark.parametrize("after", [warehouse(449), warehouse(447), warehouse(448, icon_verified=False),
    warehouse(448, destination_verified=False), warehouse(448, queue_verified=False), warehouse(448, seed="corn")])
def test_live_empty_queue_still_requires_exact_verified_wheat_debit(monkeypatch, after):
    frames = deposit_frames(1, owned=449, after=after)+[after]*(farm._POLLS-2)
    result, device = run(monkeypatch, frames,
                         settings=settings(1), checkpoint=lambda _: None)
    assert result["reason"] == "uncertain_action_requires_reconciliation"
    assert not result["verified"] and result["deposited"] == [] and result["progress"]["in_flight"] is not None
    assert device.taps.count((165, 515)) == 1


def test_live_partial_queue_and_exact_debit_prove_deposit_not_growth(monkeypatch):
    result, device = run(monkeypatch, deposit_frames(2, after=warehouse(446, 1)),
                         settings=settings(2), checkpoint=lambda _: None)
    assert result["verified"] and len(result["deposited"]) == 1
    assert result["deposited"][0]["queued_quantity_after"] == 1
    assert not result["deposited"][0]["growth_verified"]
    assert result["progress"]["in_flight"] is None and device.taps.count((165, 515)) == 1


def test_saved_deposit_with_positive_remaining_queue_never_repeats(monkeypatch):
    result, device = run(monkeypatch, twice(warehouse(432, 15)), progress=in_flight(),
                         settings=settings(), checkpoint=lambda _: None)
    assert result["verified"] and result["progress"]["in_flight"] is None
    assert result["progress"]["periods"] == {"period-1": 16}
    assert result["deposited"][0]["queued_quantity_after"] == 15
    assert device.taps == []


@pytest.mark.parametrize("config", [None, settings(max_per_period=64),
                                  settings(max_per_period=64, period_id="new")])
def test_interrupted_fifteen_accounts_exact_debit_and_empty_slots_without_new_deposit(monkeypatch, config):
    original, saved = reserved_fifteen(), []
    original["last_receipt"] = {"previous_verified_receipt": True}
    result, device = run(monkeypatch, twice(warehouse(368)), progress=original,
                         settings=config, checkpoint=saved.append)
    assert result["ok"] and not result["verified"] and not result["human_takeover"]
    assert result["reason"] == "farm_deposit_spend_reconciled" and device.taps == []
    assert result["deposited"] == result["collected"] == []
    receipt, = result["reconciled"]
    assert receipt["resolution"] == "exact_debit_empty_queue"
    assert receipt["intent"] == original["in_flight"] and receipt["intent"]["receipt_seen"] is False
    assert receipt["before"]["owned"] == 383 and receipt["after"] == warehouse(368)
    assert receipt["quantity"] == 15 and receipt["spend_verified"] and receipt["empty_warehouse_verified"]
    assert all(receipt[key] is False for key in
               ("deposit_verified", "queue_verified", "growth_verified", "harvest_verified"))
    assert "queue_consumed_before_observation" not in receipt
    assert result["progress"]["in_flight"] is None and result["progress"]["periods"] == {"period-1": 64}
    assert result["progress"]["last_receipt"] == original["last_receipt"]
    assert result["progress"]["last_reconciliation"] == receipt == saved[0]["last_reconciliation"]
    assert original["in_flight"] is not None
    replayed, replay = run(monkeypatch, twice(warehouse(368)), progress=saved[-1],
                           settings=settings(max_per_period=64), checkpoint=saved.append)
    assert replayed["ok"] and replay.taps == [] and replayed["reconciled"] == replayed["deposited"] == []
    assert replayed["progress"]["periods"] == {"period-1": 64}


@pytest.mark.parametrize("stacks", [((1, 1), (2, 14)), ((1, 1), (2, 13)),
                                   ((2, 15),), ((7, 5), (12, 9)), tuple((i, 1) for i in range(1, 13))])
def test_interrupted_fifteen_verifies_bounded_total_across_all_wheat_slots(monkeypatch, stacks):
    after = stacked_warehouse(368, stacks)
    result, device = run(monkeypatch, twice(after), progress=reserved_fifteen(),
                         settings=settings(period_id="new", max_per_period=64), checkpoint=lambda _: None)
    assert result["ok"] and result["verified"] and device.taps == []
    receipt, = result["deposited"]
    assert receipt["deposit_verified"] and receipt["queue_verified"]
    assert receipt["queued_quantity_after"] == sum(n for _, n in stacks)
    assert receipt["after"] == after and not receipt["growth_verified"] and not receipt["harvest_verified"]
    assert result["reconciled"] == [] and result["progress"]["periods"] == {"period-1": 64}


@pytest.mark.parametrize("stacks", [((1, 1), (2, 15)), ((1, 15), (12, 15))])
def test_interrupted_queue_total_cannot_exceed_reserved_batch(monkeypatch, stacks):
    original = reserved_fifteen()
    result, device = run(monkeypatch, twice(stacked_warehouse(368, stacks)), progress=original,
                         settings=settings(), checkpoint=lambda _: None)
    assert result["reason"] == "debit_observed_queue_unverified" and device.taps == []
    assert result["progress"] == original and result["reconciled"] == result["deposited"] == []


@pytest.mark.parametrize("owned", [383, 369, 367, None, True])
def test_interrupted_empty_queue_never_accounts_inexact_or_unreadable_debit(monkeypatch, owned):
    original = reserved_fifteen()
    result, device = run(monkeypatch, [warehouse(owned)]*farm._POLLS, progress=original,
                         checkpoint=lambda _: pytest.fail("must not save ambiguous spend"))
    assert result["reason"] == "uncertain_action_requires_reconciliation"
    assert result["progress"] == original and device.taps == []


@pytest.mark.parametrize("index", range(12))
def test_interrupted_debit_requires_every_slot_recognized_with_bounded_polls(monkeypatch, index):
    after, original = warehouse(368), reserved_fifteen()
    after["slots"][index].update(verified=False, quantity=None)
    after["queue_verified"] = False
    result, device = run(monkeypatch, [after]*farm._POLLS, progress=original,
                         checkpoint=lambda _: pytest.fail("must not save unknown slots"))
    assert result["reason"] == "uncertain_action_requires_reconciliation" and device.taps == []
    assert len(result["evidence"]["states"]) == farm._POLLS
    assert result["progress"] == original and result["reconciled"] == result["deposited"] == []


@pytest.mark.parametrize("live", [False, True])
def test_occluded_slots_settle_within_original_poll_budget_without_another_deposit(monkeypatch, live):
    occluded = warehouse(368)
    occluded["slots"][0].update(verified=False, quantity=None)
    occluded["slots"][1].update(verified=False, quantity=None)
    occluded["queue_verified"] = False
    frames = [occluded]*4+twice(stacked_warehouse(368, ((1, 1), (2, 14))))
    original = state(periods={"period-1": 49}) if live else reserved_fifteen()
    if live:
        frames = deposit_frames(15, owned=383)[:-2]+frames
    result, device = run(monkeypatch, frames, progress=original,
                         settings=settings(max_per_period=64, material_reserve=100), checkpoint=lambda _: None)
    assert result["verified"] and result["progress"]["periods"] == {"period-1": 64}
    assert device.taps.count((165, 515)) == int(live)
    assert result["deposited"][0]["queued_quantity_after"] == 15
    phase = "after_deposit" if live else "initial"
    assert len([s for s in result["evidence"]["states"] if s["phase"] == phase]) == 6


@pytest.mark.parametrize("field,value", [("queue_verified", False), ("destination_verified", False),
                                       ("icon_verified", False), ("seed", "corn"), ("close_visible", False)])
def test_interrupted_empty_queue_requires_verified_identity_and_page(monkeypatch, field, value):
    original = reserved_fifteen()
    result, device = run(monkeypatch, [warehouse(368, **{field: value})]*farm._POLLS,
                         progress=original, checkpoint=lambda _: pytest.fail("must not reconcile"))
    assert not result["ok"] and result["progress"] == original and device.taps == []


@pytest.mark.parametrize("mutation", ["boolean_quantity", "boolean_slot", "missing_stack", "unknown_seed",
                                     "duplicate_slot", "negative_quantity"])
def test_inconsistent_multi_slot_queue_is_not_reconciliation_evidence(monkeypatch, mutation):
    after = stacked_warehouse(368, ((1, 1), (2, 14)))
    if mutation == "boolean_quantity":
        after["queuedseeds"][0]["quantity"] = True
    elif mutation == "boolean_slot":
        after["queuedseeds"][0]["slot"] = True
    elif mutation == "missing_stack":
        after["queuedseeds"].pop()
    elif mutation == "unknown_seed":
        after["slots"][1]["seed"] = after["queuedseeds"][1]["seed"] = "corn"
    elif mutation == "duplicate_slot":
        after["slots"][1]["slot"] = after["queuedseeds"][1]["slot"] = 1
    else:
        after["slots"][1]["quantity"] = after["queuedseeds"][1]["quantity"] = -1
    original = reserved_fifteen()
    result, device = run(monkeypatch, [after]*farm._POLLS, progress=original,
                         checkpoint=lambda _: pytest.fail("must not save contradictory slots"))
    assert result["reason"] == "uncertain_action_requires_reconciliation"
    assert result["progress"] == original and device.taps == []


def test_interrupted_empty_queue_without_checkpoint_cannot_release_intent(monkeypatch):
    original = reserved_fifteen()
    result, device = run(monkeypatch, twice(warehouse(368)), progress=original)
    assert result["reason"] == "checkpoint_required" and result["progress"] == original
    assert result["reconciled"] == result["deposited"] == [] and device.taps == []


def test_interrupted_empty_queue_needs_two_matching_observations(monkeypatch):
    original = reserved_fifteen()
    result, device = run(monkeypatch, [warehouse(368), warehouse(369)]*(farm._POLLS//2), progress=original,
                         checkpoint=lambda _: pytest.fail("must not save unstable observation"))
    assert result["reason"] == "unconfirmed_page" and result["progress"] == original and device.taps == []


@pytest.mark.parametrize("failure", ["tap", "screenshot"])
def test_uncertain_live_action_resume_accounts_spend_without_verifying_deposit(monkeypatch, failure):
    frames = deposit_frames(1, after=warehouse(447))
    if failure == "screenshot":
        frames = frames[:-2]+[OSError("lost capture")]
    result, device = run(monkeypatch, frames, settings=settings(1), checkpoint=lambda _: None,
                         fail_tap=(165, 515) if failure == "tap" else None)
    assert result["reason"] == ("tap_error" if failure == "tap" else "screenshot_error")
    assert result["progress"]["in_flight"] is not None and device.taps.count((165, 515)) == 1
    resumed, replay = run(monkeypatch, twice(warehouse(447)), progress=result["progress"],
                          settings=settings(1), checkpoint=lambda _: None)
    assert resumed["reason"] == "farm_deposit_spend_reconciled" and not resumed["verified"]
    assert resumed["progress"]["in_flight"] is None and replay.taps == []
    assert resumed["deposited"] == [] and resumed["progress"]["periods"] == {"period-1": 1}
    assert resumed["reconciled"][0]["intent"] == result["progress"]["in_flight"]


def test_persisted_live_receipt_flags_cannot_verify_deposit(monkeypatch):
    progress = in_flight(1)
    progress["in_flight"].update(queue_consumed_before_observation=True, live_elapsed_seconds=0)
    progress["_live_deposit"] = {"acknowledged": True, "started_at": 0}
    result, device = run(monkeypatch, twice(warehouse(447)), progress=progress,
                         settings=settings(1), checkpoint=lambda _: None)
    assert result["reason"] == "farm_deposit_spend_reconciled" and not result["verified"]
    assert result["deposited"] == [] and device.taps == []
    assert result["reconciled"][0]["deposit_verified"] is False
    assert "queue_consumed_before_observation" not in result["reconciled"][0]


def test_live_receipt_save_failure_retains_intent_and_resume_only_accounts_spend(monkeypatch):
    saved = []

    def save(snapshot):
        if snapshot["in_flight"] is None:
            raise OSError("receipt not saved")
        saved.append(snapshot)

    result, device = run(monkeypatch, deposit_frames(1, after=warehouse(447)),
                         settings=settings(1), checkpoint=save)
    assert result["reason"] == "checkpoint_error" and result["deposited"] == []
    assert result["progress"] == saved[0] and result["progress"]["in_flight"] is not None
    assert device.taps.count((165, 515)) == 1
    resumed, replay = run(monkeypatch, twice(warehouse(447)), progress=result["progress"],
                          settings=settings(1), checkpoint=lambda _: None)
    assert resumed["reason"] == "farm_deposit_spend_reconciled" and replay.taps == []
    assert not resumed["verified"] and resumed["deposited"] == []
    assert resumed["reconciled"][0]["intent"] == saved[0]["in_flight"]


@pytest.mark.parametrize("queued", [0, 16])
def test_receipt_persistence_failure_restores_in_flight(monkeypatch, queued):
    def reject(_):
        return False

    original = in_flight()
    result, device = run(monkeypatch, twice(warehouse(432, queued)), progress=original, checkpoint=reject)
    assert result["reason"] == "checkpoint_error" and result["progress"] == original
    assert result["deposited"] == result["reconciled"] == [] and device.taps == []


def test_after_checkpoint_changed_popup_never_spends(monkeypatch):
    frames = twice(warehouse(), warehouse(), popup(), popup(), popup(owned=447))
    result, device = run(monkeypatch, frames, settings=settings(1), checkpoint=lambda _: None)
    assert result["reason"] == "seed_changed_after_checkpoint"
    assert device.taps == [(123, 616)] and result["progress"]["in_flight"] is not None


def test_initial_popup_without_source_cannot_authorize_deposit(monkeypatch):
    result, device = run(monkeypatch, twice(popup()), settings=settings(), checkpoint=lambda _: None)
    assert result["reason"] == "warehouse_source_required" and device.taps == []


@pytest.mark.parametrize("obs", [warehouse(owned=None), warehouse(icon_verified=False),
                                warehouse(destination_verified=False), warehouse(queue_verified=False)])
def test_bad_source_cannot_spend(monkeypatch, obs):
    result, device = run(monkeypatch, twice(obs), settings=settings(), checkpoint=lambda _: None)
    assert result["reason"] == "warehouse_unverified" and device.taps == []


def test_source_change_never_selects_seed(monkeypatch):
    result, device = run(monkeypatch, twice(warehouse(), warehouse(447)),
                         settings=settings(), checkpoint=lambda _: None)
    assert result["reason"] == "warehouse_changed_before_input" and device.taps == []


def test_unknown_frames_and_screenshot_failure_never_tap(monkeypatch):
    for frames, reason in [([page("unknown")]*farm._POLLS, "unconfirmed_page"),
                           ([OSError("capture failed")], "screenshot_error"),
                           ([warehouse(448), warehouse(447)]*10, "unconfirmed_page")]:
        result, device = run(monkeypatch, frames, settings=settings())
        assert result["reason"] == reason and device.taps == []


def test_stale_source_never_taps(monkeypatch):
    instance = farm._FarmRun(Replay([]), farm._settings(settings()), None, lambda _: None, lambda _: None)
    instance.last = warehouse()
    instance.last_at = 0
    monkeypatch.setattr(farm.time, "monotonic", lambda: farm._MAX_FRAME_AGE+1)
    with pytest.raises(farm._Stop, match="stale_source"):
        instance.tap("select_wheat", (123, 616))
    assert instance.device.taps == []


def test_quantity_planner_rejects_bad_values_and_bounds_every_limit():
    args = {"owned": 10, "requested": 16, "reserve": 5, "maximum": 16, "charged": 2}
    assert farm.deposit_quantity(**args) == 5
    assert farm.deposit_quantity(**(args | {"charged": 16})) == 0
    assert farm.deposit_quantity(**(args | {"maximum": 3})) == 1
    assert farm.deposit_quantity(**(args | {"owned": None})) == 0
    assert farm.deposit_quantity(**(args | {"requested": True})) == 0


@pytest.mark.parametrize("name", ["farm_live_subset_1796115251236", "farm_live_chest_animation_1796115696106"])
def test_real_single_quality_collection_and_animated_chest(name):
    rgb = capture(name)
    obs = farm.detect_farm(rgb)
    assert obs["collect_ready"] and obs["collection"] == "ready"
    assert obs["items"] == [{"item": "wheat", "quality": 2, "quantity": 22}]
    assert obs["experience"] == 80


def test_manifest_crops_and_transition_sources_are_hash_verified():
    manifest = json.loads((farm.ASSETS / "manifest.json").read_text())
    for name, spec in manifest["anchors"].items():
        source = capture(spec["capture"])
        path = farm.ASSETS / (name+".png")
        assert hashlib.sha256(path.read_bytes()).hexdigest() == spec["png_sha256"]
        assert manifest["sources"][spec["capture"]] == spec["sha256"]
        x0, y0, x1, y1 = spec["box"]
        with Image.open(path) as image:
            assert image.format == "PNG"
            assert np.array_equal(np.asarray(image.convert("RGB")), source[y0:y1, x0:x1])
    for name, digest in manifest["sources"].items():
        capture(name)
        meta = json.loads((STORE / "captures" / (name+".json")).read_text())
        assert meta["sha256"] == digest and meta["width"] == 1280 and meta["height"] == 720
    for transition in manifest["transitions"]:
        assert transition["before"] in manifest["sources"] and transition["after"] in manifest["sources"]
    assert manifest["collection"]["verified"] is True
    assert not manifest["collection"]["growth_verified"]


def test_real_single_quality_receipt_matches_its_observed_extra_yield():
    before = farm.detect_farm(capture("farm_live_subset_1796115251236"))
    receipt = farm.detect_farm(capture("farm_live_subset_receipt_1796116214292"))
    assert receipt["reward_verified"]
    assert receipt["items"] == [
        {"item": "wheat", "quality": 2, "quantity": 20, "extra": False},
        {"item": "wheat", "quality": 2, "quantity": 2, "extra": True}]
    assert farm._harvest_matches(receipt, before)


@pytest.mark.parametrize("name", ["farm_ready_1796107386840", "farm_seed_close_1796107582875"])
def test_real_farm_overview_is_not_growth_or_collection_proof(name):
    obs = farm.detect_farm(capture(name))
    assert obs["page"] == "home_farm" and obs["seed_entry"]
    assert obs["collection"] == "empty" and not obs["collect_ready"] and not obs["growth_verified"]


@pytest.mark.parametrize("name,owned", [("farm_seeds_open_1796107401262", 449),
    ("farm_wheat_deposit_1796107485413", 448), ("farm_wheat_queued_1796107503537", 448)])
def test_real_empty_warehouse_does_not_infer_queued_seeds(name, owned):
    obs = farm.detect_farm(capture(name))
    assert farm._warehouse(obs) and obs["owned"] == owned
    assert obs["queuedseeds"] == [] and all(s["quantity"] == 0 for s in obs["slots"])


@pytest.mark.parametrize("name,owned,quantity", [("farm_wheat_add_1796107449726", 449, 1),
    ("farm_quantity_reopen_1796107537911", 448, 1), ("farm_quantity_sixteen_1796107544032", 448, 16)])
def test_real_quantity_identity_and_counters(name, owned, quantity):
    assert farm._popup(farm.detect_farm(capture(name)), owned, quantity)


def test_real_sixteen_deposit_is_exact_queue_proof():
    obs = farm.detect_farm(capture("farm_sixteen_deposit_1796107564887"))
    assert farm._warehouse(obs) and obs["owned"] == 432
    assert obs["queuedseeds"] == [{"slot": 1, "seed": "wheat", "quantity": 16}]
    before = farm.detect_farm(capture("farm_wheat_queued_1796107503537"))
    quantity = farm.detect_farm(capture("farm_quantity_sixteen_1796107544032"))
    progress = in_flight()
    progress["in_flight"].update(before=before, popup=quantity)
    saved = []
    result = farm.run_home_farm(Replay(twice(capture("farm_sixteen_deposit_1796107564887"))),
                                progress=progress, checkpoint=saved.append, sleep=lambda _: None)
    assert result["verified"] and result["progress"]["in_flight"] is None


def test_current_383_to_368_capture_reconciles_spend_without_verifying_deposit():
    # farm_goal_deposit_pending_1796122200000, captured 2026-12-01T10:53:26Z.
    frame = captured_original("681bbf5622871d98a7b08f89900237cfac1ce7f769def94adf85d58752f8acb3")
    observed = farm.detect_farm(frame)
    assert farm._warehouse(observed) and observed["owned"] == 368 and observed["queuedseeds"] == []
    progress, saved = reserved_fifteen(), []
    progress["in_flight"]["period_id"] = "2026-12-01"
    progress["periods"] = {"2026-12-01": 64}
    device = Replay(twice(frame))
    result = farm.run_home_farm(device, progress=progress, checkpoint=saved.append,
                                settings=settings(period_id="2026-12-01", max_per_period=64, material_reserve=100),
                                sleep=lambda _: None)
    assert result["ok"] and not result["verified"] and device.taps == []
    assert result["deposited"] == result["collected"] == []
    assert result["reconciled"][0]["intent"] == progress["in_flight"]
    assert result["reconciled"][0]["after"] == observed
    assert saved[-1]["in_flight"] is None and saved[-1]["periods"] == {"2026-12-01": 64}


@pytest.mark.parametrize("index", range(12))
def test_captured_wheat_icon_and_quantity_translate_to_each_warehouse_slot(index):
    original = capture("farm_sixteen_deposit_1796107564887")
    frame = capture("farm_seeds_open_1796107401262").copy()
    dx, dy = farm._SEED_SLOT_OFFSETS[index]
    for x0, y0, x1, y1 in ((287, 220, 350, 284), (298, 289, 331, 309)):
        frame[y0+dy:y1+dy, x0+dx:x1+dx] = original[y0:y1, x0:x1]
    observed = farm.detect_farm(frame)
    assert farm._warehouse(observed)
    assert observed["queuedseeds"] == [{"slot": index+1, "seed": "wheat", "quantity": 16}]
    assert observed["slots"][index] == {"slot": index+1, "seed": "wheat", "quantity": 16, "verified": True}


@pytest.mark.parametrize("index", [0, 1, 6, 11])
@pytest.mark.parametrize("occlude", ["icon", "quantity"])
def test_translated_unknown_icon_or_counter_never_becomes_verified_wheat_or_empty(index, occlude):
    original = capture("farm_sixteen_deposit_1796107564887")
    frame = capture("farm_seeds_open_1796107401262").copy()
    dx, dy = farm._SEED_SLOT_OFFSETS[index]
    boxes = ((287, 220, 350, 284), (298, 289, 331, 309))
    for x0, y0, x1, y1 in boxes:
        frame[y0+dy:y1+dy, x0+dx:x1+dx] = original[y0:y1, x0:x1]
    x0, y0, x1, y1 = boxes[occlude == "quantity"]
    frame[y0+dy:y1+dy, x0+dx:x1+dx] = 0
    observed = farm.detect_farm(frame)
    assert not observed["slots"][index]["verified"] and not farm._warehouse(observed)


def test_real_one_seed_live_debit_and_empty_queue_is_deposit_only():
    before = capture("farm_seeds_open_1796107401262")
    quantity = capture("farm_wheat_add_1796107449726")
    after = capture("farm_wheat_deposit_1796107485413")
    frames = twice(before, before, quantity, quantity, quantity, after)
    device, saved = Replay(frames), []
    config = settings(1, max_per_period=1)
    result = farm.run_home_farm(device, settings=config, checkpoint=saved.append, sleep=lambda _: None)
    assert result["ok"] and result["verified"]
    assert device.taps == [(123, 616), (165, 515)]
    receipt = result["deposited"][0]
    assert receipt["before"]["owned"] == 449 and receipt["after"]["owned"] == 448
    assert receipt["quantity"] == 1 and receipt["queue_consumed_before_observation"] is True
    assert not receipt["queue_verified"] and not receipt["growth_verified"] and not receipt["harvest_verified"]
    assert result["queuedseeds"] == result["collected"] == []
    assert saved[-1]["in_flight"] is None and saved[-1]["periods"] == {"period-1": 1}
    # A later empty screen can account for the exact debit, but cannot prove
    # that the interrupted action was a deposit or that workers consumed it.
    replay = Replay(twice(capture("farm_wheat_queued_1796107503537")))
    resumed = farm.run_home_farm(replay, progress=saved[0], settings=config,
                                 checkpoint=lambda _: None, sleep=lambda _: None)
    assert resumed["reason"] == "farm_deposit_spend_reconciled" and replay.taps == []
    assert not resumed["verified"] and resumed["deposited"] == []
    assert resumed["reconciled"][0]["intent"] == saved[0]["in_flight"]


@pytest.mark.parametrize("name", ["farm_quantity_sixteen_1796107544032", "farm_seeds_open_1796107401262"])
def test_modal_veil_never_authorizes_controls(name):
    frame = (capture(name).astype(float)*0.45).astype(np.uint8)
    assert farm.detect_farm(frame)["page"] not in {"farm_seeds", "farm_quantity"}


@pytest.mark.parametrize("frame", [None, np.zeros((720, 1280, 3)), np.zeros((360, 640, 3), dtype=np.uint8)])
def test_invalid_rgb_rejected(frame):
    assert farm.detect_farm(frame) == {"page": "unknown", "reason": "invalid_rgb"}


def test_unknown_seed_icon_never_authorizes_wheat():
    frame = capture("farm_quantity_sixteen_1796107544032").copy()
    frame[576:649, 91:165] = 0
    obs = farm.detect_farm(frame)
    assert not farm._popup(obs, 448, 16)
    assert obs["owned"] is None


def test_unknown_queue_or_unreadable_counter_fails_closed():
    for box in [(287, 220, 350, 284), (290, 290, 343, 310)]:
        frame = capture("farm_sixteen_deposit_1796107564887").copy()
        x0, y0, x1, y1 = box
        frame[y0:y1, x0:x1] = 0
        obs = farm.detect_farm(frame)
        assert not farm._warehouse(obs) and not obs["queue_verified"]


def test_collect_saves_intent_and_receipt_before_claim_and_close(monkeypatch):
    monkeypatch.setattr(farm, "detect_farm", lambda obs: obs)
    device, saved = Replay(collect_frames()), []
    original = device.tap

    def tap(*xy):
        if xy == (1000, 651):
            assert saved[-1]["in_flight"] == collect_flight()["in_flight"]
        elif xy == (1231, 130):
            assert saved[-1]["in_flight"]["receipt"] == harvest()
        original(*xy)

    device.tap = tap
    result = farm.run_home_farm(device, checkpoint=saved.append, sleep=lambda _: None)
    assert device.taps == [(1000, 651), (1231, 130), (1160, 642)]
    assert result["ok"] and result["verified"] and result["completed"]
    receipt = result["collected"][0]
    assert receipt["items"] == farm_overview()["items"] and receipt["experience"] == 464
    assert receipt["before"] == farm_overview() and receipt["after"] == farm_overview(ready=False)
    assert receipt["receipt"] == harvest() and receipt["harvest_verified"] and not receipt["growth_verified"]
    assert result["progress"]["in_flight"] is None and result["progress"]["last_collection"] == receipt
    assert result["progress"]["periods"] == {} and result["deposited"] == []


def test_collect_then_bounded_deposit_in_one_visit(monkeypatch):
    frames = collect_frames()[:-2]+deposit_frames(1, after=warehouse(447))
    result, device = run(monkeypatch, frames, settings=settings(1, max_per_period=1), checkpoint=lambda _: None)
    assert result["ok"] and len(result["collected"]) == len(result["deposited"]) == 1
    assert device.taps == [(1000, 651), (1231, 130), (1160, 642), (123, 616), (165, 515)]
    assert result["progress"]["periods"] == {"period-1": 1}


def test_empty_farm_never_claims(monkeypatch):
    result, device = run(monkeypatch, twice(farm_overview(ready=False), warehouse()))
    assert result["ok"] and result["collected"] == [] and result["deferred"] == []
    assert device.taps == [(1160, 642)]


@pytest.mark.parametrize("field,value", [("collect_ready", False), ("experience", None),
    ("items", []), ("collection", "unverified")])
def test_unverified_farm_never_claims(monkeypatch, field, value):
    result, device = run(monkeypatch, [farm_overview(**{field: value})]*8 + twice(warehouse()),
                         checkpoint=lambda _: None)
    assert result["collected"] == [] and device.taps == [(1160, 642)]
    assert result["deferred"][0]["reason"] == "farm_collection_unobserved_or_unverified"


def test_collect_requires_durable_checkpoint(monkeypatch):
    result, device = run(monkeypatch, twice(farm_overview()))
    assert result["reason"] == "checkpoint_required" and device.taps == []


@pytest.mark.parametrize("mode", ["raise", "false", "async"])
def test_collect_intent_save_failure_never_claims(monkeypatch, mode):
    async def asynchronous(_):
        return None

    def save(_):
        if mode == "raise":
            raise OSError("disk full")
        return False

    result, device = run(monkeypatch, collect_frames(), checkpoint=asynchronous if mode == "async" else save)
    assert result["reason"] == "checkpoint_error" and device.taps == []
    assert result["progress"]["in_flight"]["kind"] == "collect"


@pytest.mark.parametrize("stage", ["before", "after_checkpoint"])
def test_changing_farm_before_claim_is_not_clicked(monkeypatch, stage):
    changed = farm_overview(experience=468)
    frames = twice(farm_overview(), changed) if stage == "before" else twice(farm_overview(), farm_overview(), changed)
    result, device = run(monkeypatch, frames, checkpoint=lambda _: None)
    assert result["reason"] == ("farm_collection_changed_before_input" if stage == "before"
                                else "farm_collection_changed_after_checkpoint")
    assert device.taps == []


def test_collect_tap_failure_reconciles_matching_receipt_without_claiming_again(monkeypatch):
    result, device = run(monkeypatch, collect_frames(), checkpoint=lambda _: None, fail_tap=(1000, 651))
    assert result["reason"] == "tap_error" and device.taps == [(1000, 651)]
    assert result["progress"]["in_flight"]["receipt"] is None
    resumed, replay = run(monkeypatch, twice(harvest(), harvest(), farm_overview(ready=False), warehouse()),
                          progress=result["progress"], checkpoint=lambda _: None)
    assert resumed["verified"] and replay.taps == [(1231, 130), (1160, 642)]
    assert len(resumed["collected"]) == 1


@pytest.mark.parametrize("obs", [farm_overview(), farm_overview(ready=False), warehouse()])
def test_collection_without_saved_receipt_never_infers_success_or_retries(monkeypatch, obs):
    progress = collect_flight()
    result, device = run(monkeypatch, twice(obs), progress=progress, checkpoint=lambda _: None)
    assert result["reason"] == "uncertain_collection_requires_reconciliation"
    assert result["progress"] == progress and device.taps == [] and result["collected"] == []


def test_unowned_farm_receipt_is_not_closed_or_claimed(monkeypatch):
    result, device = run(monkeypatch, twice(harvest()), checkpoint=lambda _: None)
    assert result["reason"] == "farm_harvest_without_collection_intent" and device.taps == []


@pytest.mark.parametrize("field,value", [("farm_band_verified", False), ("experience", 465),
    ("close_visible", False), ("reward_verified", False), ("items", []),
    ("items", [{"item": "wheat", "quality": 1, "quantity": 123, "extra": False}])])
def test_mismatched_farm_receipt_is_not_closed(monkeypatch, field, value):
    frames = twice(farm_overview(), farm_overview(), farm_overview(), harvest(**{field: value}))
    result, device = run(monkeypatch, frames, checkpoint=lambda _: None)
    assert result["reason"] == "farm_collection_receipt_mismatch"
    assert device.taps == [(1000, 651)] and result["collected"] == []
    assert result["progress"]["in_flight"]["receipt"] is None


def test_receipt_requires_quality_specific_sums_not_only_total():
    receipt = harvest()
    receipt["items"][0]["quantity"] += 1
    receipt["items"][1]["quantity"] -= 1
    assert not farm._harvest_matches(receipt, farm_overview())
    receipt = harvest()
    receipt["items"][3]["extra"] = False
    assert not farm._harvest_matches(receipt, farm_overview())


def test_receipt_save_failure_prevents_close_and_retains_initial_intent(monkeypatch):
    def save(p):
        if p["in_flight"]["receipt"] is not None:
            return False
        return None

    result, device = run(monkeypatch, collect_frames(), checkpoint=save)
    assert result["reason"] == "checkpoint_error" and device.taps == [(1000, 651)]
    assert result["progress"]["in_flight"] == collect_flight()["in_flight"]


def test_close_failure_retains_receipt_and_resumes_from_empty_farm(monkeypatch):
    result, device = run(monkeypatch, collect_frames(), checkpoint=lambda _: None, fail_tap=(1231, 130))
    assert result["reason"] == "tap_error" and device.taps == [(1000, 651), (1231, 130)]
    assert result["progress"]["in_flight"]["receipt"] == harvest()
    resumed, replay = run(monkeypatch, twice(farm_overview(ready=False), warehouse()),
                          progress=result["progress"], checkpoint=lambda _: None)
    assert resumed["verified"] and replay.taps == [(1160, 642)] and resumed["progress"]["in_flight"] is None


def test_receipt_close_requires_verified_empty_farm(monkeypatch):
    frames = twice(farm_overview(), farm_overview(), farm_overview(), harvest(), harvest(), farm_overview())
    result, device = run(monkeypatch, frames, checkpoint=lambda _: None)
    assert result["reason"] == "uncertain_collection_requires_reconciliation" and result["collected"] == []
    assert result["progress"]["in_flight"]["receipt"] == harvest()
    assert device.taps == [(1000, 651), (1231, 130)]


def test_collection_commit_failure_keeps_receipt_for_replay(monkeypatch):
    def save(p):
        return p["in_flight"] is not None

    result, device = run(monkeypatch, collect_frames(), checkpoint=save)
    assert result["reason"] == "checkpoint_error" and result["collected"] == []
    assert result["progress"]["in_flight"]["receipt"] == harvest()
    assert device.taps == [(1000, 651), (1231, 130)]


@pytest.mark.parametrize("flight", [{"kind": "collect"},
    {"kind": "collect", "before": farm_overview(ready=False), "receipt": None},
    {"kind": "collect", "before": farm_overview(), "receipt": harvest(experience=1)}])
def test_bad_collection_checkpoint_never_accesses_device(monkeypatch, flight):
    result, device = run(monkeypatch, [], progress=state(in_flight=flight))
    assert result["reason"] == "invalid_checkpoint" and device.taps == []


def test_actual_harvest_chain_and_blank_transition():
    before = capture("farm_live_harvest_ready_1796111293606")
    blank = capture("farm_live_harvest_tap_1796111331039")
    receipt = capture("farm_live_harvest_receipt_1796111362472")
    after = capture("farm_live_harvest_close_1796111451911")
    seeds = capture("farm_wheat_queued_1796107503537")
    assert farm.detect_farm(before) == farm_overview()
    assert farm.detect_farm(receipt) == harvest()
    assert farm.detect_farm(after) == farm_overview(ready=False)
    assert farm.detect_farm(blank)["page"] == "unknown"
    saved = []
    device = Replay(twice(before, before, before)+[blank]+twice(receipt, receipt, after, seeds))
    result = farm.run_home_farm(device, checkpoint=saved.append, sleep=lambda _: None)
    assert result["ok"] and result["verified"]
    assert device.taps == [(1000, 651), (1231, 130), (1160, 642)]
    assert result["collected"][0]["items"] == farm_overview()["items"]
    assert saved[-1]["in_flight"] is None


def test_actual_scheduler_harvest_reconciles_exact_quantities_and_experience():
    frame = capture("farm_harvest_scheduler_mismatch_1796119200000")
    before = farm_overview(experience=640, items=[
        {"item": "wheat", "quality": 1, "quantity": 114},
        {"item": "wheat", "quality": 2, "quantity": 48}])
    receipt = farm.detect_farm(frame)
    assert receipt["reward_verified"] and receipt["experience"] == 640
    assert receipt["items"] == [
        {"item": "wheat", "quality": 2, "quantity": 48, "extra": False},
        {"item": "wheat", "quality": 1, "quantity": 112, "extra": False},
        {"item": "wheat", "quality": 1, "quantity": 2, "extra": True}]
    assert farm._harvest_matches(receipt, before)
    for index in range(3):
        changed = copy.deepcopy(receipt)
        changed["items"][index]["quantity"] += 1
        assert not farm._harvest_matches(changed, before)
    assert not farm._harvest_matches({**receipt, "experience": 641}, before)
    after = capture("farm_live_harvest_close_1796111451911")
    seeds = capture("farm_wheat_queued_1796107503537")
    device = Replay(twice(frame, frame, after, seeds))
    saved = []
    progress = state(in_flight={"kind": "collect", "before": before, "receipt": None})
    result = farm.run_home_farm(device, progress=progress, checkpoint=saved.append, sleep=lambda _: None)
    assert result["ok"] and result["verified"]
    assert device.taps == [(1231, 130), (1160, 642)]
    assert result["collected"][0]["items"] == before["items"]
    assert result["collected"][0]["receipt"] == receipt
    assert saved[-1]["in_flight"] is None


@pytest.mark.parametrize("badge", ["missing", "unknown", "normal"])
def test_scheduler_harvest_missing_or_unknown_extra_badge_cannot_reconcile(badge):
    frame = capture("farm_harvest_scheduler_mismatch_1796119200000").copy()
    if badge == "normal":
        frame[274:288, 459:497] = farm._templates()["harvest_no_extra"][1]
    else:
        frame[274:288, 459:497] = 0 if badge == "missing" else [80, 175, 245]
    before = farm_overview(experience=640, items=[
        {"item": "wheat", "quality": 1, "quantity": 114},
        {"item": "wheat", "quality": 2, "quantity": 48}])
    receipt = farm.detect_farm(frame)
    assert not receipt["items"][-1]["extra"]
    if badge != "normal":
        assert not receipt["reward_verified"]
    assert not farm._harvest_matches(receipt, before)
    progress = state(in_flight={"kind": "collect", "before": before, "receipt": None})
    device = Replay(twice(frame))
    result = farm.run_home_farm(device, progress=progress, checkpoint=lambda _: None, sleep=lambda _: None)
    assert not result["verified"] and device.taps == []
    assert result["progress"]["in_flight"] == progress["in_flight"]


@pytest.mark.parametrize("anchor", ["harvest_title", "harvest_band", "harvest_close", "harvest_extra",
                                    "harvest_wheat_0", "harvest_wheat_1", "harvest_wheat_2", "harvest_wheat_3"])
def test_harvest_missing_anchor_cannot_verify_receipt(anchor):
    rgb = capture("farm_live_harvest_receipt_1796111362472").copy()
    x0, y0, x1, y1 = farm._templates()[anchor][0]
    rgb[y0:y1, x0:x1] = 0
    assert not farm._harvest_matches(farm.detect_farm(rgb), farm_overview())


@pytest.mark.parametrize("anchor", ["collect_label", "collect_chest", "collect_wheat_1", "collect_wheat_2", "collect_wheat_3"])
def test_harvest_missing_ready_anchor_cannot_authorize_claim(anchor):
    rgb = capture("farm_live_harvest_ready_1796111293606").copy()
    x0, y0, x1, y1 = farm._templates()[anchor][0]
    rgb[y0:y1, x0:x1] = 0
    assert not farm._farm_ready(farm.detect_farm(rgb))


def test_generic_building_receipt_cannot_be_farm_receipt():
    meta = STORE / "captures/home_collect_1_1796057089749.json"
    if not meta.is_file():
        pytest.skip("private immutable capture unavailable")
    spec = json.loads(meta.read_text())
    path = STORE / spec["original"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == spec["sha256"]
    with Image.open(path) as image:
        obs = farm.detect_farm(np.asarray(image.convert("RGB")))
    assert obs["page"] != "farm_harvest" and not farm._harvest_matches(obs, farm_overview())


def composite_harvest(items, *, receipt):
    """Synthetic placement tests of immutable crops, not new live evidence."""
    name = "farm_live_harvest_receipt_1796111362472" if receipt else "farm_live_harvest_ready_1796111293606"
    source = capture(name)
    frame = source.copy()
    if receipt:
        for left in (253, 341, 429, 517):
            frame[274:353, left:left+72] = source[274:353, 605:677]
        for index, (quality, extra) in enumerate(items):
            source_left = 517 if extra else {1: 429, 2: 341, 3: 253}[quality]
            left = 253+88*index
            frame[274:353, left:left+72] = source[274:353, source_left:source_left+72]
    else:
        empty = capture("farm_live_harvest_close_1796111451911")
        for left in (205, 282, 360):
            frame[618:693, left:left+75] = empty[618:693, left:left+75]
        for index, quality in enumerate(items):
            source_left = {1: 205, 2: 282, 3: 360}[quality]
            left = (205, 282, 360)[index]
            frame[618:693, left:left+75] = source[618:693, source_left:source_left+75]
    return frame


@pytest.mark.parametrize("qualities", [(1,), (2,), (3,), (2, 1), (3, 1), (3, 2, 1), (2, 3, 1)])
def test_preview_translated_quality_icons_and_explicit_empty_slots(qualities):
    obs = farm.detect_farm(composite_harvest(qualities, receipt=False))
    assert farm._farm_ready(obs)
    assert [item["quality"] for item in obs["items"]] == list(qualities)
    assert [item["quantity"] for item in obs["items"]] == [{1: 79, 2: 36, 3: 8}[q] for q in qualities]


@pytest.mark.parametrize("items", [((1, False),), ((2, False),), ((3, False),),
    ((1, False), (1, True)), ((2, False), (1, False)), ((1, False), (3, False)),
    ((1, True), (2, False), (1, False), (3, False))])
def test_receipt_translated_quality_icons_optional_extra_and_empty_slots(items):
    obs = farm.detect_farm(composite_harvest(items, receipt=True))
    assert obs["page"] == "farm_harvest" and obs["reward_verified"]
    assert [(item["quality"], item["extra"]) for item in obs["items"]] == list(items)
    assert [item["quantity"] for item in obs["items"]] == [7 if extra else {1: 72, 2: 36, 3: 8}[q]
                                                         for q, extra in items]


@pytest.mark.parametrize("slot", range(4))
def test_scheduler_extra_badge_translates_to_every_receipt_slot(slot):
    items = tuple((1, index == slot) for index in range(4))
    frame = composite_harvest(items, receipt=True)
    source = capture("farm_harvest_scheduler_mismatch_1796119200000")
    left = farm._HARVEST_ICON_LEFTS[slot]+17
    frame[274:288, left:left+38] = source[274:288, 459:497]
    receipt = farm.detect_farm(frame)
    assert receipt["reward_verified"]
    assert [(item["quality"], item["extra"]) for item in receipt["items"]] == list(items)


@pytest.mark.parametrize("receipt", [False, True])
def test_unknown_occupied_slot_is_never_treated_as_empty(receipt):
    frame = composite_harvest(((1, False),) if receipt else (1,), receipt=receipt)
    y0, y1, x0, x1 = (290, 330, 355, 397) if receipt else (637, 680, 292, 337)
    frame[y0:y1, x0:x1] = [255, 0, 0]
    obs = farm.detect_farm(frame)
    assert not (obs["reward_verified"] if receipt else obs["collect_ready"])


@pytest.mark.parametrize("receipt", [False, True])
def test_black_missing_slot_is_not_verified_blank_background(receipt):
    frame = composite_harvest(((1, False),) if receipt else (1,), receipt=receipt)
    y0, y1, x0, x1 = (274, 353, 341, 413) if receipt else (618, 693, 282, 357)
    frame[y0:y1, x0:x1] = 0
    obs = farm.detect_farm(frame)
    assert not (obs["reward_verified"] if receipt else obs["collect_ready"])


@pytest.mark.parametrize("extra", [False, True])
def test_single_quality_collection_matches_sums_and_replays(monkeypatch, extra):
    before = farm_overview(items=[{"item": "wheat", "quality": 1, "quantity": 4}], experience=16)
    items = [{"item": "wheat", "quality": 1, "quantity": 3 if extra else 4, "extra": False}]
    if extra:
        items.append({"item": "wheat", "quality": 1, "quantity": 1, "extra": True})
    receipt = harvest(items=items, experience=16)
    assert farm._harvest_matches(receipt, before)
    frames = twice(before, before, before, receipt, receipt, farm_overview(ready=False), warehouse())
    result, device = run(monkeypatch, frames, checkpoint=lambda _: None)
    assert result["verified"] and result["collected"][0]["items"] == before["items"]
    assert device.taps == [(1000, 651), (1231, 130), (1160, 642)]
    progress = state(in_flight={"kind": "collect", "before": before, "receipt": None})
    result, device = run(monkeypatch, twice(receipt, receipt, farm_overview(ready=False), warehouse()),
                         progress=progress, checkpoint=lambda _: None)
    assert result["verified"] and device.taps == [(1231, 130), (1160, 642)]


def test_reordered_subset_receipt_still_requires_exact_quality_sums():
    before = farm_overview(items=[{"item": "wheat", "quality": 2, "quantity": 6},
                                  {"item": "wheat", "quality": 1, "quantity": 4}])
    receipt = harvest(items=[{"item": "wheat", "quality": 1, "quantity": 4, "extra": False},
                             {"item": "wheat", "quality": 2, "quantity": 6, "extra": False}])
    assert farm._harvest_matches(receipt, before)
    receipt["items"][0]["quantity"] = 6
    receipt["items"][1]["quantity"] = 4
    assert not farm._harvest_matches(receipt, before)
    before["items"][1]["quality"] = 2
    assert not farm._farm_ready(before)
