"""Offline recovery replays and immutable captures. Never connects to a device."""

import hashlib
import json
import os
from pathlib import Path
from threading import Event
from unittest.mock import Mock

import numpy as np
import pytest
from PIL import Image

from module import recovery


class Clock:
    def __init__(self):
        self.t = 0.0
        self.sleeps = []

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.t += seconds


def state(page, **kwargs):
    obs = {"page": page, "reason": "matched", "close_visible": True,
           "control_visible": True, "anchors": {"close": 0.95, "map_close": 0.95,
               "title_start": 0.95, "world_menu": 0.95}}
    if page in recovery._DAILY_RESOURCE_BACK:
        obs.update(verified=True, stage_id="daily_silver_ii", back_anchor=recovery._DAILY_RESOURCE_BACK[page][1])
    return {**obs, **kwargs}


class Device:
    serial = "offline-recovery"

    def __init__(self, frames):
        self.frames = iter(frames)
        self.current = None
        self.shots = 0
        self.commands = []

    def screenshot(self):
        self.shots += 1
        self.current = next(self.frames, self.current)
        assert self.current is not None
        return self.current

    def tap(self, x, y):
        self.commands.append((x, y))

    def foreground_package(self):
        return "com.manjuu.promilia"

    def game_running(self):
        return True

    def launch_game(self):
        pytest.fail("recovery must not launch a process")

    def stop_game(self):
        pytest.fail("recovery must not restart a process")


@pytest.fixture
def replay(monkeypatch):
    monkeypatch.setattr(recovery, "detect_recovery", lambda frame: frame)

    def guard(edge, frame, obs):
        if edge.guard in obs.get("guards", {}):
            return obs["guards"][edge.guard]
        if edge.guard in {"close", "commission_close", *recovery._HOME_NAV_CLOSE.values()}:
            return obs.get("close_visible") is True
        if edge.guard == "combat_exit":
            return obs.get("control_visible") is True
        if edge.guard == "receipt_dismiss":
            return recovery._receipt_dismiss_supported(obs)
        if edge.guard == "daily_resource_back":
            return (obs.get("verified") is True and obs.get("control_visible") is True
                    and obs.get("stage_id") == "daily_silver_ii"
                    and obs.get("back_anchor") == recovery._DAILY_RESOURCE_BACK[obs["page"]][1])
        return True

    monkeypatch.setattr(recovery, "guard_edge", guard)

    def run(device, timer=None, **kwargs):
        timer = timer or Clock()
        result = recovery.route_to(device, kwargs.pop("destination", "world"),
                                   clock=timer.now, sleep=timer.sleep, **kwargs)
        json.dumps(result, allow_nan=False)
        assert result["restart_performed"] is False
        assert result["ok"] is (result["status"] in {"recovered", "arrived"})
        assert result["verified"] is result["ok"]
        assert result["human_takeover"] is (result["status"] == "blocked")
        for event in result["evidence"]["actions"]:
            index = event["source_state_index"]
            assert index >= 1
            assert all(s["page"] == event["source"] for s in result["evidence"]["states"][index-1:index+1])
            assert all(s["guard_verified"] is True for s in result["evidence"]["states"][index-1:index+1])
        return result

    return run


def sequence(*pages):
    # Extra source frames ensure successful delivery is not treated as arrival,
    # and exercise the same source/destination validation on core graph edges.
    return [state(page) for page in pages for _ in range(4)]


@pytest.mark.parametrize("pages,taps", [
    (["world"], []),
    (["activity_daily", "world"], [(1237, 37)]),
    (["activity_weekly", "world"], [(1237, 37)]),
    (["home_orders", "home_hub", "main_menu", "world"], [(1237, 37), (1237, 37), (1237, 36)]),
    (["home_harvest", "home_upgrade", "home_hub", "main_menu", "world"],
     [(1231, 130), (1130, 646), (1237, 37), (1237, 36)]),
    (["home_harvest", "home_hub", "world"], [(1231, 130), (1237, 37)]),
    (["home_upgrade", "home_hub", "world"], [(1130, 646), (1237, 37)]),
    (["home_hub", "main_menu", "world"], [(1237, 37), (1237, 36)]),
    (["home_food", "home_hub", "main_menu", "world"], [(1237, 36), (1237, 37), (1237, 36)]),
    (["production_buildings", "home_hub", "world"], [(1237, 36), (1237, 37)]),
    (["production_cooking", "production_buildings", "home_hub", "main_menu", "world"],
     [(1237, 36), (1237, 36), (1237, 37), (1237, 36)]),
    (["home_farm", "home_hub", "world"], [(1237, 36), (1237, 37)]),
    (["farm_seeds", "home_farm", "home_hub", "main_menu", "world"],
     [(1237, 36), (1237, 36), (1237, 37), (1237, 36)]),
    (["farm_harvest", "home_farm", "home_hub", "world"],
     [(1231, 130), (1237, 36), (1237, 37)]),
    (["mail", "main_menu", "world"], [(1237, 37), (1237, 36)]),
    (["events", "world"], [(1237, 37)]),
    (["sign_in", "events", "main_menu", "world"], [(1237, 37), (1237, 37), (1237, 36)]),
    (["crisis_preparation", "crisis_catalog", "commissions_hub", "world"],
     [(1237, 37), (1238, 34), (1237, 37)]),
    (["crisis_catalog", "commissions_hub", "world"], [(1238, 34), (1237, 37)]),
    (["commissions_hub", "world"], [(1237, 37)]),
    (["commissions_hub", "main_menu", "world"], [(1237, 37), (1237, 36)]),
    (["daily_resource_catalog", "commissions_hub", "main_menu", "world"],
     [(1237, 36), (1237, 37), (1237, 36)]),
    (["daily_resource_setup", "daily_resource_catalog", "commissions_hub", "main_menu", "world"],
     [(1237, 36), (1237, 36), (1237, 37), (1237, 36)]),
    (["weekly_remnant_setup", "weekly_remnant_catalog", "commissions_hub", "world"],
     [(1237, 36), (1237, 36), (1237, 37)]),
    (["battle_pass", "main_menu", "world"], [(1237, 37), (1237, 36)]),
    (["battle_pass_tasks", "main_menu", "world"], [(1237, 37), (1237, 36)]),
    (["battle_pass_rewards", "main_menu", "world"], [(1237, 37), (1237, 36)]),
    (["battle_pass_level_up", "battle_pass_rewards", "main_menu", "world"],
     [(637, 610), (1237, 37), (1237, 36)]),
    (["combat_mvp", "combat_score", "combat_result", "crisis_catalog", "commissions_hub", "world"],
     [(640, 664), (640, 664), (1124, 647), (1238, 34), (1237, 37)]),
    (["combat_score", "combat_result", "crisis_catalog", "commissions_hub", "world"],
     [(640, 664), (1124, 647), (1238, 34), (1237, 37)]),
    (["combat_result", "crisis_catalog", "commissions_hub", "world"],
     [(1124, 647), (1238, 34), (1237, 37)]),
    (["combat_defeat", "world"], [(450, 577)]),
    (["map", "world"], [(1237, 36)]),
    (["settings", "main_menu", "world"], [(1237, 36), (1237, 36)]),
    (["title", "world"], [(640, 555)]),
])
def test_all_known_routes(replay, pages, taps):
    device = Device(sequence(*pages))
    result = replay(device)
    assert result["ok"] and result["reason"] == "world_confirmed"
    assert result["route"] == pages
    assert device.commands == taps
    assert result["known_route"]
    assert result["final_page"] == "world"
    assert all(a["outcome"] == "confirmed" for a in result["evidence"]["actions"])


def test_world_requires_two_fresh_frames(replay):
    device = Device([state("world"), state("unknown")])
    result = replay(device, transition_timeout=2)
    assert not result["ok"] and result["reason"] == "unknown_page_timeout"
    assert not device.commands


def test_fresh_source_and_destination_after_gaps(replay):
    device = Device([state(p) for p in ["home_orders", "unknown", "home_orders", "home_orders",
                    "unknown", "home_hub", "unknown", "home_hub", "home_hub",
                    "world", "unknown", "world", "world"]])
    result = replay(device)
    assert result["ok"]
    assert [a["source_state_index"] for a in result["evidence"]["actions"]] == [3, 8]
    assert device.commands == [(1237, 37), (1237, 37)]


@pytest.mark.parametrize("page", list(recovery._ONGOING))
def test_combat_is_ongoing_without_input(replay, page):
    device = Device([state(page)])
    result = replay(device)
    assert (result["status"], result["reason"]) == ("ongoing", recovery._ONGOING[page])
    assert not result["ok"] and result["ongoing"] and result["retryable"]
    assert result["known_route"] and not result["human_takeover"]
    assert device.shots == 1 and not device.commands


def test_combat_interrupts_a_pending_exit_without_further_input(replay):
    device = Device([state("crisis_preparation"), state("crisis_preparation"), state("combat_battle")])
    result = replay(device)
    assert result["reason"] == "combat_ongoing"
    assert device.commands == [(1237, 37)]


