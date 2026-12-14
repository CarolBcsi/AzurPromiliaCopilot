"""PL20237: finish the northern detour without investigating the intervening fire."""
import math
import time

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK, MG_SUBMAP_RESTART
from module.base.lang import game_lang
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec, solve_t09_pillar_toggles
from tasks.explore.minigames.fire_approach import _clear_approach
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import angle_diff, bearing

NORTH_STOP = (282., 619.76)
STANCE = (284., 620.)
DRIFT = (284.66, 620.47)


def safe_third_read(ui):
    """Keep the original flight, wild Kibo and HUD vetoes through both final prompt reads."""
    image = ui.device.image
    return (getattr(image, 'shape', None) == (720, 1280, 3) and ui.is_in_main() and not ui.appear(POPUP_CONFIRM)
            and ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.78) and ui.appear(MG_SUBMAP_RESTART, similarity=.78)
            and not ui.is_flying() and not ui.is_mounted() and not ui.is_field_combat() and not ui.is_combo()
            and not ui.is_auto_fighting() and not ui.is_field_locked_on() and not enemy_bars(image)
            and not _protected(ui) and not _close_plate(image) and ui.is_hp_bar() and .98 <= ui.hp_ratio() <= 1.)


def face_third(ui, spec, walk, node):
    """PL20237: the last half metre of drift hid 调查. Turn once and require a new prompt."""
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    if (game_lang() != 'cn' or spec != minigame_spec(20237) or node.idx != 3 or node.spawner != 6021522
            or not ui._has_nav_context() or not walk or walk.plane != spec.plane or ui.minimap.position is None
            or math.dist(ui.minimap.position, DRIFT) > .25):
        return None
    plan = solve_t09_pillar_toggles(spec)
    if not plan or [o.idx for o in plan] != [0, 1, 3] or node != plan[-1]:
        return False
    target = spec.object_world_pos(node)
    others = [spec.object_world_pos(o)[:2] for o in spec.objects_by_tag('sz') if o != node]
    previous = last_view = origin = None
    for _ in ui.loop(skip_first=False, timeout=Timer(8., count=4)):
        if not safe_third_read(ui):
            return False
        image = ui.device.image
        fix = ui.minimap.update(image, rotation=True)
        p = fix.position
        if (not fix.local or fix.plane != spec.plane or p is None or fix.rotation is None or fix.camera is None
                or not all(map(math.isfinite, (*p, fix.rotation, fix.camera)))
                or not (fix.similarity >= .86 and fix.inlier >= .5) or ui.nav_height_here(p) is None
                or ui.nav_gate_at(spec.plane, p) or ui.nav_gate_at(spec.plane, target[:2])
                or not _clear_approach(ui, spec, walk, p, target, others) or _protected(ui) or _close_plate(image)
                or not .55 <= math.dist(p, target[:2]) <= 1.25 or any(math.dist(q, p) < 2. for q in others)):
            return False
        sample = image[120:540:8, 240:1060:8]
        if last_view is not None and np.count_nonzero(cv2.absdiff(sample, last_view).max(axis=2) > 20) < 8:
            continue
        last_view = sample.copy()
        stable = (previous and math.dist(previous.position, p) <= .15
                  and abs(angle_diff(previous.rotation, fix.rotation)) < 10.
                  and abs(angle_diff(previous.camera, fix.camera)) < 7.)
        previous = fix
        direction = bearing(p, target)
        error = abs(angle_diff(fix.rotation, direction))
        if origin is not None:
            if math.dist(p, origin) > .42:
                return False
            if stable and error <= 35.:
                return True
            continue
        if (math.dist(p, DRIFT) > .25 or not 50. <= error <= 106. or not 40 <= fix.rotation <= 95
                or abs(angle_diff(fix.camera, 6.)) > 16. or not .9 <= math.dist(p, target[:2]) <= 1.2):
            return False
        # A skill icon at y=473 is outside the interaction list.
        if any(300 <= row.center[1] <= 428 for row in OCR_MG_INTERACT.detect_and_ocr(image)):
            return False
        if stable and safe_third_read(ui):
            logger.info(f'T09 pl=20237: face the final fire at {direction:.0f}° after coasting to {p}')
            walk_pulse(ui.device, direction - fix.camera - GotoController.CONE_OFFSET, 125)
            origin, previous = p, None
    return False


def _north_path(ui, spec, walk, start, end, fires):
    """The north shelf is level. The pass through bowl 2 and the lower southeast side are not alternatives."""
    y = _floor(walk.mesh, start)
    if y is None or not abs(y - fires[3][2]) <= .4 or ui.nav_gate_at(spec.plane, start):
        return False
    if not _clear_approach(ui, spec, walk, start, (*end, fires[3][2]), [p[:2] for p in fires]):
        return False
    for p in (start, *_samples(start, end, .15)):
        if (not 619.25 <= p[1] <= 620.4 or ui.nav_gate_at(spec.plane, p)
                or math.dist(p, fires[2][:2]) < 2. or math.dist(p, fires[3][:2]) < 1.):
            return False
    path = walk.mesh.route(start, end, heights=(y, fires[3][2]), radius=.25)
    return path.status == 'mesh' and path.points == [end] and not hasattr(path.points[0], 'kind')


