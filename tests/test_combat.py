"""Offline capture recognition and SYNTHETIC controller replay. Never uses ADB.

Synthetic victory observations exercise control flow, not real game outcomes.
Only checksum-verified private captures are used for actual recognition tests.
"""

import copy
import hashlib
import json
import os
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest
from PIL import Image

from module import combat

ROOT = Path(__file__).resolve().parents[1]
STORE = Path(os.environ.get("APC_CAPTURE_STORE", ROOT.parent / "state/script-assets"))
STAGE = "crisis_wind_iii"
CONFIG = combat.CombatConfig(STAGE, "weekly_crisis", 2, 2, fight_timeout=30,
                             transition_timeout=4, stall_timeout=5)
READY = "crisis_ready_1796057704106"
SETUP = "crisis_solo_1796057788478"
ARENA = "crisis_arena_1796057945368"
APPROACH = "crisis_approach_1796057991115"
BATTLE = "crisis_marker_1796058121428"
DEFEAT = "crisis_progress_1796058275080"
HERBS = "crisis_herbs_1796058572769"
HERBS_SETUP = "crisis_herbs_solo_1796058617071"
HERBS_BATTLE = "herbs_battle_1796059278146"
COLLECTION = "crisis_skip_confirm_1796059402589"
CUTSCENE = "native_auto_panel_1796059360857"
CHEST = "herbs_boss_1796059668892"
CLAIMED = "crisis_claimed_1796059708926"
MVP = "crisis_final_1796059803151"
SCORE = "crisis_result_1796059945755"
RECEIPT = "crisis_reward_exit_1796059990102"
RETURNED = "crisis_after_return_1796060304750"
HERB_STAGE = "crisis_herbs_ii"


