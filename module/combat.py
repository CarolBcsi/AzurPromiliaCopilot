"""Guarded navigation, native-auto battle, rewards, and resource verification.

No device access occurs on import. Registered profiles supply observed controls;
the runner never purchases resources or synthesizes attack inputs.
"""

import copy
import json
import math
import re
import time
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from module.ocr import parse_integer, parse_progress, recognize
from module.vision import classify

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "combat"
_REQUIRED = {"ready", "setup", "battle", "victory"}
_STOP_LABELS = {
    "\u6311\u6218\u5931\u8d25": "defeat", "\u6218\u6597\u5931\u8d25": "defeat",
    "\u590d\u6d3b": "revive", "\u786e\u8ba4\u590d\u6d3b": "revive",
    "\u8d2d\u4e70": "purchase", "\u786e\u8ba4\u8d2d\u4e70": "purchase",
    "\u8865\u5145\u4f53\u529b": "purchase", "\u4f53\u529b\u4e0d\u8db3": "resource_empty",
    "CHALLENGEFAILED": "defeat", "ChallengeFailed": "defeat",
}
_STOPS = {"defeat", "revive", "purchase", "resource_empty", "auto_collect"}
_AUTO_COLLECT = "\u81ea\u52a8\u6258\u7ba1\u9886\u53d6\u539f\u521d\u4e4b\u6d41\u5b9d\u7bb1"
_AUTO_STATUS = {"\u5f85\u673a\u4e2d": "idle", "\u81ea\u52a8\u6218\u6597\u4e2d": "on"}


def _native_hold(device, *, dx, dy, seconds):
    from module.touch import hold_joystick
    hold_joystick(device, dx, dy, seconds)


@dataclass(frozen=True)
class CombatConfig:
    stage_id: str
    progress_key: str | None = None
    max_fights: int | None = None
    resource_cap: int = 0
    reserve: int = 0
    fight_timeout: float = 1200.0
    transition_timeout: float = 60.0
    poll_interval: float = 1.0
    stall_timeout: float = 30.0
    cutscene_timeout: float = 120.0
    difficulty: str | int | None = None
    max_runs: int | None = None
    multiplier: int = 1
    state_timeout: float = 900.0
    navigate: bool = False
    max_frame_age: float = 10.0

    def __post_init__(self):
        for name in ("stage_id",):
            if not isinstance(getattr(self, name), str) or not getattr(self, name).strip():
                raise ValueError(f"{name} must be explicit and nonempty")
        if self.progress_key is not None and (not isinstance(self.progress_key, str) or not self.progress_key.strip()):
            raise ValueError("progress_key must be nonempty or None for run-count completion")
        if self.max_runs is None and self.max_fights is None:
            raise ValueError("max_runs or max_fights must be explicit")
        if self.max_runs is not None:
            if self.max_fights is not None and self.max_fights != self.max_runs:
                raise ValueError("max_runs conflicts with max_fights")
            object.__setattr__(self, "max_fights", self.max_runs)
        for name, low in (("max_fights", 1), ("resource_cap", 0), ("reserve", 0), ("multiplier", 1)):
            value = getattr(self, name)
            if type(value) is not int or value < low:
                raise ValueError(f"{name} must be an integer >= {low}")
        if self.multiplier not in (1, 2, 3):
            raise ValueError("multiplier must be 1, 2 or 3")
        if self.difficulty is not None and (type(self.difficulty) not in (str, int)
                or not str(self.difficulty).strip()):
            raise ValueError("difficulty must be an explicit label or integer")
        if type(self.navigate) is not bool:
            raise ValueError("navigate must be bool")
        for name, low, high in (("fight_timeout", 1, 3600), ("transition_timeout", 1, 120),
                                ("poll_interval", 0.1, 5), ("stall_timeout", 1, 900),
                                ("cutscene_timeout", 1, 900), ("state_timeout", 1, 3600),
                                ("max_frame_age", 1, 30)):
            value = getattr(self, name)
            if (type(value) not in (int, float) or not math.isfinite(value)
                    or not low <= value <= high):
                raise ValueError(f"{name} must be finite and in [{low}, {high}]")


def _text(value):
    return "".join(unicodedata.normalize("NFKC", value).split())


@lru_cache(maxsize=1)
def _profiles():
    raw = _fragments("profiles")
    resolved = {}

    def resolve(name, visited):
        if name in visited:
            raise ValueError("cyclic combat stage inheritance: " + name)
        profile = copy.deepcopy(raw[name])
        parent = profile.pop("extends", None)
        if parent:
            profile = _merge(resolve(parent, {*visited, name}), profile)
        resolved[name] = profile
        return profile

    for name in raw:
        resolve(name, set())
    return resolved


def _fragments(kind):
    result = {}
    files = [ASSETS / (kind + ".json"), *sorted(ASSETS.glob("*/*.json"))]
    for path in files:
        value = json.loads(path.read_text())
        if kind in value and isinstance(value[kind], dict):
            value = value[kind]
        elif not path.stem.startswith(kind):
            continue
        for name, spec in value.items():
            if name in result:
                raise ValueError(f"duplicate combat {kind} ID: {name}")
            result[name] = copy.deepcopy(spec)
            if kind == "anchors":
                result[name]["asset_dir"] = str(path.parent)
    return result


def _merge(base, override):
    result = copy.deepcopy(base)
    for key, value in override.items():
        if value is None:
            result.pop(key, None)
        elif isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _difficulty(value):
    text = _text(str(value)).upper()
    return {"1": "I", "2": "II", "3": "III", "4": "IV", "5": "V"}.get(text, text)


def _resolve_stage(config):
    profiles = _profiles()
    if config.stage_id in profiles:
        profile = profiles[config.stage_id]
        if config.difficulty is not None and _difficulty(config.difficulty) != _difficulty(profile["difficulty"]):
            raise _Stop("stage_difficulty_mismatch")
        return config.stage_id
    candidates = [key for key, profile in profiles.items()
                  if profile.get("stage_key") == config.stage_id
                  and config.difficulty is not None
                  and _difficulty(profile["difficulty"]) == _difficulty(config.difficulty)]
    if len(candidates) != 1:
        raise _Stop("stage_not_registered")
    return candidates[0]


def stage_registry():
    """JSON-safe modes/stages; adding a registry entry needs no engine branch."""
    return {key: {"stage": spec["stage"], "stage_key": spec.get("stage_key", key),
                  "mode": spec.get("mode", "crisis"), "difficulty": spec["difficulty"],
                  "resource": spec["resource"], "cost": spec["cost"],
                  "config_group": spec["config_group"],
                  "supported_difficulties": [spec["difficulty"]],
                  "supported_multipliers": list(spec.get("supported_multipliers", [1])),
                  "default_enabled": False, "default_schedule": spec.get("schedule", "daily"),
                  "schedule_choices": ["daily", "weekly"],
                  "unavailable_reason": spec.get("unavailable_reason"),
                  **combat_capabilities(key)} for key, spec in _profiles().items()}


def _label_target(rgb, spec, ocr):
    region = spec["box"]
    if spec.get("line"):
        value = _line(rgb, region, ocr)
        return list(spec["xy"]) if value == _text(spec["text"]) else None
    rows = ocr(rgb, region=tuple(region), min_confidence=0.90)
    found = [row for row in rows if 0.90 <= row["confidence"] <= 1
             and _text(row["text"]) == _text(spec["text"])]
    if len(found) != 1:
        return None
    x0, y0, x1, y1 = found[0]["box"]
    if not (region[0] <= x0 < x1 <= region[2] and region[1] <= y0 < y1 <= region[3]):
        return None
    return [round((x0 + x1) / 2), round((y0 + y1) / 2)]


def _navigation_observation(rgb, step, ocr):
    if not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8 or rgb.shape != (720, 1280, 3):
        return None
    if step.get("base_page") and classify(rgb)["page"] != step["base_page"]:
        return None
    if not all(_matches(rgb, name) for name in step.get("anchors", [])):
        return None
    if not all(_line(rgb, line["box"], ocr) == _text(line["text"]) for line in step.get("lines", [])):
        return None
    target = _label_target(rgb, step["target"], ocr)
    return {"page": step["page"], "command": step["name"], "xy": target} if target else None


