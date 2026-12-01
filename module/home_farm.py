"""Captured wheat seed stocking and harvest; no lifecycle or config ownership.

The captured wheat icon is checked at each fixed warehouse slot. Stock debit
alone is NOT proof of queued seeds or growth. No purchase, seed-add-all, seed
removal, rare seed selection or automatic seed-return toggle is authorized.
"""

import copy
import hashlib
import inspect
import json
import re
import time
import unicodedata
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from module.home_tasks import detect_home
from module.ocr import parse_integer, recognize

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "home_farm"
WHEAT_TITLE = "\u666e\u901a\u91d1\u9ea6\u79cd\u5b50"
MAX_BATCH = 16
MAX_PER_PERIOD = 1000
_POLLS = 20
_MAX_FRAME_AGE = 10.0
_MAX_LIVE_DEPOSIT_AGE = 10.0
_PAGES = {"world", "main_menu", "home_hub", "home_farm", "farm_seeds", "farm_quantity", "farm_harvest"}
_READY_COUNTS = ((249, 620, 276, 642), (325, 620, 352, 642), (407, 620, 429, 642))
_HARVEST_COUNTS = ((276, 337, 302, 354), (362, 337, 391, 354),
                   (450, 337, 479, 354), (538, 337, 565, 354))
_READY_ICON_LEFTS = (215, 292, 370)
_HARVEST_ICON_LEFTS = (266, 354, 442, 530)
_SEED_SLOT_OFFSETS = tuple((x, y) for y in (0, 134) for x in (0, 130, 260, 390, 519, 649))


def _integer(value, minimum=0):
    return type(value) is int and value >= minimum


def _period(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 128


def _line(rgb, box):
    rows = recognize(rgb, region=box, min_confidence=0.90, line=True)
    if len(rows) == 1 and 0.90 <= rows[0]["confidence"] <= 1:
        return re.sub(r"\s+", "", unicodedata.normalize("NFKC", rows[0]["text"]))
    return None


def _number(rgb, box):
    value = _line(rgb, box)
    return parse_integer(value) if value else None


@lru_cache(maxsize=1)
def _templates():
    manifest = json.loads((ASSETS / "manifest.json").read_text())
    result = {}
    for name, spec in manifest["anchors"].items():
        path = ASSETS / (name + ".png")
        if hashlib.sha256(path.read_bytes()).hexdigest() != spec["png_sha256"]:
            raise ValueError(f"Invalid farm asset hash: {name}")
        with Image.open(path) as image:
            rgb = np.asarray(image.convert("RGB"))
        x0, y0, x1, y1 = spec["box"]
        if rgb.shape != (y1-y0, x1-x0, 3):
            raise ValueError(f"Invalid farm asset dimensions: {name}")
        result[name] = spec["box"], rgb
    return result


def _match(rgb, name, *, left=None, top=None):
    (x0, y0, x1, y1), template = _templates()[name]
    if left is not None:
        x0, x1 = left, left+x1-x0
    if top is not None:
        y0, y1 = top, top+y1-y0
    crop = rgb[max(0, y0-2):min(720, y1+2), max(0, x0-2):min(1280, x1+2)]
    _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(crop, template, cv2.TM_CCOEFF_NORMED))
    matched = crop[y:y+template.shape[0], x:x+template.shape[1]]
    # The filled chest twinkles over its contents. Its identity is additionally
    # gated by the collect label, exact item quantities and positive XP.
    animated = name in {"collect_chest", "collect_chest_subset"}
    return bool(score >= (0.80 if animated else 0.92)
                and np.abs(matched.astype(float)-template).mean() <= (35 if animated else 16))


def _background(rgb, name, *, left=None):
    """Positive captured blank evidence; lack of an item match is not empty."""
    (x0, y0, x1, y1), template = _templates()[name]
    if left is not None:
        x0, x1 = left, left+x1-x0
    difference = np.abs(rgb[y0:y1, x0:x1].astype(float)-template).max(axis=2)
    return bool(difference.mean() <= 10 and (difference > 25).mean() <= 0.02)


