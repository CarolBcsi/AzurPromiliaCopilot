"""Offline replay tests for the shared, purchase-independent battle pass."""

import hashlib
import json
import os
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from module import battle_pass
from module.ocr import OCRUnavailableError, verify_models

ROOT = Path(__file__).resolve().parents[1]
STORE = Path(os.environ.get("APC_CAPTURE_STORE", ROOT.parent / "state/script-assets"))


class Replay:
    serial = "offline"

    def __init__(self, frames):
        self.frames = iter(frames)
        self.taps = []

    def screenshot(self):
        return next(self.frames)

    def tap(self, x, y):
        self.taps.append((x, y))


def observation(page, **values):
    result = {"page": page, "reason": "matched", "close_visible": True}
    if page == "battle_pass_tasks":
        result.update(level=20, xp=[550, 1000], weekly_xp=[1550, 12000], tab="weekly",
                      cards=[{"title": "完成任务", "progress": None, "status": "claimable",
                              "reward_xp": 800}], coverage="visible_cards_only",
                      claim_button="enabled", ledger_verified=True)
    if page == "battle_pass_rewards":
        result.update(level=21, xp=[350, 1000], weekly_xp=[2350, 12000],
                      claim_button="enabled")
    return {**result, **values}


class PassDevice:
    """Controller-only state model, never presented as screenshot/OCR evidence."""

    serial = "offline-model"

    def __init__(self, *, page="world", reward_after="disabled", pending=True, level=20,
                 cap=12000, noise=False, receipt=False, premium_locked=True, task_tabs=None,
                 receipt_supported=False, receipt_stuck=False):
        self.page, self.tab = page, "weekly"
        self.reward_after, self.receipt = reward_after, receipt
        self.receipt_supported, self.receipt_stuck = receipt_supported, receipt_stuck
        self.pending_tabs = set(("weekly",) if task_tabs is None else task_tabs) if pending else set()
        self.reward_pending = pending
        self.level, self.xp, self.weekly, self.cap = level, 550, 1550, cap
        self.noise, self.sample = noise, 0
        self.premium_locked = premium_locked
        self.taps = []

    @property
    def task_pending(self):
        return bool(self.pending_tabs)

    @task_pending.setter
    def task_pending(self, pending):
        self.pending_tabs = {"weekly"} if pending else set()

    def screenshot(self):
        self.sample += 1
        if self.page == "battle_pass_level_up":
            return observation(self.page, close_visible=False)
        if self.page == "reward_receipt":
            return observation(self.page, close_visible=False,
                               dismissal_supported=self.receipt_supported,
                               receipt_kind="obtained_blank_close" if self.receipt_supported else None)
        result = observation(self.page, entry_visible=self.page == "main_menu")
        if self.page in battle_pass._PASS_PAGES:
            result.update(level=self.level, xp=[self.xp, 1000], weekly_xp=[self.weekly, self.cap],
                          cycle_remaining_hours=800 - self.sample // 2)
        if self.page == "battle_pass_tasks":
            ready = self.tab in self.pending_tabs
            result.update(tab=self.tab, claim_button="enabled" if ready else "not_visible",
                          cards=[{"title": "task_" + self.tab, "progress": None if ready else [1, 3],
                                  "status": "claimable" if ready else "in_progress", "reward_xp": 800}])
        if self.page == "battle_pass_rewards":
            result["claim_button"] = "enabled" if self.reward_pending else self.reward_after
        if self.noise:
            result.update(confidence=0.91 + (self.sample % 8) / 100, background=self.sample % 5)
            for card in result.get("cards", []):
                card["confidence"] = self.sample % 11 / 100 + 0.9
        return result

    def tap(self, x, y):
        xy = (x, y)
        self.taps.append(xy)
        if xy == battle_pass.MENU and self.page == "world":
            self.page = "main_menu"
        elif xy == battle_pass.ENTRY and self.page == "main_menu" or xy == battle_pass.TASKS and self.page == "battle_pass_rewards":
            self.page = "battle_pass_tasks"
        elif xy in battle_pass.TABS.values() and self.page == "battle_pass_tasks":
            self.tab = next(k for k, v in battle_pass.TABS.items() if v == xy)
        elif xy == battle_pass.CLAIM and self.page == "battle_pass_tasks":
            self.pending_tabs.discard(self.tab)
            level_gain, self.xp = divmod(self.xp + 800, 1000)
            self.level += level_gain
            self.weekly = min(self.weekly + 800, self.cap)
            if level_gain:
                self.page = "battle_pass_level_up"
        elif xy == battle_pass.LEVEL_DISMISS and self.page == "battle_pass_level_up":
            self.page = "battle_pass_tasks"
        elif xy == battle_pass.REWARDS and self.page == "battle_pass_tasks":
            self.page = "battle_pass_rewards"
        elif xy == battle_pass.CLAIM and self.page == "battle_pass_rewards":
            self.reward_pending = False
            if self.receipt:
                self.page = "reward_receipt"
        elif xy == battle_pass.RECEIPT_DISMISS and self.page == "reward_receipt":
            if not self.receipt_stuck:
                self.page = "battle_pass_rewards"
        elif xy == battle_pass.CLOSE and self.page in battle_pass._PASS_PAGES:
            self.page = "world"
        else:
            raise AssertionError(f"Unsupported model input: {xy}")


class BattlePassTests(unittest.TestCase):
    def run_replay(self, *, claim=True, reward_after="disabled", device=None, return_world=True,
                   clock=lambda: 2_000_000_000):
        device = device or PassDevice(reward_after=reward_after)
        with (patch.object(battle_pass, "ensure_world", return_value={"ok": True}),
              patch.object(battle_pass, "detect_battle_pass", side_effect=lambda frame: frame)):
            result = battle_pass.run_battle_pass(device, claim=claim, return_world=return_world,
                                                 sleep=lambda _: None, clock=clock)
        json.dumps(result, allow_nan=False, ensure_ascii=False)
        return result, device

    def test_reported_menu_source_frame_is_a_transition_not_an_error(self):
        path = ROOT / "runs/20261130T192222-337665Z-ulaxbgn2.json"
        if not path.exists():
            self.skipTest("Private live entry diagnostics are not available")
        report = json.loads(path.read_text())["report"]
        self.assertEqual(report["reason"], "unexpected_page")
        states = report["evidence"]["states"]
        self.assertEqual(states[-1]["phase"], "entry")
        self.assertEqual(states[-1]["page"], "main_menu")
        # Replay the exact failure prefix. The later destination is a controller
        # test observation, not a claim that the interrupted live run continued.
        device = Replay(states + [observation("battle_pass_rewards")] * 2)
        run = battle_pass._Run(device, lambda _: None, True, False)
        with (patch.object(battle_pass, "ensure_world", return_value={"ok": True}),
              patch.object(battle_pass, "detect_battle_pass", side_effect=lambda frame: frame)):
            result = run.enter()
        self.assertEqual(result["page"], "battle_pass_rewards")
        self.assertEqual(device.taps, [battle_pass.MENU, battle_pass.ENTRY])
        self.assertEqual(run.result["claim_attempts"], 0)

    def test_source_frames_during_all_navigation_and_receipt_transitions(self):
        class LaggingPassDevice(PassDevice):
            def __init__(self, **kwargs):
                super().__init__(**kwargs)
                self.lag = []

            def screenshot(self):
                return self.lag.pop(0) if self.lag else super().screenshot()

            def tap(self, x, y):
                source = super().screenshot()
                super().tap(x, y)
                self.lag = [source, source]

        for entry in ("world", "battle_pass_rewards"):
            result, device = self.run_replay(device=LaggingPassDevice(
                page=entry, receipt=True, receipt_supported=True))
            self.assertTrue(result["ok"], result["reason"])
            self.assertTrue(result["exhausted"])
            self.assertEqual(result["final_page"], "world")
            self.assertEqual(device.taps.count(battle_pass.CLAIM), 2)
            self.assertEqual(device.taps.count(battle_pass.RECEIPT_DISMISS), 1)

    def test_source_page_that_never_transitions_times_out_without_retapping(self):
        menu = observation("main_menu", entry_visible=True)
        device = Replay([menu] * battle_pass._POLLS)
        run = battle_pass._Run(device, lambda _: None, True, False)
        with (patch.object(battle_pass, "detect_battle_pass", side_effect=lambda frame: frame),
              self.assertRaisesRegex(battle_pass._Stop, "unconfirmed_page")):
            run.open_pass(menu)
        self.assertEqual(device.taps, [battle_pass.ENTRY])
        self.assertEqual(len(run.result["evidence"]["states"]), battle_pass._POLLS)

    def test_unrelated_page_is_not_treated_as_source_transition(self):
        device = Replay([observation("settings")])
        run = battle_pass._Run(device, lambda _: None, True, False)
        with (patch.object(battle_pass, "detect_battle_pass", side_effect=lambda frame: frame),
              self.assertRaisesRegex(battle_pass._Stop, "unexpected_page")):
            run.open_pass(observation("main_menu", entry_visible=True))
        self.assertEqual(device.taps, [battle_pass.ENTRY])

    def test_close_through_menu_accepts_both_source_animation_pages(self):
        source = observation("battle_pass_rewards", claim_button="disabled")
        menu = observation("main_menu", entry_visible=True)
        device = Replay([source] * 2 + [menu] * 4 + [observation("world")] * 2)
        run = battle_pass._Run(device, lambda _: None, True, True)
        with patch.object(battle_pass, "detect_battle_pass", side_effect=lambda frame: frame):
            run.exit(source)
        self.assertEqual(device.taps, [battle_pass.CLOSE, battle_pass.CLOSE])
        self.assertEqual(run.result["final_page"], "world")

    def test_detection_uses_verified_capture_pages_and_progress(self):
        if not STORE.is_dir():
            self.skipTest("Private immutable capture store is not available")
        try:
            verify_models()
        except OCRUnavailableError as exc:
            self.skipTest(str(exc))
        expected = {
            "world_idle_02": "world",
            "main_menu_01": "main_menu",
            "pass_ready_1796061645721": "battle_pass_start",
            "pass_open_1796061710974": "battle_pass_tasks",
            "pass_claimed_tasks_1796061772188": "battle_pass_level_up",
            "pass_tasks_after_1796061832489": "battle_pass_tasks",
            "pass_rewards_1796061895758": "battle_pass_rewards",
            "pass_live_failure_1796064189220": "battle_pass_tasks",
            "weekly_reward_verify_1796066116068": "reward_receipt",
            "pass_daily_live_failure_1796068295169": "battle_pass_tasks",
            "pass_live_current": "battle_pass_rewards",
        }
        for name, page in expected.items():
            meta = json.loads((STORE / "captures" / (name + ".json")).read_text())
            self.assertEqual(hashlib.sha256((STORE / meta["original"]).read_bytes()).hexdigest(),
                             meta["sha256"])
            rgb = np.asarray(Image.open(STORE / meta["original"]).convert("RGB"))
            found = battle_pass.detect_battle_pass(rgb)
            self.assertEqual(found["page"], page, name)
            if name in {"pass_rewards_1796061895758", "pass_live_current"}:
                self.assertEqual(found["claim_button"], "enabled")
            if name == "pass_daily_live_failure_1796068295169":
                self.assertEqual(found["claim_button"], "not_visible")
                self.assertEqual(found["cards"][0]["progress"], [60, 100])
                self.assertEqual([card["status"] for card in found["cards"]],
                                 ["in_progress", "claimed", "claimed"])
                device = Replay([])
                run = battle_pass._Run(device, lambda _: None, True, False)
                run.tasks(found, True)
                self.assertEqual(device.taps, [])
                self.assertEqual(len(run.finish("checked", ok=True)["pending"]), 1)
            if page == "reward_receipt":
                self.assertEqual(found["receipt_kind"], "obtained_blank_close")
                self.assertTrue(found["dismissal_supported"])
            if name == "pass_live_failure_1796064189220":
                self.assertEqual(found["claim_button"], "not_visible")
                self.assertEqual([c["progress"] for c in found["cards"]], [[40, 100], [0, 2], [0, 5]])
                self.assertTrue(found["ledger_verified"])
                device = Replay([])
                run = battle_pass._Run(device, lambda _: None, True, False)
                run.tasks(found, True)
                self.assertEqual(device.taps, [])
                self.assertEqual(len(run.finish("checked", ok=True)["pending"]), 3)
        meta = json.loads((STORE / "captures" / "pass_open_1796061710974.json").read_text())
        found = battle_pass.detect_battle_pass(
            np.asarray(Image.open(STORE / meta["original"]).convert("RGB")))
        self.assertEqual(found["tab"], "weekly")
        self.assertEqual(found["xp"], [550, 1000])
        self.assertEqual(found["weekly_xp"], [1550, 12000])
        self.assertTrue(found["ledger_verified"])
        self.assertEqual(found["cards"][1]["reward_xp"], 1200)

    def test_assets_are_exact_non_account_crops(self):
        if not STORE.is_dir():
            self.skipTest("Private immutable capture store is not available")
        for name, spec in json.loads((battle_pass.ASSETS / "anchors.json").read_text()).items():
            meta = json.loads((STORE / "captures" / (spec["capture"] + ".json")).read_text())
            self.assertEqual(spec["sha256"], meta["sha256"])
            with Image.open(STORE / meta["original"]) as raw:
                expected = np.asarray(raw.convert("RGB").crop(spec["box"]))
            with Image.open(battle_pass.ASSETS / (name + ".png")) as asset:
                np.testing.assert_array_equal(np.asarray(asset.convert("RGB")), expected)
            self.assertTrue(spec["box"][0] >= 230 or spec["box"][3] <= 695)

    def test_invalid_frames_do_not_authorize_input(self):
        for frame in (None, np.zeros((720, 1280, 3)), np.zeros((10, 10, 3), dtype=np.uint8)):
            self.assertEqual(battle_pass.detect_battle_pass(frame)["reason"], "invalid_rgb")

    def test_task_button_disappearance_without_level_up_is_verified(self):
        before = observation("battle_pass_tasks")
        after = observation("battle_pass_tasks", claim_button="not_visible",
                            cards=[{"title": "remaining", "status": "in_progress"}])
        device = Replay([after, after])
        run = battle_pass._Run(device, lambda _: None, True, False)
        with patch.object(battle_pass, "detect_battle_pass", side_effect=lambda frame: frame):
            run.tasks(before, True)
        self.assertTrue(run.result["tasks"]["weekly"]["claim_verified"])
        self.assertEqual(device.taps, [battle_pass.CLAIM])

    def test_uncertain_tap_is_never_retried_and_error_text_is_sanitized(self):
        device = Replay([observation("world")] * 4)
        with (patch.object(battle_pass, "ensure_world", return_value={"ok": True}),
              patch.object(battle_pass, "detect_battle_pass", side_effect=lambda frame: frame),
              patch.object(device, "tap", side_effect=TimeoutError("private output")) as tap):
            result = battle_pass.run_battle_pass(device, sleep=lambda _: None)
        tap.assert_called_once_with(*battle_pass.MENU)
        self.assertEqual(result["reason"], "tap_error")
        self.assertNotIn("private output", json.dumps(result))

    def test_return_world_false_leaves_recognized_rewards_page(self):
        result, device = self.run_replay(return_world=False)
        self.assertTrue(result["ok"])
        self.assertEqual(result["final_page"], "battle_pass_rewards")
        self.assertNotIn(battle_pass.CLOSE, device.taps)

    def test_claims_shared_free_task_and_reward_controls_without_purchase_gate(self):
        result, device = self.run_replay()
        self.assertTrue(result["ok"])
        self.assertEqual(result["reason"], "claims_exhausted")
        self.assertTrue(result["exhausted"])
        self.assertFalse(result["completed"])
        self.assertTrue(result["retryable"])
        self.assertEqual(result["verified_claims"], 2)
        self.assertEqual(result["claim_attempts"], 2)
        self.assertEqual(device.taps.count(battle_pass.CLAIM), 2)
        self.assertNotIn("purchase", json.dumps(result, ensure_ascii=False).lower())
        self.assertTrue(result["tasks"]["weekly"]["claim_verified"])
        self.assertTrue(result["rewards"]["claim_verified"])
        self.assertEqual(result["final_page"], "world")

    def test_claim_false_inspects_all_task_tabs_and_does_not_click_claims(self):
        result, device = self.run_replay(claim=False)
        self.assertTrue(result["ok"])
        self.assertEqual(result["reason"], "inspected")
        self.assertEqual(set(result["tasks"]), {"weekly", "daily", "season"})
        self.assertNotIn(battle_pass.CLAIM, device.taps)

    def test_reward_vanishing_control_is_not_claim_success(self):
        result, device = self.run_replay(reward_after="not_visible")
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "reward_claim_unverified")
        self.assertEqual(device.taps.count(battle_pass.CLAIM), 2)
        self.assertNotIn(battle_pass.CLOSE, device.taps)

    def test_reward_claim_failure_never_retries(self):
        result, device = self.run_replay(reward_after="enabled")
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "reward_claim_unverified")
        self.assertEqual(device.taps.count(battle_pass.CLAIM), 2)

    def test_world_failure_prevents_input(self):
        device = Replay([observation("world")] * 2)
        with (patch.object(battle_pass, "ensure_world", return_value={"ok": False}),
              patch.object(battle_pass, "detect_battle_pass", side_effect=lambda frame: frame)):
            result = battle_pass.run_battle_pass(device, sleep=lambda _: None)
        self.assertEqual(result["reason"], "world_not_ready")
        self.assertEqual(device.taps, [])

    def test_resume_current_rewards_page_without_lifecycle_or_world_navigation(self):
        device = PassDevice(page="battle_pass_rewards")
        with (patch.object(battle_pass, "ensure_world", side_effect=AssertionError("must resume")) as ready,
              patch.object(battle_pass, "detect_battle_pass", side_effect=lambda frame: frame)):
            result = battle_pass.run_battle_pass(device, sleep=lambda _: None)
        self.assertTrue(result["ok"], result["reason"])
        ready.assert_not_called()
        self.assertEqual(device.taps[0], battle_pass.TASKS)
        self.assertNotIn(battle_pass.MENU, device.taps)
        self.assertNotIn(battle_pass.ENTRY, device.taps)

    def test_rotating_background_countdown_and_confidence_do_not_break_confirmation(self):
        result, _ = self.run_replay(device=PassDevice(noise=True))
        self.assertTrue(result["ok"], result["reason"])
        self.assertTrue(result["exhausted"])
        self.assertEqual(result["verified_claims"], 2)

    def test_changing_progress_still_breaks_confirmation(self):
        frames = [observation("battle_pass_rewards", xp=[n, 1000]) for n in range(battle_pass._POLLS)]
        device = Replay(frames)
        run = battle_pass._Run(device, lambda _: None, True, False)
        with (patch.object(battle_pass, "detect_battle_pass", side_effect=lambda frame: frame),
              self.assertRaisesRegex(battle_pass._Stop, "unconfirmed_page")):
            run.wait("test", {"battle_pass_rewards"})
        self.assertEqual(device.taps, [])

    def test_repeated_future_days_and_different_levels_are_never_fixture_gated(self):
        for day, (level, cap) in enumerate(((1, 3000), (37, 12000), (98, 40000))):
            now = 2_500_000_000 + day * 86400
            result, _ = self.run_replay(device=PassDevice(level=level, cap=cap), clock=lambda now=now: now)
            self.assertTrue(result["ok"], result["reason"])
            self.assertEqual(result["cycle"]["level"], level + 1)
            self.assertEqual(result["cycle"]["weekly_xp"][1], cap)
            self.assertEqual(datetime.fromisoformat(result["next_check_at"]).timestamp(), now + 300)
            self.assertTrue(result["retryable"])
            self.assertFalse(result["completed"])

    def test_premium_lock_has_no_effect_on_free_claim_success(self):
        for locked in (True, False):
            result, device = self.run_replay(device=PassDevice(premium_locked=locked))
            self.assertTrue(result["ok"], result["reason"])
            self.assertEqual(result["verified_claims"], 2)
            allowed = {battle_pass.MENU, battle_pass.ENTRY, battle_pass.TASKS, battle_pass.REWARDS,
                       battle_pass.CLAIM, battle_pass.LEVEL_DISMISS, battle_pass.CLOSE,
                       *battle_pass.TABS.values()}
            self.assertTrue(set(device.taps) <= allowed)

    def test_all_ledgers_are_rescanned_before_rewards_and_keep_pending_work(self):
        result, _ = self.run_replay()
        self.assertEqual({row["tab"] for row in result["pending"]}, set(battle_pass.TABS))
        for entry in result["tasks"].values():
            self.assertIsNotNone(entry["before"])
            self.assertIsNotNone(entry["after"])
            self.assertEqual(entry["after"]["claim_button"], "not_visible")
        phases = [row["phase"] for row in result["evidence"]["states"]]
        self.assertGreater(phases.index("rewards"), max(i for i, phase in enumerate(phases)
                                                       if phase.startswith("tasks_")))
        self.assertEqual(result["coverage"], "visible_cards_only")
        self.assertIsNone(result["all_tasks_complete"])

    def test_already_exhausted_does_not_repeat_claims_but_remains_revisitable(self):
        device = PassDevice(pending=False)
        device.weekly = device.cap
        result, device = self.run_replay(device=device)
        self.assertTrue(result["ok"], result["reason"])
        self.assertTrue(result["cycle"]["weekly_cap_reached"])
        self.assertEqual(result["claim_attempts"], 0)
        self.assertNotIn(battle_pass.CLAIM, device.taps)
        self.assertTrue(result["retryable"])
        device.task_pending = device.reward_pending = True
        device.weekly = 0
        result, _ = self.run_replay(device=device)
        self.assertTrue(result["ok"], result["reason"])
        self.assertEqual(result["verified_claims"], 2)
        self.assertFalse(result["cycle"]["weekly_cap_reached"])

    def test_residual_task_claim_prevents_false_exhaustion_and_no_repeat_click(self):
        class Residual(PassDevice):
            def screenshot(self):
                result = super().screenshot()
                if self.page == "battle_pass_tasks" and not self.task_pending and self.tab == "daily":
                    result["claim_button"] = "enabled"
                    result["cards"][0]["status"] = "claimable"
                return result

        result, device = self.run_replay(device=Residual())
        self.assertEqual(result["reason"], "claim_unverified")
        self.assertFalse(result["exhausted"])
        self.assertEqual(device.taps.count(battle_pass.CLAIM), 2)
        self.assertNotIn(battle_pass.REWARDS, device.taps)
        self.assertNotIn(battle_pass.CLOSE, device.taps)

    def test_daily_weekly_season_claim_independently_before_rewards(self):
        result, device = self.run_replay(device=PassDevice(task_tabs=set(battle_pass.TABS)))
        self.assertTrue(result["ok"], result["reason"])
        self.assertEqual(device.taps.count(battle_pass.CLAIM), 4)
        self.assertEqual(result["verified_claims"], 4)
        for entry in result["tasks"].values():
            self.assertTrue(entry["claim_attempted"])
            self.assertTrue(entry["claim_verified"])
            self.assertEqual(entry["after"]["claim_button"], "not_visible")

    def test_actual_pending_only_ledger_continues_to_reward_claim(self):
        path = ROOT / "runs/live-battle-pass.json"
        if not path.exists():
            self.skipTest("Private live diagnostics are not available")
        report = json.loads(path.read_text())
        # The failure report is historical OCR evidence, NOT corrected pixels.
        self.assertEqual(report["claim_attempts"], 0)
        self.assertTrue(all(c["status"] != "claimable" for entry in report["tasks"].values()
                            for c in entry["before"]["cards"]))
        device = PassDevice(task_tabs=[])
        result, device = self.run_replay(device=device)
        self.assertTrue(result["ok"], result["reason"])
        self.assertTrue(result["exhausted"])
        self.assertEqual(result["claim_attempts"], 1)
        self.assertEqual(device.taps.count(battle_pass.CLAIM), 1)
        self.assertEqual(len(result["pending"]), 3)

    def test_persistent_reward_receipt_is_not_blindly_dismissed_or_success(self):
        result, device = self.run_replay(device=PassDevice(receipt=True))
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "receipt_unhandled")
        self.assertTrue(result["tasks"]["weekly"]["claim_verified"])
        self.assertFalse(result["rewards"]["claim_verified"])
        self.assertEqual(device.taps[-1], battle_pass.CLAIM)
        self.assertNotIn(battle_pass.CLOSE, device.taps)

    def test_verified_receipt_is_dismissed_once_then_exhaustion_is_checked(self):
        result, device = self.run_replay(device=PassDevice(receipt=True, receipt_supported=True))
        self.assertTrue(result["ok"], result["reason"])
        self.assertTrue(result["rewards"]["claim_verified"])
        self.assertEqual(device.taps.count(battle_pass.RECEIPT_DISMISS), 1)
        self.assertEqual(device.taps[-2:], [battle_pass.RECEIPT_DISMISS, battle_pass.CLOSE])
        action = next(a for a in result["evidence"]["actions"] if a["name"] == "dismiss_reward_receipt")
        states = result["evidence"]["states"]
        index = action["source_state_index"]
        self.assertEqual(states[index]["page"], "reward_receipt")
        self.assertEqual(states[index - 1]["page"], "reward_receipt")
        self.assertEqual(result["rewards"]["after"]["claim_button"], "disabled")

    def test_receipt_without_exhaustion_never_proves_reward_claim(self):
        for state in ("enabled", "unknown", "not_visible"):
            result, device = self.run_replay(device=PassDevice(
                receipt=True, receipt_supported=True, reward_after=state))
            self.assertFalse(result["ok"])
            self.assertFalse(result["rewards"]["claim_verified"])
            self.assertEqual(result["reason"], "reward_claim_unverified")
            self.assertEqual(device.taps.count(battle_pass.RECEIPT_DISMISS), 1)
            self.assertNotIn(battle_pass.CLOSE, device.taps)

    def test_persistent_verified_receipt_dismissal_is_not_retried(self):
        result, device = self.run_replay(device=PassDevice(
            receipt=True, receipt_supported=True, receipt_stuck=True))
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "receipt_not_dismissed")
        self.assertEqual(device.taps.count(battle_pass.RECEIPT_DISMISS), 1)
        self.assertFalse(result["rewards"]["claim_verified"])

    def test_receipt_dismissal_transport_error_is_sanitized_and_not_retried(self):
        class FailedDismiss(PassDevice):
            def tap(self, x, y):
                if (x, y) == battle_pass.RECEIPT_DISMISS:
                    self.taps.append((x, y))
                    raise TimeoutError("private transport text")
                super().tap(x, y)

        result, device = self.run_replay(device=FailedDismiss(receipt=True, receipt_supported=True))
        self.assertEqual(result["reason"], "tap_error")
        self.assertEqual(device.taps.count(battle_pass.RECEIPT_DISMISS), 1)
        self.assertFalse(result["rewards"]["claim_verified"])
        self.assertNotIn("private transport text", json.dumps(result))

    def test_receipt_dismissal_requires_two_supported_frames_and_post_claim_context(self):
        supported = observation("reward_receipt", close_visible=False, dismissal_supported=True,
                                receipt_kind="obtained_blank_close")
        unsupported = observation("reward_receipt", close_visible=False, dismissal_supported=False)
        device = Replay([unsupported, supported] * (battle_pass._POLLS // 2))
        run = battle_pass._Run(device, lambda _: None, True, False)
        with (patch.object(battle_pass, "detect_battle_pass", side_effect=lambda frame: frame),
              self.assertRaisesRegex(battle_pass._Stop, "receipt_unhandled")):
            run.wait("rewards_after", {"battle_pass_rewards"}, transient={"reward_receipt"})
        self.assertEqual(device.taps, [])
        device = Replay([supported] * 2)
        with patch.object(battle_pass, "detect_battle_pass", side_effect=lambda frame: frame):
            result = battle_pass.run_battle_pass(device, claim=False, sleep=lambda _: None)
        self.assertEqual(result["reason"], "unexpected_page")
        self.assertEqual(device.taps, [])

    def test_task_receipt_still_requires_verified_task_page(self):
        before = observation("battle_pass_tasks")
        receipt = observation("reward_receipt", close_visible=False, dismissal_supported=True,
                              receipt_kind="obtained_blank_close")
        after = observation("battle_pass_tasks", claim_button="not_visible", cards=[
            {"title": "remaining", "status": "in_progress", "progress": [1, 3]}])
        device = Replay([receipt] * 2 + [after] * 2)
        run = battle_pass._Run(device, lambda _: None, True, False)
        with patch.object(battle_pass, "detect_battle_pass", side_effect=lambda frame: frame):
            run.tasks(before, True)
        self.assertTrue(run.result["tasks"]["weekly"]["claim_verified"])
        self.assertEqual(device.taps, [battle_pass.CLAIM, battle_pass.RECEIPT_DISMISS])

    def test_receipt_glyph_assets_require_both_visible_verified_labels(self):
        path = STORE / "captures/weekly_reward_verify_1796066116068.json"
        if not path.exists():
            self.skipTest("Private immutable receipt is not available")
        try:
            verify_models()
        except OCRUnavailableError as exc:
            self.skipTest(str(exc))
        meta = json.loads(path.read_text())
        with Image.open(STORE / meta["original"]) as raw:
            frame = np.asarray(raw.convert("RGB"))
        for name in ("receipt_title", "receipt_close_prompt"):
            self.assertTrue(battle_pass._label(frame, name))
            self.assertFalse(battle_pass._label((frame * 0.5).astype(np.uint8), name))
            hidden = frame.copy()
            left, top, right, bottom = battle_pass._templates()[name]["box"]
            hidden[top:bottom, left:right] = 0
            with patch.object(battle_pass, "detect_rewards", return_value={"page": "unknown"}):
                self.assertFalse(battle_pass.detect_battle_pass(hidden).get("dismissal_supported", False))
        with patch.object(battle_pass, "_line", return_value="different text"):
            self.assertFalse(battle_pass._label(frame, "receipt_title"))

    def test_unknown_reward_control_before_claim_is_not_exhausted(self):
        result, device = self.run_replay(device=PassDevice(pending=False, reward_after="unknown"))
        self.assertEqual(result["reason"], "reward_claim_control_unconfirmed")
        self.assertFalse(result["exhausted"])
        self.assertNotIn(battle_pass.CLAIM, device.taps)
        self.assertNotIn(battle_pass.CLOSE, device.taps)

    def test_ocr_failure_is_not_a_missing_button_and_red_notice_conflicts_with_disabled(self):
        blank = np.zeros((720, 1280, 3), dtype=np.uint8)
        with (patch.object(battle_pass, "_line", return_value=None),
              patch.object(battle_pass, "_match", return_value=False)):
            self.assertEqual(battle_pass._claim_button(blank), "unknown")
        with (patch.object(battle_pass, "_line", return_value="已领取"),
              patch.object(battle_pass, "_match", return_value=True)):
            self.assertEqual(battle_pass._claim_button(blank), "unknown")

    def test_three_positive_nonclaimable_cards_prove_no_current_task_claim(self):
        cards = [{"title": "consume", "status": "in_progress", "progress": [60, 100]},
                 {"title": "login", "status": "claimed", "progress": None},
                 {"title": "activity", "status": "claimed", "progress": None}]
        blank = np.zeros((720, 1280, 3), dtype=np.uint8)
        with (patch.object(battle_pass, "_line", return_value=None),
              patch.object(battle_pass, "_match", return_value=False)):
            self.assertEqual(battle_pass._claim_button(blank, cards=cards), "not_visible")
            invalid = [cards[:2], [{**cards[0], "progress": None}, *cards[1:]],
                       [{**cards[0], "progress": [100, 100]}, *cards[1:]],
                       [{**cards[0], "status": "claimable"}, *cards[1:]]]
            for value in invalid:
                self.assertEqual(battle_pass._claim_button(blank, cards=value), "unknown")
        with (patch.object(battle_pass, "_line", return_value="一键领取"),
              patch.object(battle_pass, "_match", return_value=False)):
            self.assertEqual(battle_pass._claim_button(blank, cards=cards), "unknown")

    def test_claim_notice_ignores_nonred_background_pixels(self):
        path = STORE / "captures/pass_rewards_1796061895758.json"
        if not path.exists():
            self.skipTest("Private immutable reward frame is not available")
        meta = json.loads(path.read_text())
        with Image.open(STORE / meta["original"]) as raw:
            source = np.asarray(raw.convert("RGB"))
        spec = battle_pass._templates()["rewards_claim_notice"]
        left, top, right, bottom = spec["box"]
        r, g, b = source[top:bottom, left:right].astype(np.int16).transpose(2, 0, 1)
        red = (r > 150) & (r > g + 40) & (r > b + 40)
        for background in (0, 80, 230):
            modified = source.copy()
            modified[top:bottom, left:right][~red] = background
            self.assertTrue(battle_pass._match(modified, "rewards_claim_notice"))
        self.assertFalse(battle_pass._match((source * 0.4).astype(np.uint8), "rewards_claim_notice"))
    def test_invalid_options_fail_before_device_access(self):
        device = Replay([])
        for options in ({"claim": 1}, {"return_world": "yes"}):
            with self.assertRaises(ValueError):
                battle_pass.run_battle_pass(device, **options)
        self.assertEqual(device.taps, [])

    def test_captured_in_progress_label_is_not_an_unknown_claim(self):
        path = STORE / "captures/battle_pass_daily_after_claim_1796074666816.json"
        if not path.exists():
            self.skipTest("Private capture unavailable")
        try:
            verify_models()
        except OCRUnavailableError as exc:
            self.skipTest(str(exc))
        meta = json.loads(path.read_text())
        with Image.open(STORE / meta["original"]) as raw:
            frame = np.asarray(raw.convert("RGB"))
        observed = battle_pass.detect_battle_pass(frame)
        self.assertTrue(observed["ledger_verified"], observed)
        self.assertEqual(observed["cards"][2]["status"], "in_progress")
        self.assertEqual(observed["cards"][2]["progress"], [0, 1])

    def test_captured_reward_replacement_is_positive_exhaustion(self):
        path = STORE / "captures/battle_pass_rewards_exhausted_1796087556159.json"
        if not path.exists():
            self.skipTest("Private capture unavailable")
        meta = json.loads(path.read_text())
        with Image.open(STORE / meta["original"]) as raw:
            frame = np.asarray(raw.convert("RGB"))
        observed = battle_pass.detect_battle_pass(frame)
        self.assertEqual(observed["page"], "battle_pass_rewards")
        self.assertEqual(observed["claim_button"], "disabled")


    def test_supported_shared_receipt_retains_dismissal_contract(self):
        path = STORE / "captures/post_farming_pass_1796092851219.json"
        if not path.exists():
            self.skipTest("Private capture unavailable")
        meta = json.loads(path.read_text())
        with Image.open(STORE / meta["original"]) as raw:
            frame = np.asarray(raw.convert("RGB"))
        with patch.object(battle_pass, "_label", return_value=False):
            observed = battle_pass.detect_battle_pass(frame)
        self.assertEqual(observed["page"], "reward_receipt")
        self.assertTrue(observed["dismissal_supported"])
        self.assertEqual(observed["receipt_kind"], "obtained_blank_close")


if __name__ == "__main__":
    unittest.main()