def navigate_from_world(device, config, *, ocr=recognize, sleep=time.sleep,
                        monotonic=time.monotonic, route_to=None):
    """Reach the configured selected stage through observed commission controls.

    Uses recovery only to reach the menu, never to close a running fight. Every
    later hop is registry data and needs two fresh guarded frames. No battle or
    resource inputs are sent here. Can also start on an already selected stage.
    """
    if not isinstance(config, CombatConfig):
        raise TypeError("config must be CombatConfig")
    run = _Run(device, config, None, ocr, sleep, monotonic, None)
    if run.preflight_error:
        return run.finish(run.preflight_error)
    phase = "navigation_start"
    try:
        state = run.observe()
        if state["page"] in {"ready", "setup"}:
            run.wait({"ready", "setup"})
            return run.finish("selected_stage_verified", completed=True)
        if state["page"] not in {"world", "unknown"}:
            raise _Stop("ongoing_combat_or_result")
        navigation = run.profile.get("navigation")
        if navigation is None:
            raise _Stop("stage_navigation_not_observed")
        data = json.loads((ASSETS / "navigation.json").read_text())
        steps = copy.deepcopy(data["routes"][navigation["route"]])
        steps.extend(copy.deepcopy(navigation.get("selectors", [])))
        if route_to is None:
            from module.recovery import route_to
        phase = "route_to_menu"
        recovery = route_to(device, "menu", clock=monotonic, sleep=sleep)
        run.result["evidence"]["recovery"] = recovery
        if recovery.get("ok") is not True or recovery.get("verified") is not True:
            if recovery.get("final_page") in {"combat_ready", "daily_resource_catalog", "daily_resource_setup"}:
                # Returning from a result can finish loading during routing.
                # Revalidate this exact stage before bypassing menu navigation.
                run.wait({"ready", "setup"})
                return run.finish("selected_stage_verified", completed=True)
            raise _Stop("route_to_menu_" + recovery.get("reason", "unverified"))
        for step in steps:
            phase = step["name"]
            previous = None
            deadline = monotonic() + config.transition_timeout
            for _ in range(math.ceil(config.transition_timeout / config.poll_interval) + 1):
                if monotonic() >= deadline:
                    raise _Stop(phase + "_timeout")
                captured_at = monotonic()
                rgb = device.screenshot()
                obs = _navigation_observation(rgb, step, ocr)
                run.result["evidence"]["states"].append(obs or {"page": "unknown", "phase": phase})
                run.result["final_page"] = obs["page"] if obs else "unknown"
                if monotonic() >= deadline:
                    raise _Stop(phase + "_timeout")
                if monotonic() - captured_at > config.max_frame_age:
                    raise _Stop(phase + "_stale_observation")
                if obs is not None and obs == previous:
                    action = {"name": phase, "xy": obs["xy"], "outcome": "unconfirmed",
                              "source_state_index": len(run.result["evidence"]["states"]) - 1}
                    run.result["evidence"]["actions"].append(action)
                    device.tap(*obs["xy"])
                    action["outcome"] = "sent"
                    break
                previous = obs
                sleep(config.poll_interval)
            else:
                raise _Stop(phase + "_timeout")
        run.wait({"ready", "setup"})
        return run.finish("selected_stage_verified", completed=True)
    except _Stop as exc:
        return run.finish(exc.reason)
    except Exception as exc:  # noqa: BLE001 - navigation errors never retry a control
        run.result["error_type"] = type(exc).__name__
        return run.finish(phase + "_error")


@lru_cache(maxsize=1)
def _templates():
    result = {}
    for name, spec in _fragments("anchors").items():
        with Image.open(Path(spec["asset_dir"]) / spec.get("file", name + ".png")) as image:
            rgb = np.asarray(image.convert("RGB"))
        x0, y0, x1, y1 = spec["box"]
        if rgb.shape != (y1 - y0, x1 - x0, 3):
            raise ValueError(f"Invalid combat template: {name}")
        result[name] = (spec, rgb)
    return result


def combat_capabilities(stage_id):
    """Read-only readiness for callers; configuration cannot enable unknown UI."""
    profile = _profiles().get(stage_id)
    if profile is None:
        return {"supported": False, "reason": "unknown_stage", "missing": []}
    required = set(profile.get("required_states", _REQUIRED)) | set(profile.get("completion_states", []))
    if profile.get("approach"):
        required.add("arena_approach")
    missing = sorted(required - profile["states"].keys())
    if profile.get("native_auto_verified") is not True:
        missing.append("native_auto_verification")
    if profile.get("approach") and profile["approach"].get("verified") is not True:
        missing.append("approach_verification")
    return {"supported": not missing,
            "reason": "calibrated" if not missing else "capture_calibration_required",
            "missing": missing}


def _matches(rgb, name):
    spec, template = _templates()[name]
    x0, y0, x1, y1 = spec["box"]
    crop = rgb[y0:y1, x0:x1]
    if spec.get("kind") == "white_glyphs":
        mask = (template.min(axis=2) >= 180) & (np.ptp(template, axis=2) < 55)
        white = (crop.min(axis=2) >= 155) & (np.ptp(crop, axis=2) < 75)
        return bool(mask.sum() >= 20 and white[mask].mean() >= 0.85)
    if spec.get("kind") == "dark_glyphs":
        mask = template.max(axis=2) < 140
        dark = crop.max(axis=2) < 165
        return bool(mask.sum() >= 20 and (~mask).sum() >= 20
                    and dark[mask].mean() >= 0.90 and dark[~mask].mean() <= 0.15)
    if spec.get("kind") in {"blue_glyphs", "blue_silhouette", "gold_glyphs"}:
        def color_mask(image):
            r, g, b = image.astype(np.int16).transpose(2, 0, 1)
            return ((b > r + 15) & (b > g + 5)) if spec["kind"].startswith("blue_") else (
                (r > 170) & (g > 120) & (r > b + 40) & (g > b + 20))
        mask = color_mask(template)
        colored = color_mask(crop)
        if spec["kind"] == "blue_silhouette":
            # Balance digits have proportional widths, shifting the adjacent
            # icon; its internal shimmer also changes while the page is idle.
            if mask.sum() < 20:
                return False
            drift = spec.get("drift", 0)
            for dx in range(-drift, drift + 1):
                for dy in (-1, 0, 1):
                    tile = rgb[y0+dy:y1+dy, x0+dx:x1+dx]
                    if tile.shape != template.shape:
                        continue
                    candidate = color_mask(tile)
                    covered = cv2.dilate(candidate.astype(np.uint8), np.ones((3, 3), np.uint8))
                    if (0.6 <= candidate.sum() / mask.sum() <= 1.6
                            and covered[mask].mean() >= spec.get("min_coverage", 0.85)):
                        return True
            return False
        return bool(mask.sum() >= 5 and colored[mask].mean() >= spec.get("min_fill", 0.85)
                    and (not spec.get("max_extra") or colored[~mask].mean() <= spec["max_extra"]))
    delta = np.abs(crop.astype(np.int16) - template.astype(np.int16))
    return bool(delta.mean() <= spec.get("max_mean", 12)
                and (delta.max(axis=2) > 35).mean() <= spec.get("max_outliers", 0.08))


def _line(rgb, box, ocr, min_confidence=0.90):
    rows = ocr(rgb, region=tuple(box), min_confidence=min_confidence, line=True)
    if len(rows) != 1 or not min_confidence <= rows[0]["confidence"] <= 1:
        return None
    return _text(rows[0]["text"])


def _marker(rgb, ocr, template_name):
    """Only the observed front beacon; no search for routes or camera rotation."""
    template = _templates()[template_name][1]
    left, top, right, bottom = (580, 170, 700, 390)
    region = rgb[top:bottom, left:right]
    scores = cv2.matchTemplate(region, template, cv2.TM_CCOEFF_NORMED)
    _, score, _, (x, y) = cv2.minMaxLoc(scores)
    if score < 0.85:
        return None
    # Reject a second separated marker candidate, not adjacent match pixels.
    ys, xs = np.where(scores >= 0.85)
    if np.any(np.abs(xs - x) > 8) or np.any(np.abs(ys - y) > 8):
        return None
    cx, cy = left + x + template.shape[1] // 2, top + y + template.shape[0] // 2
    raw = _line(rgb, (cx - 26, cy + 12, cx + 27, cy + 37), ocr)
    match = re.fullmatch(r"([0-9]{1,2})m", raw or "")
    return {"xy": [cx, cy], "distance_m": int(match[1]) if match else None,
            "centered": abs(cx - 640) <= 12, "score": round(score, 4)}