def _harvest_items(rgb, *, receipt):
    """Translate only captured icons; quantities and occupancy are independent."""
    lefts = _HARVEST_ICON_LEFTS if receipt else _READY_ICON_LEFTS
    boxes = _HARVEST_COUNTS if receipt else _READY_COUNTS
    prefix = "harvest_quality_" if receipt else "collect_wheat_"
    items, valid, ended = [], True, False
    for index, (left, box) in enumerate(zip(lefts, boxes)):
        qualities = []
        for quality in (1, 2, 3):
            icons = [prefix+str(quality)]
            stars = [("harvest_stars_" if receipt else "collect_stars_")+str(quality)]
            if receipt and quality == 2:
                icons.append("harvest_quality_2_first")
                stars.append("harvest_stars_2_first")
            if receipt and quality == 1:
                icons.append("harvest_wheat_3")
                stars.append("harvest_stars_extra_1")
            # The shared wheat drawing dominates correlation. Verify its small
            # quality marker separately so a similar drawing cannot hide it.
            if (any(_match(rgb, name, left=left) for name in icons)
                    and any(_match(rgb, name, left=left) for name in stars)):
                qualities.append(quality)
        empty = (_background(rgb, "harvest_blank_slot", left=left-13) if receipt
                 else _background(rgb, f"collect_blank_{index}"))
        if empty and not qualities:
            ended = True
            continue
        if empty or len(qualities) != 1 or ended:
            valid = False
            continue
        quantity = _number(rgb, box)
        item = {"item": "wheat", "quality": qualities[0], "quantity": quantity}
        valid = valid and _integer(quantity, 1)
        if receipt:
            extra = any(_match(rgb, name, left=left+17)
                        for name in ("harvest_extra", "harvest_extra_2"))
            normal = any(_background(rgb, name, left=left+17)
                         for name in ("harvest_no_extra", "harvest_no_extra_2", "harvest_no_extra_3"))
            valid = valid and extra != normal
            item["extra"] = extra
        items.append(item)
    valid = valid and (_background(rgb, "harvest_empty_tail") if receipt
                       else _background(rgb, "collect_blank_tail"))
    return items, bool(valid and items)


def _slots(rgb):
    slots = []
    for index, (dx, dy) in enumerate(_SEED_SLOT_OFFSETS):
        empty = _match(rgb, f"empty_{index}")
        wheat = _match(rgb, "queued_wheat", left=287+dx, top=220+dy)
        quantity = _number(rgb, (298+dx, 289+dy, 331+dx, 309+dy)) if wheat else None
        if empty and not wheat:
            slots.append({"slot": index+1, "seed": None, "quantity": 0, "verified": True})
        elif wheat and not empty and _integer(quantity, 1):
            slots.append({"slot": index+1, "seed": "wheat", "quantity": quantity, "verified": True})
        else:
            slots.append({"slot": index+1, "seed": None, "quantity": None, "verified": False})
    return slots


