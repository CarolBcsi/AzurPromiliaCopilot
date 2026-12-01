"""Observed whole-stack home feeding, with bounded policy and durable intent.

No device, ADB, lifecycle, scheduler or shared configuration ownership here.
Cooking and queue controls belong to the separate home_production actor.
"""

import copy
import inspect
import json
import math
import re
import time
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_CEILING, Decimal
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

from module.ocr import parse_integer, parse_progress, recognize
from module.vision import classify

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "home_food"
ITEMS = ("bread", "red_mushroom", "blueberry", "green_fruit", "apple")
_MAX_FRAME_AGE = 10.0


def _integer(value, minimum=0):
    return type(value) is int and value >= minimum


def _name(value):
    return isinstance(value, str) and bool(value.strip())


@dataclass(frozen=True)
class FoodConfig:
    """Consumption policy, not evidence that a control has been verified.

    The reserve applies separately to every consumed food/ingredient item.
    Feeding transfers whole stacks; max_batch is only an arithmetic planner bound.
    Planning remains available when automatic_refill is False.
    """

    automatic_refill: bool = False
    target_ratio: float = 0.8
    target_satiety: int | None = None
    food_reserve_per_item: int = 0
    allowed_items: tuple[str, ...] = ("bread",)
    max_stack: int = 100
    max_units: int = 20
    max_batch: int = 1
    max_actions: int = 1

    def __post_init__(self):
        if type(self.automatic_refill) is not bool:
            raise ValueError("automatic_refill must be bool")
        if (type(self.target_ratio) not in (int, float)
                or not math.isfinite(self.target_ratio) or not 0 <= self.target_ratio <= 1):
            raise ValueError("target_ratio must be finite and in [0, 1]")
        if self.target_satiety is not None and not _integer(self.target_satiety):
            raise ValueError("target_satiety must be a nonnegative integer or None")
        if (not isinstance(self.allowed_items, tuple) or not self.allowed_items
                or any(item not in ITEMS for item in self.allowed_items)
                or len(set(self.allowed_items)) != len(self.allowed_items)):
            raise ValueError("allowed_items must be a nonempty tuple of distinct captured item keys")
        for field, minimum in (("food_reserve_per_item", 0), ("max_stack", 0), ("max_units", 0),
                               ("max_batch", 1), ("max_actions", 1)):
            if not _integer(getattr(self, field), minimum):
                raise ValueError(f"{field} must be an integer >= {minimum}")


@dataclass(frozen=True)
class FoodStock:
    current: int
    capacity: int

    def __post_init__(self):
        if (not _integer(self.current) or not _integer(self.capacity, 1)
                or self.current > self.capacity):
            raise ValueError("food stock needs integer 0 <= current <= capacity and capacity > 0")

    @classmethod
    def from_counter(cls, counter):
        """Read the existing home observation's counter without guessing digits."""
        if not isinstance(counter, (list, tuple)) or len(counter) != 2:
            return None
        try:
            return cls(*counter)
        except ValueError:
            return None

    def target(self, config):
        if config.target_satiety is not None:
            return min(self.capacity, config.target_satiety)
        # Decimal prevents e.g. 0.07 * 100 from rounding a seven-point goal to eight.
        return int((Decimal(str(config.target_ratio)) * self.capacity).to_integral_value(
            rounding=ROUND_CEILING))


def feeding_quantity(stock, *, owned, food_per_item, config, remaining_units=None):
    """A captured item tap transfers its ENTIRE owned stack, never a partial batch."""
    if (not isinstance(stock, FoodStock) or not _integer(owned)
            or not _integer(food_per_item, 1)):
        return 0
    remaining = config.max_units if remaining_units is None else remaining_units
    if (not _integer(remaining) or config.food_reserve_per_item > 0
            or stock.current >= stock.target(config) or owned > min(config.max_stack, config.max_units, remaining)
            or stock.current + owned * food_per_item > stock.capacity):
        return 0
    return owned