def _auto_status(rgb, ocr):
    raw = _line(rgb, (601, 546, 705, 576), ocr)
    raw = raw.rstrip(".") if raw is not None else None
    status = _AUTO_STATUS.get(raw, "unknown")
    if status == "unknown" and _line(rgb, (621, 547, 681, 574), ocr) == "\u5f85\u673a\u4e2d":
        return "idle"
    return status


def _auto_control(rgb, status):
    if status == "on" or _matches(rgb, "native_auto_gear"):
        return "on"
    return "off" if _matches(rgb, "native_auto_toggle") else "unknown"


def _auto_collect(rgb, rows, ocr):
    labels = [row for row in rows if 0.90 <= row["confidence"] <= 1
              and _text(row["text"]) == _AUTO_COLLECT]
    visual = all(_matches(rgb, name) for name in ("collect_title", "collect_close", "collect_options"))
    if not labels and (not visual or _line(rgb, (312, 342, 511, 371), ocr) != _AUTO_COLLECT):
        return None
    off = (visual and _matches(rgb, "collect_off")
           and _line(rgb, (610, 343, 654, 371), ocr) == "\u5173\u95ed")
    # Background combat can continue, but the modal is never a battle control.
    return {"page": "auto_collect", "verified": True, "reason": "auto_collect_popup",
            "collection_mode": "off" if off else "unknown", "auto_status": _auto_status(rgb, ocr),
            "evidence": {"labels": labels, "popup_anchors": visual, "off_verified": off}}


def read_combat(rgb, stage_id, *, ocr=recognize, multiplier=1):
    """Current RGB evidence only. An old stage rank or objective is never victory."""
    observation = {"page": "unknown", "stage_id": stage_id, "verified": False,
                   "reason": "unrecognized", "evidence": {}}
    if not isinstance(rgb, np.ndarray) or rgb.shape != (720, 1280, 3) or rgb.dtype != np.uint8:
        return {**observation, "reason": "invalid_rgb"}
    profile = _profiles().get(stage_id)
    if profile is None:
        return {**observation, "reason": "unknown_stage"}
    # Stop-only labels take precedence over background anchors under a modal.
    # Exclude the bottom UID strip and retain only relevant evidence.
    rows = ocr(rgb, region=(0, 0, 1280, 695), min_confidence=0.90)
    popup = _auto_collect(rgb, rows, ocr)
    if popup is not None:
        return {**observation, **popup}
    stops = [row for row in rows if 0.90 <= row["confidence"] <= 1
             and _text(row["text"]) in _STOP_LABELS]
    if stops and any(_STOP_LABELS[_text(row["text"])] != "defeat" for row in stops):
        stop = next(row for row in stops if _STOP_LABELS[_text(row["text"])] != "defeat")
        return {**observation, "page": _STOP_LABELS[_text(stop["text"])],
                "verified": True, "reason": "stop_label", "evidence": {"labels": stops}}
    if stops and "defeat" not in profile["states"]:
        return {**observation, "page": _STOP_LABELS[_text(stops[0]["text"])],
                "verified": True, "reason": "stop_label", "evidence": {"labels": stops}}
    found = []
    candidates = []
    for page, spec in profile["states"].items():
        if page == "defeat" and not stops:
            continue
        if len(spec["anchors"]) < 2:
            continue
        alternatives = spec.get("anchor_alternatives", {})
        matched_anchors = [next((candidate for candidate in [name, *alternatives.get(name, [])]
                                 if _matches(rgb, candidate)), None) for name in spec["anchors"]]
        diagnostic = {"page": page, "matched_anchors": [name for name in matched_anchors if name],
                      "missing_anchors": [name for name, match in zip(spec["anchors"], matched_anchors) if not match]}
        if len(diagnostic["matched_anchors"]) >= 2:
            candidates.append(diagnostic)
        if not all(matched_anchors):
            continue
        if any(_matches(rgb, name) for name in spec.get("absent_anchors", [])):
            continue
        lines = {name: _line(rgb, line["box"], ocr, line.get("min_confidence", 0.90))
                 for name, line in spec.get("lines", {}).items()}
        diagnostic["lines"] = lines
        observed_multiplier = spec.get("fixed_multiplier", multiplier)
        if spec.get("multiplier_line"):
            raw_multiplier = lines.get(spec["multiplier_line"])
            selected = re.fullmatch(spec["multiplier_pattern"], raw_multiplier or "")
            if selected is None:
                continue
            observed_multiplier = int(selected[1])
        if any(lines[name] != _text(str(line["per_multiplier"] * multiplier)
                                   if "per_multiplier" in line else
                                   line["text"].format(multiplier=observed_multiplier))
               for name, line in spec.get("lines", {}).items()):
            continue
        item = {**observation, "page": page, "verified": True, "reason": "matched",
                "evidence": {"anchors": matched_anchors, "lines": lines}}
        if page == "defeat":
            item["evidence"]["labels"] = stops
        if "resource" in spec:
            resource = spec["resource"]
            raw = _line(rgb, resource["box"], ocr)
            if resource.get("format") == "integer":
                current = parse_integer(raw) if raw is not None else None
                counter = (current, resource.get("total")) if current is not None else None
            else:
                counter = parse_progress(raw) if raw is not None else None
            cost_text = _line(rgb, resource["cost_box"], ocr) if resource.get("cost_box") else None
            if resource.get("cost_pattern"):
                match = re.fullmatch(resource["cost_pattern"], cost_text or "")
                cost = int(match[1]) if match else None
            else:
                cost = parse_integer(cost_text) if cost_text is not None else None
            expected_cost = profile["cost"] * (observed_multiplier if resource.get("multiplied_cost") else 1)
            valid = (counter is not None and counter[0] >= 0
                     and (resource.get("total") is None or counter[1] == resource["total"])
                     and (counter[1] is None or counter[0] <= counter[1] or resource.get("allow_overflow") is True)
                     and cost == expected_cost)
            item["resource"] = {"kind": profile["resource"], "current": counter[0] if counter else None,
                                "total": counter[1] if counter else None, "cost": cost,
                                "verified": valid}
            item["evidence"]["resource_text"] = raw
            item["evidence"]["cost_text"] = cost_text
            if page == "victory":
                item["multiplier"] = observed_multiplier
        elif page == "arena_approach":
            item["marker"] = _marker(rgb, ocr, spec["marker_template"])
        elif page == "battle":
            objective = _line(rgb, spec["objective_box"], ocr)
            waves = None
            if "objective_text" in spec:
                objective_valid = objective == _text(spec["objective_text"])
            else:
                match = re.fullmatch(spec["objective_pattern"], objective or "")
                objective_valid = match is not None
                waves = int(match[1]) if match else None
            damage_text = _line(rgb, spec["damage_box"], ocr) if spec.get("damage_box") else None
            damage = parse_integer(damage_text) if damage_text is not None else None
            if not objective_valid or (spec.get("damage_box") and damage is None):
                continue
            item.update(waves=waves, damage=damage, auto_status=_auto_status(rgb, ocr))
            item["evidence"].update(objective=objective, damage_text=damage_text)
        if page in {"arena_approach", "battle"}:
            item.setdefault("auto_status", _auto_status(rgb, ocr))
            item["auto_control"] = _auto_control(rgb, item["auto_status"])
        if profile.get("limits") and page in {"ready", "setup", "victory"}:
            item["limits"] = {}
            for name, definition in profile["limits"].items():
                limit = {**definition, **spec.get("limits", {}).get(name, {})}
                raw = _line(rgb, limit["box"], ocr) if "box" in limit else None
                count = parse_progress(raw) if raw is not None else None
                valid = count is not None and count[1] == limit["total"] and 0 <= count[0] <= count[1]
                remaining = (count[1] - count[0] if limit.get("semantics") == "used" else count[0]) if valid else None
                item["limits"][name] = {"remaining": remaining, "total": limit["total"],
                                         "cost": limit["cost"], "verified": valid, "text": raw}
        found.append(item)
    if stops and not any(item["page"] == "defeat" for item in found):
        return {**observation, "page": "defeat", "verified": True,
                "reason": "stop_label", "evidence": {"labels": stops}}
    if not found and classify(rgb)["page"] == "world":
        return {**observation, "page": "world", "verified": True, "reason": "world_hud"}
    if len(found) != 1:
        return {**observation, "reason": "conflicting_pages" if found else "unrecognized",
                "evidence": {"candidates": candidates}}
    return found[0]


