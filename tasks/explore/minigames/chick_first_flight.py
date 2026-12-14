"""Verify the single high seed before the first horizontal flight on PL10105."""
import math
import time

import cv2
import numpy as np

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_route import _samples
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff
from tasks.map.route.navmesh import WATER_TAG
from tasks.map.route.target import select_targets

FIRST = (185.866, -476.309, 133.484)
START = (183.45, -467.52)
EAST = (186.05, -468.04)
_LIDS = ((186.340, -475.824), (184.916, -474.422), (183.335, -472.819))
_SOUTH = (188.16, -477.87)
_LIFT = (185.50, -476.84)


def _outward(spec, start, end):
    """The northern spawn is already beside Guagua. Every initial step must move away from both bodies."""
    for tag in ('npc', 'qb'):
        objects = spec.objects_by_tag(tag)
        if len(objects) != 1:
            return False
        point = spec.object_world_pos(objects[0])
        if sum((a-c)*(b-a) for a, b, c in zip(start, end, point)) <= 0.:
            return False
    return True


def _floor_lane(ui, spec, start, end, hazards):
    """Only the dry 130m cave floor connects the exit and first seed. Never set height from the 185m roof."""
    if not hazards or not ui.nav_flight_clear_of_gates(spec.plane, start, end):
        return False
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return False
    first = last = None
    for p in (start, *_samples(start, end, .3)):
        if ui.nav_gate_at(spec.plane, p) or any(math.dist(q, p) < 10. for q in hazards):
            return False
        levels = []
        overhead = False
        for t in mesh.candidates(p):
            if not mesh.contains(t, p):
                continue
            y = mesh.height(t, p)
            if not math.isfinite(y) or mesh.tags[t] == WATER_TAG:
                return False
            if 129.75 <= y <= 130.65:
                levels.append(y)
            elif 183. <= y <= 187.:
                overhead = True
            else:
                return False
        if not levels or not overhead or max(levels)-min(levels) > .12:
            return False
        if first is None:
            first = levels[0]
        if last is not None and abs(last-levels[0]) > .22:
            return False
        last = levels[0]
    for a, b, heights in ((start, end, (first, last)), (end, start, (last, first))):
        line = walk.line(a, b)
        if line.water or line.steep or line.is_blocked or not ui.nav_flight_clear_of_gates(spec.plane, a, b):
            return False
        path = mesh.route(a, b, heights=heights, radius=.1)
        if path.status != 'mesh' or path.points != [b] or hasattr(path.points[0], 'kind'):
            return False
    return True


def _clear(ui, image):
    from tasks.explore.minigames.chick import _active

    return (not _protected(ui) and not _close_plate(image) and not enemy_bars(image)
            and not ui.is_field_combat() and not ui.is_auto_fighting() and not ui.is_combo()
            and image is ui.device.image and _active(ui) and not ui.appear(POPUP_CONFIRM))


def _fresh(before, after):
    if (getattr(before, 'shape', None) != (720, 1280, 3) or getattr(after, 'shape', None) != (720, 1280, 3)
            or before.dtype != np.uint8 or after.dtype != np.uint8):
        return False
    sample = np.s_[120:540:6, 240:1060:6]
    return np.count_nonzero(cv2.absdiff(before[sample], after[sample]).max(axis=2) > 20) >= 30


def _leaf(image, *, folded):
    """The upright 75–78px silhouette shortens to 46–57px at the first flying pickup."""
    if getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8:
        return False
    red, green, blue = cv2.split(image[305:550, 490:787].astype(np.int16))
    mask = (green > 136) & (green-red > 27) & (green-blue > 64) & (red-blue > 25) & (red > 77)
    _, labels, stats, centres = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    large = np.flatnonzero(stats[1:, 4] >= 1200) + 1
    if len(large) != 1:
        return False
    idx = large[0]
    x, y, w, h, area = stats[idx].tolist()
    cx, cy = centres[idx]
    light = green[labels == idx]
    if (not 9. <= light.std() <= 17. or not 98 <= x <= 119 or not 87 <= y <= 104
            or not 149 <= cx <= 169 or not 107 <= cy <= 133):
        return False
    bright = np.mean(light > 170)
    if folded:
        return (87 <= w <= 101 and 71 <= h <= 82 and 2100 <= area <= 3950 and .29 <= area/(w*h) <= .55
                and .34 <= bright <= .78)
    return (93 <= w <= 114 and 42 <= h <= 60 and 2220 <= area <= 3530 and .45 <= area/(w*h) <= .73
            and .45 <= bright <= .84)


