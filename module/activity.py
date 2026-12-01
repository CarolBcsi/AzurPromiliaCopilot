"""Guarded activity ledger and claim sweep for the native 1280x720 client.

Lifecycle owns reaching world. This module accepts world or an activity page,
never follows a task's Go button, and never promotes an incomplete read to success.
All reported values come from the current frames, not the reference captures.
"""

import json
import re
import time
import unicodedata
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from alasio.base.exception import RequestHumanTakeover
from alasio.base.scheduler.task_entry import alasio_task
from PIL import Image

from module.ocr import parse_progress, recognize
from module.vision import classify

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "activity"
TABS = {"daily": (526, 39), "weekly": (750, 39)}
GIFT = (1029, 53)
CLOSE = (1237, 36)
BOXES = (428, 603, 778, 953, 1129)
_STATUS = {"\u9886\u53d6": "claimable", "\u5df2\u9886\u53d6": "claimed",
           "\u8fdb\u884c\u4e2d": "in_progress", "\u524d\u5f80": "go"}
_PREVIEW = "\u5956\u52b1\u9884\u89c8"
_WAIT_SECONDS = 12.0
_POLL_SECONDS = 0.5
_POLLS = 25
_MAX_SCROLLS = 16
_MAX_BACKFILLS = 6
_MAX_CLAIMS = 24


def _text(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def _valid(rgb):
    return isinstance(rgb, np.ndarray) and rgb.shape == (720, 1280, 3) and rgb.dtype == np.uint8


@lru_cache(maxsize=1)
def _templates():
    specs = json.loads((ASSETS / "anchors.json").read_text())
    for name, spec in specs.items():
        with Image.open(ASSETS / (name + ".png")) as im:
            spec["image"] = np.asarray(im.convert("RGB"))
    return specs


def _match(rgb, name, region=None):
    spec = _templates()[name]
    if region is None:
        x0, y0, x1, y1 = spec["xyxy"]
        region = (x0 - 2, y0 - 2, x1 + 2, y1 + 2)
    x0, y0, x1, y1 = region
    crop = rgb[y0:y1, x0:x1]
    template = spec["image"]
    if crop.shape[0] < template.shape[0] or crop.shape[1] < template.shape[1]:
        return 0.0
    # Match local contours, not the animated character/background visible
    # through the translucent UI. Preserve polarity (open and closed differ).
    def contours(image):
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY).astype(np.float32)
        return gray - cv2.GaussianBlur(gray, (0, 0), 2)
    edge = contours(template)
    scores = cv2.matchTemplate(contours(crop), edge, cv2.TM_CCORR_NORMED,
                               mask=(np.abs(edge) >= 5).astype(np.uint8))
    scores = np.nan_to_num(scores, nan=0.0, posinf=0.0, neginf=0.0)
    _, score, _, (x, y) = cv2.minMaxLoc(scores)
    patch = crop[y:y+template.shape[0], x:x+template.shape[1]]
    # A bright close glyph is required to reject the UI under a blocking veil.
    ink = np.min(template, axis=2) > 225
    if name in ("close", "weekly_close") and np.median(patch[ink]) < 180:
        return 0.0
    return round(max(0.0, float(score)), 4)


def classify_activity(rgb):
    """Selected tab and bright close glyph; animated points labels are not guards."""
    if not _valid(rgb):
        return {"page": "unknown", "reason": "invalid_rgb", "scores": {}}
    close = max(_match(rgb, "close"), _match(rgb, "weekly_close"))
    scores = {kind: min(close, _match(rgb, kind + "_tab")) for kind in TABS}
    found = [kind for kind, score in scores.items() if score >= 0.82]
    page = found[0] if len(found) == 1 else "unknown"
    return {"page": page, "reason": "matched" if page != "unknown" else "weak_anchors",
            "scores": scores}


def _scrollbar(rgb):
    # The thumb is a solid two-pixel white line, not the translucent track.
    strip = rgb[133:542, 1254:1256]
    lit = np.all(strip >= 245, axis=(1, 2))
    changes = np.diff(np.r_[False, lit, False].astype(int))
    runs = [(int(a), int(b)) for a, b in zip(np.where(changes == 1)[0],
                                          np.where(changes == -1)[0]) if b - a >= 30]
    if len(runs) != 1:
        return {"known": False, "top": False, "bottom": False, "thumb": None}
    a, b = runs[0]
    return {"known": True, "top": a <= 3, "bottom": b >= 406,
            "thumb": [a + 133, b + 133]}


