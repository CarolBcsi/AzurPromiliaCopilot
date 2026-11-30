"""Monthly-login popup hook. No navigation, purchases, or device import.

Call handle_monthly_card(device, observed_frame=frame) before lifecycle world
acceptance/unknown-page handling, never by calling ensure_world from this hook.
If ok is false, stop. If handled is true, discard the caller's old frame and
poll again; otherwise continue ordinary lifecycle handling. Absence of a popup
is NOT proof that today's reward was received.

SRC tasks/base/popup.py:handle_monthly_card_reward supplies the two-stage
claim/receipt precedent, not Promilia image assets or input coordinates.
The captured login bundle is auto-granted. Its generic receipt needs explicit
login context for monthly attribution; no monthly claim-button layout is known.
"""

import json
import time
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from PIL import Image

from module.ocr import recognize
from module.vision import classify

_ASSETS = Path(__file__).resolve().parents[1] / "assets" / "monthly_card"
_ZONE = ZoneInfo("Asia/Shanghai")
_PAGES = {"monthly_card", "monthly_card_received"}
_POLLS = 12
_INTERVAL = 0.35


@lru_cache(maxsize=1)
def _templates():
    result = {}
    for name, spec in json.loads((_ASSETS / "anchors.json").read_text()).items():
        with Image.open(_ASSETS / (name + ".png")) as image:
            template = np.array(image.convert("RGB"))
        left, top, right, bottom = spec["box"]
        if template.shape != (bottom - top, right - left, 3):
            raise ValueError(f"Invalid monthly template: {name}")
        result[name] = (spec, template)
    return result


@lru_cache(maxsize=1)
def _masks():
    result = {}
    for name, (spec, template) in _templates().items():
        if spec.get("matcher") not in ("glyph", "payload"):
            continue
        with Image.open(_ASSETS / (name + "_mask.png")) as image:
            mask = np.array(image.convert("L"))
        if mask.shape != template.shape[:2]:
            raise ValueError(f"Invalid monthly mask: {name}")
        if spec["matcher"] == "glyph":
            valid = np.count_nonzero(mask == 255) >= 12 and np.count_nonzero(mask == 127) >= 12
        else:
            valid = np.count_nonzero(mask == 255) >= 80
        if not valid:
            raise ValueError(f"Insufficient monthly mask: {name}")
        result[name] = mask
    return result


def _matches(rgb, name):
    spec, template = _templates()[name]
    left, top, right, bottom = spec["box"]
    mask = _masks().get(name)
    if mask is None:
        return False
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            crop = rgb[top + dy:bottom + dy, left + dx:right + dx].astype(np.int16)
            if spec["matcher"] == "glyph":
                lum = crop.mean(axis=2)
                ink, guard = lum[mask == 255], lum[mask == 127]
                foreground, background = float(np.median(ink)), float(np.median(guard))
                if foreground < 180 or foreground - background < 35:
                    continue
                threshold = background + (foreground - background) * 0.55
                if (ink >= threshold).mean() >= 0.85 and (guard >= threshold).mean() <= 0.12:
                    return True
            else:
                difference = np.abs(crop[mask == 255] - template[mask == 255].astype(np.int16))
                if difference.mean() <= 12 and (difference.max(axis=1) > 35).mean() <= 0.12:
                    return True
    return False


def _text_matches(rgb, name, expected):
    spec, _ = _templates()[name]
    rows = recognize(rgb, region=spec["box"], min_confidence=0.95, line=True)
    return (len(rows) == 1 and 0.95 <= rows[0]["confidence"] <= 1
            and rows[0]["text"].strip() == expected)


def next_monthly_reset(timestamp=None):
    """Strictly next 04:00 Asia/Shanghai, as a timezone-aware ISO timestamp."""
    now = datetime.fromtimestamp(time.time() if timestamp is None else timestamp, _ZONE)
    reset = now.replace(hour=4, minute=0, second=0, microsecond=0)
    if reset <= now:
        reset += timedelta(days=1)
    return reset.isoformat()


