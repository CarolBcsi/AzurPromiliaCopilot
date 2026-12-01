"""Observed home maintenance and trade for the native 1280x720 layout.

No ADB, lifecycle, config or scheduler ownership. Call after lifecycle, or resume
directly on a recognized home panel. Persist ``progress`` with ``checkpoint``
before irreversible input; pass it back on restart. Unknown evidence never
authorizes a purchase, refresh, automatic refill or repeated uncertain input.
"""

import copy
import hashlib
import inspect
import json
import math
import re
import time
import unicodedata
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from itertools import pairwise
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from module.ocr import parse_integer, parse_progress, recognize
from module.vision import classify

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "home"
MENU = (60, 46)
HOME = (373, 648)
CLOSE = (1237, 36)
HARVEST_CLOSE = (1231, 130)
UPGRADE_DISMISS = (1130, 646)
BUTTONS = {"farm": (754, 625), "food": (859, 625), "orders": (961, 625),
           "ranch": (1067, 625), "management": (1174, 625)}
BASKETS = {"building": (320, 431), "ranch": (1067, 549)}
# Static collect-all entries, NOT readiness indicators. The verified building
# entry collects production, cooking and farming; ranch remains unverified.
COLLECTABLE = ("building",)
_POLLS = 20
_ACTION_LIMIT = 64
_CONFIDENCE = 0.85


def _text(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value))


def _line(rgb, box):
    rows = recognize(rgb, region=box, min_confidence=_CONFIDENCE, line=True)
    if len(rows) != 1 or not _CONFIDENCE <= rows[0]["confidence"] <= 1:
        return None
    return _text(rows[0]["text"])


def parse_duration(text):
    """Strict countdown, never interpret a bare number or a labelled cost."""
    value = _text(text)
    match = re.fullmatch(r"([0-9]{1,3}):([0-5][0-9]):([0-5][0-9])", value)
    if match:
        return int(match[1]) * 3600 + int(match[2]) * 60 + int(match[3])
    match = re.fullmatch(r"([0-9]{1,3}):([0-5][0-9])", value)
    if match:
        return int(match[1]) * 60 + int(match[2])
    match = re.fullmatch(r"(?:(\d{1,2})\u5929)?(?:(\d{1,3})(?:\u5c0f\u65f6|\u65f6))?"
                         r"(?:(\d{1,2})(?:\u5206\u949f|\u5206))?(?:(\d{1,2})\u79d2)?", value)
    if not match or not any(match.groups()):
        return None
    days, hours, minutes, seconds = (int(v or 0) for v in match.groups())
    if minutes >= 60 or seconds >= 60:
        return None
    return days*86400 + hours*3600 + minutes*60 + seconds


@lru_cache(maxsize=1)
def _templates():
    result = json.loads((ASSETS / "anchors.json").read_text())
    for name, spec in result.items():
        with Image.open(ASSETS / (name + ".png")) as image:
            spec["image"] = np.asarray(image.convert("RGB"))
        x0, y0, x1, y1 = spec["box"]
        if spec["image"].shape != (y1-y0, x1-x0, 3):
            raise ValueError(f"Invalid home asset: {name}")
    return result


def _match(rgb, name, *, drift=2):
    spec = _templates()[name]
    x0, y0, x1, y1 = spec["box"]
    template = spec["image"]
    crop = rgb[max(0, y0-drift):min(720, y1+drift), max(0, x0-drift):min(1280, x1+drift)]
    scores = cv2.matchTemplate(crop, template, cv2.TM_CCOEFF_NORMED)
    _, score, _, (x, y) = cv2.minMaxLoc(scores)
    matched = crop[y:y+template.shape[0], x:x+template.shape[1]]
    # A modal veil retains glyph edges, but never the original brightness.
    if np.abs(matched.astype(float) - template).mean() > 22:
        return False
    return bool(score >= 0.92)


def _inside(rows, box):
    left, top, right, bottom = box
    return [r for r in rows if left <= (r["box"][0]+r["box"][2])/2 <= right
            and top <= (r["box"][1]+r["box"][3])/2 <= bottom]


def _gold_button(rgb, x, y, width):
    inner, outer = round(width*0.21), round(width*0.32)
    fill = np.concatenate([rgb[y-5:y+5, x-outer:x-inner].reshape(-1, 3),
                           rgb[y-5:y+5, x+inner:x+outer].reshape(-1, 3)]).astype(int)
    r, g, b = fill.T
    return bool(((r > 210) & (g > 165) & (g < 235) & (b < 160)
                 & (r > b + 50)).mean() > 0.90)


def _center(row):
    x0, y0, x1, y1 = row["box"]
    return [round((x0+x1)/2), round((y0+y1)/2)]


def _card_boxes(rgb):
    # Paper is bright and low-saturation; the wooden board is neither. Closing
    # bridges printed glyphs, not the physical gaps between independently tilted cards.
    paper = rgb[100:616, 414:1240].astype(int)
    mask = ((paper.min(2) > 155) & (paper.max(2)-paper.min(2) < 60)).astype(np.uint8)*255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if cv2.contourArea(contour) >= 5000 and 120 <= w <= 300 and h >= 35:
            boxes.append([x+414, y+100, x+w+414, y+h+100])
    return sorted(boxes, key=lambda b: (b[1], b[0]))