def detect_farm(rgb):
    """Native RGB observations, with independent title, icon and counter checks."""
    if not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8 or rgb.shape != (720, 1280, 3):
        return {"page": "unknown", "reason": "invalid_rgb"}
    if all(_match(rgb, name) for name in ("harvest_title", "harvest_band", "harvest_close")):
        if (_line(rgb, (602, 192, 681, 214)) != "\u6536\u83b7\u7269\u54c1"
                or _line(rgb, (608, 237, 675, 255)) != "\u8015\u4f5c\u5c0f\u5c4b"):
            return {"page": "unknown", "reason": "farm_receipt_title_unverified"}
        items, items_verified = _harvest_items(rgb, receipt=True)
        experience = _line(rgb, (678, 149, 717, 168))
        experience = int(experience[1:]) if re.fullmatch(r"\+[0-9]+", experience or "") else None
        return {"page": "farm_harvest", "reason": "matched", "farm_band_verified": True,
                "close_visible": True, "items": items, "experience": experience,
                "reward_verified": items_verified and _integer(experience, 1)}
    if _match(rgb, "close"):
        if all(_match(rgb, name) for name in ("warehouse_title", "warehouse_help")):
            if _line(rgb, (585, 99, 697, 130)) != "\u79cd\u5b50\u4ed3\u5e93":
                return {"page": "unknown", "reason": "warehouse_title_unverified"}
            icon = _match(rgb, "wheat_inventory")
            owned = _number(rgb, (93, 653, 149, 675)) if icon else None
            common = {"reason": "matched", "destination_verified": True, "close_visible": True,
                      "seed": "wheat" if icon else None, "icon_verified": icon, "owned": owned}
            if _match(rgb, "popup_deposit") or _match(rgb, "popup_title"):
                title = _line(rgb, (34, 208, 161, 235))
                return {**common, "page": "farm_quantity", "title": title,
                        "title_verified": title == WHEAT_TITLE and _match(rgb, "popup_title"),
                        "quantity": _number(rgb, (145, 452, 190, 480)),
                        "growth_seconds": 900 if _line(rgb, (58, 238, 119, 259)) == "15\u520600\u79d2" else None,
                        "yield": 4 if _line(rgb, (160, 238, 191, 259)) == "4\u4e2a" else None,
                        "plus_visible": _match(rgb, "popup_plus"),
                        "deposit_visible": _match(rgb, "popup_deposit")}
            slots = _slots(rgb)
            return {**common, "page": "farm_seeds", "slots": slots,
                    "queue_verified": all(s["verified"] for s in slots),
                    "queuedseeds": [{"slot": s["slot"], "seed": s["seed"], "quantity": s["quantity"]}
                                    for s in slots if s["verified"] and s["seed"] is not None]}
        if (_match(rgb, "farm_title") and _match(rgb, "seed_entry")
                and _line(rgb, (80, 56, 180, 83)) == "\u8015\u4f5c\u5c0f\u5c4b"):
            empty = (_match(rgb, "collect_empty_text")
                     and any(_match(rgb, n) for n in ("collect_empty_chest", "collect_empty_chest_early"))
                     and _line(rgb, (468, 647, 709, 668)) == "\u6536\u83b7\u7bb1\u7a7a\u7a7a\u5982\u4e5f,\u6682\u65f6\u8fd8\u6ca1\u6709\u4ea7\u7269\u54e6")
            items, items_verified = ([], False) if empty else _harvest_items(rgb, receipt=False)
            experience = _number(rgb, (1062, 618, 1098, 641)) if items else None
            ready = (not empty and items_verified and len({i["quality"] for i in items}) == len(items)
                     and _integer(experience, 1) and any(_match(rgb, name) for name in
                                                       ("collect_chest", "collect_chest_subset"))
                     and _match(rgb, "collect_label")
                     and _line(rgb, (970, 563, 1044, 588)) == "\u4e00\u952e\u6536\u53d6")
            return {"page": "home_farm", "reason": "matched", "seed_entry": True,
                    "close_visible": True, "collection": "empty" if empty else "ready" if ready else "unverified",
                    "collect_ready": ready, "items": items, "experience": 0 if empty else experience,
                    "growth_verified": False}
    return detect_home(rgb)


def _settings(value):
    value = {} if value is None else value
    if not isinstance(value, dict) or set(value)-{"queues", "material_reserve", "max_per_period", "period_id"}:
        raise ValueError("settings accepts queues, material_reserve, max_per_period and period_id only")
    queues = value.get("queues", [])
    reserve, maximum = value.get("material_reserve", 0), value.get("max_per_period", 1)
    period = value.get("period_id")
    if (not isinstance(queues, list) or len(queues) > 1 or not _integer(reserve)
            or not _integer(maximum, 1) or maximum > MAX_PER_PERIOD
            or (period is not None and not _period(period))):
        raise ValueError("invalid queues, reserve, period_id or max_per_period (1..1000)")
    for row in queues:
        if (not isinstance(row, dict) or set(row) != {"seed", "quantity"} or row["seed"] != "wheat"
                or not _integer(row["quantity"], 1) or row["quantity"] > MAX_BATCH or not _period(period)):
            raise ValueError("queues require wheat, quantity (1..16), and stable period_id")
    return {"queues": copy.deepcopy(queues), "material_reserve": reserve,
            "max_per_period": maximum, "period_id": period}


def _warehouse(obs):
    if (not isinstance(obs, dict) or obs.get("page") != "farm_seeds"
            or obs.get("destination_verified") is not True or obs.get("icon_verified") is not True
            or obs.get("seed") != "wheat" or not _integer(obs.get("owned"))
            or obs.get("queue_verified") is not True or not isinstance(obs.get("slots"), list)
            or len(obs["slots"]) != 12):
        return False
    expected = []
    for index, slot in enumerate(obs["slots"], 1):
        if (not isinstance(slot, dict) or type(slot.get("slot")) is not int or slot["slot"] != index
                or slot.get("verified") is not True):
            return False
        if slot.get("seed") is None and type(slot.get("quantity")) is int and slot["quantity"] == 0:
            continue
        if slot.get("seed") != "wheat" or not _integer(slot.get("quantity"), 1):
            return False
        expected.append({"slot": index, "seed": "wheat", "quantity": slot["quantity"]})
    queued = obs.get("queuedseeds")
    return (isinstance(queued, list) and queued == expected
            and all(isinstance(item, dict) and _integer(item.get("slot"), 1)
                    and _integer(item.get("quantity"), 1) for item in queued))


