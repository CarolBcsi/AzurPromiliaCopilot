"""Offline reward replay, real Chinese OCR, and private immutable captures only."""

import hashlib
import io
import json
import os
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from module import rewards
from module.ocr import OCRUnavailableError, verify_models


ROOT = Path(__file__).resolve().parents[1]
STORE = Path(os.environ.get("APC_CAPTURE_STORE", ROOT.parent / "state/script-assets"))
MAIL = ("mail_1796056636902", "mail_all_claimed_1796056659741")
EVENTS = ("events_menu_1796056693944", "event_return_1796056867341")
SIGNIN = ("signin_ready_1796056775015", "seven_signin_1796056895533")
READY = "monthly_current_retry_1796070235875"
DAY5 = "signin_day5_claim_1796070292114"
STILL_SIGNIN = "post_signin_current_1796070392162"
POST_CLOSE = "signin_close_verified_1796070418872"
LOGIN_WORLD = "world_after_login_popups_1796070452234"
GENERIC_RECEIPT = "receipt_current"
DETAIL = "signin_claim_1796056805801"
WORLD, MENU = "world_idle_02", "main_menu_01"
TEST_TIME = datetime(2032, 5, 6, 12, tzinfo=timezone.utc).timestamp()


class Replay:
    serial = "offline"

    def __init__(self, frames):
        self.frames = iter(frames)
        self.taps = []

    def screenshot(self):
        value = next(self.frames)
        if isinstance(value, Exception):
            raise value
        return value

    def tap(self, x, y):
        self.taps.append((x, y))


def state(page, **kwargs):
    value = {"page": page, "reason": "matched", "close_visible": True}
    if page == "mail":
        value.update(total=[1, 1000], unread=0, exhausted=True, claim_button="disabled",
                     claimed_proof={"selected_row": True, "claimed_tick": True,
                                    "other_attachments": True, "other_rows": True})
    if page == "events":
        value["signin_link"] = True
    if page == "sign_in":
        prefix = kwargs.get("claimed_prefix", 4)
        ready = kwargs.get("ready_day")
        value.update(layout_verified=True, claimed_prefix=prefix, all_claimed=prefix == 7,
                     ready_day=ready,
                     eligible_claim_detected=False, today_claimed_detected=False,
                     content="gifts_from_the_stars", days=[
                         {"day": day, "tick": day <= prefix, "highlight": day == ready,
                          "state": "claimed" if day <= prefix else "ready" if day == ready else "future"}
                         for day in range(1, 8)])
    return {**value, **kwargs}


def repeat(page, **kwargs):
    return [state(page, **kwargs)] * 2


START = repeat("world") + repeat("main_menu")
EXIT = repeat("main_menu") + repeat("world")


