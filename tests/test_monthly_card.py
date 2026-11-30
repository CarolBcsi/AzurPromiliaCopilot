"""Offline controller contracts, not fabricated positive screenshot fixtures."""

import hashlib
import io
import json
import os
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from module import monthly_card as monthly
from module.ocr import OCRUnavailableError, verify_models

ROOT = Path(__file__).resolve().parents[1]
STORE = Path(os.environ.get("APC_CAPTURE_STORE", ROOT.parent / "state/script-assets"))
TEST_TIME = datetime.fromisoformat("2026-12-01T03:00:00+08:00").timestamp()


def state(page, **changes):
    """Mock decisions only. These coordinates are NOT game anchors."""
    value = {"page": page, "reason": "mock_contract",
             "identity_verified": page in monthly._PAGES,
             "layout_verified": page in monthly._PAGES,
             "claim_button": "enabled" if page == "monthly_card" else "unknown",
             "claim_box": [100, 100, 140, 120] if page == "monthly_card" else None,
             "received": page == "monthly_card_received", "dismiss_box": None}
    return {**value, **changes}


class Replay:
    serial = "offline"

    def __init__(self, frames=()):
        self.frames = iter(frames)
        self.taps = []
        self.screenshots = 0

    def screenshot(self):
        self.screenshots += 1
        frame = next(self.frames)
        if isinstance(frame, Exception):
            raise frame
        return frame

    def tap(self, x, y):
        self.taps.append((x, y))


class ResetTests(unittest.TestCase):
    def test_strict_next_shanghai_four_am(self):
        cases = (
            ("2026-12-01T03:59:59.999999+08:00", "2026-12-01T04:00:00+08:00"),
            ("2026-12-01T04:00:00+08:00", "2026-12-02T04:00:00+08:00"),
            ("2026-12-01T04:00:01+08:00", "2026-12-02T04:00:00+08:00"),
            ("2026-12-31T23:59:59+08:00", "2027-01-01T04:00:00+08:00"),
            ("2028-02-28T04:00:00+08:00", "2028-02-29T04:00:00+08:00"),
            ("2028-02-29T04:00:00+08:00", "2028-03-01T04:00:00+08:00"),
            ("2026-11-30T19:59:59+00:00", "2026-12-01T04:00:00+08:00"),
            ("2026-12-01T05:00:00+09:00", "2026-12-02T04:00:00+08:00"),
        )
        for instant, expected in cases:
            with self.subTest(instant=instant):
                self.assertEqual(monthly.next_monthly_reset(
                    datetime.fromisoformat(instant).timestamp()), expected)