def cooking_quantity(*, requested, owned, costs, config):
    """Bound recipe batches by every independently observed ingredient cost.

    No ingredient, currency purchase, unknown counter or inferred cost is
    substituted for a missing owned item. Queue capacity is a separate UI guard.
    """
    if (not _integer(requested) or not isinstance(owned, dict)
            or not isinstance(costs, dict) or not costs):
        return 0
    quantity = min(requested, config.max_batch)
    for item, cost in costs.items():
        if not _name(item) or not _integer(cost, 1) or not _integer(owned.get(item)):
            return 0
        quantity = min(quantity, max(0, owned[item] - config.food_reserve_per_item) // cost)
    return quantity


@lru_cache(maxsize=1)
def _templates():
    result = {}
    for name, spec in json.loads((ASSETS / "anchors.json").read_text()).items():
        with Image.open(ASSETS / (name + ".png")) as image:
            rgb = np.asarray(image.convert("RGB")).astype(np.int16)
        with Image.open(ASSETS / (name + "_mask.png")) as image:
            mask = np.asarray(image.convert("L"))
        x0, y0, x1, y1 = spec["box"]
        if (rgb.shape != (y1-y0, x1-x0, 3) or mask.shape != rgb.shape[:2]
                or np.count_nonzero(mask == 255) < 12):
            raise ValueError(f"Invalid food asset: {name}")
        result[name] = spec, rgb, mask
    return result


def _match(rgb, name, *, left=None):
    spec, template, mask = _templates()[name]
    x0, y0, x1, y1 = spec["box"]
    if left is not None:
        x0, x1 = left, left + x1-x0
    for dy in (-1, 0, 1):
        for dx in (-2, -1, 0, 1, 2):
            crop = rgb[y0+dy:y1+dy, x0+dx:x1+dx].astype(np.int16)
            if spec["matcher"] == "glyph":
                lum = crop.mean(2)
                ink, guard = lum[mask == 255], lum[mask == 127]
                foreground, background = float(np.median(ink)), float(np.median(guard))
                if foreground < 220 or foreground-background < 35:
                    continue
                threshold = background + (foreground-background)*0.55
                if (ink >= threshold).mean() >= 0.85 and (guard >= threshold).mean() <= 0.12:
                    return True
            else:
                diff = np.abs(crop[mask == 255] - template[mask == 255])
                if diff.mean() <= 12 and (diff.max(1) > 35).mean() <= 0.12:
                    return True
    return False


def _line(rgb, box):
    rows = recognize(rgb, region=box, line=True, min_confidence=0.90)
    if len(rows) != 1 or not 0.90 <= rows[0]["confidence"] <= 1:
        return None
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", rows[0]["text"]))


def _owned_count(rgb, left):
    text = _line(rgb, (left+8, 648, left+88, 672))
    count = parse_integer(text) if text else None
    if count is not None:
        return count
    # Retry only this item's count. Blank side margins prevent clipping a longer
    # number into a plausible suffix; both tighter high-confidence reads must agree.
    if any((rgb[650:671, x0:x1].min(2) >= 150).any()
           for x0, x1 in ((left+8, left+20), (left+74, left+88))):
        return None
    values = []
    for box in ((left+20, 650, left+74, 671), (left+19, 648, left+78, 672)):
        text = _line(rgb, box)
        values.append(parse_integer(text) if text else None)
    return values[0] if values[0] is not None and values[0] == values[1] else None


def _inventory(rgb):
    items, issues = [], []
    for slot in range(8):
        left = 105 + slot*119
        matches = [item for item in ITEMS if _match(rgb, item, left=left+6)]
        bar = rgb[654:667, left+10:left+85].astype(int)
        card_visible = ((bar.max(2) < 100) & (bar.min(2) > 35) & (np.ptp(bar, axis=2) < 30)).mean() > 0.8
        if not matches and not card_visible:
            continue
        if len(matches) != 1:
            issues.append({"slot": slot, "reason": "item_identity_unverified"})
            continue
        owned = _owned_count(rgb, left)
        value_text = _line(rgb, (left+(55 if matches[0] == "bread" else 62), 568, left+81, 582))
        value = re.fullmatch(r"\+?([0-9]{1,6})", value_text or "")
        food_value = int(value[1]) if value else None
        verified = bool(_integer(owned, 1) and _integer(food_value, 1))
        if not verified:
            issues.append({"slot": slot, "reason": "item_counters_unreadable"})
        items.append({"key": matches[0], "owned": owned, "food_per_item": food_value,
                      "slot": slot, "xy": [left+48, 614], "verified": verified})
    if len({item["key"] for item in items}) != len(items):
        issues.append({"reason": "duplicate_item_identity"})
    return items, issues


def detect_food(rgb):
    """Independent native-page OCR plus masked control/item evidence; no input."""
    unknown = {"page": "unknown", "reason": "unrecognized"}
    if not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8 or rgb.shape != (720, 1280, 3):
        return {**unknown, "reason": "invalid_rgb"}
    if _match(rgb, "close"):
        if (_line(rgb, (50, 96, 158, 130)) == "\u5947\u6ce2\u9910\u684c"
                and _line(rgb, (615, 130, 667, 153)) == "\u9971\u8179\u503c"):
            text = _line(rgb, (585, 149, 696, 176))
            counter = parse_progress(text) if text else None
            stock = FoodStock.from_counter(counter)
            items, issues = _inventory(rgb)
            return {"page": "home_food", "reason": "matched", "close_visible": True,
                    "food": [stock.current, stock.capacity] if stock else None,
                    "items": items, "issues": issues, "inventory_verified": not issues}
        if (_match(rgb, "hub_food")
                and _line(rgb, (75, 25, 167, 56)) == "\u5bb6\u56ed\u4e2d\u67a2"):
            text = _line(rgb, (831, 565, 910, 591))
            counter = parse_progress(text) if text else None
            stock = FoodStock.from_counter(counter)
            return {"page": "home_hub", "reason": "matched", "close_visible": True,
                    "food": [stock.current, stock.capacity] if stock else None, "food_entry": True}
    base = classify(rgb)
    if base["page"] in ("world", "main_menu"):
        return {"page": base["page"], "reason": "matched",
                "home_entry": (base["page"] == "main_menu" and _match(rgb, "menu_home")
                               and _line(rgb, (335, 663, 416, 685)) == "\u5bb6\u56ed\u4e2d\u67a2"),
                "close_visible": base.get("anchors", {}).get("close", 0) >= 0.80}
    return unknown


def _valid_table(obs):
    if (not isinstance(obs, dict) or obs.get("page") != "home_food"
            or obs.get("inventory_verified") is not True
            or FoodStock.from_counter(obs.get("food")) is None or not isinstance(obs.get("items"), list)):
        return False
    keys, slots = set(), set()
    for item in obs["items"]:
        if (not isinstance(item, dict) or item.get("key") not in ITEMS
                or not _integer(item.get("slot")) or item["slot"] >= 8
                or item.get("xy") != [153+119*item["slot"], 614]
                or not _integer(item.get("owned"), 1)
                or not _integer(item.get("food_per_item"), 1)
                or item.get("verified") is not True
                or item["key"] in keys or item["slot"] in slots):
            return False
        keys.add(item["key"])
        slots.add(item["slot"])
    return True


def _valid_intent(intent):
    if (not isinstance(intent, dict) or intent.get("kind") not in ("feed", "cook")
            or not _name(intent.get("key")) or not _integer(intent.get("quantity"), 1)
            or intent.get("receipt_seen") is not False):
        return False
    owned, consumed = intent.get("owned_before"), intent.get("consumed")
    if not isinstance(owned, dict) or not isinstance(consumed, dict) or not consumed:
        return False
    if owned.keys() != consumed.keys():
        return False
    if intent["kind"] == "feed" and "before" in intent:
        before = intent["before"]
        if not _valid_table(before):
            return False
        selected = [item for item in before["items"] if item["key"] == intent["key"]]
        if (len(selected) != 1 or selected[0]["owned"] != intent["quantity"]
                or consumed != {intent["key"]: intent["quantity"]} or owned != consumed):
            return False
    return all(_name(item) and _integer(amount, 1) and _integer(owned[item])
               and amount <= owned[item] for item, amount in consumed.items())


class FoodJournal:
    """Write-ahead state only; it cannot click or certify a successful action.

    ``checkpoint`` must synchronously persist its detached JSON snapshot before
    returning. A missing callback or a save exception must prevent all input.
    An in-flight intent survives even a callback that writes and then raises.
    The runner, not this journal, verifies captured postconditions before clearing.
    """

    def __init__(self, serial, *, progress=None, checkpoint=None):
        if not _name(serial):
            raise ValueError("serial must be nonempty")
        self.progress = copy.deepcopy(progress) if progress is not None else {
            "version": 1, "task": "home_food", "serial": serial, "in_flight": None}
        p = self.progress
        if (not isinstance(p, dict) or type(p.get("version")) is not int or p["version"] != 1
                or p.get("task") != "home_food" or p.get("serial") != serial
                or "in_flight" not in p
                or (p["in_flight"] is not None and not _valid_intent(p["in_flight"]))):
            raise ValueError("invalid_checkpoint")
        try:
            json.dumps(p, allow_nan=False)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("invalid_checkpoint") from exc
        self.checkpoint = checkpoint

    def prepare(self, *, kind, key, quantity, owned_before, consumed, before=None):
        """Persist total proposed item debits; this is NOT an action receipt."""
        if self.progress["in_flight"] is not None:
            raise RuntimeError("uncertain_action_requires_reconciliation")
        intent = {"kind": kind, "key": key, "quantity": quantity, "receipt_seen": False,
                  "owned_before": copy.deepcopy(owned_before), "consumed": copy.deepcopy(consumed)}
        if before is not None:
            intent["before"] = copy.deepcopy(before)
        if not _valid_intent(intent):
            raise ValueError("invalid_intent")
        if self.checkpoint is None:
            raise RuntimeError("checkpoint_required")
        if not callable(self.checkpoint):
            raise TypeError("checkpoint_required")
        if inspect.iscoroutinefunction(self.checkpoint):
            raise TypeError("checkpoint_must_be_synchronous")
        self.progress["in_flight"] = intent
        self.save()

    def save(self):
        if self.checkpoint is None:
            raise RuntimeError("checkpoint_required")
        try:
            result = self.checkpoint(copy.deepcopy(self.progress))
            if inspect.isawaitable(result):
                if inspect.iscoroutine(result):
                    result.close()
                raise RuntimeError("checkpoint_must_be_synchronous")
            if result is False:
                raise RuntimeError("checkpoint_rejected")
        except Exception as exc:
            raise RuntimeError("checkpoint_error") from exc


class _Stop(Exception):
    pass


def _fed(after, flight):
    before = flight.get("before")
    if flight.get("kind") != "feed" or not _valid_table(before) or not _valid_table(after):
        return False
    old, new = FoodStock.from_counter(before.get("food")), FoodStock.from_counter(after.get("food"))
    selected = [item for item in before.get("items", []) if item["key"] == flight["key"]]
    if (old is None or new is None or old.capacity != new.capacity or len(selected) != 1
            or not selected[0].get("verified") or selected[0]["owned"] != flight["quantity"]
            or flight["consumed"] != {flight["key"]: flight["quantity"]}
            or new.current != old.current + flight["quantity"] * selected[0]["food_per_item"]):
        return False
    expected = [(item["key"], item["owned"]) for item in before["items"] if item["key"] != flight["key"]]
    return expected == [(item["key"], item["owned"]) for item in after["items"]]


class _FoodRun:
    def __init__(self, device, config, progress, checkpoint, sleep, now):
        self.device, self.config, self.sleep, self.now = device, config, sleep, now
        self.journal = FoodJournal(str(device.serial), progress=progress, checkpoint=checkpoint)
        self.result = {"task": "home_food", "ok": False, "status": "blocked", "completed": False,
                       "verified": False, "human_takeover": False, "reason": None,
                       "pending": [], "locked": [], "deferred": [], "next_run": None,
                       "serial": str(device.serial), "final_page": "unknown",
                       "progress": self.journal.progress, "evidence": {"states": [], "actions": []},
                       "fed": [], "cooked": []}
        self.last = None
        self.last_at = None
        self.units = 0

    def wait(self, phase, allowed, *, predicate=None, timeout=None):
        previous = None
        previous_at = None
        started = time.monotonic()
        for poll in range(20):
            if poll:
                self.sleep(0.5)
            if timeout is not None and time.monotonic()-started >= timeout:
                break
            try:
                captured_at = time.monotonic()
                rgb = self.device.screenshot()
            except Exception as exc:
                raise _Stop("screenshot_error") from exc
            try:
                obs = detect_food(rgb)
            except Exception as exc:
                raise _Stop("detection_error") from exc
            self.result["evidence"]["states"].append({"phase": phase, **copy.deepcopy(obs)})
            self.result["final_page"] = obs["page"]
            if obs.get("reason") == "invalid_rgb":
                raise _Stop("invalid_rgb")
            if timeout is not None and time.monotonic()-started >= timeout:
                break
            if (obs["page"] in allowed and obs == previous and previous_at is not None
                    and 0 <= time.monotonic()-previous_at <= _MAX_FRAME_AGE
                    and (predicate is None or predicate(obs))):
                self.last = obs
                self.last_at = captured_at
                return obs
            previous = obs
            previous_at = captured_at
        raise _Stop("unconfirmed_page")

    def tap(self, name, xy):
        if self.last is None:
            raise _Stop("unconfirmed_source")
        if self.last_at is None or not 0 <= time.monotonic()-self.last_at <= _MAX_FRAME_AGE:
            raise _Stop("stale_source")
        if len(self.result["evidence"]["actions"]) >= 32:
            raise _Stop("action_limit")
        action = {"name": name, "xy": list(xy), "outcome": "unconfirmed",
                  "source_state_index": len(self.result["evidence"]["states"])-1}
        self.result["evidence"]["actions"].append(action)
        self.last = None
        self.result["final_page"] = "unknown"
        try:
            self.device.tap(*xy)
        except Exception as exc:
            action["outcome"] = "tap_error"
            raise _Stop("tap_error") from exc
        action["outcome"] = "sent"
        self.sleep(1)

    def table(self, obs):
        for _ in range(4):
            if obs["page"] == "home_food":
                return obs
            if obs["page"] == "world":
                self.tap("open_menu", (60, 46))
                obs = self.wait("menu", {"main_menu"})
            elif obs["page"] == "main_menu" and obs.get("home_entry"):
                self.tap("open_home", (373, 648))
                obs = self.wait("hub", {"home_hub"})
            elif obs["page"] == "home_hub" and obs.get("food_entry"):
                self.tap("open_food", (859, 625))
                obs = self.wait("table", {"home_food"})
            else:
                raise _Stop("food_entry_unconfirmed")
        raise _Stop("navigation_limit")

    def reconcile(self, obs):
        flight = self.journal.progress["in_flight"]
        if flight is None:
            return obs
        if not _fed(obs, flight):
            try:
                obs = self.wait("reconcile_feed", {"home_food"},
                                predicate=lambda current: _fed(current, flight), timeout=10.0)
            except _Stop as exc:
                if str(exc) == "unconfirmed_page":
                    raise _Stop("uncertain_action_requires_reconciliation") from exc
                raise
        receipt = {"kind": "feed", "key": flight["key"], "quantity": flight["quantity"],
                   "before": copy.deepcopy(flight["before"]), "after": copy.deepcopy(obs)}
        previous = copy.deepcopy(self.journal.progress)
        self.journal.progress["last_receipt"] = receipt
        self.journal.progress["in_flight"] = None
        try:
            self.journal.save()
        except (RuntimeError, TypeError) as exc:
            self.journal.progress.clear()
            self.journal.progress.update(previous)
            raise _Stop(str(exc)) from exc
        self.result["fed"].append(receipt)
        self.units += flight["quantity"]
        return obs

    def exit(self, obs):
        if obs["page"] != "home_food" or not obs.get("close_visible"):
            raise _Stop("close_unconfirmed")
        self.tap("close_food", (1237, 36))
        hub = self.wait("after_food", {"home_hub"})
        if not hub.get("close_visible"):
            raise _Stop("close_unconfirmed")
        self.tap("close_home", (1237, 36))
        obs = self.wait("leave_home", {"world", "main_menu"})
        if obs["page"] == "main_menu":
            if not obs.get("close_visible"):
                raise _Stop("close_unconfirmed")
            self.tap("close_menu", (1237, 36))
            self.wait("return_world", {"world"})

    def finish(self, reason, *, ok=False):
        pending = bool(self.result["pending"] or self.result["deferred"] or self.result["locked"])
        self.result.update(ok=ok, verified=ok, completed=ok and not pending,
                           status=("pending" if pending else "completed") if ok else "blocked",
                           reason=reason, human_takeover=not ok, retryable=ok and pending,
                           next_run=(self.now()+timedelta(seconds=300 if pending or not ok else 1800)).isoformat())
        return self.result


def run_home_food(device, *, progress=None, checkpoint=None, config=None, sleep=time.sleep,
                  now=lambda: datetime.now(UTC), return_world=True):
    """Feed captured owned whole stacks with write-ahead intent and no purchases.

    Cooking belongs to home_production, not this actor. The caller owns lifecycle
    and synchronously durable checkpoint persistence.
    """
    config = FoodConfig() if config is None else config
    if not isinstance(config, FoodConfig):
        raise TypeError("config must be FoodConfig")
    try:
        run = _FoodRun(device, config, progress, checkpoint, sleep, now)
    except ValueError as exc:
        # Preserve corrupt input for inspection; never silently start a new session.
        run = _FoodRun(device, config, None, checkpoint, sleep, now)
        try:
            json.dumps(progress, allow_nan=False)
            run.result["progress"] = copy.deepcopy(progress)
        except (TypeError, ValueError, OverflowError):
            run.result["progress"] = None
            run.result["progress_unserializable"] = True
        return run.finish(str(exc))
    if config.max_units == 0 or config.max_stack == 0:
        if run.journal.progress["in_flight"] is not None:
            return run.finish("uncertain_action_requires_reconciliation")
        run.result.update(ok=True, status="disabled", reason="food_budget_disabled",
                          disabled=True, retryable=False)
        return run.result
    try:
        obs = run.wait("initial", {"world", "main_menu", "home_hub", "home_food"})
        obs = run.table(obs)
        run.result["before"] = copy.deepcopy(obs)
        obs = run.reconcile(obs)
        while config.automatic_refill and len(run.result["fed"]) < config.max_actions:
            stock = FoodStock.from_counter(obs.get("food"))
            if stock is None or not obs.get("inventory_verified"):
                raise _Stop("food_evidence_unreadable")
            candidates = [item for key in config.allowed_items for item in obs["items"]
                          if item["key"] == key and item["verified"]
                          and feeding_quantity(stock, owned=item["owned"], food_per_item=item["food_per_item"],
                                               config=config, remaining_units=config.max_units-run.units)]
            if not candidates:
                break
            selected = candidates[0]
            # Planning or earlier navigation never substitutes for fresh pre-input reads.
            fresh = run.wait("before_feed", {"home_food"})
            if fresh != obs:
                raise _Stop("food_changed_before_input")
            try:
                run.journal.prepare(kind="feed", key=selected["key"], quantity=selected["owned"],
                                    owned_before={selected["key"]: selected["owned"]},
                                    consumed={selected["key"]: selected["owned"]}, before=fresh)
            except (RuntimeError, TypeError, ValueError) as exc:
                raise _Stop(str(exc)) from exc
            run.tap("feed_" + selected["key"], selected["xy"])
            obs = run.wait("after_feed", {"home_food"})
            obs = run.reconcile(obs)
        stock = FoodStock.from_counter(obs.get("food"))
        run.result["after"] = copy.deepcopy(obs)
        run.result["food"] = {"current": stock.current if stock else None,
                              "capacity": stock.capacity if stock else None,
                              "target": stock.target(config) if stock else None,
                              "automatic_refill": config.automatic_refill,
                              "units_fed": run.units, "feeding": "verified" if run.result["fed"] else "not_performed",
                              "production_dependency": "home_production"}
        if stock is None or stock.current < stock.target(config):
            reason = ("food_unreadable" if stock is None else "automatic_refill_disabled"
                      if not config.automatic_refill else "insufficient_eligible_food")
            pending = {"task": "feeding", "reason": reason}
            if reason == "insufficient_eligible_food":
                pending["dependency"] = "home_production"
            run.result["pending"].append(pending)
        if return_world:
            run.exit(obs)
        return run.finish("home_food_observed", ok=True)
    except _Stop as exc:
        return run.finish(str(exc))
