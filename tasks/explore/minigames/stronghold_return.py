"""Cross the mapped PL11020 gap from the post-fight ledge. Never interact here."""
import math
import time

import cv2
import numpy as np
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.combat.boss_catch import boss_active_layer_ratio, boss_hp_ratio
from tasks.explore.minigames import stronghold
from tasks.explore.minigames.cage_route import _samples
from tasks.explore.minigames.camp_boundary import PursuitStopped
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.stronghold_ledge import _linked_walk
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.navmesh import WATER_TAG
from tasks.map.world.world import FAILED, SKIP

START = (122.85, -363.66)
_NEST = (119.863, -358.194, 173.832)
_EGG = (118.8, -357.6)


def _surface(mesh, p, bank):
    if bank:
        y = stronghold._dry_height(mesh, p)
        return y if y is not None and 174.1 <= y <= 174.7 else None
    # The upper walk starts on one dry layer. At the lip there is also
    # a floor 20 m below it. Never follow that lower layer into the gap.
    upper = [(y, mesh.tags[t]) for t in mesh.candidates(p)
             if mesh.contains(t, p) and (y := mesh.height(t, p)) > 154.]
    if not upper or any(tag == WATER_TAG or not 173. <= y <= 173.6 for y, tag in upper):
        return None
    return upper[0][0]


def _clear(ui, p):
    return (all(map(math.isfinite, p)) and math.dist(p, _EGG) > 1.3
            and math.dist(p, (124.8, -362.)) >= 2.4 and math.dist(p, (127.1, -363.7)) >= 4.
            and not ui.nav_gate_at(100000, p))


def _leg(ui, walk, start, end, bank):
    line = walk.line(start, end)
    if line.water or line.steep or line.is_blocked or not ui.nav_flight_clear_of_gates(100000, start, end):
        return False
    previous = None
    for p in (start, *_samples(start, end, .15)):
        y = _surface(walk.mesh, p, bank)
        if not _clear(ui, p) or y is None or (previous is not None and abs(y - previous) > .3):
            return False
        previous = y
    return True


def _stop(ui, deadline):
    image = ui.device.image
    if (time.monotonic() >= deadline or getattr(image, 'shape', None) != (720, 1280, 3)
            or not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_mounted() or ui.is_flying()
            or ui.nav_flying or ui.nav_riding or ui.is_auto_fighting() or stronghold._combat(ui)
            or ui.is_field_locked_on() or not ui.is_hp_bar() or ui.hp_ratio() != 1.
            or boss_hp_ratio(image) is not None or boss_active_layer_ratio(image) is not None):
        return FAILED
    if _protected(ui) or _close_plate(image):
        return SKIP
    return None


def _local(ui, fix):
    return (fix.plane == 100000 and fix.local and fix.position is not None and fix.camera is not None
            and math.isfinite(fix.camera) and fix.similarity >= .68 and fix.inlier >= .42 and _clear(ui, fix.position))


def _pair(ui, spec, mesh, anchor, radius, bank, deadline):
    previous = None
    for _ in ui.loop(skip_first=False, timeout=5.):
        image = ui.device.image
        if getattr(image, 'shape', None) != (720, 1280, 3):
            return FAILED
        fix = ui.minimap.update(image, rotation=False)
        stop = _stop(ui, deadline)
        if stop:
            return stop
        p = fix.position
        if not _local(ui, fix) or math.dist(anchor, p) > radius:
            return FAILED
        y = _surface(mesh, p, bank)
        tracked = ui.nav_height_here(p)
        if (y is None or tracked is None or not abs(y - tracked) <= .6
                or stronghold._objectives(ui, spec, 1) != (1, 0) or ui.device.image is not image):
            return FAILED
        view = image[120:540:8, 240:1060:8]
        if (previous and math.dist(p, previous[0]) <= .25 and abs(angle_diff(fix.camera, previous[1])) < 8.
                and np.count_nonzero(cv2.absdiff(view, previous[2]).max(axis=2) > 20) >= 8):
            return fix if time.monotonic() < deadline else FAILED
        previous = p, fix.camera, view.copy()
    return FAILED