def _order_title_candidates(content, material):
    cy = _center(material)[1]
    return [r for r in content if 8 <= cy-_center(r)[1] <= 65
             and r["box"][3] <= material["box"][1]+4
             and re.search(r"[\u3400-\u9fff]", _text(r["text"]))
             and _text(r["text"]) not in ("\u666e\u901a", "\u4e2d\u7ea7", "\u9ad8\u7ea7")]


def _order_title(content, material):
    # Rank labels and counters are not order identities. Accept one title line
    # above the material label, including adjacent OCR fragments on that line.
    cx = _center(material)[0]
    names = _order_title_candidates(content, material)
    if not names:
        return None
    names.sort(key=lambda r: r["box"][0])
    first = names[0]
    height = first["box"][3]-first["box"][1]
    for previous, row in pairwise(names):
        row_height = row["box"][3]-row["box"][1]
        if (abs(_center(row)[1]-_center(first)[1]) > max(4, min(height, row_height)*0.35)
                or not -2 <= row["box"][0]-previous["box"][2] <= max(height, row_height)):
            return None
    if not names[0]["box"][0] <= cx <= names[-1]["box"][2]:
        return None
    title = "".join(_text(r["text"]) for r in names)
    return title if len(re.findall(r"[\u3400-\u9fff]", title)) >= 2 else None


def _read_order(rows, box, rgb):
    # OCR can merge neighboring cards into a single line. Its center falling
    # in this card is insufficient: each authorization field must fit inside it.
    content = [r for r in _inside(rows, box) if _CONFIDENCE <= r["confidence"] <= 1
               and box[0] <= r["box"][0] < r["box"][2] <= box[2]
               and box[1] <= r["box"][1] < r["box"][3] <= box[3]]
    labels = {"\u63d0\u4ea4\u8ba2\u5355": "ready", "\u6750\u6599\u4e0d\u8db3": "insufficient",
              "\u672a\u89e3\u9501": "locked", "\u5df2\u5b8c\u6210": "completed"}
    controls = [r for r in content if _text(r["text"]) in labels]
    materials = [r for r in content if _text(r["text"]).strip("+\u00b7") == "\u63d0\u4ea4\u6750\u6599"]
    counters = [r for r in content if parse_progress(_text(r["text"])) is not None]
    rewards = [r for r in content if re.fullmatch(r"[xX\u00d7][0-9]+", _text(r["text"]))]
    title = _order_title(content, materials[0]) if len(materials) == 1 else None
    status = labels[_text(controls[0]["text"])] if len(controls) == 1 else "unverified"
    counter = parse_progress(_text(counters[0]["text"])) if len(counters) == 1 else None
    xy = _center(controls[0]) if len(controls) == 1 else None
    title_source = "detected" if title else "unverified"
    sufficient = bool(counter and counter[0] >= counter[1])
    control_verified = bool(xy and ((status == "ready" and sufficient
                                    and _gold_button(rgb, *xy, box[2]-box[0]))
                                   or (status == "insufficient" and counter and not sufficient)))
    # Retry only a complete, otherwise coherent card. Both small crops stay
    # inside this paper; another order with the same name supplies no evidence.
    if (title is None and 101 < box[1] < box[3] < 615 and len(materials) <= 1
            and len(counters) == len(rewards) == len(controls) == 1 and control_verified
            and int(_text(rewards[0]["text"])[1:]) > 0
            and _center(counters[0])[1] < _center(rewards[0])[1] < xy[1]):
        x0, y0, x1, y1 = box
        width, height = x1-x0, y1-y0
        title_box = (x0+round(width*.10), y0+round(height*.35),
                     x1-round(width*.10), y0+round(height*.46))
        material_box = (x0+round(width*.30), y0+round(height*.46),
                        x1-round(width*.30), y0+round(height*.55))
        material = materials[0] if materials else None
        if material is None:
            text = _line(rgb, material_box)
            if text and text.strip("+\u00b7") == "\u63d0\u4ea4\u6750\u6599":
                material = {"text": text, "box": list(material_box), "confidence": _CONFIDENCE}
        if material is not None:
            prior_title = _order_title(content, material)
            candidates = _order_title_candidates(content, material)
            if prior_title is not None or not candidates:
                focused = _line(rgb, title_box)
                if (focused and re.fullmatch(r"[\u3400-\u9fff]{2,24}", focused)
                        and focused not in labels and focused not in
                        ("\u666e\u901a", "\u4e2d\u7ea7", "\u9ad8\u7ea7", "\u63d0\u4ea4\u6750\u6599")
                        and (prior_title is None or focused == prior_title)):
                    title, title_source, materials = focused, "focused_line", [material]
    partial = (box[1] <= 101 or box[3] >= 615) and (title is None or xy is None)
    geometry = (len(materials) == 1 and len(counters) == 1 and xy is not None
                and _center(materials[0])[1] < _center(counters[0])[1] < xy[1]
                and materials[0]["box"][3] <= counters[0]["box"][1]+2
                and counters[0]["box"][3] <= controls[0]["box"][1]+2
                and abs(_center(counters[0])[0]-_center(materials[0])[0]) <= (box[2]-box[0])*0.20
                and abs(xy[0]-_center(materials[0])[0]) <= (box[2]-box[0])*0.20
                and box[0]+25 < xy[0] < box[2]-25 and box[1]+10 < xy[1] < box[3]-10)
    verified = bool(title and geometry and not partial and control_verified)
    reward = _text(rewards[0]["text"])[1:] if len(rewards) == 1 else None
    key = hashlib.sha256(json.dumps([title, counter[1] if counter else None, reward],
                                    ensure_ascii=True).encode()).hexdigest()[:20]
    return {"key": key, "title": title, "title_verified": title is not None, "title_source": title_source,
            "status": status, "box": box, "partial": partial,
            "owned": counter[0] if counter else None, "required": counter[1] if counter else None,
            "reward": int(reward) if reward else None, "verified": verified, "submit_xy": xy}


