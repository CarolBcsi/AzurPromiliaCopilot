"""Observed page graph for native 1280x720 navigation and pipeline recovery.

Page recognition and edge-control guards are independent. Like SRC/ALAS page
links, declarations drive routing, but each possible destination must have a
route to the goal. Every hop is re-observed, never inferred from a sent tap.
No claims, purchases, combat inputs, generic back, launch or restart. Task
completion/checkpoints, retries and future splash handlers belong to callers.
"""

import math
import re
import time
import unicodedata
import zlib
from dataclasses import dataclass, replace
from functools import lru_cache
from types import MappingProxyType

import numpy as np

from module import (
    activity,
    battle_pass,
    combat,
    home_farm,
    home_food,
    home_production,
    home_tasks,
    lifecycle,
    rewards,
    vision,
)
from module.ocr import recognize
from module.vision import classify

_CLOSE = (1237, 37)
_CORE = {"world", "map", "main_menu", "settings", "title"}
_TRANSIENT = {"unknown", "loading", "pre_world_load"}
_RECEIPT_DISMISS = (640, 640)
_HOME_NAV_CLOSE = {
    "home_food": "home_food_close",
    "production_buildings": "production_buildings_close",
    "production_cooking": "production_cooking_close",
    "home_farm": "home_farm_close",
    "farm_seeds": "farm_seeds_close",
    "farm_harvest": "farm_harvest_close",
}
_DAILY_RESOURCE_BACK = {
    "daily_resource_catalog": ("ready", "daily_back"),
    "daily_resource_setup": ("setup", "daily_setup_back"),
}
_WEEKLY_BACK = {
    "weekly_remnant_catalog": "ready", "weekly_remnant_setup": "setup",
}
_ROUTES = {
    "activity_daily": ("close_activity", _CLOSE, {"world"}),
    "activity_weekly": ("close_activity", _CLOSE, {"world"}),
    "home_orders": ("close_orders", _CLOSE, {"home_hub"}),
    "home_harvest": ("close_harvest", (1231, 130), {"home_hub", "home_upgrade"}),
    "home_upgrade": ("dismiss_home_upgrade", (1130, 646), {"home_hub"}),
    "home_hub": ("close_home", _CLOSE, {"main_menu", "world"}),
    "home_food": ("close_food", (1237, 36), {"home_hub"}),
    "production_buildings": ("close_buildings", (1237, 36), {"home_hub"}),
    "production_cooking": ("close_cooking", (1237, 36), {"production_buildings"}),
    "home_farm": ("close_farm", (1237, 36), {"home_hub"}),
    "farm_seeds": ("close_seeds", (1237, 36), {"home_farm"}),
    "farm_harvest": ("close_farm_harvest", (1231, 130), {"home_farm"}),
    "mail": ("close_mail", _CLOSE, {"main_menu", "world"}),
    "events": ("close_events", _CLOSE, {"main_menu", "world"}),
    "sign_in": ("close_signin", _CLOSE, {"events", "world"}),
    "crisis_catalog": ("back_crisis_catalog", (1238, 34), {"commissions_hub"}),
    "crisis_preparation": ("close_crisis_preparation", _CLOSE, {"crisis_catalog"}),
    "commissions_hub": ("close_commissions", _CLOSE, {"main_menu", "world"}),
    "daily_resource_setup": ("back_daily_resource_setup", (1237, 36), {"daily_resource_catalog"}),
    "daily_resource_catalog": ("back_daily_resource_catalog", (1237, 36), {"commissions_hub"}),
    "weekly_remnant_catalog": ("back_weekly_catalog", (1237, 36), {"commissions_hub"}),
    "weekly_remnant_setup": ("back_weekly_setup", (1237, 36), {"weekly_remnant_catalog"}),
    "battle_pass": ("close_battle_pass", _CLOSE, {"main_menu", "world"}),
    "combat_mvp": ("advance_mvp", (640, 664), {"combat_score", "combat_result"}),
    "combat_score": ("advance_score", (640, 664), {"combat_result"}),
    "combat_result": ("exit_result", (1124, 647), {"crisis_catalog"}),
    "combat_defeat": ("exit_failed", (450, 577), {"world"}),
}
_ONGOING = {
    "combat_battle": "combat_ongoing",
    "combat_arena_approach": "combat_approach_ongoing",
    "combat_cutscene": "combat_cutscene_ongoing",
    "combat_auto_collect": "combat_popup_ongoing",
    "combat_unconfirmed": "combat_unconfirmed",
    "combat_victory": "combat_reward_pending",
}
_HOME_ANCHORS = (
    ("harvest_title", "harvest_close"),
    ("upgrade_title", "upgrade_rewards"),
    ("hub_title", "hub_orders", "hub_farm", "hub_close"),
    ("orders_close", "orders_board"),
)
_REWARD_ANCHORS = (("mail_title", "mail_all_tab"), ("events_header", "events_guide"),
                   ("signin_title", "signin_subtitle"))


@dataclass(frozen=True)
class Page:
    name: str
    family: str


@dataclass(frozen=True)
class Edge:
    name: str
    source: str
    destinations: tuple[str, ...]
    guard: str
    xy: tuple[int, int] | None = None  # None means an observed automatic transition.
    ongoing_reason: str | None = None