def _popup(obs, owned, quantity):
    return (isinstance(obs, dict) and obs.get("page") == "farm_quantity"
            and obs.get("seed") == "wheat" and obs.get("title") == WHEAT_TITLE
            and all(obs.get(key) is True for key in ("title_verified", "icon_verified",
                    "destination_verified", "plus_visible", "deposit_visible"))
            and _integer(obs.get("owned")) and obs["owned"] == owned
            and _integer(obs.get("quantity"), 1) and obs["quantity"] == quantity
            and type(obs.get("growth_seconds")) is int and obs["growth_seconds"] == 900
            and type(obs.get("yield")) is int and obs["yield"] == 4)


def deposit_quantity(*, owned, requested, reserve, maximum, charged):
    """Bound one visit's batch by the remaining durable period allowance."""
    if not all(_integer(v) for v in (owned, requested, reserve, maximum, charged)):
        return 0
    return max(0, min(requested, MAX_BATCH, maximum-charged, owned-reserve))


def _farm_empty(obs):
    return (isinstance(obs, dict) and obs.get("page") == "home_farm" and obs.get("collection") == "empty"
            and obs.get("collect_ready") is False and obs.get("seed_entry") is True
            and obs.get("close_visible") is True and obs.get("items") == []
            and type(obs.get("experience")) is int and obs["experience"] == 0)


def _farm_ready(obs):
    if (not isinstance(obs, dict) or obs.get("page") != "home_farm" or obs.get("collection") != "ready"
            or obs.get("collect_ready") is not True or obs.get("seed_entry") is not True
            or obs.get("close_visible") is not True or not _integer(obs.get("experience"), 1)
            or not isinstance(obs.get("items"), list) or not 1 <= len(obs["items"]) <= 3):
        return False
    return (all(isinstance(item, dict) and item.get("item") == "wheat"
                and type(item.get("quality")) is int and item["quality"] in (1, 2, 3)
                and _integer(item.get("quantity"), 1) for item in obs["items"])
            and len({i["quality"] for i in obs["items"]}) == len(obs["items"]))


def _harvest_matches(obs, before):
    if (not _farm_ready(before) or not isinstance(obs, dict) or obs.get("page") != "farm_harvest"
            or obs.get("farm_band_verified") is not True or obs.get("reward_verified") is not True
            or obs.get("close_visible") is not True or not _integer(obs.get("experience"), 1)
            or obs["experience"] != before["experience"]
            or not isinstance(obs.get("items"), list) or not 1 <= len(obs["items"]) <= 4):
        return False
    totals, seen = {}, set()
    for item in obs["items"]:
        if (not isinstance(item, dict) or item.get("item") != "wheat"
                or type(item.get("quality")) is not int or item["quality"] not in (1, 2, 3)
                or type(item.get("extra")) is not bool or not _integer(item.get("quantity"), 1)):
            return False
        key = (item["quality"], item["extra"])
        if key in seen:
            return False
        seen.add(key)
        totals[item["quality"]] = totals.get(item["quality"], 0)+item["quantity"]
    return totals == {i["quality"]: i["quantity"] for i in before["items"]}


def _valid_collect(flight):
    return (isinstance(flight, dict) and flight.get("kind") == "collect" and _farm_ready(flight.get("before"))
            and "receipt" in flight and (flight["receipt"] is None
                                        or _harvest_matches(flight["receipt"], flight["before"])))


def _valid_intent(flight):
    if (not isinstance(flight, dict) or flight.get("kind") != "deposit" or flight.get("seed") != "wheat"
            or flight.get("receipt_seen") is not False or not _period(flight.get("period_id"))
            or not _integer(flight.get("quantity"), 1) or flight["quantity"] > MAX_BATCH
            or not _integer(flight.get("charged_before")) or not _warehouse(flight.get("before"))
            or flight["before"]["queuedseeds"] or not _integer(flight.get("reserve"))
            or not _integer(flight.get("limit"), 1) or flight["limit"] > MAX_PER_PERIOD):
        return False
    quantity, owned = flight["quantity"], flight["before"]["owned"]
    return (quantity <= owned-flight["reserve"]
            and flight["charged_before"]+quantity <= flight["limit"]
            and _popup(flight.get("popup"), owned, quantity))