class ContractTests(unittest.TestCase):
    def run_replay(self, frames=(), observed_frame=None, device=None, clock=None, routine=False):
        device = device or Replay(frames)
        runner = monthly.run_monthly_card if routine else monthly.handle_monthly_card
        with patch.object(monthly, "detect_monthly_card", side_effect=lambda frame: frame):
            result = runner(
                device, observed_frame, clock=clock or (lambda: TEST_TIME), sleep=lambda _: None)
        json.dumps(result, allow_nan=False)
        self.assertLessEqual(len(device.taps), 2)
        self.assertLessEqual(device.screenshots, 1 + 4 * monthly._POLLS)
        self.assertEqual(result["completed"], result["verified"])
        for action in result["evidence"]["actions"]:
            index = action["source_state_index"]
            self.assertGreaterEqual(index, 1)
            states = result["evidence"]["states"]
            self.assertTrue(monthly._same_state(states[index], states[index - 1]))
        return result, device

    def test_nonmonthly_observed_frame_is_a_true_noop(self):
        for page in ("unknown", "world", "main_menu", "title", "orders", "reward_receipt"):
            with self.subTest(page=page):
                result, device = self.run_replay(observed_frame=state(page))
                self.assertEqual(device.screenshots, 0)
                self.assertEqual(device.taps, [])
                self.assertFalse(result["handled"])
                self.assertTrue(result["ok"])
                self.assertFalse(result["completed"])
                self.assertFalse(result["verified"])
                self.assertEqual(result["nextreset"], "2026-12-01T04:00:00+08:00")

    def test_no_observed_frame_takes_exactly_one_nonmonthly_screenshot(self):
        result, device = self.run_replay([state("world")])
        self.assertTrue(result["ok"])
        self.assertEqual(device.screenshots, 1)
        self.assertEqual(device.taps, [])

    def test_routine_confirmed_world_completes_check_without_claim(self):
        result, device = self.run_replay([state("world")] * 2, routine=True)
        self.assertTrue(result["ok"])
        self.assertTrue(result["completed"])
        self.assertTrue(result["verified"])
        self.assertTrue(result["absence_verified"])
        self.assertFalse(result["handled"])
        self.assertFalse(result["receipt_verified"])
        self.assertFalse(result["claimed_this_run"])
        self.assertEqual(result["reason"], "no_monthly_popup")
        self.assertEqual(result["final_page"], "world")
        self.assertEqual(device.screenshots, 2)
        self.assertEqual(device.taps, [])

    def test_routine_supplied_world_still_requires_fresh_frame(self):
        result, device = self.run_replay(
            [state("world")], observed_frame=state("world"), routine=True)
        self.assertTrue(result["absence_verified"])
        self.assertEqual(device.screenshots, 1)
        self.assertEqual(device.taps, [])

    def test_routine_unknown_title_menu_and_generic_receipt_never_prove_absence(self):
        for page in ("unknown", "title", "main_menu", "orders", "reward_receipt"):
            result, device = self.run_replay([state(page)], routine=True)
            self.assertFalse(result["ok"])
            self.assertFalse(result["completed"])
            self.assertFalse(result["absence_verified"])
            self.assertEqual(result["reason"], "monthly_entry_unconfirmed")
            self.assertEqual(device.taps, [])

    def test_routine_world_followed_by_transition_is_not_absence(self):
        result, device = self.run_replay(
            [state("world")] + [state("unknown")] * monthly._POLLS, routine=True)
        self.assertFalse(result["completed"])
        self.assertEqual(result["reason"], "absence_unconfirmed")
        self.assertEqual(device.taps, [])

    def test_routine_late_popup_replaces_absence_check(self):
        frames = ([state("world")] + [state("monthly_card")] * 2
                  + [state("monthly_card_received")] * 2 + [state("world")] * 2)
        result, device = self.run_replay(frames, routine=True)
        self.assertTrue(result["handled"])
        self.assertTrue(result["receipt_verified"])
        self.assertTrue(result["claimed_this_run"])
        self.assertFalse(result["absence_verified"])
        self.assertTrue(result["ok"])
        self.assertEqual(device.taps, [(120, 110)])

    def test_identity_and_layout_are_both_required(self):
        for changes in ({"identity_verified": False}, {"layout_verified": False},
                        {"layout_verified": "yes"}):
            result, device = self.run_replay(observed_frame=state("monthly_card", **changes))
            self.assertFalse(result["handled"])
            self.assertEqual(device.taps, [])
            self.assertEqual(device.screenshots, 0)

    def test_confirm_claim_receipt_auto_exit_contract(self):
        frames = ([state("monthly_card")] * 2 + [state("monthly_card_received")] * 2
                  + [state("world")] * 2)
        result, device = self.run_replay(frames)
        self.assertTrue(result["handled"])
        self.assertTrue(result["ok"])
        self.assertTrue(result["completed"])
        self.assertTrue(result["receipt_verified"])
        self.assertTrue(result["claimed_this_run"])
        self.assertEqual(result["final_page"], "world")
        self.assertEqual(device.taps, [(120, 110)])

    def test_receipt_only_entry_never_claims_again(self):
        receipt = state("monthly_card_received", dismiss_box=[200, 200, 240, 220])
        result, device = self.run_replay([receipt] * 2 + [state("world")] * 2)
        self.assertTrue(result["completed"])
        self.assertTrue(result["ok"])
        self.assertTrue(result["receipt_verified"])
        self.assertFalse(result["claimed_this_run"])
        self.assertEqual(device.taps, [(220, 210)])

    def test_claim_then_receipt_dismissal_uses_distinct_confirmed_controls(self):
        receipt = state("monthly_card_received", dismiss_box=[200, 200, 240, 220])
        result, device = self.run_replay(
            [state("monthly_card")] * 2 + [receipt] * 2 + [state("world")] * 2)
        self.assertTrue(result["ok"])
        self.assertEqual(device.taps, [(120, 110), (220, 210)])
        self.assertEqual([action["name"] for action in result["evidence"]["actions"]],
                         ["claim", "dismiss_receipt"])

    def test_supplied_claim_frame_still_needs_a_fresh_confirmation(self):
        result, device = self.run_replay(
            [state("world")] * monthly._POLLS, observed_frame=state("monthly_card"))
        self.assertFalse(result["ok"])
        self.assertEqual(device.taps, [])
        self.assertEqual(result["reason"], "confirm_unconfirmed")

    def test_changing_control_box_is_not_stable_confirmation(self):
        frames = [state("monthly_card", claim_box=[100 + i, 100, 140 + i, 120])
                  for i in range(1, monthly._POLLS + 1)]
        result, device = self.run_replay(frames, observed_frame=state("monthly_card"))
        self.assertEqual(device.taps, [])
        self.assertEqual(result["reason"], "confirm_unconfirmed")

    def test_diagnostic_score_change_does_not_change_control_identity(self):
        frames = ([state("monthly_card", confidence=0.97),
                   state("monthly_card", confidence=0.98)]
                  + [state("monthly_card_received")] * 2 + [state("world")] * 2)
        result, device = self.run_replay(frames)
        self.assertTrue(result["ok"])
        self.assertEqual(device.taps, [(120, 110)])

    def test_disappearance_or_generic_reward_is_not_receipt(self):
        for after in ("world", "unknown", "reward_receipt", "monthly_card"):
            frames = [state("monthly_card")] * 2 + [state(after)] * monthly._POLLS
            result, device = self.run_replay(frames)
            self.assertTrue(result["handled"])
            self.assertFalse(result["ok"])
            self.assertFalse(result["completed"])
            self.assertEqual(result["reason"], "receipt_unconfirmed")
            self.assertEqual(device.taps, [(120, 110)])

    def test_single_receipt_frame_is_not_proof(self):
        frames = ([state("monthly_card")] * 2 + [state("monthly_card_received")]
                  + [state("world")] * (monthly._POLLS - 1))
        result, _ = self.run_replay(frames)
        self.assertFalse(result["verified"])

    def test_receipt_requires_monthly_identity_layout_and_received_proof(self):
        for changes in ({"identity_verified": False}, {"layout_verified": False},
                        {"received": False}, {"received": "yes"}):
            frames = ([state("monthly_card")] * 2
                      + [state("monthly_card_received", **changes)] * monthly._POLLS)
            result, device = self.run_replay(frames)
            self.assertFalse(result["completed"])
            self.assertEqual(device.taps, [(120, 110)])

    def test_unstable_initial_evidence_never_taps(self):
        frames = [state("unknown"), state("monthly_card")] * monthly._POLLS
        result, device = self.run_replay(frames, observed_frame=state("monthly_card"))
        self.assertTrue(result["handled"])
        self.assertEqual(device.taps, [])
        self.assertEqual(result["reason"], "confirm_unconfirmed")

    def test_disabled_missing_or_conflicting_claim_has_no_input(self):
        for changes in ({"claim_button": "disabled"}, {"claim_button": "unknown"},
                        {"claim_box": None}, {"received": True}):
            result, device = self.run_replay([state("monthly_card", **changes)] * 2)
            self.assertFalse(result["ok"])
            self.assertEqual(device.taps, [])

    def test_invalid_claim_coordinates_have_no_input(self):
        for box in ([], [0, 0, 1281, 720], [10, 10, 10, 20],
                    [False, 0, 30, 30], [0.0, 0, 30, 30], [-1, 0, 30, 30]):
            result, device = self.run_replay([state("monthly_card", claim_box=box)] * 2)
            self.assertEqual(result["reason"], "claim_control_unconfirmed")
            self.assertEqual(device.taps, [])

    def test_failed_transport_never_retries_or_leaks_exception(self):
        device = Replay([state("monthly_card")] * 2)
        device.tap = Mock(side_effect=TimeoutError("private account output"))
        result, _ = self.run_replay(device=device)
        device.tap.assert_called_once_with(120, 110)
        self.assertEqual(result["reason"], "tap_error")
        self.assertEqual(result["evidence"]["actions"][0]["outcome"], "unconfirmed")
        self.assertNotIn("private account output", json.dumps(result))
        self.assertFalse(result["verified"])

    def test_screenshot_failure_is_not_absence(self):
        result, device = self.run_replay([OSError("private output")])
        self.assertFalse(result["ok"])
        self.assertFalse(result["handled"])
        self.assertEqual(result["reason"], "screenshot_error")
        self.assertNotIn("private output", json.dumps(result))
        self.assertEqual(device.taps, [])

    def test_detector_failure_stops_and_sanitizes(self):
        device = Replay([object()])
        with patch.object(monthly, "detect_monthly_card", side_effect=ValueError("private OCR")):
            result = monthly.handle_monthly_card(device, clock=lambda: TEST_TIME)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "detection_error")
        self.assertNotIn("private OCR", json.dumps(result))
        self.assertEqual(device.taps, [])

    def test_failed_dismissal_preserves_receipt_proof_but_blocks_continuation(self):
        receipt = state("monthly_card_received", dismiss_box=[200, 200, 240, 220])
        device = Replay([receipt] * 2)
        device.tap = Mock(side_effect=TimeoutError("private transport output"))
        result, _ = self.run_replay(device=device)
        self.assertTrue(result["verified"])
        self.assertFalse(result["ok"])
        self.assertTrue(result["human_takeover"])
        device.tap.assert_called_once_with(220, 210)

    def test_invalid_observed_frame_is_not_successful_noop(self):
        result, device = self.run_replay(observed_frame=state("unknown", reason="invalid_rgb"))
        self.assertEqual(result["reason"], "invalid_rgb")
        self.assertFalse(result["ok"])
        self.assertEqual(device.screenshots, 0)

    def test_receipt_proof_does_not_authorize_uncaptured_dismissal(self):
        frames = [state("monthly_card_received")] * (2 + monthly._POLLS)
        result, device = self.run_replay(frames)
        self.assertTrue(result["completed"])
        self.assertTrue(result["verified"])
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "exit_unconfirmed")
        self.assertEqual(device.taps, [])

    def test_signin_continuation_retains_receipt_without_claiming_signin(self):
        receipt = state("monthly_card_received", dismiss_box=[620, 620, 660, 660])
        signin = state("sign_in", continuation_verified=True)
        result, device = self.run_replay([receipt] * 2 + [signin] * 2)
        self.assertTrue(result["ok"])
        self.assertTrue(result["completed"])
        self.assertTrue(result["verified"])
        self.assertTrue(result["receipt_verified"])
        self.assertTrue(result["dismissal_verified"])
        self.assertTrue(result["pending_startup_continuation"])
        self.assertEqual(result["final_page"], "sign_in")
        self.assertEqual(device.taps, [(640, 640)])

    def test_boundary_crossing_invalidates_claim_authorization(self):
        after = datetime.fromisoformat("2026-12-01T04:00:00+08:00").timestamp()
        clock = Mock(side_effect=[TEST_TIME, after, after])
        result, device = self.run_replay([state("monthly_card")] * 2, clock=clock)
        self.assertEqual(result["reason"], "reset_boundary_crossed")
        self.assertEqual(result["nextreset"], "2026-12-02T04:00:00+08:00")
        self.assertEqual(device.taps, [])