def detect_monthly_card(rgb):
    """Independent, read-only detector; uint8 RGB at native 1280x720 only.

    Contract: monthly pages require both identity_verified and layout_verified.
    A claim additionally needs an enabled claim_button and a captured claim_box;
    a receipt needs received=True. Control boxes are exclusive-right/bottom xyxy.
    No title, OCR region, claim box, or receipt layout is invented before capture.
    The order-board subscription banner is NOT a daily reward popup.
    """
    observation = {"page": "unknown", "reason": "unrecognized",
                   "identity_verified": False, "layout_verified": False,
                   "claim_button": "unknown", "claim_box": None,
                   "received": False, "dismiss_box": None}
    if not isinstance(rgb, np.ndarray) or rgb.shape != (720, 1280, 3) or rgb.dtype != np.uint8:
        return {**observation, "reason": "invalid_rgb"}
    login_anchors = ("login_receipt_title", "login_receipt_prompt",
                     "login_gems_icon", "login_stamina_icon", "login_bread_icon",
                     "login_gems_count", "login_stamina_count", "login_bread_count")
    observation["anchors"] = {name: _matches(rgb, name) for name in login_anchors}
    if all(observation["anchors"].values()):
        text = (("login_receipt_title", "\u83b7\u5f97"),
                ("login_receipt_prompt", "\u70b9\u51fb\u4e0b\u65b9\u7a7a\u767d\u5904\u5173\u95ed"),
                ("login_gems_count", "90"), ("login_stamina_count", "1"), ("login_bread_count", "20"))
        if not all(_text_matches(rgb, name, expected) for name, expected in text):
            return {**observation, "reason": "login_bundle_text_unconfirmed"}
        return {**observation, "page": "login_reward_bundle", "reason": "login_bundle_matched",
                "layout_verified": True, "bundle_verified": True, "received": True,
                "requires_login_context": True, "profile": "login_90_1_20",
                "bundle": {"red_gems": 90, "stamina_item": 1, "bread": 20}}
    # Captured weekly reward shell, not monthly identity. It authorizes neither
    # collection nor dismissal, even if an independent caller sees it on login.
    if all(_matches(rgb, name) for name in (
            "generic_receipt_title", "generic_receipt_prompt")):
        if (_text_matches(rgb, "generic_receipt_title", "\u83b7\u5f97")
                and _text_matches(rgb, "generic_receipt_prompt", "\u70b9\u51fb\u4e0b\u65b9\u7a7a\u767d\u5904\u5173\u95ed")):
            return {**observation, "page": "reward_receipt", "reason": "generic_receipt_matched",
                    "generic_receipt_verified": True}
        return {**observation, "reason": "receipt_text_unconfirmed"}
    # Existing HUD labels are useful only for exit verification, never for a claim.
    base = classify(rgb)
    if base["page"] != "unknown":
        return {**observation, "page": base["page"], "reason": "hud_matched"}
    return observation


def _monthly(observation):
    return (observation["page"] in _PAGES
            and observation.get("identity_verified") is True
            and observation.get("layout_verified") is True)


def _same_state(first, second):
    keys = ("page", "identity_verified", "layout_verified", "claim_button",
            "claim_box", "received", "dismiss_box")
    return second is not None and all(first.get(key) == second.get(key) for key in keys)


