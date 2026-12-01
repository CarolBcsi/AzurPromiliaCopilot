"""Evidence-gated free rewards. No device access occurs during import/detection."""

import hashlib
import json
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from module.lifecycle import ensure_world
from module.ocr import parse_integer, parse_progress, recognize
from module.vision import classify


_ASSETS = Path(__file__).resolve().parents[1] / "assets" / "rewards"
_MENU = (60, 46)
_MAIL = (234, 108)
_CLAIM_MAIL = (448, 597)
_EVENTS = (909, 36)
_SIGNIN = (1141, 370)
_CLOSE = (1237, 36)
_POLLS = 6
_SIGNIN_POLLS = 12
_INTERVAL = 0.35
_SETTLE = 1.0
_MAIL_TEXT = {
    "title": (853, 75, 915, 111),
    "all": (65, 151, 138, 173),
    "unread_label": (65, 249, 138, 274),
    "total": (76, 173, 127, 191),
    "unread": (92, 272, 110, 290),
    "claim": (410, 584, 486, 613),
}
_SIGNIN_DAYS = (347, 444, 541, 639, 736, 833, 931)


def _next_reset(clock):
    now = datetime.fromtimestamp(clock(), timezone.utc)
    reset = now.replace(hour=20, minute=0, second=0, microsecond=0)
    if reset <= now:
        reset += timedelta(days=1)
    return reset.isoformat()


@lru_cache(maxsize=1)
def _templates():
    result = {}
    for name, spec in json.loads((_ASSETS / "anchors.json").read_text()).items():
        with Image.open(_ASSETS / (name + ".png")) as image:
            template = np.asarray(image).copy()
        x0, y0, x1, y1 = spec["box"]
        expected = (y1 - y0, x1 - x0)
        if template.shape[:2] != expected:
            raise ValueError(f"Invalid reward template: {name}")
        result[name] = (spec, template)
    return result


def _crop(rgb, box):
    x0, y0, x1, y1 = box
    return rgb[y0:y1, x0:x1]


def _matches(rgb, name):
    spec, template = _templates()[name]
    crop = _crop(rgb, spec["box"]).astype(np.int16)
    if spec.get("kind") == "green_mask":
        r, g, b = crop.transpose(2, 0, 1)
        green = (g > r + 35) & (g > b + 10) & (g > 150)
        mask = template > 0
        return bool(mask.sum() >= 20 and green[mask].mean() >= 0.9
                    and green[~mask].mean() < 0.10)
    difference = np.abs(crop - template.astype(np.int16))
    # Absolute colour rejects dim overlays; local outliers reject an extra row
    # or reward even when most of its large background remains unchanged.
    return bool(difference.mean() <= spec.get("max_mean", 8)
                and (difference.max(axis=2) > 25).mean() < spec.get("max_outliers", 0.01))


@lru_cache(maxsize=2)
def _glyph_edges(name):
    spec, template = _templates()[name]
    lum = template.astype(np.int16).mean(axis=2)
    h, w = lum.shape
    edges = []
    for dy, dx in ((-2, 0), (2, 0), (0, -2), (0, 2)):
        inside, outside = lum[2:-2, 2:-2], lum[2+dy:h-2+dy, 2+dx:w-2+dx]
        y, x = np.nonzero((inside >= 200) & (inside - outside >= 35))
        edges.append((y + 2, x + 2, y + 2 + dy, x + 2 + dx))
    return spec["box"], np.concatenate(edges, axis=1)


def _glyph_matches(rgb, name):
    # Match the static white title strokes, not the animated landscape behind it.
    box, (iy, ix, oy, ox) = _glyph_edges(name)
    x0, y0, x1, y1 = box
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            lum = _crop(rgb, (x0+dx, y0+dy, x1+dx, y1+dy)).astype(np.int16).mean(axis=2)
            ink = lum[iy, ix]
            support = np.clip(ink - lum[oy, ox] - 2, 0, 24) * (ink >= 180)
            if support.mean() / 24 >= 0.80:
                return True
    return False


def _line(rgb, box):
    rows = recognize(rgb, region=box, min_confidence=0.85, line=True)
    if len(rows) != 1 or not 0.85 <= rows[0]["confidence"] <= 1:
        return None
    return rows[0]["text"].strip()