class _Stop(Exception):
    def __init__(self, reason, *, pending=False):
        self.reason, self.pending = reason, pending


class _Run:
    def __init__(self, device, config, recheck, ocr, sleep, monotonic, hold_joystick):
        self.device, self.config, self.recheck = device, config, recheck
        self.ocr, self.sleep, self.clock = ocr, sleep, monotonic
        self.hold = hold_joystick
        self.preflight_error = None
        try:
            self.stage_id = _resolve_stage(config)
        except _Stop as exc:
            self.stage_id, self.preflight_error = config.stage_id, exc.reason
        self.profile = _profiles().get(self.stage_id)
        fixed = (self.profile or {}).get("states", {}).get("victory", {}).get("fixed_multiplier")
        if fixed is not None and config.multiplier != fixed:
            self.preflight_error = "unsupported_multiplier"
        self.result = {"task": "combat", "stage_id": self.stage_id,
                       "ok": False, "completed": False, "verified": False,
                       "reason": None, "human_takeover": True,
                       "attempts": 0, "victories": 0, "resource_reserved": 0,
                       "resource_spent_verified": 0,
                       "before": None, "after": None, "final_page": "unknown",
                       "evidence": {"states": [], "actions": [], "progress": []}}
        self.last_capture_at = None
        self.phase = "preflight"
        self.expected_pages = []

    def finish(self, reason, *, pending=False, completed=False):
        self.result.update(reason=reason, ok=pending or completed, completed=completed,
                           verified=completed, human_takeover=not (pending or completed))
        if not (pending or completed):
            self.result["debug"] = {"reason": reason, "stage_id": self.stage_id,
                                    "phase": self.phase, "expected_pages": self.expected_pages,
                                    "last_page": self.result["final_page"],
                                    "last_state_index": len(self.result["evidence"]["states"]) - 1,
                                    "last_action": self.result["evidence"]["actions"][-1:][0]
                                    if self.result["evidence"]["actions"] else None}
        return self.result

    def error(self, reason, exc):
        self.result["error_type"] = type(exc).__name__
        raise _Stop(reason) from exc

    def observe(self, *, allow_defeat=False):
        try:
            self.last_capture_at = self.clock()
            rgb = self.device.screenshot()
        except Exception as exc:  # noqa: BLE001 - adapter failures must stop without retry
            self.error("screenshot_error", exc)
        try:
            state = read_combat(rgb, self.stage_id, ocr=self.ocr, multiplier=self.config.multiplier)
        except Exception as exc:  # noqa: BLE001 - OCR failures must not authorize input
            self.error("detection_error", exc)
        self.result["evidence"]["states"].append(state)
        self.result["final_page"] = state["page"]
        if state["page"] in _STOPS and not (allow_defeat and state["page"] == "defeat"):
            raise _Stop(state["page"])
        if state["reason"] in ("invalid_rgb", "conflicting_pages", "unknown_stage"):
            raise _Stop(state["reason"])
        return state

    def fresh(self):
        if self.last_capture_at is None or self.clock() - self.last_capture_at > self.config.max_frame_age:
            raise _Stop("stale_observation")

    def wait(self, allowed, *, timeout=None, transient=()):
        self.phase = "wait"
        self.expected_pages = sorted(allowed)
        timeout = self.config.transition_timeout if timeout is None else timeout
        deadline = self.clock() + timeout
        previous = None
        # The poll bound also terminates tests/adapters with a frozen clock.
        for poll in range(math.ceil(timeout / self.config.poll_interval) + 1):
            if self.clock() >= deadline:
                break
            state = self.observe(allow_defeat="defeat" in {*allowed, *transient})
            if self.clock() >= deadline:
                break
            page = state["page"]
            if page in allowed and state.get("verified") is True:
                marker = state.get("marker") or {}
                signature = (page, state.get("stage_id"), state.get("resource"), state.get("limits"),
                             marker.get("centered"), marker.get("distance_m"), state.get("auto_control"))
                if signature == previous:
                    return state
                previous = signature
            else:
                # Brief skill effects obscure the HUD without leaving battle.
                if page not in {"unknown", "loading"} or not previous or previous[0] != "battle":
                    previous = None
                if page not in {"unknown", "loading", *transient}:
                    raise _Stop("unexpected_page")
            self.sleep(min(self.config.poll_interval, max(0, deadline - self.clock())))
        raise _Stop("unconfirmed_page")

    def tap(self, state, command):
        self.phase = command
        self.fresh()
        if state.get("verified") is not True or state["stage_id"] != self.stage_id:
            raise _Stop("unverified_control")
        spec = self.profile["states"].get(state["page"], {})
        xy = spec.get("controls", {}).get(command)
        if not xy:
            raise _Stop("uncalibrated_control")
        action = {"name": command, "xy": list(xy), "outcome": "unconfirmed",
                  "source_state_index": len(self.result["evidence"]["states"]) - 1}
        self.result["evidence"]["actions"].append(action)
        try:
            self.device.tap(*xy)
        except Exception as exc:  # noqa: BLE001 - preserve ambiguous input failures
            self.error(command + "_error", exc)
        # A successful input transport is not proof of a game-side transition.
        return action

    def progress(self):
        try:
            row = self.recheck(self.device)
            # Reject non-JSON evidence and don't keep mutable caller-owned data.
            row = json.loads(json.dumps(row, allow_nan=False))
        except Exception as exc:  # noqa: BLE001 - callback failures invalidate progress
            self.error("progress_recheck_error", exc)
        if (not isinstance(row, dict) or row.get("verified") is not True
                or row.get("key") != self.config.progress_key
                or not isinstance(row.get("period"), str) or not row["period"].strip()
                or type(row.get("current")) is not int or type(row.get("total")) is not int
                or not 0 <= row["current"] <= row["total"] or row["total"] <= 0
                or not isinstance(row.get("evidence"), dict) or not row["evidence"]):
            raise _Stop("progress_unverified")
        self.result["evidence"]["progress"].append(row)
        old = self.result["after"]
        self.result["after"] = row
        if old is not None:
            if row["period"] != old["period"]:
                raise _Stop("progress_period_changed")
            if row["total"] != old["total"] or row["current"] < old["current"]:
                raise _Stop("progress_inconsistent")
        else:
            self.result["before"] = row
        return row

    def stop(self, exc):
        if exc.reason != "defeat":
            return self.finish(exc.reason, pending=exc.pending)
        try:
            state = self.wait({"defeat"})
            if state["reason"] != "matched":
                return self.finish("defeat")
            action = self.tap(state, "exit_failed")
            self.wait({"world"}, transient={"defeat"})
            action["outcome"] = "exit_verified"
        except _Stop as cleanup:
            self.result["exit_reason"] = cleanup.reason
        return self.finish("defeat")

    def budget(self, state, *, limit_source=None):
        self.check_limits(state if limit_source is None else limit_source)
        resource = state.get("resource", {})
        if (resource.get("verified") is not True or resource.get("kind") != self.profile["resource"]
                or type(resource.get("current")) is not int
                or resource.get("cost") != self.profile["cost"]):
            raise _Stop("resource_unverified")
        cost = self.profile["cost"] * self.config.multiplier
        if self.result["resource_reserved"] + cost > self.config.resource_cap:
            raise _Stop("resource_cap", pending=True)
        if resource["current"] - cost < self.config.reserve:
            raise _Stop("resource_exhausted", pending=True)
        return resource["current"]

    def check_limits(self, state):
        for name, spec in self.profile.get("limits", {}).items():
            observed = state.get("limits", {}).get(name, {})
            if observed.get("verified") is not True or type(observed.get("remaining")) is not int:
                raise _Stop("limit_unverified:" + name)
            if observed["remaining"] < spec["cost"]:
                raise _Stop("limit_exhausted:" + name, pending=True)

    def approach(self, state, deadline):
        spec = self.profile.get("approach", {})
        if spec.get("verified") is not True or not callable(self.hold):
            raise _Stop("approach_hold_required", pending=True)
        # Only the observed 13..15m fixed front spawn is calibrated. One hold,
        # then fresh objective evidence; never repeat into an unknown position.
        marker = state.get("marker")
        if (not marker or marker.get("centered") is not True
                or type(marker.get("distance_m")) is not int
                or not spec["distance_min"] <= marker["distance_m"] <= spec["distance_max"]):
            raise _Stop("approach_marker_unconfirmed")
        if self.clock() + spec["duration_ms"] / 1000 >= deadline:
            raise _Stop("fight_timeout")
        self.fresh()
        action = {"name": "approach_hold", "dx": spec["dx"], "dy": spec["dy"],
                  "duration_ms": spec["duration_ms"], "outcome": "unconfirmed",
                  "source_state_index": len(self.result["evidence"]["states"]) - 1}
        self.result["evidence"]["actions"].append(action)
        try:
            self.hold(self.device, dx=spec["dx"], dy=spec["dy"], seconds=spec["duration_ms"] / 1000)
        except Exception as exc:  # noqa: BLE001 - never retry uncertain held inputs
            self.error("approach_hold_error", exc)
        remaining = min(self.config.transition_timeout, deadline - self.clock())
        if remaining <= 0:
            raise _Stop("fight_timeout")
        state = self.wait({"battle"}, timeout=remaining, transient={"arena_approach"})
        action["outcome"] = "battle_objective_verified"
        return state

    def enter(self, state, deadline):
        self.result["evidence"].pop("automatic_mode", None)
        self.result["evidence"].pop("entry_limit_scope", None)
        before_resource = self.budget(state)
        limit_source = None
        if state["page"] == "ready":
            ready = copy.deepcopy(state)
            ready_index = len(self.result["evidence"]["states"]) - 1
            entered_at = self.clock()
            action = self.tap(state, "solo")
            solo_index = len(self.result["evidence"]["actions"]) - 1
            state = self.wait({"setup"}, transient={"ready"})
            action["outcome"] = "setup_verified"
            if self.profile.get("setup_limits_from_ready") is True and self.profile.get("limits"):
                if (self.clock() - entered_at > self.config.transition_timeout
                        or state.get("stage_id") != ready.get("stage_id")
                        or state.get("verified") is not True):
                    raise _Stop("entry_limit_scope_unverified")
                # This scope exists only for this direct solo transition. Never
                # synthesize a setup counter or reuse it at the reward chest.
                limit_source = ready
                for name in self.profile["limits"]:
                    fresh = state.get("limits", {}).get(name, {})
                    if fresh.get("verified") is True and fresh != ready["limits"][name]:
                        raise _Stop("entry_limit_changed:" + name)
                self.result["evidence"]["entry_limit_scope"] = {
                    "ready_index": ready_index, "setup_index": len(self.result["evidence"]["states"]) - 1,
                    "solo_action_index": solo_index,
                }
            setup_resource = self.budget(state, limit_source=limit_source)
            if setup_resource != before_resource and not (
                    self.profile.get("regeneration") and setup_resource >= before_resource):
                raise _Stop("resource_changed_before_start")
            before_resource = setup_resource
        self.budget(state, limit_source=limit_source)
        self.entry_limits = copy.deepcopy((limit_source or state).get("limits", {}))
        if self.clock() >= deadline:
            raise _Stop("fight_timeout")
        self.result["attempts"] += 1
        self.result["resource_reserved"] += self.profile["cost"] * self.config.multiplier
        start = self.tap(state, "start")
        remaining = min(self.config.transition_timeout, deadline - self.clock())
        if remaining <= 0:
            raise _Stop("fight_timeout")
        state = self.wait({"arena_approach", "battle"}, timeout=remaining, transient={"setup"})
        start["outcome"] = "arena_verified"
        if self.profile.get("entry_mode", "native_auto") == "native_auto":
            state = self.enable_auto(state, deadline)
        elif state["page"] == "arena_approach":
            state = self.approach(state, deadline)
        return state, before_resource

    def enable_auto(self, state, deadline):
        """One observed OFF->ON toggle; native auto owns the beacon approach."""
        deadline = min(deadline, self.clock() + self.config.transition_timeout)
        toggled, previous = False, state.get("auto_control")
        toggle_action = None
        for _ in range(math.ceil(self.config.transition_timeout / self.config.poll_interval) + 1):
            if self.clock() >= deadline:
                raise _Stop("native_auto_unconfirmed")
            if state["page"] in {"arena_approach", "battle"}:
                # The entry wait supplies two OFF frames for the first input.
                if state.get("auto_control") == previous == "off" and not toggled:
                    toggle_action = self.tap(state, "enable_auto")
                    toggled = True
                if state["page"] == "battle" and state.get("auto_status") == "on":
                    if previous == "battle_on":
                        observations = self.result["evidence"]["states"]
                        adjacent = (len(observations) > 1 and observations[-2].get("page") == "battle"
                                    and observations[-2].get("auto_status") == "on")
                        self.result["evidence"]["automatic_mode"] = {
                            "source_state_index": len(observations) - 1,
                            "status": "on", "confirmed_frames": 2,
                            "consecutive_frames": 2 if adjacent else 1,
                        }
                        if toggle_action is not None:
                            toggle_action["outcome"] = "native_auto_verified"
                        return state
                    previous = "battle_on"
                else:
                    previous = state.get("auto_control")
            elif state["page"] not in {"unknown", "loading", "cutscene"}:
                raise _Stop("unexpected_auto_entry_page")
            else:
                if previous != "battle_on":
                    previous = None
            self.sleep(self.config.poll_interval)
            state = self.observe()
        raise _Stop("native_auto_unconfirmed")

    def fight(self, state, deadline):
        self.phase = "native_auto_monitor"
        self.expected_pages = ["battle", "cutscene", "victory"]
        auto_seen, previous = "automatic_mode" in self.result["evidence"], None
        previous_auto = state.get("auto_status")
        damage, waves = state["damage"], state["waves"]
        last_progress = self.clock()
        unknown_since = None
        cutscene_since = None
        for _ in range(math.ceil(self.config.fight_timeout / self.config.poll_interval) + 1):
            if self.clock() >= deadline:
                break
            state = self.observe()
            now = self.clock()
            if now >= deadline:
                break
            page = state["page"]
            if page != "cutscene" and cutscene_since is not None:
                last_progress += now - cutscene_since
                cutscene_since = None
            if page == "cutscene" and state.get("verified") is True:
                cutscene_since = now if cutscene_since is None else cutscene_since
                if now - cutscene_since >= self.config.cutscene_timeout:
                    raise _Stop("cutscene_timeout")
                previous = previous_auto = unknown_since = None
            elif page in ("unknown", "loading"):
                unknown_since = now if unknown_since is None else unknown_since
                if now - unknown_since >= self.config.transition_timeout:
                    raise _Stop("battle_state_unconfirmed")
                previous = previous_auto = None
            elif page not in ("battle", "victory"):
                raise _Stop("unexpected_page")
            elif state.get("verified") is not True:
                raise _Stop("battle_state_unconfirmed")
            else:
                unknown_since = None
                signature = (page, state.get("resource") if page == "victory" else None)
                stable = previous == signature
                previous = signature
                if page == "battle":
                    next_waves = state["waves"]
                    if (waves is None) != (next_waves is None):
                        raise _Stop("battle_objective_changed")
                    wave_progress = waves is not None and next_waves > waves
                    next_damage = state["damage"]
                    if waves is not None and next_waves < waves:
                        raise _Stop("battle_progress_regressed")
                    if damage is not None and next_damage is not None and next_damage < damage:
                        # Particle effects can add digits to this live counter.
                        # Damage is a liveness hint, never a victory/claim guard.
                        self.result["evidence"].setdefault("noisy_damage", []).append({
                            "previous": damage, "current": next_damage,
                            "source_state_index": len(self.result["evidence"]["states"]) - 1})
                        damage = next_damage
                    if state.get("auto_status") == previous_auto == "on" and not auto_seen:
                        auto_seen = True
                        self.result["evidence"]["automatic_mode"] = {
                            "source_state_index": len(self.result["evidence"]["states"]) - 1,
                            "status": "on", "consecutive_frames": 2,
                        }
                    previous_auto = state.get("auto_status")
                    if (damage is not None and next_damage is not None and next_damage > damage) or wave_progress:
                        last_progress = now
                        self.result["evidence"].setdefault("battle_progress", []).append({
                            "from_damage": damage, "to_damage": state["damage"],
                            "from_waves": waves, "to_waves": state["waves"],
                            "source_state_index": len(self.result["evidence"]["states"]) - 1,
                        })
                        damage, waves = state["damage"], state["waves"]
                elif stable and page == "victory":
                    if not auto_seen:
                        raise _Stop("victory_without_native_auto")
                    self.result["victories"] += 1
                    return state
            if cutscene_since is None:
                active = page == "battle" and state.get("auto_status") == "on" and auto_seen
                limit = self.config.state_timeout if active else self.config.stall_timeout
                if self.clock() - last_progress >= limit:
                    raise _Stop("battle_state_timeout" if active else "native_auto_stalled")
            self.sleep(min(self.config.poll_interval, max(0, deadline - self.clock())))
        raise _Stop("fight_timeout")

    def settle(self, victory, before_resource):
        flow = self.profile.get("settlement_flow")
        if flow is None:
            action = self.tap(victory, "finish")
            self.wait({"ready", "setup", "world"}, transient={"victory"})
            action["outcome"] = "exit_verified"
            return before_resource
        cost = self.profile["cost"] * self.config.multiplier
        if self.profile.get("charge_at", "reward") == "reward":
            self.check_limits(victory)
            for name in self.profile.get("limits", {}):
                if victory["limits"][name]["remaining"] != self.entry_limits[name]["remaining"]:
                    raise _Stop("reward_limit_changed:" + name)
            if victory.get("multiplier", 1) != self.config.multiplier:
                selector = self.profile.get("multiplier_selection")
                if selector is None:
                    raise _Stop("multiplier_selection_not_observed")
                opened = self.tap(victory, selector["open"])
                menu = self.wait({selector["page"]}, transient={"victory"})
                opened["outcome"] = "multiplier_menu_verified"
                selected = self.tap(menu, selector["choices"][str(self.config.multiplier)])
                victory = self.wait({"victory"}, transient={selector["page"]})
                selected["outcome"] = "selection_returned"
            resource = victory.get("resource", {})
            if (resource.get("verified") is not True or resource.get("kind") != self.profile["resource"]
                    or resource.get("cost") != cost
                    or (resource.get("current") != before_resource and not (
                        self.profile.get("regeneration") and type(resource.get("current")) is int
                        and resource["current"] >= before_resource))
                    or victory.get("multiplier", 1) != self.config.multiplier
                    or before_resource - cost < self.config.reserve
                    or self.result["resource_reserved"] > self.config.resource_cap):
                raise _Stop("reward_resource_unverified")
            before_resource = resource["current"]
        self.claimed_at = self.clock()
        action = self.tap(victory, flow["claim"])
        state = self.wait(set(flow["after_claim"]), transient=set(flow.get("claim_transient", [])))
        action["outcome"] = "claim_ui_advanced"
        for step in flow.get("advances", []):
            if state["page"] != step["page"]:
                continue
            advance = self.tap(state, step["command"])
            state = self.wait(set(step["destinations"]), transient={step["page"]})
            advance["outcome"] = "destination_verified"
        if state["page"] != flow["receipt"]:
            raise _Stop("reward_receipt_unverified")
        action["outcome"] = "reward_receipt_verified"
        exit_action = self.tap(state, flow["exit"])
        self.wait(set(flow["destinations"]), transient={flow["receipt"]})
        exit_action["outcome"] = "exit_verified"
        return before_resource

    def run(self):
        if self.preflight_error:
            return self.finish(self.preflight_error)
        capabilities = combat_capabilities(self.stage_id)
        self.result["capabilities"] = capabilities
        if not capabilities["supported"]:
            return self.finish(capabilities["reason"], pending=True)
        if self.config.progress_key is not None and not callable(self.recheck):
            return self.finish("progress_recheck_required")
        if self.profile.get("approach") and not callable(self.hold):
            return self.finish("approach_hold_required", pending=True)
        try:
            # Starting on a result/battle screen is not authority to adopt a fight.
            state = self.ready()
            row = self.progress() if self.config.progress_key is not None else None
            if row is not None:
                state = self.ready()
            if row is not None and row["current"] == row["total"]:
                return self.finish("progress_already_complete", completed=True)
            for _ in range(self.config.max_fights):
                deadline = self.clock() + self.config.fight_timeout
                state, before_resource = self.enter(state, deadline)
                victory = self.fight(state, deadline)
                before_resource = self.settle(victory, before_resource)
                old = row
                row = self.progress() if self.config.progress_key is not None else None
                state = self.ready()
                self.verify_spend(state, before_resource)
                if row is not None and row["current"] == old["current"]:
                    raise _Stop("progress_unchanged")
                if row is not None and row["current"] == row["total"]:
                    return self.finish("victory_and_progress_verified", completed=True)
            return self.finish("runs_verified", completed=True) if row is None else self.finish("fight_limit", pending=True)
        except _Stop as exc:
            return self.stop(exc)

    def verify_spend(self, state, before_resource):
        resource = state.get("resource", {})
        cost = self.profile["cost"] * self.config.multiplier
        expected = before_resource - cost
        regeneration = self.profile.get("regeneration")
        allowance = 0
        if regeneration:
            elapsed = max(0, self.clock() - getattr(self, "claimed_at", self.clock()))
            allowance = min(regeneration["max_allowance"],
                            math.ceil(elapsed / regeneration["min_seconds_per_unit"]))
        current = resource.get("current")
        if (resource.get("verified") is not True or resource.get("kind") != self.profile["resource"]
                or type(current) is not int or not expected <= current <= expected + allowance):
            raise _Stop("resource_spend_unverified")
        for name, definition in self.profile.get("limits", {}).items():
            limit = state.get("limits", {}).get(name, {})
            expected_limit = self.entry_limits[name]["remaining"] - definition["cost"]
            if limit.get("verified") is not True or limit.get("remaining") != expected_limit:
                raise _Stop("limit_spend_unverified:" + name)
        self.result["evidence"].setdefault("resource_receipts", []).append({
            "before_claim": before_resource, "after": current, "cost": cost,
            "regenerated": current - expected, "allowance": allowance,
            "limits": copy.deepcopy(state.get("limits", {})),
        })
        self.result["resource_spent_verified"] += cost

    def ready(self):
        if self.config.navigate:
            report = navigate_from_world(self.device, self.config, ocr=self.ocr,
                                         sleep=self.sleep, monotonic=self.clock)
            self.result["evidence"].setdefault("navigation", []).append(report)
            if report.get("ok") is not True or report.get("verified") is not True:
                raise _Stop("navigation_" + report["reason"])
        return self.wait({"ready", "setup"})


