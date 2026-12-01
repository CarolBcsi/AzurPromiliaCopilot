"""Offline replay and immutable-frame OCR tests. No device or ADB access."""

import copy
import hashlib
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from module import home_tasks as home

NOW = datetime(2026, 12, 1, 10, tzinfo=UTC)
ROOT = Path(__file__).resolve().parents[1]
STORE = Path(os.environ.get("APC_CAPTURE_STORE", ROOT.parent / "state/script-assets"))


class Replay:
    serial = "offline"

    def __init__(self, observations, *, tap_error=False):
        self.observations = iter(copy.deepcopy(observations))
        self.taps, self.swipes = [], []
        self.tap_error = tap_error

    def screenshot(self):
        obs = next(self.observations)
        if isinstance(obs, Exception):
            raise obs
        return obs

    def tap(self, x, y):
        self.taps.append((x, y))
        if self.tap_error:
            raise RuntimeError("delivery uncertain")

    def swipe(self, *args):
        self.swipes.append(args)


def page(name, **kwargs):
    return {"page": name, "reason": "matched", "close_visible": True, **kwargs}


def hub():
    return page("home_hub", food=[25, 11800],
                baskets={"building": "entry_visible", "ranch": "entry_visible"})


def harvest(*, verified=True):
    return page("home_harvest", reward_verified=verified,
                sections=[{"category": "farming", "quantities": [196],
                           "quantity_verified": True, "status": "harvested"}] if verified else [])


def progress(**kwargs):
    return {"version": 2, "serial": "offline", "in_flight": None, "collect_after": None, **kwargs}


def order(*, key="mushroom", enough=True, locked=False, x=1034, y=294, verified=True):
    return {"key": key, "title": key, "box": [x, y, min(1240, x+208), y+313],
            "partial": False, "status": "locked" if locked else "ready" if enough else "insufficient",
            "owned": 200 if enough else 107, "required": 200, "reward": 8000,
            "verified": verified and not locked, "submit_xy": [x+104, y+277]}


def board(*, ready=True, view="bottom", count=7, coins=31290, rows=None, issues=None):
    y = 114 if view == "top" else 294
    rows = rows if rows is not None else [order(enough=ready, y=y)]
    # One clipped neighbor makes the scroll boundary independently observable.
    clipped = [429, 445, 624, 616] if view == "top" else [436, 100, 637, 276]
    return page("home_orders", count=[count, 15] if count is not None else None,
                coins=coins, cards=[clipped]+[r["box"] for r in rows], orders=rows,
                issues=issues or [], refresh_seconds=11460)


def intent(before):
    row = next(r for r in before["orders"] if r["status"] == "ready")
    return {"kind": "fulfill", "key": row["key"], "box": row["box"], "coins": before["coins"],
            "neighbors": [b for b in before["cards"] if b != row["box"]],
            "count": before["count"], "receipt_seen": False}


def twice(*observations):
    return [copy.deepcopy(obs) for obs in observations for _ in range(2)]


def run(monkeypatch, observations, *, trade=False, device=None, **kwargs):
    monkeypatch.setattr(home, "detect_home", lambda obs: obs)
    device = device or Replay(observations)
    function = home.run_home_trade if trade else home.run_home_maintenance
    result = function(device, sleep=lambda _: None, now=lambda: NOW, return_world=False, **kwargs)
    json.dumps(result, allow_nan=False)
    return result, device


def test_collect_receipt_upgrade_static_entry_and_cooldown(monkeypatch):
    saved = []
    result, device = run(monkeypatch, twice(hub(), harvest(), page("home_upgrade"), hub()),
                         checkpoint=saved.append)
    assert result["ok"] and result["status"] == "pending" and not result["completed"]
    assert device.taps == [(320, 431), (1231, 130), (1130, 646)]
    assert result["collected"] == ["building"]
    assert saved[0]["in_flight"]["receipt_seen"] is False
    assert saved[0]["collect_after"] == (NOW+timedelta(minutes=30)).isoformat()
    assert saved[1]["in_flight"]["receipt_seen"] is True
    assert saved[-1]["in_flight"] is None
    assert result["production"]["harvest"][0]["quantities"] == [196]
    again, second = run(monkeypatch, twice(hub()), progress=result["progress"])
    assert again["ok"] and second.taps == []
    assert again["food"]["deficit"] == 11775
    assert not again["food"]["automatic_refill"]


def test_collect_restart_on_receipt_is_idempotent(monkeypatch):
    state = progress(in_flight={"kind": "collect", "key": "building", "receipt_seen": False})
    result, device = run(monkeypatch, twice(harvest(), hub()), progress=state)
    assert result["ok"] and device.taps == [home.HARVEST_CLOSE]
    assert result["progress"]["in_flight"] is None
    assert state["in_flight"]["receipt_seen"] is False


def test_existing_receipt_without_checkpoint_suppresses_repeat(monkeypatch):
    result, device = run(monkeypatch, twice(harvest(), hub()))
    assert result["ok"] and device.taps == [home.HARVEST_CLOSE]
    assert result["collected"] == []


def test_existing_receipt_with_expired_cooldown_does_not_repeat(monkeypatch):
    state = progress(collect_after=(NOW-timedelta(minutes=2)).isoformat())
    result, device = run(monkeypatch, twice(harvest(), hub()), progress=state)
    assert result["ok"] and device.taps == [home.HARVEST_CLOSE]
    assert result["next_run"] == (NOW+timedelta(minutes=30)).isoformat()


