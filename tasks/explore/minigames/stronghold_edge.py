"""Keep pursuit inside measured T29 guard areas, away from cliffs and adjacent groups."""
import math
import time

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_STRONGHOLD_TREASURE
from module.base.lang import game_lang
from tasks.combat.boss_catch import boss_active_layer_ratio, boss_hp_ratio
from tasks.combat.field import ENEMY_TOP_BAR_Y, FAR_BAR_HEIGHT, FIELD_ENGAGE
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.camp_boundary import PursuitStopped
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController
from tasks.map.world.world import FAILED

UPPER = (675.79, 1321.56)
RIVER = (655.1, 1321.7)  # unrelated fixed group 6034
PLATEAU = (884., 1123.23)
WOLVES = ((657.686, 1080.645), (669.57, 1095.55), (635.69, 1067.11))
WEST_STAND = (637.56, 1068.75, 273.24)
SITES = {20094: (UPPER,), 20093: (PLATEAU,), 20091: WOLVES}


def _walk(ui, spec):
    if (spec.id not in SITES or spec != minigame_spec(spec.id) or spec.plane != 101000 or spec.type != 29
            or not ui._has_nav_context()):
        return None
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.vertex_y is None or mesh.tags is None:
        return None
    return walk


def _upper(mesh, point, pid):
    if point is None or not all(map(math.isfinite, point)):
        return False
    y = _floor(mesh, point)
    if y is None:
        return False
    if pid == 20091:
        # 05:16:49: the HUD still showed the nest at 31m from the
        # closest guard but only 3m from group 6030. Its patrol and
        # alert radii are 6m and 8m. Never steer through that group.
        near = min(math.dist(point, spawn) for spawn in WOLVES)
        return (near <= 14. and 271.9 <= y <= 277.6
                and math.dist(point, (681.9, 1065.8)) >= max(14., near + 5.))
    if pid == 20093:
        # The first encounter crossed the east rim from 214.59m to
        # 186.56m, 4.14m from group 6029 (6m patrol + 4m alert).
        return (math.dist(point, PLATEAU) <= 8. and abs(y - 214.66) <= 1.25
                and math.dist(point, (900.2, 1121.9)) >= 10.)
    # PL20094: the nearest spawn was only 3m away but its floor
    # was 245.88m. The following encounter reached water at 241.96m.
    return (pid == 20094 and math.dist(point, UPPER) <= 8. and math.dist(point, RIVER) >= 14.
            and abs(y - 268.47) <= 1.25)


def _local(ui, walk, fix, pid):
    return (fix.local and fix.plane == 101000 and fix.similarity >= .68 and fix.inlier >= .42
            and _upper(walk.mesh, fix.position, pid) and not ui.nav_gate_at(101000, fix.position))


def _check(ui, walk, pid):
    image = ui.device.image
    if (getattr(image, 'shape', ()) != (720, 1280, 3) or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
            or ui.is_mounted() or ui.is_flying() or boss_hp_ratio(image) is not None
            or boss_active_layer_ratio(image) is not None):
        raise PursuitStopped('unverified upper shelf HUD')
    fix = ui.minimap.update(image, rotation=False)
    if _protected(ui) or _close_plate(image):
        raise PursuitStopped('protected kibo or plate', 'avoid')
    if not _local(ui, walk, fix, pid):
        raise PursuitStopped('outside the upper shelf')
    return fix


def upper_arrival(ui, spec):
    """Reacquire the actual upper layer before the first movement, even when the objective is hidden."""
    walk = _walk(ui, spec)
    if walk is None or game_lang() != 'cn':
        return False
    last = view = None
    for _ in ui.loop(skip_first=False, timeout=Timer(5., count=3)):
        try:
            fix = _check(ui, walk, spec.id)
        except PursuitStopped:
            return False
        sample = ui.device.image[60:600:8, 150:1100:8]
        if view is not None and np.count_nonzero(cv2.absdiff(view, sample).max(axis=2) > 20) < 8:
            continue
        if last is not None and math.dist(fix.position, last) <= .45:
            return True
        last, view = fix.position, sample.copy()
    return False


def _clear(ui, walk, start, end, pid):
    if not ui.nav_flight_clear_of_gates(101000, start, end):
        return False
    line = walk.line(start, end)
    if line.water or line.steep or line.is_blocked:
        return False
    last = _floor(walk.mesh, start)
    for point in _samples(start, end, .35):
        if not _upper(walk.mesh, point, pid):
            return False
        y = _floor(walk.mesh, point)
        if last is None or abs(y - last) > .5:
            return False
        last = y
    return True


def guard_destination(spec, guard):
    """Keep the original group as the objective. Only its walking destination changes."""
    if (spec.id == 20091 and game_lang() == 'cn' and spec == minigame_spec(20091)
            and guard == (*WOLVES[2], 274.077)):
        return WEST_STAND, .4
    return guard, 3.


