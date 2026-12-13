"""Keep PL20094's upper encounter on its own shelf, away from the lower river camp."""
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


def _walk(ui, spec):
    if (spec != minigame_spec(20094) or spec.plane != 101000 or spec.type != 29
            or not ui._has_nav_context()):
        return None
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.vertex_y is None or mesh.tags is None:
        return None
    return walk


def _upper(mesh, point):
    # 05:12:18: the nearest spawn was only 3m away but its floor
    # was 245.88m. The following encounter reached water at 241.96m.
    if (point is None or not all(map(math.isfinite, point)) or math.dist(point, UPPER) > 8.
            or math.dist(point, RIVER) < 14.):
        return False
    y = _floor(mesh, point)
    return y is not None and abs(y - 268.47) <= 1.25


def _local(ui, walk, fix):
    return (fix.local and fix.plane == 101000 and fix.similarity >= .68 and fix.inlier >= .42
            and _upper(walk.mesh, fix.position) and not ui.nav_gate_at(101000, fix.position))


def _check(ui, walk):
    image = ui.device.image
    if (getattr(image, 'shape', ()) != (720, 1280, 3) or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
            or ui.is_mounted() or ui.is_flying() or boss_hp_ratio(image) is not None
            or boss_active_layer_ratio(image) is not None):
        raise PursuitStopped('unverified upper shelf HUD')
    fix = ui.minimap.update(image, rotation=False)
    if _protected(ui) or _close_plate(image):
        raise PursuitStopped('protected kibo or plate', 'avoid')
    if not _local(ui, walk, fix):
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
            fix = _check(ui, walk)
        except PursuitStopped:
            return False
        sample = ui.device.image[60:600:8, 150:1100:8]
        if view is not None and np.count_nonzero(cv2.absdiff(view, sample).max(axis=2) > 20) < 8:
            continue
        if last is not None and math.dist(fix.position, last) <= .45:
            return True
        last, view = fix.position, sample.copy()
    return False


def _clear(ui, walk, start, end):
    if not ui.nav_flight_clear_of_gates(101000, start, end):
        return False
    line = walk.line(start, end)
    if line.water or line.steep or line.is_blocked:
        return False
    last = _floor(walk.mesh, start)
    for point in _samples(start, end, .35):
        if not _upper(walk.mesh, point):
            return False
        y = _floor(walk.mesh, point)
        if last is None or abs(y - last) > .5:
            return False
        last = y
    return True


def upper_approach(ui, spec, fix, guard):
    if spec.id != 20094 or game_lang() != 'cn':
        return True
    walk = _walk(ui, spec)
    if (walk is None or guard is None or guard[:2] != UPPER or not _local(ui, walk, fix)
            or _protected(ui) or _close_plate(ui.device.image)):
        return False
    return _clear(ui, walk, fix.position, UPPER)


class _Edge:
    def __init__(self, walk):
        self.walk = walk
        self.missing = None

    def hold(self, ui, bars):
        """Consume a fading combo. Never let a missing enemy bar authorise a skill or a search walk."""
        now = time.monotonic()
        fix = _check(ui, self.walk)
        if not bars or not ui.appear(MG_STRONGHOLD_TREASURE):
            ui.control_release()
            if self.missing is None:
                self.missing = now
            elif now - self.missing >= 2.5:
                raise PursuitStopped('no fresh upper guard or objective')
            return True
        self.missing = None
        if math.dist(fix.position, UPPER) > 6.:
            raise PursuitStopped('insufficient room for the next displacement')
        # Match the existing 0.6s field_far_walk heading. Authorise no
        # extra movement and reserve room for the release and coast.
        if all(ENEMY_TOP_BAR_Y < b.y < 300 and b.h <= FAR_BAR_HEIGHT for b in bars):
            if fix.camera is None or not math.isfinite(fix.camera):
                raise PursuitStopped('unknown pursuit heading')
            dx = max(-1., min(1., (bars[0].center[0] - 640) / 320.))
            yaw = math.radians(fix.camera + GotoController.CONE_OFFSET) + math.atan(dx)
            end = fix.position[0] + 5. * math.sin(yaw), fix.position[1] + 5. * math.cos(yaw)
            if not _clear(ui, self.walk, fix.position, end):
                raise PursuitStopped('pursuit would leave the upper road')
        if time.monotonic() - now >= .5:
            ui.control_release()
            return True
        return False


def guard_bout(ui, spec, timeout):
    """Leave other sites unchanged. The normal field controller retains all of its own protections."""
    if spec.id != 20094 or game_lang() != 'cn':
        return ui.field_fight(provoke=False, timeout=timeout, shiny_action='abort')
    walk = _walk(ui, spec)
    if walk is None or getattr(ui, '_mg_camp_pursuit', None) is not None:
        return FAILED
    observer = getattr(ui.minimap, 'observer', None)

    def observe(image, fix):
        if observer is not None:
            observer(image, fix)
        if not _local(ui, walk, fix):
            raise PursuitStopped('guard left the upper shelf')

    ui.minimap.observer = observe
    ui._mg_camp_pursuit = _Edge(walk)
    try:
        _check(ui, walk)
        # A stale combo must not start FieldCombat's idle search after 8s.
        return ui.field_fight(provoke=False, timeout=min(timeout, FIELD_ENGAGE - 1.), shiny_action='abort')
    except PursuitStopped as exc:
        ui.control_release()
        ui.device.screenshot_interval_set()
        logger.info(f'T29 pl=20094: stopping the encounter, {exc}')
        return exc.result
    finally:
        ui.minimap.observer = observer
        ui._mg_camp_pursuit = None
