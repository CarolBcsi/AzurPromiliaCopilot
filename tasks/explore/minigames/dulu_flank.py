"""Brake at PL12054's western flank, before turning towards the first rear position."""
import math
import time

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from module.device.control import TouchBuilder
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames import dulu
from tasks.explore.minigames.cage_route import _floor
from tasks.explore.minigames.camp_chest import _saddle_colour
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.herd_route import _dry_lane
from tasks.map.control.joystick import CONTACT_JOYSTICK, JOYSTICK_CENTER, RADIUS_RUN, angle_to_point, walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import angle_diff, bearing

FIRST = (-2.984, -509.985, 121.533)
SECOND = (-8.39, -481.398, 123.052)
THIRD = (8.448, -509.83, 122.394)
PEN = (2.153, -492.812, 123.141)
FLANK = (-12.7, -509.4)
START = (-1.42, -495.14)
REAR = (-5.85, -519.57)
ANIMALS = (FIRST[:2], SECOND[:2], THIRD[:2])


def layout(spec, spawn, pen):
    if (game_lang() != 'cn' or not spec or spec.id != 12054 or spec.plane != 100000 or spec.type != 26
            or spec != minigame_spec(12054) or spawn != FIRST or pen != PEN):
        return False
    animals = [spec.object_world_pos(o) for o in spec.objects_by_tag('qibo') if o.spawner == 112]
    return (sorted(animals) == sorted((FIRST, SECOND, THIRD))
            and [spec.object_world_pos(o) for o in spec.objects_by_tag('trigger')] == [PEN])


class HerdView:
    """A cancelled observation ends the local manoeuvre without combat or an automatic replan."""

    def __init__(self, ui, walk, budget, seconds):
        self.ui = ui
        self.walk = walk
        self.budget = budget
        self.deadline = time.monotonic() + seconds
        self.previous = None
        self.hp = 0.

    def expired(self):
        return self.budget.reached() or time.monotonic() >= self.deadline

    def frame(self, *, relock=False):
        ui = self.ui
        image = ui.device.image
        if (self.expired() or getattr(image, 'shape', None) != (720, 1280, 3)
                or not ui.is_in_main() or not dulu.escort_hud(ui) or ui.appear(POPUP_CONFIRM)
                or ui.is_mounted() or ui.is_flying() or ui.is_field_combat() or ui.is_auto_fighting()
                or ui.is_field_locked_on() or ui.is_combo() or enemy_bars(image)
                or _saddle_colour(image) != 'white' or ui.joystick.is_down or not ui.is_hp_bar()):
            return None
        hp = ui.hp_ratio()
        if not .45 < hp <= 1. or hp < self.hp:
            return None
        self.hp = hp
        fix = ui.minimap.update(image, rotation=False)
        p = fix.position
        if fix.plane != 100000 or _protected(ui) or _close_plate(image):
            return None
        # The dialogue outlasts the local minimap prediction. Wait in
        # place for two new local fixes after the initial global search.
        if relock and (not fix.local or p is None or fix.camera is None):
            return False
        if (not fix.local or p is None or fix.camera is None
                or not all(map(math.isfinite, (*p, fix.camera))) or not (fix.similarity >= .68 and fix.inlier >= .42)
                or ui.nav_gate_at(100000, p)
                or _floor(self.walk.mesh, p) is None):
            return None
        return fix

    def fresh(self):
        sample = self.ui.device.image[120:540:8, 240:1060:8]
        if self.previous is not None and np.count_nonzero(cv2.absdiff(self.previous, sample).max(axis=2) > 20) < 8:
            return False
        self.previous = sample.copy()
        return True


def _safe_pad(ui, walk, centre, props):
    height = _floor(walk.mesh, centre)
    if height is None:
        return False
    for i in range(16):
        angle = math.tau * i / 16
        rim = centre[0] + 1.5 * math.sin(angle), centre[1] + 1.5 * math.cos(angle)
        if (not _dry_lane(ui, walk, centre, rim)
                or abs(_floor(walk.mesh, rim) - height) > 1.
                or dulu._flank_clearance(centre, rim, ANIMALS) < 6.75
                or dulu._flank_clearance(centre, rim, props) < 1.65):
            return False
    return True


def _path(view, a, b, props):
    return dulu._rear_lane(view.ui, view.walk, a, b, props, ANIMALS, 1.5)


