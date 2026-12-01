"""Evidence-gated shared battle-pass tasks and rewards, without purchases.

Native 1280x720 RGB only. Detection is offline and never accesses a device.
Free and paid players use the same task list and claim-all controls.
"""

import json
import re
import time
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from module.lifecycle import ensure_world
from module.ocr import parse_integer, parse_progress, recognize
from module.rewards import detect_rewards
from module.vision import classify

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "battle_pass"
MENU = (60, 46)
ENTRY = (962, 37)
CLOSE = (1237, 36)
START = (1055, 595)
TABS = {"daily": (128, 383), "weekly": (128, 460), "season": (128, 548)}
TASKS = (792, 694)
REWARDS = (511, 694)
CLAIM = (1125, 575)
LEVEL_DISMISS = (637, 610)
RECEIPT_DISMISS = (640, 640)
_POLLS = 24
_CONFIDENCE = 0.90
_PASS_PAGES = {"battle_pass_tasks", "battle_pass_rewards"}


@lru_cache(maxsize=1)
def _templates():
    result = json.loads((ASSETS / "anchors.json").read_text())
    for name, spec in result.items():
        with Image.open(ASSETS / (name + ".png")) as image:
            spec["image"] = np.asarray(image.convert("RGB"))
        x0, y0, x1, y1 = spec["box"]
        if spec["image"].shape != (y1 - y0, x1 - x0, 3):
            raise ValueError(f"Invalid battle-pass template: {name}")
    return result


def _match(rgb, name, *, box=None):
    spec = _templates()[name]
    x0, y0, x1, y1 = box or spec["box"]
    template = spec["image"]
    crop = rgb[max(0, y0 - 2):min(720, y1 + 2), max(0, x0 - 2):min(1280, x1 + 2)]
    if spec.get("kind") == "red_notice":
        def red(image):
            r, g, b = image.astype(np.int16).transpose(2, 0, 1)
            return (r > 150) & (r > g + 40) & (r > b + 40)

        mask, target = red(template), red(crop)
        if mask.sum() < 20:
            return False
        return any(target[y:y + mask.shape[0], x:x + mask.shape[1]][mask].mean() >= 0.70
                   for y in range(target.shape[0] - mask.shape[0] + 1)
                   for x in range(target.shape[1] - mask.shape[1] + 1))
    if spec.get("kind") == "white_glyph":
        # Isolate the captured white lettering from the varying blurred page
        # behind a receipt; retain an absolute brightness check against dim veils.
        kernel = np.ones((7, 7), dtype=np.uint8)
        gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
        source = cv2.cvtColor(template, cv2.COLOR_RGB2GRAY)
        target_edges = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, kernel)
        source_edges = cv2.morphologyEx(source, cv2.MORPH_TOPHAT, kernel)
        _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(
            target_edges, source_edges, cv2.TM_CCOEFF_NORMED))
        ink = (source_edges > 35) & (source > 190)
        matched = gray[y:y + source.shape[0], x:x + source.shape[1]]
        return bool(score >= 0.90 and ink.sum() >= 40 and (matched[ink] > 180).mean() >= 0.90)
    _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(crop, template, cv2.TM_CCOEFF_NORMED))
    matched = crop[y:y + template.shape[0], x:x + template.shape[1]]
    # Correlation alone accepts the same controls behind a dim modal veil.
    return bool(score >= spec.get("min_score", 0.94)
                and np.abs(matched.astype(float) - template).mean() <= spec.get("max_mean", 18))


def _line(rgb, box):
    rows = recognize(rgb, region=box, min_confidence=_CONFIDENCE, line=True)
    if len(rows) != 1 or not _CONFIDENCE <= rows[0]["confidence"] <= 1:
        return None
    return rows[0]["text"].strip()


def _label(rgb, name):
    spec = _templates()[name]
    return _match(rgb, name) and _line(rgb, spec["box"]) == spec["text"]