class PageGraph:
    """Immutable declarations; no shared mutable parent/visited state per run."""

    def __init__(self, pages, edges):
        pages, edges = tuple(pages), tuple(edges)
        self.pages = MappingProxyType({page.name: page for page in pages})
        self.edges = edges
        if len(self.pages) != len(pages) or len({e.name for e in edges}) != len(edges):
            raise ValueError("page and edge names must be unique")
        for edge in edges:
            if (edge.source not in self.pages or not edge.destinations
                    or any(p not in self.pages or p == edge.source for p in edge.destinations)
                    or edge.guard not in _GUARDS):
                raise ValueError("invalid page edge: " + edge.name)
            if edge.xy is not None and (len(edge.xy) != 2 or any(
                    type(v) is not int or not 0 <= v < size for v, size in zip(edge.xy, (1280, 720)))):
                raise ValueError("invalid edge coordinates: " + edge.name)

    def policy(self, targets):
        """Shortest worst-case hops; EVERY observed outcome must reach a goal.

        For example opening activity can land on either tab. Choosing that
        edge is safe because the other tab has an independently guarded link.
        Replan from the actual arrival; never assume a remembered default tab.
        """
        targets = frozenset(targets)
        if not targets or not targets <= self.pages.keys():
            raise ValueError("unknown target page")
        distances = {name: 0 if name in targets else math.inf for name in self.pages}
        chosen = {}
        for _ in self.pages:
            changed = False
            for edge in self.edges:
                cost = 1 + max(distances[name] for name in edge.destinations)
                if cost < distances[edge.source]:
                    distances[edge.source] = cost
                    chosen[edge.source] = edge
                    changed = True
            if not changed:
                break
        return chosen


def _line(rgb, box):
    rows = recognize(rgb, region=box, min_confidence=0.90, line=True)
    if len(rows) != 1 or not 0.90 <= rows[0]["confidence"] <= 1:
        return None
    return "".join(unicodedata.normalize("NFKC", rows[0]["text"]).split())


def _combat_page(rgb):
    # White glyphs can also match bright task-page artwork. Require the current
    # state's exact labels/objective BEFORE invoking full-screen combat OCR.
    # Both visual and OCR results are shared only within this fresh frame.
    matches = {}
    cache = {}

    def matched(name):
        if name not in matches:
            matches[name] = combat._matches(rgb, name)
        return matches[name]

    def ocr(frame, *, region, min_confidence, line=False):
        key = (tuple(region), min_confidence, line)
        if key not in cache:
            cache[key] = recognize(frame, region=region, min_confidence=min_confidence, line=line)
        return cache[key]

    def state_labels_match(page, spec):
        # Dynamic balances/multipliers are not identity guards. The existing
        # recognizer still validates them after a positive page candidate.
        labels = [line for line in spec.get("lines", {}).values()
                  if "text" in line and "{" not in line["text"]]
        if not labels or not all(combat._line(rgb, line["box"], ocr) == combat._text(line["text"])
                                 for line in labels):
            return False
        if page == "battle":
            objective = combat._line(rgb, spec["objective_box"], ocr)
            if "objective_text" in spec:
                return objective == combat._text(spec["objective_text"])
            pattern = spec.get("objective_pattern")
            return bool(pattern and re.fullmatch(pattern, objective or ""))
        return True

    popup = (all(matched(n) for n in ("collect_title", "collect_close", "collect_options"))
             and combat._line(rgb, (312, 342, 511, 371), ocr) == combat._AUTO_COLLECT)
    candidates = []
    for stage, profile in combat._profiles().items():
        for page, spec in profile["states"].items():
            alternatives = spec.get("anchor_alternatives", {})
            if (len(spec["anchors"]) >= 2
                    and all(any(matched(n) for n in (name, *alternatives.get(name, [])))
                            for name in spec["anchors"])
                    and not any(matched(n) for n in spec.get("absent_anchors", []))
                    and state_labels_match(page, spec)):
                candidates.append(stage)
                break
    if popup and not candidates:
        candidates = list(combat._profiles())[:1]
    if not candidates:
        return None
    error_type = None
    for stage in candidates:
        try:
            obs = combat.read_combat(rgb, stage, ocr=ocr)
        except Exception as exc:  # noqa: BLE001 - positive combat geometry forbids recovery input
            error_type = type(exc).__name__
            continue
        if obs.get("reason") == "conflicting_pages":
            return {"page": "unknown", "reason": "conflicting_pages"}
        if obs.get("verified") is not True or obs["page"] in {"unknown", "world"}:
            continue
        profile = combat._profiles()[stage]
        mode = profile.get("mode", "crisis")
        if mode == "weekly_remnant" and obs["page"] in {"ready", "setup"}:
            if obs.get("stage_id") != stage or obs.get("reason") != "matched":
                return {"page": "unknown", "reason": "weekly_remnant_unconfirmed"}
            spec = profile["states"][obs["page"]]
            back = "weekly/remnant_back"
            visible = (back in spec["anchors"] and back in obs.get("evidence", {}).get("anchors", [])
                       and matched(back))
            return {"page": "weekly_remnant_catalog" if obs["page"] == "ready" else "weekly_remnant_setup",
                    "reason": "matched", "stage_id": stage, "verified": True,
                    "control_visible": visible, "back_anchor": back}
        if mode == "daily_resource" and obs["page"] in {"ready", "setup"}:
            if obs.get("stage_id") != stage or obs.get("reason") != "matched":
                return {"page": "unknown", "reason": "daily_resource_unconfirmed"}
            page = "daily_resource_catalog" if obs["page"] == "ready" else "daily_resource_setup"
            _, back = _DAILY_RESOURCE_BACK[page]
            spec = profile["states"][obs["page"]]
            visible = (back in spec["anchors"]
                       and back in obs.get("evidence", {}).get("anchors", []) and matched(back))
            return {"page": page, "reason": "matched", "stage_id": stage,
                    "verified": True, "control_visible": visible, "back_anchor": back}
        crisis = mode == "crisis"
        page = ({"ready": "crisis_catalog", "setup": "crisis_preparation"}.get(obs["page"])
                if crisis else None) or "combat_" + obs["page"]
        spec = combat._profiles()[stage]["states"].get(obs["page"], {})
        control = False
        if page in _ROUTES:
            name, xy, _ = _ROUTES[page]
            control = (obs.get("reason") == "matched"
                       and (page in {"crisis_catalog", "crisis_preparation"}
                            or spec.get("controls", {}).get(name) == list(xy)))
        return {"page": page, "reason": obs["reason"], "stage_id": stage,
                "verified": True, "control_visible": control}
    # Only independently matched state labels AND geometry reach this fallback.
    # Partial template matches alone never classify a screen as ongoing combat.
    return {"page": "combat_unconfirmed",
            "reason": "combat_detection_error" if error_type else "combat_unconfirmed",
            **({"error_type": error_type} if error_type else {})}