class ControllerTests(unittest.TestCase):
    def run_replay(self, frames, *, signin=False, device=None, lifecycle=None, clock=None):
        device = device or Replay(frames)
        runner = rewards.run_daily_sign_in if signin else rewards.run_mail_rewards
        with patch.object(rewards, "ensure_world", return_value=lifecycle or {"ok": True}) as ready:
            with patch.object(rewards, "detect_rewards", side_effect=lambda frame: frame):
                kwargs = {"clock": clock or (lambda: TEST_TIME)} if signin else {}
                result = runner(device, sleep=lambda _: None, **kwargs)
        ready.assert_called_once()
        json.dumps(result, allow_nan=False)
        evidence = result["evidence"]
        self.assertLessEqual(len(evidence["actions"]), 11 if signin else 6)
        self.assertLessEqual(len(evidence["states"]), 78 if signin else 36)
        forbidden = {(253, 597), (886, 595), (736, 604), (1155, 202)}
        self.assertFalse(set(device.taps) & forbidden)
        for action in evidence["actions"]:
            index = action["source_state_index"]
            self.assertGreaterEqual(index, 1)
            self.assertEqual(evidence["states"][index], evidence["states"][index - 1])
        if not signin:
            self.assertEqual(result["ok"], result["completed"])
        self.assertEqual(result["ok"], result["verified"])
        return result, device

    def test_mail_already_claimed_is_repeatable_without_claim_input(self):
        for _ in range(2):
            result, device = self.run_replay(START + repeat("mail") * 2 + EXIT)
            self.assertTrue(result["ok"])
            self.assertEqual(result["reason"], "mail_already_claimed")
            self.assertEqual(result["final_page"], "world")
            self.assertEqual(device.taps, [(60, 46), (234, 108), (1237, 36), (1237, 36)])
            self.assertEqual(len(result["evidence"]["states"]), 12)
            self.assertEqual(result["before"], result["after"])

    def test_mail_direct_exit_to_world(self):
        result, device = self.run_replay(START + repeat("mail") * 2 + repeat("world"))
        self.assertTrue(result["ok"])
        self.assertEqual(len(device.taps), 3)

    def test_claim_needs_positive_after_proof(self):
        enabled = repeat("mail", claim_button="enabled", exhausted=False)
        result, device = self.run_replay(START + enabled + repeat("mail") + EXIT)
        self.assertTrue(result["ok"])
        self.assertEqual(result["reason"], "mail_claimed")
        self.assertEqual(device.taps.count((448, 597)), 1)
        self.assertFalse(result["before"]["exhausted"])
        self.assertTrue(result["after"]["exhausted"])

    def test_unchanged_enabled_claim_is_not_success_or_retry(self):
        enabled = repeat("mail", claim_button="enabled", exhausted=False)
        result, device = self.run_replay(START + enabled * 2)
        self.assertFalse(result["completed"])
        self.assertEqual(result["reason"], "mail_claim_unverified")
        self.assertEqual(device.taps, [(60, 46), (234, 108), (448, 597)])

    def test_unknown_popup_is_not_dismissed(self):
        enabled = repeat("mail", claim_button="enabled", exhausted=False)
        result, device = self.run_replay(START + enabled + [state("unknown")] * 6)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "unconfirmed_page")
        self.assertEqual(device.taps[-1], (448, 597))
        self.assertEqual(len(device.taps), 3)
        self.assertEqual(result["after"]["page"], "unknown")

    def test_mail_transient_receipt_still_requires_positive_after_proof(self):
        enabled = repeat("mail", claim_button="enabled", exhausted=False)
        result, device = self.run_replay(START + enabled + repeat("reward_receipt") + repeat("mail") + EXIT)
        self.assertTrue(result["completed"])
        self.assertEqual(result["reason"], "mail_claimed")
        self.assertEqual(device.taps.count((448, 597)), 1)
        self.assertEqual(len(device.taps), 5)

    def test_captured_receipt_is_dismissed_before_mail_verification(self):
        frames = (START + repeat("mail", claim_button="enabled", exhausted=False)
                  + repeat("reward_receipt", dismissal_supported=True, dismiss_xy=[640, 640])
                  + repeat("mail") + EXIT)
        result, device = self.run_replay(frames)
        self.assertTrue(result["completed"])
        self.assertEqual(device.taps.count((640, 640)), 1)

    def test_persistent_captured_receipt_is_not_repeated_or_complete(self):
        frames = (START + repeat("mail", claim_button="enabled", exhausted=False)
                  + repeat("reward_receipt", dismissal_supported=True, dismiss_xy=[640, 640]) * 3)
        result, device = self.run_replay(frames)
        self.assertFalse(result["completed"])
        self.assertEqual(device.taps.count((640, 640)), 1)

    def test_disabled_or_missing_button_without_proof_is_not_success(self):
        for button in ("disabled", "unknown"):
            result, device = self.run_replay(START + repeat("mail", exhausted=False, claim_button=button))
            self.assertFalse(result["ok"])
            self.assertEqual(result["reason"], "mail_claim_state_unconfirmed")
            self.assertEqual(len(device.taps), 2)

    def test_tap_failure_never_retries(self):
        device = Replay(START)
        device.tap = Mock(side_effect=TimeoutError("private transport output"))
        result, _ = self.run_replay([], device=device)
        self.assertEqual(result["reason"], "tap_error")
        self.assertFalse(result["ok"])
        self.assertEqual(result["final_page"], "unknown")
        device.tap.assert_called_once_with(60, 46)
        self.assertNotIn("private transport output", json.dumps(result))

    def test_world_readiness_failure_prevents_all_rewards_input(self):
        result, device = self.run_replay([], lifecycle={"ok": False, "reason": "unknown"})
        self.assertEqual(result["reason"], "world_not_ready")
        self.assertEqual(device.taps, [])

    def test_screenshot_error_is_sanitized(self):
        result, device = self.run_replay([OSError("private screen text")])
        self.assertEqual(result["reason"], "screenshot_error")
        self.assertEqual(device.taps, [])
        self.assertNotIn("private screen text", json.dumps(result))

    def test_unstable_and_unknown_pages_do_not_authorize_input(self):
        for frames in ([state("unknown")] * 6,
                       [state("world"), state("unknown")] * 3,
                       [state("world", reason="invalid_rgb")]):
            result, device = self.run_replay(frames)
            self.assertFalse(result["ok"])
            self.assertEqual(device.taps, [])

    def test_mail_proof_change_breaks_confirmation(self):
        frames = START + [state("mail"), state("mail", exhausted=False)] * 3
        result, device = self.run_replay(frames)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "unconfirmed_page")
        self.assertEqual(len(device.taps), 2)

    def test_no_exit_without_visible_close(self):
        result, device = self.run_replay(START + repeat("mail", close_visible=False) * 2)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "close_not_visible")
        self.assertEqual(len(device.taps), 2)

    def test_signin_claimed_proof_only_navigation(self):
        frames = START + repeat("events") + repeat("sign_in") * 7 + repeat("events") + EXIT
        result, device = self.run_replay(frames, signin=True)
        self.assertTrue(result["ok"])
        self.assertFalse(result["completed"])
        self.assertEqual(result["reason"], "deferred_until_reset")
        self.assertEqual(result["status"], "deferred_until_reset")
        self.assertEqual(result["claimed_prefix"], 4)
        self.assertFalse(result["all_claimed"])
        self.assertFalse(result["claimed_this_run"])
        self.assertTrue(result["deferred_until_reset"])
        self.assertEqual(result["next_reset_at"], "2032-05-06T20:00:00+00:00")
        self.assertEqual(device.taps, [(60, 46), (909, 36), (1141, 370),
                                       (1237, 36), (1237, 36), (1237, 36)])
        self.assertEqual(len(result["evidence"]["states"]), 26)

    def test_signin_link_needs_its_own_label(self):
        result, device = self.run_replay(START + repeat("events", signin_link=False), signin=True)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "signin_link_unconfirmed")
        self.assertEqual(device.taps, [(60, 46), (909, 36)])

    def test_ready_tile_claims_once_without_receipt_and_requires_changed_tick(self):
        frames = (START + repeat("events") + repeat("sign_in", ready_day=5)
                  + repeat("sign_in", claimed_prefix=5) * 6 + repeat("events") + EXIT)
        result, device = self.run_replay(frames, signin=True)
        self.assertTrue(result["completed"])
        self.assertEqual(result["status"], "claimed")
        self.assertEqual(result["claim_day"], 5)
        self.assertEqual(result["claimed_prefix"], 5)
        self.assertFalse(result["receipt_verified"])
        self.assertEqual(device.taps.count((736, 605)), 1)

    def test_ready_claim_no_change_is_not_retried(self):
        frames = START + repeat("events") + repeat("sign_in", ready_day=5) * 7
        result, device = self.run_replay(frames, signin=True)
        self.assertFalse(result["completed"])
        self.assertEqual(result["reason"], "signin_claim_unverified")
        self.assertEqual(device.taps, [(60, 46), (909, 36), (1141, 370), (736, 605)])

    def test_ready_appears_after_entry_wait_then_claims_once(self):
        frames = (START + repeat("events") + repeat("sign_in")
                  + repeat("sign_in", ready_day=5) * 6 + repeat("sign_in", claimed_prefix=5) * 6
                  + repeat("events") + EXIT)
        result, device = self.run_replay(frames, signin=True)
        self.assertTrue(result["completed"])
        self.assertEqual(device.taps.count((736, 605)), 1)

    def test_claim_receipt_without_day_tick_does_not_verify(self):
        frames = (START + repeat("events") + repeat("sign_in", ready_day=5)
                  + repeat("reward_receipt", dismissal_supported=True, dismiss_xy=[640, 640])
                  + repeat("sign_in") * 5)
        result, device = self.run_replay(frames, signin=True)
        self.assertFalse(result["completed"])
        self.assertEqual(result["reason"], "signin_claim_unverified")
        self.assertEqual(device.taps[-2:], [(736, 605), (640, 640)])

    def test_changed_tick_after_verified_receipt_completes(self):
        frames = (START + repeat("events") + repeat("sign_in", ready_day=5)
                  + repeat("reward_receipt", dismissal_supported=True, dismiss_xy=[640, 640])
                  + repeat("sign_in", claimed_prefix=5) * 5 + repeat("events") + EXIT)
        result, device = self.run_replay(frames, signin=True)
        self.assertTrue(result["completed"])
        self.assertTrue(result["receipt_verified"])
        self.assertEqual(device.taps.count((640, 640)), 1)

    def test_claim_without_tick_or_wrong_prefix_never_completes(self):
        for prefix, tick in ((5, False), (6, True)):
            after = state("sign_in", claimed_prefix=prefix)
            after["days"][4]["tick"] = tick
            frames = START + repeat("events") + repeat("sign_in", ready_day=5) + [after] * 12
            result, _ = self.run_replay(frames, signin=True)
            self.assertFalse(result["completed"])
            self.assertEqual(result["reason"], "signin_claim_unverified")

    def test_close_retries_once_only_after_all_unchanged_source_polls(self):
        frames = (START + repeat("events") + repeat("sign_in") * 7
                  + repeat("sign_in") * 3 + repeat("events") + EXIT)
        result, device = self.run_replay(frames, signin=True)
        self.assertTrue(result["ok"])
        self.assertEqual(device.taps.count((1237, 36)), 4)
        actions = [a for a in result["evidence"]["actions"] if a["name"] == "close_signin"]
        self.assertEqual(len(actions), 2)
        self.assertEqual(actions[1]["source_state_index"] - actions[0]["source_state_index"], 6)

    def test_close_uncertainty_never_authorizes_retry(self):
        for tail in ([state("unknown")] * 6,
                     [state("unknown")] + [state("sign_in")] * 5,
                     [state("sign_in")] * 5 + [state("events")]):
            frames = START + repeat("events") + repeat("sign_in") * 7 + tail
            result, device = self.run_replay(frames, signin=True)
            self.assertFalse(result["ok"])
            self.assertEqual(device.taps.count((1237, 36)), 1)

    def test_close_retry_limit_is_bounded(self):
        frames = START + repeat("events") + repeat("sign_in") * 13
        result, device = self.run_replay(frames, signin=True)
        self.assertFalse(result["completed"])
        self.assertEqual(result["reason"], "signin_close_retry_limit")
        self.assertEqual(device.taps.count((1237, 36)), 2)

    def test_signin_different_day_state_never_taps_reward(self):
        frames = START + repeat("events") + repeat("sign_in", layout_verified=False)
        result, device = self.run_replay(frames, signin=True)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "signin_claim_state_unconfirmed")
        self.assertEqual(device.taps, [(60, 46), (909, 36), (1141, 370)])

    def test_signin_close_requires_return_to_events(self):
        frames = START + repeat("events") + repeat("sign_in") * 7 + repeat("main_menu")
        result, device = self.run_replay(frames, signin=True)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "unexpected_page")
        self.assertEqual(len(device.taps), 4)

    def test_all_prefixes_are_operational_on_unrelated_future_dates(self):
        for prefix in range(8):
            for days_later in (0, 180, 600):
                with self.subTest(prefix=prefix, days_later=days_later):
                    frames = (START + repeat("events") + repeat("sign_in", claimed_prefix=prefix) * 7
                              + repeat("events") + EXIT)
                    result, device = self.run_replay(frames, signin=True,
                                                     clock=lambda: TEST_TIME + days_later * 86400)
                    self.assertTrue(result["ok"])
                    self.assertEqual(result["claimed_prefix"], prefix)
                    self.assertEqual(result["completed"], prefix == 7)
                    self.assertEqual(result["all_claimed"], prefix == 7)
                    self.assertEqual(result["deferred_until_reset"], prefix != 7)
                    self.assertEqual(len(device.taps), 6)

    def test_next_reset_advances_at_exact_boundary(self):
        for instant, expected in (("2040-01-31T19:59:59+00:00", "2040-01-31T20:00:00+00:00"),
                                  ("2040-01-31T20:00:00+00:00", "2040-02-01T20:00:00+00:00")):
            clock = lambda: datetime.fromisoformat(instant).timestamp()
            self.assertEqual(rewards._next_reset(clock), expected)

    def test_auto_grant_prefix_increase_needs_no_tile_input(self):
        frames = (START + repeat("events") + repeat("sign_in")
                  + repeat("sign_in", claimed_prefix=5) * 6 + repeat("events") + EXIT)
        result, device = self.run_replay(frames, signin=True)
        self.assertTrue(result["completed"])
        self.assertEqual(result["status"], "auto_claimed")
        self.assertTrue(result["claimed_this_run"])
        self.assertEqual(result["claimed_prefix"], 5)
        self.assertFalse(result["all_claimed"])
        self.assertEqual(len(device.taps), 6)

    def test_late_auto_grant_is_observed_for_entire_settle_window(self):
        frames = (START + repeat("events") + repeat("sign_in") * 4
                  + repeat("sign_in", claimed_prefix=5) * 3 + repeat("events") + EXIT)
        result, _ = self.run_replay(frames, signin=True)
        self.assertEqual(result["status"], "auto_claimed")
        self.assertEqual(result["before"]["claimed_prefix"], 4)
        self.assertEqual(result["after"]["claimed_prefix"], 5)

    def test_transient_receipt_waits_then_verifies_claimed_tiles(self):
        frames = (START + repeat("events") + repeat("reward_receipt")
                  + repeat("sign_in", claimed_prefix=5) * 7 + repeat("events") + EXIT)
        result, device = self.run_replay(frames, signin=True)
        self.assertEqual(result["status"], "auto_claimed")
        self.assertTrue(result["claimed_this_run"])
        self.assertEqual(len(device.taps), 6)
        self.assertFalse(any("dismiss" in action["name"] for action in result["evidence"]["actions"]))

    def test_persistent_receipt_is_not_dismissed_or_called_complete(self):
        frames = START + repeat("events") + repeat("reward_receipt") * 6
        result, device = self.run_replay(frames, signin=True)
        self.assertFalse(result["ok"])
        self.assertFalse(result["completed"])
        self.assertEqual(result["reason"], "receipt_not_dismissed")
        self.assertEqual(len(device.taps), 3)

    def test_single_receipt_observation_is_not_claim_proof(self):
        frames = (START + repeat("events") + [state("reward_receipt")]
                  + repeat("sign_in") * 7 + repeat("events") + EXIT)
        result, _ = self.run_replay(frames, signin=True)
        self.assertEqual(result["status"], "deferred_until_reset")
        self.assertFalse(result["claimed_this_run"])

    def test_unknown_transient_does_not_prove_claim_but_can_clear(self):
        frames = (START + repeat("events") + repeat("unknown") + repeat("sign_in") * 7
                  + repeat("events") + EXIT)
        result, _ = self.run_replay(frames, signin=True)
        self.assertEqual(result["status"], "deferred_until_reset")
        self.assertFalse(result["claimed_this_run"])

    def test_prefix_regression_stops_without_reward_input(self):
        frames = (START + repeat("events") + repeat("sign_in")
                  + repeat("sign_in", claimed_prefix=3) * 6)
        result, device = self.run_replay(frames, signin=True)
        self.assertFalse(result["completed"])
        self.assertEqual(result["reason"], "signin_prefix_regressed")
        self.assertEqual(len(device.taps), 3)

    def test_explicit_eligible_indicator_waits_but_never_guesses_claim(self):
        frames = START + repeat("events") + repeat("sign_in", eligible_claim_detected=True) * 7
        result, device = self.run_replay(frames, signin=True)
        self.assertFalse(result["completed"])
        self.assertFalse(result["deferred_until_reset"])
        self.assertEqual(result["reason"], "signin_auto_claim_unverified")
        self.assertEqual(len(device.taps), 3)

    def test_eligibility_disappearance_alone_is_not_claim_proof(self):
        frames = (START + repeat("events") + repeat("sign_in", eligible_claim_detected=True)
                  + repeat("sign_in") * 6)
        result, _ = self.run_replay(frames, signin=True)
        self.assertFalse(result["completed"])
        self.assertEqual(result["reason"], "signin_auto_claim_unverified")

    def test_explicit_today_claimed_does_not_mean_all_seven_claimed(self):
        frames = (START + repeat("events") + repeat("sign_in", today_claimed_detected=True) * 7
                  + repeat("events") + EXIT)
        result, _ = self.run_replay(frames, signin=True)
        self.assertTrue(result["completed"])
        self.assertEqual(result["status"], "today_claimed")
        self.assertFalse(result["all_claimed"])
        self.assertFalse(result["claimed_this_run"])

    def test_no_progress_is_bounded(self):
        result, device = self.run_replay([state("unknown")] * 100)
        self.assertFalse(result["ok"])
        self.assertEqual(len(result["evidence"]["states"]), 6)
        self.assertEqual(device.taps, [])