def run_combat(device, config, *, recheck_progress=None, hold_joystick=_native_hold, ocr=recognize,
               sleep=time.sleep, monotonic=time.monotonic):
    """Repeat only the configured captured stage; return a JSON-safe report.

    recheck_progress(device) must freshly read the configured weekly row and
    restore ready/setup. It returns key, period, current, total, verified=True,
    evidence={...}. Called before entry and after each verified victory/exit.
    It must not start combat, claim rewards or return a cached ledger row.
    Completion is progress completion, not an attempted input or a fight limit.
    """
    if not isinstance(config, CombatConfig):
        raise TypeError("config must be CombatConfig")
    return _Run(device, config, recheck_progress, ocr, sleep, monotonic, hold_joystick).run()


def _validate_resume(run, report):
    """An unclaimed reserved attempt, not an arbitrary battle/result adoption."""
    config, profile = run.config, run.profile
    if run.preflight_error:
        raise _Stop(run.preflight_error)
    if config.max_fights != 1 or config.progress_key is not None:
        raise _Stop("resume_single_attempt_required")
    if not combat_capabilities(run.stage_id)["supported"]:
        raise _Stop("resume_stage_unsupported")
    if profile.get("charge_at", "reward") != "reward" or not profile.get("settlement_flow"):
        raise _Stop("resume_reward_flow_required")
    cost = profile["cost"] * config.multiplier
    if (report.get("task") != "combat" or report.get("stage_id") != run.stage_id
            or ("serial" in report and report["serial"] != str(getattr(run.device, "serial", "")))):
        raise _Stop("resume_identity_mismatch")
    if (report.get("uncertain") is not None or report.get("completed") is not False
            or report.get("verified") is not False or report.get("ok") is not False
            or report.get("reason") not in {
                "native_auto_stalled", "battle_state_timeout", "fight_timeout", "unconfirmed_page",
                "stale_observation", "screenshot_error", "detection_error", "battle_state_unconfirmed"}
            or report.get("final_page") not in {"unknown", "battle", "cutscene", "victory"}):
        raise _Stop("resume_ineligible_receipt")
    if (any(type(report.get(key)) is not int for key in (
            "attempts", "victories", "resource_reserved", "resource_spent_verified"))
            or report["attempts"] != 1 or report["victories"] not in (0, 1)
            or report["resource_reserved"] != cost or report["resource_spent_verified"] != 0
            or config.resource_cap < cost):
        raise _Stop("resume_reservation_mismatch")
    evidence = report.get("evidence")
    if not isinstance(evidence, dict):
        raise _Stop("resume_evidence_missing")
    states, actions = evidence.get("states"), evidence.get("actions")
    if (not isinstance(states, list) or not isinstance(actions, list) or not actions
            or any(not isinstance(s, dict) or s.get("stage_id") != run.stage_id for s in states)
            or evidence.get("resource_receipts")):
        raise _Stop("resume_evidence_invalid")
    if any(s.get("page") in {*_STOPS, "settlement", "mvp", "score", "result"} for s in states):
        raise _Stop("resume_terminal_history")
    allowed = {"solo": ("ready", "setup_verified"), "start": ("setup", "arena_verified"),
               "enable_auto": (None, "native_auto_verified"),
               "approach_hold": ("arena_approach", "battle_objective_verified")}
    for action in actions:
        if not isinstance(action, dict) or action.get("name") not in allowed:
            raise _Stop("resume_prior_input_unsafe")
        page, outcome = allowed[action["name"]]
        index = action.get("source_state_index")
        if (type(index) is not int or not 0 <= index < len(states)
                or action.get("outcome") != outcome or states[index].get("verified") is not True
                or (page is not None and states[index].get("page") != page)):
            raise _Stop("resume_prior_input_unconfirmed")
        if action["name"] != "approach_hold":
            source = profile["states"].get(states[index].get("page"), {})
            if action.get("xy") != source.get("controls", {}).get(action["name"]):
                raise _Stop("resume_control_mismatch")
    starts = [a for a in actions if a["name"] == "start"]
    if len(starts) != 1:
        raise _Stop("resume_start_required")
    start_index = starts[0]["source_state_index"]
    setup = states[start_index]
    resource = setup.get("resource", {})
    if (resource.get("verified") is not True or resource.get("kind") != profile["resource"]
            or type(resource.get("cost")) is not int or resource["cost"] != profile["cost"]
            or type(resource.get("current")) is not int or resource["current"] < cost):
        raise _Stop("resume_resource_mismatch")
    auto = evidence.get("automatic_mode")
    if not isinstance(auto, dict) or auto.get("status") != "on":
        raise _Stop("resume_auto_evidence_missing")
    index = auto.get("source_state_index")
    frames = auto.get("confirmed_frames", auto.get("consecutive_frames"))
    if (type(index) is not int or not start_index < index < len(states)
            or type(frames) is not int or frames < 2):
        raise _Stop("resume_auto_evidence_invalid")
    on = [i for i in range(start_index + 1, index + 1) if states[i].get("page") == "battle"
          and states[i].get("verified") is True and states[i].get("auto_status") == "on"]
    if len(on) < 2 or on[-1] != index:
        raise _Stop("resume_auto_evidence_invalid")
    if any(s.get("page") in {"ready", "setup", "world"} for s in states[start_index + 1:]):
        raise _Stop("resume_attempt_already_left")
    limit_source = setup
    scope = evidence.get("entry_limit_scope")
    if scope is not None:
        if (profile.get("setup_limits_from_ready") is not True or not isinstance(scope, dict)
                or set(scope) != {"ready_index", "setup_index", "solo_action_index"}
                or any(type(value) is not int for value in scope.values())):
            raise _Stop("resume_limit_scope_invalid")
        ready_index, setup_index, solo_index = (scope[name] for name in
                                               ("ready_index", "setup_index", "solo_action_index"))
        if (not 0 <= ready_index < setup_index == start_index < len(states)
                or not 0 <= solo_index < len(actions)):
            raise _Stop("resume_limit_scope_invalid")
        solo = actions[solo_index]
        limit_source = states[ready_index]
        if (solo.get("name") != "solo" or solo.get("source_state_index") != ready_index
                or limit_source.get("page") != "ready" or limit_source.get("verified") is not True
                or solo_index + 1 >= len(actions) or actions[solo_index + 1] != starts[0]
                or any(s.get("page") not in {"ready", "setup", "unknown", "loading"}
                       for s in states[ready_index + 1:setup_index + 1])):
            raise _Stop("resume_limit_scope_invalid")
    run.entry_limits = copy.deepcopy(limit_source.get("limits", {}))
    for name in profile.get("limits", {}):
        limit = run.entry_limits.get(name, {})
        if limit.get("verified") is not True or type(limit.get("remaining")) is not int:
            raise _Stop("resume_limit_evidence_missing")