def _crisis_navigation(rgb):
    # Catalog identity is stage-independent. Preparation's shared title/start
    # controls are NOT: read_combat must distinguish crisis from daily resources.
    if (all(combat._matches(rgb, name) for name in ("ready_title", "ready_back", "ready_solo"))
            and _line(rgb, (73, 24, 168, 57)) == "\u5371\u673a\u8ba8\u4f10"
            and _line(rgb, (1026, 627, 1106, 666)) == "\u5355\u4eba\u6311\u6218"):
        return {"page": "crisis_catalog", "reason": "navigation_anchors", "close_visible": True,
                "control_visible": True}
    return None


@lru_cache(maxsize=1)
def _production_back_anchor():
    # Overview has a back arrow, not the shared X. Box (1216,16,42,42),
    # cooking_close_1796107328300, original SHA256
    # 52454242b2a703aa71aa96ac17c2220aeff427e491453fc8c1a32a8f2eb3df29.
    packed = bytes.fromhex(
        "789cc5944112c320084511d05172fffb564d9d34510b0b5bdf2ac93cf5c31001f6e24cdc4ccaef5fcd065a"
        "43c87231c335c227232b02787f3ee298cb6da24a11a345a4d2afae8769b0966a0eea48a9534380aef7b90e7"
        "245e5db670ea354884f35ce540872cc8a6bd3d08682d1cdd46b8d6aacdc62c1699b615dd9499d42b65e04cc"
        "64333d089a6a772802ba99ef3494a88a587ea3ea192627be77d643fec4b369ffe105faf2025e")
    mask = np.frombuffer(zlib.decompress(packed), dtype=np.uint8).reshape(42, 42)
    edges = []
    for bit, (dy, dx) in enumerate(((-2, 0), (2, 0), (0, -2), (0, 2))):
        iy, ix = np.nonzero(mask & (1 << bit))
        edges.append((iy, ix, iy + dy, ix + dx))
    return (1216, 16, 42, 42, np.concatenate(edges, axis=1), 220)


def _home_navigation(rgb):
    # Navigation reads identity only, never inventory, queues or claim state.
    # Closing is independent: a missing X/back still leaves a recognized page.
    if all(home_production._match(rgb, name) for name in ("buildings_title", "buildings_tab")):
        if _line(rgb, (73, 26, 166, 54)) != "\u5efa\u7b51\u7ba1\u7406":
            return {"page": "unknown", "reason": "buildings_title_unverified"}
        return {"page": "production_buildings", "reason": "matched",
                "close_visible": vision._score(rgb, _production_back_anchor()) >= 0.80}
    if all(home_production._match(rgb, name) for name in ("cooking_title", "cooking_tabs")):
        if (_line(rgb, (118, 127, 188, 151)) != "\u70f9\u996a\u9505"
                or _line(rgb, (470, 142, 508, 164)) != "\u5168\u90e8"):
            return {"page": "unknown", "reason": "cooking_title_unverified"}
        return {"page": "production_cooking", "reason": "matched",
                "close_visible": home_production._match(rgb, "cooking_close")}
    if all(home_farm._match(rgb, name) for name in ("warehouse_title", "warehouse_help")):
        if _line(rgb, (585, 99, 697, 130)) != "\u79cd\u5b50\u4ed3\u5e93":
            return {"page": "unknown", "reason": "warehouse_title_unverified"}
        page = "farm_seeds"
        if _farm_quantity_visible(rgb):
            # The quantity panel belongs to the actor. No close or deposit
            # transition is declared for it, even with the warehouse behind it.
            if (not home_farm._match(rgb, "popup_title")
                    or _line(rgb, (34, 208, 161, 235)) != home_farm.WHEAT_TITLE):
                return {"page": "unknown", "reason": "farm_quantity_unverified"}
            page = "farm_quantity"
        return {"page": page, "reason": "matched", "close_visible": home_farm._match(rgb, "close")}
    if home_farm._match(rgb, "farm_title"):
        if _line(rgb, (80, 56, 180, 83)) != "\u8015\u4f5c\u5c0f\u5c4b":
            return {"page": "unknown", "reason": "farm_title_unverified"}
        return {"page": "home_farm", "reason": "matched", "close_visible": home_farm._match(rgb, "close")}
    # Food has no static title asset; require bright title strokes and both
    # exact labels before recognizing it, including when its close is occluded.
    title = rgb[96:130, 50:158]
    bright = (title.min(axis=2) >= 220) & (np.ptp(title, axis=2) < 40)
    if (0.03 <= bright.mean() <= 0.5
            and _line(rgb, (50, 96, 158, 130)) == "\u5947\u6ce2\u9910\u684c"
            and _line(rgb, (615, 130, 667, 153)) == "\u9971\u8179\u503c"):
        return {"page": "home_food", "reason": "matched", "close_visible": home_food._match(rgb, "close")}
    return None


def _farm_quantity_visible(rgb):
    return any(home_farm._match(rgb, name) for name in ("popup_title", "popup_deposit", "popup_plus"))