class LoginSignInTests(unittest.TestCase):
    def replay(self, frames, seed=None, device=None):
        device = device or Replay(frames)
        with patch.object(rewards, "ensure_world") as lifecycle:
            with patch.object(rewards, "detect_rewards", side_effect=lambda frame: frame):
                result = rewards.handle_login_signin(device, observed_frame=seed, sleep=lambda _: None)
        lifecycle.assert_not_called()
        json.dumps(result, allow_nan=False)
        self.assertLessEqual(len(result["evidence"]["states"]), 49)
        self.assertLessEqual(len(result["evidence"]["actions"]), 5)
        for action in result["evidence"]["actions"]:
            i = action["source_state_index"]
            self.assertGreaterEqual(i, 1)
            self.assertEqual(result["evidence"]["states"][i], result["evidence"]["states"][i-1])
        return result, device

    def test_non_signin_supplied_frame_is_noop_without_more_screenshots(self):
        for page in ("world", "main_menu", "unknown", "reward_receipt"):
            result, device = self.replay([], seed=state(page))
            self.assertTrue(result["ok"])
            self.assertFalse(result["handled"])
            self.assertFalse(result["completed"])
            self.assertFalse(result["verified"])
            self.assertEqual(device.taps, [])
            self.assertEqual(len(result["evidence"]["states"]), 1)

    def test_no_supplied_frame_reads_current_screen_without_lifecycle(self):
        result, device = self.replay([state("world")])
        self.assertTrue(result["ok"])
        self.assertFalse(result["handled"])
        self.assertEqual(device.taps, [])

    def test_ready_claim_confirmed_tick_and_world(self):
        frames = (repeat("sign_in", ready_day=5) + repeat("sign_in", claimed_prefix=5) * 6
                  + repeat("world"))
        result, device = self.replay(frames, seed=state("sign_in", ready_day=5))
        self.assertTrue(result["handled"])
        self.assertTrue(result["completed"])
        self.assertEqual(result["final_page"], "world")
        self.assertFalse(result["needs_continuation"])
        self.assertEqual(device.taps, [(736, 605), (1237, 36)])
        self.assertEqual(result["evidence"]["actions"][0]["source_state_index"], 2)

    def test_supplied_ready_frame_cannot_authorize_claim_without_two_fresh_matches(self):
        frames = [state("sign_in", ready_day=5), state("unknown")] * 6
        result, device = self.replay(frames, seed=state("sign_in", ready_day=5))
        self.assertFalse(result["ok"])
        self.assertTrue(result["handled"])
        self.assertEqual(device.taps, [])

    def test_already_claimed_never_reclaims_day_five(self):
        frames = repeat("sign_in", claimed_prefix=5) * 7 + repeat("world")
        result, device = self.replay(frames, seed=state("sign_in", claimed_prefix=5))
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "deferred_until_reset")
        self.assertFalse(result["completed"])
        self.assertFalse(result["claimed_this_run"])
        self.assertEqual(device.taps, [(1237, 36)])

    def test_login_close_retry_uses_unchanged_source_only(self):
        frames = repeat("sign_in", claimed_prefix=5) * 10 + repeat("world")
        result, device = self.replay(frames, seed=state("sign_in", claimed_prefix=5))
        self.assertTrue(result["ok"])
        self.assertEqual(device.taps, [(1237, 36), (1237, 36)])

    def test_known_next_receipt_is_reported_not_consumed_or_attributed(self):
        receipt = repeat("reward_receipt", dismissal_supported=True, dismiss_xy=[640, 640])
        result, device = self.replay(repeat("sign_in") * 7 + receipt, seed=state("sign_in"))
        self.assertTrue(result["ok"])
        self.assertTrue(result["needs_continuation"])
        self.assertEqual(result["next_page"], "reward_receipt")
        self.assertEqual(result["next_popup"], "reward_receipt")
        self.assertFalse(result["claimed_this_run"])
        self.assertFalse(result["completed"])
        self.assertEqual(device.taps, [(1237, 36)])

    def test_event_return_is_reported_to_login_caller(self):
        result, device = self.replay(repeat("sign_in") * 7 + repeat("events"), seed=state("sign_in"))
        self.assertTrue(result["ok"])
        self.assertEqual(result["next_page"], "events")
        self.assertTrue(result["needs_continuation"])
        self.assertIsNone(result["next_popup"])
        self.assertEqual(device.taps, [(1237, 36)])

    def test_claim_transport_failure_is_not_retried(self):
        device = Replay(repeat("sign_in", ready_day=5))
        device.tap = Mock(side_effect=TimeoutError("private transport"))
        result, _ = self.replay([], seed=state("sign_in", ready_day=5), device=device)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "tap_error")
        device.tap.assert_called_once_with(736, 605)
        self.assertNotIn("private transport", json.dumps(result))

    def test_screenshot_failure_is_not_treated_as_not_signin(self):
        result, _ = self.replay([OSError("private data")])
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "screenshot_error")
        self.assertNotIn("private data", json.dumps(result))