def _mail_button(rgb, text):
    if text != "\u5168\u90e8\u9886\u53d6":
        return "unknown"
    fill = np.concatenate([_crop(rgb, box).reshape(-1, 3) for box in
                           ((379, 590, 411, 607), (486, 590, 516, 607))])
    label = _crop(rgb, _MAIL_TEXT["claim"])
    dark = ((fill >= 35) & (fill <= 75)).all(axis=1).mean() > 0.95
    light = (fill >= 235).all(axis=1).mean() > 0.95
    if dark and (label.min(axis=2) > 180).sum() >= 60:
        return "dark"
    if light and (label.max(axis=2) < 140).sum() >= 60:
        return "light"
    return "unknown"


def _mail_rows(rgb, total):
    """Detect complete paper rows; counts never stand in for per-mail proof."""
    if total is None or total[1] != 1000 or not 1 <= total[0] <= 5:
        return {"complete": False, "rows": []}, None
    paper = (rgb[105:570, 160:536].min(axis=2) >= 250).astype(np.uint8)*255
    paper = cv2.morphologyEx(paper, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(paper, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = sorted((cv2.boundingRect(c) for c in contours if cv2.contourArea(c) > 10000),
                   key=lambda b: b[1])
    rows, selected_title = [], None
    for x, y, width, height in boxes:
        if not (350 <= width <= 374 and 65 <= height <= 85 and y+height < 465):
            return {"complete": False, "rows": []}, None
        x, y = x+160, y+105
        title = _line(rgb, (245, y+10, 510, y+38))
        if not title:
            return {"complete": False, "rows": []}, None
        title = unicodedata.normalize("NFKC", title)
        borders = [_crop(rgb, box).astype(int) for box in (
            (x-5, y+5, x+2, y+height-5), (x+width-2, y+5, min(539, x+width+4), y+height-5))]
        selected = all(((edge[:, :, 1] > edge[:, :, 0]+20)
                        & (edge[:, :, 2] > edge[:, :, 0]+20)
                        & (edge[:, :, 1] > 170)).sum() >= 35 for edge in borders)
        rows.append({"key": hashlib.sha256(title.encode()).hexdigest()[:20],
                     "xy": [350, y+height//2], "selected": selected})
        if selected:
            selected_title = title
    complete = (len(rows) == total[0] and len({row["key"] for row in rows}) == len(rows)
                and sum(row["selected"] for row in rows) == 1)
    return {"complete": complete, "rows": rows}, selected_title


def _selected_mail(rgb, inventory, selected_title, proof):
    result = {"key": None, "state": "unknown", "attachment_quantity": None}
    if not inventory["complete"] or not selected_title:
        return result
    heading = _line(rgb, (597, 143, 1185, 174))
    if heading is None or unicodedata.normalize("NFKC", heading) != selected_title:
        return result
    result["key"] = next(row["key"] for row in inventory["rows"] if row["selected"])
    quantity_text = _line(rgb, (615, 534, 685, 556))
    quantity = parse_integer(quantity_text) if quantity_text else None
    if quantity is None or quantity <= 0 or not proof["other_attachments"]:
        return result
    result["attachment_quantity"] = quantity
    insets = [_crop(rgb, box).astype(int) for box in ((611, 466, 620, 480), (678, 466, 686, 480))]
    bright = all((tile.min(2) >= 185).mean() > 0.9 for tile in insets)
    dim = all(((tile.min(2) >= 75) & (tile.max(2) <= 155)).mean() > 0.9 for tile in insets)
    claim = _line(rgb, (1050, 581, 1120, 609)) == "\u9886\u53d6"
    fill = _crop(rgb, (992, 586, 1030, 604))
    claim_visible = claim and ((fill >= 35) & (fill <= 75)).all(2).mean() > 0.95
    delete = _line(rgb, (830, 581, 943, 610)) == "\u5220\u9664"
    centered_delete = delete and all((_crop(rgb, box).min(2) >= 235).mean() > 0.95
                                    for box in ((800, 589, 830, 606), (940, 589, 975, 606)))
    if bright and not proof["claimed_tick"] and claim_visible:
        result["state"] = "claimable"
    elif dim and proof["claimed_tick"] and centered_delete and not claim_visible:
        result["state"] = "claimed"
    return result


def _events(rgb, observation):
    if (_line(rgb, (76, 24, 125, 56)) != "\u6d3b\u52a8"
            or _line(rgb, (134, 173, 278, 205)) != "\u542f\u884c\u798f\u5229\u6307\u5357"):
        return {**observation, "reason": "events_ocr_unconfirmed"}
    link = (_line(rgb, (975, 226, 1054, 254)) == "\u4e03\u65e5\u7b7e\u5230"
            and _line(rgb, (1120, 355, 1164, 383)) == "\u524d\u5f80")
    return {**observation, "page": "events", "reason": "events_matched", "signin_link": link}


def _signin_tick(rgb, x):
    _, mask = _templates()["signin_tick"]
    strokes, spaces = mask == 255, mask == 127
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            tile = _crop(rgb, (x - 13 + dx, 593 + dy, x + 13 + dx, 615 + dy)).astype(np.int16)
            bright = (tile.min(axis=2) > 190) & (np.ptp(tile, axis=2) < 40)
            if bright[strokes].mean() >= 0.80 and bright[spaces].mean() < 0.25:
                return True
    return False


def _signin_highlight(rgb, x):
    # Captured day-five ready selector: a descending white pointer AND warm
    # borders on both sides. A white future tile or item icon is not eligible.
    border = []
    for box in ((x-41, 576, x-36, 633), (x+36, 576, x+41, 633)):
        r, g, b = _crop(rgb, box).astype(np.int16).transpose(2, 0, 1)
        border.append(((r >= 200) & (g >= 150) & (b >= 90)
                       & (r - b >= 20) & (r - g >= 8)).mean() >= 0.40)
    yy, xx = np.mgrid[0:7, -7:8]
    triangle = np.abs(xx) <= 6 - yy
    pointer = False
    for y in range(513, 521):
        roi = _crop(rgb, (x-7, y, x+8, y+7)).astype(np.int16)
        bright = (roi.min(axis=2) > 210) & (np.ptp(roi, axis=2) < 40)
        if bright[triangle].mean() >= 0.80 and bright[~triangle].mean() < 0.20:
            pointer = True
            break
    return bool(pointer and all(border))


def _signin_indicators(rgb):
    # Exact status labels only. Dialogue mentioning today's gift is not eligibility.
    rows = recognize(rgb, region=(300, 515, 985, 685), min_confidence=0.9)
    labels = {row["text"].strip() for row in rows if 0.9 <= row["confidence"] <= 1}
    return {"eligible_claim_detected": bool(labels & {
                "\u9886\u53d6", "\u53ef\u9886\u53d6", "\u4eca\u65e5\u53ef\u9886\u53d6"}),
            "today_claimed_detected": bool(labels & {
                "\u4eca\u65e5\u5df2\u9886\u53d6", "\u4eca\u65e5\u5df2\u7b7e\u5230"})}


def _signin(rgb, observation):
    # The stylized second glyph is inconsistently read as self/white/hundred.
    # Its shape is checked above; OCR reads the stable title suffix instead.
    title = (_line(rgb, (230, 77, 336, 125)) == "\u661f\u6d77"
             and _line(rgb, (242, 126, 355, 173)) == "\u7684\u793c\u8d60"
             and _line(rgb, (140, 136, 205, 157)) == "\u6c38\u4e45\u5f00\u653e")
    if not title:
        return {**observation, "reason": "signin_ocr_unconfirmed"}
    days = []
    for day, x in enumerate(_SIGNIN_DAYS, 1):
        number = _line(rgb, (x - 14, 550, x + 14, 571)) == f"{day:02d}"
        # The item art/glint crosses the old central strip, especially day 03.
        # Require matching fill in both the left inset and below the quantity.
        fills = [_crop(rgb, box).astype(np.int16) for box in
                 ((x - 28, 623, x - 18, 632), (x - 20, 655, x + 20, 661))]
        gray = all(((fill.min(axis=2) >= 40) & (fill.max(axis=2) <= 160)
                    & (np.ptp(fill, axis=2) < 40)).mean() > 0.9 for fill in fills)
        white = all((fill.min(axis=2) >= 205).mean() > 0.9 for fill in fills)
        tick = _signin_tick(rgb, x)
        highlight = _signin_highlight(rgb, x)
        state = ("claimed" if number and gray and tick else
                 "ready" if number and white and not tick and highlight else
                 "future" if number and white and not tick else "unknown")
        days.append({"day": day, "number_verified": number, "tick": tick,
                     "highlight": highlight, "state": state})
    prefix = 0
    while prefix < len(days) and days[prefix]["state"] == "claimed":
        prefix += 1
    ready = prefix + 1 if prefix < 7 and days[prefix]["state"] == "ready" else None
    expected = ["claimed"] * prefix + (["ready"] if ready else [])
    expected += ["future"] * (7 - len(expected))
    valid = [d["state"] for d in days] == expected
    return {**observation, "page": "sign_in", "reason": "signin_matched",
            "content": "gifts_from_the_stars", "days": days, "layout_verified": valid,
            "claimed_prefix": prefix, "all_claimed": valid and prefix == 7,
            "ready_day": ready if valid else None,
            **_signin_indicators(rgb)}


def _receipt(rgb, observation):
    # The generic receipt was captured after the weekly 60-point chest claim.
    titles = {"\u83b7\u5f97", "\u83b7\u5f97\u5956\u52b1", "\u83b7\u5f97\u7269\u54c1", "\u83b7\u5f97\u9053\u5177"}
    captured_prompt = "\u70b9\u51fb\u4e0b\u65b9\u7a7a\u767d\u5904\u5173\u95ed"
    prompts = {captured_prompt, "\u70b9\u51fb\u7a7a\u767d\u5904\u5173\u95ed", "\u70b9\u51fb\u7a7a\u767d\u533a\u57df\u5173\u95ed",
               "\u70b9\u51fb\u4efb\u610f\u5904\u5173\u95ed", "\u70b9\u51fb\u4efb\u610f\u4f4d\u7f6e\u5173\u95ed"}

    def matched(region, labels):
        for row in recognize(rgb, region=region, min_confidence=0.95):
            if row["text"].strip() not in labels or not 0.95 <= row["confidence"] <= 1:
                continue
            x0, y0, x1, y1 = row["box"]
            if not (region[0] <= x0 < x1 <= region[2] and region[1] <= y0 < y1 <= region[3]):
                continue
            luminance = _crop(rgb, row["box"]).mean(axis=2)
            if np.percentile(luminance, 95) - np.percentile(luminance, 5) >= 60:
                return row["text"].strip()
        return None

    title = matched((440, 100, 840, 330), titles)
    prompt = matched((360, 560, 920, 690), prompts) if title else None
    if not title or not prompt:
        return observation
    return {**observation, "page": "reward_receipt", "reason": "receipt_labels_matched",
            "dismissal_supported": prompt == captured_prompt, "dismiss_xy": [640, 640]}


def detect_rewards(rgb):
    """Task-local visual + OCR evidence; no account text is returned or saved.

    Unknown controls are never equivalent to exhausted rewards. Completion for
    mail requires full row coverage and positive attachment/tick evidence.
    The dark Claim All style exists before AND after claiming; unread alone
    and button colour alone prove neither claimability nor exhaustion.
    """
    observation = {"page": "unknown", "reason": "unrecognized", "close_visible": False}
    if not isinstance(rgb, np.ndarray) or rgb.shape != (720, 1280, 3) or rgb.dtype != np.uint8:
        return {**observation, "reason": "invalid_rgb"}
    base = classify(rgb)
    observation["close_visible"] = base.get("anchors", {}).get("close", 0) >= 0.80
    mail_visual = _matches(rgb, "mail_title") and _matches(rgb, "mail_all_tab")
    events_visual = _matches(rgb, "events_header") and _matches(rgb, "events_guide")
    signin_visual = _glyph_matches(rgb, "signin_title") and _glyph_matches(rgb, "signin_subtitle")
    if sum((mail_visual, events_visual, signin_visual)) > 1:
        return {**observation, "reason": "conflicting_pages"}
    if not any((mail_visual, events_visual, signin_visual)):
        if base["page"] in ("world", "main_menu"):
            observation.update(page=base["page"], reason="hud_matched")
            return observation
        return _receipt(rgb, observation)
    if base["page"] != "unknown":
        return {**observation, "reason": "conflicting_pages"}
    if events_visual:
        return _events(rgb, observation)
    if signin_visual:
        return _signin(rgb, observation)
    text = {key: _line(rgb, box) for key, box in _MAIL_TEXT.items()}
    if (text["title"] != "\u90ae\u7bb1" or text["all"] != "\u5168\u90e8\u90ae\u4ef6"
            or text["unread_label"] != "\u672a\u8bfb\u90ae\u4ef6"):
        return {**observation, "reason": "mail_ocr_unconfirmed"}
    total = parse_progress(text["total"]) if text["total"] is not None else None
    unread = parse_integer(text["unread"]) if text["unread"] is not None else None
    button_style = _mail_button(rgb, text["claim"])
    proof = {name: _matches(rgb, "mail_" + name) for name in
             ("selected_row", "claimed_tick", "other_attachments", "other_rows")}
    inventory, selected_title = _mail_rows(rgb, total)
    selected = _selected_mail(rgb, inventory, selected_title, proof)
    button = ("enabled" if selected["state"] == "claimable" else
              "disabled" if selected["state"] == "claimed" else "unknown") if button_style == "dark" else "unknown"
    exhausted = (total == (1, 1000) and unread == 0 and button == "disabled" and all(proof.values()))
    observation.update(page="mail", reason="mail_matched", total=list(total) if total else None,
                       unread=unread, claim_button=button, claimed_proof=proof,
                       claim_button_style=button_style, mail_inventory=inventory,
                       selected_mail=selected, exhausted=exhausted)
    return observation


class _Stop(Exception):
    pass


class _Run:
    def __init__(self, task, device, sleep):
        self.device, self.sleep = device, sleep
        self.result = {"task": task, "ok": False, "completed": False, "verified": False,
                       "reason": None, "human_takeover": True, "serial": str(device.serial),
                       "before": None, "after": None, "final_page": "unknown",
                       "evidence": {"states": [], "actions": []}}

    def finish(self, reason, *, success=False, completed=None):
        self.result.update(reason=reason, ok=success, completed=success if completed is None else completed,
                           verified=success,
                           human_takeover=not success)
        return self.result

    def observe(self, phase, frame=None):
        try:
            if frame is None:
                frame = self.device.screenshot()
        except Exception as exc:
            obs = {"page": "unknown", "reason": "screenshot_error", "error_type": type(exc).__name__}
        else:
            try:
                obs = detect_rewards(frame)
            except Exception as exc:
                obs = {"page": "unknown", "reason": "detection_error", "error_type": type(exc).__name__}
        self.result["evidence"]["states"].append({"phase": phase, **obs})
        self.result["final_page"] = obs["page"]
        if phase.endswith("_before"):
            self.result["before"] = obs
        elif phase.endswith("_after"):
            self.result["after"] = obs
        if obs["reason"] in ("invalid_rgb", "screenshot_error", "detection_error"):
            raise _Stop(obs["reason"])
        return obs

    def wait(self, phase, allowed, *, polls=_POLLS, transient=(), settle=False,
             unchanged_source=None, dismiss_receipts=True):
        previous = None
        confirmed = False
        dismissed = False
        unchanged = unchanged_source is not None
        for poll in range(polls):
            if poll:
                self.sleep(_INTERVAL)
            obs = self.observe(phase)
            confirmed = False
            unchanged = unchanged and obs == unchanged_source
            source_page = unchanged_source["page"] if unchanged_source else None
            if (obs["page"] != "unknown" and obs["page"] not in allowed
                    and obs["page"] not in transient and obs["page"] != source_page):
                raise _Stop("unexpected_page")
            if (dismiss_receipts and obs["page"] == "reward_receipt" and obs.get("dismissal_supported")
                    and obs == previous and not dismissed):
                self.tap("dismiss_reward_receipt", obs["dismiss_xy"])
                dismissed = True
                previous = None
                continue
            # Match all task evidence, not only the page, across two fresh frames.
            confirmed = obs["page"] in allowed and obs == previous
            if confirmed and not settle:
                return obs
            previous = obs
        if confirmed:
            return previous
        if unchanged:
            return unchanged_source
        if previous and previous["page"] == "reward_receipt":
            raise _Stop("receipt_not_dismissed")
        raise _Stop("unconfirmed_page")

    def tap(self, name, xy):
        action = {"name": name, "xy": list(xy), "outcome": "unconfirmed",
                  "source_state_index": len(self.result["evidence"]["states"]) - 1}
        self.result["evidence"]["actions"].append(action)
        self.result["final_page"] = "unknown"
        try:
            self.device.tap(*xy)
        except Exception as exc:
            action.update(outcome="tap_error", error_type=type(exc).__name__)
            # Delivery is uncertain: never retry a claim or navigation input.
            raise _Stop("tap_error") from exc
        action["outcome"] = "sent"
        self.sleep(_SETTLE)

    def start(self):
        try:
            lifecycle = ensure_world(self.device, sleep=self.sleep)
        except Exception as exc:
            self.result["evidence"]["lifecycle"] = {"ok": False, "error_type": type(exc).__name__}
            raise _Stop("lifecycle_error") from exc
        self.result["evidence"]["lifecycle"] = lifecycle
        if lifecycle.get("ok") is not True:
            raise _Stop("world_not_ready")
        self.wait("world", {"world"})
        self.tap("open_menu", _MENU)
        return self.wait("menu", {"main_menu"}, transient={"world"})

    def exit(self, observation):
        if not observation.get("close_visible"):
            raise _Stop("close_not_visible")
        self.tap("close_rewards", _CLOSE)
        observation = self.wait("leave_rewards", {"world", "main_menu"}, transient={observation["page"]})
        if observation["page"] == "main_menu":
            if not observation.get("close_visible"):
                raise _Stop("close_not_visible")
            self.tap("close_menu", _CLOSE)
            self.wait("return_world", {"world"}, transient={"main_menu"})


def _sweep_mail(run, before):
    inventory = before["mail_inventory"]
    if not inventory["complete"]:
        raise _Stop("mail_rows_unconfirmed")
    keys = [row["key"] for row in inventory["rows"]]
    total, seen, claimed, obs = before["total"], set(), False, before

    def consistent(current):
        view = current.get("mail_inventory", {})
        return (current.get("total") == total and view.get("complete") is True
                and [row["key"] for row in view["rows"]] == keys)

    # One claim can reset the sweep; never select links or delete commands.
    for _ in range(2*len(keys)+2):
        if not consistent(obs):
            raise _Stop("mail_inventory_changed")
        selected = obs["selected_mail"]
        if selected["key"] not in keys:
            raise _Stop("mail_selected_identity_unconfirmed")
        if selected["state"] == "claimable":
            if claimed or obs["claim_button"] != "enabled":
                raise _Stop("mail_claim_unverified" if claimed else "mail_claim_state_unconfirmed")
            run.tap("claim_mail", _CLAIM_MAIL)
            claimed, seen = True, set()
            obs = run.wait("mail_claim_after", {"mail"}, transient={"reward_receipt"})
            after = obs.get("selected_mail", {})
            if (not consistent(obs) or after.get("key") != selected["key"]
                    or after.get("attachment_quantity") != selected["attachment_quantity"]
                    or after.get("state") != "claimed"):
                raise _Stop("mail_claim_unverified")
            continue
        if selected["state"] != "claimed" or obs["claim_button_style"] != "dark":
            raise _Stop("mail_claim_state_unconfirmed")
        seen.add(selected["key"])
        if seen == set(keys):
            after = run.wait("mail_after", {"mail"})
            if not consistent(after) or after["selected_mail"] != selected:
                raise _Stop("mail_claim_state_changed")
            run.result["after"] = {**after, "exhausted": True,
                                   "verified_row_keys": keys, "coverage": "all_mail_rows"}
            run.exit(after)
            run.result["claimed_this_run"] = claimed
            return run.finish("mail_claimed" if claimed else "mail_already_claimed", success=True)
        row = next(row for row in obs["mail_inventory"]["rows"] if row["key"] not in seen)
        run.tap("select_mail", row["xy"])
        obs = run.wait("mail_selected", {"mail"})
        if obs.get("selected_mail", {}).get("key") != row["key"]:
            raise _Stop("mail_selection_unverified")
    raise _Stop("mail_sweep_limit")


def run_mail_rewards(device, *, sleep=time.sleep):
    """At most one Claim All and a bounded sweep of all visible mail rows.

    No deletion, survey link, binding or purchase is reachable. The captured
    generic receipt alone permits dismissal. A claim is complete only after the
    exhausted proof is seen twice, never a missing button or unchanged frame.
    """
    run = _Run("mail_rewards", device, sleep)
    try:
        run.start()
        run.tap("open_mail", _MAIL)
        before = run.wait("mail_before", {"mail"}, transient={"main_menu"})
        run.result["before"] = before
        if "mail_inventory" in before:
            return _sweep_mail(run, before)
        claimed = not before["exhausted"]
        if claimed:
            if before["claim_button"] != "enabled":
                raise _Stop("mail_claim_state_unconfirmed")
            run.tap("claim_mail", _CLAIM_MAIL)
        after = run.wait("mail_after", {"mail"}, transient={"reward_receipt"})
        run.result["after"] = after
        if not after["exhausted"]:
            raise _Stop("mail_claim_unverified" if claimed else "mail_claim_state_changed")
        run.exit(after)
        return run.finish("mail_claimed" if claimed else "mail_already_claimed", success=True)
    except _Stop as exc:
        return run.finish(str(exc))


def _signin_result(run):
    run.result.update(status="unconfirmed", claimed_prefix=None, total_days=7,
                      all_claimed=False, claimed_this_run=False, deferred_until_reset=False,
                      next_reset_at=None, handled=False, next_page=None,
                      next_popup=None, needs_continuation=False)


def _claim_signin(run, before):
    """Shared login/event claim path; only two-frame ready evidence permits input."""
    run.result.update(handled=True, before=before)
    if not before["layout_verified"]:
        raise _Stop("signin_claim_state_unconfirmed")
    run.result.update(claimed_prefix=before["claimed_prefix"], all_claimed=before["all_claimed"])
    claim_day = None

    def claim(observation):
        day = observation.get("ready_day")
        if (type(day) is not int or not 1 <= day <= 7
                or day != observation["claimed_prefix"] + 1
                or observation["days"][day-1]["state"] != "ready"
                or not observation["days"][day-1].get("highlight")
                or observation["days"][day-1].get("tick") is not False):
            raise _Stop("signin_ready_unconfirmed")
        run.result["evidence"]["claim_source"] = observation
        run.tap("claim_signin_day", (_SIGNIN_DAYS[day-1], 605))
        return day

    if before.get("ready_day") is not None:
        claim_day = claim(before)
    after = run.wait("signin_after", {"sign_in"}, polls=_SIGNIN_POLLS,
                     transient={"reward_receipt"}, settle=True)
    # Entry animation may reveal the selector after the initial confirmed page.
    if claim_day is None and after.get("layout_verified") and after.get("ready_day") is not None:
        claim_day = claim(after)
        after = run.wait("signin_after", {"sign_in"}, polls=_SIGNIN_POLLS,
                         transient={"reward_receipt"}, settle=True)
    run.result["after"] = after
    if not after["layout_verified"]:
        raise _Stop("signin_claim_state_unconfirmed")
    samples = [s for s in run.result["evidence"]["states"]
               if s["phase"].startswith("signin_") and s["page"] == "sign_in"
               and s["layout_verified"]]
    counts = [s["claimed_prefix"] for s in samples]
    if any(a > b for a, b in zip(counts, counts[1:])):
        raise _Stop("signin_prefix_regressed")
    if claim_day is not None:
        tile = after["days"][claim_day-1]
        if (after["claimed_prefix"] != claim_day or tile["state"] != "claimed"
                or tile.get("tick") is not True or after.get("ready_day") is not None):
            raise _Stop("signin_claim_unverified")
    states = [s for s in run.result["evidence"]["states"] if s["phase"].startswith("signin_")]
    receipt = any(a["page"] == b["page"] == "reward_receipt" for a, b in zip(states, states[1:]))
    # A generic receipt can belong to another reward. Existing ticks alone
    # never establish that this run claimed a day, even after a receipt.
    claimed = claim_day is not None or counts[-1] > counts[0]
    today = after["today_claimed_detected"] and counts[-1] > 0
    run.result.update(claimed_prefix=counts[-1], all_claimed=after["all_claimed"],
                      claimed_this_run=claimed, eligible_claim_detected=after["eligible_claim_detected"],
                      today_claimed_detected=after["today_claimed_detected"],
                      claim_day=claim_day, receipt_verified=receipt)
    if (after["eligible_claim_detected"] or (receipt and counts[-1] == 0)
            or (any(s["eligible_claim_detected"] for s in samples) and not claimed and not today)):
        raise _Stop("signin_auto_claim_unverified")
    complete = after["all_claimed"] or claimed or today
    status = ("all_claimed" if after["all_claimed"] else "claimed" if claim_day else
              "auto_claimed" if claimed else "today_claimed" if today else "deferred_until_reset")
    run.result.update(status=status, deferred_until_reset=not after["all_claimed"], retryable=not complete)
    return after, complete


def _close_signin(run, after, *, login=False):
    if not after["close_visible"]:
        raise _Stop("close_not_visible")
    allowed = {"world", "events"}
    if login:
        allowed.update(("main_menu", "reward_receipt"))
    for _ in range(2):
        run.tap("close_signin", _CLOSE)
        destination = run.wait("return_events" if not login else "signin_exit", allowed,
                               unchanged_source=after, dismiss_receipts=False)
        if destination["page"] != "sign_in":
            return destination
        # A retry is authorized only by an entire fresh, uninterrupted sampling
        # window equal to the original source. Unknown frames never allow it.
    raise _Stop("signin_close_retry_limit")


def handle_login_signin(device, observed_frame=None, sleep=time.sleep):
    """Startup hook: no ensure_world, launch, or recursion into monthly handling.

    A non-sign-in frame is an inert ok=True/handled=False result, not completion.
    A recognized page needs two fresh frames before any action. Claim at most
    once, verify the day's tick, close (one unchanged-source retry), then verify
    world or return next_page/next_popup for the caller's startup chain. A known
    next receipt is reported, not consumed or attributed to this sign-in.
    """
    run = _Run("daily_sign_in", device, sleep)
    _signin_result(run)
    try:
        entry = run.observe("login_entry", observed_frame)
        if entry["page"] != "sign_in":
            result = run.finish("not_signin_popup", success=True, completed=False)
            result["verified"] = False
            return result
        run.result["handled"] = True
        before = run.wait("signin_before", {"sign_in"}, polls=_SIGNIN_POLLS)
        after, complete = _claim_signin(run, before)
        destination = _close_signin(run, after, login=True)
        if destination["page"] != "world":
            run.result.update(next_page=destination["page"], needs_continuation=True,
                              next_popup="reward_receipt" if destination["page"] == "reward_receipt" else None)
        run.result["next_reset_at"] = None if after["all_claimed"] else _next_reset(time.time)
        return run.finish(run.result["status"], success=True, completed=complete)
    except _Stop as exc:
        return run.finish(str(exc))


def run_daily_sign_in(device, *, sleep=time.sleep, clock=time.time):
    """World/menu/event entry sharing the login hook's one-shot claim logic.

    Bounded by 11 inputs/78 samples after ensure_world, including three possible
    receipt dismissals and one close retry. Unknown/missing buttons never imply
    completion; a stable partial prefix without readiness defers until reset.
    """
    run = _Run("daily_sign_in", device, sleep)
    _signin_result(run)
    try:
        run.start()
        run.tap("open_events", _EVENTS)
        events = run.wait("events", {"events"}, transient={"main_menu"})
        if not events["signin_link"]:
            raise _Stop("signin_link_unconfirmed")
        run.tap("open_signin", _SIGNIN)
        before = run.wait("signin_before", {"sign_in"}, polls=_SIGNIN_POLLS,
                          transient={"reward_receipt", "events"})
        after, complete = _claim_signin(run, before)
        destination = _close_signin(run, after)
        if destination["page"] == "events":
            run.exit(destination)
        run.result["next_reset_at"] = None if after["all_claimed"] else _next_reset(clock)
        return run.finish(run.result["status"], success=True, completed=complete)
    except _Stop as exc:
        return run.finish(str(exc))