def detect_recovery(rgb):
    """Recognize one fresh frame without reading unrelated task ledgers.

    Reuse the task detectors after their existing visual gates. Navigation-only
    header reads cover commissions (catalog_back_1796061112657) and battle pass;
    neither needs player balances, rewards or whole task-card OCR to close.
    Returned evidence deliberately excludes OCR/account text and raw pixels.
    """
    if not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8 or rgb.shape != (720, 1280, 3):
        return {"page": "unknown", "reason": "invalid_rgb"}
    # These are known overlays, not a generic popup dismissal. Full battle-pass
    # detection returns early here, before its task-card/balance OCR branches.
    if any(battle_pass._match(rgb, name) for name in ("intro", "start", "level_up")):
        obs = battle_pass.detect_battle_pass(rgb)
        return {k: obs[k] for k in ("page", "reason", "close_visible") if k in obs}
    base = classify(rgb)
    close = 0.80 <= base.get("anchors", {}).get("close", 0) <= 1.0
    if base["page"] in _CORE:
        return {"page": base["page"], "reason": base["reason"], "close_visible": close,
                "anchors": base.get("anchors", {})}
    if base.get("reason") == "conflicting_anchors":
        return {"page": "unknown", "reason": "conflicting_pages"}
    obs = activity.classify_activity(rgb)
    if obs["page"] in {"daily", "weekly"}:
        return {"page": "activity_" + obs["page"], "reason": "matched", "close_visible": True}
    if (all(home_farm._match(rgb, name) for name in ("harvest_title", "harvest_band"))
            and _line(rgb, (602, 192, 681, 214)) == "\u6536\u83b7\u7269\u54c1"
            and _line(rgb, (608, 237, 675, 255)) == "\u8015\u4f5c\u5c0f\u5c4b"):
        # Collect-all can start with the same farming band. Only the complete
        # farm-specific receipt establishes its different return destination.
        farm = home_farm.detect_farm(rgb)
        if (farm.get("page") == "farm_harvest" and farm.get("reward_verified") is True
                and len(home_tasks._harvest_bands(rgb)) == 1):
            return {"page": "farm_harvest", "reason": "matched", "reward_verified": True,
                    "close_visible": farm.get("close_visible") is True}
        mixed = home_tasks.detect_home(rgb)
        if (mixed.get("page") == "home_harvest" and mixed.get("reward_verified") is True
                and any(s.get("category") in {"production", "cooking", "gathering"}
                        for s in mixed.get("sections", []))):
            return {"page": "home_harvest", "reason": "matched",
                    "close_visible": mixed.get("close_visible") is True}
        return {"page": "unknown", "reason": "harvest_route_unverified"}
    if (all(home_tasks._match(rgb, name) for name in ("orders_close", "orders_board"))
            and home_tasks._line(rgb, (75, 26, 165, 55)) == "\u8ba2\u5355\u770b\u677f"):
        return {"page": "home_orders", "reason": "matched", "close_visible": True}
    # Hub identity must not depend on the farm entry or its close control.
    # Navigation also has no reason to scan the hub's food/basket counters.
    if all(home_tasks._match(rgb, name) for name in ("hub_title", "hub_orders")):
        if _line(rgb, (75, 26, 164, 54)) != "\u5bb6\u56ed\u4e2d\u67a2":
            return {"page": "unknown", "reason": "hub_ocr_unconfirmed"}
        return {"page": "home_hub", "reason": "matched", "close_visible": home_tasks._match(rgb, "hub_close")}
    if any(all(home_tasks._match(rgb, name) for name in group) for group in _HOME_ANCHORS):
        obs = home_tasks.detect_home(rgb)
        return {k: obs[k] for k in ("page", "reason", "close_visible") if k in obs}
    if (any(all(rewards._matches(rgb, name) for name in group) for group in _REWARD_ANCHORS)
            or all(rewards._glyph_matches(rgb, name) for name in ("signin_title", "signin_subtitle"))):
        obs = rewards.detect_rewards(rgb)
        return {k: obs[k] for k in ("page", "reason", "close_visible", "signin_link") if k in obs}
    if close:
        title = _line(rgb, (73, 24, 235, 57))
        if (title == "\u59d4\u6258"
                and _line(rgb, (463, 674, 542, 700)) == "\u5730\u533a\u59d4\u6258"
                and _line(rgb, (730, 674, 810, 700)) == "\u661f\u534f\u96c6\u4f1a"
                and all(combat._matches(rgb, name) for name in ("commission_title", "commission_close"))):
            return {"page": "commissions_hub", "reason": "matched", "close_visible": True}
        if (title == "\u666e\u7f57\u7c73\u5229\u4e9a\u6e38\u8bb0"
                and _line(rgb, (500, 680, 543, 703)) == "\u5956\u52b1"
                and _line(rgb, (775, 680, 818, 703)) == "\u4efb\u52a1"):
            views = [view for view in ("tasks", "rewards") if battle_pass._match(rgb, view + "_active")]
            if len(views) == 1:
                return {"page": "battle_pass_" + views[0], "reason": "matched", "close_visible": True}
    # Positive navigation-page evidence wins over incidental combat glyphs in
    # its artwork. Unknowns alone enter the expensive, semantically gated path.
    navigation = _home_navigation(rgb)
    if navigation is not None:
        return navigation
    navigation = _crisis_navigation(rgb)
    if navigation is not None:
        return navigation
    fighting = _combat_page(rgb)
    if fighting is not None:
        return fighting
    # Only an otherwise unknown frame needs receipt OCR. Known panels and
    # combat retain their fast paths; rewards owns the title/prompt evidence.
    obs = rewards._receipt(rgb, {"page": "unknown", "reason": "unrecognized"})
    return {k: obs[k] for k in ("page", "reason", "dismissal_supported", "dismiss_xy") if k in obs}


@lru_cache(maxsize=1)
def _activity_entry_anchor():
    # Native world gift, NOT a translated menu glyph. Same directional-edge
    # encoding/ink threshold as vision; no scene pixels or runtime capture-store
    # dependency. Box (1009,33,40,40), routine_world_1796056238582 original SHA256
    # dde5432632003caae55fb140ce566d2c4f209fc0f3f84ad2815edc93039f0eeb.
    packed = bytes.fromhex(
        "789ced92db0a8020104475cdf546ffffbb8562ab2b0bf65018344f3a1da20ea3d477b28b972ed6864097e6"
        "cce2d09894cad19998240e112083270510e38d2f7e36d6ea9af2974da15b07bc15b88d5eed7d2e866682233"
        "fa7b79a620d8746b17ae096d04dbeb8bf7e5db31cf9e2fe1acb3ff71a8732d7cd0f51e2d84caf01b33d0f6b"
        "ae4f7a6e85cd4fe60032630627")
    mask = np.frombuffer(zlib.decompress(packed), dtype=np.uint8).reshape(40, 40)
    edges = []
    for bit, (dy, dx) in enumerate(((-2, 0), (2, 0), (0, -2), (0, 2))):
        iy, ix = np.nonzero(mask & (1 << bit))
        edges.append((iy, ix, iy + dy, ix + dx))
    return (1009, 33, 40, 40, np.concatenate(edges, axis=1), 230 * 0.60)