def _progress(rgb):
    level = _line(rgb, (78, 268, 122, 302))
    xp = _line(rgb, (145, 270, 225, 290))
    weekly = _line(rgb, (580, 270, 672, 290))
    remaining = _line(rgb, (94, 218, 164, 238))
    match = re.fullmatch(r"([0-9]+)\u5929([0-9]+)\u5c0f\u65f6", remaining or "")
    return {"level": parse_integer(level) if level else None,
            "xp": list(parse_progress(xp)) if xp and parse_progress(xp) else None,
            "weekly_xp": list(parse_progress(weekly)) if weekly and parse_progress(weekly) else None,
            "cycle_remaining_hours": int(match[1]) * 24 + int(match[2]) if match else None}


def _nonclaimable_cards(cards):
    """All three observed slots positively claimed or below their target."""
    return len(cards) == 3 and all(
        card.get("title") and (card.get("status") == "claimed" or (
            card.get("status") == "in_progress" and card.get("progress") is not None
            and len(card["progress"]) == 2 and 0 <= card["progress"][0] < card["progress"][1]))
        for card in cards)


def _claim_button(rgb, *, cards=None):
    text = _line(rgb, (1084, 562, 1173, 586))
    notice = any(_match(rgb, name) for name in ("claim_notice", "rewards_claim_notice"))
    claim_label = text == "\u4e00\u952e\u9886\u53d6" or _match(rgb, "claim_label")
    if text in {"\u5df2\u9886\u53d6", "\u5df2\u9886\u53d6\u5956\u52b1", "\u9886\u53d6\u5b8c\u6bd5"}:
        return "unknown" if notice or claim_label else "disabled"
    if claim_label and notice:
        return "enabled"
    if claim_label:
        return "unknown"
    # Pending requirements do not block collection elsewhere. Require positive
    # states for all three slots and no claim label/notice, not an artwork match.
    if cards is not None and not notice and _nonclaimable_cards(cards):
        return "not_visible"
    if (cards is None and not notice and not claim_label
            and _line(rgb, (1040, 559, 1212, 591)) == "\u5df2\u89e3\u9501\u6e38\u8bb0\u62fe\u9057"):
        return "disabled"
    if (not notice and text != "\u4e00\u952e\u9886\u53d6"
            and all(_match(rgb, n) for n in ("claim_replaced_left", "claim_replaced_right"))):
        return "disabled" if cards is None else "not_visible"
    return "unknown"


def _task_cards(rgb):
    cards = []
    for slot, left in enumerate((220, 400, 580)):
        rows = recognize(rgb, region=(left, 370, left + 140, 556), min_confidence=_CONFIDENCE)
        rows = [r for r in rows if _CONFIDENCE <= r["confidence"] <= 1]
        titles = sorted((r for r in rows if r["box"][3] <= 450), key=lambda r: r["box"][1])
        counters = [r["text"].strip() for r in rows if 480 <= r["box"][1] < 515]
        count = None
        if len(counters) == 1:
            value = counters[0]
            if value.startswith("(") and value.endswith(")"):
                count = parse_progress(value[1:-1])
        label = _line(rgb, (left + 40, 559, left + 108, 582))
        status = {"\u9886\u53d6": "claimable", "\u524d\u5f80": "in_progress",
                  "\u8fdb\u884c\u4e2d": "in_progress",
                  "\u5df2\u9886\u53d6": "claimed"}.get(label, "unknown")
        amounts = [r["text"].strip() for r in rows if r["box"][1] >= 515]
        xp = amounts[0].removeprefix("+") if len(amounts) == 1 else None
        if xp is None or parse_integer(xp) is None:
            xp = _line(rgb, (left + 33, 520, left + 112, 552))
        cards.append({"slot": slot, "title": "".join(r["text"].strip() for r in titles),
                      "progress": list(count) if count else None, "status": status,
                      "reward_xp": parse_integer(xp) if xp else None})
    return cards


