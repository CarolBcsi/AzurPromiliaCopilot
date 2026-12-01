"""Capture-backed home production, separate from feeding and home maintenance.

Only observed UI transitions may authorize input. Lua accessors establish field
names, not recipes, costs, coordinates or successful production. No purchase,
refresh, material substitution, premium speedup or worker reassignment.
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
from uuid import uuid4

import cv2
import numpy as np
from PIL import Image

from module.home_tasks import detect_home, parse_duration
from module.ocr import parse_integer, parse_progress, recognize

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "home_production"
BUILDINGS_ENTRY = (175, 430)
COOKING_ENTRY = (540, 515)
START = (1076, 609)
COLLECT = (316, 386)
BISCUIT = "\u666e\u901a\u5c0f\u4efd\u6ce2\u6ce2\u997c"
_CONFIDENCE = 0.90
_POLLS = 20
_MAX_FRAME_AGE = 10.0
_MAX_COLLECT_DELIVERIES = 3
_COLLECT_RETRY_DELAY = 5.0
_QUEUE_BOXES = [(156, 374 + 65*i, 330, 435 + 65*i) for i in range(4)]


def _text(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value))


def _line(rgb, box):
    rows = recognize(rgb, region=box, min_confidence=_CONFIDENCE, line=True)
    if len(rows) == 1 and _CONFIDENCE <= rows[0]["confidence"] <= 1:
        return _text(rows[0]["text"])
    return None


@lru_cache(maxsize=1)
def _templates():
    specs = json.loads((ASSETS / "anchors.json").read_text())
    for name, spec in specs.items():
        with Image.open(ASSETS / (name + ".png")) as image:
            spec["image"] = np.asarray(image.convert("RGB"))
        x0, y0, x1, y1 = spec["box"]
        if spec["image"].shape != (y1-y0, x1-x0, 3):
            raise ValueError(f"Invalid production asset: {name}")
    return specs


def _match(rgb, name):
    spec = _templates()[name]
    x0, y0, x1, y1 = spec["box"]
    template = spec["image"]
    crop = rgb[max(0, y0-2):min(720, y1+2), max(0, x0-2):min(1280, x1+2)]
    _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(crop, template, cv2.TM_CCOEFF_NORMED))
    matched = crop[y:y+template.shape[0], x:x+template.shape[1]]
    return bool(score >= 0.92 and np.abs(matched.astype(float)-template).mean() <= 20)


def _collect_visible(rgb):
    def glyph(image):
        values = image.astype(int)
        return ((values.min(2) > 220) & (values.max(2)-values.min(2) < 60)).astype(np.float32)

    # Both sizes come from immutable ready captures. The gold glow is animated;
    # retain the basket stroke geometry, including the dark gaps inside it.
    for name in ("biscuit_collect", "biscuit_collect_small"):
        spec = _templates()[name]
        x0, y0, x1, y1 = spec["box"]
        template = glyph(spec["image"])
        crop = glyph(rgb[y0-3:y1+3, x0-3:x1+3])
        _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(crop, template, cv2.TM_CCORR_NORMED))
        matched = crop[y:y+template.shape[0], x:x+template.shape[1]]
        overlap = (matched*template).sum()
        if (score >= 0.90 and overlap >= 0.85*template.sum()
                and overlap >= 0.85*matched.sum()):
            return True
    return False


def _buildings(rgb):
    if _line(rgb, (73, 26, 166, 54)) != "\u5efa\u7b51\u7ba1\u7406":
        return {"page": "unknown", "reason": "buildings_title_unverified"}
    buildings = []
    for index in range(6):
        col, row = index % 3, index // 3
        x, y = 228+289*col, 299+256*row
        # Working labels have an additional tool icon to the left of the text.
        label = _line(rgb, (x-4, y-2, x+70, y+23))
        state = {"\u7a7a\u95f2\u4e2d": "idle", "\u5de5\u4f5c\u4e2d": "working"}.get(label, "unverified")
        buildings.append({"slot": index+1, "status": state})
    return {"page": "production_buildings", "reason": "matched", "buildings": buildings,
            "collect_ready": None, "queue_verified": False}


def _cooking(rgb):
    title = _line(rgb, (866, 146, 1001, 169))
    quantity_text = _line(rgb, (961, 538, 1047, 563))
    quantity = parse_integer(quantity_text) if quantity_text else None
    stock_text = _line(rgb, (865, 171, 977, 193))
    stock_match = re.fullmatch(r"\u62e5\u6709\u6570\u91cf[:\uff1a]([0-9]+)", stock_text or "")
    stock = int(stock_match[1]) if stock_match else None
    materials = []
    recipe_verified = title == BISCUIT and _match(rgb, "biscuit_product")
    if recipe_verified and _match(rgb, "biscuit_material"):
        counter = _material_counter(rgb)
        if counter is not None:
            materials.append({"key": "biscuit_material", "owned": counter[0], "required": counter[1]})
    queues = []
    for index, box in enumerate(_QUEUE_BOXES):
        x0, y0, x1, _y1 = box
        label = _line(rgb, (x0+65, y0+18, x1-29, y0+43))
        queues.append({"slot": index+1, "status": "idle" if label == "\u7a7a\u95f2\u4e2d" else "unverified"})
    if _match(rgb, "biscuit_queue_product"):
        count_text = _line(rgb, (220, 385, 250, 408))
        count = parse_progress(count_text) if count_text else None
        label = _line(rgb, (225, 406, 299, 427))
        if count == (1, 1) and label == "\u5236\u4f5c\u5b8c\u6210!":
            queues[0] = {"slot": 1, "status": "ready", "recipe": BISCUIT,
                         "count": [1, 1], "collect_visible": _collect_visible(rgb)}
    duration_text = _line(rgb, (898, 590, 964, 613))
    seconds = parse_duration(duration_text) if duration_text else None
    start = _line(rgb, (1041, 595, 1114, 622)) == "\u5f00\u59cb\u751f\u4ea7"
    return {"page": "production_cooking", "reason": "matched", "recipe": title,
            "recipe_verified": recipe_verified, "quantity": quantity, "owned_product": stock,
            "materials": materials, "queues": queues, "duration_seconds": seconds,
            "start_visible": start, "queue_verified": all(q["status"] != "unverified" for q in queues)}


def _material_counter(rgb):
    # Bound all glyphs, including red insufficient-stock digits, before trimming
    # background. Fixed narrow crops can silently remove a leading digit.
    region = rgb[269:285, 845:940]
    values = region.astype(int)
    red = (values[:, :, 0] > values[:, :, 1]+50) & (values[:, :, 0] > values[:, :, 2]+30)
    ink = (values.max(2) < 170) | red
    ys, xs = np.where(ink)
    if not len(xs) or (xs.min() == 0 or xs.max() == region.shape[1]-1
                       or ys.min() == 0 or ys.max() == region.shape[0]-1):
        return None
    x0, x1 = max(0, xs.min()-2), min(region.shape[1], xs.max()+3)
    y0, y1 = max(0, ys.min()-2), min(region.shape[0], ys.max()+3)
    crop = region[y0:y1, x0:x1]
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    red = red[y0:y1, x0:x1]
    variants = [crop] + [np.repeat(np.where((gray < threshold) | red, 0, 255)
                                  .astype(np.uint8)[:, :, None], 3, axis=2)
                         for threshold in (170, 190)]
    readings = []
    for variant in variants:
        raw = _line(variant, (0, 0, variant.shape[1], variant.shape[0]))
        counter = parse_progress(raw) if raw else None
        if counter is not None:
            readings.append(counter)
    # Malformed slash reads abstain; any conflicting complete read rejects the
    # observation. Never repair digits using the expected recipe cost.
    return readings[0] if len(readings) >= 2 and len(set(readings)) == 1 else None


def detect_production(rgb):
    """Native RGB only; an overview's working label is not queue/timer evidence."""
    if not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8 or rgb.shape != (720, 1280, 3):
        return {"page": "unknown", "reason": "invalid_rgb"}
    if all(_match(rgb, name) for name in ("buildings_title", "buildings_tab")):
        return _buildings(rgb)
    if all(_match(rgb, name) for name in ("cooking_title", "cooking_tabs", "cooking_close")):
        return _cooking(rgb)
    return detect_home(rgb)


