"""Verify the PL10191 sprite and follow its 13 flowers on the high island."""
import math
import time

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from module.base.lang import game_lang
from tasks.chest.indicator import chest_indicators
from tasks.explore.minigames import wind_melody as melody
from tasks.explore.minigames.cage_route import _clear_flight, _clear_pad, _floor, _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.dulu import _flank_clearance
from tasks.explore.minigames.wind_chime import _sprite_badge, flowers
from tasks.explore.minigames.wind_contact import _fresh, _quiet, _upper_site, entry_risk
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.keywords import Teleport
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.navmesh import WATER_TAG
from tasks.map.route.target import select_targets

MARKER = (-91.81, 587.85, 245.989)
SPRITE = (-91.53, 587.88, 246.227)
CHEST = (-93.58, 586.25, 246.289)
GUARD = (-94.08, 576.18)
# Stay north of PL11025's airborne group on leg 6. Two small
# corners near (-97.9,595.67) and (-88.8,596) require extra room
# for the stick release before turning toward flowers 10 and 12.
BENDS = {5: (-92.8, 581.5), 9: (-96.6, 596.), 11: (-88., 597.)}


def _layout(spec, start, route):
    if (game_lang() != 'cn' or not spec or spec.id != 10191 or spec.type != 6 or spec.plane != 100000
            or spec != minigame_spec(10191) or spec.pos != MARKER or start != SPRITE
            or not route or len(route) != 13 or flowers(spec) != route):
        return False
    sprite = spec.objects_by_tag('qikbo')
    return (len(sprite) == 1 and sprite[0].spawner == 6021220 and spec.object_world_pos(sprite[0]) == SPRITE
            and [spec.object_world_pos(o) for o in spec.objects_by_spawner(50030)] == [CHEST]
            and [spec.object_world_pos(o) for o in spec.objects_by_tag('flc')] == route)


def _upper(mesh, p):
    """The lower grass and boulders are 142m below the flowers. Reject any third surface."""
    if (mesh is None or mesh.tags is None or mesh.vertex_y is None or not all(map(math.isfinite, p))
            or math.dist(p, MARKER[:2]) > 15.):
        return None
    levels = []
    for t in mesh.candidates(p):
        if not mesh.contains(t, p):
            continue
        y = float(mesh.height(t, p))
        if not math.isfinite(y) or mesh.tags[t] == WATER_TAG:
            return None
        if 101.5 <= y <= 105.:
            continue
        if not 245.6 <= y <= 246.8:
            return None
        levels.append(y)
    if not levels or max(levels) - min(levels) > .35:
        return None
    return levels[0]


def _lane(ui, walk, a, b):
    if not math.dist(a, b) <= 8. or not ui.nav_flight_clear_of_gates(100000, a, b):
        return False
    line = walk.line(a, b)
    if line.water or line.steep or line.is_blocked:
        return False
    levels = []
    for p in (a, *_samples(a, b, .20)):
        y = _upper(walk.mesh, p)
        if (y is None or (levels and abs(y-levels[-1]) > .35)
                or math.dist(p, GUARD) < 4. or ui.nav_gate_at(100000, p)):
            return False
        levels.append(y)
    plan = walk.mesh.route(a, b, heights=(levels[0], levels[-1]), radius=.1)
    return plan.status == 'mesh' and plan.points == [b] and not hasattr(plan.points[0], 'kind')


def _sparkles(image):
    """11:41:21–22: the red tent was above moving gold-green flecks at the sprite's feet."""
    if not _sprite_badge(image):
        return None
    r, g, b = cv2.split(image[240:515, 440:775].astype(np.int16))
    sparks = (r > 182) & (g > 225) & (b < 175) & (g-b >= 82) & (g-r >= 3)
    if not 185 <= sparks.sum() <= 1300 or np.count_nonzero(sparks & (r > 204) & (g > 242)) < 100:
        return None
    stats = cv2.connectedComponentsWithStats(sparks.astype(np.uint8))[2][1:]
    dots = [(x, y) for x, y, w, h, area in stats.tolist() if 2 <= w <= 15 and 2 <= h <= 15 and area >= 8]
    if len(dots) < 10 or np.ptp([x for x, _ in dots]) < 45 or np.ptp([y for _, y in dots]) < 35:
        return None
    return sparks