def _center(token):
    x0, y0, x1, y1 = token["box"]
    return (x0 + x1) / 2, (y0 + y1) / 2


def _read(ocr, rgb, region, *, line=False):
    return ocr(rgb, region=region, min_confidence=0.5, line=line)


def read_reward_preview(rgb, *, ocr=recognize):
    """Read the known three-item preview; no checks means unclaimed, not claimed.

    The preview is deliberately not a normal list frame: it obscures task rows.
    The caller may dismiss only this recognized popover and must re-read after.
    """
    tokens = _read(ocr, rgb, (290, 465, 1250, 505))
    labels = [t for t in tokens if _text(t["text"]) == _PREVIEW]
    if not labels:
        return None
    if len(labels) != 1:
        return {"verified": False, "reason": "ambiguous_preview"}
    cx, _ = _center(labels[0])
    # The label and pointer are centered on the inspected reward box.
    index = min(range(5), key=lambda i: abs(BOXES[i] - cx))
    if abs(BOXES[index] - cx) > 35:
        return {"verified": False, "reason": "preview_target_unknown"}
    check = _templates()["preview_check"]["image"]
    checks = []
    for offset in (-71, 0, 71):
        x = BOXES[index] + offset
        region = rgb[526:553, max(0, x-17):min(1280, x+19)]
        score = float(cv2.minMaxLoc(cv2.matchTemplate(region, check, cv2.TM_CCOEFF_NORMED))[1])
        green = ((region[:, :, 1].astype(int) - region[:, :, 0] > 35)
                 & (region[:, :, 1].astype(int) - region[:, :, 2] > 15))
        checks.append(score >= 0.72 and int(green.sum()) >= 30)
    return {"threshold": (index + 1) * 20, "checks": checks,
            "verified": all(checks), "reason": "green_checks" if all(checks) else "checks_missing",
            "evidence": labels[0]}


def read_reward_receipt(rgb, *, ocr=recognize):
    """Only a reward title AND an explicit blank-area dismissal prompt permit input."""
    if not _valid(rgb):
        return None
    title = _read(ocr, rgb, (440, 100, 840, 330))
    prompt = _read(ocr, rgb, (360, 560, 920, 690))
    titles = {"\u83b7\u5f97", "\u83b7\u5f97\u5956\u52b1", "\u83b7\u5f97\u7269\u54c1", "\u83b7\u5f97\u9053\u5177"}
    prompts = {"\u70b9\u51fb\u4e0b\u65b9\u7a7a\u767d\u5904\u5173\u95ed", "\u70b9\u51fb\u7a7a\u767d\u5904\u5173\u95ed", "\u70b9\u51fb\u7a7a\u767d\u533a\u57df\u5173\u95ed",
               "\u70b9\u51fb\u4efb\u610f\u5904\u5173\u95ed", "\u70b9\u51fb\u4efb\u610f\u4f4d\u7f6e\u5173\u95ed"}
    if any(_text(t["text"]) in titles for t in title) and any(_text(t["text"]) in prompts for t in prompt):
        return {"page": "reward_receipt", "title": title, "prompt": prompt}
    return None


def _points(rgb, ocr):
    tokens = _read(ocr, rgb, (238, 606, 398, 662))
    digits = sorted((t for t in tokens if re.fullmatch(r"[0-9/]+", _text(t["text"]))),
                    key=lambda t: t["box"][0])
    value = None
    if len(digits) == 1:
        value = parse_progress(_text(digits[0]["text"]))
    elif len(digits) == 2:
        first, second = (_text(t["text"]) for t in digits)
        left = re.fullmatch(r"([0-9]+)(/?)", first)
        right = re.fullmatch(r"/([0-9]+)", second)
        # Mixed font sizes can produce two detections of the same slash.
        overlap = digits[0]["box"][2] > digits[1]["box"][0]
        if left and right and (not left[2] or overlap):
            value = parse_progress(left[1] + "/" + right[1])
    if value is None:
        labels = [t for t in tokens if _text(t["text"]) in
                  ("\u65e5\u6d3b\u8dc3\u5ea6", "\u5468\u6d3b\u8dc3\u5ea6")]
        totals = [t for t in digits if re.fullmatch(r"/[0-9]+", _text(t["text"]))]
        if len(labels) == 1 and len(totals) == 1:
            right = labels[0]["box"][0] - 2
            if 260 <= right <= 340:
                retry = _read(ocr, rgb, (238, 606, right, 662), line=True)
                tokens = tokens + [{**t, "source": "current_line_retry"} for t in retry]
                if len(retry) == 1 and re.fullmatch(r"[0-9]+", _text(retry[0]["text"])):
                    value = parse_progress(_text(retry[0]["text"]) + _text(totals[0]["text"]))
    if value is None or value[1] != 100 or not 0 <= value[0] <= 100:
        return {"current": None, "total": None, "verified": False, "evidence": tokens}
    return {"current": value[0], "total": value[1], "verified": True, "evidence": tokens}