def _wolf_path(ui, walk, here, goal, radius):
    # The west spawn projects onto a 285.23m roof. At WEST_STAND the
    # ground is 273.24m, 2.49m horizontally from the original guard.
    start = _floor(walk.mesh, here)
    end = _floor(walk.mesh, goal[:2])
    tracked = ui.nav_height_here(here)
    if (start is None or end is None or abs(end - goal[2]) > 1.
            or (tracked is not None and not abs(start - tracked) <= 1.25)
            or ui.nav_gate_at(101000, goal[:2]) or not _upper(walk.mesh, goal[:2], 20091)):
        return False
    if goal == WEST_STAND:
        # A .55m stopping circle at (637.49,1068.61) touched the
        # roof cutout at seven of 24 points. Require a clear rim too.
        for i in range(24):
            theta = math.tau * i / 24
            rim = goal[0] + radius * math.sin(theta), goal[1] + radius * math.cos(theta)
            y = _floor(walk.mesh, rim)
            if (y is None or abs(y - end) > .25 or ui.nav_gate_at(101000, rim)
                    or not _clear(ui, walk, goal[:2], rim, 20091)):
                return False
    if math.dist(here, goal[:2]) <= radius:
        return _clear(ui, walk, here, goal[:2], 20091)
    plan = walk.plan(here, goal[:2], radius=radius, heights=(start, end))
    if (plan.status not in ('straight', 'mesh') or not plan.points or plan.points[-1] != goal[:2]
            or walk.length(here, plan.points) > math.dist(here, goal[:2]) + 6.):
        return False
    for point in plan.points:
        if hasattr(point, 'kind') or not _clear(ui, walk, here, point, 20091):
            return False
        here = point
    return True


def upper_approach(ui, spec, fix, guard):
    if spec.id not in SITES or game_lang() != 'cn':
        return True
    walk = _walk(ui, spec)
    if (walk is None or guard is None or guard[:2] not in SITES[spec.id] or not _local(ui, walk, fix, spec.id)
            or guard not in [spec.object_world_pos(o) for o in spec.objects_by_tag('monster')]
            or _protected(ui) or _close_plate(ui.device.image)):
        return False
    if spec.id == 20091:
        return _wolf_path(ui, walk, fix.position, *guard_destination(spec, guard))
    return _clear(ui, walk, fix.position, guard[:2], spec.id)


class _Edge:
    def __init__(self, walk, pid):
        self.walk = walk
        self.pid = pid
        self.missing = None

    def hold(self, ui, bars):
        """Consume a fading combo. Never let a missing enemy bar authorise a skill or a search walk."""
        now = time.monotonic()
        fix = _check(ui, self.walk, self.pid)
        if not bars or not ui.appear(MG_STRONGHOLD_TREASURE):
            ui.control_release()
            if self.missing is None:
                self.missing = now
            elif now - self.missing >= 2.5:
                raise PursuitStopped('no fresh upper guard or objective')
            return True
        self.missing = None
        if min(math.dist(fix.position, p) for p in SITES[self.pid]) > (10. if self.pid == 20091 else 6.):
            raise PursuitStopped('insufficient room for the next displacement')
        # Match the existing 0.6s field_far_walk heading. Authorise no
        # extra movement and reserve room for the release and coast.
        if all(ENEMY_TOP_BAR_Y < b.y < 300 and b.h <= FAR_BAR_HEIGHT for b in bars):
            if fix.camera is None or not math.isfinite(fix.camera):
                raise PursuitStopped('unknown pursuit heading')
            dx = max(-1., min(1., (bars[0].center[0] - 640) / 320.))
            yaw = math.radians(fix.camera + GotoController.CONE_OFFSET) + math.atan(dx)
            end = fix.position[0] + 5. * math.sin(yaw), fix.position[1] + 5. * math.cos(yaw)
            if not _clear(ui, self.walk, fix.position, end, self.pid):
                raise PursuitStopped('pursuit would leave the upper road')
        if time.monotonic() - now >= .5:
            ui.control_release()
            return True
        return False


def guard_bout(ui, spec, timeout):
    """Leave other sites unchanged. The normal field controller retains all of its own protections."""
    if spec.id not in SITES or game_lang() != 'cn':
        return ui.field_fight(provoke=False, timeout=timeout, shiny_action='abort')
    walk = _walk(ui, spec)
    if walk is None or getattr(ui, '_mg_camp_pursuit', None) is not None:
        return FAILED
    observer = getattr(ui.minimap, 'observer', None)

    def observe(image, fix):
        if observer is not None:
            observer(image, fix)
        if not _local(ui, walk, fix, spec.id):
            raise PursuitStopped('guard left the upper shelf')

    ui.minimap.observer = observe
    ui._mg_camp_pursuit = _Edge(walk, spec.id)
    try:
        _check(ui, walk, spec.id)
        # A stale combo must not start FieldCombat's idle search after 8s.
        # On PL20091 and PL20093 a live encounter on the current cached
        # screenshot can keep its existing time allowance under the guard.
        if (spec.id == 20094 or not ui.device.has_cached_screenshot()
                or not (ui.is_field_combat() or ui.is_combo())):
            timeout = min(timeout, FIELD_ENGAGE - 1.)
        return ui.field_fight(provoke=False, timeout=timeout, shiny_action='abort')
    except PursuitStopped as exc:
        ui.control_release()
        ui.device.screenshot_interval_set()
        logger.info(f'T29 pl={spec.id}: stopping the encounter, {exc}')
        return exc.result
    finally:
        ui.minimap.observer = observer
        ui._mg_camp_pursuit = None