def _center(box):
    if (not isinstance(box, (list, tuple)) or len(box) != 4
            or any(type(value) is not int for value in box)):
        return None
    left, top, right, bottom = box
    if not (0 <= left < right <= 1280 and 0 <= top < bottom <= 720):
        return None
    return ((left + right) // 2, (top + bottom) // 2)


def _signin_continuation(rgb):
    # Reuse the sign-in owner's detector; this module never claims sign-in tiles.
    from module.rewards import detect_rewards

    observed = detect_rewards(rgb)
    if observed.get("page") == "sign_in":
        return {"page": "sign_in", "reason": "login_signin_continuation",
                "continuation_verified": True}
    return None


class _Stop(Exception):
    pass


def handle_monthly_card(device, observed_frame=None, *, login_context=False,
                        clock=time.time, sleep=time.sleep):
    """Bounded claim/receipt hook returning JSON-native lifecycle diagnostics.

    With a supplied nonmonthly frame this does not even take a screenshot.
    Otherwise only device.screenshot()/tap() are used. The adapter owns focus
    and geometry checks. Inputs need two consecutive matching observations;
    failed/uncertain delivery is never retried. No account data or raw OCR is
    stored. Mock contract tests do not represent captured positive layouts.

    handled = recognized monthly ownership, even if an action later fails.
    ok = safe continuation (also true for no-op). This fast callback does not
    mark a no-op complete. Use run_monthly_card for confirmed-absence completion.
    """
    return _handle(device, observed_frame, login_context=login_context,
                   clock=clock, sleep=sleep, confirm_absence=False)


def run_monthly_card(device, observed_frame=None, *, login_context=False,
                     clock=time.time, sleep=time.sleep):
    """Routine entry point, without calling lifecycle or launching the client.

    A stable world with no monthly popup completes the CHECK, not a claim:
    handled=False, completed=True, verified=True, reason=no_monthly_popup,
    absence_verified=True, receipt_verified=False, claimed_this_run=False.
    Unknown/menu/title are not confirmed absence. Lifecycle should invoke the
    faster handle_monthly_card callback on each frame before its timeout.

    The auto-granted 90/1/20 bundle requires login_context=True from a caller
    that observed launch/title entry. An arbitrary generic receipt is inert.
    """
    return _handle(device, observed_frame, login_context=login_context,
                   clock=clock, sleep=sleep, confirm_absence=True)


def _handle(device, observed_frame, *, login_context, clock, sleep, confirm_absence):
    if type(login_context) is not bool:
        raise ValueError("login_context must be a boolean")
    result = {"task": "monthly_card", "handled": False, "ok": False,
              "completed": False, "verified": False, "reason": None,
              "receipt_verified": False, "claimed_this_run": False,
              "auto_granted": False, "login_context_verified": False,
              "reward_kind": None, "attribution": None,
              "pending_startup_continuation": False, "dismissal_verified": False,
              "absence_verified": False,
              "human_takeover": False, "final_page": "unknown",
              "evidence": {"states": [], "actions": []}, "nextreset": None}
    reset = datetime.fromisoformat(next_monthly_reset(clock())).timestamp()
    operation = "observe"

    def finish(reason, ok=False):
        result.update(reason=reason, ok=ok, human_takeover=not ok,
                      nextreset=next_monthly_reset(clock()))
        return result

    def observe(phase, frame=None):
        nonlocal operation
        if frame is None:
            operation = "screenshot"
            frame = device.screenshot()
        operation = "detection"
        obs = detect_monthly_card(frame)
        if phase == "exit" and obs["page"] == "unknown":
            continuation = _signin_continuation(frame)
            if continuation:
                obs = {**obs, **continuation}
        if (login_context and obs["page"] == "login_reward_bundle"
                and obs.get("bundle_verified") is True and obs.get("layout_verified") is True
                and obs.get("received") is True and obs.get("profile") == "login_90_1_20"):
            obs = {**obs, "page": "monthly_card_received", "identity_verified": True,
                   "login_context_verified": True,
                   "dismiss_box": list(_templates()["login_safe_dismiss"][0]["box"])}
        result["evidence"]["states"].append({"phase": phase, **obs})
        result["final_page"] = obs["page"]
        if obs["reason"] == "invalid_rgb":
            raise _Stop("invalid_rgb")
        return obs

    def wait_for(phase, accept, previous=None):
        nonlocal operation
        for _ in range(_POLLS):
            operation = "sleep"
            sleep(_INTERVAL)
            obs = observe(phase)
            if accept(obs) and _same_state(obs, previous):
                return obs
            previous = obs
        raise _Stop(phase + "_unconfirmed")

    def tap(name, box):
        nonlocal operation
        xy = _center(box)
        if xy is None:
            raise _Stop(name + "_control_unconfirmed")
        if clock() >= reset:
            raise _Stop("reset_boundary_crossed")
        action = {"name": name, "xy": list(xy), "outcome": "unconfirmed",
                  "source_state_index": len(result["evidence"]["states"]) - 1}
        result["evidence"]["actions"].append(action)
        operation = "tap"
        device.tap(*xy)
        action["outcome"] = "sent"

    try:
        obs = observe("entry", observed_frame)
        confirmed = False
        if not _monthly(obs):
            if not confirm_absence:
                return finish("not_monthly_popup", ok=True)
            if obs["page"] != "world":
                return finish("monthly_entry_unconfirmed")
            obs = wait_for("absence", lambda value: value["page"] == "world" or _monthly(value), obs)
            confirmed = True
            if obs["page"] == "world":
                result.update(completed=True, verified=True, absence_verified=True)
                return finish("no_monthly_popup", ok=True)
        result["handled"] = True
        if not confirmed:
            obs = wait_for("confirm", _monthly, obs)
        if obs["page"] == "monthly_card":
            if obs.get("claim_button") != "enabled" or obs.get("received") is not False:
                return finish("claim_state_unconfirmed")
            tap("claim", obs.get("claim_box"))
            obs = wait_for("receipt", lambda value: _monthly(value)
                           and value["page"] == "monthly_card_received"
                           and value.get("received") is True)
        if obs["page"] != "monthly_card_received" or obs.get("received") is not True:
            return finish("receipt_unconfirmed")
        result.update(completed=True, verified=True, receipt_verified=True,
                      auto_granted=obs.get("profile") == "login_90_1_20",
                      login_context_verified=obs.get("login_context_verified") is True,
                      reward_kind="login_bundle" if obs.get("profile") == "login_90_1_20" else "monthly_card",
                      attribution="monthly_login_context" if obs.get("login_context_verified") else "explicit_monthly",
                      claimed_this_run=any(action["name"] == "claim" for action in
                                           result["evidence"]["actions"]))
        if obs.get("dismiss_box") is not None:
            tap("dismiss_receipt", obs["dismiss_box"])
        after = wait_for("exit", lambda value: value["page"] == "world"
                         or value["page"] == "sign_in" and value.get("continuation_verified") is True)
        result["dismissal_verified"] = True
        if after["page"] == "sign_in":
            result["pending_startup_continuation"] = True
            return finish("login_bundle_received_continuation_pending", ok=True)
        return finish("login_bundle_verified" if result["auto_granted"] else "monthly_reward_verified", ok=True)
    except _Stop as exc:
        return finish(str(exc))
    except Exception as exc:  # noqa: BLE001 - never expose private transport/OCR output
        result["evidence"]["error"] = {"operation": operation,
                                        "error_type": type(exc).__name__}
        return finish(operation + "_error")