class _Stop(Exception):
    pass


class _FarmRun:
    def __init__(self, device, config, progress, checkpoint, sleep):
        self.device, self.config, self.checkpoint, self.sleep = device, config, checkpoint, sleep
        self.progress = copy.deepcopy(progress) if progress is not None else {
            "version": 1, "task": "home_farm", "serial": str(device.serial),
            "in_flight": None, "periods": {}}
        self.result = {"task": "home_farm", "serial": str(device.serial), "ok": False,
                       "verified": False, "completed": False, "status": "blocked", "reason": None,
                       "human_takeover": False, "retryable": False, "final_page": "unknown",
                       "pending": [], "deferred": [], "next_run": None, "queuedseeds": [],
                       "deposited": [], "reconciled": [], "collected": [], "progress": self.progress,
                       "evidence": {"states": [], "actions": []}}
        self.last = self.last_at = None
        self._live_deposit = None
        self.collection_observed = False

    def validate(self):
        p = self.progress
        if (not isinstance(p, dict) or type(p.get("version")) is not int or p["version"] != 1
                or p.get("task") != "home_farm" or p.get("serial") != str(self.device.serial)
                or "in_flight" not in p or not isinstance(p.get("periods"), dict)
                or any(not _period(k) or not _integer(v) or v > MAX_PER_PERIOD for k, v in p["periods"].items())):
            raise _Stop("invalid_checkpoint")
        try:
            json.dumps(p, allow_nan=False)
        except (TypeError, ValueError, OverflowError) as exc:
            raise _Stop("invalid_checkpoint") from exc
        flight = p["in_flight"]
        if isinstance(flight, dict) and flight.get("kind") == "collect":
            if not _valid_collect(flight):
                raise _Stop("invalid_checkpoint")
        elif (flight is not None and (not _valid_intent(flight)
                or p["periods"].get(flight["period_id"]) != flight["charged_before"]+flight["quantity"])):
            raise _Stop("invalid_checkpoint")

    def save(self):
        if not callable(self.checkpoint):
            raise _Stop("checkpoint_required")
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

    def wait(self, phase, allowed, *, settle_warehouse=False):
        previous = previous_at = None
        for poll in range(_POLLS):
            if poll:
                self.sleep(0.5)
            captured_at = time.monotonic()
            try:
                frame = self.device.screenshot()
            except Exception as exc:
                raise _Stop("screenshot_error") from exc
            try:
                obs = detect_farm(frame)
            except Exception as exc:
                raise _Stop("detection_error") from exc
            self.result["evidence"]["states"].append({"phase": phase, **copy.deepcopy(obs)})
            self.result["final_page"] = obs["page"]
            if obs.get("reason") == "invalid_rgb":
                raise _Stop("invalid_rgb")
            if (obs["page"] in allowed and obs == previous and previous_at is not None
                    and 0 <= time.monotonic()-previous_at <= _MAX_FRAME_AGE):
                # Workers can obscure multiple slots while moving seeds. Spend
                # recovery gets the same bounded poll budget, never extra input.
                unsettled = settle_warehouse and obs["page"] == "farm_seeds" and not _warehouse(obs)
                if not unsettled or poll == _POLLS-1:
                    self.last, self.last_at = obs, captured_at
                    return obs
            previous, previous_at = obs, captured_at
        raise _Stop("unconfirmed_page")

    def tap(self, name, xy):
        self._live_deposit = None
        if self.last is None:
            raise _Stop("unconfirmed_source")
        if self.last_at is None or not 0 <= time.monotonic()-self.last_at <= _MAX_FRAME_AGE:
            raise _Stop("stale_source")
        if len(self.result["evidence"]["actions"]) >= 24:
            raise _Stop("action_limit")
        action = {"name": name, "xy": list(xy), "outcome": "unconfirmed",
                  "source_state_index": len(self.result["evidence"]["states"])-1}
        self.result["evidence"]["actions"].append(action)
        self.last = self.last_at = None
        self.result["final_page"] = "unknown"
        try:
            self.device.tap(*xy)
        except Exception as exc:
            action["outcome"] = "tap_error"
            raise _Stop("tap_error") from exc
        action["outcome"] = "sent"
        self.sleep(0.5)

    def warehouse(self, obs):
        for _ in range(5):
            page = obs["page"]
            if page in {"farm_seeds", "farm_quantity"}:
                return obs
            if page == "world":
                name, xy, allowed = "open_menu", (60, 46), {"main_menu"}
            elif page == "main_menu" and obs.get("home_entry"):
                name, xy, allowed = "open_home", (373, 648), {"home_hub"}
            elif page == "home_hub" and obs.get("close_visible"):
                name, xy, allowed = "open_farm", (754, 625), {"home_farm"}
            elif page == "home_farm" and obs.get("seed_entry"):
                if self.progress["in_flight"] is None:
                    obs = self.collect(obs)
                name, xy, allowed = "open_seeds", (1160, 642), {"farm_seeds"}
            else:
                raise _Stop("farm_entry_unconfirmed")
            self.tap(name, xy)
            obs = self.wait(name, allowed, settle_warehouse=self.progress["in_flight"] is not None)
        raise _Stop("navigation_limit")

    def resume_collection(self, obs):
        flight = self.progress["in_flight"]
        if obs["page"] == "farm_harvest":
            if not _harvest_matches(obs, flight["before"]):
                raise _Stop("farm_collection_receipt_mismatch")
            if flight["receipt"] is None:
                flight["receipt"] = copy.deepcopy(obs)
                try:
                    self.save()
                except _Stop:
                    flight["receipt"] = None
                    raise
            if obs != flight["receipt"]:
                raise _Stop("farm_collection_receipt_changed")
            fresh = self.wait("before_close_harvest", {"farm_harvest"})
            if fresh != obs:
                raise _Stop("farm_collection_receipt_changed")
            self.tap("close_farm_harvest", (1231, 130))
            obs = self.wait("after_harvest_close", {"home_farm"})
        if flight["receipt"] is None or not _farm_empty(obs):
            raise _Stop("uncertain_collection_requires_reconciliation")
        receipt = {"kind": "collect", "items": copy.deepcopy(flight["before"]["items"]),
                   "experience": flight["before"]["experience"], "before": copy.deepcopy(flight["before"]),
                   "receipt": copy.deepcopy(flight["receipt"]), "after": copy.deepcopy(obs),
                   "harvest_verified": True, "growth_verified": False}
        previous = copy.deepcopy(self.progress)
        self.progress["last_collection"] = receipt
        self.progress["in_flight"] = None
        try:
            self.save()
        except _Stop:
            self.progress.clear()
            self.progress.update(previous)
            raise
        self.result["collected"].append(receipt)
        for action in self.result["evidence"]["actions"]:
            if action["name"] in {"collect_farm", "close_farm_harvest"}:
                action["outcome"] = "collection_verified"
        self.collection_observed = True
        return obs

    def collect(self, obs):
        # A twinkle can temporarily obscure the filled-chest image. Reobserve
        # the same page before deferring, without touching an uncertain control.
        for _ in range(3):
            if _farm_empty(obs) or _farm_ready(obs):
                break
            obs = self.wait("collection_read", {"home_farm"})
        if _farm_empty(obs):
            self.collection_observed = True
            return obs
        if not _farm_ready(obs):
            return obs
        if not callable(self.checkpoint):
            raise _Stop("checkpoint_required")
        fresh = self.wait("before_collect", {"home_farm"})
        if fresh != obs or not _farm_ready(fresh):
            raise _Stop("farm_collection_changed_before_input")
        self.progress["in_flight"] = {"kind": "collect", "before": copy.deepcopy(fresh), "receipt": None}
        self.save()
        fresh = self.wait("after_collect_checkpoint", {"home_farm"})
        if fresh != obs:
            raise _Stop("farm_collection_changed_after_checkpoint")
        self.tap("collect_farm", (1000, 651))
        receipt = self.wait("farm_receipt", {"farm_harvest"})
        return self.resume_collection(receipt)

    def reconcile(self, obs):
        live, self._live_deposit = self._live_deposit, None
        flight = self.progress["in_flight"]
        if flight is None:
            return False
        before, quantity = flight["before"], flight["quantity"]
        if not _warehouse(obs) or obs["owned"] != before["owned"]-quantity:
            raise _Stop("uncertain_action_requires_reconciliation")
        self.result["spend_observed"] = {"seed": "wheat", "quantity": quantity,
                                         "owned_before": before["owned"], "owned_after": obs["owned"]}
        queued = obs["queuedseeds"]
        # A deposit can occupy multiple stacks. Account for every verified slot,
        # including a partially consumed stack, without treating unknowns as empty.
        queued_quantity = sum(item["quantity"] for item in queued)
        queue_verified = 0 < queued_quantity <= quantity
        elapsed = time.monotonic()-live[1] if live is not None else None
        # Only the single-use live acknowledgment can establish immediate
        # consumption. Interrupted empty-queue recovery accounts for spend only.
        consumed = (not queue_verified and obs["queuedseeds"] == [] and live is not None
                    and live[0] is flight and _valid_intent(flight) and self.last is obs
                    and self.last_at is not None and live[1] <= self.last_at
                    and 0 <= elapsed <= _MAX_LIVE_DEPOSIT_AGE)
        accounted = (not queue_verified and not consumed and queued == [] and live is None
                     and _valid_intent(flight) and self.last is obs and obs.get("close_visible") is True
                     and self.last_at is not None
                     and 0 <= time.monotonic()-self.last_at <= _MAX_FRAME_AGE)
        if not queue_verified and not consumed and not accounted:
            raise _Stop("debit_observed_queue_unverified")
        receipt = {"seed": "wheat", "quantity": quantity, "period_id": flight["period_id"],
                   "before": copy.deepcopy(before), "after": copy.deepcopy(obs),
                   "deposit_verified": not accounted, "queue_verified": queue_verified,
                   "growth_verified": False, "harvest_verified": False}
        if queue_verified:
            receipt["queued_quantity_after"] = queued_quantity
        if consumed:
            receipt.update(queue_consumed_before_observation=True, live_elapsed_seconds=elapsed)
        if accounted:
            receipt.update(kind="deposit_spend_reconciliation", resolution="exact_debit_empty_queue",
                           intent=copy.deepcopy(flight), spend_verified=True, empty_warehouse_verified=True)
        previous = copy.deepcopy(self.progress)
        self.progress["last_reconciliation" if accounted else "last_receipt"] = receipt
        self.progress["in_flight"] = None
        try:
            self.save()
        except _Stop:
            self.progress.clear()
            self.progress.update(previous)
            raise
        self.result["reconciled" if accounted else "deposited"].append(receipt)
        return True

    def deposit(self, before, quantity):
        if self.checkpoint is None:
            raise _Stop("checkpoint_required")
        fresh = self.wait("before_select", {"farm_seeds"})
        if fresh != before or not _warehouse(fresh) or fresh["queuedseeds"]:
            raise _Stop("warehouse_changed_before_input")
        self.tap("select_wheat", (123, 616))
        popup = self.wait("quantity", {"farm_quantity"})
        if not _popup(popup, before["owned"], 1):
            raise _Stop("seed_or_quantity_unverified")
        for expected in range(2, quantity+1):
            self.tap("wheat_plus", (226, 465))
            popup = self.wait("quantity_increment", {"farm_quantity"})
            if not _popup(popup, before["owned"], expected):
                raise _Stop("quantity_transition_unverified")
        fresh = self.wait("before_deposit", {"farm_quantity"})
        if fresh != popup or not _popup(fresh, before["owned"], quantity):
            raise _Stop("seed_changed_before_input")
        period = self.config["period_id"]
        charged = self.progress["periods"].get(period, 0)
        flight = {"kind": "deposit", "seed": "wheat", "quantity": quantity, "period_id": period,
                  "charged_before": charged, "receipt_seen": False, "reserve": self.config["material_reserve"],
                  "limit": self.config["max_per_period"], "before": copy.deepcopy(before),
                  "popup": copy.deepcopy(fresh)}
        if self.progress["in_flight"] is not None or not _valid_intent(flight):
            raise _Stop("invalid_intent")
        self.progress["in_flight"] = flight
        self.progress["periods"][period] = charged+quantity
        self.save()
        # Persistence may take time or allow the UI to change. Re-read after it.
        fresh = self.wait("after_checkpoint", {"farm_quantity"})
        if fresh != popup or not _popup(fresh, before["owned"], quantity):
            raise _Stop("seed_changed_after_checkpoint")
        started_at = time.monotonic()
        self.tap("deposit_wheat", (165, 515))
        # Set only after the one guarded tap returns successfully; include tap
        # latency and the observation wait in the deadline, never persist it.
        self._live_deposit = (flight, started_at)
        after = self.wait("after_deposit", {"farm_seeds"}, settle_warehouse=True)
        self.reconcile(after)
        self.result["evidence"]["actions"][-1]["outcome"] = "deposit_verified"
        return after

    def finish(self, reason, *, ok=False):
        pending = bool(self.result["pending"] or self.result["deferred"])
        self.result.update(ok=ok, verified=bool(ok and (self.result["deposited"] or self.result["collected"])),
                           completed=ok and not pending,
                           status=("pending" if pending else "completed") if ok else "blocked",
                           reason=reason, human_takeover=not ok, retryable=ok and pending,
                           next_run=(datetime.now(UTC)+timedelta(minutes=5)).isoformat())
        return self.result