# White envelope glyph at (220,95,249,121), main_menu_01 original SHA256
# c3cbaeb8774cb4777a8239b506c78c50d65fc50afbee1411b9a00a9238db1438.
# A compact packed mask keeps this control guard within this module's ownership.
_MAIL_MASK = np.unpackbits(np.frombuffer(bytes.fromhex(
    "00000000000000000000003fffffc3fffffe1ffffff0ffffff83fffffc07ffffa11ffff90c7f7f0860f1f0"
    "43038702183e7c10c73f30867000e43e0003a1e000070e000018600000430000060ffffff0081c0400000"
    "0000000000000000000"), dtype=np.uint8))[:26 * 29].reshape(26, 29).astype(bool)


def _mail_entry(rgb):
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            crop = rgb[95 + dy:121 + dy, 220 + dx:249 + dx]
            bright = (crop.min(axis=2) >= 180) & (np.ptp(crop, axis=2) < 65)
            if bright[_MAIL_MASK].mean() >= 0.90 and bright[~_MAIL_MASK].mean() <= 0.15:
                return True
    return False


def _anchor(obs, name):
    return 0.80 <= obs.get("anchors", {}).get(name, 0) <= 1.0


def _receipt_dismiss_supported(obs):
    # Only the observed blank beneath the captured prompt is authorized.
    return (obs.get("reason") == "receipt_labels_matched"
            and obs.get("dismissal_supported") is True
            and obs.get("dismiss_xy") == list(_RECEIPT_DISMISS))


def _daily_resource_back(rgb, obs):
    source, back = _DAILY_RESOURCE_BACK[obs["page"]]
    profile = combat._profiles().get(obs.get("stage_id"), {})
    return (obs.get("verified") is True and obs.get("reason") == "matched"
            and obs.get("control_visible") is True and obs.get("back_anchor") == back
            and profile.get("mode") == "daily_resource"
            and back in profile.get("states", {}).get(source, {}).get("anchors", [])
            and combat._matches(rgb, back))


def _weekly_back(rgb, obs):
    profile = combat._profiles().get(obs.get("stage_id"), {})
    source = _WEEKLY_BACK.get(obs["page"])
    back = "weekly/remnant_back"
    return (obs.get("verified") is True and obs.get("control_visible") is True
            and obs.get("reason") == "matched" and obs.get("back_anchor") == back
            and profile.get("mode") == "weekly_remnant"
            and back in profile.get("states", {}).get(source, {}).get("anchors", [])
            and combat._matches(rgb, back))


_GUARDS = {
    "recognized": lambda rgb, obs: obs.get("reason") not in {"invalid_rgb", "conflicting_pages"},
    "close": lambda rgb, obs: obs.get("close_visible") is True,
    "map_close": lambda rgb, obs: _anchor(obs, "map_close"),
    "title_start": lambda rgb, obs: _anchor(obs, "title_start"),
    "combat_exit": lambda rgb, obs: obs.get("control_visible") is True,
    "daily_resource_back": _daily_resource_back,
    "weekly_back": _weekly_back,
    "commission_close": lambda rgb, obs: obs.get("close_visible") is True and all(
        combat._matches(rgb, name) for name in ("commission_title", "commission_close")),
    "home_upgrade": lambda rgb, obs: all(home_tasks._match(rgb, n) for n in ("upgrade_title", "upgrade_rewards")),
    "world_menu": lambda rgb, obs: _anchor(obs, "world_menu"),
    "world_activity": lambda rgb, obs: vision._score(rgb, _activity_entry_anchor()) >= 0.80,
    "menu_home": lambda rgb, obs: home_tasks._match(rgb, "menu_home"),
    "menu_mail": lambda rgb, obs: _mail_entry(rgb),
    "menu_events": lambda rgb, obs: _line(rgb, (890, 54, 929, 79)) == "\u6d3b\u52a8",
    "menu_pass": lambda rgb, obs: _line(rgb, (944, 56, 982, 78)) == "\u6e38\u8bb0",
    "activity_daily": lambda rgb, obs: _line(rgb, (496, 29, 561, 49)) == "\u65e5\u5e38\u6d3b\u8dc3",
    "activity_weekly": lambda rgb, obs: _line(rgb, (720, 29, 786, 49)) == "\u5468\u5e38\u6d3b\u8dc3",
    "home_orders": lambda rgb, obs: home_tasks._match(rgb, "hub_orders"),
    "home_food_entry": lambda rgb, obs: home_food._match(rgb, "hub_food")
        and _line(rgb, (815, 648, 907, 677)) == "\u5947\u6ce2\u9910\u684c",
    "home_buildings_entry": lambda rgb, obs:
        _line(rgb, (145, 400, 229, 430)) == "\u5efa\u7b51\u7ba1\u7406",
    "production_cooking_entry": lambda rgb, obs: _line(rgb, (461, 404, 534, 429)) == "NO.5"
        and _line(rgb, (462, 430, 515, 450)) == "\u70f9\u996a\u9505",
    "home_food_close": lambda rgb, obs: obs.get("close_visible") is True and home_food._match(rgb, "close"),
    "production_buildings_close": lambda rgb, obs: obs.get("close_visible") is True
        and vision._score(rgb, _production_back_anchor()) >= 0.80,
    "production_cooking_close": lambda rgb, obs: obs.get("close_visible") is True
        and home_production._match(rgb, "cooking_close"),
    "home_farm_entry": lambda rgb, obs: home_tasks._match(rgb, "hub_farm")
        and _line(rgb, (705, 648, 800, 677)) == "\u8015\u4f5c\u5c0f\u5c4b",
    "farm_seeds_entry": lambda rgb, obs: home_farm._match(rgb, "seed_entry")
        and _line(rgb, (1115, 675, 1210, 701)) == "\u79cd\u5b50\u7ba1\u7406",
    "home_farm_close": lambda rgb, obs: obs.get("close_visible") is True and home_farm._match(rgb, "close"),
    "farm_seeds_close": lambda rgb, obs: obs.get("close_visible") is True
        and home_farm._match(rgb, "close") and not _farm_quantity_visible(rgb),
    "farm_harvest_close": lambda rgb, obs: obs.get("close_visible") is True
        and obs.get("reward_verified") is True
        and home_farm._match(rgb, "harvest_close"),
    "events_signin": lambda rgb, obs: obs.get("signin_link") is True,
    "pass_tasks": lambda rgb, obs: _line(rgb, (775, 680, 818, 703)) == "\u4efb\u52a1",
    "pass_rewards": lambda rgb, obs: _line(rgb, (500, 680, 543, 703)) == "\u5956\u52b1",
    "pass_start": lambda rgb, obs: battle_pass._label(rgb, "start") and battle_pass._label(rgb, "start_rewards"),
    "pass_level_up": lambda rgb, obs: battle_pass._label(rgb, "level_up"),
    "receipt_dismiss": lambda rgb, obs: _receipt_dismiss_supported(obs),
}