def _node_floor(ui, walk, node, start, lower):
    """Recheck a missing height only beside node 1000017, after the caller's two stationary fixes."""
    tracked = ui.nav_height_here(start)
    if tracked is not None:
        return abs(tracked-lower) <= 1.25
    # 21:40:03: the leg teleported straight to the node without
    # world_start's second teleport. map_init sets the minimap prior,
    # not a new height. Never reuse the previous leg's elevation.
    fix = ui.minimap.result
    if (node.id != 1000017 or math.dist(node.landing, start) > .3 or fix.position != start
            or not fix.local or fix.plane != 100000 or not (fix.similarity >= .92 and fix.inlier >= .72)
            or not abs(lower-109.59) <= .15 or not ui.nav_flight_clear_of_gates(100000, node.landing, start)):
        return False
    line = walk.line(node.landing, start)
    if line.water or line.steep or line.is_blocked:
        return False
    for p in (node.landing, *_samples(node.landing, start, .08)):
        y = _floor(walk.mesh, p)
        if y is None or not abs(y-lower) <= .08 or ui.nav_gate_at(100000, p):
            return False
    # Use the same dry origin the ordinary controller independently
    # obtains when nav_height_here is unknown. Do not write a height.
    y, _, _ = ui.nav_flight_profile(100000, start, MARKER[:2], MARKER[2])
    return y is not None and abs(y-lower) <= .08