def resume_combat(device, config, previous_report, *, ocr=recognize,
                  sleep=time.sleep, monotonic=time.monotonic):
    """Finish ONE reserved, unclaimed attempt; never navigate, start or toggle.

    The caller MUST validate same serial/reset period, unchanged stage plan and
    exclusive ownership from its durable actor state before calling. Legacy
    reports have no timestamp/serial; they cannot establish those facts here.
    Pass the last per-attempt report, not aggregated queue counters. The returned
    counters and evidence replace that report, never add another reservation.
    config must request one run and no progress_key; navigate is ignored.

    Fresh victory requires two matching frames. Fresh battle requires two ON
    observations and is monitored for at most config.fight_timeout from resume;
    callers may reduce that budget using their validated elapsed attempt age.
    Claim uses the fresh chest balance, not the historical start balance. Any
    attempted claim in history, including lost acknowledgements, refuses resume.
    """
    if not isinstance(config, CombatConfig):
        raise TypeError("config must be CombatConfig")
    run = _Run(device, config, None, ocr, sleep, monotonic, None)
    try:
        report = json.loads(json.dumps(previous_report, allow_nan=False))
    except (TypeError, ValueError, OverflowError):
        return run.finish("resume_invalid_report")
    if not isinstance(report, dict):
        return run.finish("resume_invalid_report")
    # Keep counters/evidence even on refusal: a resume never refunds an attempt.
    run.result.update(report)
    try:
        _validate_resume(run, report)
    except _Stop as exc:
        run.result["resume_rejection"] = exc.reason
        run.result.update(ok=False, completed=False, verified=False, reason=exc.reason, human_takeover=True)
        return run.result
    run.result.pop("debug", None)
    run.result["resumed"] = True
    boundary = len(run.result["evidence"]["states"])
    deadline = monotonic() + config.fight_timeout
    try:
        state = run.wait({"victory", "battle"})
        run.fresh()
        fresh_states = run.result["evidence"]["states"][boundary:]
        if state["page"] == "battle":
            on = [s for s in fresh_states if s["page"] == "battle"]
            if len(on) < 2 or any(s.get("auto_status") != "on" for s in on[-2:]):
                raise _Stop("resume_native_auto_not_on")
            if report["victories"]:
                raise _Stop("resume_victory_then_battle")
            state = run.fight(state, deadline)
        else:
            run.result["victories"] = 1
        resource = state.get("resource", {})
        if (resource.get("verified") is not True or resource.get("kind") != run.profile["resource"]
                or type(resource.get("current")) is not int
                or resource.get("cost") != run.profile["cost"] * config.multiplier
                or state.get("multiplier", 1) != config.multiplier):
            raise _Stop("resume_reward_resource_unverified")
        # No multiplier selector, entry helper, activity callback or navigation.
        before = run.settle(state, resource["current"])
        returned = run.wait({"ready", "setup"})
        run.verify_spend(returned, before)
        return run.finish("resumed_attempt_verified", completed=True)
    except _Stop as exc:
        # Defeat/revive/unknown on resume sends no recovery/exit input.
        return run.finish(exc.reason, pending=exc.pending)