def guard_edge(edge, rgb, observation):
    """Only the chosen link's control is checked, on both fresh source frames."""
    return observation["page"] == edge.source and bool(_GUARDS[edge.guard](rgb, observation))


_PASS_PAGES = ("battle_pass_tasks", "battle_pass_rewards")
PAGES = tuple(Page(name, family) for family, names in (
    ("lifecycle", sorted(_CORE)), ("activity", ("activity_daily", "activity_weekly")),
    ("home", ("home_hub", "home_orders", "home_harvest", "home_upgrade", *_HOME_NAV_CLOSE, "farm_quantity")),
    ("rewards", ("mail", "events", "sign_in", "reward_receipt")),
    ("commissions", ("crisis_catalog", "crisis_preparation", "commissions_hub")),
    ("daily_resource", tuple(_DAILY_RESOURCE_BACK)),
    ("weekly_remnant", tuple(_WEEKLY_BACK)),
    ("battle_pass", ("battle_pass", *_PASS_PAGES, "battle_pass_start", "battle_pass_intro", "battle_pass_level_up")),
    ("combat", ("combat_mvp", "combat_score", "combat_result", "combat_defeat", "combat_settlement", *_ONGOING)),
) for name in names)

# Lifecycle still owns calibration. Its observed transitions participate in the
# same graph/guards instead of bypassing fresh recognition in a nested runner.
EDGES = tuple(Edge(name, source, (destination,),
                   {"map": "map_close", "title": "title_start"}.get(source, "close"), xy)
              for source, (name, xy, destination) in lifecycle._TRANSITIONS.items()) + tuple(
    Edge(name + "_from_" + source, source, tuple(sorted(destinations)),
         _HOME_NAV_CLOSE[source] if source in _HOME_NAV_CLOSE else
         "home_upgrade" if source == "home_upgrade" else
         "daily_resource_back" if source in _DAILY_RESOURCE_BACK else
         "weekly_back" if source in _WEEKLY_BACK else
         "commission_close" if source == "commissions_hub" else
         "combat_exit" if source.startswith(("combat_", "crisis_")) else "close", xy)
    for source, (name, xy, destinations) in _ROUTES.items()
) + (
    Edge("open_menu", "world", ("main_menu",), "world_menu", home_tasks.MENU),
    Edge("open_activity", "world", ("activity_daily", "activity_weekly"), "world_activity", activity.GIFT),
    Edge("select_daily", "activity_weekly", ("activity_daily",), "activity_daily", activity.TABS["daily"]),
    Edge("select_weekly", "activity_daily", ("activity_weekly",), "activity_weekly", activity.TABS["weekly"]),
    Edge("open_home", "main_menu", ("home_hub",), "menu_home", home_tasks.HOME),
    Edge("open_orders", "home_hub", ("home_orders",), "home_orders", home_tasks.BUTTONS["orders"]),
    Edge("open_food", "home_hub", ("home_food",), "home_food_entry", home_tasks.BUTTONS["food"]),
    Edge("open_buildings", "home_hub", ("production_buildings",),
         "home_buildings_entry", home_production.BUILDINGS_ENTRY),
    Edge("open_cooking", "production_buildings", ("production_cooking",),
         "production_cooking_entry", home_production.COOKING_ENTRY),
    Edge("open_farm", "home_hub", ("home_farm",), "home_farm_entry", home_tasks.BUTTONS["farm"]),
    Edge("open_seeds", "home_farm", ("farm_seeds",), "farm_seeds_entry", (1160, 642)),
    Edge("open_mail", "main_menu", ("mail",), "menu_mail", rewards._MAIL),
    Edge("open_events", "main_menu", ("events",), "menu_events", rewards._EVENTS),
    Edge("open_signin", "events", ("sign_in",), "events_signin", rewards._SIGNIN),
    Edge("open_battle_pass", "main_menu", (*_PASS_PAGES, "battle_pass_start", "battle_pass_intro"),
         "menu_pass", battle_pass.ENTRY),
    Edge("start_current_pass", "battle_pass_start", _PASS_PAGES, "pass_start", battle_pass.START),
    Edge("wait_pass_intro", "battle_pass_intro", (*_PASS_PAGES, "battle_pass_start"),
         "recognized", ongoing_reason="battle_pass_intro_ongoing"),
    Edge("dismiss_pass_level_up", "battle_pass_level_up", _PASS_PAGES, "pass_level_up", battle_pass.LEVEL_DISMISS),
    Edge("pass_tasks", "battle_pass_rewards", ("battle_pass_tasks",), "pass_tasks", battle_pass.TASKS),
    Edge("pass_rewards", "battle_pass_tasks", ("battle_pass_rewards",), "pass_rewards", battle_pass.REWARDS),
    Edge("close_pass_tasks", "battle_pass_tasks", ("main_menu", "world"), "close", _CLOSE),
    Edge("close_pass_rewards", "battle_pass_rewards", ("main_menu", "world"), "close", _CLOSE),
    Edge("wait_settlement", "combat_settlement", ("combat_mvp", "combat_score", "combat_result"),
         "recognized", ongoing_reason="combat_settlement_ongoing"),
    # A receipt reveals its underlying panel, not necessarily the requested
    # goal. Only independently recognized task panels allow subsequent routing.
    Edge("dismiss_reward_receipt", "reward_receipt",
         ("world", "main_menu", "activity_daily", "activity_weekly", "home_hub", "home_orders",
          "home_harvest", "home_upgrade", *_HOME_NAV_CLOSE, "mail", "events", "sign_in", "battle_pass", *_PASS_PAGES),
         "receipt_dismiss", _RECEIPT_DISMISS),
)
_RECEIPT_EDGE = next(edge for edge in EDGES if edge.source == "reward_receipt")
PAGE_GRAPH = PageGraph(PAGES, EDGES)
_ALIASES = {"menu": "main_menu", "daily": "activity_daily", "weekly": "activity_weekly",
            "daily_activity": "activity_daily", "weekly_activity": "activity_weekly",
            "home": "home_hub", "orders": "home_orders", "signin": "sign_in",
            "food": "home_food", "production": "production_buildings", "buildings": "production_buildings",
            "cooking": "production_cooking",
            "farm": "home_farm", "seeds": "farm_seeds", "seed_warehouse": "farm_seeds",
            "commission_hub": "commissions_hub",
            "pass": "battle_pass", "bpass": "battle_pass", "battlepass": "battle_pass", "battle-pass": "battle_pass"}