class DetectionTests(unittest.TestCase):
    def test_invalid_input_never_classifies(self):
        with patch.object(monthly, "classify") as classify:
            for frame in (None, np.zeros((720, 1280), np.uint8),
                          np.zeros((1280, 720, 3), np.uint8),
                          np.zeros((720, 1280, 3), np.float32)):
                self.assertEqual(monthly.detect_monthly_card(frame)["reason"], "invalid_rgb")
        classify.assert_not_called()

    def test_blank_and_noise_are_not_monthly_evidence(self):
        rng = np.random.default_rng(42)
        for frame in (np.zeros((720, 1280, 3), np.uint8),
                      np.full((720, 1280, 3), 255, np.uint8),
                      rng.integers(0, 256, (720, 1280, 3), dtype=np.uint8)):
            result = monthly.detect_monthly_card(frame)
            self.assertFalse(monthly._monthly(result))
            self.assertFalse(result["received"])
            self.assertIsNone(result["claim_box"])


class StartupIntegrationTests(unittest.TestCase):
    def setUp(self):
        from module.main import Scheduler

        self.scheduler = SimpleNamespace(
            device=Mock(), _check_stop=Mock(), _checked=Scheduler._checked,
            config=SimpleNamespace(task="DailyRoutine", RoutineSettings=SimpleNamespace(MonthlyCard=True),
                                   routine_startup_results=[], routine_checkpoint=Mock()))
        self.scheduler.GotoMain = lambda **kwargs: Scheduler.GotoMain(self.scheduler, **kwargs)
        self.scheduler.device.foreground_package.return_value = "com.manjuu.promilia"
        self.scheduler.device.screenshot.return_value = "offline_frame"
        self.startup = lambda: Scheduler._routine_startup(self.scheduler)

    @staticmethod
    def receipt(**changes):
        return {"ok": True, "handled": True, "completed": True, "verified": True,
                "receipt_verified": True, "claimed_this_run": True, "final_page": "world",
                "evidence": {"states": [{"page": "monthly_card_received"}]}, **changes}

    @staticmethod
    def signin_receipt(**changes):
        return {"task": "daily_sign_in", "ok": True, "handled": True, "completed": True,
                "verified": True, "final_page": "world", "claim_day": 5,
                "evidence": {"states": [{"page": "sign_in", "claimed_prefix": 5}]}, **changes}

    def test_monthly_then_signin_uses_one_helper_and_separate_checkpoints(self):
        self.scheduler.config.RoutineSettings.SignIn = True
        self.scheduler.device.foreground_package.return_value = "com.android.launcher3"
        self.scheduler.device.screenshot.side_effect = ["monthly_frame", "signin_frame", "world_frame"]
        monthly_receipt = self.receipt(final_page="sign_in", pending_startup_continuation=True,
                                       dismissal_verified=True)
        noop = {"ok": True, "handled": False}

        def world(device):
            device.launch_game()
            self.assertEqual(device.screenshot(), "world_frame")
            return {"ok": True, "final_page": "world"}

        with patch.object(monthly, "handle_monthly_card", side_effect=[monthly_receipt, noop]) as handle, \
                patch("module.rewards.handle_login_signin", return_value=self.signin_receipt()) as signin, \
                patch("module.lifecycle.ensure_world", side_effect=world):
            result = self.startup()
        self.assertEqual(handle.call_count, 2)
        self.assertTrue(handle.call_args_list[0].kwargs["login_context"])
        signin.assert_called_once_with(self.scheduler.device, observed_frame="signin_frame")
        self.assertEqual(result["monthly_card"]["final_page"], "sign_in")
        self.assertEqual(result["sign_in"]["final_page"], "world")
        saved = self.scheduler.config.routine_startup_results
        self.assertEqual([row["task"] for row in saved], ["monthly_card", "sign_in"])
        self.assertEqual(saved[0]["evidence"]["post_popup_page"], "sign_in")
        self.assertEqual(saved[0]["evidence"]["final_page"], "world")
        self.assertFalse(saved[0]["evidence"]["pending_startup_continuation"])

    def test_signin_without_monthly_uses_login_helper_not_daily_navigation(self):
        self.scheduler.config.RoutineSettings.MonthlyCard = False
        self.scheduler.config.RoutineSettings.SignIn = True
        self.scheduler.device.screenshot.side_effect = ["signin_frame", "world_frame"]
        with patch.object(monthly, "handle_monthly_card") as handle, \
                patch("module.rewards.handle_login_signin", return_value=self.signin_receipt()) as signin, \
                patch("module.rewards.run_daily_sign_in") as daily, \
                patch("module.recovery.detect_recovery", return_value={"page": "world"}), \
                patch("module.lifecycle.ensure_world", return_value={"ok": True, "final_page": "world"}):
            result = self.startup()
        handle.assert_not_called()
        daily.assert_not_called()
        signin.assert_called_once_with(self.scheduler.device, observed_frame="signin_frame")
        self.assertNotIn("monthly_card", result)
        self.assertEqual([row["task"] for row in self.scheduler.config.routine_startup_results], ["sign_in"])

    def test_signin_failure_preserves_monthly_receipt_and_never_reenters_claim(self):
        from alasio.base.exception import RequestHumanTakeover

        self.scheduler.config.RoutineSettings.SignIn = True
        self.scheduler.device.screenshot.side_effect = ["monthly_frame", "signin_frame"]
        receipt = self.receipt(final_page="sign_in", pending_startup_continuation=True,
                               dismissal_verified=True)
        with patch.object(monthly, "handle_monthly_card", side_effect=[receipt, {"ok": True, "handled": False}]), \
                patch.object(monthly, "run_monthly_card") as rerun, \
                patch("module.rewards.handle_login_signin", return_value=self.signin_receipt(
                    ok=False, completed=False, final_page="sign_in")) as signin, \
                self.assertRaises(RequestHumanTakeover) as error:
            self.startup()
        failure = json.loads(str(error.exception))
        self.assertTrue(failure["monthly_card"]["receipt_verified"])
        self.assertTrue(failure["monthly_card"]["completed"])
        self.assertFalse(failure["sign_in"]["ok"])
        signin.assert_called_once()
        rerun.assert_not_called()

    def test_signin_known_next_page_hands_off_to_router_without_lifecycle_timeout(self):
        self.scheduler.config.RoutineSettings.MonthlyCard = False
        self.scheduler.config.RoutineSettings.SignIn = True
        self.scheduler.device.foreground_package.return_value = "com.android.launcher3"
        self.scheduler.device.screenshot.side_effect = ["signin_frame", "events_frame"]
        receipt = self.signin_receipt(final_page="events", needs_continuation=True)

        def world(device):
            device.screenshot()
            self.fail("Known continuation must leave the lifecycle wait loop")

        with patch("module.rewards.handle_login_signin", side_effect=[receipt, {"ok": True, "handled": False}]), \
                patch("module.lifecycle.ensure_world", side_effect=world), \
                patch("module.recovery.recover_to_world", return_value={"ok": True, "final_page": "world"}) as recover:
            result = self.startup()
        recover.assert_called_once_with(self.scheduler.device)
        self.assertEqual(result["final_page"], "world")
        saved = self.scheduler.config.routine_startup_results[0]["evidence"]
        self.assertEqual(saved["post_popup_page"], "events")
        self.assertEqual(saved["final_page"], "world")

    def test_deferred_signin_can_clear_startup_without_false_completion(self):
        self.scheduler.config.RoutineSettings.MonthlyCard = False
        self.scheduler.config.RoutineSettings.SignIn = True
        receipt = self.signin_receipt(completed=False, status="deferred_until_reset")
        with patch("module.rewards.handle_login_signin", return_value=receipt), \
                patch("module.recovery.detect_recovery", return_value={"page": "world"}), \
                patch("module.lifecycle.ensure_world", return_value={"ok": True, "final_page": "world"}):
            result = self.startup()
        self.assertTrue(result["ok"])
        self.assertFalse(result["sign_in"]["completed"])
        self.scheduler.config.routine_checkpoint.assert_not_called()

    def test_existing_monthly_popup_handled_before_generic_recovery(self):
        receipt = self.receipt()
        with patch.object(monthly, "handle_monthly_card", return_value=receipt) as handle, \
                patch("module.recovery.detect_recovery", return_value={"page": "world"}) as detect, \
                patch("module.recovery.recover_to_world") as recover, \
                patch("module.lifecycle.ensure_world", return_value={"ok": True, "final_page": "world"}) as world:
            result = self.startup()
        handle.assert_called_once_with(self.scheduler.device, observed_frame="offline_frame", login_context=False)
        self.assertEqual(self.scheduler.device.screenshot.call_count, 2)
        detect.assert_called_once_with("offline_frame")
        recover.assert_not_called()
        self.assertIs(world.call_args.args[0]._device, self.scheduler.device)
        self.assertIs(result["monthly_card"], receipt)
        self.scheduler.config.routine_checkpoint.assert_called_once()

    def test_new_popup_processed_by_lifecycle_callback_without_timeout(self):
        receipt = self.receipt()
        self.scheduler.device.foreground_package.return_value = "com.android.launcher3"

        self.scheduler.device.screenshot.side_effect = ["new_monthly_frame", "world_frame"]

        def world(device):
            self.assertEqual(device.screenshot(), "world_frame")
            return {"ok": True, "final_page": "world", "elapsed_s": 3}

        with patch.object(monthly, "handle_monthly_card", return_value=receipt) as handle, \
                patch("module.lifecycle.ensure_world", side_effect=world):
            result = self.startup()
        handle.assert_called_once_with(self.scheduler.device, observed_frame="new_monthly_frame", login_context=False)
        self.assertEqual(result["elapsed_s"], 3)
        self.assertIs(result["monthly_card"], receipt)
        self.scheduler.config.routine_checkpoint.assert_called_once()

    def test_lifecycle_callback_failure_does_not_resend_or_return_stale_frame(self):
        from alasio.base.exception import RequestHumanTakeover

        self.scheduler.device.foreground_package.return_value = "com.android.launcher3"

        def world(device):
            with self.assertRaisesRegex(RuntimeError, "monthly_popup_failed"):
                device.screenshot()
            return {"ok": False, "reason": "screenshot_error", "final_page": "unknown"}

        with patch.object(monthly, "handle_monthly_card", return_value=self.receipt(ok=False)) as handle, \
                patch.object(monthly, "run_monthly_card") as run, \
                patch("module.lifecycle.ensure_world", side_effect=world), \
                self.assertRaises(RequestHumanTakeover):
            self.startup()
        handle.assert_called_once()
        run.assert_not_called()
        self.assertEqual(self.scheduler.device.screenshot.call_count, 1)
        self.scheduler.config.routine_checkpoint.assert_not_called()

    def test_callback_proxy_keeps_adapter_focus_and_input_guards(self):
        self.scheduler.device.foreground_package.return_value = "com.android.launcher3"

        def world(device):
            self.assertIs(device.foreground_package, self.scheduler.device.foreground_package)
            self.scheduler.device.tap.side_effect = RuntimeError("focus guard")
            self.scheduler.device.launch_game.side_effect = RuntimeError("launch guard")
            with self.assertRaisesRegex(RuntimeError, "focus guard"):
                device.tap(10, 10)
            with self.assertRaisesRegex(RuntimeError, "launch guard"):
                device.launch_game()
            return {"ok": True, "final_page": "world"}

        with patch("module.lifecycle.ensure_world", side_effect=world):
            self.startup()
        self.scheduler.device.tap.assert_called_once_with(10, 10)
        self.scheduler.device.launch_game.assert_called_once()

    def test_successful_launch_provides_context_to_following_frames(self):
        self.scheduler.device.foreground_package.return_value = "com.android.launcher3"

        def world(device):
            device.launch_game()
            device.screenshot()
            return {"ok": True, "final_page": "world"}

        with patch.object(monthly, "handle_monthly_card", return_value=self.receipt()) as handle, \
                patch("module.lifecycle.ensure_world", side_effect=world):
            result = self.startup()
        self.assertTrue(handle.call_args.kwargs["login_context"])
        self.assertEqual(result["startup_login_context"], "launch_game")

    def test_confirmed_title_entry_provides_context_without_relaunch(self):
        self.scheduler.device.foreground_package.return_value = "com.android.launcher3"
        self.scheduler.device.screenshot.side_effect = ["title_frame", "bundle_frame", "world_frame"]

        def world(device):
            device.screenshot()
            device.tap(640, 555)
            device.screenshot()
            return {"ok": True, "final_page": "world"}

        noop = {"ok": True, "handled": False}
        with patch.object(monthly, "handle_monthly_card", side_effect=[noop, self.receipt()]) as handle, \
                patch("module.lifecycle.classify", return_value={"page": "title"}), \
                patch("module.lifecycle.ensure_world", side_effect=world):
            result = self.startup()
        self.assertFalse(handle.call_args_list[0].kwargs["login_context"])
        self.assertTrue(handle.call_args_list[1].kwargs["login_context"])
        self.assertEqual(result["startup_login_context"], "start_title")
        self.scheduler.device.launch_game.assert_not_called()

    def test_no_popup_does_not_create_startup_claim_checkpoint(self):
        noop = {"ok": True, "handled": False, "completed": False, "verified": False}
        with patch.object(monthly, "handle_monthly_card", return_value=noop), \
                patch("module.recovery.detect_recovery", return_value={"page": "world"}), \
                patch("module.lifecycle.ensure_world", return_value={"ok": True, "final_page": "world"}):
            result = self.startup()
        self.assertNotIn("monthly_card", result)
        self.scheduler.config.routine_checkpoint.assert_not_called()

    def test_disabled_option_preserves_original_lifecycle_call(self):
        self.scheduler.config.RoutineSettings.MonthlyCard = False
        self.scheduler.device.foreground_package.return_value = "com.android.launcher3"
        with patch.object(monthly, "handle_monthly_card") as handle, \
                patch("module.lifecycle.ensure_world", return_value={"ok": True}) as world:
            self.startup()
        world.assert_called_once_with(self.scheduler.device)
        handle.assert_not_called()

    def test_deadline_fallback_requires_confirmed_monthly_detector(self):
        from alasio.base.exception import RequestHumanTakeover

        for reason in ("deadline", "unknown_page_timeout", "unsupported_page"):
            failure = {"ok": False, "reason": reason, "final_page": "unknown"}
            self.scheduler.GotoMain = Mock(side_effect=RequestHumanTakeover(json.dumps(failure)))
            with patch.object(monthly, "detect_monthly_card", return_value=state("monthly_card")), \
                    patch.object(monthly, "run_monthly_card", return_value=self.receipt()) as run:
                result = self.startup()
            run.assert_called_once_with(self.scheduler.device, observed_frame="offline_frame", login_context=False)
            self.assertEqual(result["startup_recovered_from"], failure)

    def test_arbitrary_deadline_is_not_a_monthly_claim_trigger(self):
        from alasio.base.exception import RequestHumanTakeover

        failure = {"ok": False, "reason": "deadline", "final_page": "unknown"}
        self.scheduler.GotoMain = Mock(side_effect=RequestHumanTakeover(json.dumps(failure)))
        for obs in (state("world"), state("unknown"), state("reward_receipt"),
                    state("monthly_card", identity_verified=False),
                    state("monthly_card", layout_verified=False)):
            with patch.object(monthly, "detect_monthly_card", return_value=obs), \
                    patch.object(monthly, "run_monthly_card") as run, \
                    self.assertRaises(RequestHumanTakeover) as error:
                self.startup()
            self.assertEqual(json.loads(str(error.exception)), failure)
            run.assert_not_called()
        self.scheduler.config.routine_checkpoint.assert_not_called()

    def test_failed_or_uncertain_handling_never_reenters_fallback(self):
        from alasio.base.exception import RequestHumanTakeover

        receipt = self.receipt(ok=False, completed=False, verified=False, receipt_verified=False)
        failure = {"ok": False, "reason": "deadline", "final_page": "unknown", "monthly_card": receipt}
        self.scheduler.GotoMain = Mock(side_effect=RequestHumanTakeover(json.dumps(failure)))
        with patch.object(monthly, "detect_monthly_card") as detect, \
                patch.object(monthly, "run_monthly_card") as run, self.assertRaises(RequestHumanTakeover):
            self.startup()
        detect.assert_not_called()
        run.assert_not_called()

    def test_unverified_or_uncleared_receipt_cannot_be_checkpointed(self):
        from alasio.base.exception import RequestHumanTakeover

        for changes in ({"receipt_verified": False}, {"handled": False}, {"final_page": "unknown"},
                        {"completed": False}, {"verified": False}, {"evidence": {}}, {"ok": False}):
            self.scheduler.GotoMain = Mock(return_value={"ok": True, "monthly_card": self.receipt(**changes)})
            with self.assertRaises(RequestHumanTakeover):
                self.startup()
        self.scheduler.config.routine_checkpoint.assert_not_called()