def reach_third(ui, spec, walk, here, flank, node):
    """Only invoked after fresh investigations 0 and 1 and a failed approach to the north flank.

    Verify the overshoot, then walk to the west side of bowl 3. The caller must
    independently read the investigation twice. No interaction is sent here.
    """
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    if (game_lang() != 'cn' or spec.id != 20237 or spec.type != 9 or spec.plane != 101000
            or spec != minigame_spec(20237) or not ui._has_nav_context() or not walk or walk.plane != spec.plane
            or here is None or flank is None or ui.minimap.position is None
            or math.dist(here, (281.27, 614.6)) > .45 or math.dist(flank[:2], (281.55, 618.51)) > .45
            or math.dist(ui.minimap.position, NORTH_STOP) > .5):
        return False
    plan = solve_t09_pillar_toggles(spec)
    bowls = spec.objects_by_tag('sz')
    if (not plan or [o.idx for o in plan] != [0, 1, 3] or node != plan[2] or len(bowls) != 5
            or [o.idx for o in bowls] != list(range(5)) or any(o.spawner != 6021522 for o in bowls)):
        return False
    fires = [spec.object_world_pos(o) for o in bowls]
    target = fires[3]
    mesh = getattr(walk, 'mesh', None)
    if (mesh is None or mesh.tags is None or mesh.vertex_y is None or abs(flank[2] - target[2]) > .1
            or ui.nav_gate_at(spec.plane, flank[:2]) or ui.nav_gate_at(spec.plane, target[:2])
            or not ui.nav_flight_clear_of_gates(spec.plane, flank[:2], NORTH_STOP)):
        return False
    previous = anchor = last = None
    steps = 0
    deadline = time.monotonic() + 22.
    for _ in ui.loop(skip_first=False, timeout=Timer(22., count=3)):
        if time.monotonic() >= deadline or not safe_third_read(ui):
            return False
        image = ui.device.image
        fix = ui.minimap.update(image, rotation=True)
        p = fix.position
        if (not fix.local or fix.plane != spec.plane or p is None or not all(map(math.isfinite, p))
                or fix.camera is None or not (math.isfinite(fix.camera) and fix.similarity >= .68 and fix.inlier >= .42)
                or ui.nav_gate_at(spec.plane, p) or _protected(ui) or _close_plate(image)):
            return False
        tracked = ui.nav_height_here(p)
        y = _floor(mesh, p)
        if (tracked is None or y is None or not (abs(y - tracked) <= .8 and abs(y - target[2]) <= .4)
                or not 619.25 <= p[1] <= 620.4 or math.dist(p, fires[2][:2]) < 2.
                or math.dist(p, target[:2]) < .95):
            return False
        if not steps:
            if not (math.dist(p, NORTH_STOP) <= .4 and 1. < math.dist(p, flank[:2]) <= 1.65):
                return False
        elif anchor is not None:
            gain = math.dist(anchor, STANCE) - math.dist(p, STANCE)
            if (gain < -.10 or math.dist(anchor, p) > 1.05 or math.dist(anchor, p) > gain + .2
                    or abs(p[1] - anchor[1]) > .35):
                return False
            if gain < .08:
                previous = None
                continue
        sample = image[120:540:8, 240:1060:8]
        if last is not None and np.count_nonzero(cv2.absdiff(sample, last).max(axis=2) > 20) < 8:
            continue
        last = sample.copy()
        stable = previous and math.dist(previous[0], p) <= .16 and abs(angle_diff(previous[1], fix.camera)) <= 7.
        previous = p, fix.camera
        if not stable:
            continue
        if anchor is not None and not _north_path(ui, spec, walk, anchor, p, fires):
            return False
        gap = math.dist(p, target[:2])
        rows = [r for r in OCR_MG_INTERACT.detect_and_ocr(image) if 300 <= r.center[1] <= 428]
        if rows:
            return (steps > 0 and len(rows) == 1 and (rows[0].ocr_text or '').strip() == '调查'
                    and rows[0].score >= .9 and math.dist(rows[0].center, (808, 364)) <= 9.
                    and .95 <= gap <= 1.85 and all(math.dist(p, f[:2]) >= gap + .5 for f in fires if f != target)
                    and fix.rotation is not None and abs(angle_diff(fix.rotation, bearing(p, target))) <= 45.
                    and time.monotonic() < deadline and safe_third_read(ui))
        remain = math.dist(p, STANCE)
        if remain <= .2:
            continue
        if steps >= 7 or not _north_path(ui, spec, walk, p, STANCE, fires):
            return False
        if not safe_third_read(ui) or time.monotonic() >= deadline:
            return False
        duration = min(330, max(85, round((remain - .12) * 1000 / MotionModel.WALK_SPEED)))
        logger.info(f'T09 pl=20237: recheck third approach from {p}, moving {duration}ms on the north shelf')
        walk_pulse(ui.device, angle_diff(bearing(p, STANCE), fix.camera + GotoController.CONE_OFFSET), duration)
        anchor, previous = p, None
        steps += 1
    return False