def _validate_spend_reconciliation(run, report):
    if run.preflight_error:
        raise _Stop(run.preflight_error)
    flow = run.profile.get("settlement_flow")
    limit_failures = {"limit_spend_unverified:" + name for name in run.profile.get("limits", {})}
    if (not flow or report.get("task") != "combat" or report.get("stage_id") != run.stage_id
            or report.get("uncertain") is not None or report.get("completed") is not False
            or report.get("verified") is not False or report.get("ok") is not False
            or report.get("reason") not in {"unconfirmed_page", "stale_observation", "screenshot_error",
                                             "detection_error", "resource_spend_unverified", "exit_result_error",
                                             *limit_failures}
            or type(report.get("victories")) is not int or report["victories"] != 1):
        raise _Stop("reconcile_ineligible_receipt")
    evidence = report.get("evidence")
    if not isinstance(evidence, dict):
        raise _Stop("reconcile_evidence_missing")
    states, actions = evidence.get("states"), evidence.get("actions")
    if (not isinstance(states, list) or not isinstance(actions, list)
            or any(not isinstance(s, dict) or s.get("stage_id") != run.stage_id for s in states)
            or any(not isinstance(a, dict) for a in actions)
            or any(s.get("page") in _STOPS for s in states)):
        raise _Stop("reconcile_evidence_invalid")
    claims = [(i, a) for i, a in enumerate(actions) if a.get("name") == flow["claim"]]
    exits = [(i, a) for i, a in enumerate(actions) if a.get("name") == flow["exit"]]
    if len(claims) != 1 or len(exits) != 1:
        raise _Stop("reconcile_claim_and_exit_required")
    claim_pos, claim = claims[0]
    exit_pos, exit_action = exits[0]
    claim_index, exit_index = claim.get("source_state_index"), exit_action.get("source_state_index")
    if (claim_pos >= exit_pos or exit_pos != len(actions) - 1
            or claim.get("outcome") != "reward_receipt_verified"
            or exit_action.get("outcome") not in {"unconfirmed", "sent", "exit_verified"}
            or type(claim_index) is not int or type(exit_index) is not int
            or not 1 <= claim_index < exit_index < len(states)):
        raise _Stop("reconcile_claim_or_exit_unverified")
    chest = states[claim_index]
    before_chest = states[claim_index - 1]
    cost = run.profile["cost"] * run.config.multiplier
    resource = chest.get("resource")
    if (chest.get("page") != "victory" or chest.get("verified") is not True
            or before_chest.get("page") != "victory" or before_chest.get("verified") is not True
            or not isinstance(resource, dict) or before_chest.get("resource") != resource
            or resource.get("verified") is not True or resource.get("kind") != run.profile["resource"]
            or type(resource.get("current")) is not int or resource["current"] < cost
            or type(resource.get("cost")) is not int or resource["cost"] != cost
            or chest.get("multiplier", 1) != run.config.multiplier
            or before_chest.get("multiplier", 1) != run.config.multiplier
            or claim.get("xy") != run.profile["states"]["victory"]["controls"].get(flow["claim"])):
        raise _Stop("reconcile_claim_resource_invalid")
    receipt = states[exit_index]
    if (receipt.get("page") != flow["receipt"] or receipt.get("verified") is not True
            or states[exit_index - 1].get("page") != flow["receipt"]
            or states[exit_index - 1].get("verified") is not True
            or exit_action.get("xy") != run.profile["states"][flow["receipt"]]["controls"].get(flow["exit"])):
        raise _Stop("reconcile_result_unverified")
    advances = {step["command"]: step["page"] for step in flow.get("advances", [])}
    for action in actions[claim_pos + 1:exit_pos]:
        index = action.get("source_state_index")
        page = advances.get(action.get("name"))
        if (page is None or type(index) is not int or not claim_index < index < exit_index
                or states[index].get("page") != page or states[index].get("verified") is not True
                or action.get("xy") != run.profile["states"][page]["controls"].get(action["name"])
                or action.get("outcome") not in {"destination_verified", "score_verified", "reward_receipt_verified"}):
            raise _Stop("reconcile_intervening_input_unsafe")
    if any(s.get("page") not in {"unknown", "loading", "world", "ready", "setup", flow["receipt"]}
           for s in states[exit_index + 1:]):
        raise _Stop("reconcile_attempt_changed")
    # Reuse the strict start/reservation/auto checks on the historical pre-claim
    # prefix only. The original claimed report remains ineligible for resume.
    prefix = copy.deepcopy(report)
    prefix.update(reason="unconfirmed_page", final_page="victory")
    prefix["evidence"]["states"] = states[:claim_index + 1]
    prefix["evidence"]["actions"] = actions[:claim_pos]
    _validate_resume(run, prefix)
    return resource["current"], exit_pos