def _integer(value, minimum=0):
    return type(value) is int and value >= minimum


def _recipe_evidence(obs):
    if not isinstance(obs, dict):
        return False
    materials = obs.get("materials")
    return bool(obs.get("page") == "production_cooking" and obs.get("recipe") == BISCUIT
                and obs.get("recipe_verified") is True and type(obs.get("quantity")) is int
                and obs["quantity"] == 1
                and _integer(obs.get("owned_product")) and isinstance(materials, list)
                and len(materials) == 1 and isinstance(materials[0], dict)
                and materials[0].get("key") == "biscuit_material"
                and _integer(materials[0].get("owned")) and type(materials[0].get("required")) is int
                and materials[0]["required"] == 4)


def _idle(obs):
    return obs.get("queues") == [{"slot": i, "status": "idle"} for i in range(1, 5)]


def _ready(obs):
    queues = obs.get("queues", [])
    return bool(isinstance(queues, list) and len(queues) == 4 and isinstance(queues[0], dict)
                and type(queues[0].get("slot")) is int and queues[0]["slot"] == 1
                and queues[0].get("status") == "ready" and queues[0].get("recipe") == BISCUIT
                and queues[0].get("count") == [1, 1]
                and all(type(n) is int for n in queues[0]["count"])
                and queues[1:] == [{"slot": i, "status": "idle"} for i in range(2, 5)])