def _rewards(rgb, kind, points, ocr=None):
    rewards = []
    for i, x in enumerate(BOXES):
        threshold = (i + 1) * 20
        region = (x - 24, 618, x + 26, 662)
        opened = _match(rgb, kind + "_open", region)
        if i == 0:
            opened = max(opened, _match(rgb, kind + "_open_first", region))
            if kind == "daily":
                opened = max(opened, _match(rgb, "daily_open_tail", region))
        locked = _match(rgb, "weekly_locked", region)
        if kind == "weekly" and i == 4:
            locked = max(locked, _match(rgb, "weekly_locked_last", region))
        current = points["current"]
        state = "unknown"
        if current is not None and current >= threshold and opened >= 0.82:
            state = "claimed"
        elif current is not None and current < threshold and locked >= 0.82:
            state = "locked"
        evidence = {"open_score": opened, "locked_score": locked}
        xy = [x, 640]
        marker_region = (x + 15, 610, x + 36, 642)
        notice = _match(rgb, "reward_notice", marker_region)
        marker = rgb[610:642, x+15:x+36].astype(int)
        red = (marker[:, :, 0] - marker[:, :, 1] > 45) & (marker[:, :, 0] - marker[:, :, 2] > 25)
        evidence.update(notice_score=notice, notice_red_pixels=int(red.sum()))
        if current is not None and current >= threshold and notice >= 0.72 and red.sum() >= 12:
            state = "claimable"
            evidence["claimable_tag"] = "reward_notice"
        if state == "unknown" and ocr is not None and current is not None and current >= threshold:
            labels = _read(ocr, rgb, (x-45, 595, x+45, 700))
            explicit = [t for t in labels if _text(t["text"]) == "\u9886\u53d6"]
            evidence["labels"] = labels
            if len(explicit) == 1:
                state = "claimable"
                xy = list(map(round, _center(explicit[0])))
        rewards.append({"threshold": threshold, "state": state, "verified": state != "unknown",
                        "xy": xy, "evidence": evidence})
    return rewards