def capture(name):
    path = STORE / "captures" / (name + ".json")
    if not path.exists():
        pytest.skip("private immutable capture unavailable")
    meta = json.loads(path.read_text())
    path = STORE / meta["original"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == meta["sha256"]
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB"))


def state(page, *, tickets=2, damage=10, waves=0, distance=13):
    observation = {"page": page, "stage_id": STAGE, "verified": page != "unknown",
                   "reason": "matched", "evidence": {"synthetic_test_only": True}}
    if page in ("ready", "setup"):
        observation["resource"] = {"kind": "crisis_blue_ticket", "current": tickets,
                                   "total": 5, "cost": 1, "verified": True}
    if page == "arena_approach":
        observation["marker"] = {"xy": [640, 221], "distance_m": distance,
                                 "centered": True, "score": 0.99}
    if page == "battle":
        observation.update(damage=damage, waves=waves, auto_status="on", auto_control="on")
    return observation


def progress(current=0, total=2, **kwargs):
    return {"key": CONFIG.progress_key, "period": "2026-11-30", "current": current,
            "total": total, "verified": True, "evidence": {"synthetic_test_only": True}, **kwargs}


def herb_state(page, *, tickets=8, damage=10):
    observation = state(page, tickets=tickets, damage=damage, waves=None, distance=15)
    observation["stage_id"] = HERB_STAGE
    if page == "victory":
        observation["resource"] = copy.deepcopy(state("setup", tickets=tickets)["resource"])
    if "resource" in observation:
        observation["resource"].update(kind="crisis_gold_ticket", total=10)
    return observation


def herb_entry(tickets=8):
    return ([herb_state("setup", tickets=tickets)] * 2 + [herb_state("arena_approach")] * 2
            + [herb_state("battle")] * 2 + [herb_state("battle", damage=20)])


def herb_finish(tickets=8):
    return ([herb_state("victory", tickets=tickets)] * 2 + [herb_state("settlement")]
            + [herb_state("mvp")] * 2 + [herb_state("score")] * 2
            + [herb_state("result")] * 2 + [herb_state("world")] * 2
            + [herb_state("ready", tickets=tickets - 1)] * 2)


class Clock:
    now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class Replay:
    def __init__(self, frames):
        self.frames = iter(frames)
        self.last = state("unknown")
        self.taps = []
        self.reads = 0

    def screenshot(self):
        self.reads += 1
        self.last = next(self.frames, self.last)
        if isinstance(self.last, Exception):
            raise self.last
        return copy.deepcopy(self.last)

    def tap(self, x, y):
        self.taps.append((x, y))


@pytest.fixture
def replay(monkeypatch):
    profiles = copy.deepcopy(combat._profiles())
    # This fake control is deliberately never installed in production assets.
    profiles[STAGE]["states"]["victory"] = {"controls": {"finish": [1000, 650]}}
    # Legacy marker tests exercise the low-level bounded helper only. All live
    # profiles use native_auto entry and never request joystick movement.
    profiles[STAGE]["entry_mode"] = "marker_hold"
    profiles[HERB_STAGE]["entry_mode"] = "marker_hold"
    # Synthetic approach authorization ONLY for controller sequencing tests.
    # Production II entry remains gated on its own operator hold receipt.
    profiles[HERB_STAGE]["approach"] = copy.deepcopy(profiles[STAGE]["approach"])
    monkeypatch.setattr(combat, "_profiles", lambda: profiles)
    monkeypatch.setattr(combat, "read_combat", lambda image, *a, **kw: copy.deepcopy(image))

    def run(frames, *, config=CONFIG, rows=None, prepare=False, hold=None, device=None):
        device = device or Replay(frames)
        clock = Clock()
        hold = Mock() if hold is None else hold
        row_iter = iter(rows if rows is not None else [progress(), progress(1), progress(2)])
        check = Mock(side_effect=lambda device: copy.deepcopy(next(row_iter)))
        kwargs = {"hold_joystick": hold, "sleep": clock.sleep, "monotonic": clock}
        if prepare:
            report = combat.prepare_combat(device, config, **kwargs)
        else:
            report = combat.run_combat(device, config, recheck_progress=check, **kwargs)
        json.dumps(report, allow_nan=False)
        return report, device, hold, check
    return run


def entry(tickets=2):
    return ([state("setup", tickets=tickets)] * 2 + [state("arena_approach")] * 2
            + [state("battle")] * 2)


def victory(tickets=1):
    return ([state("battle", damage=20)] + [state("victory")] * 2
            + [state("ready", tickets=tickets)] * 4)


def test_real_profile_refuses_missing_win_before_any_device_access():
    device, check = Mock(), Mock()
    report = combat.run_combat(device, CONFIG, recheck_progress=check)
    assert report["reason"] == "capture_calibration_required"
    assert "victory" in report["capabilities"]["missing"]
    assert report["ok"] and not report["completed"] and not report["verified"]
    assert report["attempts"] == report["victories"] == 0
    assert not device.mock_calls and not check.mock_calls


def test_states_alone_cannot_bypass_approach_calibration(monkeypatch):
    profiles = copy.deepcopy(combat._profiles())
    profiles[STAGE]["states"]["victory"] = {"controls": {"finish": [1000, 650]}}
    profiles[STAGE]["approach"]["verified"] = False
    monkeypatch.setattr(combat, "_profiles", lambda: profiles)
    device = Mock()
    report = combat.run_combat(device, CONFIG, recheck_progress=Mock())
    assert report["capabilities"]["missing"] == ["approach_verification"]
    assert report["reason"] == "capture_calibration_required" and not device.mock_calls


def test_repeated_native_progress_needs_real_result_and_weekly_readback(replay):
    frames = [state("ready")] * 4 + entry() + victory() + entry(1) + victory(0)
    report, device, hold, check = replay(frames)
    assert report["completed"] and report["verified"]
    assert report["attempts"] == report["victories"] == report["resource_reserved"] == 2
    assert check.call_count == 3 and hold.call_count == 2
    assert device.taps == [(1065, 647), (1060, 671), (1000, 650)] * 2
    assert all(action["outcome"] != "unconfirmed" for action in report["evidence"]["actions"])
    assert len(report["evidence"]["battle_progress"]) == 2
    hold.assert_called_with(device, dx=0, dy=-80, seconds=2.0)


def test_fight_limit_is_pending_not_success(replay):
    report, device, hold, _ = replay([state("ready")] * 4 + entry() + victory(),
                                    config=replace(CONFIG, max_fights=1))
    assert report["reason"] == "fight_limit" and report["ok"]
    assert not report["completed"] and report["victories"] == 1
    assert len(device.taps) == 3 and hold.call_count == 1


def test_already_complete_progress_never_spends(replay):
    report, device, hold, check = replay([state("ready")] * 4, rows=[progress(2)])
    assert report["completed"] and report["victories"] == 0
    assert not device.taps and not hold.called and check.call_count == 1


@pytest.mark.parametrize("config,tickets,reason", [
    (replace(CONFIG, resource_cap=0), 2, "resource_cap"),
    (replace(CONFIG, reserve=2), 2, "resource_exhausted"),
    (CONFIG, 0, "resource_exhausted"),
])
def test_resource_caps_apply_before_solo(replay, config, tickets, reason):
    report, device, hold, _ = replay([state("ready", tickets=tickets)] * 4, config=config)
    assert report["reason"] == reason and report["ok"] and not report["completed"]
    assert not device.taps and not hold.called


def test_cap_rechecked_before_second_fight(replay):
    report, device, hold, _ = replay([state("ready")] * 4 + entry() + victory(),
                                    config=replace(CONFIG, resource_cap=1))
    assert report["reason"] == "resource_cap" and report["victories"] == 1
    assert len(device.taps) == 3 and hold.call_count == 1


@pytest.mark.parametrize("resource", [
    {"verified": False}, {"kind": "yellow_ticket"}, {"cost": 2}, {"current": None},
])
def test_uncertain_resources_never_start(replay, resource):
    frame = state("ready")
    frame["resource"].update(resource)
    report, device, hold, _ = replay([frame] * 4)
    assert report["reason"] == "resource_unverified" and not device.taps and not hold.called


def test_resource_change_in_setup_is_not_silently_accepted(replay):
    report, device, hold, _ = replay([state("ready")] * 4 + [state("setup", tickets=1)] * 2)
    assert report["reason"] == "resource_changed_before_start"
    assert device.taps == [(1065, 647)] and not hold.called


@pytest.mark.parametrize("page", ["battle", "victory", "arena_approach", "world"])
def test_stale_mid_fight_or_result_cannot_be_adopted(replay, page):
    report, device, hold, check = replay([state(page)] * 2)
    assert not report["ok"] and not report["completed"]
    assert not device.taps and not hold.called and not check.called


def test_unknown_frames_never_authorize_input(replay):
    report, device, hold, _ = replay([state("unknown")])
    assert report["reason"] == "unconfirmed_page" and not device.taps and not hold.called


def test_prepare_is_explicit_pending_handoff_not_victory(replay):
    report, device, hold, _ = replay([state("ready")] * 2 + entry(), prepare=True)
    assert report["reason"] == "native_auto_monitor_handoff"
    assert report["ok"] and not report["completed"] and report["victories"] == 0
    assert report["handoff"]["page"] == "battle"
    assert device.taps == [(1065, 647), (1060, 671)] and hold.call_count == 1


@pytest.mark.parametrize("marker", [None, {"centered": False, "distance_m": 13},
                                     {"centered": True, "distance_m": 12},
                                     {"centered": True, "distance_m": None}])
def test_approach_no_free_roaming(replay, marker):
    frame = state("arena_approach")
    frame["marker"] = marker
    frames = [state("ready")] * 4 + [state("setup")] * 2 + [frame] * 2
    report, device, hold, _ = replay(frames)
    assert report["reason"] == "approach_marker_unconfirmed"
    assert not hold.called and len(device.taps) == 2


def test_no_second_hold_if_objective_does_not_change(replay):
    frames = [state("ready")] * 4 + [state("setup")] * 2 + [state("arena_approach")] * 20
    report, device, hold, _ = replay(frames)
    assert report["reason"] == "unconfirmed_page"
    assert hold.call_count == 1 and len(device.taps) == 2


def test_hold_error_never_falls_back_to_swipe_or_attack(replay):
    hold = Mock(side_effect=TimeoutError("private transport"))
    report, device, hold, _ = replay([state("ready")] * 4 + entry(), hold=hold)
    assert report["reason"] == "approach_hold_error" and report["error_type"] == "TimeoutError"
    assert hold.call_count == 1 and len(device.taps) == 2
    assert "private transport" not in json.dumps(report)


def test_no_automatic_progress_stops_without_attack_or_retry(replay):
    idle = state("battle")
    idle.update(auto_status="idle", auto_control="off")
    report, device, hold, _ = replay([state("ready")] * 4 + entry() + [idle] * 12)
    assert report["reason"] == "native_auto_stalled" and report["victories"] == 0
    assert device.taps == [(1065, 647), (1060, 671)] and hold.call_count == 1


def test_single_enemy_objective_never_invents_a_wave_counter(replay):
    frames = [state("ready")] * 4 + entry() + victory()
    for frame in frames:
        if frame["page"] == "battle":
            frame["waves"] = None
    report, device, _, _ = replay(frames, rows=[progress(0, 1), progress(1, 1)])
    assert report["completed"] and report["victories"] == 1
    assert report["evidence"]["battle_progress"][0]["from_waves"] is None
    assert len(device.taps) == 3


def test_explicit_auto_status_requires_two_frames_but_never_toggles(replay):
    frames = [state("ready")] * 4 + entry() + victory()
    for frame in frames:
        if frame["page"] == "battle":
            frame.update(damage=10, auto_status="on")
    report, device, _, _ = replay(frames, rows=[progress(0, 1), progress(1, 1)])
    assert report["completed"] and report["evidence"]["automatic_mode"]["consecutive_frames"] == 2
    assert "battle_progress" not in report["evidence"]
    assert device.taps == [(1065, 647), (1060, 671), (1000, 650)]


def test_idle_label_never_proves_automatic_mode(replay):
    frames = [state("ready")] * 4 + entry() + [state("victory")] * 2
    for frame in frames:
        if frame["page"] == "battle":
            frame["auto_status"] = "idle"
    report, device, _, _ = replay(frames)
    assert report["reason"] == "victory_without_native_auto" and len(device.taps) == 2


def test_known_cutscene_pauses_stall_clock_without_skip_input(replay):
    frames = [state("ready")] * 4 + entry() + [state("cutscene")] * 10
    frames += [state("battle", damage=20)] + victory()
    report, device, _, _ = replay(frames, rows=[progress(0, 1), progress(1, 1)])
    assert report["completed"] and device.taps == [(1065, 647), (1060, 671), (1000, 650)]


def test_damage_ocr_spike_does_not_abort_verified_auto_battle(replay):
    frames = [state("ready")] * 4 + entry()
    frames += [state("battle", damage=n) for n in (31537, 234425, 36115)] + victory()
    report, _, _, _ = replay(frames, rows=[progress(0, 1), progress(1, 1)])
    assert report["completed"] and report["victories"] == 1
    assert report["evidence"]["noisy_damage"]


@pytest.mark.parametrize("timeout,reason", [(3, "cutscene_timeout"), (120, "fight_timeout")])
def test_cutscene_wait_is_bounded_independently_and_absolutely(replay, timeout, reason):
    frames = [state("ready")] * 4 + entry() + [state("cutscene")] * 40
    report, device, _, _ = replay(frames, config=replace(CONFIG, cutscene_timeout=timeout))
    assert report["reason"] == reason and report["victories"] == 0 and len(device.taps) == 2


def test_disappearing_skip_can_only_observe_collection_popup_never_tap(replay):
    frames = [state("ready")] * 4 + entry() + [state("cutscene"), state("auto_collect")]
    report, device, _, _ = replay(frames)
    assert report["reason"] == "auto_collect" and report["victories"] == 0
    assert device.taps == [(1065, 647), (1060, 671)]


def test_global_fight_timeout_even_while_damage_increases(replay):
    frames = [state("ready")] * 4 + entry() + [state("battle", damage=n) for n in range(11, 100)]
    report, device, hold, _ = replay(frames, config=replace(CONFIG, fight_timeout=12))
    assert report["reason"] == "fight_timeout" and report["victories"] == 0
    assert len(device.taps) == 2 and hold.call_count == 1


def test_timeout_during_setup_cannot_launch_a_fight(replay):
    report, device, hold, _ = replay([state("ready")] * 4 + entry(),
                                    config=replace(CONFIG, fight_timeout=1))
    assert report["reason"] == "fight_timeout" and report["attempts"] == 0
    assert device.taps == [(1065, 647)] and not hold.called


def test_victory_needs_prior_automatic_progress(replay):
    report, device, _, _ = replay([state("ready")] * 4 + entry() + [state("victory")] * 2)
    assert report["reason"] == "victory_without_native_auto" and report["victories"] == 0
    assert len(device.taps) == 2


def test_a_single_result_frame_is_not_a_win(replay):
    frames = [state("ready")] * 4 + entry() + [state("battle", damage=20), state("victory")]
    frames += [state("unknown")] * 8
    report, device, _, _ = replay(frames)
    assert not report["completed"] and report["victories"] == 0 and len(device.taps) == 2


def test_defeat_exits_once_never_rechallenges(replay):
    frames = [state("ready")] * 4 + entry() + [state("defeat")] * 3
    frames += [state("unknown"), state("world"), state("world")]
    report, device, hold, check = replay(frames)
    assert report["reason"] == "defeat" and not report["completed"] and report["victories"] == 0
    assert device.taps == [(1065, 647), (1060, 671), (450, 577)]
    assert hold.call_count == 1 and check.call_count == 1
    assert report["final_page"] == "world"


@pytest.mark.parametrize("page", ["revive", "purchase", "resource_empty"])
def test_stop_prompts_never_get_any_dismiss_or_purchase_tap(replay, page):
    report, device, hold, _ = replay([state("ready")] * 4 + entry() + [state(page)])
    assert report["reason"] == page and len(device.taps) == 2 and hold.call_count == 1


@pytest.mark.parametrize("row,reason", [
    (progress(0), "progress_unchanged"),
    (progress(1, period="2026-12-07"), "progress_period_changed"),
    (progress(1, verified=False), "progress_unverified"),
    (progress(1, key="wrong"), "progress_unverified"),
    (progress(1, total=3), "progress_inconsistent"),
    (progress(1, evidence={}), "progress_unverified"),
])
def test_progress_must_be_fresh_correct_and_same_period(replay, row, reason):
    report, device, hold, _ = replay([state("ready")] * 4 + entry() + victory(),
                                    rows=[progress(), row])
    assert report["reason"] == reason and not report["completed"]
    assert len(device.taps) == 3 and hold.call_count == 1


def test_no_assumption_that_exit_or_win_charged_ticket(replay):
    report, device, _, _ = replay([state("ready")] * 4 + entry() + victory(tickets=2))
    assert report["reason"] == "resource_spend_unverified"
    assert report["victories"] == 1 and not report["completed"] and len(device.taps) == 3


def test_transport_failure_does_not_retry_or_claim_an_outcome(replay):
    device = Replay([state("setup")] * 4)
    device.tap = Mock(side_effect=TimeoutError("private address"))
    report, device, hold, _ = replay([], device=device)
    assert report["reason"] == "start_error" and report["attempts"] == 1
    assert report["resource_reserved"] == 1 and report["victories"] == 0
    device.tap.assert_called_once_with(1060, 671)
    assert not hold.called and "private address" not in json.dumps(report)


def test_screenshot_failure_stops_without_inputs(replay):
    report, device, hold, _ = replay([TimeoutError("private")])
    assert report["reason"] == "screenshot_error" and not device.taps and not hold.called


@pytest.mark.parametrize("field,value", [("stage_id", ""), ("progress_key", ""),
                                         ("max_fights", True), ("max_fights", 0),
                                         ("resource_cap", -1), ("reserve", 1.5),
                                         ("fight_timeout", float("inf")),
                                         ("transition_timeout", float("nan")),
                                         ("poll_interval", 0), ("stall_timeout", True)])
def test_invalid_configuration_rejected_before_io(field, value):
    with pytest.raises(ValueError):
        replace(CONFIG, **{field: value})


def test_long_stage_timeouts_are_configurable_not_300_second_objectives():
    assert combat.CombatConfig(STAGE, "weekly", 1, 1).fight_timeout == 1200
    for seconds in (900, 1200, 3600):
        assert replace(CONFIG, fight_timeout=seconds).fight_timeout == seconds
    assert replace(CONFIG, stall_timeout=900, cutscene_timeout=900).cutscene_timeout == 900
    for field, seconds in (("fight_timeout", 3601), ("cutscene_timeout", 901),
                           ("stall_timeout", 901), ("cutscene_timeout", float("nan"))):
        with pytest.raises(ValueError):
            replace(CONFIG, **{field: seconds})


@pytest.mark.parametrize("frame", [None, np.zeros((720, 1280), np.uint8),
                                    np.zeros((720, 1280, 3), np.float32)])
def test_invalid_rgb_never_calls_ocr(frame):
    ocr = Mock()
    assert combat.read_combat(frame, STAGE, ocr=ocr)["reason"] == "invalid_rgb"
    ocr.assert_not_called()


def test_unknown_difficulty_never_inherits_iii():
    device = Mock()
    report = combat.run_combat(device, replace(CONFIG, stage_id="crisis_wind_i"))
    assert report["reason"] == "stage_not_registered" and not device.mock_calls


def test_observed_herbs_is_enabled_without_an_extra_calibration_latch():
    assert combat.combat_capabilities(HERB_STAGE)["supported"] is True
    assert combat.combat_capabilities(HERB_STAGE)["missing"] == []


def test_native_touch_adapter_uses_seconds_without_opening_transport(monkeypatch):
    from module import touch
    hold = Mock()
    monkeypatch.setattr(touch, "hold_joystick", hold)
    device = Mock()
    combat._native_hold(device, dx=0, dy=-80, seconds=2.0)
    hold.assert_called_once_with(device, 0, -80, 2.0)
    assert not device.mock_calls


@pytest.fixture(scope="module")
def real_ocr():
    from module.ocr import OCRUnavailableError, recognize, verify_models
    try:
        verify_models()
    except OCRUnavailableError:
        pytest.skip("optional pinned OCR models unavailable")
    return recognize


@pytest.mark.parametrize("name,page", [(READY, "ready"), (SETUP, "setup"),
                                      (ARENA, "arena_approach"), (APPROACH, "arena_approach"),
                                      (BATTLE, "battle"), (DEFEAT, "defeat")])
def test_actual_captures(real_ocr, name, page):
    observation = combat.read_combat(capture(name), STAGE, ocr=real_ocr)
    assert observation["page"] == page and observation["verified"], observation
    if page in ("ready", "setup"):
        assert observation["resource"] == {"kind": "crisis_blue_ticket", "current": 2,
                                           "total": 5, "cost": 1, "verified": True}
    if name in (ARENA, APPROACH):
        assert observation["marker"]["distance_m"] == (15 if name == ARENA else 13)
        assert observation["marker"]["centered"]
    if name == BATTLE:
        assert observation["damage"] == 3795 and observation["waves"] == 0
    if name == DEFEAT:
        assert observation["reason"] == "matched"


@pytest.mark.parametrize("name", [READY, SETUP, DEFEAT])
def test_dimmed_captures_cannot_authorize_controls(name):
    image = capture(name) // 2
    names = combat._profiles()[STAGE]["states"][{READY: "ready", SETUP: "setup", DEFEAT: "defeat"}[name]]["anchors"]
    assert not all(combat._matches(image, anchor) for anchor in names)


def test_old_a_rank_and_setup_objectives_are_not_wins(real_ocr):
    for name in (READY, SETUP):
        assert combat.read_combat(capture(name), STAGE, ocr=real_ocr)["page"] != "victory"


def test_regression_failed_screen_never_victory(real_ocr):
    out = combat.read_combat(capture(DEFEAT), STAGE, ocr=real_ocr)
    assert out["page"] == "defeat"
    assert "retry" not in combat._profiles()[STAGE]["states"]["defeat"]["controls"]


@pytest.mark.parametrize("name,page", [(HERBS, "ready"), (HERBS_SETUP, "setup")])
def test_herbs_ii_has_its_own_stage_difficulty_and_gold_resource(real_ocr, name, page):
    out = combat.read_combat(capture(name), "crisis_herbs_ii", ocr=real_ocr)
    assert out["page"] == page and out["verified"], out
    assert out["resource"] == {"kind": "crisis_gold_ticket", "current": 8,
                                "total": 10, "cost": 1, "verified": True}
    assert out["page"] != "victory"  # Existing S rank is historical, not a result.


def test_herbs_own_arena_marker_read_without_inheriting_movement(real_ocr):
    out = combat.read_combat(capture("herbs_arena_1796058754355"), "crisis_herbs_ii", ocr=real_ocr)
    assert out["page"] == "arena_approach"
    assert out["marker"]["distance_m"] == 15 and out["marker"]["centered"]
    assert combat._profiles()[HERB_STAGE]["approach"]["before"] == "herbs_arena_1796058754355"


def test_actual_herbs_battle_idle_is_not_victory_or_auto_toggle(real_ocr):
    out = combat.read_combat(capture(HERBS_BATTLE), "crisis_herbs_ii", ocr=real_ocr)
    assert out["page"] == "battle" and out["damage"] == 8045, out
    assert out["waves"] is None and out["auto_status"] == "idle"
    assert combat._profiles()[HERB_STAGE]["states"]["battle"]["controls"] == {"enable_auto": [1233, 44]}


def test_actual_collection_popup_is_off_and_never_battle_or_skip(real_ocr):
    out = combat.read_combat(capture(COLLECTION), "crisis_herbs_ii", ocr=real_ocr)
    assert out["page"] == "auto_collect" and out["collection_mode"] == "off", out
    assert out["auto_status"] == "on"
    assert "damage" not in out  # Its last digit is obscured by the modal.
    assert "controls" not in out


def test_actual_cutscene_auto_is_not_battle_auto(real_ocr):
    out = combat.read_combat(capture(CUTSCENE), "crisis_herbs_ii", ocr=real_ocr)
    assert out["page"] == "cutscene" and out["verified"], out
    assert "auto_status" not in out and "controls" not in out
    assert "controls" not in combat._profiles()["crisis_herbs_ii"]["states"]["cutscene"]


def test_collection_label_stops_even_if_popup_anchors_are_damaged():
    image = capture(COLLECTION).copy()
    image[249:278, 1015:1043] = 0
    def ocr(rgb, *, region, **kwargs):
        if tuple(region) == (0, 0, 1280, 695):
            return [{"text": combat._AUTO_COLLECT, "confidence": 0.99, "box": [313, 346, 509, 367]}]
        return []
    out = combat.read_combat(image, "crisis_herbs_ii", ocr=ocr)
    assert out["page"] == "auto_collect" and out["collection_mode"] == "unknown"


@pytest.mark.parametrize("name,page", [(CHEST, "victory"), (CLAIMED, "settlement"),
                                       (MVP, "mvp"), (SCORE, "score"), (RECEIPT, "result")])
def test_actual_postbattle_receipt_sequence(real_ocr, name, page):
    out = combat.read_combat(capture(name), HERB_STAGE, ocr=real_ocr)
    assert out["page"] == page and out["verified"], out
    if name == CHEST:
        assert out["resource"] == {"kind": "crisis_gold_ticket", "current": 8,
                                    "total": 10, "cost": 1, "verified": True}
    if name in (SCORE, RECEIPT):
        assert out["evidence"]["lines"]["completed"] == "\u5b8c\u6210\u59d4\u6258"
        assert "result_gold_star" in out["evidence"]["anchors"]
    if name == RECEIPT:
        assert out["evidence"]["lines"]["coins"] == "600"
        assert out["evidence"]["lines"]["leaf"] == "24"


def test_two_receipts_repeat_only_after_exit_resource_and_weekly_readback(replay):
    frames = [herb_state("ready")] * 4 + herb_entry() + herb_finish()
    frames += herb_entry(7) + herb_finish(7)
    report, device, hold, check = replay(frames, config=replace(CONFIG, stage_id=HERB_STAGE))
    assert report["completed"] and report["victories"] == report["attempts"] == 2
    assert report["resource_reserved"] == report["resource_spent_verified"] == 2
    assert device.taps == [(1065, 647), (1065, 671), (995, 535),
                           (640, 664), (640, 664), (1124, 647)] * 2
    assert hold.call_count == 2 and check.call_count == 3
    claims = [action for action in report["evidence"]["actions"] if action["name"] == "claim_reward"]
    assert len(claims) == 2 and all(action["outcome"] == "reward_receipt_verified" for action in claims)


@pytest.mark.parametrize("change", [{"cost": 2}, {"current": 9}, {"current": 0},
                                    {"kind": "crisis_blue_ticket"}, {"verified": False}])
def test_chest_claim_rechecks_resource_without_double_reservation(replay, change):
    chest = herb_state("victory")
    chest["resource"].update(change)
    frames = [herb_state("ready")] * 4 + herb_entry() + [chest] * 2
    report, device, _, _ = replay(frames, config=replace(CONFIG, stage_id=HERB_STAGE, resource_cap=1))
    assert report["reason"] == "reward_resource_unverified" and report["victories"] == 1
    assert report["resource_spent_verified"] == 0 and len(device.taps) == 2


@pytest.mark.parametrize("phase,expected_taps", [("victory", 3), ("mvp", 4), ("score", 5), ("result", 6)])
def test_receipt_inputs_never_repeat_when_a_transition_stalls(replay, phase, expected_taps):
    frames = [herb_state("ready")] * 4 + herb_entry()
    stages = ["victory", "mvp", "score", "result"]
    for page in stages[:stages.index(phase) + 1]:
        frames += [herb_state(page)] * 2
    report, device, _, check = replay(frames, config=replace(CONFIG, stage_id=HERB_STAGE))
    assert report["reason"] == "unconfirmed_page" and not report["completed"]
    assert len(device.taps) == expected_taps and check.call_count == 1


@pytest.mark.parametrize("anchor", ["chest_multiplier", "chest_ticket", "chest_cost", "chest_claim"])
def test_chest_controls_require_all_captured_guards(anchor):
    image = capture(CHEST).copy()
    box = combat._templates()[anchor][0]["box"]
    x0, y0, x1, y1 = box
    image[y0:y1, x0:x1] = 0
    out = combat.read_combat(image, HERB_STAGE, ocr=lambda *a, **kw: [])
    assert out["page"] == "unknown"


def test_missing_completion_star_rejects_both_score_and_receipt():
    for name in (SCORE, RECEIPT):
        image = capture(name).copy()
        image[182:210, 741:765] = 0
        assert not combat._matches(image, "result_gold_star")


def test_score_absence_guards_prevent_an_extra_blank_tap_on_receipt():
    receipt = capture(RECEIPT)
    spec = combat._profiles()[HERB_STAGE]["states"]["score"]
    assert all(combat._matches(receipt, name) for name in spec["absent_anchors"])


def test_actual_catalog_readback_verifies_gold_spend_and_shifted_ii_badge(real_ocr):
    before = combat.read_combat(capture(HERBS), HERB_STAGE, ocr=real_ocr)
    after = combat.read_combat(capture(RETURNED), HERB_STAGE, ocr=real_ocr)
    assert after["page"] == "ready" and after["resource"]["verified"], after
    assert before["resource"]["current"] == 8 and after["resource"]["current"] == 7
    assert after["resource"]["kind"] == "crisis_gold_ticket"
    assert "herbs_difficulty_return" in after["evidence"]["anchors"]


def test_real_receipt_flow_replay_requires_one_claim_and_guarded_advances(real_ocr):
    chest = combat.read_combat(capture(CHEST), HERB_STAGE, ocr=real_ocr)
    frames = ([capture(CLAIMED)] + [capture(MVP)] * 2 + [capture(SCORE)] * 2
              + [capture(RECEIPT)] * 2 + [capture(RETURNED)] * 2)
    device, clock = Replay(frames), Clock()
    run = combat._Run(device, replace(CONFIG, stage_id=HERB_STAGE), None,
                      real_ocr, clock.sleep, clock, Mock())
    run.result["resource_reserved"] = 1
    run.result["evidence"]["states"].append(chest)
    run.last_capture_at = clock()
    run.settle(chest, 8)
    assert run.result["final_page"] == "ready"
    assert device.taps == [(995, 535), (640, 664), (640, 664), (1124, 647)]
    assert run.result["evidence"]["actions"][0]["outcome"] == "reward_receipt_verified"


def test_explicit_config_aliases_and_no_artificial_run_resource_caps():
    config = combat.CombatConfig("crisis_herbs", difficulty=2, max_runs=250,
                                 resource_cap=50000, reserve=20000, multiplier=3)
    assert config.max_fights == 250 and combat._resolve_stage(config) == HERB_STAGE
    assert combat.stage_registry()[HERB_STAGE]["supported"]
    for fields in ({"max_runs": 2, "max_fights": 1}, {"max_runs": True}, {"multiplier": 4},
                   {"difficulty": False}, {"navigate": "yes"}):
        with pytest.raises(ValueError):
            combat.CombatConfig(HERB_STAGE, max_fights=fields.get("max_fights", 1),
                                **{k: v for k, v in fields.items() if k != "max_fights"})


def test_config_generator_registry_metadata_is_explicit_and_json_safe():
    registry = combat.stage_registry()
    assert registry[HERB_STAGE]["config_group"] == "NativeAutoCrisisHerbsII"
    assert registry[STAGE]["config_group"] == "NativeAutoCrisisWindIII"
    assert registry[HERB_STAGE]["supported_multipliers"] == [1]
    assert registry[HERB_STAGE]["supported_difficulties"] == ["II"]
    assert registry[HERB_STAGE]["default_enabled"] is False
    assert registry[HERB_STAGE]["default_schedule"] == "weekly"
    json.dumps(registry, allow_nan=False)


def test_wrong_difficulty_and_unregistered_stage_stop_before_device_access():
    for config, reason in ((replace(CONFIG, stage_id=HERB_STAGE, difficulty=3), "stage_difficulty_mismatch"),
                            (replace(CONFIG, stage_id="unobserved", difficulty=2), "stage_not_registered")):
        device = Mock()
        report = combat.run_combat(device, config)
        assert report["reason"] == reason and not device.mock_calls
        assert report["debug"]["reason"] == reason


def test_run_count_completion_does_not_require_a_weekly_row(replay):
    frames = [herb_state("ready")] * 2 + herb_entry() + herb_finish()
    config = combat.CombatConfig("crisis_herbs", max_runs=1, difficulty="II", resource_cap=1)
    report, device, _, check = replay(frames, config=config)
    assert report["completed"] and report["reason"] == "runs_verified"
    assert report["resource_spent_verified"] == 1 and not check.called
    assert len(device.taps) == 6


def test_multiplier_reservation_and_reserve_apply_before_launch(replay):
    frames = [herb_state("ready", tickets=2)] * 4
    config = replace(CONFIG, stage_id=HERB_STAGE, multiplier=3)
    report, device, hold, _ = replay(frames, config=config)
    assert report["reason"] == "resource_cap" and not device.taps and not hold.called
    report, device, _, _ = replay(frames, config=replace(config, resource_cap=3))
    assert report["reason"] == "resource_exhausted" and not device.taps


def test_active_auto_static_damage_does_not_trigger_idle_stall(replay):
    battle = state("battle")
    battle["auto_status"] = "on"
    frames = [state("ready")] * 4 + entry() + [battle] * 12 + victory()
    report, device, _, _ = replay(frames, rows=[progress(0, 1), progress(1, 1)])
    assert report["completed"] and len(device.taps) == 3


def test_active_auto_still_has_bounded_no_progress_state(replay):
    battle = state("battle")
    battle["auto_status"] = "on"
    frames = [state("ready")] * 4 + entry() + [battle] * 25
    report, device, _, _ = replay(frames, config=replace(CONFIG, state_timeout=10))
    assert report["reason"] == "battle_state_timeout" and len(device.taps) == 2
    assert report["debug"]["last_page"] == "battle"


def test_registry_inheritance_merges_states_and_can_remove_unsupported_controls():
    base = {"resource": "gold", "states": {"ready": {"lines": {"title": 1}, "controls": {"solo": [1, 2]}}}}
    child = {"resource": "stamina", "states": {"ready": {"controls": None}}}
    merged = combat._merge(base, child)
    assert merged == {"resource": "stamina", "states": {"ready": {"lines": {"title": 1}}}}
    assert "controls" in base["states"]["ready"]


def test_navigation_reuses_recovery_menu_then_guarded_registry_selectors(monkeypatch):
    profile = combat._profiles()[HERB_STAGE]
    data = json.loads((combat.ASSETS / "navigation.json").read_text())
    steps = data["routes"]["crisis"] + profile["navigation"]["selectors"]
    frames = [state("world")]
    expected = []
    for index, step in enumerate(steps):
        obs = {"page": step["page"], "command": step["name"], "xy": [200 + index, 200]}
        frames += [obs] * 2
        expected.append(tuple(obs["xy"]))
    frames += [herb_state("ready")] * 2
    monkeypatch.setattr(combat, "read_combat", lambda image, *a, **k: copy.deepcopy(image))
    monkeypatch.setattr(combat, "_navigation_observation", lambda image, step, ocr:
                        image if image.get("command") == step["name"] else None)
    route = Mock(return_value={"ok": True, "verified": True, "final_page": "main_menu"})
    clock, device = Clock(), Replay(frames)
    config = replace(CONFIG, stage_id=HERB_STAGE)
    report = combat.navigate_from_world(device, config, route_to=route, monotonic=clock, sleep=clock.sleep)
    assert report["ok"] and report["verified"] and device.taps == expected
    route.assert_called_once_with(device, "menu", clock=clock, sleep=clock.sleep)


def test_navigation_does_not_adopt_an_ongoing_battle(monkeypatch):
    monkeypatch.setattr(combat, "read_combat", lambda image, *a, **k: image)
    device, route = Replay([herb_state("battle")]), Mock()
    report = combat.navigate_from_world(device, replace(CONFIG, stage_id=HERB_STAGE), route_to=route)
    assert report["reason"] == "ongoing_combat_or_result" and not device.taps and not route.called


def test_stale_frame_cannot_authorize_claim_or_any_other_tap():
    clock = Clock()
    device = Mock()
    run = combat._Run(device, replace(CONFIG, stage_id=HERB_STAGE), None, Mock(), clock.sleep, clock, Mock())
    run.last_capture_at = 0
    clock.now = 11
    with pytest.raises(combat._Stop) as exc:
        run.tap(herb_state("victory"), "claim_reward")
    assert exc.value.reason == "stale_observation" and not device.mock_calls


@pytest.mark.parametrize("mode,resource,cost,charge_at", [
    ("daily_resource", "stamina", 20, "reward"),
    ("weekly_remnant", "weekly_ticket", 1, "entry"),
])
def test_same_engine_accepts_registry_resource_modes_without_stage_name_branches(
        replay, monkeypatch, mode, resource, cost, charge_at):
    # Synthetic mode registration tests the shared contract, not live support.
    profiles = combat._profiles()
    profile = copy.deepcopy(profiles[HERB_STAGE])
    key = "synthetic_" + mode
    profile.update(mode=mode, resource=resource, cost=cost, charge_at=charge_at)
    profile.pop("approach")
    profile["states"].pop("arena_approach")
    profiles[key] = profile
    frames = ([herb_state("ready")] * 2 + [herb_state("setup")] * 2
              + [herb_state("battle")] * 2 + [herb_state("battle", damage=20)]
              + herb_finish())
    frames = [copy.deepcopy(frame) for frame in frames]
    for frame in frames:
        frame["stage_id"] = key
        if "resource" in frame:
            old_current = frame["resource"]["current"]
            frame["resource"].update(kind=resource, cost=cost, total=1000,
                                      current=(old_current - 5) * cost)
            if frame["page"] == "victory" and charge_at == "entry":
                frame["resource"]["current"] -= cost
    config = combat.CombatConfig(key, max_runs=1, reserve=cost, resource_cap=cost)
    report, device, hold, check = replay(frames, config=config)
    assert report["completed"] and report["resource_spent_verified"] == cost, report
    assert not hold.called and not check.called and len(device.taps) == 6


def test_multiplier_mismatch_reports_missing_menu_not_unknown_battle(replay):
    frames = [herb_state("ready")] * 4 + herb_entry() + [herb_state("victory")] * 2
    report, device, _, _ = replay(frames, config=replace(CONFIG, stage_id=HERB_STAGE, multiplier=2))
    assert report["reason"] == "multiplier_selection_not_observed"
    assert report["victories"] == 1 and len(device.taps) == 2


def test_preselected_multiplier_uses_total_cost_and_checks_exact_spend(replay):
    frames = copy.deepcopy([herb_state("ready")] * 2 + herb_entry() + herb_finish())
    for frame in frames:
        if frame["page"] == "victory":
            frame["multiplier"] = 2
            frame["resource"]["cost"] = 2
    for frame in frames[-2:]:
        frame["resource"]["current"] = 6
    config = combat.CombatConfig(HERB_STAGE, max_runs=1, resource_cap=2, multiplier=2)
    report, device, _, _ = replay(frames, config=config)
    assert report["completed"] and report["resource_reserved"] == report["resource_spent_verified"] == 2
    assert device.taps.count((995, 535)) == 1


def test_navigation_real_control_labels_from_private_captures(real_ocr):
    routes = json.loads((combat.ASSETS / "navigation.json").read_text())["routes"]
    menu = capture("main_menu_01")
    hub = capture("catalog_back_1796061112657")
    assert combat._navigation_observation(menu, routes["crisis"][0], real_ocr) is not None
    assert combat._navigation_observation(hub, routes["crisis"][1], real_ocr) is not None
    for mode in ("daily_resource", "weekly_remnant"):
        assert combat._navigation_observation(hub, routes[mode][2], real_ocr) is not None
    selected = combat._profiles()[HERB_STAGE]["navigation"]["selectors"][-1]
    assert combat._navigation_observation(capture(HERBS), selected, real_ocr) is not None


def test_actual_silver_native_auto_full_receipt_replay(real_ocr, monkeypatch):
    captures = {
        "ready": "daily_resource_catalog_ready_1796066830060",
        "setup": "daily_silver_setup_1796066846449",
        "arena": "daily_silver_arena_1796066888018",
        "on": "daily_silver_auto_enabled_1796067137044",
        "victory": "daily_silver_retry_progress_1796067270112",
        "result": "daily_silver_settlement_1796067396258",
        "returned": "daily_silver_return_verified_1796067450336",
    }
    observed = {key: combat.read_combat(capture(name), "daily_silver_ii", ocr=real_ocr)
                for key, name in captures.items()}
    assert [observed[key]["page"] for key in captures] == [
        "ready", "setup", "arena_approach", "battle", "victory", "result", "ready"], observed
    assert observed["arena"]["auto_control"] == "off"
    assert observed["on"]["auto_status"] == "on" and observed["on"]["damage"] == 19030
    assert observed["victory"]["resource"]["current"] == 251
    assert observed["returned"]["resource"]["current"] == 222
    frames = [copy.deepcopy(observed[key]) for key in captures for _ in range(2)]
    # One more ready pair for the final post-exit resource readback.
    frames += [observed["returned"]] * 2
    monkeypatch.setattr(combat, "read_combat", lambda image, *a, **k: copy.deepcopy(image))
    config = combat.CombatConfig("daily_silver_ii", max_runs=1, resource_cap=30)
    clock, device, hold = Clock(), Replay(frames), Mock()
    report = combat.run_combat(device, config, hold_joystick=hold, sleep=clock.sleep, monotonic=clock)
    assert report["completed"] and report["resource_spent_verified"] == 30, report
    assert device.taps == [(1142, 570), (1065, 671), (1233, 44), (995, 535), (800, 668)]
    hold.assert_not_called()
    assert report["evidence"]["resource_receipts"][-1]["regenerated"] == 1


def test_companion_damage_cannot_establish_native_auto(replay):
    frames = [state("ready")] * 4 + entry() + victory()
    for frame in frames:
        if frame["page"] == "battle":
            frame.update(auto_status="unknown", auto_control="off")
    report, device, _, _ = replay(frames)
    assert report["reason"] == "victory_without_native_auto" and len(device.taps) == 2


def test_native_auto_entry_toggles_once_and_never_uses_joystick(replay):
    combat._profiles()[HERB_STAGE]["entry_mode"] = "native_auto"
    arena = herb_state("arena_approach")
    arena["auto_control"] = "off"
    frames = [herb_state("ready")] * 4 + [herb_state("setup")] * 2 + [arena] * 2
    frames += [herb_state("battle")] * 2 + herb_finish()
    report, device, hold, _ = replay(frames, config=replace(CONFIG, stage_id=HERB_STAGE),
                                    rows=[progress(0, 1), progress(1, 1)])
    assert report["completed"], report
    assert device.taps.count((1233, 44)) == 1
    assert (1180, 44) not in device.taps and not hold.called


def test_native_auto_does_not_toggle_persisted_on_setting(replay):
    combat._profiles()[HERB_STAGE]["entry_mode"] = "native_auto"
    frames = [herb_state("ready")] * 4 + [herb_state("setup")] * 2
    frames += [herb_state("battle")] * 4 + herb_finish()
    report, device, hold, _ = replay(frames, config=replace(CONFIG, stage_id=HERB_STAGE),
                                    rows=[progress(0, 1), progress(1, 1)])
    assert report["completed"] and (1233, 44) not in device.taps and not hold.called


def test_secondary_limit_never_reuses_an_older_page_counter():
    config = combat.CombatConfig(HERB_STAGE, max_runs=1, resource_cap=1)
    clock = Clock()
    run = combat._Run(Mock(), config, None, Mock(), clock.sleep, clock, Mock())
    run.profile = {**run.profile, "limits": {"weekly_claims": {"total": 3, "cost": 1}}}
    ready = herb_state("ready")
    ready["limits"] = {"weekly_claims": {"remaining": 3, "total": 3, "cost": 1, "verified": True}}
    run.check_limits(ready)
    with pytest.raises(combat._Stop) as exc:
        run.check_limits(herb_state("setup"))
    assert exc.value.reason == "limit_unverified:weekly_claims"
    ready["limits"]["weekly_claims"]["remaining"] = 0
    with pytest.raises(combat._Stop) as exc:
        run.check_limits(ready)
    assert exc.value.reason == "limit_exhausted:weekly_claims" and exc.value.pending


def scoped_limit_frames():
    frames = ([herb_state("ready")] * 2 + [herb_state("setup")] * 2
              + [herb_state("battle")] * 4 + herb_finish())
    frames = copy.deepcopy(frames)
    for frame in frames:
        if frame["page"] in {"ready", "victory"}:
            remaining = 2 if frame.get("resource", {}).get("current") == 7 else 3
            frame["limits"] = {"weekly_claims": {
                "remaining": remaining, "total": 3, "cost": 1, "verified": True}}
    return frames


def scoped_limit_profile():
    profile = combat._profiles()[HERB_STAGE]
    profile.update(entry_mode="native_auto", setup_limits_from_ready=True,
                   limits={"weekly_claims": {"total": 3, "cost": 1}})
    return combat.CombatConfig(HERB_STAGE, max_runs=1, resource_cap=1, transition_timeout=4)


def test_direct_setup_limit_scope_and_fresh_claim_readback(replay):
    config = scoped_limit_profile()
    report, device, _, _ = replay(scoped_limit_frames(), config=config)
    assert report["completed"], report
    scope = report["evidence"]["entry_limit_scope"]
    assert scope == {"ready_index": 1, "setup_index": 3, "solo_action_index": 0}
    assert "limits" not in report["evidence"]["states"][3]
    assert report["resource_spent_verified"] == 1
    assert (995, 535) in device.taps


@pytest.mark.parametrize("entry", ["setup", "ready_without_opt_in"])
def test_setup_limit_scope_cannot_be_invented_at_entry(replay, entry):
    config = scoped_limit_profile()
    frames = scoped_limit_frames()
    if entry == "setup":
        frames = frames[2:]
    else:
        combat._profiles()[HERB_STAGE].pop("setup_limits_from_ready")
    report, device, _, _ = replay(frames, config=config)
    assert report["reason"] == "limit_unverified:weekly_claims"
    assert (1065, 671) not in device.taps and (995, 535) not in device.taps


@pytest.mark.parametrize("remaining", [None, 2, 0])
def test_chest_requires_fresh_unchanged_weekly_counter(replay, remaining):
    config = scoped_limit_profile()
    frames = scoped_limit_frames()
    for frame in frames:
        if frame["page"] == "victory":
            frame["limits"]["weekly_claims"].update(remaining=remaining, verified=remaining is not None)
    report, device, _, _ = replay(frames, config=config)
    assert report["reason"] in {"limit_unverified:weekly_claims", "reward_limit_changed:weekly_claims",
                                "limit_exhausted:weekly_claims"}
    assert (995, 535) not in device.taps


def test_failed_weekly_readback_does_not_certify_spend(replay):
    config = scoped_limit_profile()
    frames = scoped_limit_frames()
    for frame in frames[-2:]:
        frame["limits"]["weekly_claims"]["remaining"] = 3
    report, _, _, _ = replay(frames, config=config)
    assert report["reason"] == "limit_spend_unverified:weekly_claims"
    assert report["resource_spent_verified"] == 0
    assert not report["evidence"].get("resource_receipts")


def test_fixed_multiplier_rejects_configuration_before_device_input(replay):
    config = scoped_limit_profile()
    combat._profiles()[HERB_STAGE]["states"]["victory"]["fixed_multiplier"] = 1
    report, device, _, _ = replay(scoped_limit_frames(), config=replace(config, multiplier=2))
    assert report["reason"] == "unsupported_multiplier"
    assert device.reads == 0 and not device.taps


def test_scoped_secondary_limit_survives_strict_resume_validation(replay):
    config = scoped_limit_profile()
    report, _, _, _ = replay(scoped_limit_frames(), config=config)
    states, actions = report["evidence"]["states"], report["evidence"]["actions"]
    claim = next(i for i, action in enumerate(actions) if action["name"] == "claim_reward")
    end = actions[claim]["source_state_index"]
    report.update(ok=False, completed=False, verified=False, reason="unconfirmed_page",
                  final_page="victory", resource_spent_verified=0)
    report["evidence"]["states"] = states[:end + 1]
    report["evidence"]["actions"] = actions[:claim]
    report["evidence"].pop("resource_receipts", None)
    clock = Clock()
    run = combat._Run(Mock(), config, None, Mock(), clock.sleep, clock, None)
    combat._validate_resume(run, report)
    assert run.entry_limits["weekly_claims"]["remaining"] == 3
    report["evidence"]["entry_limit_scope"]["ready_index"] = 0
    with pytest.raises(combat._Stop, match="resume_limit_scope_invalid"):
        combat._validate_resume(run, report)


def test_weekly_fragment_is_visible_but_never_enables_unobserved_native_auto():
    registry = combat.stage_registry()
    key = "weekly_remnant_darkflame_ii"
    if key not in registry:
        pytest.skip("independently owned weekly fragment unavailable")
    assert registry[key]["config_group"] == "NativeAutoWeeklyRemnantDarkflameII"
    assert not registry[key]["supported"]
    assert registry[key]["unavailable_reason"] == "native_auto_not_observed"
    spec, image = combat._templates()["weekly/remnant_title"]
    assert image.shape[:2] == (spec["box"][3] - spec["box"][1], spec["box"][2] - spec["box"][0])


def test_silver_live_navigation_regression_reads_225_stamina(real_ocr):
    out = combat.read_combat(capture("silver_script_live_1796068802915"), "daily_silver_ii", ocr=real_ocr)
    assert out["page"] == "ready" and out["resource"]["verified"], out
    assert out["resource"]["current"] == 225 and out["resource"]["cost"] == 30


@pytest.mark.parametrize("name", ["daily_resource_catalog_ready_1796066830060",
                                  "daily_silver_setup_1796066846449",
                                  "daily_silver_return_verified_1796067450336",
                                  "silver_script_live_1796068802915"])
def test_stamina_drop_animation_preserves_color_area_and_shape(name):
    frame = capture(name)
    assert combat._matches(frame, "daily_stamina")
    for color in ((0, 0, 0), (255, 255, 255), (0, 0, 255), (235, 190, 30)):
        damaged = frame.copy()
        damaged[23:52, 1015:1037] = color
        assert not combat._matches(damaged, "daily_stamina")


def test_unknown_catalog_reports_the_failed_anchor(real_ocr):
    frame = capture("silver_script_live_1796068802915").copy()
    frame[23:52, 1015:1037] = 0
    out = combat.read_combat(frame, "daily_silver_ii", ocr=real_ocr)
    assert out["page"] == "unknown"
    ready = next(item for item in out["evidence"]["candidates"] if item["page"] == "ready")
    assert ready["missing_anchors"] == ["daily_stamina"]


@pytest.mark.parametrize("name,stage", [(READY, "crisis_herbs_ii"), (SETUP, "crisis_herbs_ii"),
                                       (HERBS, STAGE), (HERBS_SETUP, STAGE),
                                       ("crisis_tier2_1796058529464", "crisis_herbs_ii")])
def test_wrong_selected_stage_or_difficulty_cannot_be_accepted(name, stage):
    assert combat.read_combat(capture(name), stage, ocr=lambda *a, **kw: [])["page"] == "unknown"


def test_blue_ticket_crop_does_not_read_other_eight_of_ten():
    image = capture(READY)
    spec = combat._profiles()[STAGE]["states"]["ready"]
    def ocr(rgb, *, region, **kwargs):
        values = {tuple(item["box"]): item["text"] for item in spec["lines"].values()}
        values.update({tuple(spec["resource"]["box"]): "8/10",
                       tuple(spec["resource"]["cost_box"]): "1"})
        text = values.get(tuple(region))
        return [{"text": text, "confidence": 0.99, "box": list(region)}] if text else []
    out = combat.read_combat(image, STAGE, ocr=ocr)
    assert out["page"] == "ready" and not out["resource"]["verified"]


def test_silver_setup_animated_cost_icon(real_ocr):
    frame = capture("silver_autonomous_progress_1796070523776").copy()
    out = combat.read_combat(frame, "daily_silver_ii", ocr=real_ocr)
    assert out["page"] == "setup" and out["resource"]["verified"]
    assert out["resource"]["current"] == 230 and out["resource"]["cost"] == 30
    spec = combat._templates()["silver_setup_cost_icon"][0]
    x0, y0, x1, y1 = spec["box"]
    frame[y0:y1, x0:x1] = 220
    assert combat.read_combat(frame, "daily_silver_ii", ocr=real_ocr)["page"] == "unknown"


def test_silver_balance_digit_width_shifts_currency_icon(real_ocr):
    out = combat.read_combat(capture("silver_setup_shimmer_variant_1796070802923"),
                             "daily_silver_ii", ocr=real_ocr)
    assert out["page"] == "setup" and out["resource"]["verified"]
    assert out["resource"]["current"] == 231


def test_silver_receipt_with_gold_background_keeps_exact_difficulty(real_ocr):
    frame = capture("silver_first_script_settlement_1796071199459")
    assert combat.read_combat(frame, "daily_silver_ii", ocr=real_ocr)["page"] == "result"
    def wrong_difficulty(rgb, **kwargs):
        if kwargs["region"] == (1071, 65, 1118, 92):
            return [{"text": "\u96be\u5ea6III", "confidence": 0.99, "box": list(kwargs["region"])}]
        return real_ocr(rgb, **kwargs)
    assert combat.read_combat(frame, "daily_silver_ii", ocr=wrong_difficulty)["page"] == "unknown"


def test_silver_chest_currency_on_dark_scene(real_ocr):
    frame = capture("native_queue_stall_1796089679653").copy()
    observed = combat.read_combat(frame, "daily_silver_ii", ocr=real_ocr)
    assert observed["page"] == "victory" and observed["resource"]["verified"]
    assert observed["resource"]["current"] == 133
    frame[30:63, 1104:1145] = 30
    assert combat.read_combat(frame, "daily_silver_ii", ocr=real_ocr)["page"] == "unknown"


def resume_state(page, balance=133, *, auto="on"):
    out = state(page)
    out["stage_id"] = "daily_silver_ii"
    if page in {"ready", "setup", "victory"}:
        out["resource"] = {"kind": "stamina", "current": balance, "total": 300,
                           "cost": 30, "verified": True}
    if page == "victory":
        out["multiplier"] = 1
    if page == "battle":
        out.update(auto_status=auto, auto_control=auto)
    return out


def pending_attempt():
    return {"task": "combat", "stage_id": "daily_silver_ii", "ok": False,
            "completed": False, "verified": False, "reason": "native_auto_stalled",
            "attempts": 1, "victories": 0, "resource_reserved": 30, "resource_spent_verified": 0,
            "before": None, "after": None, "final_page": "unknown",
            "evidence": {"states": [resume_state("setup"), resume_state("battle"),
                                      resume_state("battle"), resume_state("unknown")],
                         "actions": [{"name": "start", "xy": [1065, 671],
                                      "outcome": "arena_verified", "source_state_index": 0}],
                         "progress": [], "automatic_mode": {"status": "on",
                             "confirmed_frames": 2, "consecutive_frames": 2, "source_state_index": 2}}}


@pytest.fixture
def resume_replay(monkeypatch):
    monkeypatch.setattr(combat, "read_combat", lambda image, *a, **k: copy.deepcopy(image))
    navigation = Mock(side_effect=AssertionError("resume must not navigate"))
    monkeypatch.setattr(combat, "navigate_from_world", navigation)
    monkeypatch.setattr(combat._Run, "enter", Mock(side_effect=AssertionError("resume must not enter")))
    monkeypatch.setattr(combat._Run, "enable_auto", Mock(side_effect=AssertionError("resume must not toggle")))

    def run(frames, previous=None, **options):
        config = combat.CombatConfig("daily_silver_ii", max_runs=1, resource_cap=30,
                                    transition_timeout=4, fight_timeout=30, navigate=True, **options)
        clock, device = Clock(), Replay(frames)
        previous = pending_attempt() if previous is None else previous
        original = copy.deepcopy(previous)
        report = combat.resume_combat(device, config, previous, sleep=clock.sleep, monotonic=clock)
        assert previous == original
        json.dumps(report, allow_nan=False)
        navigation.assert_not_called()
        return report, device
    return run


def resumed_finish(before=140, after=110):
    return ([resume_state("victory", before)] * 2 + [resume_state("result")] * 2
            + [resume_state("ready", after)] * 4)


def test_resume_claims_current_balance_preserves_reservation_and_history(resume_replay):
    prior = pending_attempt()
    report, device = resume_replay(resumed_finish(), prior)
    assert report["completed"] and report["reason"] == "resumed_attempt_verified"
    assert (report["attempts"], report["resource_reserved"], report["victories"],
            report["resource_spent_verified"]) == (1, 30, 1, 30)
    assert report["evidence"]["states"][:4] == prior["evidence"]["states"]
    assert report["evidence"]["actions"][:1] == prior["evidence"]["actions"]
    assert report["evidence"]["automatic_mode"] == prior["evidence"]["automatic_mode"]
    assert report["evidence"]["resource_receipts"][-1]["before_claim"] == 140
    assert device.taps == [(995, 535), (800, 668)]


def test_resume_allows_fresh_on_battle_continuation_without_reentry(resume_replay):
    report, device = resume_replay([resume_state("battle")] * 2 + resumed_finish())
    assert report["completed"] and report["victories"] == 1
    assert device.taps == [(995, 535), (800, 668)]


@pytest.mark.parametrize("auto", ["off", "idle", "unknown", None])
def test_resume_battle_requires_fresh_on_label(resume_replay, auto):
    report, device = resume_replay([resume_state("battle", auto=auto)] * 2)
    assert report["reason"] == "resume_native_auto_not_on" and not device.taps
    assert report["attempts"] == 1 and report["resource_reserved"] == 30


@pytest.mark.parametrize("page", ["ready", "setup", "world", "defeat", "revive", "purchase",
                                  "resource_empty", "auto_collect", "result", "mvp"])
def test_resume_wrong_or_terminal_page_never_gets_input(resume_replay, page):
    report, device = resume_replay([resume_state(page)] * 2)
    assert not report["completed"] and not device.taps
    assert report["attempts"] == 1 and report["resource_reserved"] == 30


@pytest.mark.parametrize("mutation", [
    lambda r: r.update(stage_id=HERB_STAGE),
    lambda r: r.update(attempts=3, resource_reserved=90),
    lambda r: r.update(resource_reserved=60),
    lambda r: r.update(resource_spent_verified=30),
    lambda r: r.update(completed=True),
    lambda r: r.update(uncertain={"action": "claim"}),
    lambda r: r.update(serial="another_device"),
    lambda r: r["evidence"].update(automatic_mode={"status": "on", "source_state_index": 2}),
    lambda r: r["evidence"].pop("automatic_mode"),
    lambda r: r["evidence"]["states"][1].update(auto_status="off"),
    lambda r: r["evidence"]["actions"][0].update(outcome="unconfirmed"),
    lambda r: r["evidence"]["actions"][0].update(source_state_index=True),
    lambda r: r["evidence"]["actions"][0].update(xy=[800, 577]),
    lambda r: r["evidence"]["states"][0]["resource"].update(cost=40),
    lambda r: r["evidence"]["states"][0]["resource"].update(kind="gold"),
    lambda r: r["evidence"]["actions"].append({"name": "claim_reward", "outcome": "unconfirmed"}),
    lambda r: r["evidence"]["actions"].append({"name": "exit_result", "outcome": "exit_verified"}),
    lambda r: r["evidence"]["states"].append(resume_state("defeat")),
    lambda r: r["evidence"]["states"].append(resume_state("ready")),
    lambda r: r["evidence"].update(resource_receipts=[{"cost": 30}]),
])
def test_resume_invalid_history_denied_before_any_device_access(resume_replay, mutation):
    previous = pending_attempt()
    mutation(previous)
    report, device = resume_replay([], previous)
    assert report.get("resume_rejection") and not report["completed"]
    assert not device.taps and device.reads == 0
    assert report["attempts"] == previous["attempts"]
    assert report["resource_reserved"] == previous["resource_reserved"]


def test_resume_requires_two_fresh_victory_frames(resume_replay):
    frames = [resume_state("victory"), resume_state("unknown")]
    report, device = resume_replay(frames)
    assert report["reason"] == "unconfirmed_page" and not device.taps


def test_resume_rechecks_current_reserve_and_multiplier(resume_replay):
    report, device = resume_replay([resume_state("victory", 35)] * 2, reserve=10)
    assert report["reason"] == "reward_resource_unverified" and not device.taps
    chest = resume_state("victory")
    chest["multiplier"] = 2
    report, device = resume_replay([chest] * 2)
    assert report["reason"] == "resume_reward_resource_unverified" and not device.taps


def test_resume_claim_ack_failure_is_not_replayed(resume_replay, monkeypatch):
    tap = Mock(side_effect=TimeoutError("private"))
    monkeypatch.setattr(Replay, "tap", tap)
    report, _ = resume_replay([resume_state("victory")] * 2)
    assert report["reason"] == "claim_reward_error" and report["resource_reserved"] == 30
    tap.assert_called_once_with(995, 535)
    assert report["evidence"]["actions"][-1]["outcome"] == "unconfirmed"
    denied, device = resume_replay([], report)
    assert denied["resume_rejection"] and device.reads == 0


def test_resume_missing_spend_readback_is_not_success(resume_replay):
    report, device = resume_replay(resumed_finish(after=140))
    assert report["reason"] == "resource_spend_unverified" and not report["completed"]
    assert report["victories"] == 1 and report["resource_spent_verified"] == 0
    assert device.taps == [(995, 535), (800, 668)]


def test_resume_live_receipt_and_dark_chest_offline(real_ocr, monkeypatch):
    path = ROOT / "runs/20261201T014639-586854Z-v0bv110e.json"
    if not path.exists():
        pytest.skip("private attempt receipt unavailable")
    saved = json.loads(path.read_text())
    prior = saved["failure"]["results"][7]["evidence"]["state"]["receipts"][2]
    chest = combat.read_combat(capture("native_queue_stall_1796089679653"), "daily_silver_ii", ocr=real_ocr)
    result = combat.read_combat(capture("daily_silver_settlement_1796067396258"), "daily_silver_ii", ocr=real_ocr)
    assert chest["page"] == "victory" and chest["resource"]["current"] == 133
    assert result["page"] == "result"
    # Post-exit balance is synthetic: this test must not claim a live recovery.
    frames = [chest] * 2 + [result] * 2 + [resume_state("ready", 103)] * 4
    monkeypatch.setattr(combat, "read_combat", lambda image, *a, **k: copy.deepcopy(image))
    clock, device = Clock(), Replay(frames)
    config = combat.CombatConfig("daily_silver_ii", difficulty=2, max_runs=1, resource_cap=30, navigate=True)
    report = combat.resume_combat(device, config, prior, sleep=clock.sleep, monotonic=clock)
    assert report["completed"] and report["attempts"] == report["victories"] == 1, report
    assert report["resource_reserved"] == report["resource_spent_verified"] == 30
    assert device.taps == [(995, 535), (800, 668)]


def claimed_attempt(*, exit_outcome="unconfirmed"):
    report = pending_attempt()
    report.update(reason="unconfirmed_page", victories=1)
    report["evidence"]["states"].extend([
        resume_state("victory", 107), resume_state("victory", 107),
        resume_state("result"), resume_state("result"), resume_state("unknown"),
    ])
    report["evidence"]["actions"].extend([
        {"name": "claim_reward", "xy": [995, 535], "outcome": "reward_receipt_verified", "source_state_index": 5},
        {"name": "exit_result", "xy": [800, 668], "outcome": exit_outcome, "source_state_index": 7},
    ])
    return report


@pytest.fixture
def readback_only(monkeypatch):
    forbidden = Mock(side_effect=AssertionError("readback must never issue an input"))
    for name in ("tap", "enter", "settle", "ready", "enable_auto", "approach"):
        monkeypatch.setattr(combat._Run, name, forbidden)
    monkeypatch.setattr(combat, "navigate_from_world", forbidden)
    monkeypatch.setattr(Replay, "tap", forbidden)
    monkeypatch.setattr(combat, "read_combat", lambda image, *a, **k: copy.deepcopy(image))

    def run(frames, previous=None, **options):
        config = combat.CombatConfig("daily_silver_ii", max_runs=1, resource_cap=30,
                                    transition_timeout=4, navigate=True, **options)
        clock, device = Clock(), Replay(frames)
        previous = claimed_attempt() if previous is None else previous
        original = copy.deepcopy(previous)
        report = combat.reconcile_combat_spend(device, config, previous, sleep=clock.sleep, monotonic=clock)
        assert previous == original
        forbidden.assert_not_called()
        json.dumps(report, allow_nan=False)
        return report, device
    return run


@pytest.mark.parametrize("balance", [77, 78, 79])
@pytest.mark.parametrize("page", ["ready", "setup"])
@pytest.mark.parametrize("outcome", ["unconfirmed", "sent", "exit_verified"])
def test_reconcile_readonly_accepts_literal_107_minus_30_bound(readback_only, balance, page, outcome):
    previous = claimed_attempt(exit_outcome=outcome)
    report, device = readback_only([resume_state(page, balance)] * 2, previous)
    assert report["completed"] and report["reason"] == "reconciled_spend_verified"
    assert (report["attempts"], report["resource_reserved"], report["victories"],
            report["resource_spent_verified"]) == (1, 30, 1, 30)
    assert device.reads == 2 and not device.taps
    assert len(report["evidence"]["actions"]) == len(previous["evidence"]["actions"])
    assert report["evidence"]["actions"][:-1] == previous["evidence"]["actions"][:-1]
    assert report["evidence"]["actions"][-1]["outcome"] == "exit_verified"
    assert report["evidence"]["states"][:9] == previous["evidence"]["states"]
    receipt = report["evidence"]["resource_receipts"][-1]
    assert receipt == {"before_claim": 107, "after": balance, "cost": 30,
                       "regenerated": balance - 77, "allowance": 2}
    audit = report["evidence"]["spend_reconciliation"]
    assert audit["read_only"] and audit["previous_exit_outcome"] == outcome
    assert audit["first_fresh_state_index"] == 9 and audit["verified_state_index"] == 10


@pytest.mark.parametrize("balance", [0, 76, 80, 107, 108])
def test_reconcile_rejects_under_or_over_bound_without_refunding(readback_only, balance):
    previous = claimed_attempt()
    report, _ = readback_only([resume_state("ready", balance)] * 2, previous)
    assert report["reason"] == "reconcile_resource_out_of_bounds"
    assert not report["completed"] and report["resource_spent_verified"] == 0
    assert report["attempts"] == 1 and report["resource_reserved"] == 30
    assert report["evidence"]["actions"] == previous["evidence"]["actions"]


@pytest.mark.parametrize("mutation", [
    lambda r: r.update(uncertain={"action": "claim"}),
    lambda r: r.update(completed=True),
    lambda r: r.update(resource_spent_verified=30),
    lambda r: r.update(resource_reserved=60),
    lambda r: r.update(attempts=2),
    lambda r: r.update(victories=0),
    lambda r: r.update(serial="wrong_serial"),
    lambda r: r.update(stage_id=HERB_STAGE),
    lambda r: r["evidence"].pop("automatic_mode"),
    lambda r: r["evidence"]["actions"][0].update(outcome="unconfirmed"),
    lambda r: r["evidence"]["actions"][1].update(outcome="unconfirmed"),
    lambda r: r["evidence"]["actions"][1].update(xy=[750, 535]),
    lambda r: r["evidence"]["actions"][1].update(source_state_index=True),
    lambda r: r["evidence"]["actions"][-1].update(source_state_index=5),
    lambda r: r["evidence"]["actions"][-1].update(outcome="exit_error"),
    lambda r: r["evidence"]["actions"][-1].update(xy=[1087, 668]),
    lambda r: r["evidence"]["actions"].pop(),
    lambda r: r["evidence"]["actions"].append(copy.deepcopy(r["evidence"]["actions"][1])),
    lambda r: r["evidence"]["states"][5]["resource"].update(current=108),
    lambda r: r["evidence"]["states"][5]["resource"].update(cost=40),
    lambda r: r["evidence"]["states"][5]["resource"].update(kind="gold"),
    lambda r: r["evidence"]["states"][5].update(multiplier=2),
    lambda r: r["evidence"]["states"][6].update(verified=False),
    lambda r: r["evidence"]["states"][7].update(verified=False),
    lambda r: r["evidence"]["states"].append(resume_state("battle")),
    lambda r: r["evidence"]["states"].append(resume_state("purchase")),
])
def test_reconcile_denies_invalid_or_duplicate_receipt_before_reads(readback_only, mutation):
    previous = claimed_attempt()
    mutation(previous)
    report, device = readback_only([], previous)
    assert report.get("reconcile_rejection") and not report["completed"]
    assert device.reads == 0 and not device.taps
    for key in ("attempts", "resource_reserved", "victories", "resource_spent_verified"):
        assert report[key] == previous[key]


@pytest.mark.parametrize("page", ["victory", "result", "battle", "world", "defeat", "revive", "purchase"])
def test_reconcile_wrong_fresh_page_never_claims_or_recovers(readback_only, page):
    report, device = readback_only([resume_state(page, 77)] * 2)
    assert not report["completed"] and report["resource_spent_verified"] == 0
    assert not device.taps


def test_reconcile_requires_two_matching_fresh_balances(readback_only):
    frames = [resume_state("ready", 77), resume_state("ready", 78), resume_state("unknown")]
    report, _ = readback_only(frames)
    assert report["reason"] == "unconfirmed_page" and not report["completed"]


def test_reconcile_rejects_a_different_fresh_stage(readback_only):
    wrong = resume_state("ready", 77)
    wrong["stage_id"] = HERB_STAGE
    report, _ = readback_only([wrong] * 2)
    assert report["reason"] == "reconcile_fresh_stage_mismatch"


def test_reconcile_screenshot_failure_preserves_counters_and_sends_nothing(readback_only):
    report, _ = readback_only([TimeoutError("private_transport")])
    assert report["reason"] == "screenshot_error" and report["error_type"] == "TimeoutError"
    assert report["attempts"] == 1 and report["resource_reserved"] == 30
    assert report["resource_spent_verified"] == 0 and "private_transport" not in json.dumps(report)


def test_reconciled_attempt_cannot_be_spent_twice(readback_only):
    report, _ = readback_only([resume_state("ready", 77)] * 2)
    denied, device = readback_only([], report)
    assert denied["reconcile_rejection"] and device.reads == 0
    assert denied["resource_spent_verified"] == 30 and denied["resource_reserved"] == 30


def test_unclaimed_resume_still_rejects_a_claimed_attempt(resume_replay):
    report, device = resume_replay([], claimed_attempt())
    assert report["resume_rejection"] == "resume_terminal_history"
    assert device.reads == 0 and not device.taps


def test_reconcile_literal_fourth_live_report_and_77_capture(real_ocr, monkeypatch):
    path = ROOT / "runs/20261201T020942-055441Z-qntrg7pz.json"
    if not path.exists():
        pytest.skip("private fourth-attempt receipt unavailable")
    saved = json.loads(path.read_text())
    prior = saved["failure"]["results"][7]["evidence"]["state"]["receipts"][3]
    original = copy.deepcopy(prior)
    assert prior["evidence"]["actions"][-2]["source_state_index"] == 27
    assert prior["evidence"]["actions"][-1]["source_state_index"] == 36
    assert prior["evidence"]["states"][27]["resource"]["current"] == 107
    frame = capture("fourth_fight_live_1796091006557")
    forbidden = Mock(side_effect=AssertionError("readback may not send device inputs"))
    for name in ("tap", "enter", "settle", "ready", "enable_auto", "approach"):
        monkeypatch.setattr(combat._Run, name, forbidden)
    monkeypatch.setattr(combat, "navigate_from_world", forbidden)
    clock, device = Clock(), Replay([frame] * 2)
    device.tap = forbidden
    config = combat.CombatConfig("daily_silver_ii", difficulty=2, max_runs=1, resource_cap=30, navigate=True)
    report = combat.reconcile_combat_spend(device, config, prior, ocr=real_ocr,
                                          sleep=clock.sleep, monotonic=clock)
    assert report["completed"] and report["reason"] == "reconciled_spend_verified", report
    assert report["evidence"]["resource_receipts"][-1]["after"] == 77
    assert (report["attempts"], report["victories"], report["resource_reserved"],
            report["resource_spent_verified"]) == (1, 1, 30, 30)
    assert len(report["evidence"]["actions"]) == len(prior["evidence"]["actions"])
    assert prior == original and device.reads == 2
    forbidden.assert_not_called()
