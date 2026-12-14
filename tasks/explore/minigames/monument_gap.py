"""Confirm isolated tablet approaches on the two close-set Fris boards."""
import math
import time

from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.monument import OCR_MONUMENT_PROGRESS, push_aligned
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.navmesh import WATER_TAG

_NORTH = ((997., 1373.6), (993.7, 1372.4), (991.7, 1370.6))
_NORTHEAST_STOP = (1001.82, 1374.43)
_NORTHEAST = ((999.7, 1374.8), _NORTH[0], (993.7, 1373.), (991.56, 1371.1))
_RIM_STOP = (1001.01, 1375.16)
_RIM_ROUTE = ((1000.76, 1373.91), *_NORTHEAST[1:])


def _northern_leg(board, here, end, height):
    from tasks.explore.minigames.monument import _switch_leg

    ui, spec = board.ui, board.spec
    mesh = ui.nav_walk(spec.plane).mesh
    if not _switch_leg(ui, spec, here, end, height, board.tablets):
        return False
    for pos in (here, *_samples(here, end, .25)):
        y = _floor(mesh, pos)
        if (y is None or abs(y - height) > .45 or ui.nav_gate_at(spec.plane, pos)
                or math.dist(pos, (988.9, 1364.)) < 7.):
            return False
    return True