def upper_flight(ui, stop, start):
    """Only check the northern departure supplied by the caller. Never set a position or height."""
    from tasks.combat.field import SPECIAL_KIBO_REFRESH

    spec = minigame_spec(10191)
    node = Teleport.instances.get(1000017)
    if (game_lang() != 'cn' or not spec or spec.forbid_mount or spec.forbid_fly
            or not _layout(spec, SPRITE, flowers(spec)) or not node or node.landing != (-50., 740.)
            or node.arrival_plane_id != 100000 or node.landing_height != 110 or node not in ui.teleports_activated
            or getattr(stop, 'target', None) != spec.to_route_target() or stop.position != MARKER[:2]
            or stop.kind != 'minigame' or start is None or len(start) != 2 or not all(map(math.isfinite, start))
            or math.dist(node.landing, start) > 2. or ui.minimap.plane != spec.plane
            or ui.minimap.position is None or not math.dist(ui.minimap.position, start) <= .35
            or not ui._has_nav_context() or getattr(ui, '_last_fly_lip_target', None)
            or ui.nav_fly_has_stamina is not False or ui.nav_flying or spec.plane not in ui._fly_plane_confirmed_set()
            or not ui.nav_fly_allowed(spec.plane) or not ui.collectible_flight_enabled(spec.plane)
            or not _quiet(ui) or ui.joystick.is_down or ui.is_world_dead() or ui.nav_interrupted()):
        return False
    if (getattr(ui.minimap, 'map', None) is not None
            and time.time() - ui.minimap.position_time >= SPECIAL_KIBO_REFRESH - .15):
        logger.info('T06 pl=10191: stale northern fix before the special kibo check')
        return False
    if entry_risk(ui) or not 193. <= bearing(start, MARKER) <= 197.:
        logger.info('T06 pl=10191: unverified contact or bearing at the northern node')
        return False
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return False
    lower = _floor(mesh, start)
    upper = _upper(mesh, MARKER[:2])
    if (lower is None or not abs(lower-node.landing_height) <= 1. or not _clear_pad(walk, start, lower)
            or not _node_floor(ui, walk, node, start, lower) or upper is None or not abs(upper-246.18) <= .2):
        logger.info(f'T06 pl=10191: unverified departure or landing floor at {start}')
        return False
    if (any(ui.nav_gate_at(spec.plane, p) for p in (start, MARKER[:2], SPRITE[:2]))
            or ui._nav_target_has_roof(spec.plane, start, height=lower)
            or ui._nav_target_has_roof(spec.plane, MARKER[:2], height=MARKER[2], start=start)
            or not _clear_flight(ui, spec.plane, mesh, start, MARKER[:2], MARKER[2])
            or not ui._should_fly_shortcut(start, MARKER[:2], [MARKER[:2]], walk=walk, height=MARKER[2])):
        logger.info('T06 pl=10191: northern flight failed the gate, roof, profile or shortcut check')
        return False
    # From the south the flight crosses within 3.45m of the first
    # PL11025 guard. From the north the closest approach is 11.89m.
    nest = minigame_spec(11025)
    guards = [nest.object_world_pos(o)[:2] for o in nest.objects_by_tag('monster')] if nest else []
    hazards = select_targets(spec.plane, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
    if (GUARD not in guards or len(guards) != 2 or _flank_clearance(start, MARKER[:2], guards) < 11.
            or not hazards):
        return False
    for obj in hazards:
        if _flank_clearance(start, MARKER[:2], [obj.position]) >= 10.:
            continue
        # A known group is below the rock, never allow a new placement
        # there on the approach layer. Keep the 4m horizontal check too.
        if (obj.kind != 'enemy_fixed' or obj.ref != 508 or obj.position != (-92.8, 582.6)
                or not abs(obj.height-103.4) <= .1 or _flank_clearance(start, MARKER[:2], [obj.position]) < 4.
                or not any(mesh.contains(t, obj.position) and mesh.tags[t] != WATER_TAG
                           and abs(mesh.height(t, obj.position)-obj.height) <= .5
                           for t in mesh.candidates(obj.position))):
            return False
    for i in range(24):
        angle = math.tau*i/24
        edge = MARKER[0] + 3.*math.sin(angle), MARKER[1] + 3.*math.cos(angle)
        if not _lane(ui, walk, MARKER[:2], edge):
            return False
    return True


class LedgeMelody(melody.Melody):
    """Use a separate height check only on this board. Keep the ordinary light and chest proofs."""

    def _frame(self):
        ui, image = self.ui, self.ui.device.image
        if (time.monotonic() >= self.deadline or not _quiet(ui) or ui.joystick.is_down
                or ui.is_world_dead() or ui.nav_interrupted() or entry_risk(ui)):
            return None
        hp = ui.hp_ratio()
        if not .45 < hp <= 1. or hp < self.health:
            return None
        self.health = hp
        fix = ui.minimap.update(image, rotation=False)
        p = fix.position
        if (not fix.local or fix.plane != self.spec.plane or p is None or not all(map(math.isfinite, p))
                or not (fix.similarity >= .8 and fix.inlier >= .5) or ui.nav_gate_at(self.spec.plane, p)
                or math.dist(p, GUARD) < 4. or image is not ui.device.image):
            return None
        floor = _upper(self.walk.mesh, p)
        tracked = ui.nav_height_here(p)
        if floor is None or tracked is None or not abs(floor-tracked) <= 1.25:
            return None
        if fix.camera is None or not math.isfinite(fix.camera):
            return False
        view = _fresh(image, self.last)
        if view is None:
            return False
        self.last = view
        return fix

    def confirm_sprite(self, origin):
        previous = None
        for _ in self.ui.loop(skip_first=False, timeout=Timer(5., count=3)):
            fix = self._frame()
            if fix is None:
                return False
            if fix is False:
                continue
            image = self.ui.device.image
            if (math.dist(fix.position, origin) > .35 or math.dist(fix.position, SPRITE[:2]) > 2.45
                    or not _upper_site(self.ui, self.spec, self.walk, SPRITE, fix.position)
                    or chest_indicators(self.ui) or melody._columns(image)):
                return False
            sparks = _sparkles(image)
            if sparks is None:
                previous = None
                continue
            rows = melody._rows(image)
            if (len(rows) != 1 or rows[0].ocr_text != '调查' or rows[0].score < .90
                    or math.dist(rows[0].center, (809, 364)) > 12. or self.ui.device.image is not image):
                return False
            if (previous and math.dist(previous[0].position, fix.position) <= .2
                    and abs(angle_diff(previous[0].camera, fix.camera)) <= 6.
                    and math.dist(previous[1], rows[0].center) <= 5.
                    and np.count_nonzero(sparks ^ previous[2]) >= 130):
                return True
            previous = fix, rows[0].center, sparks
        return False

    def _approach(self, fix, point):
        stops = [*self.path, CHEST]
        if point not in stops:
            return None
        index = stops.index(point)
        start = self.path[index-1][:2] if index else self.origin
        if start is None or math.dist(fix.position, start) > .95:
            return None
        floor = _upper(self.walk.mesh, point[:2])
        if floor is None or not abs(floor-point[2]) <= 1.25:
            return None
        legs = [BENDS[index], point[:2]] if index in BENDS else [point[:2]]
        if not all(_lane(self.ui, self.walk, a, b) for a, b in zip([fix.position, *legs], legs)):
            return None
        for _ in range(20):
            p, goal = fix.position, legs[0]
            gap = math.dist(p, goal)
            if gap <= (.50 if len(legs) > 1 else .95):
                legs.pop(0)
                if not legs:
                    return fix
                continue
            if not _lane(self.ui, self.walk, p, goal) or time.monotonic() >= self.deadline:
                return None
            travel = min(1.6, gap - (.24 if len(legs) > 1 else .45))
            heading = angle_diff(bearing(p, goal), fix.camera + GotoController.CONE_OFFSET)
            walk_pulse(self.ui.device, heading, round(1000 * travel / MotionModel.WALK_SPEED))
            fresh = self._settled(p, travel * 1.45 + .3)
            if (not fresh or math.dist(fresh.position, goal) > gap-.12
                    or not _lane(self.ui, self.walk, p, fresh.position)):
                return None
            fix = fresh
            self.ui.nav_height_track(fix.position)
        return None


def prepare_ledge(ui, spec, start, origin, path):
    """A requested flight altitude alone cannot distinguish the grass below from the high island."""
    if (not _layout(spec, start, path) or origin is None or not all(map(math.isfinite, origin))
            or not ui._has_nav_context() or math.dist(origin, SPRITE[:2]) > 2.45):
        return None
    walk = ui.nav_walk(spec.plane)
    if (getattr(walk, 'mesh', None) is None or _upper(walk.mesh, origin) is None
            or not _upper_site(ui, spec, walk, start, origin)
            or not _lane(ui, walk, origin, path[0][:2])):
        return None
    run = LedgeMelody(ui, spec, walk, path)
    if not run.confirm_sprite(origin) or not run.investigate(origin):
        return None
    return run