def detect_battle_pass(rgb):
    """Return JSON-native observations; unknown evidence never authorizes input."""
    observation = {"page": "unknown", "reason": "unrecognized", "close_visible": False}
    if not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8 or rgb.shape != (720, 1280, 3):
        return {**observation, "reason": "invalid_rgb"}
    if _label(rgb, "receipt_title") and _label(rgb, "receipt_close_prompt"):
        return {**observation, "page": "reward_receipt", "reason": "receipt_labels_matched",
                "receipt_kind": "obtained_blank_close", "dismissal_supported": True}
    base = classify(rgb)
    observation["close_visible"] = base.get("anchors", {}).get("close", 0) >= 0.80
    if _label(rgb, "intro"):
        return {**observation, "page": "battle_pass_intro", "reason": "matched"}
    if _label(rgb, "start") and _label(rgb, "start_rewards"):
        return {**observation, "page": "battle_pass_start", "reason": "matched"}
    if _label(rgb, "level_up"):
        return {**observation, "page": "battle_pass_level_up", "reason": "matched"}
    # The illustrated background cycles; OCR and opaque navigation glyphs are
    # page invariants, never the selected character or ownership button.
    if (_line(rgb, (75, 25, 231, 53)) == "\u666e\u7f57\u7c73\u5229\u4e9a\u6e38\u8bb0"
            and _line(rgb, (500, 680, 543, 703)) == "\u5956\u52b1"
            and _line(rgb, (775, 680, 818, 703)) == "\u4efb\u52a1"):
        progress = _progress(rgb)
        if any(progress[key] is None for key in ("level", "xp", "weekly_xp")):
            return {**observation, "reason": "progress_unreadable"}
        if _match(rgb, "tasks_active"):
            selected = [tab for tab, offset in (("daily", -88), ("weekly", 0), ("season", 88))
                        if _match(rgb, "selected_tab_edge",
                                  box=(60, 440 + offset, 82, 475 + offset))]
            if (len(selected) != 1 or not all(
                    _line(rgb, _templates()["tasks_" + tab]["box"])
                    == _templates()["tasks_" + tab]["text"] for tab in TABS)):
                return {**observation, "reason": "task_tab_unconfirmed"}
            cards = _task_cards(rgb)
            return {**observation, **progress, "page": "battle_pass_tasks", "reason": "matched",
                    "tab": selected[0], "cards": cards, "coverage": "visible_cards_only",
                    "claim_button": _claim_button(rgb, cards=cards),
                    "ledger_verified": all(c["title"] and (c["status"] in {"claimable", "claimed"} or
                                                (c["status"] == "in_progress" and c["progress"]))
                                           for c in cards)}
        if (_match(rgb, "rewards_active")
                and _label(rgb, "basic_track")):
            return {**observation, **progress, "page": "battle_pass_rewards", "reason": "matched",
                    "claim_button": _claim_button(rgb)}
    if base["page"] in ("world", "main_menu", "title"):
        return {**observation, "page": base["page"], "reason": "matched",
                "entry_visible": base["page"] == "main_menu"
                and _line(rgb, (944, 56, 982, 78)) == "\u6e38\u8bb0"}
    receipt = detect_rewards(rgb)
    if receipt["page"] == "reward_receipt":
        return {**observation, **receipt,
                "receipt_kind": "obtained_blank_close" if receipt.get("dismissal_supported") is True else None}
    return observation


def _identity(observation):
    """Action-relevant semantics, excluding OCR scores, countdowns and artwork."""
    fields = ("page", "tab", "close_visible", "entry_visible", "claim_button",
              "level", "xp", "weekly_xp", "ledger_verified", "receipt_kind", "dismissal_supported")
    key = {name: observation.get(name) for name in fields}
    key["cards"] = [{name: card.get(name) for name in ("title", "progress", "status")}
                    for card in observation.get("cards", [])]
    return key


class _Stop(Exception):
    pass