def start_from_east(board, step):
    """PL20389: approach the exposed first tablet before entering the gap between three stones."""
    from tasks.explore.minigames.data import minigame_spec
    from tasks.explore.minigames.monument import _switch_leg
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    ui, spec = board.ui, board.spec
    box = step['box_pos']
    origin = ui.minimap.position
    if (spec.id != 20389 or spec.plane != 101000 or spec.type != 13 or box != (990.123, 1370.417, 171.88)
            or origin is None):
        return None
    # 06:18:59 the ordinary two-stage walk passed the safe eastern
    # stance and reached the elite group at the south edge of the board.
    # 10:41:26: a second landing left the player 1.62 m from the
    # original northern stop. The fallback dash ended at (991.98,
    # 1368.73), with two tablets in reach and a nearby hostile bar.
    # 16:25:12: one metre northwest of the other landing the mesh
    # turned at (1000.92,1374.80) on both straight approaches.
    rim = math.dist(origin, _RIM_STOP) <= .22
    anchor = _RIM_STOP if rim else _NORTHEAST_STOP
    northeast = rim or math.dist(origin, _NORTHEAST_STOP) <= .45
    north = northeast or math.dist(origin, (1000.3, 1375.)) <= 1.
    if not north and math.dist(origin, (992.67, 1369.27)) > 1.:
        return None
    route = _RIM_ROUTE if rim else _NORTHEAST if northeast else _NORTH if north else ()
    # 03:09:20: at (991.04,1368.50) two tablets were within
    # 2.3 m. The character took damage beside the southern encounter.
    # Move north of that stance. Never use a start prompt to push.
    east = _NORTHEAST[-1] if northeast else _NORTH[-1]
    if not ui._has_nav_context() or len(board.tablets) != 3:
        return False
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return False
    if northeast and (spec != minigame_spec(20389) or board.solved or board.raised
                      or board.tablets != [spec.object_world_pos(o) for o in spec.objects_by_spawner(6021480)]
                      or not _northern_leg(board, origin, route[0], box[2])):
        return False
    previous = health = None
    if northeast:
        # Record the landing health before waiting out the last
        # movement frame. Never start the walk after a hit.
        if (getattr(ui.device.image, 'shape', None) != (720, 1280, 3) or not ui.is_in_main()
                or board._active() or ui.appear(POPUP_CONFIRM) or ui.is_mounted() or ui.is_flying()
                or not ui.is_hp_bar() or ui.is_field_combat() or ui.is_auto_fighting() or ui.is_combo()
                or ui.is_field_locked_on() or _protected(ui) or _close_plate(ui.device.image)):
            return False
        health = ui.hp_ratio()
        if not ui.FLEE_HP < health <= 1.:
            return False
    moved = False
    last = pending = None
    steps = 0
    quiet_deadline = time.monotonic() + 4.
    for _ in ui.loop(skip_first=False, timeout=54. if north else 12.):
        image = ui.device.image
        if (getattr(image, 'shape', None) != (720, 1280, 3) or not ui.is_in_main() or board._active()
                or ui.appear(POPUP_CONFIRM) or ui.is_flying() or ui.is_mounted() or ui.is_field_combat()
                or ui.is_auto_fighting() or ui.is_combo() or not ui.is_hp_bar()):
            return False
        hp = ui.hp_ratio()
        if hp <= ui.FLEE_HP or (health is not None and hp < health - .01):
            return False
        health = max(health or 0., hp)
        fix = ui.minimap.update(image, rotation=False)
        here = fix.position
        if (not fix.local or fix.plane != spec.plane or here is None or not all(map(math.isfinite, here))
                or fix.similarity < .68
                or fix.inlier < .42 or _protected(ui) or _close_plate(image)
                or ui.nav_gate_at(spec.plane, here) or math.dist(here, (988.9, 1364.)) < 5.65):
            return False
        floor = _floor(mesh, here)
        if floor is None or abs(floor - box[2]) > .45:
            return False
        if northeast and (ui.is_field_locked_on() or not ui.FLEE_HP < hp <= 1. or hp < health
                          or not steps and time.monotonic() >= quiet_deadline
                          or any(math.dist(here, p[:2]) < 1.4 for p in board.tablets)):
            return False
        if enemy_bars(image):
            # Only wait stationary at the new landing. A bar on the
            # walk, or any of the other safety signals, always aborts.
            if not northeast or steps or math.dist(here, anchor) > .85:
                return False
            previous = None
            continue
        if route:
            from tasks.explore.minigames.monument_corner import _steady
            from tasks.map.control.waypoint import MotionModel

            drift = 2. if steps else (.85 if northeast else .45)
            if (fix.camera is None or not math.isfinite(fix.camera) or math.dist(here, (988.9, 1364.)) < 7.
                    or math.dist(here, last or origin) > drift):
                return False
            current = here, fix.camera, image[120:540:8, 240:1060:8].copy()
            if not _steady(previous, current):
                previous = current
                continue
            previous = None
            gap = math.dist(here, route[0])
            if pending is not None and gap > pending - .12:
                return False
            ui.nav_height_track(here)
            if gap <= .8:
                route = route[1:]
                if not route:
                    moved = True
                    continue
                gap = math.dist(here, route[0])
            if steps >= 14 or not _northern_leg(board, here, route[0], box[2]):
                return False
            steps += 1
            last, pending = here, gap
            duration = min(900, max(180, round(1000 * (gap - .28) / MotionModel.WALK_SPEED)))
            logger.info(f'T13 pl=20389: approach from the north via {route[0]} at {here}')
            walk_pulse(ui.device, bearing(here, route[0]) - fix.camera - GotoController.CONE_OFFSET, duration)
            ui._mg_settle(.45)
            continue
        if north and (math.dist(here, east) > .8 or math.dist(here, (988.9, 1364.)) < 7.):
            return False
        rows = [r for r in OCR_MG_INTERACT.detect_and_ocr(image) if 300 <= r.center[1] <= 427]
        if rows and (len(rows) != 1 or rows[0].ocr_text.strip() != '开启玩法'
                     or math.dist(rows[0].center, (823, 364)) > 20.):
            return False
        sample = image[120:540:8, 240:1060:8].tobytes()
        row = rows[0] if rows else None
        if (previous is not None and previous[2] != sample and math.dist(previous[0], here) <= .25
                and bool(previous[1]) == bool(row)):
            if row:
                if (math.dist(row.center, previous[1].center) > 6.
                        or not 1. <= math.dist(here, box[:2]) <= 2.35
                        or any(math.dist(here, t[:2]) < 3. for t in board.tablets if t[:2] != box[:2])):
                    return False
                logger.info(f'T13 pl=20389: start from the isolated east side at {here}')
                ui.device.click(row.button)
                return True
            if not moved:
                if (math.dist(here, (992.67, 1369.27)) > 1.
                        or not _switch_leg(ui, spec, here, east, box[2], board.tablets)):
                    return False
                logger.info(f'T13 pl=20389: approaching the first tablet from {here} via {east}')
                board._walk((*east, box[2]), threshold=.45)
                moved, previous = True, None
                continue
        previous = here, row, sample
    return False