def read_activity(rgb, *, ocr=recognize):
    """Read one viewport independently; this does not assert whole-list coverage."""
    guard = classify_activity(rgb)
    out = {"page": guard["page"], "guard": guard, "rows": [], "partial_rows": [],
           "issues": [], "points": None, "rewards": [], "scroll": None, "preview": None}
    if guard["page"] not in TABS:
        return out
    out["preview"] = read_reward_preview(rgb, ocr=ocr)
    out["points"] = _points(rgb, ocr)
    out["rewards"] = _rewards(rgb, out["page"], out["points"], ocr=ocr)
    out["scroll"] = _scrollbar(rgb)
    if out["preview"] is not None:
        preview = out["preview"]
        if preview["verified"] and out["points"]["verified"]:
            for reward in out["rewards"]:
                if reward["threshold"] == preview["threshold"] <= out["points"]["current"]:
                    reward.update(state="claimed", verified=True)
                    reward["evidence"]["preview"] = preview
        return out
    # Keep separate fields and original OCR evidence; progress never sets status.
    tokens = _read(ocr, rgb, (650, 125, 1239, 550))
    points_tokens = _read(ocr, rgb, (573, 125, 628, 550))
    left = [t for t in tokens if t["box"][0] < 1100 and t["box"][2] <= 1110]
    statuses = [t for t in tokens if t["box"][0] >= 1120]
    progress = [t for t in left if parse_progress(_text(t["text"])) is not None]
    titles = [t for t in left if re.search(r"[\u4e00-\u9fff]", t["text"])]
    for title in titles:
        _, ty = _center(title)
        matches = [p for p in progress if 12 <= _center(p)[1] - ty <= 36]
        if not matches and 145 <= ty <= 510:
            candidates = [t for t in left if 12 <= _center(t)[1] - ty <= 36]
            if len(candidates) <= 1:
                x0, y0, x1, y1 = (candidates[0]["box"] if candidates else
                                   (655, round(ty+10), 765, round(ty+38)))
                box = (max(650, x0-6), y0-2, min(1105, max(x1+6, x0+84)), min(550, y1+5))
                a, b, c, d = box
                enlarged = cv2.resize(rgb[b:d, a:c], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
                retry = _read(ocr, enlarged, (0, 0, enlarged.shape[1], enlarged.shape[0]), line=True)
                retry = [{**p, "box": list(box), "scale": 2} for p in retry]
                matches = [{**p, "source": "progress_line_retry", "initial": candidates}
                           for p in retry if parse_progress(_text(p["text"])) is not None]
        if len(matches) != 1:
            out["partial_rows"].append(title)
            if 155 < ty < 510:
                out["issues"].append({"reason": "row_progress_unreadable", "title": title["text"]})
            continue
        p = matches[0]
        current, total = parse_progress(_text(p["text"]))
        center = (ty + _center(p)[1]) / 2
        status_tokens = [s for s in statuses if abs(_center(s)[1] - center) <= 18]
        status = "unknown"
        text = "".join(_text(t["text"]) for t in sorted(status_tokens, key=lambda t: t["box"][0]))
        status = "go" if text in ("\u524d\u5f80>", "\u524d\u5f80\u203a", "\u524d\u5f80\u300b") else _STATUS.get(text, "unknown")
        awards = [t for t in points_tokens if abs(_center(t)[1] - _center(p)[1]) <= 15]
        award = None
        if len(awards) == 1:
            match = re.fullmatch(r"[xX\u00d7]?([0-9]{1,3})", _text(awards[0]["text"]))
            if match:
                award = int(match[1])
        row = {"title": title["text"], "key": _text(title["text"]),
               "current": current, "total": total, "status": status, "points": award,
               "remaining": max(0, total - current), "verified": status != "unknown" and award is not None,
               "claim_xy": [1180, round(center)],
               "evidence": {"title": title, "progress": p, "status": status_tokens, "points": awards}}
        if not row["verified"] and (title["box"][1] <= 126 or p["box"][3] >= 548
                                    or any(t["box"][3] >= 548 for t in awards)):
            out["partial_rows"].append(title)
            continue
        if current > total or (status in ("claimed", "claimable") and current != total):
            row["verified"] = False
            out["issues"].append({"reason": "inconsistent_row", "title": title["text"]})
        out["rows"].append(row)
    if not out["rows"]:
        out["issues"].append({"reason": "empty_list"})
    for p in progress:
        if 165 < _center(p)[1] < 510 and not any(r["evidence"]["progress"] == p for r in out["rows"]):
            out["issues"].append({"reason": "row_title_unreadable", "evidence": p})
    for award in points_tokens:
        if (160 < _center(award)[1] < 535 and award["box"][3] < 548
                and not any(award in r["evidence"]["points"] for r in out["rows"])):
            out["issues"].append({"reason": "row_unreadable", "evidence": award})
    for status in statuses:
        if 160 < _center(status)[1] < 510 and not any(status in r["evidence"]["status"] for r in out["rows"]):
            out["issues"].append({"reason": "row_unreadable", "evidence": status})
    return out


class _Stop(Exception):
    pass


def goal_verified(observation):
    points = observation.get("points") or {}
    rewards = observation.get("rewards", [])
    return (points.get("verified") is True and points.get("current") == points.get("total") == 100
            and len(rewards) == 5 and {r.get("threshold") for r in rewards} == {20, 40, 60, 80, 100}
            and all(r.get("verified") is True and r.get("state") == "claimed" for r in rewards))


def run_activity(device, kind="daily", *, claim=True, ocr=recognize, sleep=time.sleep,
                 scroll=None, max_scrolls=_MAX_SCROLLS, return_world=True, goal_only=False):
    """Return a JSON ledger. ok/done mean 100 points AND verified claimed rewards.

    read_ok means a verified inventory, or the explicitly scoped goal_only receipt.
    A 40/100
    weekly read is useful but cannot be mistaken for successful DailyActivity.
    scroll is an optional callable(direction: "up" or "down", toward that end
    of the list). Default uses device.scroll_list if supplied, else device.swipe
    with a short overlapping gesture entirely inside the guarded task list.
    No task execution, reset, generic back input, or blind claim retry occurs.
    """
    if kind not in TABS:
        raise ValueError("kind must be daily or weekly")
    if type(max_scrolls) is not int or not 1 <= max_scrolls <= 32:
        raise ValueError("max_scrolls must be 1..32")
    if type(claim) is not bool or type(return_world) is not bool or type(goal_only) is not bool:
        raise ValueError("claim and return_world must be booleans")
    result = {"ok": False, "done": False, "read_ok": False, "reason": None,
              "kind": kind, "serial": str(device.serial), "initial_page": "unknown",
              "final_page": "unknown", "points": None, "rewards": [], "tasks": [],
              "pending": [], "requirements": [], "states": [], "actions": [],
              "coverage": {"top": False, "bottom": False, "complete": False}, "issues": []}
    ledger = {}
    operation = None
    claims = 0
    missing_titles = set()
    pending_claims = {}
    claimed_rewards = {}
    scroll_distance = 100
    backfill_scrolls = 0
    started = time.monotonic()
    frame = None

    def stop(reason):
        raise _Stop(reason)

    def observe(phase):
        nonlocal operation, frame
        operation = "screenshot"
        rgb = frame = device.screenshot()
        observation = classify_activity(rgb)
        if observation["reason"] == "invalid_rgb":
            stop("invalid_rgb")
        if observation["page"] == "unknown":
            observation = classify(rgb)
        result["final_page"] = observation["page"]
        result["states"].append({"phase": phase, "elapsed_s": round(time.monotonic() - started, 3),
                                 **observation})
        return observation

    def wait(phase, allowed, detail=False, *, transient=(), changed=None,
             timeout_reason="unconfirmed_page", receipt=False):
        nonlocal operation
        previous = None
        last_detail = None
        deadline = time.monotonic() + _WAIT_SECONDS
        for poll in range(_POLLS):
            if poll:
                sleep(_POLL_SECONDS)
            ob = observe(phase)
            page = ob["page"]
            if page not in (*allowed, *transient, "unknown"):
                stop("unexpected_page")
            if receipt and page == previous == "unknown":
                operation = "ocr"
                popup = read_reward_receipt(frame, ocr=ocr)
                if popup is not None:
                    result["states"][-1].update(popup)
                    action("dismiss_reward_receipt", device.tap, 640, 640)
                    # A second receipt cannot trigger a second dismissal.
                    return wait(phase, allowed, detail, transient=transient, changed=changed,
                                timeout_reason=timeout_reason)
            if page in allowed and page == previous:
                if detail:
                    operation = "ocr"
                    ob = read_activity(frame, ocr=ocr)
                    result["states"][-1].update(ob)
                    last_detail = ob
                readable = (not detail or ob.get("preview") is not None or
                            (goal_only and goal_verified(ob)) or
                            (ob["points"]["verified"] and not ob["issues"]
                             and bool(ob["rows"]) and all(r["verified"] for r in ob["rows"])))
                if readable and (changed is None or changed(ob)):
                    return ob
            previous = page
            if time.monotonic() >= deadline:
                break
        # Preserve the actual unread fields for the caller's diagnostic ledger.
        if last_detail is not None and changed is None:
            return last_detail
        stop(timeout_reason)

    def action(name, function, *args):
        nonlocal operation
        operation = name
        event = {"name": name, "args": list(args), "source_state_index": len(result["states"]) - 1,
                 "elapsed_s": round(time.monotonic() - started, 3), "outcome": "unconfirmed"}
        result["actions"].append(event)
        result["final_page"] = "unknown"
        function(*args)
        event["outcome"] = "sent"
        sleep(0.8)
        return event

    def scroll_list(direction, before, *, backfill=False, distance=None):
        if before["preview"] is not None:
            stop("reward_preview_obscures_list")
        if not before["scroll"] or not before["scroll"]["known"]:
            stop("scroll_position_unknown")
        fn = scroll if scroll is not None else getattr(device, "scroll_list", None)
        if fn is not None:
            event = action("scroll_" + direction, fn, direction)
        elif callable(getattr(device, "swipe", None)):
            distance = scroll_distance if distance is None else distance
            start, end = (340, 340 + distance) if direction == "up" else (440, 440 - distance)
            event = action("scroll_" + direction, device.swipe, 900, start, 900, end,
                           1200 if backfill else 1100)
        else:
            stop("scroll_unavailable")
        if backfill:
            event["backfill"] = True
        return wait("scroll_" + direction, (kind,), detail=True,
                    changed=lambda ob: ob["scroll"] and ob["scroll"]["known"]
                    and _position(ob) != _position(before),
                    timeout_reason=("scroll_coverage_gap" if backfill else
                                    "scroll_stalled_before_" + ("top" if direction == "up" else "bottom")))

    def absorb(ob):
        if ob["preview"] is not None:
            stop("reward_preview_obscures_list")
        previous_points = result["points"]
        result["points"] = ob["points"]
        result["rewards"] = ob["rewards"]
        if not ob["points"]["verified"]:
            stop("points_unreadable")
        if previous_points and ob["points"]["current"] < previous_points["current"]:
            stop("activity_reset_or_regression")
        if ob["issues"]:
            result["issues"].extend(ob["issues"])
            stop("list_unreadable")
        for reward in ob["rewards"]:
            threshold = reward["threshold"]
            if reward["verified"] and reward["state"] == "claimed":
                claimed_rewards[threshold] = len(result["states"]) - 1
            elif reward["state"] == "unknown" and threshold in claimed_rewards:
                reward.update(state="claimed", verified=True)
                reward.setdefault("evidence", {})["claimed_state_index"] = claimed_rewards[threshold]
        for partial in ob["partial_rows"]:
            missing_titles.add(_text(partial["text"]))
        for row in ob["rows"]:
            key = row["key"]
            prior = ledger.get(key)
            pending = pending_claims.get(key)
            if pending and row["verified"] and row["status"] == "claimed":
                before, event = pending
                if (row["current"], row["total"], row["points"]) != (
                        before["current"], before["total"], before["points"]):
                    stop("claim_unverified")
                event.update(outcome="claimed_verified", verification_state_index=len(result["states"]) - 1)
                row = {**row, "before_claim": before}
                del pending_claims[key]
            if prior and (row["total"] != prior["total"] or row["points"] != prior["points"]
                          or row["current"] < prior["current"]
                          or (prior["status"] == "claimed" and row["status"] != "claimed")):
                stop("activity_reset_or_regression")
            ledger[key] = {**(prior or {}), **row,
                           "observations": prior["observations"] if prior else []}
            ledger[key]["observations"].append(len(result["states"]) - 1)

    def restore_overlap(before, ob, source_index):
        nonlocal scroll_distance, backfill_scrolls
        record = {"source_state_index": source_index, "jump_state_index": len(result["states"]) - 1,
                  "steps": [], "outcome": "unresolved"}
        result.setdefault("backfills", []).append(record)
        scroll_distance = 50
        distance = 50
        previous_direction = None
        # A skipped viewport is evidence, not coverage. Return to the connected
        # prefix and rescan downward; even a skipped bottom cannot complete it.
        absorb(ob)
        while not _overlap(before, ob):
            if backfill_scrolls >= _MAX_BACKFILLS:
                record["reason"] = "backfill_limit"
                stop("scroll_coverage_gap")
            if not ob["scroll"] or not ob["scroll"]["known"]:
                stop("scroll_position_unknown")
            offset = ob["scroll"]["thumb"][0] - before["scroll"]["thumb"][0]
            if abs(offset) <= 3:
                record["reason"] = "changed_rows_at_same_position"
                stop("scroll_coverage_gap")
            direction = "up" if offset > 0 else "down"
            if previous_direction is not None and direction != previous_direction:
                distance = 25
            previous_direction = direction
            backfill_scrolls += 1
            ob = scroll_list(direction, ob, backfill=True, distance=distance)
            record["steps"].append(len(result["states"]) - 1)
            absorb(ob)
        record.update(outcome="overlap_restored", resume_state_index=len(result["states"]) - 1,
                      overlap_keys=sorted(_overlap(before, ob)))
        return ob

    def claim_rows(ob):
        nonlocal claims
        while claim:
            candidates = [r for r in ob["rows"] if r["verified"] and r["status"] == "claimable"
                          and r["key"] not in pending_claims]
            if not candidates:
                break
            if claims >= _MAX_CLAIMS:
                stop("claim_limit")
            row = candidates[0]
            event = action("claim_row", device.tap, *row["claim_xy"])
            claims += 1
            pending_claims[row["key"]] = (ledger[row["key"]], event)
            after = wait("verify_claim", (kind,), detail=True,
                         changed=lambda ob: ob["preview"] is None and not any(
                             r["key"] == row["key"] and r["status"] == "claimable" for r in ob["rows"]),
                         timeout_reason="claim_unverified", receipt=True)
            if after["preview"] is not None:
                stop("claim_unverified")
            # Claimed tasks are sorted to the bottom. Disappearance/points alone
            # is not proof: keep the receipt pending until the same row is read.
            event["outcome"] = "awaiting_claimed_row"
            absorb(after)
            ob = after
        return ob

    def claim_rewards(ob):
        nonlocal claims
        attempted = set()
        while claim:
            ready = [r for r in ob["rewards"] if r["state"] in ("claimable", "unknown")
                     and ob["points"]["verified"] and r["threshold"] <= ob["points"]["current"]]
            if not ready:
                return ob
            ready.sort(key=lambda r: r["state"] == "unknown")
            if claims >= _MAX_CLAIMS:
                stop("claim_limit")
            reward = ready[0]
            if reward["threshold"] in attempted:
                stop("reward_claim_unverified")
            attempted.add(reward["threshold"])
            event = action("claim_reward" if reward["state"] == "claimable" else "inspect_reward",
                           device.tap, *reward["xy"])
            claims += 1
            after = wait("verify_reward", (kind,), detail=True,
                         changed=lambda ob: any(r["threshold"] == reward["threshold"]
                                                and r["state"] == "claimed" and r["verified"]
                                                for r in ob["rewards"]),
                         timeout_reason="reward_claim_unverified", receipt=True)
            matching = [r for r in after["rewards"] if r["threshold"] == reward["threshold"]]
            if len(matching) != 1 or matching[0]["state"] != "claimed" or not matching[0]["verified"]:
                stop("reward_claim_unverified")
            event["outcome"] = "claimed_verified"
            event["verification_state_index"] = len(result["states"]) - 1
            if after["preview"] is not None:
                if not after["preview"]["verified"]:
                    stop("reward_claim_unverified")
                action("dismiss_reward_preview", device.tap, 950, 90)
                after = wait("dismiss_reward_preview", (kind,), detail=True)
            absorb(after)
            ob = after
        return ob

    try:
        initial = wait("initial", ("world", "daily", "weekly"), receipt=True)
        result["initial_page"] = initial["page"]
        if initial["page"] == "world":
            action("open_activity", device.tap, *GIFT)
            initial = wait("open_activity", ("daily", "weekly"), transient=("world",))
        if initial["page"] != kind:
            action("select_" + kind, device.tap, *TABS[kind])
            wait("select_" + kind, (kind,), transient=(initial["page"],))
        ob = wait("read", (kind,), detail=True)
        if goal_only and goal_verified(ob):
            confirmed = wait("confirm_goal", (kind,), detail=True)
            if goal_verified(confirmed):
                result.update(points=confirmed["points"], rewards=confirmed["rewards"],
                              goal_verified=True, coverage={"top": False, "bottom": False,
                                                            "complete": False, "scope": "activity_goal"})
                if return_world:
                    action("close_activity", device.tap, *CLOSE)
                    wait("close_activity", ("world",), transient=(kind,))
                result.update(ok=True, done=True, read_ok=True, reason="activity_complete",
                              human_takeover=False)
                return result
        if ob["preview"] is not None:
            if "threshold" not in ob["preview"]:
                stop("unknown_reward_preview")
            result["reward_preview"] = ob["preview"]
            # Only the known reward preview can be dismissed on the empty header.
            action("dismiss_reward_preview", device.tap, 950, 90)
            ob = wait("dismiss_reward_preview", (kind,), detail=True)
        for _ in range(max_scrolls + 1):
            if ob["scroll"] is None or not ob["scroll"]["known"]:
                stop("scroll_position_unknown")
            if ob["scroll"]["top"]:
                result["coverage"]["top"] = True
                break
            if _ == max_scrolls:
                stop("top_not_reached")
            ob = scroll_list("up", ob)
        for _ in range(max_scrolls + 1):
            absorb(ob)
            ob = claim_rows(ob)
            if not ob["scroll"]["known"]:
                stop("scroll_position_unknown")
            if ob["scroll"]["bottom"]:
                result["coverage"]["bottom"] = True
                break
            if _ == max_scrolls:
                stop("bottom_not_reached")
            before = ob
            source_index = len(result["states"]) - 1
            ob = scroll_list("down", before)
            # Positive overlapping row identities prevent a long swipe skipping tasks.
            if not _overlap(before, ob):
                ob = restore_overlap(before, ob, source_index)
        if pending_claims:
            stop("claim_unverified")
        ob = claim_rewards(ob)
        unread = missing_titles - ledger.keys()
        # Clipped titles can lose one glyph although overlapping full rows
        # already prove coverage. Resolve only unique same-length variants;
        # never use approximate text to authorize a claim or resource input.
        unread = {title for title in unread if len([
            key for key in ledger if len(title) == len(key) and len(title) >= 8
            and re.findall(r"\d+", title) == re.findall(r"\d+", key)
            and sum(a != b for a, b in zip(title, key)) == 1]) != 1}
        if unread:
            result["issues"].append({"reason": "unresolved_partial_rows", "titles": sorted(unread)})
        result["coverage"]["complete"] = (result["coverage"]["top"] and result["coverage"]["bottom"]
                                           and not unread and not result["issues"] and bool(ledger))
        result["read_ok"] = (result["coverage"]["complete"] and all(r["verified"] for r in ledger.values())
                             and all(r["verified"] for r in result["rewards"]))
        result["done"] = (result["read_ok"] and result["points"]["current"] == 100
                          and all(r["state"] == "claimed" for r in result["rewards"])
                          and not any(r["status"] == "claimable" for r in ledger.values()))
        if return_world:
            action("close_activity", device.tap, *CLOSE)
            wait("close_activity", ("world",), transient=(kind,))
        result["ok"] = result["done"]
        result["reason"] = "activity_complete" if result["done"] else "pending_requirements"
    except _Stop as exc:
        result["reason"] = str(exc)
        result["ok"] = result["done"] = False
    except Exception as exc:  # noqa: BLE001 - sanitized device/OCR boundary
        result["reason"] = f"{operation}_error"
        result["error_type"] = type(exc).__name__
        result["ok"] = result["done"] = False
    result["tasks"] = list(ledger.values())
    result["pending"] = [{k: r[k] for k in ("title", "current", "total", "remaining", "status", "points")}
                         for r in result["tasks"] if r["status"] != "claimed" or not r["verified"]]
    if not result["coverage"]["complete"]:
        result["requirements"].append({"type": "complete_list_read"})
    if not result["points"] or result["points"]["current"] is None:
        result["requirements"].append({"type": "read_activity_points"})
    elif result["points"]["current"] < 100:
        result["requirements"].append({"type": "earn_activity_points", "remaining": 100 - result["points"]["current"]})
    for reward in result["rewards"]:
        if reward["state"] != "claimed":
            result["requirements"].append({"type": "reward", "threshold": reward["threshold"], "state": reward["state"]})
    for row in result["tasks"]:
        if not row["verified"] or row["status"] == "claimable":
            result["requirements"].append({"type": "verify_task" if not row["verified"] else "claim_task",
                                           "title": row["title"]})
    result["human_takeover"] = not result["ok"]
    return result


def _signature(ob):
    if "rows" not in ob:
        return ob["page"]
    points = ob["points"]
    preview = ob["preview"]
    return (ob["page"], (points["current"], points["total"], points["verified"]),
            None if preview is None else (preview.get("threshold"), preview["verified"]),
            [(r["key"], r["current"], r["total"], r["status"], r["points"])
             for r in ob["rows"]])


def _position(ob):
    scroll = ob.get("scroll") or {}
    # Quantize the scrollbar to ignore one-pixel raster jitter, not OCR boxes.
    thumb = scroll.get("thumb")
    return (scroll.get("top"), scroll.get("bottom"),
            tuple(round(v / 4) for v in thumb) if thumb else None)


def _overlap(before, after):
    return ({r["key"] for r in before["rows"] if r["verified"]}
            & {r["key"] for r in after["rows"] if r["verified"]})


class ActivityTask:
    def __init__(self, config, device):
        self.config, self.device = config, device

    def _run(self, kind):
        report = run_activity(self.device, kind)
        if not report["ok"]:
            raise RequestHumanTakeover(json.dumps(report, ensure_ascii=False))
        return report

    @alasio_task("DailyActivity")
    def daily(self):
        return self._run("daily")

    @alasio_task("WeeklyActivity")
    def weekly(self):
        return self._run("weekly")