def test_harvest_title_without_reward_is_not_success(monkeypatch):
    result, device = run(monkeypatch, twice(hub(), harvest(verified=False)))
    assert result["reason"] == "harvest_reward_unverified"
    assert device.taps == [(320, 431)]
    assert result["progress"]["in_flight"]["receipt_seen"] is False


@pytest.mark.parametrize("mutation", ["empty", "unknown_category", "unverified", "missing_quantity",
                                     "zero", "boolean", "close_missing"])
def test_harvest_reward_flag_alone_never_authorizes_dismissal(monkeypatch, mutation):
    obs = harvest()
    if mutation == "empty":
        obs["sections"] = []
    elif mutation == "unknown_category":
        obs["sections"][0]["category"] = "unknown"
    elif mutation == "unverified":
        obs["sections"][0]["quantity_verified"] = False
    elif mutation == "missing_quantity":
        obs["sections"][0]["quantities"] = []
    elif mutation in {"zero", "boolean"}:
        obs["sections"][0]["quantities"] = [0 if mutation == "zero" else True]
    else:
        obs["close_visible"] = False
    original = progress(in_flight={"kind": "collect", "key": "building", "receipt_seen": False})
    result, device = run(monkeypatch, twice(obs), progress=original,
                         checkpoint=lambda _: pytest.fail("must not save invalid receipt"))
    assert result["reason"] == "harvest_reward_unverified" and device.taps == []
    assert result["progress"] == original


@pytest.mark.parametrize("failure", ["raise", "false", "async", "awaitable"])
def test_receipt_persistence_failure_preserves_pending_and_never_closes(monkeypatch, failure):
    original = progress(in_flight={"kind": "collect", "key": "building", "receipt_seen": False},
                        last_harvest=[{"old": True}])

    async def asynchronous(_):
        pytest.fail("async checkpoint must not execute")

    def save(snapshot):
        assert snapshot["in_flight"]["receipt_seen"] is True
        if failure == "raise":
            raise OSError("save failed")
        return False if failure == "false" else asynchronous(snapshot)

    result, device = run(monkeypatch, twice(harvest()), progress=original,
                         checkpoint=asynchronous if failure == "async" else save)
    assert result["reason"] == "checkpoint_error" and device.taps == []
    assert result["progress"] == original


def test_existing_upgrade_does_not_repeat_collection(monkeypatch):
    result, device = run(monkeypatch, twice(page("home_upgrade"), hub()))
    assert result["ok"] and device.taps == [home.UPGRADE_DISMISS]


def test_uncertain_collection_never_retries(monkeypatch):
    device = Replay(twice(hub()), tap_error=True)
    result, _ = run(monkeypatch, [], device=device)
    assert result["reason"] == "tap_error"
    recovered, retry = run(monkeypatch, twice(hub()), progress=result["progress"])
    assert recovered["reason"] == "uncertain_action_requires_reconciliation"
    assert retry.taps == []


def test_checkpoint_failure_prevents_input(monkeypatch):
    def fail(_):
        raise OSError("disk error")
    result, device = run(monkeypatch, twice(hub()), checkpoint=fail)
    assert result["reason"] == "checkpoint_error" and device.taps == []


def test_checkpoint_failure_after_fulfillment_preserves_reconciliation(monkeypatch):
    calls = []

    def save(state):
        calls.append(state)
        if len(calls) == 2:
            raise OSError("save failed")

    result, device = run(monkeypatch, twice(board(), board(rows=[], coins=39690)),
                         trade=True, checkpoint=save)
    assert result["reason"] == "checkpoint_error" and len(result["fulfilled"]) == 1
    assert result["progress"]["in_flight"] is not None
    assert device.taps == [(1138, 571)]


def test_same_day_collection_deadline_does_not_drift(monkeypatch):
    deadline = (NOW+timedelta(minutes=4)).isoformat()
    result, device = run(monkeypatch, twice(hub()), progress=progress(collect_after=deadline))
    assert result["next_run"] == deadline and result["progress"]["collect_after"] == deadline
    assert device.taps == []


def test_custom_collection_interval(monkeypatch):
    result, _ = run(monkeypatch, twice(hub(), harvest(), hub()), collect_interval=600)
    assert result["next_run"] == (NOW+timedelta(minutes=10)).isoformat()


@pytest.mark.parametrize("state", [[], {}, progress(serial="other"), progress(collect_after="yesterday"),
                                    progress(trade_after="2026-12-01T10:00:00"),
                                    progress(in_flight={"kind": "fulfill", "key": "x", "receipt_seen": False})])
def test_bad_checkpoint_fails_before_input(monkeypatch, state):
    result, device = run(monkeypatch, [], progress=state)
    assert result["reason"] == "invalid_checkpoint" and device.taps == []


def test_legacy_collect_checkpoint_migrates(monkeypatch):
    result, _ = run(monkeypatch, twice(hub()), progress=progress(version=1,
                    collect_after=(NOW+timedelta(minutes=5)).isoformat()))
    assert result["ok"] and result["progress"]["version"] == 2


def test_legacy_uncertain_fulfillment_is_not_discarded(monkeypatch):
    state = progress(version=1, in_flight={"kind": "fulfill", "key": "legacy", "receipt_seen": False})
    result, device = run(monkeypatch, [], progress=state, trade=True)
    assert result["reason"] == "legacy_fulfillment_requires_reconciliation" and device.taps == []