class DetectionTests(unittest.TestCase):
    def test_invalid_images_never_trigger_ocr(self):
        frames = [None, np.zeros((720, 1280), dtype=np.uint8),
                  np.zeros((1280, 720, 3), dtype=np.uint8),
                  np.zeros((720, 1280, 3), dtype=np.float32)]
        with patch.object(rewards, "recognize") as ocr:
            for frame in frames:
                self.assertEqual(rewards.detect_rewards(frame)["reason"], "invalid_rgb")
        ocr.assert_not_called()

    def test_blank_and_noise_never_mean_claimed(self):
        rng = np.random.default_rng(1883)
        for frame in (np.zeros((720, 1280, 3), dtype=np.uint8),
                      np.full((720, 1280, 3), 255, dtype=np.uint8),
                      rng.integers(0, 256, size=(720, 1280, 3), dtype=np.uint8)):
            self.assertEqual(rewards.detect_rewards(frame)["page"], "unknown")

    def test_receipt_needs_exact_title_prompt_and_visible_text(self):
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        frame[180:195, 540:740] = 240
        frame[600:615, 460:820] = 240
        title = {"text": "\u83b7\u5f97\u5956\u52b1", "confidence": 0.99, "box": [540, 180, 740, 210]}
        prompt = {"text": "\u70b9\u51fb\u7a7a\u767d\u5904\u5173\u95ed", "confidence": 0.99,
                  "box": [460, 600, 820, 630]}
        observation = {"page": "unknown", "reason": "unrecognized"}
        with patch.object(rewards, "recognize", side_effect=[[title], [prompt]]):
            result = rewards._receipt(frame, observation)
        self.assertEqual(result["page"], "reward_receipt")
        self.assertFalse(result["dismissal_supported"])
        for bad in ({**title, "text": "\u5956\u52b1\u9884\u89c8"}, {**title, "confidence": 0.7}):
            with patch.object(rewards, "recognize", return_value=[bad]):
                self.assertEqual(rewards._receipt(frame, observation)["page"], "unknown")
        with patch.object(rewards, "recognize", side_effect=[[title], []]):
            self.assertEqual(rewards._receipt(frame, observation)["page"], "unknown")
        with patch.object(rewards, "recognize", return_value=[title]):
            self.assertEqual(rewards._receipt(np.zeros_like(frame), observation)["page"], "unknown")