def _pair(view, props, start=None, end=None, limit=None):
    from tasks.explore.minigames.escort import _herd_count

    prior = None
    for _ in view.ui.loop(skip_first=False, timeout=Timer(4., count=3)):
        fix = view.frame(relock=start is None)
        if fix is None:
            return None
        if fix is False:
            prior = None
            continue
        here = fix.position
        if (min(math.dist(here, p) for p in ANIMALS) < 6.75 or min(math.dist(here, p) for p in props) < 1.65):
            return None
        if start is None:
            if math.dist(here, START) > .85:
                return None
        else:
            delta = math.dist(here, start)
            gap = math.dist(start, end)
            if delta > limit or math.dist(here, end) > gap + .25:
                return None
            if (not _dry_lane(view.ui, view.walk, start, here)
                    or dulu._flank_clearance(start, here, ANIMALS) < 6.75
                    or dulu._flank_clearance(start, here, props) < 1.65):
                return None
            if math.dist(here, end) > gap - .35:
                prior = None
                continue
        if not view.fresh():
            continue
        if (prior and math.dist(prior.position, here) <= .3 and abs(angle_diff(prior.camera, fix.camera)) < 6.):
            if _herd_count(view.ui, 3) != 0 or view.expired():
                return None
            return fix
        prior = fix
    return None


def _run(ui, heading, gap):
    # The ordinary sprint coasted past the turn into water. Queue
    # release before waiting for a frame. No jump, dash or detour.
    if gap < 2.7:
        walk_pulse(ui.device, heading, min(950, round(1000 * (gap - .85) / MotionModel.WALK_SPEED)))
        return
    touch = TouchBuilder(ui.device, contact=CONTACT_JOYSTICK)
    touch.down(*JOYSTICK_CENTER).commit().wait(30)
    for scale in (.35, .7, 1.):
        touch.move(*angle_to_point(heading, scale * RADIUS_RUN)).commit().wait(15)
    travel = min(3.9, gap - 1.65)
    touch.wait(round(1000 * travel / MotionModel.RUN_SPEED)).up().commit().send()
    ui.device.stuck_record_clear()


def _leg(view, fix, end, props):
    ui, walk = view.ui, view.walk
    for _ in range(7):
        here = fix.position
        gap = math.dist(here, end)
        if gap <= 1.5:
            return fix
        limit = min(6., gap + .95)
        extended = tuple(a + (b - a) * limit / gap for a, b in zip(here, end))
        if (not _path(view, here, end, props) or not _dry_lane(ui, walk, here, extended)
                or dulu._flank_clearance(here, extended, ANIMALS) < 6.75
                or dulu._flank_clearance(here, extended, props) < 1.65 or view.expired()):
            return None
        logger.info(f'T26 pl=12054: measured run from {here} towards {end}')
        _run(ui, bearing(here, end) - fix.camera - GotoController.CONE_OFFSET, gap)
        fix = _pair(view, props, here, end, limit)
        if fix is None:
            return None
    return fix if math.dist(fix.position, end) <= 1.5 else None


def approach_first(ui, spec, animal, pen, props, side, behind, budget):
    """None leaves unrelated routes untouched. A failed check ends this approach."""
    if (not layout(spec, animal, pen) or not ui._has_nav_context() or ui.minimap.plane != spec.plane
            or ui.minimap.position is None or math.dist(ui.minimap.position, START) > .85
            or math.dist(side[:2], (-12.565, -507.119)) > .05 or math.dist(behind[:2], REAR) > .05):
        return None
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if (not props or list(props) != [spec.object_world_pos(o)[:2] for o in spec.objects_by_spawner(6040750, 6021850)]
            or mesh is None or mesh.tags is None or mesh.vertex_y is None):
        return False
    view = HerdView(ui, walk, budget, 42.)
    end = behind[:2]
    if (not _safe_pad(ui, walk, FLANK, props) or not _safe_pad(ui, walk, end, props)
            or not _path(view, FLANK, end, props)):
        return False
    with ui.joystick:
        first = _pair(view, props)
        if not first:
            return False
        stopped = _leg(view, first, FLANK, props)
        if not stopped or not _path(view, stopped.position, end, props):
            return False
        arrived = _leg(view, stopped, end, props)
        if not arrived or view.expired():
            return False
        ui.map_camera = (arrived.camera + GotoController.CONE_OFFSET) % 360.
        ui.nav_height_set(_floor(mesh, arrived.position), arrived.position)
        return True