@pytest.mark.parametrize("count", [7, 6, 42, None])
def test_trade_count_is_diagnostic_not_a_verification_gate(monkeypatch, count):
    before = board(count=count)
    after = board(rows=[], coins=39690, count=count)
    top = board(ready=False, view="top", coins=39690, count=count)
    saved = []
    result, device = run(monkeypatch, twice(before, after, top), trade=True, checkpoint=saved.append)
    assert result["ok"] and result["coverage"] == ["bottom", "top"]
    assert device.taps == [(1138, 571)]
    assert device.swipes == [(980, 250, 980, 536, 500)]
    assert result["evidence"]["actions"][0]["outcome"] == "fulfilled_verified"
    assert len(result["fulfilled"]) == 1 and saved[0]["in_flight"] is not None
    assert saved[-1]["in_flight"] is None
    assert not any(d.get("reason") == "order_count_coverage_mismatch" for d in result["deferred"])


@pytest.mark.parametrize("after", [board(rows=[], coins=31290), board(coins=39690),
                                    board(rows=[], view="top", coins=39690)])
def test_coin_growth_card_removal_and_same_view_all_required(monkeypatch, after):
    result, device = run(monkeypatch, twice(board())+[after]*home._POLLS, trade=True)
    assert not result["ok"] and device.taps == [(1138, 571)]
    assert result["progress"]["in_flight"] is not None


def test_unreadable_other_card_does_not_block_known_owned_order(monkeypatch):
    before = board(issues=[{"reason": "card_unverified", "box": [429, 294, 637, 607]}])
    after = board(rows=[], coins=39690)
    result, device = run(monkeypatch, twice(before, after), trade=True, max_orders=1)
    assert result["ok"] and len(result["fulfilled"]) == 1 and device.taps == [(1138, 571)]


def test_unreadable_currency_blocks_submit_but_returns_pending_pass(monkeypatch):
    before = board(coins=None, issues=["coin_balance_unreadable"])
    top = board(view="top", ready=False, coins=None, issues=["coin_balance_unreadable"])
    result, device = run(monkeypatch, twice(before, top), trade=True)
    assert result["ok"] and not result["completed"] and device.taps == []
    assert result["deferred"]


def test_shortages_and_locked_orders_have_distinct_status(monkeypatch):
    before = board(rows=[order(enough=False), order(key="locked", x=832, locked=True)])
    top = board(view="top", ready=False)
    result, device = run(monkeypatch, twice(before, top), trade=True)
    assert result["ok"] and device.taps == []
    assert result["locked"][0]["status"] == "locked"
    assert result["pending"][0]["reason"] == "owned_materials_insufficient"


def test_restart_reconciles_card_proof_without_retry(monkeypatch):
    state = progress(in_flight=intent(board()))
    after = board(rows=[], coins=39690)
    top = board(view="top", ready=False, coins=39690)
    result, device = run(monkeypatch, twice(after, top), trade=True, progress=state)
    assert result["ok"] and result["recovered"] and device.taps == []
    assert result["progress"]["in_flight"] is None


def test_restart_searches_saved_view_without_repeating_submit(monkeypatch):
    state = progress(in_flight=intent(board()))
    top = board(view="top", ready=False, coins=39690)
    after = board(rows=[], coins=39690)
    result, device = run(monkeypatch, twice(top, top, after, top), trade=True, progress=state)
    assert result["ok"] and result["recovered"] and device.taps == []
    assert len(device.swipes) == 3


def test_restart_with_target_still_present_never_submits(monkeypatch):
    result, device = run(monkeypatch, twice(board()), trade=True, progress=progress(in_flight=intent(board())))
    assert result["reason"] == "uncertain_action_requires_reconciliation" and device.taps == []


def test_unknown_refill_popup_never_confirmed(monkeypatch):
    result, device = run(monkeypatch, twice(board())+[page("unknown")]*home._POLLS, trade=True)
    assert not result["ok"] and device.taps == [(1138, 571)]


def test_order_limit_records_remaining_coverage(monkeypatch):
    result, device = run(monkeypatch, twice(board(), board(rows=[], coins=39690)), trade=True, max_orders=1)
    assert result["ok"] and not result["completed"] and device.swipes == []
    assert result["deferred"][0]["reason"] == "incomplete_coverage"


def test_unmoving_scroll_before_visible_boundary_is_deferred(monkeypatch):
    middle = board(ready=False)
    middle["cards"].append([832, 445, 1028, 616])
    result, device = run(monkeypatch, twice(middle, middle), trade=True)
    assert result["ok"] and not result["completed"] and len(device.swipes) == 1
    assert result["deferred"][0]["reason"] == "scroll_stalled_before_boundary"


def test_trade_timer_uses_near_refresh(monkeypatch):
    bottom, top = board(ready=False), board(ready=False, view="top")
    bottom["refresh_seconds"] = top["refresh_seconds"] = 240
    result, _ = run(monkeypatch, twice(bottom, top), trade=True)
    assert result["next_run"] == (NOW+timedelta(minutes=4)).isoformat()
    assert result["progress"]["trade_after"] == result["next_run"]


def test_collection_navigation_exit_and_food_are_verified(monkeypatch):
    frames = twice(page("world"), page("main_menu", home_entry=True), hub(), harvest(), hub(),
                   page("main_menu"), page("world"))
    monkeypatch.setattr(home, "detect_home", lambda obs: obs)
    device = Replay(frames)
    result = home.run_home_maintenance(device, sleep=lambda _: None, now=lambda: NOW)
    assert result["ok"] and result["final_page"] == "world"
    assert device.taps == [home.MENU, home.HOME, (320, 431), home.HARVEST_CLOSE, home.CLOSE, home.CLOSE]