def test_settlement_waits_for_observed_results(replay):
    device = Device(sequence("combat_settlement", "combat_mvp", "combat_score", "combat_result",
                             "crisis_catalog", "commissions_hub", "world"))
    result = replay(device)
    assert result["ok"]
    assert len(device.commands) == 5
    inputs = [a for a in result["evidence"]["actions"] if a["kind"] == "tap"]
    assert inputs[0]["source"] == "combat_mvp"


def test_settlement_countdown_stall_is_specific_ongoing(replay):
    device = Device([state("combat_settlement")])
    result = replay(device, transition_timeout=2)
    assert result["reason"] == "combat_settlement_ongoing" and result["ongoing"]
    assert not device.commands


@pytest.mark.parametrize("page", ["unknown", "purchase", "dialog", "combat_purchase", "combat_revive",
                                  "combat_resource_empty", "monthly_splash", "reward_receipt"])
def test_unknown_and_unsupported_modals_never_dismissed(replay, page):
    device = Device([state(page)])
    result = replay(device, transition_timeout=2)
    assert not result["ok"] and not result["ongoing"]
    assert result["human_takeover"] and not device.commands


@pytest.mark.parametrize("page", ["home_hub", "mail", "activity_daily", "crisis_catalog", "battle_pass", "main_menu"])
def test_missing_exit_control_blocks_input(replay, page):
    device = Device([state(page, close_visible=False, control_visible=False)])
    result = replay(device)
    assert result["reason"] == "close_not_visible" and not device.commands


def test_wrong_destination_is_not_closed(replay):
    device = Device([state("home_orders"), state("home_orders"), state("mail")])
    result = replay(device)
    assert result["reason"] == "unexpected_destination"
    assert device.commands == [(1237, 37)]
    assert result["evidence"]["actions"][0]["outcome"] == "sent"


@pytest.mark.parametrize("gap", [False, True])
def test_unconfirmed_close_never_retried(replay, gap):
    device = Device([state("home_hub"), state("home_hub")]
                    + ([state("unknown")] if gap else []) + [state("home_hub")])
    result = replay(device, transition_timeout=2)
    assert result["reason"] == "transition_timeout"
    assert device.commands == [(1237, 37)]


@pytest.mark.parametrize("operation", ["screenshot", "tap", "detection"])
def test_errors_are_sanitized_and_never_retried(replay, monkeypatch, operation):
    device = Device([state("home_hub")])
    failure = Mock(side_effect=TimeoutError("private account and Android output"))
    if operation == "detection":
        monkeypatch.setattr(recovery, "detect_recovery", failure)
    else:
        monkeypatch.setattr(device, operation, failure)
    result = replay(device)
    assert result["reason"] == operation + "_error"
    assert result["error_type"] == "TimeoutError"
    assert failure.call_count == 1 and not device.commands
    assert "private account" not in json.dumps(result)
    if operation == "tap":
        assert result["evidence"]["actions"][0]["outcome"] == "unconfirmed"


def test_stale_ocr_cannot_authorize_input(replay, monkeypatch):
    timer = Clock()
    device = Device([state("home_hub")])

    def slow(frame):
        timer.sleep(3)
        return frame

    monkeypatch.setattr(recovery, "detect_recovery", slow)
    result = replay(device, timer, max_frame_age=2)
    assert result["reason"] == "stale_observation" and not device.commands


def test_absolute_deadline_includes_ocr(replay, monkeypatch):
    timer = Clock()
    device = Device([state("home_hub")])

    def slow(frame):
        timer.sleep(3)
        return frame

    monkeypatch.setattr(recovery, "detect_recovery", slow)
    result = replay(device, timer, timeout=2)
    assert result["reason"] == "deadline" and not device.commands


def test_pre_cancelled_does_not_capture(replay):
    device = Device([])
    event = Event()
    event.set()
    result = replay(device, stop_event=event)
    assert result["status"] == "cancelled" and device.shots == 0


@pytest.mark.parametrize("core", [False, True])
def test_cancelled_wait_is_interruptible(replay, monkeypatch, core):
    timer = Clock()
    device = Device([state("main_menu" if core else "home_hub")])
    event = Event()
    original = timer.sleep

    def interrupt(seconds):
        original(seconds)
        event.set()

    monkeypatch.setattr(timer, "sleep", interrupt)
    result = replay(device, timer, stop_event=event, poll_interval=2)
    assert result["status"] == "cancelled" and not device.commands
    assert max(timer.sleeps) <= 0.1
    assert device.shots == 1


def test_cancellation_after_ocr_never_taps(replay, monkeypatch):
    device = Device([state("home_hub")])
    event = Event()

    def detect(frame):
        if device.shots == 2:
            event.set()
        return frame

    monkeypatch.setattr(recovery, "detect_recovery", detect)
    result = replay(device, cancelled=event.is_set)
    assert result["status"] == "cancelled" and not device.commands