def _steps(ui, spec, walk, fix, dest, bank, deadline):
    # Queue each release before the next screenshot. An ordinary nudge
    # across this short gap stalled at (121.56, -360.50), over no floor.
    for step in range(5):
        p = fix.position
        gap = math.dist(p, dest)
        if not _leg(ui, walk, p, dest, bank) or time.monotonic() >= deadline:
            return FAILED
        if gap <= (.48 if bank else .8):
            return fix
        if step >= 4 or gap > (2.1 if bank else 3.):
            return FAILED
        duration = min(680, round((gap - (.22 if bank else .5)) * 1000 / MotionModel.WALK_SPEED))
        walk_pulse(ui.device, bearing(p, dest) - fix.camera - GotoController.CONE_OFFSET, duration)
        ui._mg_settle(.45)
        fix = _pair(ui, spec, walk.mesh, p, 1.45, bank, deadline)
        if isinstance(fix, str):
            return fix
        if math.dist(fix.position, dest) >= gap - .08 or not _leg(ui, walk, p, fix.position, bank):
            return FAILED


def _cross(ui, lip, bank, deadline):
    observer = ui.minimap.observer

    def observe(image, fix):
        if observer is not None:
            observer(image, fix)
        if (image is not ui.device.image or not _local(ui, fix)
                or math.dist(fix.position, lip) + math.dist(fix.position, bank) > math.dist(lip, bank) + 2.2):
            raise PursuitStopped('outside jump')
        stopped = _stop(ui, deadline)
        if stopped:
            raise PursuitStopped('interrupted jump', stopped)

    ui.minimap.observer = observe
    try:
        return ui.nav_link('jump', lip, bank)
    except PursuitStopped as exc:
        return exc.result
    finally:
        ui.minimap.observer = observer
        ui.joystick.release()


def check_landing(ui):
    """Keep the original claim on dry ground, clear of the egg and any new encounters."""
    stopped = _stop(ui, math.inf)
    if stopped:
        return stopped
    fix = ui.minimap.update(ui.device.image, rotation=False)
    mesh = getattr(ui.nav_walk(100000), 'mesh', None)
    if (mesh is None or mesh.tags is None or mesh.vertex_y is None or not _local(ui, fix)
            or _surface(mesh, fix.position, True) is None):
        return FAILED
    return None


def nest_jump_return(ui, spec, fix, target, point, obstacles, groups):
    """Use one verified link, then hand the original nest back to the normal two-read claim."""
    if spec.id != 11020 or game_lang() != 'cn' or math.dist(fix.position, START) > .45:
        return None
    if (spec.plane != 100000 or spec != minigame_spec(11020) or groups != 1 or target != _NEST
            or obstacles != [(_EGG, 1.3)] or point != stronghold.approach_point(target, obstacles)
            or not ui._has_nav_context() or not _local(ui, fix)):
        return FAILED
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return FAILED
    deadline = time.monotonic() + 38.
    start = _pair(ui, spec, mesh, START, .45, False, deadline)
    if isinstance(start, str):
        return start
    y = stronghold._dry_height(mesh, start.position)
    if y is None or math.dist(start.position, fix.position) > .3:
        return FAILED
    link = _linked_walk(ui, spec, walk, y, point, obstacles, start=start.position)
    if not link:
        return FAILED
    lip, bank = link
    if (not _leg(ui, walk, bank, point[:2], True)
            or not all(_clear(ui, p) for p in _samples(lip, bank, .15))):
        return FAILED
    logger.info(f'T29 pl=11020: approach nest via the jump from {lip} to {bank}')
    takeoff = _steps(ui, spec, walk, start, lip, False, deadline)
    if isinstance(takeoff, str):
        return takeoff
    if not ui.nav_flight_clear_of_gates(spec.plane, takeoff.position, bank):
        return FAILED
    crossing = _cross(ui, lip, bank, deadline)
    if crossing != 'over':
        return SKIP if crossing == SKIP else FAILED
    landed = _pair(ui, spec, mesh, bank, 1.15, True, deadline)
    if isinstance(landed, str):
        return landed
    # A little overshoot can already put us within the safe action
    # radius. Never issue another movement in that case.
    if stronghold._position(ui, spec, target, obstacles) is not None:
        return 'arrive'
    end = _steps(ui, spec, walk, landed, point[:2], True, deadline)
    if isinstance(end, str):
        return end
    return 'arrive' if stronghold._position(ui, spec, target, obstacles) is not None else FAILED