@unittest.skipUnless((STORE / "captures").is_dir(), "Private capture store unavailable")
class CaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            verify_models()
        except OCRUnavailableError as exc:
            raise unittest.SkipTest(str(exc)) from exc
        cls.frames = {}
        for name in (*MAIL, *EVENTS, *SIGNIN, DETAIL, WORLD, MENU):
            meta_path = STORE / "captures" / (name + ".json")
            if not meta_path.is_file():
                raise unittest.SkipTest(f"Private capture unavailable: {name}")
            meta = json.loads(meta_path.read_text())
            data = (STORE / meta["original"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != meta["sha256"]:
                raise ValueError(f"Corrupt capture: {name}")
            with Image.open(io.BytesIO(data)) as image:
                cls.frames[name] = np.asarray(image.convert("RGB"))

    def test_real_mail_ocr_claimed_proof(self):
        for name in MAIL:
            with self.subTest(name=name):
                observed = rewards.detect_rewards(self.frames[name])
                self.assertEqual(observed["page"], "mail", observed)
                self.assertEqual(observed["total"], [1, 1000])
                self.assertEqual(observed["unread"], 0)
                self.assertEqual(observed["claim_button"], "disabled")
                self.assertTrue(observed["exhausted"], observed)
                self.assertTrue(all(observed["claimed_proof"].values()))

    def test_real_events_and_signin_ocr(self):
        for name in EVENTS:
            with self.subTest(name=name):
                observed = rewards.detect_rewards(self.frames[name])
                self.assertEqual(observed["page"], "events", observed)
                self.assertTrue(observed["signin_link"], observed)
        for name in SIGNIN:
            with self.subTest(name=name):
                observed = rewards.detect_rewards(self.frames[name])
                self.assertEqual(observed["page"], "sign_in", observed)
                self.assertEqual(observed["content"], "gifts_from_the_stars")
                self.assertTrue(observed["layout_verified"], observed)
                self.assertEqual(observed["claimed_prefix"], 4)
                self.assertFalse(observed["all_claimed"])
                self.assertEqual([day["state"] for day in observed["days"]],
                                 ["claimed"] * 4 + ["future"] * 3)

    def test_item_detail_is_not_reward_popup(self):
        self.assertEqual(rewards.detect_rewards(self.frames[DETAIL])["page"], "unknown")

    def replay(self, names, runner):
        device = Replay(self.frames[name] for name in names)
        with patch.object(rewards, "ensure_world", return_value={"ok": True}):
            kwargs = {"clock": lambda: TEST_TIME} if runner is rewards.run_daily_sign_in else {}
            result = runner(device, sleep=lambda _: None, **kwargs)
        json.dumps(result, allow_nan=False)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["final_page"], "world")
        return result, device

    def test_real_mail_round_trip(self):
        names = [WORLD] * 2 + [MENU] * 2 + [MAIL[0]] * 2 + [MAIL[1]] * 2 + [MENU] * 2 + [WORLD] * 2
        result, device = self.replay(names, rewards.run_mail_rewards)
        self.assertEqual(result["reason"], "mail_already_claimed")
        self.assertEqual(device.taps, [(60, 46), (234, 108), (1237, 36), (1237, 36)])

    def test_real_signin_round_trip(self):
        names = ([WORLD] * 2 + [MENU] * 2 + [EVENTS[0]] * 2 + [SIGNIN[0]] * 2
                 + [SIGNIN[1]] * 12 + [EVENTS[1]] * 2 + [MENU] * 2 + [WORLD] * 2)
        result, device = self.replay(names, rewards.run_daily_sign_in)
        self.assertEqual(result["reason"], "deferred_until_reset")
        self.assertFalse(result["completed"])
        self.assertEqual(result["claimed_prefix"], 4)
        self.assertEqual(device.taps, [(60, 46), (909, 36), (1141, 370),
                                       (1237, 36), (1237, 36), (1237, 36)])

    def test_disabled_button_without_tick_never_proves_completion(self):
        frame = self.frames[MAIL[0]].copy()
        frame[491:514, 636:666] = 55
        observed = rewards.detect_rewards(frame)
        self.assertEqual(observed["claim_button"], "disabled")
        self.assertFalse(observed["exhausted"])

    def test_extra_attachment_or_row_invalidates_single_claimed_proof(self):
        for box in ((710, 465, 790, 550), (180, 210, 510, 280)):
            frame = self.frames[MAIL[0]].copy()
            x0, y0, x1, y1 = box
            frame[y0:y1, x0:x1] = 45
            self.assertFalse(rewards.detect_rewards(frame)["exhausted"])

    def test_count_or_unread_mismatch_is_not_completion(self):
        original = rewards._line
        for key, replacement in (("total", "2/1000"), ("total", "0/1000"),
                                 ("total", None), ("unread", "1"), ("unread", None)):
            def read(frame, box):
                return replacement if box == rewards._MAIL_TEXT[key] else original(frame, box)
            with self.subTest(key=key, replacement=replacement), patch.object(rewards, "_line", side_effect=read):
                self.assertFalse(rewards.detect_rewards(self.frames[MAIL[0]])["exhausted"])

    def test_light_claim_style_is_not_a_verified_claim(self):
        frame = self.frames[MAIL[0]].copy()
        # Synthetic enabled palette using the captured white-command style.
        # This is not a positive unclaimed-mail capture or collection proof.
        frame[582:615, 363:533] = 255 - frame[582:615, 363:533]
        for box in ((379, 590, 411, 607), (486, 590, 516, 607)):
            x0, y0, x1, y1 = box
            frame[y0:y1, x0:x1] = 255
        observed = rewards.detect_rewards(frame)
        self.assertEqual(observed["claim_button"], "enabled")
        self.assertFalse(observed["exhausted"])
        self.assertEqual(rewards._mail_button(frame, "\u5168\u90e8\u5220\u9664"), "unknown")
        self.assertEqual(rewards._mail_button(frame, None), "unknown")

    def test_ambiguous_button_fill_is_not_enabled_or_disabled(self):
        frame = self.frames[MAIL[0]].copy()
        frame[590:607, 379:411] = 150
        frame[590:607, 486:516] = 150
        observed = rewards.detect_rewards(frame)
        self.assertEqual(observed["claim_button"], "unknown")
        self.assertFalse(observed["exhausted"])

    def test_every_signin_tick_is_required(self):
        specs = json.loads((ROOT / "assets/rewards/anchors.json").read_text())
        for day in range(1, 5):
            frame = self.frames[SIGNIN[1]].copy()
            x0, y0, x1, y1 = specs[f"signin_tick_{day}"]["box"]
            frame[y0:y1, x0:x1] = 125
            observed = rewards.detect_rewards(frame)
            self.assertEqual(observed["page"], "sign_in")
            self.assertFalse(observed["layout_verified"], day)

    def test_changed_future_day_state_is_not_success(self):
        frame = self.frames[SIGNIN[1]].copy()
        frame[623:632, 716:756] = 125
        observed = rewards.detect_rewards(frame)
        self.assertFalse(observed["layout_verified"])
        self.assertEqual(observed["days"][4]["state"], "unknown")

    def prefix_frame(self, prefix):
        frame = self.frames[SIGNIN[1]].copy()
        claimed = frame[593:615, 334:360].copy()
        future = frame[593:615, 723:749].copy()
        for day, x in enumerate(rewards._SIGNIN_DAYS, 1):
            frame[593:615, x-13:x+13] = claimed if day <= prefix else future
            frame[623:632, x-20:x+20] = 125 if day <= prefix else 245
        return frame

    def test_recomposed_prefixes_use_all_seven_numbers_and_shared_tick(self):
        # Composite recorded tick/icon pixels, not the detector's generated mask.
        # Real OCR still reads all seven original day labels on every frame.
        for prefix in range(8):
            with self.subTest(prefix=prefix):
                observed = rewards.detect_rewards(self.prefix_frame(prefix))
                self.assertTrue(observed["layout_verified"], observed)
                self.assertEqual(observed["claimed_prefix"], prefix)
                self.assertEqual(observed["all_claimed"], prefix == 7)
                self.assertEqual([d["state"] for d in observed["days"]],
                                 ["claimed"] * prefix + ["future"] * (7-prefix))

    def test_noncontiguous_claims_and_white_tiles_with_ticks_are_unknown(self):
        frame = self.prefix_frame(7)
        future = self.prefix_frame(0)
        x = rewards._SIGNIN_DAYS[2]
        frame[593:632, x-20:x+20] = future[593:632, x-20:x+20]
        self.assertFalse(rewards.detect_rewards(frame)["layout_verified"])
        frame = self.prefix_frame(7)
        frame[623:632, x-20:x+20] = 245
        self.assertFalse(rewards.detect_rewards(frame)["layout_verified"])

    def test_gray_tiles_without_tick_do_not_mean_claimed(self):
        frame = self.prefix_frame(0)
        for x in rewards._SIGNIN_DAYS:
            frame[623:632, x-20:x+20] = 125
        result = rewards.detect_rewards(frame)
        self.assertFalse(result["layout_verified"])
        self.assertFalse(result["all_claimed"])

    def test_day_number_is_required_even_with_checkmark(self):
        frame = self.prefix_frame(7)
        frame[548:573, 917:945] = 125
        observed = rewards.detect_rewards(frame)
        self.assertFalse(observed["layout_verified"])
        self.assertFalse(observed["all_claimed"])

    def test_explicit_signin_status_labels_require_exact_high_confidence_ocr(self):
        original = rewards.recognize
        for label, confidence, eligible, today in (
            ("\u53ef\u9886\u53d6", 0.99, True, False),
            ("\u4eca\u65e5\u5df2\u9886\u53d6", 0.99, False, True),
            ("\u53ef\u9886\u53d6", 0.7, False, False),
            ("\u4eca\u65e5\u4efd\u7684\u793c\u8d60", 0.99, False, False),
        ):
            def read(image, **kwargs):
                if kwargs["region"] == (300, 515, 985, 685):
                    return [{"text": label, "confidence": confidence, "box": [710, 650, 760, 680]}]
                return original(image, **kwargs)
            with patch.object(rewards, "recognize", side_effect=read):
                observed = rewards.detect_rewards(self.frames[SIGNIN[1]])
            self.assertEqual(observed["eligible_claim_detected"], eligible)
            self.assertEqual(observed["today_claimed_detected"], today)

    def test_ocr_unavailable_or_empty_never_means_completed(self):
        with patch.object(rewards, "recognize", return_value=[]):
            for name in (*MAIL, *SIGNIN, *EVENTS):
                self.assertEqual(rewards.detect_rewards(self.frames[name])["page"], "unknown")
        device = Replay([self.frames[MAIL[0]]])
        run = rewards._Run("mail_rewards", device, lambda _: None)
        with patch.object(rewards, "recognize", side_effect=OCRUnavailableError("private path")):
            with self.assertRaisesRegex(rewards._Stop, "detection_error"):
                run.wait("mail", {"mail"})
        self.assertNotIn("private path", json.dumps(run.result))
        self.assertEqual(device.taps, [])

    def test_dimmed_pages_do_not_authorize_navigation(self):
        for name in (MAIL[0], SIGNIN[0], EVENTS[0]):
            frame = (self.frames[name].astype(float) * 0.55).astype(np.uint8)
            self.assertEqual(rewards.detect_rewards(frame)["page"], "unknown", name)


@unittest.skipUnless((STORE / "captures").is_dir(), "Private capture store unavailable")
class CurrentSignInCaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            verify_models()
        except OCRUnavailableError as exc:
            raise unittest.SkipTest(str(exc)) from exc
        cls.frames = {}
        for name in (READY, DAY5, STILL_SIGNIN, POST_CLOSE, LOGIN_WORLD, GENERIC_RECEIPT,
                     WORLD, MENU, *EVENTS, *SIGNIN, DETAIL):
            path = STORE / "captures" / (name + ".json")
            if not path.is_file():
                raise unittest.SkipTest(f"Private capture unavailable: {name}")
            meta = json.loads(path.read_text())
            data = (STORE / meta["original"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != meta["sha256"]:
                raise ValueError(f"Corrupt capture: {name}")
            with Image.open(io.BytesIO(data)) as image:
                cls.frames[name] = np.asarray(image.convert("RGB"))

    def test_dynamic_title_ready_then_changed_tick(self):
        before = rewards.detect_rewards(self.frames[READY])
        self.assertEqual(before["page"], "sign_in")
        self.assertTrue(before["layout_verified"])
        self.assertEqual(before["claimed_prefix"], 4)
        self.assertEqual(before["ready_day"], 5)
        self.assertTrue(before["days"][4]["highlight"])
        self.assertFalse(before["days"][4]["tick"])
        for name in (DAY5, STILL_SIGNIN):
            after = rewards.detect_rewards(self.frames[name])
            self.assertEqual(after["page"], "sign_in", name)
            self.assertTrue(after["layout_verified"])
            self.assertEqual(after["claimed_prefix"], 5)
            self.assertTrue(after["days"][4]["tick"])
            self.assertIsNone(after["ready_day"])
        self.assertFalse(rewards._matches(self.frames[READY], "signin_title"))
        self.assertTrue(rewards._glyph_matches(self.frames[READY], "signin_title"))

    def test_ready_requires_both_pointer_and_warm_border(self):
        for box in ((729, 510, 744, 531), (695, 576, 700, 633), (772, 576, 777, 633)):
            frame = self.frames[READY].copy()
            x0, y0, x1, y1 = box
            frame[y0:y1, x0:x1] = 100
            observed = rewards.detect_rewards(frame)
            self.assertEqual(observed["page"], "sign_in")
            self.assertIsNone(observed["ready_day"])
        for name in (*SIGNIN, DAY5, STILL_SIGNIN):
            self.assertIsNone(rewards.detect_rewards(self.frames[name])["ready_day"])

    def test_ready_on_nonnext_day_is_rejected(self):
        frame = self.frames[READY].copy()
        for box in ((729, 510, 744, 531), (695, 576, 700, 633), (772, 576, 777, 633)):
            x0, y0, x1, y1 = box
            # Move only highlight evidence from day 05 to day 07.
            frame[y0:y1, x0+195:x1+195] = frame[y0:y1, x0:x1]
            frame[y0:y1, x0:x1] = 100
        observed = rewards.detect_rewards(frame)
        self.assertFalse(observed["layout_verified"])
        self.assertIsNone(observed["ready_day"])

    def test_title_parts_and_brightness_remain_required(self):
        for box in ((129, 75, 339, 129), (242, 126, 355, 173), (140, 136, 205, 157)):
            frame = self.frames[READY].copy()
            x0, y0, x1, y1 = box
            frame[y0:y1, x0:x1] = 100
            self.assertEqual(rewards.detect_rewards(frame)["page"], "unknown")
        for name in (READY, DAY5):
            frame = (self.frames[name].astype(float) * 0.55).astype(np.uint8)
            self.assertEqual(rewards.detect_rewards(frame)["page"], "unknown")

    def test_day_five_tick_is_required_after_claim(self):
        frame = self.frames[DAY5].copy()
        frame[591:618, 721:751] = 125
        observed = rewards.detect_rewards(frame)
        self.assertEqual(observed["page"], "sign_in")
        self.assertFalse(observed["layout_verified"])
        self.assertFalse(observed["days"][4]["tick"])

    def test_actual_event_claim_round_trip_without_receipt(self):
        names = ([WORLD] * 2 + [MENU] * 2 + [EVENTS[0]] * 2 + [READY] * 2
                 + [DAY5] * 12 + [EVENTS[1]] * 2 + [MENU] * 2 + [WORLD] * 2)
        device = Replay(self.frames[name] for name in names)
        with patch.object(rewards, "ensure_world", return_value={"ok": True}):
            result = rewards.run_daily_sign_in(device, sleep=lambda _: None, clock=lambda: TEST_TIME)
        self.assertTrue(result["completed"], result)
        self.assertEqual(result["status"], "claimed")
        self.assertEqual(result["claimed_prefix"], 5)
        self.assertFalse(result["receipt_verified"])
        self.assertEqual(device.taps, [(60, 46), (909, 36), (1141, 370), (736, 605),
                                       (1237, 36), (1237, 36), (1237, 36)])

    def test_actual_login_claim_and_ignored_close_retry(self):
        names = [READY] * 2 + [DAY5] * 12 + [STILL_SIGNIN] * 6 + [POST_CLOSE] + [LOGIN_WORLD] * 2
        device = Replay(self.frames[name] for name in names)
        with patch.object(rewards, "ensure_world") as lifecycle:
            result = rewards.handle_login_signin(device, self.frames[READY], sleep=lambda _: None)
        lifecycle.assert_not_called()
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["handled"])
        self.assertTrue(result["completed"])
        self.assertEqual(result["before"]["claimed_prefix"], 4)
        self.assertEqual(result["after"]["claimed_prefix"], 5)
        self.assertEqual(result["final_page"], "world")
        self.assertEqual(device.taps, [(736, 605), (1237, 36), (1237, 36)])
        json.dumps(result, allow_nan=False)

    def test_real_generic_receipt_keeps_verified_safe_dismissal(self):
        observed = rewards.detect_rewards(self.frames[GENERIC_RECEIPT])
        self.assertEqual(observed["page"], "reward_receipt")
        self.assertTrue(observed["dismissal_supported"])
        self.assertEqual(observed["dismiss_xy"], [640, 640])
        # A receipt handed to the login hook belongs to the upstream monthly
        # handler. The sign-in hook must leave it untouched, not claim ownership.
        device = Replay([])
        result = rewards.handle_login_signin(device, self.frames[GENERIC_RECEIPT], sleep=lambda _: None)
        self.assertTrue(result["ok"])
        self.assertFalse(result["handled"])
        self.assertEqual(device.taps, [])

    def test_actual_noop_item_detail_is_not_consumed(self):
        device = Replay([])
        with patch.object(rewards, "ensure_world") as lifecycle:
            result = rewards.handle_login_signin(device, self.frames[DETAIL], sleep=lambda _: None)
        lifecycle.assert_not_called()
        self.assertTrue(result["ok"])
        self.assertFalse(result["handled"])
        self.assertFalse(result["completed"])
        self.assertEqual(device.taps, [])


if __name__ == "__main__":
    unittest.main()