def test_keyboard_interrupt_is_not_swallowed(replay, monkeypatch):
    device = Device([])
    monkeypatch.setattr(device, "screenshot", Mock(side_effect=KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        replay(device)


def test_core_cannot_launch_or_restart_client(replay, monkeypatch):
    device = Device([state("main_menu")])
    monkeypatch.setattr(device, "screenshot", Mock(side_effect=RuntimeError("adapter focus guard")))
    result = replay(device)
    assert result["reason"] == "screenshot_error" and not device.commands


def test_core_success_is_independently_revalidated(replay):
    device = Device([state("main_menu"), state("main_menu"), state("world"), state("unknown")])
    result = replay(device, transition_timeout=2)
    assert result["reason"] == "transition_timeout" and not result["ok"]
    assert device.commands == [(1237, 36)]


def test_action_limit_includes_core_navigation(replay):
    device = Device(sequence("home_orders", "home_hub", "main_menu", "world"))
    result = replay(device, max_actions=2)
    assert result["reason"] == "action_limit"
    assert device.commands == [(1237, 37), (1237, 37)]


def test_frozen_clock_still_terminates(replay, monkeypatch):
    timer = Clock()
    monkeypatch.setattr(timer, "sleep", lambda seconds: None)
    device = Device([state("unknown")])
    result = replay(device, timer, timeout=2, poll_interval=0.5)
    assert result["reason"] == "deadline" and device.shots == 5


@pytest.mark.parametrize("kwargs", [{"timeout": 0}, {"timeout": True}, {"timeout": float("inf")},
    {"poll_interval": float("nan")}, {"transition_timeout": -1}, {"max_frame_age": 0},
    {"max_actions": 0}, {"max_actions": True}, {"cancelled": False}, {"stop_event": object()}])
def test_invalid_options_fail_before_device_access(replay, kwargs):
    device = Device([])
    with pytest.raises(ValueError):
        replay(device, **kwargs)
    assert not device.commands and device.shots == 0


_STORE = Path(os.environ.get("APC_CAPTURE_STORE", Path(__file__).resolve().parents[2] / "state/script-assets"))


def capture(name):
    metadata = _STORE / "captures" / (name + ".json")
    if not metadata.is_file():
        pytest.skip("private capture unavailable: " + name)
    meta = json.loads(metadata.read_text())
    path = _STORE / meta["original"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == meta["sha256"]
    with Image.open(path) as image:
        return np.array(image.convert("RGB"))


@pytest.mark.parametrize("name,page", [
    ("world_idle_01", "world"), ("main_menu_01", "main_menu"),
    ("daily_end_1796056578400", "activity_daily"), ("weekly_active_1796056420183", "activity_weekly"),
    ("home_hub_1796057030083", "home_hub"), ("orders_bottom_1796057343113", "home_orders"),
    ("home_collect_1_1796057089749", "home_harvest"), ("home_upgrade_1796057184357", "home_upgrade"),
    ("mail_1796056636902", "mail"), ("events_menu_1796056693944", "events"),
    ("signin_ready_1796056775015", "sign_in"), ("crisis_ready_1796057704106", "crisis_catalog"),
    ("crisis_herbs_solo_1796058617071", "crisis_preparation"),
    ("herbs_battle_1796059278146", "combat_battle"), ("crisis_marker_1796058121428", "combat_battle"),
    ("crisis_skip_confirm_1796059402589", "combat_auto_collect"),
    ("native_auto_panel_1796059360857", "combat_cutscene"), ("herbs_boss_1796059668892", "combat_victory"),
    ("crisis_claimed_1796059708926", "combat_settlement"), ("crisis_final_1796059803151", "combat_mvp"),
    ("crisis_result_1796059945755", "combat_score"), ("crisis_reward_exit_1796059990102", "combat_result"),
    ("crisis_progress_1796058275080", "combat_defeat"),
    ("catalog_back_1796061112657", "commissions_hub"),
    ("pass_open_1796061710974", "battle_pass_tasks"), ("pass_rewards_1796061895758", "battle_pass_rewards"),
    ("pass_ready_1796061645721", "battle_pass_start"),
    ("pass_claimed_tasks_1796061772188", "battle_pass_level_up"),
    ("activity_verify_current_1796064750879", "activity_weekly"),
    ("pass_live_failure_1796064189220", "battle_pass_tasks"),
    ("pass_daily_live_failure_1796068295169", "battle_pass_tasks"),
    ("weekly_reward_verify_1796066116068", "reward_receipt"),
    ("daily_silver_return_verified_1796067450336", "daily_resource_catalog"),
    ("silver_setup_shimmer_variant_1796070802923", "daily_resource_setup"),
    ("commission_resources_ready_1796066796802", "commissions_hub"),
])
def test_archived_native_detection(name, page):
    obs = recovery.detect_recovery(capture(name))
    assert obs["page"] == page
    json.dumps(obs, allow_nan=False)
    assert "evidence" not in obs  # No player balances, OCR rows or raw pixels.


@pytest.mark.parametrize("name", ["catalog_back_1796061112657", "pass_open_1796061710974",
                                  "home_hub_1796057030083", "daily_end_1796056578400"])
def test_dim_overlay_never_authorizes_a_close(name):
    rgb = (capture(name).astype(float) * 0.30).astype(np.uint8)
    assert recovery.detect_recovery(rgb)["page"] not in {e.source for e in recovery.EDGES if e.xy is not None}


@pytest.mark.parametrize("name", ["catalog_back_1796061112657", "pass_open_1796061710974"])
def test_missing_close_never_authorizes_header_route(name):
    rgb = capture(name)
    rgb[12:64, 1210:1265] = 0
    assert recovery.detect_recovery(rgb)["page"] == "unknown"


def test_malformed_rgb_skips_all_recognizers(monkeypatch):
    called = Mock(side_effect=AssertionError("recognizer must not run"))
    monkeypatch.setattr(recovery, "_combat_page", called)
    for rgb in [None, np.zeros((720, 1280, 4), dtype=np.uint8), np.zeros((720, 1280, 3))]:
        assert recovery.detect_recovery(rgb)["reason"] == "invalid_rgb"
    called.assert_not_called()


@pytest.mark.parametrize("name", ["world_idle_01", "daily_end_1796056578400"])
def test_world_and_activity_use_no_ocr_or_task_readers(monkeypatch, name):
    forbidden = Mock(side_effect=AssertionError("unrelated expensive detector"))
    monkeypatch.setattr(recovery, "recognize", forbidden)
    monkeypatch.setattr(recovery.home_tasks, "detect_home", forbidden)
    monkeypatch.setattr(recovery.rewards, "detect_rewards", forbidden)
    monkeypatch.setattr(recovery.rewards, "_receipt", forbidden)
    monkeypatch.setattr(recovery.combat, "read_combat", forbidden)
    monkeypatch.setattr(recovery.battle_pass, "detect_battle_pass", forbidden)
    assert recovery.detect_recovery(capture(name))["page"] != "unknown"
    forbidden.assert_not_called()


def test_battle_pass_exit_does_not_read_task_ledger(monkeypatch):
    forbidden = Mock(side_effect=AssertionError("recovery does not need ledger data"))
    monkeypatch.setattr(recovery.battle_pass, "_task_cards", forbidden)
    monkeypatch.setattr(recovery.battle_pass, "_progress", forbidden)
    monkeypatch.setattr(recovery.home_tasks, "detect_home", forbidden)
    monkeypatch.setattr(recovery.rewards, "detect_rewards", forbidden)
    monkeypatch.setattr(recovery.combat, "read_combat", forbidden)
    assert recovery.detect_recovery(capture("pass_open_1796061710974"))["page"] == "battle_pass_tasks"
    forbidden.assert_not_called()


def test_public_recovery_alias_for_cli(monkeypatch):
    device = Device([])
    routed = Mock(return_value={"ok": True})
    monkeypatch.setattr(recovery, "route_to", routed)
    assert recovery.recovery_to_world is recovery.recover_to_world
    assert recovery.recover_to_world(device, timeout=7) == {"ok": True}
    routed.assert_called_once_with(device, "world", timeout=7)


@pytest.mark.parametrize("destination,pages,taps", [
    ("daily", ["world", "activity_daily"], [(1029, 53)]),
    ("daily", ["world", "activity_weekly", "activity_daily"], [(1029, 53), (526, 39)]),
    ("weekly", ["world", "activity_daily", "activity_weekly"], [(1029, 53), (750, 39)]),
    ("weekly", ["activity_daily", "activity_weekly"], [(750, 39)]),
    ("daily", ["activity_weekly", "activity_daily"], [(526, 39)]),
    ("home", ["world", "main_menu", "home_hub"], [(60, 46), (373, 648)]),
    ("food", ["world", "main_menu", "home_hub", "home_food"], [(60, 46), (373, 648), (859, 625)]),
    ("production", ["home_hub", "production_buildings"], [(175, 430)]),
    ("buildings", ["production_cooking", "production_buildings"], [(1237, 36)]),
    ("cooking", ["home_food", "home_hub", "production_buildings", "production_cooking"],
     [(1237, 36), (175, 430), (540, 515)]),
    ("home_food", ["home_food"], []),
    ("production_buildings", ["production_buildings"], []),
    ("production_cooking", ["production_cooking"], []),
    ("farm", ["home_hub", "home_farm"], [(754, 625)]),
    ("seeds", ["world", "main_menu", "home_hub", "home_farm", "farm_seeds"],
     [(60, 46), (373, 648), (754, 625), (1160, 642)]),
    ("seed_warehouse", ["home_food", "home_hub", "home_farm", "farm_seeds"],
     [(1237, 36), (754, 625), (1160, 642)]),
    ("home_farm", ["home_farm"], []), ("farm_seeds", ["farm_seeds"], []),
    ("orders", ["main_menu", "home_hub", "home_orders"], [(373, 648), (961, 625)]),
    ("mail", ["world", "main_menu", "mail"], [(60, 46), (234, 108)]),
    ("events", ["home_orders", "home_hub", "main_menu", "events"], [(1237, 37), (1237, 37), (909, 36)]),
    ("signin", ["world", "main_menu", "events", "sign_in"], [(60, 46), (909, 36), (1141, 370)]),
    ("pass", ["world", "main_menu", "battle_pass_rewards"], [(60, 46), (962, 37)]),
    ("bpass", ["main_menu", "battle_pass_tasks"], [(962, 37)]),
    ("battle-pass", ["main_menu", "battle_pass_intro", "battle_pass_start", "battle_pass_rewards"],
     [recovery.battle_pass.ENTRY, recovery.battle_pass.START]),
    ("battle_pass_tasks", ["battle_pass_rewards", "battle_pass_tasks"], [(792, 694)]),
    ("battle_pass_rewards", ["battle_pass_tasks", "battle_pass_rewards"], [(511, 694)]),
    ("mail", ["battle_pass_rewards", "main_menu", "mail"], [(1237, 37), (234, 108)]),
    ("home", ["sign_in", "events", "main_menu", "home_hub"], [(1237, 37), (1237, 37), (373, 648)]),
    ("menu", ["settings", "main_menu"], [(1237, 36)]),
    ("weekly", ["title", "world", "activity_weekly"], [(640, 555), (1029, 53)]),
    ("daily", ["activity_daily"], []),
    ("pass", ["battle_pass_tasks"], []),
    ("mail", ["mail"], []),
])
def test_shared_router_enters_destinations_without_world_reset(replay, destination, pages, taps):
    device = Device(sequence(*pages))
    result = replay(device, destination=destination)
    assert result["ok"] and result["verified"] and result["status"] == "arrived"
    assert result["reason"] == "destination_confirmed"
    assert result["route"] == pages
    assert device.commands == taps
    assert result["final_page"] in result["target_pages"]
    assert all(a["outcome"] == "confirmed" for a in result["evidence"]["actions"])


@pytest.mark.parametrize("source,target,guard", [
    ("world", "mail", "world_menu"), ("world", "daily", "world_activity"),
    ("main_menu", "home", "menu_home"), ("main_menu", "mail", "menu_mail"),
    ("main_menu", "events", "menu_events"), ("main_menu", "pass", "menu_pass"),
    ("events", "signin", "events_signin"), ("home_hub", "orders", "home_orders"),
    ("home_hub", "food", "home_food_entry"), ("home_hub", "production", "home_buildings_entry"),
    ("production_buildings", "cooking", "production_cooking_entry"),
    ("home_hub", "farm", "home_farm_entry"), ("home_farm", "seeds", "farm_seeds_entry"),
    ("activity_daily", "weekly", "activity_weekly"),
    ("activity_weekly", "daily", "activity_daily"),
    ("battle_pass_rewards", "battle_pass_tasks", "pass_tasks"),
])
def test_entry_guard_is_independent_of_page_recognition(replay, source, target, guard):
    device = Device([state(source, guards={guard: False})])
    result = replay(device, destination=target)
    assert result["reason"] == "guard_not_visible" and result["failed_guard"] == guard
    assert not device.commands


def test_two_fresh_control_guards_required(replay):
    device = Device([state("main_menu", guards={"menu_mail": False}), state("main_menu"),
                     state("main_menu"), state("mail"), state("mail")])
    result = replay(device, destination="mail")
    assert result["ok"] and device.commands == [(234, 108)]
    assert result["evidence"]["actions"][0]["source_state_index"] == 2


def test_only_selected_edge_guard_is_called(replay, monkeypatch):
    guard = Mock(return_value=True)
    monkeypatch.setattr(recovery, "guard_edge", guard)
    device = Device([state("main_menu"), state("main_menu"), state("mail"), state("mail")])
    assert replay(device, destination="mail")["ok"]
    assert [call.args[0].name for call in guard.call_args_list] == ["open_mail", "open_mail"]


def test_guard_ocr_deadline_cannot_authorize_input(replay, monkeypatch):
    timer = Clock()

    def slow(*args):
        timer.sleep(3)
        return True

    monkeypatch.setattr(recovery, "guard_edge", slow)
    device = Device([state("main_menu")])
    assert replay(device, timer, destination="mail", timeout=2)["reason"] == "deadline"
    assert not device.commands


def test_guard_read_is_also_subject_to_freshness(replay, monkeypatch):
    timer = Clock()

    def stale(*args):
        timer.sleep(3)
        return True

    monkeypatch.setattr(recovery, "guard_edge", stale)
    device = Device([state("main_menu")])
    result = replay(device, timer, destination="mail", max_frame_age=2)
    assert result["reason"] == "stale_observation" and not device.commands


def test_cancellation_after_guard_prevents_input(replay, monkeypatch):
    event = Event()
    device = Device([state("main_menu")])

    def control(*args):
        if device.shots == 2:
            event.set()
        return True

    monkeypatch.setattr(recovery, "guard_edge", control)
    result = replay(device, destination="mail", stop_event=event)
    assert result["status"] == "cancelled" and not device.commands


def test_late_destination_does_not_extend_transition_deadline(replay):
    device = Device([state("home_orders"), state("home_orders"), state("home_hub"), state("home_hub")])
    result = replay(device, transition_timeout=1)
    assert result["reason"] == "transition_timeout"
    assert device.commands == [(1237, 37)]


def test_active_combat_blocks_entry_routing(replay):
    device = Device([state("combat_battle")])
    result = replay(device, destination="daily")
    assert result["reason"] == "combat_ongoing" and not device.commands


def test_fight_appearing_after_menu_exit_is_not_dismissed(replay):
    device = Device([state("main_menu"), state("main_menu"), state("combat_battle")])
    result = replay(device)
    assert result["reason"] == "combat_ongoing" and device.commands == [(1237, 36)]


def test_unobserved_entry_has_no_route_or_speculative_input(replay):
    device = Device([state("world")])
    result = replay(device, destination="crisis_preparation")
    assert result["reason"] == "no_route" and not device.commands


@pytest.mark.parametrize("destination", [None, "", "purchase", "monthly_splash", "combat_battle", []])
def test_unknown_destination_rejected_before_capture(replay, destination):
    device = Device([])
    with pytest.raises(ValueError):
        replay(device, destination=destination)
    assert device.shots == 0


def test_graph_rejects_an_edge_with_an_unreachable_alternative():
    pages = [recovery.Page(name, "test") for name in ("start", "goal", "trap")]
    edge = recovery.Edge("risky", "start", ("goal", "trap"), "recognized", (10, 10))
    graph = recovery.PageGraph(pages, [edge])
    assert "start" not in graph.policy({"goal"})


def test_graph_chooses_direct_tab_link_and_has_no_shared_parent_state():
    weekly = recovery.PAGE_GRAPH.policy({"activity_weekly"})
    home = recovery.PAGE_GRAPH.policy({"home_hub"})
    assert weekly["activity_daily"].name == "select_weekly"
    assert home["main_menu"].name == "open_home"
    assert weekly["activity_daily"].name == "select_weekly"
    with pytest.raises(TypeError):
        recovery.PAGE_GRAPH.pages["new"] = recovery.Page("new", "test")


def test_graph_declares_no_claim_purchase_fight_or_process_action():
    banned = ("claim", "purchase", "attack", "launch", "restart", "stop_game", "start_fight")
    assert not any(word in edge.name for edge in recovery.EDGES for word in banned)
    assert all(e.source in recovery.PAGE_GRAPH.pages for e in recovery.EDGES)
    assert all(p in recovery.PAGE_GRAPH.pages for e in recovery.EDGES for p in e.destinations)


@pytest.mark.parametrize("name,edge_name", [
    ("routine_world_1796056238582", "open_activity"), ("world_idle_01", "open_menu"),
    ("world_idle_01", "open_activity"), ("world_idle_02", "open_activity"),
    ("walk_ref_01", "open_activity"),
    ("main_menu_01", "open_mail"), ("main_menu_01", "open_events"),
    ("main_menu_01", "open_home"), ("main_menu_01", "open_battle_pass"),
    ("active_ready_1796056306402", "select_weekly"), ("weekly_active_1796056420183", "select_daily"),
    ("home_hub_1796057030083", "open_orders"), ("events_menu_1796056693944", "open_signin"),
    ("pass_rewards_1796061895758", "pass_tasks"), ("pass_open_1796061710974", "pass_rewards"),
    ("pass_ready_1796061645721", "start_current_pass"),
    ("activity_verify_current_1796064750879", "select_daily"),
    ("pass_live_failure_1796064189220", "pass_rewards"),
])
def test_archived_independent_entry_controls(name, edge_name):
    rgb = capture(name)
    edge = next(edge for edge in recovery.EDGES if edge.name == edge_name)
    obs = recovery.detect_recovery(rgb)
    assert obs["page"] == edge.source
    assert recovery.guard_edge(edge, rgb, obs)


@pytest.mark.parametrize("edge_name,box", [
    ("open_mail", (217, 91, 254, 125)), ("open_events", (883, 52, 934, 80)),
    ("open_home", (327, 627, 425, 690)), ("open_battle_pass", (943, 18, 983, 81)),
])
def test_menu_page_does_not_authorize_a_missing_entry(edge_name, box):
    rgb = capture("main_menu_01")
    x0, y0, x1, y1 = box
    rgb[y0:y1, x0:x1] = 0
    obs = recovery.detect_recovery(rgb)
    assert obs["page"] == "main_menu"
    edge = next(edge for edge in recovery.EDGES if edge.name == edge_name)
    assert not recovery.guard_edge(edge, rgb, obs)


def test_stop_label_alone_never_proves_defeat_exit(monkeypatch):
    monkeypatch.setattr(recovery.combat, "read_combat", lambda *args, **kwargs: {
        "page": "defeat", "verified": True, "reason": "stop_label"})
    obs = recovery._combat_page(capture("crisis_progress_1796058275080"))
    assert obs["page"] == "combat_defeat" and obs["control_visible"] is False


def test_combat_recognizer_failure_remains_no_input_ongoing(monkeypatch):
    rgb = capture("crisis_marker_1796058121428")
    monkeypatch.setattr(recovery.combat, "read_combat", Mock(side_effect=KeyError("private profile details")))
    device = Device([rgb])
    timer = Clock()
    result = recovery.recover_to_world(device, clock=timer.now, sleep=timer.sleep)
    assert result["reason"] == "combat_unconfirmed" and result["status"] == "ongoing"
    assert not result["ok"] and not device.commands
    sample = result["evidence"]["states"][-1]
    assert sample["reason"] == "combat_detection_error" and sample["error_type"] == "KeyError"
    assert "private profile details" not in json.dumps(result)


@pytest.mark.parametrize("replacement", ["missing", "dim", "solid_white", "menu_glyph"])
def test_world_recognition_does_not_authorize_an_invalid_activity_entry(replacement):
    rgb = capture("routine_world_1796056238582")
    box = rgb[31:75, 1007:1051]
    if replacement == "missing":
        box[:] = 0
    elif replacement == "dim":
        box[:] = (box.astype(float) * 0.3).astype(np.uint8)
    elif replacement == "solid_white":
        box[:] = 255
    else:
        # A nearby/menu gift is not the observed world control's silhouette.
        menu = capture("main_menu_01")
        box[:] = menu[18:62, 1047:1091]
    obs = recovery.detect_recovery(rgb)
    assert obs["page"] == "world"
    edge = next(e for e in recovery.EDGES if e.name == "open_activity")
    assert not recovery.guard_edge(edge, rgb, obs)


def test_pass_entry_uses_latest_label_guard_not_animated_template(monkeypatch):
    rgb = capture("main_menu_01")
    obs = recovery.detect_recovery(rgb)
    edge = next(e for e in recovery.EDGES if e.name == "open_battle_pass")
    monkeypatch.setattr(recovery.battle_pass, "_match", Mock(side_effect=AssertionError("obsolete menu template")))
    assert recovery.guard_edge(edge, rgb, obs)


@pytest.mark.parametrize("name,constant", [
    ("open_battle_pass", "ENTRY"), ("start_current_pass", "START"),
    ("dismiss_pass_level_up", "LEVEL_DISMISS"), ("pass_tasks", "TASKS"), ("pass_rewards", "REWARDS"),
])
def test_pass_edges_follow_owned_module_coordinates(name, constant):
    edge = next(e for e in recovery.EDGES if e.name == name)
    assert edge.xy == getattr(recovery.battle_pass, constant)


@pytest.mark.parametrize("names,destination,taps", [
    (["orders_bottom_1796057343113", "home_hub_1796057030083", "main_menu_01", "world_idle_01"],
     "world", [(1237, 37), (1237, 37), (1237, 36)]),
    (["crisis_reward_exit_1796059990102", "crisis_after_return_1796060304750",
      "catalog_back_1796061112657", "world_idle_01"],
     "world", [(1124, 647), (1238, 34), (1237, 37)]),
    (["pass_rewards_1796061895758", "main_menu_01", "mail_1796056636902"],
     "mail", [(1237, 37), (234, 108)]),
    (["routine_world_1796056238582", "active_ready_1796056306402", "weekly_active_1796056420183"],
     "weekly", [(1029, 53), (750, 39)]),
    (["activity_verify_current_1796064750879", "world_idle_01"], "world", [(1237, 37)]),
    (["pass_live_failure_1796064189220", "main_menu_01", "world_idle_01"],
     "world", [(1237, 37), (1237, 36)]),
    (["pass_daily_live_failure_1796068295169", "main_menu_01", "world_idle_01"],
     "world", [(1237, 37), (1237, 36)]),
    (["pass_daily_live_failure_1796068295169", "main_menu_01", "home_hub_1796057030083"],
     "home", [(1237, 37), (373, 648)]),
    (["weekly_reward_verify_1796066116068", "activity_verify_current_1796064750879", "world_idle_01"],
     "world", [(640, 640), (1237, 37)]),
    (["weekly_reward_verify_1796066116068", "activity_verify_current_1796064750879"],
     "weekly", [(640, 640)]),
    (["daily_silver_return_verified_1796067450336", "commission_resources_ready_1796066796802",
      "main_menu_01", "world_idle_01"], "world", [(1237, 36), (1237, 37), (1237, 36)]),
    (["silver_setup_shimmer_variant_1796070802923", "daily_silver_return_verified_1796067450336",
      "commission_resources_ready_1796066796802", "main_menu_01", "world_idle_01"],
     "world", [(1237, 36), (1237, 36), (1237, 37), (1237, 36)]),
])
def test_archived_graph_replay_without_device_access(names, destination, taps):
    frames = [capture(name) for name in names]
    device = Device([frame for frame in frames for _ in range(2)])
    timer = Clock()
    result = recovery.route_to(device, destination, clock=timer.now, sleep=timer.sleep)
    assert result["ok"] and result["final_page"] in result["target_pages"]
    assert device.commands == taps
    json.dumps(result, allow_nan=False)


def receipt(**kwargs):
    return state("reward_receipt", **{
        "reason": "receipt_labels_matched", "dismissal_supported": True,
        "dismiss_xy": [640, 640], **kwargs})


def test_receipt_recovery_needs_fresh_source_and_destination(replay):
    device = Device([receipt(), state("unknown"), receipt(), receipt(),
                     state("activity_weekly"), state("activity_weekly"), state("world"), state("world")])
    result = replay(device)
    assert result["ok"] and device.commands == [(640, 640), (1237, 37)]
    assert result["route"] == ["reward_receipt", "activity_weekly", "world"]
    assert result["evidence"]["actions"][0]["source_state_index"] == 3
    assert result.get("completed") is not True  # Navigation is not claim reconciliation.


@pytest.mark.parametrize("fields", [
    {"dismissal_supported": False}, {"dismissal_supported": None}, {"dismissal_supported": 1},
    {"dismiss_xy": None}, {"dismiss_xy": [640, 680]}, {"dismiss_xy": [0, 0]},
    {"reason": "unconfirmed_receipt"},
])
def test_only_captured_supported_receipt_is_dismissed(replay, fields):
    device = Device([receipt(**fields)])
    result = replay(device)
    assert result["reason"] == "receipt_not_dismissible" and not device.commands


def test_transient_receipt_does_not_authorize_tap(replay):
    device = Device([receipt(), state("world"), state("world")])
    assert replay(device)["ok"] and not device.commands


def test_persistent_receipt_dismissal_is_not_repeated(replay):
    device = Device([receipt()])
    result = replay(device, transition_timeout=2)
    assert result["reason"] == "transition_timeout" and device.commands == [(640, 640)]
    assert result["evidence"]["actions"][0]["outcome"] == "sent"


def test_unknown_after_receipt_is_not_assumed_world(replay):
    device = Device([receipt(), receipt(), state("unknown")])
    result = replay(device, transition_timeout=2)
    assert result["reason"] == "transition_timeout" and not result["ok"]
    assert device.commands == [(640, 640)]


def test_receipt_tap_failure_is_uncertain_and_never_retried(replay, monkeypatch):
    device = Device([receipt()])
    failing = Mock(side_effect=TimeoutError("private transport output"))
    monkeypatch.setattr(device, "tap", failing)
    result = replay(device)
    assert result["reason"] == "tap_error" and failing.call_count == 1
    assert result["evidence"]["actions"][0]["outcome"] == "unconfirmed"
    assert "private transport output" not in json.dumps(result)


def test_receipt_interrupts_entry_without_repeating_entry(replay):
    device = Device([state("events"), state("events"), receipt(), receipt(),
                     state("sign_in"), state("sign_in")])
    result = replay(device, destination="signin")
    assert result["ok"] and device.commands == [(1141, 370), (640, 640)]
    original, popup = result["evidence"]["actions"]
    assert original["outcome"] == popup["outcome"] == "confirmed"
    assert popup["expected"] == ["sign_in"] and popup["interrupted_action_index"] == 0
    assert original["destination"] == "sign_in"


def test_interrupted_receipt_retains_original_destination(replay):
    device = Device([state("events"), state("events"), receipt(), receipt(), state("mail")])
    result = replay(device, destination="signin")
    assert result["reason"] == "unexpected_destination"
    assert device.commands == [(1141, 370), (640, 640)]
    assert all(a["outcome"] == "sent" for a in result["evidence"]["actions"])


def test_receipt_disappearing_before_input_resumes_original_hop(replay):
    device = Device([state("events"), state("events"), receipt(), state("sign_in"), state("sign_in")])
    result = replay(device, destination="signin")
    assert result["ok"] and device.commands == [(1141, 370)]
    assert result["evidence"]["actions"][0]["outcome"] == "confirmed"


def test_unhandled_receipt_does_not_suspend_or_confirm_navigation(replay):
    device = Device([state("events"), state("events"), receipt(dismissal_supported=False)])
    result = replay(device, destination="signin")
    assert result["reason"] == "receipt_not_dismissible"
    assert device.commands == [(1141, 370)]
    assert result["evidence"]["actions"][0]["outcome"] == "sent"


def test_combat_after_receipt_is_left_ongoing(replay):
    device = Device([receipt(), receipt(), state("combat_battle")])
    result = replay(device)
    assert result["reason"] == "combat_ongoing" and device.commands == [(640, 640)]


def test_receipt_wait_is_interruptible_before_any_input(replay, monkeypatch):
    timer = Clock()
    event = Event()
    original = timer.sleep

    def interrupt(seconds):
        original(seconds)
        event.set()

    monkeypatch.setattr(timer, "sleep", interrupt)
    device = Device([receipt()])
    result = replay(device, timer, stop_event=event)
    assert result["status"] == "cancelled" and not device.commands


def test_receipt_uses_shared_detector_contract(monkeypatch):
    rgb = capture("weekly_reward_verify_1796066116068")
    detector = Mock(wraps=recovery.rewards._receipt)
    monkeypatch.setattr(recovery.rewards, "_receipt", detector)
    obs = recovery.detect_recovery(rgb)
    assert obs == {"page": "reward_receipt", "reason": "receipt_labels_matched",
                   "dismissal_supported": True, "dismiss_xy": [640, 640]}
    assert detector.call_count == 1
    assert recovery.guard_edge(recovery._RECEIPT_EDGE, rgb, obs)


@pytest.mark.parametrize("damage", ["title", "prompt", "dim"])
def test_receipt_without_positive_title_and_prompt_is_not_dismissible(damage):
    rgb = capture("weekly_reward_verify_1796066116068")
    if damage == "title":
        rgb[100:330, 440:840] = 0
    elif damage == "prompt":
        rgb[560:690, 360:920] = 0
    else:
        rgb = (rgb.astype(float) * 0.1).astype(np.uint8)
    obs = recovery.detect_recovery(rgb)
    assert obs["page"] == "unknown"
    assert not recovery.guard_edge(recovery._RECEIPT_EDGE, rgb, obs)


@pytest.mark.parametrize("name", ["pass_daily_live_failure_1796068295169", "pass_live_failure_1796064189220",
                                  "pass_open_1796061710974", "pass_rewards_1796061895758"])
def test_confirmed_pass_precedes_combat_and_never_scans_profiles(monkeypatch, name):
    rgb = capture(name)
    forbidden = Mock(side_effect=AssertionError("combat/profile/ledger scan on a confirmed pass"))
    monkeypatch.setattr(recovery, "_combat_page", forbidden)
    monkeypatch.setattr(recovery.combat, "_profiles", forbidden)
    monkeypatch.setattr(recovery.combat, "read_combat", forbidden)
    monkeypatch.setattr(recovery.battle_pass, "detect_battle_pass", forbidden)
    ocr = Mock(wraps=recovery.recognize)
    monkeypatch.setattr(recovery, "recognize", ocr)
    assert recovery.detect_recovery(rgb)["page"] in {"battle_pass_tasks", "battle_pass_rewards"}
    forbidden.assert_not_called()
    assert ocr.call_count == 3
    assert all(call.kwargs["line"] is True for call in ocr.call_args_list)


def test_partial_combat_matches_do_not_promote_pass_to_ongoing(monkeypatch):
    rgb = capture("pass_daily_live_failure_1796068295169")
    assert all(recovery.combat._matches(rgb, name)
               for name in ("herbs_arena_exit", "herbs_arena_goal"))
    forbidden = Mock(side_effect=AssertionError("full-screen OCR without state labels"))
    monkeypatch.setattr(recovery.combat, "read_combat", forbidden)
    ocr = Mock(wraps=recovery.recognize)
    monkeypatch.setattr(recovery, "recognize", ocr)
    assert recovery._combat_page(rgb) is None
    forbidden.assert_not_called()
    assert all(call.kwargs.get("line") is True for call in ocr.call_args_list)


def test_missing_pass_close_stays_unknown_not_false_combat(monkeypatch):
    rgb = capture("pass_daily_live_failure_1796068295169")
    rgb[12:64, 1210:1265] = 0
    forbidden = Mock(side_effect=AssertionError("partial glyphs must not trigger full combat OCR"))
    monkeypatch.setattr(recovery.combat, "read_combat", forbidden)
    assert recovery.detect_recovery(rgb)["page"] == "unknown"
    forbidden.assert_not_called()


def test_duplicate_combat_profiles_share_semantic_preflight_ocr(monkeypatch):
    rgb = capture("pass_daily_live_failure_1796068295169")
    profile = recovery.combat._profiles()["crisis_herbs_ii"]
    monkeypatch.setattr(recovery.combat, "_profiles", lambda: {f"candidate_{i}": profile for i in range(20)})
    forbidden = Mock(side_effect=AssertionError("unconfirmed profile read"))
    monkeypatch.setattr(recovery.combat, "read_combat", forbidden)
    ocr = Mock(wraps=recovery.recognize)
    monkeypatch.setattr(recovery, "recognize", ocr)
    assert recovery._combat_page(rgb) is None
    keys = [(tuple(call.kwargs["region"]), call.kwargs["line"]) for call in ocr.call_args_list]
    assert len(keys) == len(set(keys)) <= 3
    forbidden.assert_not_called()


@pytest.mark.parametrize("name,stage", [("herbs_battle_1796059278146", "crisis_herbs_ii"),
                                       ("crisis_marker_1796058121428", "crisis_wind_iii")])
def test_actual_fight_only_reads_semantically_matching_profile(monkeypatch, name, stage):
    rgb = capture(name)
    reader = Mock(wraps=recovery.combat.read_combat)
    monkeypatch.setattr(recovery.combat, "read_combat", reader)
    obs = recovery.detect_recovery(rgb)
    assert obs["page"] == "combat_battle"
    assert [call.args[1] for call in reader.call_args_list] == [stage]


def test_pass_home_route_does_not_spend_freshness_budget_on_combat(monkeypatch):
    frames = [capture(name) for name in ("pass_daily_live_failure_1796068295169",
                                         "main_menu_01", "home_hub_1796057030083")]
    device = Device([frame for frame in frames for _ in range(2)])
    timer = Clock()

    def stale_combat(frame):
        timer.sleep(5.161)
        return {"page": "combat_unconfirmed", "reason": "combat_unconfirmed"}

    scanner = Mock(side_effect=stale_combat)
    monkeypatch.setattr(recovery, "_combat_page", scanner)
    result = recovery.route_to(device, "home", clock=timer.now, sleep=timer.sleep)
    assert result["ok"] and result["final_page"] == "home_hub"
    assert device.commands == [(1237, 37), (373, 648)]
    scanner.assert_not_called()


@pytest.mark.parametrize("name,page,back", [
    ("daily_silver_return_verified_1796067450336", "daily_resource_catalog", "daily_back"),
    ("silver_setup_shimmer_variant_1796070802923", "daily_resource_setup", "daily_setup_back"),
])
def test_daily_resource_returns_require_exact_profile_and_named_back(monkeypatch, name, page, back):
    rgb = capture(name)
    reader = Mock(wraps=recovery.combat.read_combat)
    monkeypatch.setattr(recovery.combat, "read_combat", reader)
    obs = recovery.detect_recovery(rgb)
    assert obs == {"page": page, "reason": "matched", "stage_id": "daily_silver_ii",
                   "verified": True, "control_visible": True, "back_anchor": back}
    assert [call.args[1] for call in reader.call_args_list] == ["daily_silver_ii"]
    edge = recovery.PAGE_GRAPH.policy({"world"})[page]
    assert edge.xy == (1237, 36) and edge.guard == "daily_resource_back"
    assert recovery.guard_edge(edge, rgb, obs)


@pytest.mark.parametrize("name,page", [
    ("weekly_i_returned_1796110188015", "weekly_remnant_catalog"),
    ("weekly_i_setup_ready_1796108458491", "weekly_remnant_setup"),
])
def test_weekly_catalog_back_is_stage_bound_and_pixel_guarded(name, page):
    rgb = capture(name)
    obs = recovery.detect_recovery(rgb)
    assert obs["page"] == page
    assert obs["stage_id"] == "weekly_remnant_darkflame_i"
    edge = recovery.PAGE_GRAPH.policy({"world"})[page]
    assert edge.xy == (1237, 36) and edge.guard == "weekly_back"
    assert recovery.guard_edge(edge, rgb, obs)
    for fields in ({"stage_id": "daily_silver_ii"}, {"verified": False},
                   {"control_visible": False}, {"back_anchor": "setup_close"}):
        assert not recovery.guard_edge(edge, rgb, {**obs, **fields})
    rgb[12:64, 1210:1265] = 0
    assert not recovery.guard_edge(edge, rgb, obs)


def test_farm_harvest_returns_to_farm_not_home_hub():
    rgb = capture("farm_live_harvest_receipt_1796111362472")
    obs = recovery.detect_recovery(rgb)
    assert obs["page"] == "farm_harvest"
    edge = recovery.PAGE_GRAPH.policy({"world"})["farm_harvest"]
    assert edge.destinations == ("home_farm",) and edge.xy == (1231, 130)
    assert recovery.guard_edge(edge, rgb, obs)
    rgb[110:154, 1206:1254] = 0
    assert not recovery.guard_edge(edge, rgb, obs)


def test_mixed_collect_all_receipt_returns_to_hub_not_farm():
    rgb = capture("home_harvest_full_goal_1796123500000")
    obs = recovery.detect_recovery(rgb)
    assert obs == {"page": "home_harvest", "reason": "matched", "close_visible": True}
    edge = recovery.PAGE_GRAPH.policy({"world"})[obs["page"]]
    assert set(edge.destinations) == {"home_hub", "home_upgrade"}
    assert edge.xy == (1231, 130) and recovery.guard_edge(edge, rgb, obs)
    farm_edge = recovery.PAGE_GRAPH.policy({"world"})["farm_harvest"]
    assert not recovery.guard_edge(farm_edge, rgb, obs)


@pytest.mark.parametrize("name", ["farm_live_harvest_receipt_1796111362472",
                                  "farm_live_subset_receipt_1796116214292",
                                  "farm_harvest_scheduler_mismatch_1796119200000"])
def test_pure_farm_receipt_keeps_farm_route_only_with_verified_rewards(name):
    rgb = capture(name)
    obs = recovery.detect_recovery(rgb)
    assert obs["page"] == "farm_harvest" and obs["reward_verified"] is True
    edge = recovery.PAGE_GRAPH.policy({"world"})["farm_harvest"]
    assert edge.destinations == ("home_farm",)
    assert not recovery.guard_edge(edge, rgb, {**obs, "reward_verified": False})


def test_farming_header_alone_cannot_choose_receipt_destination(monkeypatch):
    rgb = capture("farm_live_harvest_receipt_1796111362472")
    monkeypatch.setattr(recovery.home_farm, "detect_farm", Mock(return_value={
        "page": "farm_harvest", "reward_verified": False, "close_visible": True}))
    monkeypatch.setattr(recovery.home_tasks, "detect_home", Mock(return_value={
        "page": "home_harvest", "reward_verified": True, "close_visible": True,
        "sections": [{"category": "farming", "quantities": [16]}]}))
    assert recovery.detect_recovery(rgb) == {"page": "unknown", "reason": "harvest_route_unverified"}


def test_unverified_mixed_receipt_is_not_sent_down_farm_return_path(monkeypatch):
    rgb = capture("home_harvest_full_goal_1796123500000")
    monkeypatch.setattr(recovery.home_tasks, "detect_home", Mock(return_value={
        "page": "home_harvest", "reward_verified": False, "close_visible": True,
        "sections": [{"category": "farming"}, {"category": "gathering"}]}))
    assert recovery.detect_recovery(rgb) == {"page": "unknown", "reason": "harvest_route_unverified"}


def test_extra_section_band_overrides_even_a_verified_first_farm_row(monkeypatch):
    rgb = capture("home_harvest_full_goal_1796123500000")
    monkeypatch.setattr(recovery.home_farm, "detect_farm", Mock(return_value={
        "page": "farm_harvest", "reward_verified": True, "close_visible": True}))
    assert recovery.detect_recovery(rgb)["page"] == "home_harvest"


@pytest.mark.parametrize("name", ["daily_silver_return_verified_1796067450336",
                                  "silver_setup_shimmer_variant_1796070802923"])
def test_daily_resource_back_cannot_be_authorized_by_stale_metadata(name):
    rgb = capture(name)
    obs = recovery.detect_recovery(rgb)
    edge = recovery.PAGE_GRAPH.policy({"world"})[obs["page"]]
    for fields in ({"stage_id": "unregistered_silver"}, {"stage_id": "crisis_herbs_ii"},
                   {"verified": False}, {"control_visible": False}, {"back_anchor": "setup_close"}):
        assert not recovery.guard_edge(edge, rgb, {**obs, **fields})
    rgb[12:64, 1210:1265] = 0
    assert not recovery.guard_edge(edge, rgb, obs)
    assert recovery.detect_recovery(rgb)["page"] != obs["page"]


@pytest.mark.parametrize("fields", [{"verified": False}, {"stage_id": "daily_silver_iii"},
                                    {"reason": "stop_label"}])
def test_daily_resource_unverified_profile_cannot_authorize_navigation(monkeypatch, fields):
    rgb = capture("daily_silver_return_verified_1796067450336")
    monkeypatch.setattr(recovery.combat, "read_combat", Mock(return_value={
        "page": "ready", "stage_id": "daily_silver_ii", "verified": True, "reason": "matched",
        "evidence": {"anchors": ["daily_title", "daily_back"]}, **fields}))
    obs = recovery._combat_page(rgb)
    assert obs["page"] != "daily_resource_catalog" and obs.get("control_visible") is not True


def test_daily_resource_reader_must_report_the_back_anchor(monkeypatch):
    rgb = capture("daily_silver_return_verified_1796067450336")
    monkeypatch.setattr(recovery.combat, "read_combat", Mock(return_value={
        "page": "ready", "stage_id": "daily_silver_ii", "verified": True,
        "reason": "matched", "evidence": {"anchors": ["daily_title"]}}))
    obs = recovery._combat_page(rgb)
    assert obs["page"] == "daily_resource_catalog" and obs["control_visible"] is False
    assert not recovery.guard_edge(recovery.PAGE_GRAPH.policy({"world"})[obs["page"]], rgb, obs)


_HOME_NAV_CAPTURES = (
    ("food_panel_ready_1796100899757", "home_food"),
    ("food_bread_select_1796100950940", "home_food"),
    ("production_buildings_1796101080245", "production_buildings"),
    ("cooking_close_1796107328300", "production_buildings"),
    ("cooking_cauldron_ready_1796101192307", "production_cooking"),
    ("cooking_started_1796107247142", "production_cooking"),
    ("cooking_finished_1796107270745", "production_cooking"),
    ("cooking_collected_1796107308424", "production_cooking"),
    ("farm_ready_1796107386840", "home_farm"),
    ("farm_seed_close_1796107582875", "home_farm"),
    ("farm_seeds_open_1796107401262", "farm_seeds"),
    ("farm_sixteen_deposit_1796107564887", "farm_seeds"),
)
_HOME_NAV_CONTROL_CAPTURES = _HOME_NAV_CAPTURES[:5] + _HOME_NAV_CAPTURES[-4:]


@pytest.mark.parametrize("name,page", _HOME_NAV_CAPTURES)
def test_home_navigation_reads_identity_not_actor_ledgers(monkeypatch, name, page):
    forbidden = Mock(side_effect=AssertionError("navigation must not read or run an actor"))
    for module, names in (
        (recovery.home_food, ("detect_food", "_inventory", "run_home_food")),
        (recovery.home_production, ("detect_production", "_buildings", "_cooking", "run_home_production")),
        (recovery.home_farm, ("detect_farm", "_slots", "_number", "run_home_farm")),
        (recovery, ("_combat_page",)),
    ):
        for attribute in names:
            monkeypatch.setattr(module, attribute, forbidden)
    rgb = capture(name)
    obs = recovery.detect_recovery(rgb)
    assert obs == {"page": page, "reason": "matched", "close_visible": True}
    edge = recovery.PAGE_GRAPH.policy({"world"})[page]
    assert edge.xy == (1237, 36)
    assert recovery.guard_edge(edge, rgb, obs)
    forbidden.assert_not_called()


@pytest.mark.parametrize("name,page", _HOME_NAV_CONTROL_CAPTURES)
@pytest.mark.parametrize("damage", ["missing", "dim", "white", "wrong_control"])
def test_home_close_guard_is_independent_and_rechecks_pixels(name, page, damage):
    rgb = capture(name)
    obs = recovery.detect_recovery(rgb)
    edge = recovery.PAGE_GRAPH.policy({"world"})[page]
    box = rgb[12:64, 1210:1265]
    if damage == "missing":
        box[:] = 0
    elif damage == "dim":
        box[:] = (box.astype(float) * 0.3).astype(np.uint8)
    elif damage == "white":
        box[:] = 255
    else:
        other = "food_panel_ready_1796100899757" if page == "production_buildings" else "cooking_close_1796107328300"
        box[:] = capture(other)[12:64, 1210:1265]
    assert not recovery.guard_edge(edge, rgb, obs)  # Old close_visible cannot authorize input.
    current = recovery.detect_recovery(rgb)
    assert current == {"page": page, "reason": "matched", "close_visible": False}
    assert not recovery.guard_edge(edge, rgb, current)


@pytest.mark.parametrize("name,page", _HOME_NAV_CONTROL_CAPTURES)
def test_home_dim_overlay_does_not_authorize_navigation(name, page):
    rgb = (capture(name).astype(float) * 0.3).astype(np.uint8)
    assert recovery.detect_recovery(rgb)["page"] == "unknown"
    edge = recovery.PAGE_GRAPH.policy({"world"})[page]
    assert not recovery.guard_edge(edge, rgb, state(page))


@pytest.mark.parametrize("name,edge_name,box", [
    ("food_after_hub_1796101021319", "open_food", (815, 648, 907, 677)),
    ("buildings_close_1796107346965", "open_food", (836, 602, 886, 641)),
    ("buildings_close_1796107346965", "open_buildings", (140, 398, 232, 433)),
    ("cooking_close_1796107328300", "open_cooking", (458, 401, 538, 452)),
    ("farm_close_1796107616937", "open_farm", (705, 648, 800, 677)),
    ("farm_seed_close_1796107582875", "open_seeds", (1133, 611, 1193, 666)),
    ("farm_ready_1796107386840", "open_seeds", (1115, 675, 1210, 701)),
])
def test_home_entry_control_is_required_even_on_recognized_page(name, edge_name, box):
    rgb = capture(name)
    edge = next(e for e in recovery.EDGES if e.name == edge_name)
    obs = recovery.detect_recovery(rgb)
    assert obs["page"] == edge.source and recovery.guard_edge(edge, rgb, obs)
    x0, y0, x1, y1 = box
    rgb[y0:y1, x0:x1] = 0
    assert recovery.detect_recovery(rgb)["page"] == edge.source
    assert not recovery.guard_edge(edge, rgb, obs)


@pytest.mark.parametrize("destination,names,taps", [
    ("home", ["food_panel_ready_1796100899757", "food_after_hub_1796101021319"], [(1237, 36)]),
    ("home", ["cooking_cauldron_ready_1796101192307", "cooking_close_1796107328300",
              "buildings_close_1796107346965"], [(1237, 36), (1237, 36)]),
    ("food", ["buildings_close_1796107346965", "food_panel_ready_1796100899757"], [(859, 625)]),
    ("cooking", ["food_after_hub_1796101021319", "production_buildings_1796101080245",
                 "cooking_cauldron_ready_1796101192307"], [(175, 430), (540, 515)]),
    ("home", ["farm_sixteen_deposit_1796107564887", "farm_seed_close_1796107582875",
              "farm_close_1796107616937"], [(1237, 36), (1237, 36)]),
    ("seeds", ["farm_close_1796107616937", "farm_ready_1796107386840", "farm_seeds_open_1796107401262"],
     [(754, 625), (1160, 642)]),
])
def test_captured_home_navigation_round_trips(destination, names, taps):
    frames = [capture(name) for name in names]
    device = Device([frame for frame in frames for _ in range(2)])
    timer = Clock()
    result = recovery.route_to(device, destination, clock=timer.now, sleep=timer.sleep)
    assert result["ok"] and result["verified"], result
    assert result.get("completed") is not True
    assert device.commands == taps
    assert all(a["outcome"] == "confirmed" for a in result["evidence"]["actions"])
    assert not {"progress", "in_flight", "checkpoint", "items", "queues"} & result.keys()


@pytest.mark.parametrize("page", list(recovery._HOME_NAV_CLOSE))
def test_home_navigation_missing_close_blocks_without_action(replay, page):
    device = Device([state(page, close_visible=False)])
    result = replay(device)
    assert result["reason"] == "close_not_visible" and not device.commands


@pytest.mark.parametrize("page,wrong", [
    ("home_food", "production_buildings"), ("production_buildings", "production_cooking"),
    ("production_cooking", "home_hub"),
    ("farm_seeds", "home_hub"), ("home_farm", "farm_seeds"),
])
def test_home_close_needs_exact_confirmed_destination_and_is_never_retried(replay, page, wrong):
    device = Device(sequence(page, wrong))
    result = replay(device)
    assert result["reason"] == "unexpected_destination" and device.commands == [(1237, 36)]
    assert result["evidence"]["actions"][0]["outcome"] == "sent"
    device = Device([state(page)])
    result = replay(device, transition_timeout=2)
    assert result["reason"] == "transition_timeout" and device.commands == [(1237, 36)]


@pytest.mark.parametrize("page", list(recovery._HOME_NAV_CLOSE))
def test_receipt_over_home_panels_reveals_page_without_claim_or_reconciliation(replay, page):
    destinations = {"home_food": ["home_hub"], "production_buildings": ["home_hub"],
                    "production_cooking": ["production_buildings", "home_hub"],
                    "home_farm": ["home_hub"], "farm_seeds": ["home_farm", "home_hub"],
                    "farm_harvest": ["home_farm", "home_hub"]}
    device = Device([receipt(), receipt()] + sequence(page, *destinations[page]))
    result = replay(device, destination="home")
    assert result["ok"] and result.get("completed") is not True
    closes = ([(1231, 130), (1237, 36)] if page == "farm_harvest"
              else [(1237, 36)] * len(destinations[page]))
    assert device.commands == [(640, 640)] + closes
    assert not {"progress", "in_flight", "checkpoint"} & result.keys()


def test_home_graph_contains_navigation_only_and_uses_actor_entry_coordinates():
    home_pages = {"home_hub", *recovery._HOME_NAV_CLOSE}
    edges = [e for e in recovery.EDGES if e.source in home_pages]
    assert {e.name for e in edges} == {
        "close_home_from_home_hub", "close_food_from_home_food",
        "close_buildings_from_production_buildings", "close_cooking_from_production_cooking",
        "close_farm_from_home_farm", "close_seeds_from_farm_seeds",
        "close_farm_harvest_from_farm_harvest",
        "open_orders", "open_food", "open_buildings", "open_cooking", "open_farm", "open_seeds"}
    assert next(e for e in edges if e.name == "open_buildings").xy == recovery.home_production.BUILDINGS_ENTRY
    assert next(e for e in edges if e.name == "open_cooking").xy == recovery.home_production.COOKING_ENTRY


@pytest.mark.parametrize("name", ["farm_wheat_add_1796107449726", "farm_quantity_sixteen_1796107544032"])
def test_farm_quantity_popup_stays_owned_by_actor_without_router_dismissal(name):
    rgb = capture(name)
    assert recovery.detect_recovery(rgb)["page"] == "farm_quantity"
    assert not any(e.source == "farm_quantity" for e in recovery.EDGES)
    close = recovery.PAGE_GRAPH.policy({"world"})["farm_seeds"]
    assert not recovery.guard_edge(close, rgb, state("farm_seeds"))
    device = Device([rgb])
    timer = Clock()
    result = recovery.recover_to_world(device, clock=timer.now, sleep=timer.sleep)
    assert result["reason"] == "no_route" and result["final_page"] == "farm_quantity"
    assert not device.commands and result.get("completed") is not True


@pytest.mark.parametrize("box", [(28, 204, 166, 237), (55, 490, 278, 540)])
def test_damaged_quantity_popup_is_never_the_underlying_seed_warehouse(box):
    rgb = capture("farm_wheat_add_1796107449726")
    x0, y0, x1, y1 = box
    rgb[y0:y1, x0:x1] = 0
    assert recovery.detect_recovery(rgb)["page"] in {"farm_quantity", "unknown"}
    assert not recovery.guard_edge(recovery.PAGE_GRAPH.policy({"world"})["farm_seeds"], rgb, state("farm_seeds"))


@pytest.mark.parametrize("name", ["home_hub_1796057030083", "farm_close_1796107616937"])
def test_farm_hub_navigation_needs_no_task_ledger_and_separates_close(monkeypatch, name):
    reader = Mock(side_effect=AssertionError("hub navigation must not read actor ledger"))
    monkeypatch.setattr(recovery.home_tasks, "detect_home", reader)
    rgb = capture(name)
    assert recovery.detect_recovery(rgb) == {"page": "home_hub", "reason": "matched", "close_visible": True}
    rgb[12:64, 1210:1265] = 0
    obs = recovery.detect_recovery(rgb)
    assert obs == {"page": "home_hub", "reason": "matched", "close_visible": False}
    edge = recovery.PAGE_GRAPH.policy({"world"})["home_hub"]
    assert not recovery.guard_edge(edge, rgb, obs)
    reader.assert_not_called()


def test_commission_hub_alias_reaches_existing_node(replay):
    device = Device(sequence("daily_resource_catalog", "commissions_hub"))
    result = replay(device, destination="commission_hub")
    assert result["ok"] and result["final_page"] == "commissions_hub"
    assert device.commands == [(1237, 36)]


def test_daily_setup_requires_catalog_before_commissions(replay):
    device = Device([state("daily_resource_setup"), state("daily_resource_setup"), state("commissions_hub")])
    result = replay(device)
    assert result["reason"] == "unexpected_destination" and device.commands == [(1237, 36)]


def test_daily_catalog_back_not_repeated_while_waiting(replay):
    device = Device([state("daily_resource_catalog")])
    result = replay(device, transition_timeout=2)
    assert result["reason"] == "transition_timeout" and device.commands == [(1237, 36)]


@pytest.mark.parametrize("page", ["combat_battle", "combat_arena_approach", "combat_victory", "combat_settlement"])
def test_daily_resource_return_edges_never_close_active_or_settlement_states(replay, page):
    device = Device([state(page, stage_id="daily_silver_ii")])
    result = replay(device, transition_timeout=2)
    assert result["status"] == "ongoing" and not device.commands


def test_daily_catalog_stage_identity_must_be_stable(replay):
    device = Device([state("daily_resource_catalog", stage_id="daily_silver_iii"),
                     state("daily_resource_catalog"), state("daily_resource_catalog"),
                     state("commissions_hub"), state("commissions_hub"), state("world"), state("world")])
    result = replay(device)
    assert result["ok"]
    assert result["evidence"]["actions"][0]["source_state_index"] == 2


def test_daily_setup_never_uses_generic_crisis_navigation_shortcut():
    rgb = capture("silver_setup_shimmer_variant_1796070802923")
    assert recovery._crisis_navigation(rgb) is None


def test_commissions_named_close_guard_checks_current_pixels():
    rgb = capture("commission_resources_ready_1796066796802")
    obs = recovery.detect_recovery(rgb)
    edge = recovery.PAGE_GRAPH.policy({"world"})[obs["page"]]
    assert edge.destinations == ("main_menu", "world")
    assert recovery.guard_edge(edge, rgb, obs)
    rgb[12:64, 1210:1265] = 0
    assert not recovery.guard_edge(edge, rgb, obs)