def _transition_verified(kind, before, after):
    if not _recipe_evidence(before) or not _recipe_evidence(after):
        return False
    before_owned, after_owned = before["materials"][0]["owned"], after["materials"][0]["owned"]
    if kind == "start":
        return bool(_idle(before) and _ready(after) and before_owned-after_owned == 4
                    and before["owned_product"] == after["owned_product"])
    return bool(kind == "collect" and _ready(before) and _idle(after)
                and after["owned_product"] == before["owned_product"]+1 and before_owned == after_owned)


def _key(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def _request_key(request):
    return _key({"building": request["building"], "recipe": request["recipe"]})


def _date(value):
    return isinstance(value, str) and datetime.fromisoformat(value).tzinfo is not None


def _valid_job(job):
    return bool(isinstance(job, dict) and isinstance(job.get("id"), str) and job["id"]
                and job.get("building") == "cooking" and job.get("recipe") == BISCUIT
                and type(job.get("quantity")) is int and job["quantity"] == 1
                and job.get("origin") in ("started", "existing")
                and job.get("status") in ("ready", "collected") and _date(job.get("verified_at")))


def _same_ready_job(job, obs):
    previous = job.get("ready_observation")
    return bool(_recipe_evidence(previous) and _recipe_evidence(obs) and _ready(previous) and _ready(obs)
                and previous["materials"] == obs["materials"]
                and previous["owned_product"] == obs["owned_product"])


def owned_quantity(materials, *, requested, reserve=0):
    """Plan one-unit recipe batches; this calculation never authorizes input."""
    if not _integer(requested) or not _integer(reserve):
        raise ValueError("requested and reserve must be nonnegative integers")
    if not isinstance(materials, list) or not materials:
        return 0
    keys, quantity = set(), requested
    for row in materials:
        if (not isinstance(row, dict) or not isinstance(row.get("key"), str)
                or not row["key"] or row["key"] in keys
                or not _integer(row.get("owned")) or not _integer(row.get("required"), 1)):
            return 0
        keys.add(row["key"])
        quantity = min(quantity, max(0, row["owned"]-reserve)//row["required"])
    return quantity


def _settings(value):
    if value is None:
        value = {}
    defaults = {"queues": [], "material_reserve": 0, "max_material": 4, "max_output": 1, "product_target": None}
    if not isinstance(value, dict) or set(value)-defaults.keys():
        raise ValueError("settings accepts queues, material_reserve, max_material, max_output and product_target only")
    result = defaults | value
    if "product_target" in value and not _integer(value["product_target"]):
        raise ValueError("product_target must be a nonnegative integer when supplied")
    for field in ("material_reserve", "max_material", "max_output"):
        if not _integer(result[field]) or result[field] > 100000:
            raise ValueError(f"{field} must be an integer in [0, 100000]")
    if not isinstance(result["queues"], list) or len(result["queues"]) > 24:
        raise ValueError("queues must be a list of at most 24 requests")
    queues, keys = [], set()
    for row in result["queues"]:
        if (not isinstance(row, dict) or set(row) != {"building", "recipe", "quantity"}
                or not isinstance(row["building"], str) or not row["building"].strip()
                or not isinstance(row["recipe"], str) or not row["recipe"].strip()
                or not _integer(row["quantity"]) or row["quantity"] > 100):
            raise ValueError("queue entries need building, recipe and integer quantity in [0, 100]")
        row = {**row, "recipe": _text(row["recipe"])}
        key = _request_key(row)
        if key in keys:
            raise ValueError("duplicate production queue")
        keys.add(key)
        queues.append(row)
    result["queues"] = queues
    return result


class _Stop(Exception):
    pass


class _Run:
    def __init__(self, device, progress, checkpoint, now, sleep, settings_key):
        self.device, self.checkpoint, self.now, self.sleep = device, checkpoint, now, sleep
        self.settings_key = settings_key
        self.budget_jobs = set()
        self.used_material, self.used_output = 0, 0
        self.validated = False
        self.progress = copy.deepcopy(progress) if progress is not None else {
            "version": 1, "task": "home_production", "serial": str(device.serial),
            "in_flight": None, "jobs": [], "next_run": None}
        self.result = {"task": "home_production", "serial": str(device.serial),
                       "ok": False, "verified": False, "completed": False, "status": "blocked",
                       "reason": None, "human_takeover": False, "retryable": False,
                       "final_page": "unknown", "pending": [], "deferred": [],
                       "started": [], "collected": [], "satisfied": [], "next_run": None,
                       "progress": self.progress, "evidence": {"states": [], "actions": []}}
        self.last = None
        self.last_capture_at = None

    def validate(self):
        p = self.progress
        if (not isinstance(p, dict) or type(p.get("version")) is not int or p["version"] != 1
                or p.get("task") != "home_production" or p.get("serial") != str(self.device.serial)
                or "in_flight" not in p or not isinstance(p.get("jobs"), list)):
            raise _Stop("invalid_checkpoint")
        try:
            json.dumps(p, allow_nan=False)
            if p.get("next_run") is not None and not _date(p["next_run"]):
                raise ValueError("timezone required")
            if len(p["jobs"]) > 64 or not all(_valid_job(job) for job in p["jobs"]):
                raise ValueError("invalid jobs")
            if (len({job["id"] for job in p["jobs"]}) != len(p["jobs"])
                    or sum(job["status"] == "ready" for job in p["jobs"]) > 1):
                raise ValueError("ambiguous jobs")
            cycle = p.get("cycle")
            if cycle is not None and (not isinstance(cycle, dict)
                    or not isinstance(cycle.get("settings_key"), str) or not cycle["settings_key"]
                    or not isinstance(cycle.get("started"), list)
                    or len(cycle["started"]) > 100
                    or not all(k == _request_key({"building": "cooking", "recipe": BISCUIT}) for k in cycle["started"])
                    or type(cycle.get("complete")) is not bool):
                raise ValueError("invalid cycle")
            if p["jobs"] and cycle is None:
                raise ValueError("jobs without cycle accounting")
            if cycle is not None and cycle["complete"] and p.get("next_run") is None:
                raise ValueError("completed cycle without deadline")
            for job in p["jobs"]:
                if job["status"] == "ready" and not _same_ready_job(job, job.get("ready_observation")):
                    raise ValueError("ready job without counter evidence")
            if cycle is not None and sum(job["status"] == "ready" and job["origin"] == "started"
                                         for job in p["jobs"]) > len(cycle["started"]):
                raise ValueError("ready job missing period accounting")
        except (ValueError, TypeError, OverflowError) as exc:
            raise _Stop("invalid_checkpoint") from exc
        flight = p["in_flight"]
        if flight is not None:
            try:
                valid = (isinstance(flight, dict) and flight.get("kind") in ("start", "collect")
                         and isinstance(flight.get("job_id"), str) and bool(flight["job_id"])
                         and _date(flight.get("at")) and isinstance(flight.get("before"), dict)
                         and _recipe_evidence(flight["before"]) and isinstance(cycle, dict) and not cycle["complete"]
                         and flight.get("settings_key") == cycle["settings_key"]
                         and flight.get("request_key") == _request_key({"building": "cooking", "recipe": BISCUIT})
                         and type(flight.get("deliveries", 1)) is int
                         and 1 <= flight.get("deliveries", 1) <= _MAX_COLLECT_DELIVERIES
                         and ("last_delivery_at" not in flight or _date(flight["last_delivery_at"]))
                         and ((_idle(flight["before"]) and flight["before"]["materials"][0]["owned"] >= 4)
                              if flight["kind"] == "start" else _ready(flight["before"])))
            except (TypeError, ValueError, KeyError, AttributeError):
                valid = False
            if not valid:
                raise _Stop("uncertain_action_requires_reconciliation")
            existing = next((job for job in p["jobs"] if job["id"] == flight["job_id"]), None)
            if ((flight["kind"] == "start" and existing is not None)
                    or (flight["kind"] == "collect" and existing is not None
                        and (existing["status"] != "ready" or not _same_ready_job(existing, flight["before"])))):
                raise _Stop("invalid_checkpoint")
        # A partial cycle's confirmed starts remain charged even when the last
        # collection commit reached disk just before the process died.
        if cycle is not None and not cycle["complete"]:
            self.used_output = len(cycle["started"])
            self.used_material = self.used_output*4
            self.budget_jobs = {job["id"] for job in p["jobs"] if job["origin"] == "started"}
        for job in p["jobs"]:
            if job["status"] == "ready" and job["origin"] == "started":
                self.charge(job["id"])
        if flight is not None and flight["kind"] == "start":
            self.charge(flight["job_id"])
        self.validated = True

    def charge(self, job_id):
        if job_id not in self.budget_jobs:
            self.budget_jobs.add(job_id)
            self.used_material += 4
            self.used_output += 1

    def save(self, state=None, *, required=False):
        if required and not callable(self.checkpoint):
            raise _Stop("checkpoint_required")
        if self.checkpoint is not None:
            try:
                if inspect.iscoroutinefunction(self.checkpoint):
                    raise ValueError("checkpoint must persist synchronously")
                value = self.checkpoint(copy.deepcopy(self.progress if state is None else state))
                if value is False:
                    raise ValueError("checkpoint declined")
                if inspect.isawaitable(value):
                    if inspect.iscoroutine(value):
                        value.close()
                    raise ValueError("checkpoint must persist synchronously")
            except Exception as exc:
                raise _Stop("checkpoint_error") from exc

    def observe(self, allowed, predicate=None):
        self.last = self.last_capture_at = None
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
                obs = detect_production(frame)
            except Exception as exc:
                raise _Stop("detection_error") from exc
            self.result["evidence"]["states"].append(copy.deepcopy(obs))
            self.result["final_page"] = obs["page"]
            if obs["reason"] == "invalid_rgb":
                raise _Stop("invalid_rgb")
            if (obs["page"] in allowed and obs == previous and previous_at is not None
                    and (predicate is None or predicate(obs))):
                checked_at = time.monotonic()
                if (0 <= checked_at-previous_at <= _MAX_FRAME_AGE
                        and 0 <= checked_at-captured_at <= _MAX_FRAME_AGE):
                    self.last, self.last_capture_at = obs, captured_at
                    return obs
            previous, previous_at = obs, captured_at
        raise _Stop("unconfirmed_page")

    def require_fresh_source(self):
        if self.last is None:
            raise _Stop("unconfirmed_source")
        if (self.last_capture_at is None
                or not 0 <= time.monotonic()-self.last_capture_at <= _MAX_FRAME_AGE):
            raise _Stop("stale_source")

    def navigate(self, name, xy, allowed):
        self.require_fresh_source()
        self.last = self.last_capture_at = None
        action = {"name": name, "xy": list(xy), "outcome": "unconfirmed"}
        self.result["evidence"]["actions"].append(action)
        self.result["final_page"] = "unknown"
        try:
            self.device.tap(*xy)
        except Exception as exc:
            action["outcome"] = "tap_error"
            raise _Stop("tap_error") from exc
        self.sleep(1)
        obs = self.observe(allowed)
        action["outcome"] = "navigation_verified"
        return obs

    def commit_action(self, obs):
        flight = self.progress["in_flight"]
        if flight is None or not _transition_verified(flight["kind"], flight["before"], obs):
            raise _Stop("action_postcondition_unverified")
        candidate = copy.deepcopy(self.progress)
        status = "ready" if flight["kind"] == "start" else "collected"
        existing = next((j for j in candidate["jobs"] if j["id"] == flight["job_id"]), None)
        job = {"id": flight["job_id"], "building": "cooking", "recipe": BISCUIT, "quantity": 1,
               "status": status, "verified_at": self.now().isoformat(), "production_progress": [1, 1],
               "origin": "started" if flight["kind"] == "start" else
               existing["origin"] if existing else "existing"}
        if status == "ready":
            job["ready_observation"] = copy.deepcopy(obs)
        if existing is None:
            candidate["jobs"].append(job)
        else:
            existing.update(job)
        candidate["jobs"] = candidate["jobs"][-64:]
        if flight["kind"] == "start" and existing is None:
            candidate["cycle"]["started"].append(flight["request_key"])
        candidate["in_flight"] = None
        # Commit the whole candidate before clearing the live intent. A callback
        # which writes and then raises leaves either checkpoint safe to resume.
        self.save(candidate, required=True)
        self.progress.clear()
        self.progress.update(candidate)
        if job["origin"] == "started":
            self.charge(job["id"])
        self.result["started" if flight["kind"] == "start" else "collected"].append(copy.deepcopy(job))

    def reconcile(self, obs):
        flight = self.progress["in_flight"]
        predicate = lambda current: _transition_verified(flight["kind"], flight["before"], current)
        retry = None
        if (not predicate(obs) and flight["kind"] == "collect"
                and _same_ready_job({"ready_observation": flight["before"]}, obs)
                and obs["queues"][0].get("collect_visible") is True
                and (self.now()-datetime.fromisoformat(flight.get("last_delivery_at", flight["at"])))
                .total_seconds() >= _COLLECT_RETRY_DELAY):
            retry = self.redeliver_collect(obs)
        if not predicate(obs):
            obs = self.observe({"production_cooking"}, predicate)
        self.commit_action(obs)
        if retry is not None:
            retry["outcome"] = "collect_verified"
        return obs

    def redeliver_collect(self, obs):
        flight = self.progress["in_flight"]
        if (flight["kind"] != "collect"
                or not _same_ready_job({"ready_observation": flight["before"]}, obs)
                or obs["queues"][0].get("collect_visible") is not True):
            raise _Stop("collection_precondition_unverified")
        if flight.get("deliveries", 1) >= _MAX_COLLECT_DELIVERIES:
            raise _Stop("collection_delivery_limit")
        if self.last != obs:
            raise _Stop("unconfirmed_source")
        self.require_fresh_source()
        # Retain the original receipt and job identity. A failed write or lost
        # input acknowledgement consumes this attempt, never another recipe.
        flight["deliveries"] = flight.get("deliveries", 1)+1
        flight["last_delivery_at"] = self.now().isoformat()
        self.save(required=True)
        self.require_fresh_source()
        action = {"name": "retry_collect_biscuit", "xy": list(COLLECT), "outcome": "unconfirmed",
                  "delivery": flight["deliveries"],
                  "source_state_index": len(self.result["evidence"]["states"])-1}
        self.result["evidence"]["actions"].append(action)
        self.last = self.last_capture_at = None
        try:
            self.device.tap(*COLLECT)
        except Exception as exc:
            action["outcome"] = "tap_error"
            raise _Stop("tap_error") from exc
        return action

    def act(self, kind, obs, request):
        if self.progress["in_flight"] is not None:
            raise _Stop("uncertain_action_requires_reconciliation")
        if not callable(self.checkpoint):
            raise _Stop("checkpoint_required")
        if self.last != obs or not _recipe_evidence(obs):
            raise _Stop("unconfirmed_source")
        self.require_fresh_source()
        if kind == "start":
            if not _idle(obs) or not obs.get("start_visible") or obs["materials"][0]["owned"] < 4:
                raise _Stop("start_precondition_unverified")
            job_id, xy = uuid4().hex, START
        else:
            if not _ready(obs):
                raise _Stop("collection_precondition_unverified")
            if not obs["queues"][0].get("collect_visible"):
                source = {"ready_observation": copy.deepcopy(obs)}
                obs = self.observe({"production_cooking"}, lambda current:
                                   _same_ready_job(source, current) and current["queues"][0].get("collect_visible") is True)
            previous = next((job for job in self.progress["jobs"] if job["status"] == "ready"), None)
            if previous is not None and not _same_ready_job(previous, obs):
                raise _Stop("retained_job_counters_changed")
            job_id, xy = previous["id"] if previous else uuid4().hex, COLLECT
        self.progress["cycle"]["complete"] = False
        self.progress["in_flight"] = {"kind": kind, "job_id": job_id, "before": copy.deepcopy(obs),
                                      "settings_key": self.progress["cycle"]["settings_key"], "request_key": _request_key(request),
                                      "at": self.now().isoformat(), "deliveries": 1}
        if not self.progress.get("next_run") or datetime.fromisoformat(self.progress["next_run"]) <= self.now():
            self.progress["next_run"] = (self.now()+timedelta(seconds=300)).isoformat()
        if kind == "start":
            self.charge(job_id)
        self.save(required=True)
        # Snapshot construction and synchronous persistence consume frame age.
        # Keep the durable intent intact if either took too long to tap safely.
        self.require_fresh_source()
        action = {"name": kind+"_biscuit", "xy": list(xy), "outcome": "unconfirmed",
                  "source_state_index": len(self.result["evidence"]["states"])-1}
        self.result["evidence"]["actions"].append(action)
        self.last = self.last_capture_at = None
        self.result["final_page"] = "unknown"
        try:
            self.device.tap(*xy)
        except Exception as exc:
            action["outcome"] = "tap_error"
            raise _Stop("tap_error") from exc
        after = self.observe({"production_cooking"}, lambda current: _transition_verified(kind, obs, current))
        self.commit_action(after)
        action["outcome"] = kind+"_verified"
        return after

    def finish(self, reason, *, observed=False, verified=False):
        deadline = (self.now()+timedelta(seconds=300)).isoformat()
        if self.validated:
            if self.progress.get("next_run") and datetime.fromisoformat(self.progress["next_run"]) > self.now():
                deadline = self.progress["next_run"]
            self.progress["next_run"] = deadline
        completed = bool(verified and not self.result["pending"] and not self.result["deferred"])
        self.result.update(reason=reason, status=("completed" if completed else "pending") if observed else "blocked",
                           ok=observed, verified=verified, completed=completed, next_run=deadline,
                           retryable=observed and not completed, human_takeover=not observed)
        self.result["budget_used"] = {"material": self.used_material, "output": self.used_output}
        return self.result


def _utcnow():
    return datetime.now(UTC)


def run_home_production(device, *, progress=None, checkpoint=None, settings=None,
                        sleep=time.sleep, now=_utcnow):
    """Collect, produce and collect a captured one-unit biscuit request.

    ``settings`` accepts queues [{building, recipe, quantity}], material_reserve
    (default 0), max_material (default 4), max_output (default 1). Empty queues
    never spend. Each requested unit starts one biscuit with four owned wheat.
    Optional product_target is a nonnegative inventory target: reconcile/collect
    existing jobs first, then stop starting when verified owned stock reaches it.
    Omit it for no stock target. It is independent of home food/satiety settings.
    Caps apply to this invocation, including retained starts from an unfinished
    cycle and reconciled intents; they are not inventory targets. Persisted counts
    also prevent exceeding queue quantity during the five-minute period.
    Collection of existing completed output does not spend either budget.
    A completed invocation has a persisted five-minute recheck deadline.
    A synchronous checkpoint is required before every start/collect input.
    Collection may be redelivered on resume only for the same unchanged ready
    output after five seconds, with at most three durable deliveries per job.
    Production starts are never redelivered.
    Matching observations and input sources must be at most ten seconds old;
    screenshot/OCR time and checkpoint latency count toward that limit.
    This function does not feed, purchase, refresh, or claim timer verification
    from a pre-start recipe duration. It leaves the recognized panel open.
    """
    config = _settings(settings)
    requests = [row for row in config["queues"] if row["quantity"]]
    run = _Run(device, progress, checkpoint, now, sleep, _key(config))
    try:
        run.validate()
        obs = run.observe({"world", "main_menu", "home_hub", "production_buildings", "production_cooking"})
        if obs["page"] == "world":
            obs = run.navigate("open_menu", (60, 46), {"main_menu"})
        if obs["page"] == "main_menu":
            if not obs.get("home_entry"):
                raise _Stop("home_entry_unconfirmed")
            obs = run.navigate("open_home", (373, 648), {"home_hub"})
        if obs["page"] == "home_hub":
            obs = run.navigate("open_buildings", BUILDINGS_ENTRY, {"production_buildings"})
        if obs["page"] == "production_buildings" and (run.progress["in_flight"] is not None
                or any(r["building"] == "cooking" for r in requests)):
            obs = run.navigate("open_cooking", COOKING_ENTRY, {"production_cooking"})
        if run.progress["in_flight"] is not None:
            if obs["page"] != "production_cooking":
                raise _Stop("reconciliation_page_unconfirmed")
            obs = run.reconcile(obs)
        cycle = run.progress.get("cycle")
        retained = any(job["status"] == "ready" for job in run.progress["jobs"])
        if retained and cycle is not None:
            cycle["complete"] = False
        same_cycle = cycle is not None
        cooldown = bool(same_cycle and cycle["complete"] and run.progress.get("next_run")
                        and datetime.fromisoformat(run.progress["next_run"]) > now())
        if not same_cycle or (cycle["complete"] and not cooldown):
            run.progress["cycle"] = {"settings_key": run.settings_key, "started": [], "complete": False}
        verified = False
        for request in requests:
            reason = "recipe_panel_not_captured"
            if (request["building"] == "cooking" and obs["page"] == "production_cooking"
                    and request["recipe"] == obs["recipe"] and obs["recipe_verified"]):
                reason = None
                if not _recipe_evidence(obs):
                    reason = "materials_or_quantity_unverified"
                else:
                    if _ready(obs):
                        obs = run.act("collect", obs, request)
                    if reason is None and not _idle(obs):
                        reason = "queue_unverified"
                    if reason is None and any(job["status"] == "ready" for job in run.progress["jobs"]):
                        raise _Stop("stored_job_not_reconciled")
                    target = config["product_target"]
                    if reason is None and cooldown and (target is None or obs["owned_product"] < target):
                        verified, reason = True, "production_check_not_due"
                    while reason is None and run.progress["cycle"]["started"].count(_request_key(request)) < request["quantity"]:
                        if target is not None and obs["owned_product"] >= target:
                            break
                        if run.used_material+4 > config["max_material"]:
                            verified, reason = True, "material_budget_exhausted"
                        elif run.used_output+1 > config["max_output"]:
                            verified, reason = True, "output_budget_exhausted"
                        elif not owned_quantity(obs["materials"], requested=1, reserve=config["material_reserve"]):
                            verified, reason = True, "insufficient_owned_materials"
                        elif not obs.get("start_visible"):
                            reason = "start_control_unverified"
                        else:
                            obs = run.act("start", obs, request)
                            obs = run.act("collect", obs, request)
                    if reason is None:
                        verified = True
                        if target is not None and obs["owned_product"] >= target:
                            run.result["satisfied"].append({**request, "owned_product": obs["owned_product"],
                                                            "product_target": target, "reason": "product_target_reached"})
            if reason:
                run.result["pending"].append({**request, "reason": reason})
        if not requests and any(job["status"] == "ready" for job in run.progress["jobs"]):
            run.result["pending"].append({"building": "cooking", "recipe": BISCUIT,
                                           "reason": "retained_job_requires_collection"})
        run.result["observation"] = copy.deepcopy(obs)
        run.progress["last_observation"] = copy.deepcopy(obs)
        run.progress["observed_at"] = now().isoformat()
        if not cooldown:
            run.progress["next_run"] = (now()+timedelta(seconds=300)).isoformat()
        run.progress["cycle"]["complete"] = not any(job["status"] == "ready" for job in run.progress["jobs"])
        run.save()
        reason = "production_cycle_verified" if verified else "production_observed_actions_deferred"
        if run.result["satisfied"] and not run.result["pending"]:
            reason = "product_target_reached"
        return run.finish(reason, observed=True, verified=verified)
    except _Stop as exc:
        return run.finish(str(exc))