def reconcile_combat_spend(device, config, previous_report, *, ocr=recognize,
                           sleep=time.sleep, monotonic=time.monotonic):
    """READ ONLY: reconcile one claimed attempt after its result-exit input.

    Caller validates same serial/period/plan, exclusive device ownership and no
    intervening spend, then restores the selected catalog. No navigation, claim,
    exit, toggle or start is sent here, regardless of config.navigate. Legacy
    reports have no clock: accept only [preclaim-cost, preclaim-cost+max_allowance]
    using the profile's regeneration bound (zero for non-regenerating tickets).
    Replace the old per-attempt receipt. The sole historical action update is
    exit_result.outcome=exit_verified, backed by fresh post-exit observations.
    """
    if not isinstance(config, CombatConfig):
        raise TypeError("config must be CombatConfig")
    run = _Run(device, config, None, ocr, sleep, monotonic, None)
    try:
        report = json.loads(json.dumps(previous_report, allow_nan=False))
    except (TypeError, ValueError, OverflowError):
        return run.finish("reconcile_invalid_report")
    if not isinstance(report, dict):
        return run.finish("reconcile_invalid_report")
    run.result.update(report)
    try:
        before, exit_pos = _validate_spend_reconciliation(run, report)
    except _Stop as exc:
        run.result["reconcile_rejection"] = exc.reason
        run.result.update(ok=False, completed=False, verified=False, reason=exc.reason, human_takeover=True)
        return run.result
    run.result.pop("debug", None)
    first_fresh = len(run.result["evidence"]["states"])
    try:
        state = run.wait({"ready", "setup"})
        run.fresh()
        if state.get("stage_id") != run.stage_id:
            raise _Stop("reconcile_fresh_stage_mismatch")
        resource = state.get("resource", {})
        cost = run.profile["cost"] * config.multiplier
        allowance = run.profile.get("regeneration", {}).get("max_allowance", 0)
        current = resource.get("current")
        if (resource.get("verified") is not True or resource.get("kind") != run.profile["resource"]
                or type(current) is not int or resource.get("cost") != run.profile["cost"]
                or not before - cost <= current <= before - cost + allowance):
            raise _Stop("reconcile_resource_out_of_bounds")
        for name, spec in run.profile.get("limits", {}).items():
            limit = state.get("limits", {}).get(name, {})
            if (limit.get("verified") is not True
                    or limit.get("remaining") != run.entry_limits[name]["remaining"] - spec["cost"]):
                raise _Stop("limit_spend_unverified:" + name)
        exit_action = run.result["evidence"]["actions"][exit_pos]
        run.result["evidence"]["spend_reconciliation"] = {
            "read_only": True, "exit_action_index": exit_pos, "previous_exit_outcome": exit_action["outcome"],
            "first_fresh_state_index": first_fresh, "verified_state_index": len(run.result["evidence"]["states"]) - 1,
        }
        exit_action["outcome"] = "exit_verified"
        run.result["evidence"].setdefault("resource_receipts", []).append({
            "before_claim": before, "after": current, "cost": cost,
            "regenerated": current - (before - cost), "allowance": allowance,
        })
        run.result["resource_spent_verified"] = cost
        return run.finish("reconciled_spend_verified", completed=True)
    except _Stop as exc:
        return run.finish(exc.reason)


def prepare_combat(device, config, *, hold_joystick=_native_hold, ocr=recognize,
                   sleep=time.sleep, monotonic=time.monotonic):
    """Explicit observed entry/approach only, returning a pending handoff.

    This is not a completed fight and cannot be resumed as one by run_combat.
    Missing hold receipts stop at the observed arena with no movement. The
    injected hold must release in finally, including on a transport exception.
    """
    if not isinstance(config, CombatConfig):
        raise TypeError("config must be CombatConfig")
    run = _Run(device, config, None, ocr, sleep, monotonic, hold_joystick)
    if run.preflight_error:
        return run.finish(run.preflight_error)
    if run.profile is None:
        return run.finish("unknown_stage", pending=True)
    if not {"ready", "setup", "arena_approach", "battle"} <= run.profile["states"].keys():
        return run.finish("arena_calibration_required", pending=True)
    if (run.profile.get("entry_mode", "native_auto") != "native_auto"
            and run.profile.get("approach", {}).get("verified") is not True):
        return run.finish("approach_calibration_required", pending=True)
    try:
        state = run.ready()
        state, _ = run.enter(state, run.clock() + config.fight_timeout)
        run.result["handoff"] = state
        return run.finish("native_auto_monitor_handoff", pending=True)
    except _Stop as exc:
        return run.stop(exc)