def _orders(rgb):
    title = _line(rgb, (75, 26, 165, 55))
    if title != "\u8ba2\u5355\u770b\u677f":
        return {"page": "unknown", "reason": "orders_ocr_unconfirmed"}
    count_text = _line(rgb, (847, 63, 895, 84))
    count = parse_progress(count_text) if count_text else None
    coins_text = _line(rgb, (1075, 24, 1173, 53))
    coins = parse_integer(coins_text) if coins_text else None
    rows = recognize(rgb, region=(420, 100, 1240, 616), min_confidence=_CONFIDENCE)
    rows = [r for r in rows if _CONFIDENCE <= r["confidence"] <= 1]
    cards = _card_boxes(rgb)
    result = {"page": "home_orders", "reason": "matched", "close_visible": True,
              "title": title, "title_verified": True,
              "count": list(count) if count else None, "coins": coins,
              "cards": cards, "orders": [], "issues": [], "refresh_seconds": None}
    refresh = _line(rgb, (946, 670, 1070, 690))
    if refresh and refresh.endswith("\u540e\u5237\u65b0"):
        seconds = parse_duration(refresh.removesuffix("\u540e\u5237\u65b0"))
        if seconds is not None:
            duration = refresh.removesuffix("\u540e\u5237\u65b0")
            result["refresh_seconds"] = seconds + (1 if duration.endswith("\u79d2") else 60)
    if coins is None:
        result["issues"].append("coin_balance_unreadable")
    for box in cards:
        row = _read_order(rows, box, rgb)
        result["orders"].append(row)
        if not row["partial"] and not row["verified"] and row["status"] not in ("locked", "completed"):
            result["issues"].append({"reason": "card_unverified", "box": box})
    if not cards:
        result["issues"].append("empty_board_unverified")
    return result


def _harvest_bands(rgb):
    # Full-width gold bands locate headers even when panel OCR drops glyphs.
    r, g, b = rgb[225:650, 250:1030].astype(int).transpose(2, 0, 1)
    gold = ((r > 140) & (r < 230) & (g > 120) & (g < 205) & (b > 70) & (b < 170)
            & (r > g+8) & (g > b+15))
    ys = np.flatnonzero(gold.mean(axis=1) > 0.90)+225
    runs = np.split(ys, np.flatnonzero(np.diff(ys) > 1)+1)
    return [(int(run[0]), int(run[-1])+1) for run in runs if 14 <= len(run) <= 23]


def _harvest_counters(rgb, top, bottom):
    # Tile footer geometry, not recognized numbers, determines counter locations.
    # Brightness variants cover the captured reward entrance animation.
    patch = rgb[top:bottom, 245:1035].astype(int)
    low, high = patch.min(axis=2), patch.max(axis=2)
    boxes = []
    for limit in (125, 160, 190):
        mask = ((high < limit) & (high-low < 35)).astype(np.uint8)
        _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
        for x, y, width, height, area in stats[1:]:
            if not (55 <= width <= 86 and 10 <= height <= 24 and area/(width*height) > 0.65):
                continue
            box = [int(x+245), int(y+top), int(x+width+245), int(y+height+top)]
            if box[1] < top+50 or box[3] >= bottom-2:
                continue
            if any(abs(box[0]-old[0]) <= 5 and abs(box[3]-old[3]) <= 5 for old in boxes):
                continue
            boxes.append(box)
    rows = []
    for box in sorted(boxes, key=lambda box: (box[3], box[0])):
        if not rows or abs(rows[-1][0][3]-box[3]) > 4:
            rows.append([])
        rows[-1].append(box)
    return [box for row in rows for box in sorted(row)]