def run_home_farm(device, *, progress=None, checkpoint=None, settings=None, sleep=time.sleep):
    """Observe or deposit owned wheat, leaving the verified warehouse open.

    ``settings``: queues=[{"seed": "wheat", "quantity": 1..16}] (default []),
    material_reserve=0, max_per_period=1 (1..1000), period_id=None. Enabled queues
    require a stable caller-owned period_id. Quantity is the per-visit batch;
    max_per_period caps cumulative spend across visits. Replenishment requires
    a verified empty warehouse. Keep and pass back progress across periods and
    restarts; dropping it discards spend history. One batch is attempted per call.

    checkpoint(detached_snapshot) must persist synchronously before returning;
    False, exceptions and awaitables fail closed. Ambiguous spend is never
    repeated, even if queues are now disabled or the period has changed.
    A successfully acknowledged live tap may verify a deposit from an exact
    wheat debit and empty warehouse within ten seconds (workers can consume
    immediately). That receipt does not verify growth or harvest. Persisted
    in-flight replay verifies a deposit only with the exact debit and a fully
    verified wheat queue whose positive total is no larger than the batch.
    If all slots are verified empty instead, recovery archives the intent as
    spent-but-deposit-unverified in last_reconciliation, retaining the period
    charge. It reports reconciled, not deposited, and never claims consumption,
    growth or harvest. Recovery never submits another deposit in this visit.
    Farm overview harvest is collected using its exact receipt and verified
    empty return. A collection intent resumes before any warehouse navigation;
    it never repeats the claim. Direct warehouse starts only observe/deposit.
    """
    config = _settings(settings)
    run = _FarmRun(device, config, progress, checkpoint, sleep)
    try:
        run.validate()
        flight = run.progress["in_flight"]
        obs = run.wait("initial", _PAGES, settle_warehouse=flight is not None and flight["kind"] == "deposit")
        if flight is not None and flight["kind"] == "collect":
            obs = run.resume_collection(obs)
        elif obs["page"] == "farm_harvest":
            raise _Stop("farm_harvest_without_collection_intent")
        obs = run.warehouse(obs)
        reconciled = run.reconcile(obs)
        if not _warehouse(obs):
            raise _Stop("warehouse_source_required" if obs["page"] == "farm_quantity" else "warehouse_unverified")
        run.result["queuedseeds"] = copy.deepcopy(obs["queuedseeds"])
        run.result["before"] = copy.deepcopy(obs)
        if config["queues"] and not reconciled:
            requested = config["queues"][0]["quantity"]
            charged = run.progress["periods"].get(config["period_id"], 0)
            quantity = deposit_quantity(owned=obs["owned"], requested=requested,
                                        reserve=config["material_reserve"], maximum=config["max_per_period"],
                                        charged=charged)
            if quantity and not obs["queuedseeds"]:
                obs = run.deposit(obs, quantity)
            elif quantity:
                run.result["pending"].append({"task": "deposit", "reason": "wheat_already_queued"})
            elif charged < config["max_per_period"]:
                run.result["pending"].append({"task": "deposit", "reason": "material_reserve"})
        run.result["observation"] = copy.deepcopy(obs)
        run.result["queuedseeds"] = copy.deepcopy(obs["queuedseeds"])
        if not run.collection_observed:
            run.result["deferred"].append({"task": "collect", "reason": "farm_collection_unobserved_or_unverified"})
        run.progress["last_observation"] = copy.deepcopy(obs)
        if checkpoint is not None:
            run.save()
        return run.finish("farm_deposit_spend_reconciled" if run.result["reconciled"]
                          else "home_farm_observed", ok=True)
    except _Stop as exc:
        if isinstance(run.last, dict) and run.last.get("page") == "farm_seeds":
            run.result["queuedseeds"] = copy.deepcopy(run.last.get("queuedseeds", []))
        try:
            json.dumps(run.result["progress"], allow_nan=False)
        except (TypeError, ValueError, OverflowError):
            run.result["progress"] = None
            run.result["progress_unserializable"] = True
        return run.finish(str(exc))
