"""A distant tracked marker can overlap either end of the interaction strip."""
import math
import re

import cv2
import numpy as np

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.nest_pin.asset import MG_NEST_DISTANCE_STAR
from assets.explore.stronghold.asset import MG_NEST_QUESTION
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.combat.boss_catch import boss_active_layer_ratio, boss_hp_ratio
from tasks.explore.minigames import stronghold
from tasks.explore.minigames.cage_route import _samples
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.map.keywords import WorldInteraction_124
from tasks.map.route.objects import load_objects

NESTS = {20090: (-42.426, 1193.991, 241.597), 20322: (680.12, -58.902, 236.454)}


def _isolated(spec, target):
    if (game_lang() != 'cn' or spec.id not in NESTS or spec.plane != 101000 or spec.type != 29
            or spec != minigame_spec(spec.id) or spec.is_three_star):
        return False
    nests = spec.objects_by_spawner(6040908, 6040909)
    if (len(nests) != 1 or nests[0].spawner != 6040908 or spec.object_world_pos(nests[0]) != target
            or math.dist(target, NESTS[spec.id]) > .05
            or len(spec.objects_by_tag('monster')) != 3 or stronghold._other_interactions(spec, target)):
        return False
    # Also reject any nearby decorative egg or unknown object omitted by
    # the usual obstacle list. This nest was alone on the measured bank.
    return not any(math.dist((x, z), target[:2]) <= 4.5 and abs(y - target[2]) <= 2.5
                   for objects in load_objects(spec.plane).objects.values() for x, z, y, *_ in objects)


def _pin_row(image, rows, spec):
    if len(rows) != 2 or not get_button(MG_NEST_QUESTION).match(image):
        return None
    # 20090 showed 788m below the prompt. 20322 showed 1117m above it.
    # Require the known pin position and full distance token for this site.
    above = spec.id == 20322
    action, pin = sorted(rows, key=lambda row: row.center[1], reverse=above)
    centre, pattern = ((964, 214), r'[1-9]\d{3}m') if above else ((965, 506), r'[1-9]\d{2}m')
    keyword = WorldInteraction_124
    if (keyword.action != 77 or keyword.range != 2.
            or action.ocr_text.strip().replace('？', '?') != keyword.cn.replace('？', '?')
            or math.dist(action.center, (813, 364)) > 5. or action.score < .65
            or not re.fullmatch(pattern, pin.ocr_text.strip()) or pin.score < .95
            or math.dist(pin.center, centre) > 6.):
        return None
    x1, y1, x2, y2 = action.box
    a, b, c, d = pin.box
    if not (45 <= x2 - x1 <= 58 and 18 <= y2 - y1 <= 27
            and 42 <= c - a <= 58 and 18 <= d - b <= 32 and (y1 - d if above else b - y2) >= 105):
        return None
    # The same gold compass star is anchored at (964,181) or (965,472).
    # Verify both the site and the alignment to the observed distance text.
    offset = 33 if above else 34
    x, y = centre[0], centre[1] - offset
    star = get_button(MG_NEST_DISTANCE_STAR).match(image, search=(x - 19, y - 19, x + 19, y + 19))
    if not star or math.dist(star.area.center(), (pin.center[0], pin.center[1] - offset)) > 3.:
        return None
    return action, pin


def _level_nest(ui, spec, here, target):
    """The stops were .36–.59 m from the nest at 20090 and .97 m from the one at 20322."""
    radius = 1.05 if spec.id == 20322 else .65
    if here is None or not all(map(math.isfinite, here)) or math.dist(here, target[:2]) > radius:
        return False
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    tracked = ui.nav_height_here(here)
    if (mesh is None or mesh.vertex_y is None or mesh.tags is None or tracked is None
            or not math.isfinite(tracked) or not ui.nav_flight_clear_of_gates(spec.plane, here, target[:2])):
        return False
    line = walk.line(here, target[:2])
    if line.water or line.steep or line.is_blocked:
        return False
    heights = []
    for p in (here, *_samples(here, target[:2], .12)):
        floor = stronghold._dry_height(mesh, p)
        if (floor is None or not math.isfinite(floor) or abs(floor - target[2]) > .6
                or abs(tracked - floor) > 1. or ui.nav_gate_at(spec.plane, p)):
            return False
        heights.append(floor)
    if max(heights) - min(heights) > .25:
        return False
    route = mesh.route(here, target[:2], heights=(heights[0], heights[-1]), radius=.2)
    return route.status == 'mesh' and route.points == [target[:2]]


class NestPin:
    """Keep the original single-row rule. A two-row view needs independent confirmation of the pin."""

    def __init__(self):
        self.previous = None

    def read(self, ui, spec, here, target):
        from tasks.explore.minigames.runner import OCR_MG_INTERACT

        image = ui.device.image
        previous, self.previous = self.previous, None
        rows = OCR_MG_INTERACT.detect_and_ocr(image)
        if len(rows) == 1:
            return stronghold._treasure_row(image, rows=rows)
        if (len(rows) != 2 or getattr(image, 'shape', None) != (720, 1280, 3) or not _isolated(spec, target)
                or not ui._has_nav_context() or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
                or ui.is_flying() or ui.is_mounted() or ui.is_auto_fighting() or stronghold._combat(ui)
                or boss_hp_ratio(image) is not None or boss_active_layer_ratio(image) is not None
                or _protected(ui) or _close_plate(image) or not _level_nest(ui, spec, here, target)):
            return None
        pair = _pin_row(image, rows, spec)
        if pair is None:
            return None
        action, pin = pair
        sample = image[60:600:8, 150:1100:8]
        self.previous = here, action.center, pin.center, pin.ocr_text, sample.copy()
        if (not previous or math.dist(previous[0], here) > .25 or math.dist(previous[1], action.center) > 4.
                or math.dist(previous[2], pin.center) > 4. or previous[3] != pin.ocr_text
                or np.count_nonzero(cv2.absdiff(sample, previous[4]).max(axis=2) > 20) < 8):
            return None
        # _claim still requires two matching actions, the correct local
        # layer and 3/3, 0/1 before the click, then actual treasure progress.
        return WorldInteraction_124.id, action.button
