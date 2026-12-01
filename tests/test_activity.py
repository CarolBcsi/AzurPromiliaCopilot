"""Offline activity recognition and state-machine replay; never contacts ADB."""

import copy
import hashlib
import json
import os
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest
from alasio.base.exception import RequestHumanTakeover
from PIL import Image

from module import activity

ROOT = Path(__file__).resolve().parents[1]
STORE = Path(os.environ.get("APC_CAPTURE_STORE", ROOT.parent / "state/script-assets"))
DAILY = "active_ready_1796056306402"
TAIL = "daily_tail_1796056603833"
WEEKLY = "weekly_active_1796056420183"
MIDDLE = "weekly_middle_1796056494064"
END = "weekly_end_1796056520447"
PREVIEW = "weekly_chest_40_1796056444938"
CURRENT = "activity_verify_current_1796064750879"


def capture(name):
    path = STORE / "captures" / (name + ".json")
    if not path.exists():
        pytest.skip("private immutable capture unavailable")
    meta = json.loads(path.read_text())
    path = STORE / meta["original"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == meta["sha256"]
    with Image.open(path) as im:
        return np.asarray(im.convert("RGB"))


def token(text, box, confidence=0.99):
    return {"text": text, "box": list(box), "confidence": confidence}


def row(key, *, status="claimed", current=1, total=1, points=20):
    return {"title": key, "key": key, "current": current, "total": total,
            "status": status, "points": points, "remaining": max(0, total-current),
            "verified": True, "claim_xy": [1180, 184], "evidence": {}}


def snapshot(kind="daily", *, current=100, top=False, bottom=False, rows=None, expected=1):
    return {"page": kind, "rows": rows if rows is not None else [row("login")],
            "partial_rows": [], "issues": [], "preview": None,
            "points": {"current": current, "total": 100, "verified": True, "evidence": []},
            "scroll": {"known": True, "top": top, "bottom": bottom,
                       "thumb": [133 if top else 370, 541 if bottom else 304], "expected_rows": expected},
            "rewards": [{"threshold": n, "state": "claimed" if n <= current else "locked",
                         "verified": True, "xy": [activity.BOXES[n//20-1], 640]}
                        for n in (20, 40, 60, 80, 100)]}


class Replay:
    serial = "offline"

    def __init__(self, frames):
        frames = list(frames)
        self.frames = iter(frames)
        self.last = frames[-1]
        self.taps = []
        self.scrolls = []

    def screenshot(self):
        frame = next(self.frames, self.last)
        if isinstance(frame, Exception):
            raise frame
        return frame

    def tap(self, x, y):
        self.taps.append((x, y))

    def scroll_list(self, direction):
        self.scrolls.append(direction)


@pytest.fixture
def replay(monkeypatch):
    def classify(frame):
        return {"page": frame["page"] if isinstance(frame, dict) else frame, "reason": "matched"}
    monkeypatch.setattr(activity, "classify_activity", classify)
    monkeypatch.setattr(activity, "read_activity", lambda frame, **kw: copy.deepcopy(frame))

    def run(frames, **kwargs):
        device = Replay(frames)
        result = activity.run_activity(device, sleep=lambda _: None, **kwargs)
        json.dumps(result, allow_nan=False)
        return result, device
    return run


def test_complete_daily_keeps_incomplete_tasks(replay):
    pending = row("defeat30", status="in_progress", current=26, total=30)
    top = snapshot(top=True, rows=[row("a"), pending, row("b")], expected=4)
    end = snapshot(bottom=True, rows=[row("b"), row("c")])
    report, device = replay([top]*4 + [end]*2 + ["world"]*2)
    assert report["ok"] and report["done"] and report["read_ok"]
    assert report["coverage"] == {"top": True, "bottom": True, "complete": True}
    assert len(report["tasks"]) == 4
    assert report["pending"][0]["remaining"] == 4
    assert device.scrolls == ["down"]
    assert device.taps == [activity.CLOSE]


def test_weekly_read_is_not_completion(replay):
    top = snapshot("weekly", current=40, top=True, expected=3, rows=[row("login5", current=1, total=5, status="in_progress"), row("b")])
    end = snapshot("weekly", current=40, bottom=True, rows=[row("b"), row("duel3", current=0, total=3, status="in_progress")])
    report, device = replay([top]*4 + [end]*2 + ["world"]*2, kind="weekly")
    assert report["read_ok"] and not report["ok"] and not report["done"]
    assert report["reason"] == "pending_requirements"
    assert {"type": "earn_activity_points", "remaining": 60} in report["requirements"]
    assert [p["remaining"] for p in report["pending"]] == [4, 3]
    assert device.taps == [activity.CLOSE]


def test_world_navigation_and_tab_selection(replay):
    daily = snapshot(top=True, bottom=True)
    weekly = snapshot("weekly", current=40, top=True, bottom=True)
    report, device = replay(["world"]*2 + [daily]*2 + [weekly]*4 + ["world"]*2, kind="weekly")
    assert report["read_ok"] and not report["done"]
    assert device.taps == [activity.GIFT, activity.TABS["weekly"], activity.CLOSE]


def test_unknown_page_never_taps(replay):
    report, device = replay(["unknown"]*6)
    assert not report["ok"] and report["reason"] == "unconfirmed_page"
    assert not device.taps and not device.scrolls


@pytest.mark.parametrize("page", ["settings", "title", "main_menu", "map"])
def test_other_pages_belong_to_lifecycle(replay, page):
    report, device = replay([page])
    assert report["reason"] == "unexpected_page"
    assert not device.taps


def test_stuck_list_is_not_bottom(replay):
    top = snapshot(top=True)
    report, device = replay([top]*6)
    assert not report["ok"] and not report["coverage"]["bottom"]
    assert report["reason"] == "scroll_stalled_before_bottom"
    assert device.scrolls == ["down"]


def test_native_swipe_is_short_and_inside_list(replay, monkeypatch):
    monkeypatch.setattr(Replay, "scroll_list", None)
    swipe = Mock()
    monkeypatch.setattr(Replay, "swipe", swipe, raising=False)
    top = snapshot(top=True)
    end = snapshot(bottom=True)
    report, _ = replay([top]*4 + [end]*2 + ["world"]*2)
    assert report["ok"]
    swipe.assert_called_once_with(900, 440, 900, 340, 1100)


def test_scrolling_to_top_and_overlap_gap(replay):
    mid = snapshot(rows=[row("b")])
    top = snapshot(top=True, rows=[row("a")])
    end = snapshot(bottom=True, rows=[row("c")])
    report, device = replay([mid]*4 + [top]*2 + [end]*2)
    assert report["reason"] == "scroll_coverage_gap" and not report["ok"]
    assert device.scrolls == ["up", "down", "up"]


def viewport(keys, y, **kwargs):
    ob = snapshot(rows=[row(key) for key in keys], **kwargs)
    ob["scroll"]["thumb"] = [y, y + 140]
    return ob


def test_backfill_restores_overlap_then_rescans_to_bottom(replay):
    top = viewport("abc", 133, top=True)
    end = viewport("ghi", 402, bottom=True)
    lower = viewport("efg", 320)
    upper = viewport("cde", 240)
    report, device = replay([top]*4 + [end]*2 + [lower]*2 + [upper]*2
                            + [lower]*2 + [end]*2 + ["world"]*2)
    assert report["ok"] and report["coverage"]["complete"]
    assert {r["key"] for r in report["tasks"]} == set("abcdefghi")
    assert device.scrolls == ["down", "up", "up", "down", "down"]
    assert device.taps == [activity.CLOSE]
    recovery = report["backfills"][0]
    assert recovery["outcome"] == "overlap_restored" and recovery["overlap_keys"] == ["c"]
    assert len(recovery["steps"]) == 2
    assert report["states"][recovery["jump_state_index"]]["scroll"]["bottom"]
    assert not report["states"][recovery["resume_state_index"]]["scroll"]["bottom"]
    assert sum(a.get("backfill", False) for a in report["actions"]) == 2


def test_backfill_at_bottom_cannot_authorize_completion_without_bridge(replay):
    top = viewport("abc", 133, top=True)
    end = viewport("ghi", 402, bottom=True)
    report, device = replay([top]*4 + [end]*2)
    assert report["reason"] == "scroll_coverage_gap" and not report["read_ok"]
    assert not report["coverage"]["complete"] and not report["coverage"]["bottom"]
    assert report["backfills"][0]["outcome"] == "unresolved"
    assert device.scrolls == ["down", "up"] and not device.taps


def test_backfill_overshoot_reverses_with_smaller_gesture(replay, monkeypatch):
    monkeypatch.setattr(Replay, "scroll_list", None)
    swipe = Mock()
    monkeypatch.setattr(Replay, "swipe", swipe, raising=False)
    top = viewport("abc", 133, top=True)
    before = viewport("cde", 240)
    end = viewport("ghi", 402, bottom=True)
    overshot = viewport("ab", 160)
    restored = viewport("bcd", 200)
    lower = viewport("efg", 320)
    report, _ = replay([top]*4 + [before]*2 + [end]*2 + [overshot]*2 + [restored]*2
                        + [before]*2 + [lower]*2 + [end]*2 + ["world"]*2)
    assert report["ok"]
    assert [c.args for c in swipe.call_args_list] == [
        (900, 440, 900, 340, 1100), (900, 440, 900, 340, 1100),
        (900, 340, 900, 390, 1200), (900, 440, 900, 415, 1200),
        (900, 440, 900, 390, 1100), (900, 440, 900, 390, 1100),
        (900, 440, 900, 390, 1100)]


def test_backfill_budget_is_global_and_never_completes_an_unbridged_gap(replay):
    top = viewport("abc", 133, top=True)
    first_jump = viewport("ghi", 320)
    second_jump = viewport("xyz", 402, bottom=True)
    disconnected = viewport("uvw", 350)
    frames = [top]*4 + [first_jump]*2 + [top]*2 + [second_jump]*2
    for i in range(activity._MAX_BACKFILLS - 1):
        frames += [disconnected if i % 2 == 0 else second_jump]*2
    report, device = replay(frames)
    assert report["reason"] == "scroll_coverage_gap" and not report["coverage"]["complete"]
    assert report["backfills"][0]["outcome"] == "overlap_restored"
    assert report["backfills"][-1]["reason"] == "backfill_limit"
    assert sum(a.get("backfill", False) for a in report["actions"]) == activity._MAX_BACKFILLS
    assert len(device.scrolls) == activity._MAX_BACKFILLS + 2 and not device.taps


def test_gap_reset_stops_before_backfill_input(replay):
    top = viewport("abc", 133, top=True, current=60)
    end = viewport("ghi", 402, bottom=True, current=0)
    report, device = replay([top]*4 + [end]*2)
    assert report["reason"] == "activity_reset_or_regression"
    assert device.scrolls == ["down"] and not device.taps


def test_claimable_backfill_row_is_claimed_only_after_return_to_connected_scan(replay):
    top = viewport("abc", 133, top=True)
    end = viewport("ghi", 402, bottom=True)
    bridge = viewport("cde", 240)
    bridge["rows"][2] = row("e", status="claimable")
    claimed = copy.deepcopy(bridge)
    claimed["rows"][2] = row("e")
    lower = viewport("efg", 320)
    report, device = replay([top]*4 + [end]*2 + [bridge]*2 + [claimed]*2
                            + [lower]*2 + [end]*2 + ["world"]*2)
    assert report["ok"] and device.taps == [(1180, 184), activity.CLOSE]
    assert [a["name"] for a in report["actions"]] == [
        "scroll_down", "scroll_up", "claim_row", "scroll_down", "scroll_down", "close_activity"]
    assert report["actions"][2]["outcome"] == "claimed_verified"


def test_claim_requires_literal_state_and_readback(replay):
    before = snapshot(top=True, bottom=True, rows=[row("login", status="claimable")])
    after = snapshot(top=True, bottom=True)
    report, device = replay([before]*4 + [after]*2 + ["world"]*2)
    assert report["ok"]
    assert device.taps == [(1180, 184), activity.CLOSE]
    assert report["actions"][0]["outcome"] == "claimed_verified"
    assert report["tasks"][0]["before_claim"]["status"] == "claimable"


def test_unchanged_claim_is_failure_without_retry(replay):
    before = snapshot(top=True, bottom=True, rows=[row("login", status="claimable")])
    report, device = replay([before]*6)
    assert not report["ok"] and report["reason"] == "claim_unverified"
    assert device.taps == [(1180, 184)]


@pytest.mark.parametrize("status", ["go", "in_progress", "unknown", "claimed"])
def test_progress_alone_never_authorizes_claim(replay, status):
    ob = snapshot(top=True, bottom=True, rows=[row("task", status=status)])
    _report, device = replay([ob]*4 + ["world"]*2)
    assert device.taps == [activity.CLOSE]


def test_unverified_rewards_prevent_daily_done(replay):
    ob = snapshot(top=True, bottom=True)
    ob["rewards"][-1].update(state="unknown", verified=False)
    report, _ = replay([ob]*4 + ["world"]*2, claim=False)
    assert not report["ok"] and not report["done"] and not report["read_ok"]
    assert {"type": "reward", "threshold": 100, "state": "unknown"} in report["requirements"]


def test_coverage_does_not_depend_on_thumb_derived_row_count(replay):
    ob = snapshot(top=True, bottom=True, expected=2)
    report, _ = replay([ob]*4 + ["world"]*2)
    assert report["ok"] and report["coverage"]["complete"]
    assert not report["issues"]


def test_unresolved_partial_row_fails_coverage(replay):
    ob = snapshot(top=True, bottom=True)
    ob["partial_rows"] = [token("unread", (655, 130, 780, 150))]
    report, _ = replay([ob]*4 + ["world"]*2)
    assert not report["ok"] and not report["coverage"]["complete"]
    assert report["issues"][0]["reason"] == "unresolved_partial_rows"


def test_partial_title_single_glyph_noise_does_not_invalidate_overlapping_full_rows(replay):
    title = "\u6d88\u8017200\u70b9\u539f\u521d\u4e4b\u6d41"
    observed = snapshot(top=True, bottom=True, rows=[row(title)])
    observed["partial_rows"] = [token("\u6d88\u8f69200\u70b9\u539f\u521d\u4e4b\u6d41", (655, 130, 800, 150))]
    report, device = replay([observed]*4 + ["world"]*2)
    assert report["read_ok"] and report["coverage"]["complete"]
    assert device.taps == [activity.CLOSE]
    observed["partial_rows"] = [token("\u6d88\u8017300\u70b9\u539f\u521d\u4e4b\u6d41", (655, 130, 800, 150))]
    report, _ = replay([observed]*4 + ["world"]*2)
    assert not report["read_ok"]


def test_goal_only_two_reads_skip_optional_list_without_faking_coverage(replay):
    observed = snapshot(top=True, bottom=False)
    observed["rows"] = []
    observed["issues"] = [{"reason": "optional_row_unreadable"}]
    report, device = replay([observed]*6 + ["world"]*2, goal_only=True)
    assert report["ok"] and report["done"] and report["goal_verified"]
    assert report["coverage"] == {"top": False, "bottom": False, "complete": False, "scope": "activity_goal"}
    assert device.taps == [activity.CLOSE]
    assert any(s["phase"] == "read" and activity.goal_verified(s) for s in report["states"])
    assert any(s["phase"] == "confirm_goal" and activity.goal_verified(s) for s in report["states"])


def test_goal_requires_every_verified_claimed_box():
    observed = snapshot()
    assert activity.goal_verified(observed)
    observed["rewards"][-1]["state"] = "claimable"
    assert not activity.goal_verified(observed)
    observed["rewards"][-1]["state"] = "claimed"
    observed["points"]["current"] = 80
    assert not activity.goal_verified(observed)


def test_weekly_go_arrow_ocr_variant_is_not_a_claim(live_ocr):
    observed = activity.read_activity(capture("weekly_order_progress_1796094006906"), ocr=live_ocr)
    order = next(row for row in observed["rows"] if row["key"] == "\u5b8c\u62105\u7b14\u5bb6\u56ed\u4ea4\u6613\u7ad9\u8ba2\u5355")
    assert order["status"] == "go" and order["verified"]
    assert (order["current"], order["total"]) == (4, 5)


def test_reward_claim_needs_post_claim_open_state(replay):
    before = snapshot(top=True, bottom=True)
    before["rewards"][-1].update(state="claimable", xy=[1129, 640])
    after = snapshot(top=True, bottom=True)
    report, device = replay([before]*4 + [after]*2 + ["world"]*2)
    assert report["ok"] and device.taps == [(1129, 640), activity.CLOSE]
    assert report["actions"][0]["outcome"] == "claimed_verified"
    report, device = replay([before]*6)
    assert not report["ok"] and report["reason"] == "reward_claim_unverified"
    assert device.taps == [(1129, 640)]


def test_read_mode_never_claims(replay):
    ob = snapshot(top=True, bottom=True, rows=[row("login", status="claimable")])
    ob["rewards"][-1].update(state="claimable", xy=[1129, 640])
    report, device = replay([ob]*4 + ["world"]*2, claim=False)
    assert not report["ok"] and report["read_ok"]
    assert device.taps == [activity.CLOSE]
    assert {"type": "claim_task", "title": "login"} in report["requirements"]


def test_scroll_and_screenshot_failures_keep_pending(replay, monkeypatch):
    ob = snapshot(top=True, rows=[row("duel", current=0, total=3, status="in_progress")])
    monkeypatch.setattr(Replay, "scroll_list", Mock(side_effect=OSError("private")))
    report, device = replay([ob]*4)
    assert report["reason"] == "scroll_down_error" and not report["ok"]
    assert report["pending"][0]["remaining"] == 3
    device.scroll_list.assert_called_once()
    report, _ = replay([TimeoutError("private")])
    assert report["reason"] == "screenshot_error" and not report["ok"]


def test_transport_error_never_retries(replay, monkeypatch):
    monkeypatch.setattr(Replay, "tap", Mock(side_effect=TimeoutError("private detail")))
    report, device = replay(["world"]*2)
    assert report["reason"] == "open_activity_error" and not report["ok"]
    assert report["error_type"] == "TimeoutError"
    assert "private detail" not in json.dumps(report)
    device.tap.assert_called_once()


def test_exit_failure_invalidates_success(replay):
    ob = snapshot(top=True, bottom=True)
    report, device = replay([ob]*4 + ["unknown"]*6)
    assert report["reason"] == "unconfirmed_page" and not report["ok"] and not report["done"]
    assert device.taps == [activity.CLOSE]


def test_alasio_tasks_propagate_incomplete_without_delay(monkeypatch):
    task = activity.ActivityTask(Mock(), Mock())
    monkeypatch.setattr(activity, "run_activity", lambda *a, **k: {"ok": False, "done": False, "pending": [1]})
    for entry in (task.daily, task.weekly):
        with pytest.raises(RequestHumanTakeover) as exc:
            entry()
        assert json.loads(str(exc.value))["pending"] == [1]
    task.config.task_delay.assert_not_called()


@pytest.mark.parametrize("frame", [None, np.zeros((720, 1280), np.uint8),
                                    np.zeros((720, 1280, 3), np.float32),
                                    np.zeros((720, 1280, 3), np.uint8),
                                    np.full((720, 1280, 3), 255, np.uint8)])
def test_invalid_frames(frame):
    assert activity.classify_activity(frame)["page"] == "unknown"


@pytest.mark.parametrize("name,kind", [(DAILY, "daily"), (TAIL, "daily"),
                                      (WEEKLY, "weekly"), (MIDDLE, "weekly"),
                                      (END, "weekly"), (PREVIEW, "weekly")])
def test_original_guards_and_dimmed_overlay(name, kind):
    frame = capture(name)
    assert activity.classify_activity(frame)["page"] == kind
    assert activity.classify_activity(frame // 2)["page"] == "unknown"


@pytest.mark.parametrize("name", ["world_idle_01", "adventure_map_01", "main_menu_01", "settings_camera_01", "title_02"])
def test_wrong_original_pages(name):
    assert activity.classify_activity(capture(name))["page"] == "unknown"


@pytest.mark.parametrize("name,top,bottom", [(DAILY, True, False), (WEEKLY, True, False),
                                           (MIDDLE, False, False), (END, False, True), (TAIL, False, True)])
def test_scrollbar_position_from_originals(name, top, bottom):
    scroll = activity._scrollbar(capture(name))
    assert scroll["known"] and scroll["top"] == top and scroll["bottom"] == bottom


@pytest.mark.parametrize("name,kind,current,expected", [
    (DAILY, "daily", 100, ["claimed"]*5), (TAIL, "daily", 100, ["claimed"]*5),
    (WEEKLY, "weekly", 40, ["claimed"]*2 + ["locked"]*3),
    (END, "weekly", 40, ["claimed"]*2 + ["locked"]*3),
])
def test_open_vs_locked_boxes(name, kind, current, expected):
    rewards = activity._rewards(capture(name), kind, {"current": current})
    assert [r["state"] for r in rewards] == expected


def test_one_missing_guard_cannot_authorize_input():
    frame = capture(DAILY).copy()
    frame[21:54, 1221:1254] = 0
    assert activity.classify_activity(frame)["page"] == "unknown"
    frame = capture(DAILY).copy()
    frame[29:49, 496:561] = 0
    assert activity.classify_activity(frame)["page"] == "unknown"


def test_counter_overlap_is_not_digit_guessing():
    rgb = capture(DAILY)
    good = [token("100/", (238, 606, 350, 662)), token("/100", (324, 625, 391, 659))]
    assert activity._points(rgb, lambda *a, **k: good)["current"] == 100
    for bad in ([token("1OO/100", (238, 606, 398, 662))],
                [token("100/", (238, 606, 310, 662)), token("/100", (324, 625, 391, 659))],
                [token("101/100", (238, 606, 398, 662))], []):
        assert not activity._points(rgb, lambda *a, value=bad, **k: value)["verified"]


@pytest.mark.parametrize("status,progress,expected,verified", [
    ("\u9886\u53d6", "1/1", "claimable", True),
    ("\u9886\u53d6", "0/1", "claimable", False),
    ("\u5df2\u9886\u53d6", "1/1", "claimed", True),
    ("\u8fdb\u884c\u4e2d", "1/1", "in_progress", True),
    ("\u53bb\u9886\u53d6", "1/1", "unknown", False),
    ("\u9886\u53d6>", "1/1", "unknown", False),
])
def test_actual_parser_keeps_progress_and_status_independent(status, progress, expected, verified):
    def ocr(rgb, *, region, **kwargs):
        return {
            (238, 606, 398, 662): [token("100/100", (240, 610, 390, 660))],
            (650, 125, 1239, 550): [token("\u6bcf\u65e5\u767b\u5f55", (655, 162, 800, 187)),
                                      token(progress, (655, 185, 725, 210)),
                                      token(status, (1140, 171, 1211, 199))],
            (573, 125, 628, 550): [token("x20", (575, 185, 625, 210))],
        }.get(tuple(region), [])
    out = activity.read_activity(capture(DAILY), ocr=ocr)
    assert len(out["rows"]) == 1
    assert out["rows"][0]["status"] == expected
    assert out["rows"][0]["verified"] == verified


@pytest.mark.parametrize("label,expected", [("\u9886\u53d6", "claimable"),
                                             ("\u5df2\u9886\u53d6", "unknown"),
                                             ("\u53bb\u9886\u53d6", "unknown")])
def test_new_box_state_requires_literal_claim_text(label, expected):
    frame = capture(DAILY).copy()
    frame[618:662, 1105:1155] = 0
    ocr = lambda *a, **kw: [token(label, (1110, 670, 1150, 690))]
    rewards = activity._rewards(frame, "daily", {"current": 100}, ocr=ocr)
    assert rewards[-1]["state"] == expected
    if expected == "claimable":
        assert rewards[-1]["xy"] == [1130, 680]


@pytest.fixture(scope="module")
def live_ocr():
    from module.ocr import OCRUnavailableError, recognize, verify_models
    try:
        verify_models()
    except OCRUnavailableError:
        pytest.skip("optional pinned OCR models unavailable")
    return recognize


def test_actual_daily_ocr(live_ocr):
    out = activity.read_activity(capture(DAILY), ocr=live_ocr)
    assert out["points"]["current"] == 100
    assert not out["issues"]
    assert [(r["current"], r["total"], r["status"]) for r in out["rows"]] == [
        (30, 200, "go"), (26, 30, "in_progress"), (0, 1, "in_progress"), (1, 1, "claimed")]
    assert all(r["verified"] for r in out["rows"])


def test_actual_daily_full_ledger(live_ocr):
    observations = [activity.read_activity(capture(n), ocr=live_ocr)
                    for n in (DAILY, "daily_end_1796056578400", TAIL)]
    ledger = {r["key"]: r for out in observations for r in out["rows"]}
    assert ledger and observations[0]["scroll"]["top"] and observations[-1]["scroll"]["bottom"]
    assert all(out["points"]["current"] == 100 and not out["issues"] for out in observations)
    assert all(r["verified"] for r in ledger.values())


def test_actual_weekly_ocr_ledger_and_replay(live_ocr):
    observations = [activity.read_activity(capture(n), ocr=live_ocr) for n in (WEEKLY, MIDDLE, END)]
    ledger = {r["key"]: r for out in observations for r in out["rows"]}
    assert sorted((r["current"], r["total"]) for r in ledger.values()) == sorted([
        (1, 5), (30, 1000), (0, 3), (0, 5), (0, 2), (0, 10), (2, 3), (10, 10), (3, 3)])
    assert all(r["verified"] for r in ledger.values())
    assert all(out["points"]["current"] == 40 and not out["issues"] for out in observations)


def test_actual_weekly_controller(live_ocr):
    top, middle, end = [capture(n) for n in (WEEKLY, MIDDLE, END)]
    device = Replay([top]*4 + [middle]*2 + [end]*2 + [capture("world_idle_01")]*2)
    report = activity.run_activity(device, "weekly", ocr=live_ocr, sleep=lambda _: None)
    json.dumps(report, allow_nan=False)
    assert report["read_ok"] and not report["ok"], report["reason"]
    assert report["final_page"] == "world" and len(report["tasks"]) == 9
    assert len(report["pending"]) == 7
    assert device.scrolls == ["down", "down"] and device.taps == [activity.CLOSE]


def test_actual_preview_checks_and_missing_tick(live_ocr):
    frame = capture(PREVIEW)
    preview = activity.read_reward_preview(frame, ocr=live_ocr)
    assert preview["verified"] and preview["threshold"] == 40
    assert preview["checks"] == [True]*3
    damaged = frame.copy()
    damaged[526:553, 585:623] = 0
    preview = activity.read_reward_preview(damaged, ocr=live_ocr)
    assert not preview["verified"]


def test_current_weekly_60_real_ocr_and_notice(live_ocr):
    frame = capture(CURRENT)
    out = activity.read_activity(frame, ocr=live_ocr)
    assert out["page"] == "weekly" and out["points"]["current"] == 60
    assert not out["issues"] and all(r["verified"] for r in out["rows"])
    assert [(r["current"], r["total"]) for r in out["rows"]] == [(1, 5), (30, 1000), (0, 3), (1, 5)]
    reward = out["rewards"][2]
    assert reward["state"] == "claimable" and reward["xy"] == [778, 640]
    assert reward["evidence"]["claimable_tag"] == "reward_notice"
    assert [r["state"] for r in out["rewards"]] == ["claimed", "claimed", "claimable", "locked", "locked"]
    damaged = frame.copy()
    damaged[610:642, 793:814] = 128
    assert activity._rewards(damaged, "weekly", {"current": 60})[2]["state"] != "claimable"
    assert activity._rewards(frame, "weekly", {"current": 40})[2]["state"] != "claimable"


def test_claim_moves_to_bottom_and_requires_actual_row_readback(replay):
    before = snapshot("weekly", current=40, top=True,
                      rows=[row("crisis", current=3, total=3, status="claimable"), row("login")])
    after = snapshot("weekly", current=60, top=True, rows=[row("login"), row("orders")])
    end = snapshot("weekly", current=60, bottom=True,
                   rows=[row("orders"), row("crisis", current=3, total=3)])
    report, device = replay([before]*4 + [after]*2 + [end]*2 + ["world"]*2, kind="weekly")
    assert report["read_ok"] and report["reason"] == "pending_requirements"
    assert report["actions"][0]["outcome"] == "claimed_verified"
    assert device.taps == [(1180, 184), activity.CLOSE]
    end["rows"] = [row("orders")]
    report, device = replay([before]*4 + [after]*2 + [end]*2, kind="weekly")
    assert report["reason"] == "claim_unverified" and not report["read_ok"]
    assert device.taps == [(1180, 184)]


def test_reward_claim_does_not_require_other_boxes_known(replay):
    before = snapshot("weekly", current=60, top=True, bottom=True)
    before["rewards"][0].update(state="unknown", verified=False)
    before["rewards"][2].update(state="claimable")
    after = snapshot("weekly", current=60, top=True, bottom=True)
    report, device = replay([before]*4 + ["unknown"]*19 + [after]*2 + ["world"]*2, kind="weekly")
    assert report["read_ok"] and not report["done"]
    assert device.taps == [(778, 640), activity.CLOSE]
    assert report["actions"][0]["outcome"] == "claimed_verified"


def test_transition_can_take_ten_seconds_without_repeating_input(replay, monkeypatch):
    now = [0.0]
    monkeypatch.setattr(activity.time, "monotonic", lambda: now[0])
    def sleep(seconds):
        now[0] += seconds
    ob = snapshot(top=True, bottom=True)
    device = Replay(["world"]*2 + ["world"]*4 + ["unknown"]*15 + [ob]*4 + ["daily"]*19 + ["world"]*2)
    report = activity.run_activity(device, sleep=sleep)
    assert report["ok"] and now[0] >= 20
    assert device.taps == [activity.GIFT, activity.CLOSE]
    assert report["states"][-1]["elapsed_s"] >= 20


def test_wait_does_not_repeat_ocr_for_evidence_or_reward_flicker(replay, monkeypatch):
    a = snapshot(top=True, bottom=True)
    b = copy.deepcopy(a)
    b["rows"][0]["claim_xy"][1] += 1
    b["rows"][0]["evidence"] = {"confidence": 0.79}
    b["rewards"][0].update(state="unknown", verified=False)
    assert activity._signature(a) == activity._signature(b)
    reader = Mock(side_effect=lambda frame, **kw: copy.deepcopy(frame))
    monkeypatch.setattr(activity, "read_activity", reader)
    report, _ = replay([a]*2 + [b, a] + ["world"]*2)
    assert report["ok"] and reader.call_count == 1


@pytest.mark.parametrize("field,value", [("current", 0), ("total", 2), ("status", "claimable")])
def test_row_reset_or_target_change_stops_without_actions(replay, field, value):
    top = snapshot(top=True)
    end = snapshot(bottom=True)
    end["rows"][0][field] = value
    report, device = replay([top]*4 + [end]*2)
    assert report["reason"] == "activity_reset_or_regression"
    assert not report["ok"] and not device.taps


def test_points_reset_stops_without_claiming(replay):
    top = snapshot(top=True, current=60)
    end = snapshot(bottom=True, current=0)
    report, device = replay([top]*4 + [end]*2)
    assert report["reason"] == "activity_reset_or_regression" and not device.taps


def test_recorded_live_failure_deltas_get_past_read_and_follow_moved_claim(replay, monkeypatch):
    path = ROOT / "runs/20261130T184808-868005Z-0i481f9l.json"
    if not path.exists():
        pytest.skip("private live diagnostics unavailable")
    live = json.loads(path.read_text())["report"]
    daily = [s for s in live["daily"]["states"] if "rows" in s]
    assert all(activity._signature(s) == activity._signature(daily[0]) for s in daily)
    assert len({s["rewards"][0]["state"] for s in daily}) == 2
    monkeypatch.setattr(Replay, "scroll_list", None)
    report, device = replay([daily[0]]*2 + daily, claim=False)
    assert report["reason"] == "scroll_unavailable", report["reason"]
    assert any(r["status"] == "claimable" and r["current"] == r["total"] == 30
               for r in report["tasks"])
    weekly = live["weekly"]["states"]
    before = next(s for s in weekly if s["phase"] == "read" and "rows" in s)
    after = next(s for s in weekly if s["phase"] == "verify_claim" and "rows" in s)
    assert before["points"]["current"] == 40 and after["points"]["current"] == 60
    target = next(r for r in before["rows"] if r["status"] == "claimable")
    assert target["key"] not in {r["key"] for r in after["rows"]}
    report, device = replay([before]*4 + [after]*2, kind="weekly")
    assert report["reason"] == "scroll_unavailable", report["reason"]
    assert report["points"]["current"] == 60
    assert report["actions"][0]["outcome"] == "awaiting_claimed_row"
    assert device.taps == [tuple(target["claim_xy"])]
    assert not report["ok"]  # The recording ends before the claimed row is seen.


def test_reward_receipt_needs_both_title_and_dismissal_prompt():
    frame = np.zeros((720, 1280, 3), np.uint8)
    def ocr(_rgb, *, region, **kw):
        if region[1] == 100:
            return [token("\u83b7\u5f97\u5956\u52b1", (540, 200, 740, 240), 0.79)]
        return [token("\u70b9\u51fb\u7a7a\u767d\u5904\u5173\u95ed", (540, 640, 740, 670), 0.79)]
    assert activity.read_reward_receipt(frame, ocr=ocr)["page"] == "reward_receipt"
    assert activity.read_reward_receipt(frame, ocr=lambda *a, **k: ocr(*a, **k) if k["region"][1] == 100 else []) is None
    assert activity.read_reward_receipt(frame, ocr=lambda *a, **k: ocr(*a, **k) if k["region"][1] == 560 else []) is None


def test_receipt_dismissal_is_once_and_still_requires_open_box(replay, monkeypatch):
    before = snapshot("weekly", current=60, top=True, bottom=True)
    before["rewards"][2].update(state="claimable")
    after = snapshot("weekly", current=60, top=True, bottom=True)
    monkeypatch.setattr(activity, "read_reward_receipt", lambda *a, **kw: {"page": "reward_receipt"})
    report, device = replay([before]*4 + ["unknown"]*2 + [after]*2 + ["world"]*2, kind="weekly")
    assert report["read_ok"]
    assert device.taps == [(778, 640), (640, 640), activity.CLOSE]
    report, device = replay([before]*4 + ["unknown"]*2 + [before]*2, kind="weekly")
    assert report["reason"] == "reward_claim_unverified" and not report["read_ok"]
    assert device.taps == [(778, 640), (640, 640)]
    report, device = replay([before]*4 + ["unknown"]*30, kind="weekly")
    assert report["reason"] == "reward_claim_unverified"
    assert device.taps == [(778, 640), (640, 640)]


def test_captured_generic_reward_receipt():
    frame = np.zeros((720, 1280, 3), np.uint8)
    def ocr(_rgb, *, region, **kw):
        if region[1] == 100:
            return [token("\u83b7\u5f97", (614, 188, 666, 218), 0.99)]
        return [token("\u70b9\u51fb\u4e0b\u65b9\u7a7a\u767d\u5904\u5173\u95ed", (565, 575, 714, 595), 0.99)]
    assert activity.read_reward_receipt(frame, ocr=ocr)["page"] == "reward_receipt"


def test_initial_receipt_remains_supported(replay, monkeypatch):
    monkeypatch.setattr(activity, "read_reward_receipt", lambda *a, **kw: {"page": "reward_receipt"})
    ob = snapshot(top=True, bottom=True)
    report, device = replay(["unknown"]*2 + [ob]*4 + ["world"]*2)
    assert report["ok"] and report["initial_page"] == "daily"
    assert device.taps == [(640, 640), activity.CLOSE]


def test_live_new_day_gap_requires_backfill_not_partial_title_overlap(replay):
    path = ROOT / "runs/20261130T212135-598252Z-qrihkeco.json"
    if not path.exists():
        pytest.skip("private live diagnostics unavailable")
    live = json.loads(path.read_text())["failure"]["evidence"]
    top, before, jumped = [s for s in live["states"] if "rows" in s]
    assert before["scroll"]["thumb"] == [240, 380]
    assert jumped["scroll"]["thumb"] == [364, 504]
    assert not activity._overlap(before, jumped)
    assert {activity._text(t["text"]) for t in before["partial_rows"]} & {r["key"] for r in jumped["rows"]}
    report, device = replay([top]*4 + [before]*2 + [jumped]*2 + [before]*2, max_scrolls=2)
    assert device.scrolls == ["down", "down", "up"] and not device.taps
    assert report["backfills"][0]["outcome"] == "overlap_restored"
    # The recording has no bridge or bottom: returning to a known viewport is
    # recoverable, but it does not prove that the skipped interval was read.
    assert report["reason"] == "bottom_not_reached" and not report["coverage"]["complete"]
    assert not report["read_ok"] and report["points"]["current"] == 60