def _harvest_quantity(rgb, box):
    value = _line(rgb, box)
    quantity = parse_integer(value) if value else None
    if quantity is None:
        x0, y0, x1, y1 = box
        enlarged = cv2.resize(rgb[y0:y1, x0:x1], None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
        value = _line(enlarged, (0, 0, enlarged.shape[1], enlarged.shape[0]))
        quantity = parse_integer(value) if value else None
    return quantity


def _harvest(rgb):
    categories = {"\u751f\u4ea7\u5efa\u7b51": "production", "\u70f9\u996a": "cooking",
                  "\u8015\u4f5c\u5c0f\u5c4b": "farming", "\u5bb6\u56ed\u91c7\u96c6": "gathering"}
    bands = _harvest_bands(rgb)
    sections = []
    for index, (top, end) in enumerate(bands):
        header_box = [596, top-2, 685, end+4]
        category = categories.get(_line(rgb, header_box))
        bottom = bands[index+1][0] if index+1 < len(bands) else 650
        boxes = _harvest_counters(rgb, end, bottom)
        quantities = [_harvest_quantity(rgb, box) for box in boxes]
        verified = bool(category and quantities and all(type(q) is int and q > 0 for q in quantities))
        sections.append({"category": category, "header_box": header_box, "counter_boxes": boxes,
                         "quantities": quantities, "quantity_verified": verified,
                         "status": "harvested" if verified else "quantity_unreadable"})
    return {"page": "home_harvest", "reason": "matched", "close_visible": True,
            "sections": sections, "coverage": "visible_items_only",
            "reward_verified": bool(sections) and all(s["quantity_verified"] for s in sections)}


def food_state(counter, *, minimum_ratio=0.10):
    """Food monitoring foundation; an output receipt is NOT proof of feeding."""
    if isinstance(minimum_ratio, bool) or not isinstance(minimum_ratio, (int, float)) or not 0 <= minimum_ratio <= 1:
        raise ValueError("minimum_ratio must be in [0, 1]")
    if not isinstance(counter, (tuple, list)) or len(counter) != 2 or any(type(n) is not int for n in counter):
        counter = None
    if counter is not None and not (0 <= counter[0] <= counter[1] and counter[1] > 0):
        counter = None
    return {"status": "unreadable" if counter is None else
            "low" if counter[0] < counter[1]*minimum_ratio else "stocked",
            "current": counter[0] if counter else None, "capacity": counter[1] if counter else None,
            "deficit": counter[1]-counter[0] if counter else None,
            "automatic_refill": False, "cooking_queue": "unobserved", "feeding": "unobserved"}


def detect_home(rgb):
    """JSON-native observation. Only native, independently identified pages."""
    unknown = {"page": "unknown", "reason": "unrecognized"}
    if not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8 or rgb.shape != (720, 1280, 3):
        return {**unknown, "reason": "invalid_rgb"}
    if all(_match(rgb, name) for name in ("harvest_title", "harvest_close")):
        if _line(rgb, (607, 193, 673, 214)) != "\u6536\u83b7\u7269\u54c1":
            return {**unknown, "reason": "harvest_ocr_unconfirmed"}
        return _harvest(rgb)
    if all(_match(rgb, name) for name in ("upgrade_title", "upgrade_rewards")):
        if _line(rgb, (580, 254, 701, 277)) != "\u5bb6\u56ed\u7b49\u7ea7\u63d0\u5347":
            return {**unknown, "reason": "upgrade_ocr_unconfirmed"}
        return {"page": "home_upgrade", "reason": "matched"}
    if all(_match(rgb, name) for name in ("hub_title", "hub_orders", "hub_farm", "hub_close")):
        if _line(rgb, (75, 26, 164, 54)) != "\u5bb6\u56ed\u4e2d\u67a2":
            return {**unknown, "reason": "hub_ocr_unconfirmed"}
        food = _line(rgb, (834, 565, 904, 588))
        counter = parse_progress(food) if food else None
        baskets = {name: "entry_visible" if _match(rgb, "basket_" + name, drift=7) else "not_visible"
                   for name in BASKETS}
        return {"page": "home_hub", "reason": "matched", "close_visible": True,
                "food": list(counter) if counter else None, "baskets": baskets}
    # The title overlays the moving world; its text is verified in _orders.
    if (_match(rgb, "orders_limit", drift=8)
            and all(_match(rgb, name) for name in ("orders_close", "orders_board"))):
        return _orders(rgb)
    base = classify(rgb)
    if base["page"] in ("world", "main_menu"):
        return {"page": base["page"], "reason": "matched",
                "home_entry": base["page"] == "main_menu" and _match(rgb, "menu_home"),
                "close_visible": base.get("anchors", {}).get("close", 0) >= 0.80}
    return unknown


class _Stop(Exception):
    pass


def _valid_box(box):
    return (isinstance(box, list) and len(box) == 4 and all(type(n) is int for n in box)
            and 414 <= box[0] < box[2] <= 1240 and 100 <= box[1] < box[3] <= 616)


def _near_box(left, right):
    return len(left) == len(right) and all(abs(a-b) <= 4 for a, b in zip(left, right, strict=True))


def _same_cards(left, right):
    remaining = list(right)
    for box in left:
        matches = [i for i, other in enumerate(remaining) if _near_box(box, other)]
        if len(matches) != 1:
            return False
        remaining.pop(matches[0])
    return not remaining


def _boundaries(obs):
    cards = obs["cards"]
    # Positive margins around paper distinguish a boundary from a clipped row.
    # No fixed row count, row height, button y, or header total is used.
    if not cards:
        return set()
    return ({"top"} if all(b[1] > 101 for b in cards) else set()) | (
            {"bottom"} if all(b[3] < 615 for b in cards) else set())


def _consistent(left, right):
    if left is None or right is None or left.get("page") != right.get("page"):
        return False
    if left["page"] != "home_orders":
        return left == right
    if not _same_cards(left["cards"], right["cards"]) or len(left["orders"]) != len(right["orders"]):
        return False
    if left["coins"] != right["coins"]:
        return False
    for a in left["orders"]:
        matches = [r for r in right["orders"] if _near_box(a["box"], r["box"])]
        if len(matches) != 1:
            return False
        b = matches[0]
        if any(a.get(k) != b.get(k) for k in ("key", "status", "owned", "required", "verified", "partial")):
            return False
        if (a["submit_xy"] is None) != (b["submit_xy"] is None):
            return False
        if a["submit_xy"] is not None and not _near_box(a["submit_xy"], b["submit_xy"]):
            return False
    return True


class _Run:
    def __init__(self, task, device, sleep, now, progress, checkpoint, collect_interval=1800):
        self.device, self.sleep, self.now, self.checkpoint = device, sleep, now, checkpoint
        self.collect_interval = collect_interval
        self.progress = copy.deepcopy(progress) if progress is not None else {
            "version": 2, "serial": str(device.serial), "in_flight": None,
            "collect_after": None}
        self.result = {"task": task, "ok": False, "status": "blocked", "completed": False,
                       "verified": False, "human_takeover": False, "reason": None,
                       "pending": [], "locked": [], "deferred": [], "next_run": None,
                       "serial": str(device.serial), "final_page": "unknown",
                       "progress": self.progress, "evidence": {"states": [], "actions": []}}
        self.last = None
        self.transition_source = None

    def validate_progress(self):
        p = self.progress
        if (not isinstance(p, dict) or type(p.get("version")) is not int or p.get("version") not in (1, 2)
                or p.get("serial") != str(self.device.serial) or "in_flight" not in p):
            raise _Stop("invalid_checkpoint")
        flight = p["in_flight"]
        if flight is not None and (not isinstance(flight, dict)
                or flight.get("kind") not in ("collect", "fulfill")
                or not isinstance(flight.get("key"), str) or not flight["key"]
                or type(flight.get("receipt_seen")) is not bool):
            raise _Stop("invalid_checkpoint")
        if flight is not None:
            if flight["kind"] == "collect" and flight["key"] not in COLLECTABLE:
                raise _Stop("invalid_checkpoint")
            if flight["kind"] == "fulfill":
                if p["version"] == 1:
                    raise _Stop("legacy_fulfillment_requires_reconciliation")
                if (type(flight.get("coins")) is not int or flight["coins"] < 0
                        or not _valid_box(flight.get("box"))
                        or not isinstance(flight.get("neighbors"), list)
                        or not all(_valid_box(b) for b in flight["neighbors"])):
                    raise _Stop("invalid_checkpoint")
        for key in ("collect_after", "trade_after"):
            if p.get(key) is not None:
                try:
                    deadline = datetime.fromisoformat(p[key])
                    if deadline.tzinfo is None:
                        raise ValueError("timezone required")
                except (TypeError, ValueError) as exc:
                    raise _Stop("invalid_checkpoint") from exc
        p["version"] = 2

    def save(self):
        if self.checkpoint is not None:
            try:
                if inspect.iscoroutinefunction(self.checkpoint):
                    raise ValueError("checkpoint must persist synchronously")
                result = self.checkpoint(copy.deepcopy(self.progress))
                if inspect.isawaitable(result):
                    if inspect.iscoroutine(result):
                        result.close()
                    raise ValueError("checkpoint must persist synchronously")
                if result is False:
                    raise ValueError("checkpoint rejected")
            except Exception as exc:
                raise _Stop("checkpoint_error") from exc

    def wait(self, phase, allowed, predicate=None):
        previous = None
        for poll in range(_POLLS):
            if poll:
                self.sleep(0.5)
            try:
                frame = self.device.screenshot()
            except Exception as exc:
                raise _Stop("screenshot_error") from exc
            try:
                obs = detect_home(frame)
            except Exception as exc:
                raise _Stop("detection_error") from exc
            self.result["evidence"]["states"].append({"phase": phase, **obs})
            self.result["final_page"] = obs["page"]
            if obs["reason"] == "invalid_rgb":
                raise _Stop("invalid_rgb")
            if (obs["page"] != "unknown" and obs["page"] not in allowed
                    and obs["page"] != self.transition_source):
                raise _Stop("unexpected_page")
            if (obs["page"] in allowed and _consistent(obs, previous)
                    and (predicate is None or predicate(obs))):
                self.last = obs
                self.transition_source = None
                return obs
            previous = obs
        raise _Stop("unconfirmed_page")

    def tap(self, name, xy, *, flight=None):
        if self.last is None:
            raise _Stop("unconfirmed_source")
        if len(self.result["evidence"]["actions"]) >= _ACTION_LIMIT:
            raise _Stop("action_limit")
        if flight is not None:
            self.progress["in_flight"] = {**flight, "receipt_seen": False}
            if flight["kind"] == "collect":
                self.progress["collect_after"] = (self.now()+timedelta(seconds=self.collect_interval)).isoformat()
            self.save()
        action = {"name": name, "xy": list(xy), "outcome": "unconfirmed",
                  "source_state_index": len(self.result["evidence"]["states"])-1}
        self.result["evidence"]["actions"].append(action)
        self.transition_source = self.last["page"]
        self.last = None
        self.result["final_page"] = "unknown"
        try:
            self.device.tap(*xy)
        except Exception as exc:
            action["outcome"] = "tap_error"
            raise _Stop("tap_error") from exc
        action["outcome"] = "sent"
        self.sleep(1.0)

    def receipt(self, obs):
        sections = obs.get("sections")
        if (obs.get("page") != "home_harvest" or obs.get("close_visible") is not True
                or obs.get("reward_verified") is not True or not isinstance(sections, list) or not sections
                or any(not isinstance(s, dict) or s.get("category") not in
                       {"production", "cooking", "farming", "gathering"}
                       or s.get("quantity_verified") is not True or s.get("status") != "harvested"
                       or not isinstance(s.get("quantities"), list) or not s["quantities"]
                       or any(type(q) is not int or q <= 0 for q in s["quantities"]) for s in sections)):
            raise _Stop("harvest_reward_unverified")
        previous = copy.deepcopy(self.progress)
        if (not self.progress.get("collect_after")
                or datetime.fromisoformat(self.progress["collect_after"]) <= self.now()):
            self.progress["collect_after"] = (self.now()+timedelta(seconds=self.collect_interval)).isoformat()
        self.progress["last_harvest"] = copy.deepcopy(obs["sections"])
        self.progress["last_harvest_at"] = self.now().isoformat()
        if (self.progress["in_flight"] is not None
                and self.progress["in_flight"]["kind"] == "collect"):
            self.progress["in_flight"]["receipt_seen"] = True
        try:
            self.save()
        except _Stop:
            self.progress.clear()
            self.progress.update(previous)
            raise

    def scroll_orders(self, direction, scroll):
        if self.last is None or self.last["page"] != "home_orders":
            raise _Stop("unconfirmed_source")
        if len(self.result["evidence"]["actions"]) >= _ACTION_LIMIT:
            raise _Stop("action_limit")
        action = {"name": "orders_scroll_" + direction,
                  "source_state_index": len(self.result["evidence"]["states"])-1,
                  "outcome": "unconfirmed"}
        self.result["evidence"]["actions"].append(action)
        self.last = None
        self.result["final_page"] = "unknown"
        try:
            if scroll is not None:
                scroll(direction)
            elif hasattr(self.device, "swipe"):
                if direction == "down":
                    self.device.swipe(980, 536, 980, 250, 500)
                else:
                    self.device.swipe(980, 250, 980, 536, 500)
            else:
                raise _Stop("scroll_unavailable")
        except _Stop:
            raise
        except Exception as exc:
            raise _Stop("scroll_error") from exc
        action["outcome"] = "sent"
        self.sleep(1.0)
        return self.wait("scroll_" + direction, {"home_orders"})

    def clear_flight(self):
        previous = self.progress["in_flight"]
        self.progress["in_flight"] = None
        try:
            self.save()
        except _Stop:
            self.progress["in_flight"] = previous
            raise

    def hub(self, obs=None):
        allowed = {"world", "main_menu", "home_hub", "home_harvest", "home_upgrade", "home_orders"}
        obs = obs or self.wait("initial", allowed)
        for _ in range(6):
            page = obs["page"]
            if page == "home_hub":
                return obs
            if page == "world":
                self.tap("open_menu", MENU)
                obs = self.wait("menu", {"main_menu"})
            elif page == "main_menu":
                if not obs.get("home_entry"):
                    raise _Stop("home_entry_unconfirmed")
                self.tap("open_home", HOME)
                obs = self.wait("home", {"home_hub"})
            elif page == "home_harvest":
                self.receipt(obs)
                self.tap("close_harvest", HARVEST_CLOSE)
                obs = self.wait("after_harvest", {"home_hub", "home_upgrade"})
            elif page == "home_upgrade":
                if self.progress["in_flight"] is None:
                    self.progress["collect_after"] = (self.now()+timedelta(seconds=self.collect_interval)).isoformat()
                    self.save()
                self.tap("dismiss_home_upgrade", UPGRADE_DISMISS)
                obs = self.wait("after_upgrade", {"home_hub"})
            elif page == "home_orders":
                self.tap("close_orders", CLOSE)
                obs = self.wait("after_orders", {"home_hub"})
        raise _Stop("navigation_limit")

    def exit(self, obs):
        if obs["page"] != "home_hub" or not obs.get("close_visible"):
            raise _Stop("close_not_visible")
        self.tap("close_home", CLOSE)
        obs = self.wait("leave_home", {"world", "main_menu"})
        if obs["page"] == "main_menu":
            if not obs.get("close_visible"):
                raise _Stop("close_not_visible")
            self.tap("close_menu", CLOSE)
            self.wait("return_world", {"world"})

    def finish(self, reason, *, ok=False):
        pending = bool(self.result["pending"] or self.result["deferred"] or self.result["locked"])
        complete = ok and not pending
        delay = self.result.pop("retry_after_seconds", 1800 if ok else 300)
        deadline = self.now() + timedelta(seconds=delay)
        if ok:
            for key in ("collect_after", "trade_after"):
                if self.progress.get(key):
                    target = datetime.fromisoformat(self.progress[key])
                    if target > self.now():
                        deadline = min(deadline, target)
        self.result.update(ok=ok, status=("completed" if complete else "pending") if ok else "blocked",
                           completed=complete, verified=ok, reason=reason,
                           human_takeover=not ok,
                           retryable=ok and pending,
                           next_run=deadline.isoformat())
        return self.result


def _utcnow():
    return datetime.now(UTC)


def run_home_maintenance(device, *, sleep=time.sleep, now=_utcnow, progress=None, checkpoint=None,
                         return_world=True, collect_interval=1800):
    """Run one due collect-all, report food/deferred work, return to world.

    A lost input acknowledgement never causes a repeat. Recovery closes a known
    harvest panel, or reconciles a previously checkpointed receipt with the hub.
    No purchase/refill/assignment/planting control is reachable.
    """
    if (isinstance(collect_interval, bool) or not isinstance(collect_interval, (int, float))
            or not math.isfinite(collect_interval) or not 60 <= collect_interval <= 86400):
        raise ValueError("collect_interval must be finite seconds in [60, 86400]")
    run = _Run("home_maintenance", device, sleep, now, progress, checkpoint, collect_interval)
    try:
        run.validate_progress()
        hub = run.hub()
        run.result["before"] = copy.deepcopy(hub)
        flight = run.progress["in_flight"]
        if flight is not None:
            if flight["kind"] != "collect" or not flight["receipt_seen"]:
                raise _Stop("uncertain_action_requires_reconciliation")
            if not run.progress.get("collect_after") or datetime.fromisoformat(run.progress["collect_after"]) <= now():
                run.progress["collect_after"] = (now()+timedelta(seconds=collect_interval)).isoformat()
            run.clear_flight()
        collected = []
        due = (not run.progress.get("collect_after")
               or now() >= datetime.fromisoformat(run.progress["collect_after"]))
        for name in COLLECTABLE:
            if not due or hub["baskets"].get(name) != "entry_visible":
                if due:
                    run.result["deferred"].append({"task": "collect_" + name,
                                                    "reason": "collection_entry_unconfirmed"})
                continue
            run.tap("collect_" + name, BASKETS[name], flight={"kind": "collect", "key": name})
            receipt = run.wait("harvest", {"home_harvest"})
            hub = run.hub(receipt)
            run.clear_flight()
            collected.append(name)
        run.result["collected"] = collected
        run.result["after"] = copy.deepcopy(hub)
        for name in set(BASKETS) - set(COLLECTABLE):
            if hub["baskets"].get(name) == "entry_visible":
                run.result["deferred"].append({"task": "collect_" + name,
                                                "reason": "collection_transition_unverified"})
        food = run.result["food"] = food_state(hub.get("food"))
        if food["status"] != "stocked":
            run.result["pending"].append({"task": "food", "status": "deferred",
                                          "reason": "food_unreadable" if food["status"] == "unreadable" else "low_food",
                                          "current": hub.get("food"), "automatic_refill": False})
        run.result["production"] = {"harvest": run.progress.get("last_harvest", []),
                                     "harvested_at": run.progress.get("last_harvest_at"),
                                     "collected_this_run": bool(collected),
                                     "queue": "unobserved", "next_check": run.progress.get("collect_after")}
        run.result["deferred"].extend([
            {"task": "production_queue", "reason": "queue_panel_not_captured"},
            {"task": "cooking_queue", "reason": "recipe_costs_and_start_not_captured"},
            {"task": "feeding", "reason": "owned_food_and_feed_transition_not_captured"}])
        if return_world:
            run.exit(hub)
        return run.finish("home_maintenance_observed", ok=True)
    except _Stop as exc:
        return run.finish(str(exc))


def _fulfilled(obs, flight):
    return (obs["page"] == "home_orders"
            and obs.get("coins") is not None and obs["coins"] > flight["coins"]
            and _same_cards(obs["cards"], flight["neighbors"]))


def _reconcile_trade(run, obs, scroll, max_scrolls):
    flight = run.progress["in_flight"]
    if flight is None:
        return obs
    if flight["kind"] != "fulfill":
        raise _Stop("maintenance_recovery_required")
    direction = "up"
    for attempt in range(max_scrolls+1):
        if _fulfilled(obs, flight):
            run.clear_flight()
            run.result["recovered"] = True
            return obs
        if _same_cards(obs["cards"], flight["neighbors"] + [flight["box"]]):
            raise _Stop("uncertain_action_requires_reconciliation")
        if attempt == max_scrolls:
            break
        after = run.scroll_orders(direction, scroll)
        if _same_cards(after["cards"], obs["cards"]):
            if direction == "down":
                break
            direction = "down"
        obs = after
    raise _Stop("uncertain_action_requires_reconciliation")


def run_home_trade(device, *, sleep=time.sleep, now=_utcnow, progress=None, checkpoint=None,
                   scroll=None, max_orders=4, return_world=True, max_scrolls=12):
    """Fulfill owned-material orders, finding scroll boundaries from fresh frames.

    Two agreeing fresh frames are required before each submit; a disappearing
    card and increased coins in the SAME viewport prove its completion. Header
    counts can lag and are recorded, not used as a readiness or coverage gate.
    ``scroll(direction)`` is optional, otherwise device.swipe is used. Never
    refreshes, buys, opens item acquisition links, or confirms a refill dialog.
    """
    if type(max_orders) is not int or not 1 <= max_orders <= 8:
        raise ValueError("max_orders must be 1..8")
    if type(max_scrolls) is not int or not 2 <= max_scrolls <= 24:
        raise ValueError("max_scrolls must be 2..24")
    run = _Run("home_trade", device, sleep, now, progress, checkpoint)
    try:
        run.validate_progress()
        obs = run.wait("initial", {"world", "main_menu", "home_hub", "home_orders",
                                    "home_harvest", "home_upgrade"})
        if obs["page"] != "home_orders":
            hub = run.hub(obs)
            run.tap("open_orders", BUTTONS["orders"])
            obs = run.wait("orders", {"home_orders"})
        run.result["before"] = copy.deepcopy(obs)
        obs = _reconcile_trade(run, obs, scroll, max_scrolls)
        fulfilled, visited, remaining, issues = [], set(), {}, []
        run.result["fulfilled"] = fulfilled
        direction, scanned = "up", 0
        for attempt in range(max_scrolls+1):
            scanned += 1
            visited.update(_boundaries(obs))
            if "top" in visited:
                direction = "down"
            while True:
                candidates = [r for r in obs["orders"] if r["verified"] and r["status"] == "ready"]
                if not candidates or len(fulfilled) >= max_orders or obs["coins"] is None:
                    break
                row = candidates[0]
                flight = {"kind": "fulfill", "key": row["key"], "box": row["box"],
                          "neighbors": [b for b in obs["cards"] if b != row["box"]],
                          "coins": obs["coins"], "count": obs["count"]}
                run.tap("fulfill_order", row["submit_xy"], flight=flight)
                obs = run.wait("order_fulfilled", {"home_orders"},
                               lambda current, intent=flight: _fulfilled(current, intent))
                run.result["evidence"]["actions"][-1]["outcome"] = "fulfilled_verified"
                fulfilled.append(row)
                remaining.pop(row["key"], None)
                run.clear_flight()
            for row in obs["orders"]:
                if not row["partial"]:
                    remaining[row["key"]] = copy.deepcopy(row)
            issues.extend(obs.get("issues", []))
            if visited == {"top", "bottom"} or len(fulfilled) >= max_orders or attempt == max_scrolls:
                break
            after = run.scroll_orders(direction, scroll)
            if _same_cards(after["cards"], obs["cards"]):
                run.result["deferred"].append({"task": "order_board", "reason": "scroll_stalled_before_boundary"})
                obs = after
                break
            obs = after
        run.result["after"] = copy.deepcopy(obs)
        run.result["coverage"] = sorted(visited)
        run.result["coverage_detail"] = {"views_observed": scanned, "header_count": obs.get("count"),
                                         "basis": "observed_scroll_boundaries"}
        for row in remaining.values():
            if row["status"] == "completed":
                continue
            entry = {"task": "order", **row,
                     "reason": "owned_materials_insufficient" if row["status"] == "insufficient"
                     else "order_limit" if row["status"] == "ready" else row["status"]}
            destination = "locked" if row["status"] == "locked" else "pending" if row["verified"] else "deferred"
            run.result[destination].append(entry)
        if issues:
            run.result["deferred"].append({"task": "order_readout", "reason": "partial_readout", "issues": issues})
        if visited != {"top", "bottom"}:
            run.result["deferred"].append({"task": "order_board", "reason": "incomplete_coverage"})
        if obs.get("refresh_seconds"):
            run.result["retry_after_seconds"] = min(1800, obs["refresh_seconds"])
        run.progress["trade_after"] = (now()+timedelta(seconds=run.result.get("retry_after_seconds", 1800))).isoformat()
        run.save()
        if return_world:
            run.tap("close_orders", CLOSE)
            hub = run.wait("home", {"home_hub"})
            run.exit(hub)
        return run.finish("home_trade_observed", ok=True)
    except _Stop as exc:
        return run.finish(str(exc))