class _Run:
    def __init__(self, device, sleep, claim, return_world, clock=time.time):
        self.device, self.sleep, self.clock = device, sleep, clock
        self.result = {
            "task": "battle_pass", "ok": False, "completed": False, "verified": False,
            "reason": None, "human_takeover": True, "serial": str(device.serial),
            "claim_requested": claim, "return_world_requested": return_world,
            "tasks": {}, "rewards": None, "claimed_this_run": False,
            "claim_attempts": 0, "verified_claims": 0, "final_page": "unknown",
            "exhausted": False, "pending": [], "cycle": None,
            "coverage": "visible_cards_only", "all_tasks_complete": None,
            "retryable": True, "next_check_at": None,
            "evidence": {"states": [], "actions": []},
        }

    def finish(self, reason, *, ok=False):
        pending = []
        for tab, entry in self.result["tasks"].items():
            latest = entry["after"] or entry["before"]
            pending.extend({"tab": tab, **card} for card in latest.get("cards", [])
                           if card["status"] != "claimed")
        # A sweep exhausts currently available claims, not future daily/weekly
        # work. Never persist it as permanent task completion in a 24h runner.
        self.result.update(reason=reason, ok=ok, completed=False, verified=ok,
                           pending=pending, human_takeover=not ok,
                           next_check_at=datetime.fromtimestamp(self.clock() + 300,
                                                                 UTC).isoformat())
        return self.result

    def wait(self, phase, allowed, *, transient=(), accept=None):
        previous = None
        dismissed_level = False
        dismissed_receipt = False
        for poll in range(_POLLS):
            if poll:
                self.sleep(0.5)
            try:
                frame = self.device.screenshot()
            except Exception as exc:  # noqa: BLE001 - sanitize device errors
                observation = {"page": "unknown", "reason": "screenshot_error",
                               "error_type": type(exc).__name__}
            else:
                try:
                    observation = detect_battle_pass(frame)
                except Exception as exc:  # noqa: BLE001 - sanitize OCR/model errors
                    observation = {"page": "unknown", "reason": "detection_error",
                                   "error_type": type(exc).__name__}
            self.result["evidence"]["states"].append({"phase": phase, **observation})
            self.result["final_page"] = observation["page"]
            if observation["reason"] in ("invalid_rgb", "screenshot_error", "detection_error"):
                raise _Stop(observation["reason"])
            page = observation["page"]
            if page not in allowed and page not in transient and page != "unknown":
                raise _Stop("unexpected_page")
            if page in _PASS_PAGES:
                self.result["cycle"] = {key: observation.get(key) for key in
                                        ("level", "xp", "weekly_xp", "cycle_remaining_hours")}
                weekly = observation.get("weekly_xp")
                self.result["cycle"]["weekly_cap_reached"] = bool(weekly and weekly[0] >= weekly[1])
            stable = previous is not None and _identity(observation) == _identity(previous)
            if (page == "reward_receipt" and page in transient and stable and not dismissed_receipt
                    and observation.get("receipt_kind") == "obtained_blank_close"
                    and observation.get("dismissal_supported") is True):
                self.tap("dismiss_reward_receipt", RECEIPT_DISMISS)
                dismissed_receipt = True
                previous = None
                continue
            if (page == "battle_pass_level_up" and page in transient
                    and stable and not dismissed_level):
                self.sleep(0.7)
                self.tap("dismiss_level_up", LEVEL_DISMISS)
                dismissed_level = True
                previous = None
                continue
            if (page in allowed and stable
                    and (accept is None or accept(observation))):
                return observation
            previous = observation
        if previous and previous["page"] == "reward_receipt":
            raise _Stop("receipt_not_dismissed" if dismissed_receipt else "receipt_unhandled")
        raise _Stop("claim_unverified" if accept is not None else "unconfirmed_page")

    def tap(self, name, xy):
        action = {"name": name, "xy": list(xy), "outcome": "unconfirmed",
                  "source_state_index": len(self.result["evidence"]["states"]) - 1}
        self.result["evidence"]["actions"].append(action)
        self.result["final_page"] = "unknown"
        try:
            self.device.tap(*xy)
        except Exception as exc:
            action.update(outcome="tap_error", error_type=type(exc).__name__)
            # Delivery is uncertain: do not retry input, including navigation.
            raise _Stop("tap_error") from exc
        action["outcome"] = "sent"
        self.sleep(0.5)

    def enter(self):
        page = self.wait("initial", _PASS_PAGES | {"world", "main_menu", "unknown", "title",
                                                  "battle_pass_start"},
                         transient={"battle_pass_intro"})
        if page["page"] in _PASS_PAGES:
            self.result["evidence"]["entry"] = "resume_pass"
            return page
        if page["page"] == "battle_pass_start":
            self.tap("start_current_pass", START)
            return self.wait("start_pass", _PASS_PAGES,
                             transient={"battle_pass_start", "battle_pass_intro"})
        if page["page"] == "main_menu":
            return self.open_pass(page)
        try:
            lifecycle = ensure_world(self.device, sleep=self.sleep)
        except Exception as exc:
            self.result["evidence"]["lifecycle"] = {"ok": False, "error_type": type(exc).__name__}
            raise _Stop("lifecycle_error") from exc
        self.result["evidence"]["lifecycle"] = lifecycle
        if lifecycle.get("ok") is not True:
            raise _Stop("world_not_ready")
        self.wait("world", {"world"})
        self.tap("open_menu", MENU)
        menu = self.wait("menu", {"main_menu"}, transient={"world"})
        return self.open_pass(menu)

    def open_pass(self, menu):
        if not menu.get("entry_visible"):
            raise _Stop("entry_unconfirmed")
        self.tap("open_battle_pass", ENTRY)
        page = self.wait("entry", {"battle_pass_start", "battle_pass_rewards", "battle_pass_tasks"},
                         transient={"main_menu", "battle_pass_intro"})
        if page["page"] == "battle_pass_start":
            self.tap("start_current_pass", START)
            page = self.wait("start_pass", {"battle_pass_rewards", "battle_pass_tasks"},
                             transient={"battle_pass_start", "battle_pass_intro"})
        return page

    def exit(self, observation):
        if not observation.get("close_visible"):
            raise _Stop("close_not_visible")
        self.tap("close_battle_pass", CLOSE)
        page = self.wait("leave_pass", {"world", "main_menu"}, transient={observation["page"]})
        if page["page"] == "main_menu":
            if not page.get("close_visible"):
                raise _Stop("close_not_visible")
            self.tap("close_menu", CLOSE)
            self.wait("return_world", {"world"}, transient={"main_menu"})

    def tasks(self, before, claim):
        tab = before["tab"]
        entry = self.result["tasks"].setdefault(tab, {
            "before": before, "after": None, "claim_attempted": False,
            "claim_verified": False, "gained_xp": None})
        if not before.get("ledger_verified"):
            raise _Stop("task_ledger_unverified")
        if not claim or before["claim_button"] in {"not_visible", "disabled"}:
            if claim and any(c["status"] == "claimable" for c in before["cards"]):
                raise _Stop("task_claim_control_unconfirmed")
            return before
        if before["claim_button"] != "enabled":
            raise _Stop("task_claim_control_unconfirmed")
        if entry["claim_attempted"]:
            raise _Stop("task_claim_already_attempted")
        entry["claim_attempted"] = True
        self.result["claim_attempts"] += 1
        self.tap("claim_tasks_" + tab, CLAIM)

        def gained(after):
            if (after.get("tab") != tab or not after.get("ledger_verified")
                    or any(c["status"] == "claimable" for c in after["cards"])
                    or before["weekly_xp"][1] != after["weekly_xp"][1]
                    or after["level"] < before["level"]):
                return False
            advanced = after["level"] > before["level"]
            nonregressing = advanced or (after["xp"][1] == before["xp"][1]
                                         and after["xp"][0] >= before["xp"][0])
            return (nonregressing and after["weekly_xp"][0] >= before["weekly_xp"][0]
                    and (after["claim_button"] in {"not_visible", "disabled"} or advanced))

        after = self.wait("claim_tasks_" + tab, {"battle_pass_tasks"},
                          transient={"battle_pass_level_up", "reward_receipt"}, accept=gained)
        entry.update(after=after, claim_verified=True,
                     gained_xp=after["weekly_xp"][0] - before["weekly_xp"][0])
        self.result["claimed_this_run"] = True
        self.result["verified_claims"] += 1
        return after

    def tab(self, page, tab):
        if page.get("tab") == tab:
            return page
        self.tap("open_" + tab, TABS[tab])
        return self.wait("tasks_" + tab, {"battle_pass_tasks"},
                         accept=lambda obs: obs.get("tab") == tab)

    def scan(self, page, *, after=False, claim=False):
        baseline = (page["level"], page["xp"], page["weekly_xp"])
        order = [page["tab"]] + [tab for tab in TABS if tab != page["tab"]]
        for tab in order:
            page = self.tab(page, tab)
            if (page["level"], page["xp"], page["weekly_xp"]) != baseline:
                raise _Stop("cycle_changed_during_scan")
            page = self.tasks(page, claim)
            baseline = (page["level"], page["xp"], page["weekly_xp"])
            if after:
                self.result["tasks"][tab]["after"] = page
        return page