DESTINATIONS = tuple(sorted({*PAGE_GRAPH.pages, *_ALIASES} - {*_ONGOING, "reward_receipt"}))


def _targets(destination):
    if not isinstance(destination, str) or destination not in DESTINATIONS:
        raise ValueError("unsupported navigation destination")
    destination = _ALIASES.get(destination, destination)
    return destination, frozenset(("battle_pass", *_PASS_PAGES) if destination == "battle_pass" else (destination,))


class _Halt(Exception):
    pass


def route_to(device, destination, *, timeout=90.0, poll_interval=0.5,
             transition_timeout=15.0, max_actions=12, max_frame_age=5.0,
             stop_event=None, cancelled=None, clock=time.monotonic, sleep=time.sleep):
    """Navigate from any recognized page; never require an initial world HUD.

    Common destinations: world, daily, weekly, pass, battle_pass_tasks,
    battle_pass_rewards, home, orders, food, production, cooking, farm, seeds,
    mail, events, signin, menu. Every declared page is also a destination, but
    an unobserved entry returns no_route. A generic pass destination accepts
    either main view, not an intro or receipt.
    The captured receipt may be dismissed once per confirmed occurrence; this
    never proves a claim completed. An interrupted hop retains its destination.

    Only ok=True / verified=True means arrival (not task completion). status is
    arrived, recovered (world), ongoing, blocked or cancelled. combat_ongoing
    leaves an active fight untouched. Unknowns, stale frames and uncertain taps
    never authorize another input. No tap is retried in this invocation.

    stop_event.is_set()/cancelled() interrupt waits within 0.1s and are checked
    around every screenshot, detector, guard and tap. Synchronous adapter/OCR
    calls cannot be preempted. The adapter owns focus/geometry validation.
    """
    destination, targets = _targets(destination)
    for name, value in (("timeout", timeout), ("poll_interval", poll_interval),
                        ("transition_timeout", transition_timeout), ("max_frame_age", max_frame_age)):
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            raise ValueError(name + " must be finite positive seconds")
    if type(max_actions) is not int or not 1 <= max_actions <= 32:
        raise ValueError("max_actions must be an integer in [1, 32]")
    if cancelled is not None and not callable(cancelled):
        raise ValueError("cancelled must be callable")
    if stop_event is not None and not callable(getattr(stop_event, "is_set", None)):
        raise ValueError("stop_event must provide is_set()")
    policy = PAGE_GRAPH.policy(targets)
    start = clock()
    deadline = start + timeout
    result = {"ok": False, "verified": False, "status": "blocked", "reason": None,
              "human_takeover": True, "retryable": False, "ongoing": False,
              "serial": str(device.serial), "destination": destination, "target_pages": sorted(targets),
              "initial_page": "unobserved",
              "final_page": "unobserved", "known_route": False, "route": [],
              "restart_performed": False,
              "evidence": {"states": [], "actions": []}}
    states, actions = result["evidence"]["states"], result["evidence"]["actions"]
    operation = "initial"
    captured_at = None
    action_count = 0

    def finish(reason, status="blocked", retryable=False):
        ok = status in {"recovered", "arrived"}
        result.update(ok=ok, verified=ok, status=status, reason=reason,
                      ongoing=status == "ongoing", retryable=retryable,
                      human_takeover=status == "blocked", elapsed_s=round(clock() - start, 3))
        return result

    def check():
        if ((stop_event is not None and stop_event.is_set())
                or (cancelled is not None and cancelled())):
            raise _Halt("cancelled")
        if clock() >= deadline:
            raise _Halt("deadline")

    def fresh():
        check()
        if captured_at is None or clock() - captured_at > max_frame_age:
            raise _Halt("stale_observation")

    def wait(seconds):
        nonlocal operation
        operation = "wait"
        # Counted slices also terminate with an injected frozen clock.
        remaining = seconds
        while remaining > 0:
            check()
            part = min(0.1, remaining, max(0.0, deadline - clock()))
            sleep(part)
            remaining -= part
        check()

    def invoke(name, fn, *args):
        nonlocal operation
        check()
        operation = name
        out = fn(*args)
        check()
        return out

    def screenshot():
        nonlocal captured_at
        check()
        captured_at = clock()
        return invoke("screenshot", device.screenshot)

    def tap(x, y):
        nonlocal action_count
        fresh()
        if action_count >= max_actions:
            raise _Halt("action_limit")
        action_count += 1
        return invoke("tap", device.tap, x, y)

    def record(page):
        if not result["route"] or result["route"][-1] != page:
            result["route"].append(page)

    previous = pending = None
    pending_edge = None
    suspended = None
    transition_at = start
    try:
        for _ in range(math.ceil(timeout / poll_interval) + 1):
            rgb = screenshot()
            obs = invoke("detection", detect_recovery, rgb)
            page = obs["page"]
            sample = {"at_s": round(clock() - start, 3), **obs}
            states.append(sample)
            result["final_page"] = page
            if result["initial_page"] == "unobserved":
                result["initial_page"] = page
            if obs.get("reason") in {"invalid_rgb", "conflicting_pages"}:
                return finish(obs["reason"])
            fresh()
            if page in _ONGOING:
                record(page)
                result["known_route"] = True
                return finish(_ONGOING[page], "ongoing", True)
            if page in {"combat_purchase", "combat_revive", "combat_resource_empty"}:
                return finish(page)
            if page == "reward_receipt":
                if not _receipt_dismiss_supported(obs):
                    return finish("receipt_not_dismissible")
                if pending_edge is not None and pending_edge.source != "reward_receipt":
                    suspended = (pending_edge, pending, transition_at)
                    pending_edge = pending = previous = None
            elif suspended is not None and pending_edge is None and page not in _TRANSIENT:
                # The receipt vanished before input. Resume the original hop,
                # never repeat its already-sent action or infer its arrival.
                pending_edge, pending, transition_at = suspended
                suspended, previous = None, None
            if (pending_edge is not None and page not in pending_edge.destinations
                    and page not in _TRANSIENT and page != pending_edge.source):
                return finish("unexpected_destination")
            if page not in _TRANSIENT and page not in PAGE_GRAPH.pages:
                return finish("unsupported_page")
            # Evaluate just the next link, not every possible control on a page.
            edge = None if pending_edge is not None and page == pending_edge.source else policy.get(page)
            if page == "reward_receipt" and suspended is not None and pending_edge is None:
                edge = replace(_RECEIPT_EDGE, destinations=suspended[0].destinations)
            guarded = invoke("guard", guard_edge, edge, rgb, obs) if edge is not None else None
            sample["edge"] = edge.name if edge else None
            sample["guard_verified"] = guarded
            fresh()
            signature = (page, obs.get("stage_id"), sample["edge"], guarded)
            stable = signature == previous
            previous = signature if page not in _TRANSIENT else None
            if pending_edge is not None and clock() - transition_at >= transition_timeout:
                if pending_edge.ongoing_reason:
                    return finish(pending_edge.ongoing_reason, "ongoing", True)
                return finish("transition_timeout", retryable=True)
            if stable and pending_edge is not None and page in pending_edge.destinations:
                pending["outcome"] = "confirmed"
                pending["destination"] = page
                pending["destination_state_index"] = len(states) - 1
                if suspended is not None:
                    interrupted = suspended[1]
                    interrupted.update(outcome="confirmed", destination=page,
                                       destination_state_index=len(states) - 1)
                    pending["interrupted_action_index"] = actions.index(interrupted)
                    suspended = None
                pending, pending_edge = None, None
                transition_at = clock()
            if stable and pending_edge is None and page not in _TRANSIENT:
                record(page)
                result["known_route"] = True
                if page in targets:
                    return finish("world_confirmed" if page == "world" else "destination_confirmed",
                                  "recovered" if page == "world" else "arrived")
                if edge is None:
                    return finish("no_route")
                if not guarded:
                    result["failed_guard"] = edge.guard
                    return finish("close_not_visible" if edge.guard in {
                        "close", "combat_exit", "map_close", "daily_resource_back", "weekly_back", "commission_close",
                        *_HOME_NAV_CLOSE.values()}
                                  else "guard_not_visible")
                fresh()
                if edge.xy is not None and action_count >= max_actions:
                    return finish("action_limit")
                pending_edge = edge
                pending = {"name": edge.name, "source": page, "expected": list(edge.destinations),
                           "guard": edge.guard, "source_state_index": len(states) - 1,
                           "kind": "tap" if edge.xy is not None else "wait", "outcome": "unconfirmed"}
                actions.append(pending)
                if edge.xy is not None:
                    pending["xy"] = list(edge.xy)
                    result["final_page"] = "unobserved"
                    tap(*edge.xy)
                    pending["outcome"] = "sent"
                else:
                    pending["outcome"] = "waiting"
                transition_at, previous = clock(), None
            if clock() - transition_at >= transition_timeout:
                if pending_edge is not None and pending_edge.ongoing_reason:
                    return finish(pending_edge.ongoing_reason, "ongoing", True)
                reason = "transition_timeout" if pending_edge is not None else "unknown_page_timeout"
                return finish(reason, retryable=True)
            wait(poll_interval)
    except _Halt as exc:
        reason = str(exc)
        return finish(reason, "cancelled" if reason == "cancelled" else "blocked",
                      retryable=reason in {"deadline", "stale_observation"})
    except Exception as exc:  # noqa: BLE001 - never leak device/OCR exception text
        result["error_type"] = type(exc).__name__
        return finish(operation + "_error")
    return finish("deadline", retryable=True)


def recover_to_world(device, **kwargs):
    """Compatibility entry point used by apc.py; recovery is just a graph goal."""
    return route_to(device, "world", **kwargs)


recovery_to_world = recover_to_world