def separate_final_pair(board, step, other):
    """Only reposition. The caller still requires the original full push checks."""
    from tasks.explore.minigames.runner import OCR_MG_INTERACT, parse_progress_pair

    ui, spec = board.ui, board.spec
    box = step['box_pos']
    if step['to_pos'][:2] not in board.goals or other not in board.goals or spec.plane != 101000:
        return False
    mesh = getattr(ui.nav_walk(spec.plane), 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return False
    previous = None
    for _ in ui.loop(skip_first=False, timeout=4.5):
        image = ui.device.image
        if (getattr(image, 'shape', None) != (720, 1280, 3) or not ui.is_in_main() or not board._active()
                or ui.is_field_combat() or ui.appear(POPUP_CONFIRM) or ui.is_flying() or ui.is_mounted()):
            return False
        fix = ui.minimap.update(image, rotation=False)
        here = fix.position
        if (not fix.local or fix.plane != spec.plane or here is None or fix.camera is None
                or fix.similarity < .68 or fix.inlier < .42 or math.dist(here, (905.45, -13.82)) > .25
                or abs(angle_diff(fix.camera, bearing(box, step['to_pos']))) > 18.
                or not push_aligned(here, step)):
            return False
        gap = math.dist(here, box[:2])
        if not 1.53 <= gap <= 1.78 or not 0. < math.dist(here, other) - gap < .12:
            return False
        # A lower level at 234.8m overlaps the board. Verify the 245.22m
        # layer, one occupied goal and one exact row before a short step.
        height = ui.nav_height_here(here)
        if (height is None or abs(height - box[2]) > .8 or ui.nav_gate_at(spec.plane, here)
                or parse_progress_pair(OCR_MONUMENT_PROGRESS.ocr_single_line(image)) != (1, 2)):
            return False
        rows = [r for r in OCR_MG_INTERACT.detect_and_ocr(image) if 300 <= r.center[1] <= 427]
        if len(rows) != 1 or rows[0].ocr_text.strip() != '推动' or math.dist(rows[0].center, (809, 364)) > 12:
            return False
        sample = image[120:540:8, 240:1060:8].tobytes()
        if previous is not None:
            if (math.dist(previous[0], here) > .14 or abs(angle_diff(previous[1], fix.camera)) > 6.
                    or math.dist(previous[2], rows[0].center) > 5.):
                return False
            if sample == previous[3]:
                continue
            end = tuple(x + .45 * (b - x) / gap for x, b in zip(here, box))
            if not ui.nav_flight_clear_of_gates(spec.plane, here, end):
                return False
            for p in (here, *_samples(here, end, .08)):
                if (math.dist(p, other) < 1.56 or any(math.dist(p, q[:2]) < 1.4 for q in board.raised)
                        or not any(mesh.contains(t, p) and mesh.tags[t] != WATER_TAG
                                   and abs(mesh.height(t, p) - box[2]) <= .5 for t in mesh.candidates(p))):
                    return False
            logger.info(f'T13 pl=20388: separating the last two push distances from {here}')
            walk_pulse(ui.device, bearing(here, box) - fix.camera - GotoController.CONE_OFFSET, 135)
            ui._mg_settle(.55)
            return True
        previous = here, fix.camera, rows[0].center, sample
    return False