def test_trade_exit_returns_through_hub_to_world(monkeypatch):
    frames = twice(board(), board(rows=[], coins=39690), hub(), page("world"))
    monkeypatch.setattr(home, "detect_home", lambda obs: obs)
    device = Replay(frames)
    result = home.run_home_trade(device, sleep=lambda _: None, now=lambda: NOW, max_orders=1)
    assert result["ok"] and result["final_page"] == "world"
    assert device.taps == [(1138, 571), home.CLOSE, home.CLOSE]


def test_food_plan_never_equates_harvest_to_feeding():
    assert home.food_state([25, 11800])["status"] == "low"
    assert home.food_state([11800, 11800])["status"] == "stocked"
    for counter in (None, [5, 0], [12, 10], [True, 20], [1]):
        assert home.food_state(counter)["status"] == "unreadable"
    assert home.food_state([25, 11800])["feeding"] == "unobserved"


def test_duration_parser_and_non_duration_rejection():
    assert home.parse_duration("01:02:03") == 3723
    assert home.parse_duration("12:30") == 750
    assert home.parse_duration("03\u65f612\u5206") == 11520
    assert home.parse_duration("2\u59291\u5c0f\u65f630\u5206\u949f") == 178200
    for text in ("", "12", "1:60", "-1:20", "cost 01:20", "1/20", "5\u65f660\u5206"):
        assert home.parse_duration(text) is None