def _near(fix):
    return (fix is not None and fix.local and fix.plane == 100000 and fix.position is not None
            and fix.camera is not None and 213. <= fix.camera <= 234.
            and fix.similarity >= .89 and fix.inlier >= .60 and math.dist(fix.position, FIRST[:2]) <= .7)


def _two_chests(image):
    """Read only. These rows can be visible even on the transformed HUD."""
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    rows = [r for r in OCR_MG_INTERACT.detect_and_ocr(image) if 292 <= r.center[1] <= 428]
    return len(rows) == 2 and all(r.ocr_text.strip() == '宝箱' and math.dist(r.center, (809, y)) <= 9.
                                  for r, y in zip(sorted(rows, key=lambda r: r.center[1]), (340, 390)))


def _past_lids(start, end):
    return all(math.dist(p, lid) >= 1.10 for p in (start, *_samples(start, end, .10)) for lid in _LIDS)


class FirstFlight:
    """One-use evidence. Never extend the general flight window or the pickup radius."""

    def __init__(self):
        self.started = None
        self.verified = None
        self.detour = False
        self.chest_aim = None
        self.hazards = ()
        self.blocked = False

    def approach(self, ui, spec, prior, fix, before, image, seeds):
        """Only change the approach on the east side of the two solid reward chests."""
        from tasks.explore.minigames.chick_course import _passage

        p = fix.position
        if self.chest_aim is None:
            # At 01:32 the second lid deflected the chick east. Pulses
            # aimed straight at the seed then stopped 2.10m short.
            if not any(all(math.dist(q.position, here) <= .24 for q in (prior, fix))
                       for here in ((187.56, -474.69), (187.70, -475.29))):
                return FIRST[:2]
            if (game_lang() != 'cn' or spec != minigame_spec(10105) or not ui._has_nav_context()
                    or not _fresh(before, image) or not _two_chests(before) or not _two_chests(image)):
                return None
            layout = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz') if o.spawner == 6021410]
            if (len(set(layout)) != 19 or sorted(seeds) != sorted(layout) or any(
                    [spec.object_world_pos(o)[:2] for o in spec.objects_by_tag(f'chest_{i}')] != [point]
                    for i, point in enumerate(_LIDS))):
                return None
            rows = select_targets(spec.plane, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
            self.hazards = tuple(o.position for o in rows if math.dist(o.position, START) <= 30.)
            if (not _past_lids(_SOUTH, _LIFT) or not _passage(ui, spec, _SOUTH, _LIFT)
                    or not _floor_lane(ui, spec, _SOUTH, _LIFT, self.hazards)):
                return None
            self.chest_aim = _SOUTH
            self.detour = True
        if self.chest_aim == _SOUTH and math.dist(p, _SOUTH) <= .85 and _past_lids(p, _LIFT):
            self.chest_aim = _LIFT
        if not .05 <= math.dist(p, self.chest_aim) <= 3.65 or not _past_lids(p, self.chest_aim):
            return None
        return self.chest_aim

    def opening(self, ui, spec, fix, seeds, destination):
        """Only change the route when the northern spawn made the isolated eastern seed nearer."""
        from tasks.explore.minigames.chick_course import FAR, _passage

        if (game_lang() != 'cn' or spec != minigame_spec(10105) or destination != FAR[0]
                or fix.position is None or not math.dist(fix.position, START) <= .22):
            return None
        layout = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz') if o.spawner == 6021410]
        if (len(layout) != len(set(layout)) or len(layout) != 19 or FIRST not in layout
                or sorted(seeds) != sorted(layout) or not ui._has_nav_context() or not fix.local
                or fix.plane != spec.plane or fix.camera is None or not 217. <= fix.camera <= 234.
                or not (fix.similarity >= .89 and fix.inlier >= .60)):
            return False
        rows = select_targets(spec.plane, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
        self.hazards = tuple(o.position for o in rows if math.dist(o.position, START) <= 30.)
        if (not _outward(spec, fix.position, EAST) or not _floor_lane(ui, spec, fix.position, EAST, self.hazards)
                or not _floor_lane(ui, spec, EAST, FIRST[:2], self.hazards)
                or not _passage(ui, spec, EAST, FIRST[:2])):
            return False
        self.detour = True
        return FIRST, [EAST]

    def step(self, ui, spec, prior, fix, before, image, aim):
        from tasks.explore.minigames.chick_course import _passage

        if (not _fresh(before, image) or not all(q.local and q.plane == spec.plane and q.position is not None
                                                and q.camera is not None and 213. <= q.camera <= 234.
                                                and q.similarity >= .89 and q.inlier >= .60 for q in (prior, fix))
                or math.dist(prior.position, fix.position) > .30 or abs(angle_diff(prior.camera, fix.camera)) > 6.):
            return False
        p = fix.position
        if aim == EAST:
            if math.dist(p, START) > 2.7 or not _outward(spec, p, aim):
                return False
        elif self.chest_aim is not None and aim == self.chest_aim:
            if not _passage(ui, spec, p, aim):
                return False
        elif aim != FIRST[:2] or (math.dist(p, aim) > .7 and not _passage(ui, spec, p, aim)):
            return False
        if math.dist(p, aim) <= .01:
            return _floor_lane(ui, spec, p, EAST, self.hazards) and _clear(ui, image)
        return _floor_lane(ui, spec, p, aim, self.hazards) and _clear(ui, image)

    def launch(self, fix, image):
        self.started = self.verified = None
        if _near(fix) and _leaf(image, folded=True):
            self.started = fix.position, fix.camera, time.perf_counter()

    def pickup(self, first, second, before, after):
        """Only called after the normal two readings agree on exactly one new seed."""
        if not self.started or not _near(first) or not _near(second) or not _leaf(after, folded=False):
            return
        pos, camera, stamp = self.started
        if (not .75 <= time.perf_counter()-stamp <= 4. or before is after
                or getattr(before, 'shape', None) != after.shape or before.dtype != after.dtype
                or math.dist(first.position, second.position) > .20
                or any(math.dist(fix.position, pos) > .25 or abs(angle_diff(camera, fix.camera)) > 6.
                       for fix in (first, second))):
            return
        scene = np.s_[325:536:3, 494:790:3]
        if np.count_nonzero(cv2.absdiff(before[scene], after[scene]).max(axis=2) > 20) >= 70:
            self.verified = second.position, second.camera, after[scene].copy(), time.perf_counter()

    def transfer(self, ui, spec, first, second, target, remaining, height):
        """The verified airborne speed applies only to the initial 7.7–8.7m transfer."""
        from tasks.explore.minigames.chick import _active
        from tasks.explore.minigames.chick_course import _passage

        proof, self.verified = self.verified, None
        if (not proof or not self.started or game_lang() != 'cn' or spec != minigame_spec(10105)
                or height != FIRST[2] or not _near(first) or not _near(second)
                or not ui._has_nav_context() or time.perf_counter()-self.started[2] > 5.):
            return False
        layout = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz') if o.spawner == 6021410]
        stack = sorted(p for p in layout if p[:2] == (181.478, -483.498))
        if (len(layout) != 19 or len(set(layout)) != 19 or FIRST not in layout or len(stack) != 3
                or target != stack[-1] or abs(target[2]-height) > .5
                or sorted(remaining) != sorted(p for p in layout if p != FIRST)):
            return False
        p, yaw, view, stamp = proof
        image = ui.device.image
        if (not .12 <= time.perf_counter()-stamp <= 1.4 or math.dist(p, first.position) > .12
                or math.dist(p, second.position) > .20 or abs(angle_diff(second.camera, yaw)) > 6.
                or abs(angle_diff(first.camera, yaw)) > 6.
                or not 7.6 <= math.dist(second.position, target[:2]) <= 8.85
                or not _leaf(image, folded=False) or not _active(ui) or ui.appear(POPUP_CONFIRM)
                or np.count_nonzero(cv2.absdiff(image[325:536:3, 494:790:3], view).max(axis=2) > 20) < 70):
            return False
        if not _passage(ui, spec, second.position, target[:2]) or not _clear(ui, image):
            self.blocked = True
            return None
        return time.perf_counter()-stamp <= 1.4