def run_battle_pass(device, claim=True, return_world=True, *, sleep=time.sleep, clock=time.time):
    """One reset-independent sweep, resumable from the currently open pass page.

    Scan daily/weekly/season, claim once on each eligible tab, rescan, then claim
    available rewards once. Never inspect ownership, buy levels, or click Go.
    Only the captured obtained/blank-close receipt is dismissed. Verified exhaustion
    permits a successful claim sweep and exit. Visible-card coverage is explicit;
    pending tasks and next_check_at let a continuous runner revisit fresh state.
    No fixture date, level, cap or previously completed day gates future runs.
    """
    if type(claim) is not bool or type(return_world) is not bool:
        raise ValueError("claim and return_world must be booleans")
    run = _Run(device, sleep, claim, return_world, clock)
    try:
        page = run.enter()
        if page["page"] == "battle_pass_rewards":
            run.tap("open_tasks", TASKS)
            page = run.wait("tasks", {"battle_pass_tasks"}, transient={"battle_pass_rewards"})
        page = run.scan(page, claim=claim)
        if claim:
            page = run.wait("tasks_recheck", {"battle_pass_tasks"})
            page = run.scan(page, after=True)
            for entry in run.result["tasks"].values():
                final = entry["after"]
                if (final["claim_button"] not in {"not_visible", "disabled"}
                        or any(card["status"] == "claimable" for card in final["cards"])):
                    raise _Stop("tasks_not_exhausted")
        run.tap("open_rewards", REWARDS)
        page = run.wait("rewards", {"battle_pass_rewards"}, transient={"battle_pass_tasks"})
        reward = {"before": page, "after": None, "claim_attempted": False,
                  "claim_verified": False}
        run.result["rewards"] = reward
        if claim and page["claim_button"] == "enabled":
            reward["claim_attempted"] = True
            run.result["claim_attempts"] += 1
            run.tap("claim_rewards", CLAIM)
            try:
                page = run.wait("rewards_after", {"battle_pass_rewards"},
                                transient={"reward_receipt"},
                                accept=lambda obs: obs["claim_button"] == "disabled")
            except _Stop as exc:
                if str(exc) == "claim_unverified":
                    raise _Stop("reward_claim_unverified") from exc
                raise
            reward["after"] = page
            reward["claim_verified"] = True
            run.result["claimed_this_run"] = True
            run.result["verified_claims"] += 1
        if claim:
            if page["claim_button"] != "disabled":
                raise _Stop("reward_claim_control_unconfirmed")
            page = run.wait("final_exhausted", {"battle_pass_rewards"},
                            accept=lambda obs: obs["claim_button"] == "disabled")
            run.result["exhausted"] = True
        reward["after"] = page
        if return_world:
            run.exit(page)
        return run.finish("inspected" if not claim else "claims_exhausted", ok=True)
    except _Stop as exc:
        return run.finish(str(exc))