def capture(name):
    path = STORE / "captures" / (name+".json")
    if not path.exists():
        pytest.skip("Private capture store unavailable")
    meta = json.loads(path.read_text())
    data = (STORE / meta["original"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == meta["sha256"]
    with Image.open(STORE / meta["original"]) as image:
        return np.asarray(image.convert("RGB"))


@pytest.fixture(scope="module")
def actual():
    from module.ocr import OCRUnavailableError, verify_models
    try:
        verify_models()
    except OCRUnavailableError:
        pytest.skip("Pinned OCR is not installed")
    names = ["home_hub_1796057030083", "home_collect_1_1796057089749", "home_upgrade_1796057184357",
             "home_post_upgrade_1796057216159", "orders_ready_1796057274664",
             "order_submitted_1796057308826", "orders_bottom_1796057343113"]
    return {name: home.detect_home(capture(name)) for name in names}


def test_actual_harvest_production_cooking_and_food(actual):
    assert actual["home_hub_1796057030083"]["page"] == "home_hub"
    receipt = actual["home_collect_1_1796057089749"]
    assert receipt["reward_verified"]
    assert [s["category"] for s in receipt["sections"]] == ["production", "cooking", "farming"]
    assert receipt["sections"][0]["quantities"] == [1]
    assert receipt["sections"][1]["quantities"] == [1]
    assert receipt["sections"][-1]["quantities"] == [196]
    assert actual["home_upgrade_1796057184357"]["page"] == "home_upgrade"
    assert actual["home_post_upgrade_1796057216159"]["baskets"]["building"] == "entry_visible"
    assert actual["home_post_upgrade_1796057216159"]["food"] == [25, 11800]


def test_actual_dynamic_cards_and_delayed_count(actual):
    ready = actual["orders_ready_1796057274664"]
    assert ready["count"] == [8, 15] and not ready["issues"]
    honey = next(r for r in ready["orders"] if r["status"] == "ready")
    assert honey["verified"] and honey["owned"] == honey["required"] == 200
    after = actual["order_submitted_1796057308826"]
    assert after["coins"] == 31290 and after["count"] == [8, 15]
    flight = {"coins": ready["coins"], "neighbors": [b for b in ready["cards"] if b != honey["box"]]}
    assert home._fulfilled(after, flight)
    bottom = actual["orders_bottom_1796057343113"]
    mushroom = next(r for r in bottom["orders"] if r["status"] == "ready")
    assert mushroom["verified"] and abs(mushroom["submit_xy"][0]-1135) < 5
    assert abs(mushroom["submit_xy"][1]-574) < 5
    assert home._boundaries(ready) == {"top"} and home._boundaries(bottom) == {"bottom"}


def test_actual_honey_submission_controller_replay(monkeypatch, actual):
    before = actual["orders_ready_1796057274664"]
    after = actual["order_submitted_1796057308826"]
    result, device = run(monkeypatch, twice(before, after), trade=True, max_orders=1)
    assert result["ok"] and len(result["fulfilled"]) == 1
    assert device.taps == [(936, 392)] and result["progress"]["in_flight"] is None


def test_actual_collection_controller_replay(monkeypatch, actual):
    sequence = [actual[name] for name in ("home_hub_1796057030083", "home_collect_1_1796057089749",
                                         "home_upgrade_1796057184357", "home_post_upgrade_1796057216159")]
    result, device = run(monkeypatch, twice(*sequence))
    assert result["ok"] and device.taps == [(320, 431), home.HARVEST_CLOSE, home.UPGRADE_DISMISS]
    assert [s["quantities"] for s in result["production"]["harvest"]] == [[1], [1], [196]]


def test_card_jitter_order_and_header_count_do_not_break_confirmation():
    first = board(rows=[order(), order(key="other", enough=False, x=832)])
    second = copy.deepcopy(first)
    second["count"] = None
    second["orders"].reverse()
    second["cards"].reverse()
    second["orders"][0]["submit_xy"][0] += 1
    assert home._consistent(first, second)
    second["orders"][0]["owned"] += 1
    assert not home._consistent(first, second)


def test_actual_cards_shifted_off_old_row_coordinates(actual):
    image = capture("orders_ready_1796057274664").copy()
    image[140:616, 414:1240] = image[100:576, 414:1240].copy()
    image[100:140, 414:1240] = (95, 85, 68)
    observation = home.detect_home(image)
    ready = [r for r in observation["orders"] if r["verified"] and r["status"] == "ready"]
    assert len(ready) == 1 and 425 <= ready[0]["submit_xy"][1] <= 438


def test_actual_two_material_counters_reject_ambiguous_card(monkeypatch, actual):
    image = capture("orders_ready_1796057274664")
    real = home.recognize

    def added_counter(rgb, **kwargs):
        rows = real(rgb, **kwargs)
        if kwargs.get("region") == (420, 100, 1240, 616):
            rows.append({"text": "1/5", "confidence": 0.99, "box": [970, 319, 1000, 344]})
        return rows

    monkeypatch.setattr(home, "recognize", added_counter)
    observation = home.detect_home(image)
    assert not any(r["verified"] and r["status"] == "ready" for r in observation["orders"])


def test_actual_ready_text_without_gold_button_is_not_authorized(actual):
    image = capture("orders_ready_1796057274664").copy()
    image[382:402, 869:894] = (220, 220, 220)
    image[382:402, 979:1004] = (220, 220, 220)
    observation = home.detect_home(image)
    assert not any(r["verified"] and r["status"] == "ready" for r in observation["orders"])


@pytest.mark.parametrize("transform", [lambda a: a//2, lambda a: a[:, ::-1], lambda a: a[::2, ::2]])
def test_dimmed_mirrored_wrong_size_never_authorize(transform):
    assert home.detect_home(transform(capture("orders_ready_1796057274664")))["page"] == "unknown"


def test_no_process_or_device_dependency():
    source = (ROOT / "module/home_tasks.py").read_text()
    assert "subprocess" not in source and "._adb(" not in source


@pytest.fixture(scope="module")
def night(actual):
    frame = capture("home_live_running")
    return {"frame": frame, "observation": home.detect_home(frame),
            "hub": home.detect_home(capture("hub_after_trade"))}


@pytest.fixture(scope="module")
def live_report():
    path = ROOT / "runs/20261130T192414-054468Z-z8sbqjou.json"
    if not path.exists():
        pytest.skip("Private live report unavailable")
    return json.loads(path.read_text())["report"]


def test_actual_night_board_preserves_main_detection_patch(night):
    frame, observation = night["frame"], night["observation"]
    assert not home._match(frame, "orders_title")
    assert all(home._match(frame, name) for name in ("orders_limit", "orders_close", "orders_board"))
    assert observation["page"] == "home_orders" and observation["title_verified"]
    assert observation["title"] == "\u8ba2\u5355\u770b\u677f"
    assert observation["count"] == [7, 15] and observation["coins"] == 32290
    assert observation["refresh_seconds"] == 2161
    assert len(observation["cards"]) == 7 and not observation["issues"]
    full = [row for row in observation["orders"] if not row["partial"]]
    assert len(full) == 4
    assert all(row["verified"] and row["title_verified"] and row["status"] == "insufficient" for row in full)
    assert [row["required"] for row in full] == [5, 70, 200, 7]
    mushroom = next(row for row in observation["orders"] if row["title"] == "\u6591\u7ea2\u83c7\u5f81\u96c6")
    assert mushroom["partial"] and not mushroom["verified"] and mushroom["owned"] is None
    assert home._boundaries(observation) == {"top"}


def test_live_maintenance_report_replays_harvest_levelup_and_exit(monkeypatch, live_report):
    report = live_report["maintenance"]
    observations = [{k: v for k, v in state.items() if k != "phase"}
                    for state in report["evidence"]["states"]]
    monkeypatch.setattr(home, "detect_home", lambda obs: obs)
    device = Replay(observations)
    result = home.run_home_maintenance(device, sleep=lambda _: None, now=lambda: NOW)
    assert result["ok"] and result["final_page"] == "world"
    assert result["collected"] == ["building"]
    assert result["food"]["capacity"] == 12100
    assert result["production"]["harvest"][0]["quantities"] == [84, 32, 138, 268, 240]
    assert device.taps == [tuple(action["xy"]) for action in report["evidence"]["actions"]]
    assert result["progress"]["in_flight"] is None


def test_failed_live_order_entry_replays_with_night_frame_and_safe_exit(monkeypatch, live_report, night):
    report = live_report["orders"]
    assert report["reason"] == "unconfirmed_page"
    prefix = [{k: v for k, v in state.items() if k != "phase"}
              for state in report["evidence"]["states"] if state["phase"] != "orders"]
    # The new frame fixes entry. Repeating it after an offline swipe represents
    # incomplete capture coverage, NOT proof the lower orders are exhausted.
    frames = prefix + twice(night["observation"], night["observation"], night["hub"],
                            page("main_menu"), page("world"))
    monkeypatch.setattr(home, "detect_home", lambda obs: obs)
    device = Replay(frames)
    result = home.run_home_trade(device, sleep=lambda _: None, now=lambda: NOW)
    assert result["ok"] and result["reason"] == "home_trade_observed"
    assert result["before"]["count"] == [7, 15] and result["before"]["coins"] == 32290
    assert result["final_page"] == "world" and not result["human_takeover"]
    assert not result["completed"] and result["fulfilled"] == []
    assert result["coverage"] == ["top"]
    assert {row["reason"] for row in result["deferred"]} >= {"scroll_stalled_before_boundary", "incomplete_coverage"}
    assert device.taps == [home.MENU, home.HOME, home.BUTTONS["orders"], home.CLOSE, home.CLOSE, home.CLOSE]


@pytest.mark.parametrize("title_rows", [[],
    [{"text": "\u5bb6\u56ed\u4e2d\u67a2", "confidence": 0.99, "box": [75, 26, 165, 55]}],
    [{"text": "\u8ba2\u5355\u770b\u677f", "confidence": 0.2, "box": [75, 26, 165, 55]}]])
def test_night_structural_anchors_still_require_exact_confident_page_title(monkeypatch, night, title_rows):
    real = home.recognize

    def read(rgb, **kwargs):
        if kwargs.get("region") == (75, 26, 165, 55):
            return title_rows
        return real(rgb, **kwargs)

    monkeypatch.setattr(home, "recognize", read)
    observation = home.detect_home(night["frame"])
    assert observation == {"page": "unknown", "reason": "orders_ocr_unconfirmed"}


def test_night_dimmed_overlay_never_authorizes(night):
    assert home.detect_home(night["frame"]//2)["page"] == "unknown"


@pytest.fixture
def card_sample(monkeypatch):
    # These are OCR-row unit tests, not rendered title glyphs or model tests.
    monkeypatch.setattr(home, "_line", lambda *_: None)
    image = np.zeros((720, 1280, 3), dtype=np.uint8)
    image[382:402, 869:1004] = (240, 200, 120)
    texts = [("\u666e\u901a", [910, 205, 954, 228]),
             ("\u871c\u6c41\u5f81\u96c6", [888, 223, 968, 256]),
             ("\u63d0\u4ea4\u6750\u6599", [892, 258, 972, 287]),
             ("200/200", [902, 321, 966, 347]), ("X8000", [912, 346, 973, 374]),
             ("\u63d0\u4ea4\u8ba2\u5355", [903, 378, 969, 405])]
    return image, [{"text": text, "box": box, "confidence": 0.99} for text, box in texts], [832, 114, 1040, 427]


@pytest.mark.parametrize("title", ["100", "???", "\u9ad8\u7ea7"])
def test_card_numeric_noise_or_rank_cannot_substitute_for_title(card_sample, title):
    image, rows, box = card_sample
    rows[1]["text"] = title
    result = home._read_order(rows, box, image)
    assert result["title"] is None and not result["title_verified"] and not result["verified"]


def test_card_split_title_fragments_form_one_verified_identity(card_sample):
    image, rows, box = card_sample
    before = home._read_order(rows, box, image)
    assert before["verified"]
    rows[1] = {"text": "\u871c\u6c41", "box": [888, 223, 925, 256], "confidence": 0.99}
    rows.append({"text": "\u5f81\u96c6", "box": [929, 223, 968, 256], "confidence": 0.99})
    after = home._read_order(rows, box, image)
    assert after["verified"] and after["title_verified"] and after["key"] == before["key"]


def test_card_two_plausible_title_lines_are_ambiguous(card_sample):
    image, rows, box = card_sample
    rows.append({"text": "\u53e6\u4e00\u8ba2\u5355", "box": [888, 200, 968, 222], "confidence": 0.99})
    result = home._read_order(rows, box, image)
    assert result["title"] is None and not result["verified"]


@pytest.mark.parametrize("index", [1, 2, 3, 5])
def test_card_merged_cross_card_ocr_is_never_authorization(card_sample, index):
    image, rows, box = card_sample
    rows[index]["box"][0] = 800
    result = home._read_order(rows, box, image)
    assert not result["verified"]


def test_card_low_confidence_title_is_not_accepted(card_sample):
    image, rows, box = card_sample
    rows[1]["confidence"] = 0.4
    assert not home._read_order(rows, box, image)["verified"]


@pytest.mark.parametrize("counter_box", [[840, 321, 880, 347], [902, 270, 966, 296]])
def test_card_counter_must_align_below_material_label(card_sample, counter_box):
    image, rows, box = card_sample
    rows[3]["box"] = counter_box
    assert not home._read_order(rows, box, image)["verified"]


def test_actual_gathering_harvest_category(actual):
    observed = home.detect_home(capture("home_empty_harvest_1796068513572"))
    assert observed["page"] == "home_harvest" and observed["reward_verified"]
    assert observed["sections"][0]["category"] == "gathering"
    assert 135 in observed["sections"][0]["quantities"]


def test_large_harvest_reads_small_item_counts_without_modifying_original(actual):
    frame = capture("harvest_final_current_1796093269254")
    before = frame.copy()
    observed = home.detect_home(frame)
    assert observed["reward_verified"]
    sections = {section["category"]: section for section in observed["sections"]}
    assert sections["farming"]["quantities"] == [4]
    assert 189 in sections["gathering"]["quantities"]
    assert np.array_equal(frame, before)


@pytest.fixture(scope="module")
def full_goal_harvest():
    name = "home_harvest_full_goal_1796123500000"
    frame = capture(name)
    meta = json.loads((STORE / "captures" / (name+".json")).read_text())
    assert meta["sha256"] == "b95af35f4017f67cec0f6b453031a1e34e0dbc32fd16cc0ab972671e52e10294"
    return frame, home.detect_home(frame)


def test_full_goal_harvest_reads_dynamic_headers_and_every_visible_counter(full_goal_harvest):
    frame, observed = full_goal_harvest
    assert observed["page"] == "home_harvest" and observed["reward_verified"]
    assert observed["coverage"] == "visible_items_only"
    assert [s["category"] for s in observed["sections"]] == ["farming", "gathering"]
    assert observed["sections"][0]["quantities"] == [16, 92, 92, 2, 3]
    assert observed["sections"][1]["quantities"] == [14]*7+[5, 5, 1, 8, 10, 108, 52, 273, 7, 92, 7]
    assert [len(s["counter_boxes"]) for s in observed["sections"]] == [5, 18]
    assert all(box[3] < 650 for s in observed["sections"] for box in s["counter_boxes"])
    assert np.array_equal(frame, capture("home_harvest_full_goal_1796123500000"))


def test_full_goal_raw_restart_saves_exact_receipt_before_close_without_collecting_again(monkeypatch,
                                                                                        full_goal_harvest):
    frame, observed = full_goal_harvest
    before = progress(in_flight={"kind": "collect", "key": "building", "receipt_seen": False},
                      collect_after="2026-12-01T11:36:03.853025+00:00",
                      last_harvest=[{"category": "farming", "quantities": [10, 64, 32, 168, 56],
                                     "quantity_verified": True, "status": "harvested"}],
                      last_harvest_at="2026-12-01T10:05:19.876262+00:00")
    saved = []
    device = Replay(twice(frame, capture("home_post_upgrade_1796057216159")))
    tap = device.tap

    def close(x, y):
        assert (x, y) == home.HARVEST_CLOSE
        assert saved[-1]["in_flight"]["receipt_seen"] is True
        assert saved[-1]["last_harvest"] == observed["sections"]
        tap(x, y)

    device.tap = close
    result = home.run_home_maintenance(device, progress=before, checkpoint=saved.append,
                                      sleep=lambda _: None, now=lambda: NOW, return_world=False)
    assert result["ok"] and result["verified"] and device.taps == [home.HARVEST_CLOSE]
    assert result["collected"] == [] and result["production"]["harvest"] == observed["sections"]
    assert saved[-1]["in_flight"] is None and saved[-1]["collect_after"] == before["collect_after"]
    assert before["in_flight"]["receipt_seen"] is False
    again, replay = run(monkeypatch, twice(hub()), progress=saved[-1])
    assert again["ok"] and replay.taps == []


@pytest.mark.parametrize("offset", [-7, 9])
def test_harvest_section_and_counter_locations_follow_bands_not_fixed_rows(full_goal_harvest, offset):
    frame, expected = full_goal_harvest
    shifted = frame.copy()
    shifted[225:650, 235:1045] = [243, 241, 231]
    shifted[237+offset:640+offset, 235:1045] = frame[237:640, 235:1045]
    observed = home.detect_home(shifted)
    assert observed["reward_verified"]
    assert [(s["category"], s["quantities"]) for s in observed["sections"]] == [
        (s["category"], s["quantities"]) for s in expected["sections"]]
    assert observed["sections"][0]["header_box"][1] == expected["sections"][0]["header_box"][1]+offset


def test_harvest_counter_values_are_read_live_not_from_capture_or_template(full_goal_harvest):
    frame, _ = full_goal_harvest
    changed = frame.copy()
    changed[337:353, 254:323] = frame[337:353, 341:410]
    observed = home.detect_home(changed)
    assert observed["reward_verified"] and observed["sections"][0]["quantities"] == [92, 92, 92, 2, 3]


@pytest.mark.parametrize("section", [0, 1])
def test_unreadable_visible_counter_blocks_entire_receipt_without_dismissal(monkeypatch, full_goal_harvest,
                                                                         section):
    frame, expected = full_goal_harvest
    changed = frame.copy()
    x0, y0, x1, y1 = expected["sections"][section]["counter_boxes"][0]
    changed[y0:y1, x0:x1] = [77, 83, 84]
    observed = home.detect_home(changed)
    assert not observed["reward_verified"] and not observed["sections"][section]["quantity_verified"]
    assert observed["sections"][section]["quantities"][0] is None
    state = progress(in_flight={"kind": "collect", "key": "building", "receipt_seen": False})
    result, device = run(monkeypatch, twice(observed), progress=state)
    assert result["reason"] == "harvest_reward_unverified" and device.taps == []
    assert result["progress"] == state


@pytest.mark.parametrize("header", ["\u8015\u4f5c\u5c0f", "unrecognized", None])
def test_harvest_section_still_requires_exact_focused_header(monkeypatch, full_goal_harvest, header):
    frame, expected = full_goal_harvest
    real = home._line

    def line(rgb, box):
        if list(box) == expected["sections"][0]["header_box"]:
            return header
        return real(rgb, box)

    monkeypatch.setattr(home, "_line", line)
    observed = home.detect_home(frame)
    assert not observed["reward_verified"] and observed["sections"][0]["category"] is None


def test_harvest_header_without_counter_geometry_is_not_reward_proof(full_goal_harvest):
    frame, _ = full_goal_harvest
    changed = frame.copy()
    changed[260:365, 245:1035] = [243, 241, 231]
    changed[396:650, 245:1035] = [243, 241, 231]
    observed = home.detect_home(changed)
    assert not observed["reward_verified"]
    assert all(s["quantities"] == [] for s in observed["sections"])


def test_harvest_title_without_section_bands_does_not_read_incidental_numbers(full_goal_harvest):
    frame, _ = full_goal_harvest
    changed = frame.copy()
    changed[237:255, 245:1035] = [243, 241, 231]
    changed[372:391, 245:1035] = [243, 241, 231]
    observed = home.detect_home(changed)
    assert observed["sections"] == [] and not observed["reward_verified"]


@pytest.fixture(scope="module")
def ten_order_capture(actual):
    frame = capture("routine_current_1796087719831")
    return frame, home.detect_home(frame)


def test_ten_order_capture_retries_only_the_complete_card_heading(ten_order_capture):
    frame, observed = ten_order_capture
    assert not home._match(frame, "orders_limit")
    assert home._match(frame, "orders_limit", drift=8)
    assert observed["page"] == "home_orders"
    assert observed["count"] == [10, 15] and observed["coins"] == 40690
    assert observed["issues"] == []
    full = [row for row in observed["orders"] if not row["partial"]]
    assert len(full) == 4 and all(row["verified"] for row in full)
    assert full[1]["title"] == "\u5c18\u77f3\u7816\u4f9b\u5e94"
    assert full[1]["title_source"] == "focused_line"
    assert (full[1]["owned"], full[1]["required"], full[1]["reward"]) == (0, 70, 16000)
    repeated = [row for row in observed["orders"] if row["title"] == full[1]["title"]]
    assert len(repeated) == 2 and repeated[0]["box"] != repeated[1]["box"]
    assert repeated[1]["partial"] and repeated[1]["required"] is None and not repeated[1]["verified"]


def test_ten_order_replay_waits_for_stable_readout_without_count_gate(monkeypatch, ten_order_capture):
    _, observed = ten_order_capture
    drifted = copy.deepcopy(observed)
    drifted["count"] = [9, 15]
    result, device = run(monkeypatch, [drifted, observed]+twice(observed), trade=True)
    assert result["ok"] and result["before"]["count"] == [10, 15]
    assert len(result["pending"]) == 4 and all(r["status"] == "insufficient" for r in result["pending"])
    assert not any(d.get("reason") == "partial_readout" for d in result["deferred"])
    assert not result["completed"] and device.taps == []


def test_focused_title_retry_does_not_depend_on_another_matching_order(monkeypatch, ten_order_capture):
    frame, _ = ten_order_capture
    real = home.recognize

    def single_card(rgb, **kwargs):
        rows = real(rgb, **kwargs)
        if kwargs.get("region") == (420, 100, 1240, 616):
            return [r for r in rows if r["box"][1] < 430
                    and not (631 <= home._center(r)[0] <= 839 and 220 <= home._center(r)[1] <= 280)]
        return rows

    monkeypatch.setattr(home, "recognize", single_card)
    observed = home.detect_home(frame)
    row = next(r for r in observed["orders"] if r["box"] == [631, 114, 839, 427])
    assert row["title"] == "\u5c18\u77f3\u7816\u4f9b\u5e94" and row["verified"]
    assert row["title_source"] == "focused_line" and row["required"] == 70


def test_focused_title_retry_uses_only_this_card_box(monkeypatch, card_sample):
    image, rows, box = card_sample
    rows.pop(1)
    calls = []

    def line(rgb, region):
        calls.append(region)
        return "\u871c\u6c41\u5f81\u96c6"

    monkeypatch.setattr(home, "_line", line)
    result = home._read_order(rows, box, image)
    assert result["verified"] and result["title_source"] == "focused_line"
    assert calls == [(853, 224, 1019, 258)]
    assert result["owned"] == result["required"] == 200 and result["reward"] == 8000


@pytest.mark.parametrize("missing", [2, 3, 4, 5])
def test_focused_title_retry_cannot_replace_missing_action_guards(monkeypatch, card_sample, missing):
    image, rows, box = card_sample
    rows = [r for i, r in enumerate(rows) if i not in (1, missing)]
    calls = []

    def line(rgb, region):
        calls.append(region)
        return "\u871c\u6c41\u5f81\u96c6"

    monkeypatch.setattr(home, "_line", line)
    result = home._read_order(rows, box, image)
    assert not result["verified"]
    # Missing material gets a bounded retry, but a title string cannot satisfy it.
    assert len(calls) == (1 if missing == 2 else 0)


@pytest.mark.parametrize("reply", [None, "100", "\u4e2d\u7ea7", "\u63d0\u4ea4\u6750\u6599", "\u63d0\u4ea4\u8ba2\u5355"])
def test_focused_title_retry_rejects_non_titles(monkeypatch, card_sample, reply):
    image, rows, box = card_sample
    rows.pop(1)
    monkeypatch.setattr(home, "_line", lambda *_: reply)
    assert not home._read_order(rows, box, image)["verified"]


def test_focused_title_retry_cannot_override_a_conflicting_title(monkeypatch, card_sample):
    image, rows, box = card_sample
    rows.pop(2)
    replies = iter(["\u63d0\u4ea4\u6750\u6599", "\u5176\u4ed6\u8ba2\u5355"])
    monkeypatch.setattr(home, "_line", lambda *_: next(replies))
    assert not home._read_order(rows, box, image)["verified"]


def test_focused_title_retry_never_reads_a_clipped_card(monkeypatch, card_sample):
    image, rows, box = card_sample
    rows.pop(1)
    box[1] = 100

    def fail(*_):
        raise AssertionError("Clipped title must not be reconstructed")

    monkeypatch.setattr(home, "_line", fail)
    assert not home._read_order(rows, box, image)["verified"]


def test_main_transition_source_change_is_preserved(monkeypatch):
    frames = twice(page("world"), page("world"), page("main_menu", home_entry=True), hub(),
                   harvest(), harvest(), hub())
    result, device = run(monkeypatch, frames)
    assert result["ok"] and device.taps == [home.MENU, home.HOME, (320, 431), home.HARVEST_CLOSE]