@unittest.skipUnless((STORE / "captures").is_dir(), "Private capture store unavailable")
class RealNegativeCaptureTests(unittest.TestCase):
    def frame(self, name):
        metadata = STORE / "captures" / (name + ".json")
        if not metadata.is_file():
            self.skipTest(f"Private capture unavailable: {name}")
        spec = json.loads(metadata.read_text())
        data = (STORE / spec["original"]).read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), spec["sha256"])
        with Image.open(io.BytesIO(data)) as image:
            return np.array(image.convert("RGB"))

    def require_ocr(self):
        try:
            verify_models()
        except OCRUnavailableError as exc:
            self.skipTest(str(exc))

    def test_existing_screens_including_subscription_banner_are_inert(self):
        names = ("orders_ready_1796057274664", "order_submitted_1796057308826",
                 "orders_bottom_1796057343113", "world_idle_02", "main_menu_01", "title_02",
                 "signin_ready_1796056775015", "signin_claim_1796056805801",
                 "monthly_current_retry_1796070235875",
                 "mail_all_claimed_1796056659741", "pass_rewards_1796061895758")
        for name in names:
            with self.subTest(capture=name):
                frame = self.frame(name)
                device = Replay()
                result = monthly.handle_monthly_card(
                    device, frame, clock=lambda: TEST_TIME, sleep=lambda _: None)
                self.assertFalse(result["handled"], (name, result))
                self.assertTrue(result["ok"])
                self.assertFalse(result["completed"])
                self.assertEqual(device.taps, [])
                self.assertEqual(device.screenshots, 0)

    def test_real_world_routine_completes_absence_check_not_claim(self):
        frame = self.frame("world_idle_02")
        device = Replay([frame, frame])
        result = monthly.run_monthly_card(device, clock=lambda: TEST_TIME, sleep=lambda _: None)
        self.assertEqual(result["reason"], "no_monthly_popup")
        self.assertTrue(result["absence_verified"])
        self.assertTrue(result["completed"])
        self.assertFalse(result["receipt_verified"])
        self.assertFalse(result["claimed_this_run"])
        self.assertFalse(result["handled"])
        self.assertEqual(device.taps, [])

    def test_actual_login_bundle_requires_context_for_monthly_attribution(self):
        self.require_ocr()
        frame = self.frame("monthly_reset_popup_1796068941728")
        obs = monthly.detect_monthly_card(frame)
        self.assertEqual(obs["page"], "login_reward_bundle")
        self.assertTrue(obs["bundle_verified"])
        self.assertEqual(obs["bundle"], {"red_gems": 90, "stamina_item": 1, "bread": 20})
        self.assertTrue(obs["requires_login_context"])
        self.assertFalse(monthly._monthly(obs))
        self.assertIsNone(obs["dismiss_box"])
        device = Replay()
        for runner in (monthly.handle_monthly_card, monthly.run_monthly_card):
            result = runner(device, frame, clock=lambda: TEST_TIME, sleep=lambda _: None)
            self.assertFalse(result["handled"])
            self.assertFalse(result["completed"])
        self.assertEqual(device.taps, [])
        self.assertEqual(device.screenshots, 0)

    def test_actual_login_receipt_dismisses_once_then_confirms_world(self):
        self.require_ocr()
        receipt = self.frame("monthly_reset_popup_1796068941728")
        world = self.frame("world_idle_02")
        device = Replay([receipt, receipt, world, world])
        result = monthly.run_monthly_card(
            device, login_context=True, clock=lambda: TEST_TIME, sleep=lambda _: None)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["handled"])
        self.assertTrue(result["completed"])
        self.assertTrue(result["receipt_verified"])
        self.assertTrue(result["login_context_verified"])
        self.assertTrue(result["auto_granted"])
        self.assertFalse(result["claimed_this_run"])
        self.assertEqual(result["reward_kind"], "login_bundle")
        self.assertEqual(result["attribution"], "monthly_login_context")
        self.assertEqual(result["reason"], "login_bundle_verified")
        self.assertEqual(result["final_page"], "world")
        self.assertEqual(device.taps, [(640, 640)])
        self.assertEqual([a["name"] for a in result["evidence"]["actions"]], ["dismiss_receipt"])
        json.dumps(result, allow_nan=False)

    def test_actual_receipt_to_day_five_signin_retains_pending_continuation(self):
        self.require_ocr()
        receipt = self.frame("monthly_reset_popup_1796068941728")
        signin = self.frame("monthly_current_retry_1796070235875")
        device = Replay([receipt, receipt, signin, signin])
        result = monthly.run_monthly_card(
            device, login_context=True, clock=lambda: TEST_TIME, sleep=lambda _: None)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["receipt_verified"])
        self.assertTrue(result["completed"])
        self.assertTrue(result["verified"])
        self.assertTrue(result["dismissal_verified"])
        self.assertTrue(result["pending_startup_continuation"])
        self.assertEqual(result["final_page"], "sign_in")
        self.assertEqual(device.taps, [(640, 640)])
        self.assertFalse(result["claimed_this_run"])

    def test_captured_monthly_signin_world_chain_uses_shared_signin_actor(self):
        from module import rewards

        self.require_ocr()
        receipt = self.frame("monthly_reset_popup_1796068941728")
        signin = self.frame("monthly_current_retry_1796070235875")
        claimed = self.frame("signin_day5_claim_1796070292114")
        still = self.frame("post_signin_current_1796070392162")
        transition = self.frame("signin_close_verified_1796070418872")
        world = self.frame("world_after_login_popups_1796070452234")
        device = Replay([receipt] * 2 + [signin] * 5 + [claimed] * 12
                        + [still] * 6 + [transition] + [world] * 2)
        monthly_result = monthly.run_monthly_card(
            device, login_context=True, clock=lambda: TEST_TIME, sleep=lambda _: None)
        self.assertTrue(monthly_result["pending_startup_continuation"], monthly_result)
        self.assertEqual(device.taps, [(640, 640)])
        with patch.object(rewards, "ensure_world") as lifecycle:
            signin_result = rewards.handle_login_signin(device, sleep=lambda _: None)
        lifecycle.assert_not_called()
        self.assertTrue(signin_result["ok"], signin_result)
        self.assertTrue(signin_result["completed"])
        self.assertEqual(signin_result["before"]["claimed_prefix"], 4)
        self.assertEqual(signin_result["after"]["claimed_prefix"], 5)
        self.assertEqual(signin_result["final_page"], "world")
        self.assertEqual(device.taps, [(640, 640), (736, 605), (1237, 36), (1237, 36)])

    def test_login_context_never_authorizes_weekly_receipt(self):
        self.require_ocr()
        frame = self.frame("receipt_current")
        device = Replay()
        result = monthly.handle_monthly_card(
            device, frame, login_context=True, clock=lambda: TEST_TIME, sleep=lambda _: None)
        self.assertFalse(result["handled"])
        self.assertFalse(result["completed"])
        self.assertEqual(device.taps, [])

    def test_login_bundle_requires_every_icon_and_quantity_anchor(self):
        original = self.frame("monthly_reset_popup_1796068941728")
        for name, (spec, _) in monthly._templates().items():
            if not name.startswith("login_") or spec.get("matcher") not in ("glyph", "payload"):
                continue
            frame = original.copy()
            left, top, right, bottom = spec["box"]
            frame[top:bottom, left:right] = 0
            with patch.object(monthly, "recognize", return_value=[]):
                obs = monthly.detect_monthly_card(frame)
            self.assertNotEqual(obs["page"], "login_reward_bundle", name)

    def test_login_bundle_rejects_wrong_count_ocr_even_with_matching_pixels(self):
        frame = self.frame("monthly_reset_popup_1796068941728")
        correct = {"login_receipt_title": "\u83b7\u5f97",
                   "login_receipt_prompt": "\u70b9\u51fb\u4e0b\u65b9\u7a7a\u767d\u5904\u5173\u95ed",
                   "login_gems_count": "90", "login_stamina_count": "1", "login_bread_count": "20"}
        for bad in ("login_gems_count", "login_stamina_count", "login_bread_count"):
            def read(_image, *, region, bad=bad, **_kwargs):
                name = next(key for key in correct if monthly._templates()[key][0]["box"] == region)
                return [{"text": "30" if name == bad else correct[name], "confidence": 0.99}]
            with patch.object(monthly, "recognize", side_effect=read):
                obs = monthly.detect_monthly_card(frame)
            self.assertEqual(obs["reason"], "login_bundle_text_unconfirmed")

    def test_glyph_masks_survive_local_backdrop_changes(self):
        # Synthetic robustness probes, not additional captured receipt positives.
        original = self.frame("monthly_reset_popup_1796068941728")
        for name, mask in monthly._masks().items():
            spec, template = monthly._templates()[name]
            if not name.startswith("login_") or spec["matcher"] != "glyph":
                continue
            left, top, right, bottom = spec["box"]
            for background in (20, 80, 140):
                frame = original.copy()
                crop = frame[top:bottom, left:right]
                crop[mask != 255] = background
                self.assertTrue(monthly._matches(frame, name), (name, background))
                self.assertGreater(np.abs(crop.astype(int) - template).mean(), 6)
            for flat in (0, 200, 255):
                frame = original.copy()
                frame[top:bottom, left:right] = flat
                self.assertFalse(monthly._matches(frame, name), (name, flat))

    def test_icon_masks_ignore_card_fill_but_require_actual_payload(self):
        original = self.frame("monthly_reset_popup_1796068941728")
        for name, mask in monthly._masks().items():
            spec, _ = monthly._templates()[name]
            if spec["matcher"] != "payload":
                continue
            left, top, right, bottom = spec["box"]
            for fill in ([0, 0, 0], [255, 255, 255], [40, 180, 90]):
                frame = original.copy()
                frame[top:bottom, left:right][mask != 255] = fill
                self.assertTrue(monthly._matches(frame, name), (name, fill))
            frame = original.copy()
            frame[top:bottom, left:right][mask == 255] = 0
            self.assertFalse(monthly._matches(frame, name), name)

    def test_missing_payload_is_identified_in_diagnostics(self):
        frame = self.frame("monthly_reset_popup_1796068941728")
        spec, _ = monthly._templates()["login_stamina_icon"]
        left, top, right, bottom = spec["box"]
        frame[top:bottom, left:right] = 0
        obs = monthly.detect_monthly_card(frame)
        self.assertFalse(obs["anchors"]["login_stamina_icon"])
        self.assertNotEqual(obs["page"], "login_reward_bundle")

    def test_actual_generic_receipt_never_counts_as_monthly(self):
        self.require_ocr()
        for name in ("receipt_current", "weekly_reward_verify_1796066116068"):
            frame = self.frame(name)
            obs = monthly.detect_monthly_card(frame)
            self.assertEqual(obs["page"], "reward_receipt", (name, obs))
            self.assertFalse(obs["received"])
            self.assertFalse(monthly._monthly(obs))
            device = Replay()
            for runner in (monthly.handle_monthly_card, monthly.run_monthly_card):
                result = runner(device, frame, clock=lambda: TEST_TIME, sleep=lambda _: None)
                self.assertFalse(result["completed"])
                self.assertFalse(result["handled"])
                self.assertFalse(result["receipt_verified"])
            self.assertEqual(device.taps, [])
            self.assertEqual(device.screenshots, 0)

    def test_generic_receipt_requires_all_captured_layout_anchors(self):
        original = self.frame("receipt_current")
        for name, (spec, _) in monthly._templates().items():
            if not name.startswith("generic_receipt_") or spec.get("matcher") != "glyph":
                continue
            frame = original.copy()
            left, top, right, bottom = spec["box"]
            frame[top:bottom, left:right] = 0
            with patch.object(monthly, "recognize") as ocr:
                obs = monthly.detect_monthly_card(frame)
            self.assertNotEqual(obs["page"], "reward_receipt")
            ocr.assert_not_called()

    def test_generic_receipt_visuals_require_high_confidence_exact_text(self):
        frame = self.frame("receipt_current")
        for row in ({"text": "\u83b7\u5f97", "confidence": 0.94},
                    {"text": "\u83b7\u5f97", "confidence": float("nan")},
                    {"text": "\u5956\u52b1\u9884\u89c8", "confidence": 0.99}):
            with patch.object(monthly, "recognize", return_value=[row]):
                obs = monthly.detect_monthly_card(frame)
            self.assertEqual(obs["reason"], "receipt_text_unconfirmed")
            self.assertFalse(obs["received"])

    def test_all_crops_are_exact_original_regions(self):
        for name, (spec, template) in monthly._templates().items():
            frame = self.frame(spec["capture"])
            left, top, right, bottom = spec["box"]
            np.testing.assert_array_equal(template, frame[top:bottom, left:right], err_msg=name)
