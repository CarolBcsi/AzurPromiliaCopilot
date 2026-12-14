"""PL10041. Keep the low flight between the sixth and seventh seeds over the river."""
import math

import cv2
import numpy as np
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_route import _samples
from tasks.explore.minigames.camps import _close_plate
from tasks.explore.minigames.chick_camera import _cones
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import FlyMotion, GotoController
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.navmesh import WATER_TAG

# The direct x=-57 line runs out of water polygons at z=-361.
# The east bank blocked the rider at (-52.65,-367.52). In the middle,
# water is at 101.4m with a second layer over the trunk at 110.5m.
ENTRY = (-55.5, -369.4)
EXIT = (-55.5, -357.75)


def _channel(mesh, point):
    water = False
    for t in mesh.candidates(point):
        if not mesh.contains(t, point):
            continue
        y = mesh.height(t, point)
        if not math.isfinite(y):
            return False
        if mesh.tags[t] == WATER_TAG:
            if abs(y - 101.4) > .35:
                return False
            water = True
        elif y < 108.:
            return False
    return water


def _clear(ui, mesh, start, end):
    return (ui.nav_flight_clear_of_gates(100000, start, end)
            and all(_channel(mesh, p) for p in (start, *_samples(start, end, .15))))


def _valid(fix):
    return (fix.plane == 100000 and fix.local and fix.position is not None
            and all(map(math.isfinite, fix.position)) and fix.camera is not None and math.isfinite(fix.camera)
            and fix.similarity >= .68 and fix.inlier >= .42)


def _flying(ui, *, observe_plates=False, reason=None):
    from tasks.explore.minigames.race import _active

    def reject(name):
        if reason is not None:
            reason(name)
        return False

    image = ui.device.image
    # Keep the original short-circuit order. Re-reading a detector for a
    # diagnosis could observe a different frame or advance its state.
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return reject('frame')
    if not ui.is_in_main():
        return reject('not_main')
    if ui.appear(POPUP_CONFIRM):
        return reject('popup')
    if not _active(ui):
        return reject('challenge')
    if ui.is_field_combat():
        return reject('combat')
    if ui.is_combo():
        return reject('combo')
    if ui.is_auto_fighting():
        return reject('auto')
    if ui.nav_fly_has_stamina is not False:
        return reject('mount_type')
    if not ui.is_mounted():
        return reject('not_mounted')
    if not ui.is_flying():
        return reject('not_flying')
    if not ui.is_fly_up_visible():
        return reject('missing_control')
    if ui.is_fly_up_locked():
        return reject('locked')
    if ui.field_special_kibo() is not None:
        return reject('special')
    if _close_plate(image):
        return reject('close_plate')
    if enemy_bars(image):
        return reject('enemy')
    if not observe_plates and ui.field_kibo_plates():
        return reject('plate')
    stamina = ui.flight_stamina()
    if stamina is None or stamina >= ui.FLY_STAMINA_LAND_MIN:
        return True
    return reject('stamina')


def river_fifth_run(ui, course, previous, fix, dt, height, score, run, *, stable):
    """Reduce only horizontal speed after a verified boosted crossing of the fourth orb."""
    from tasks.explore.minigames.race import Course

    if (not run or not stable or score != 4 or previous is None or course.kind != 2 or len(course.seeds) != 16
            or game_lang() != 'cn' or course != Course.from_spec(minigame_spec(10041))
            or not callable(getattr(ui, '_has_nav_context', None))):
        return run
    if not _valid(fix) or not all(map(math.isfinite, previous)):
        return None
    fourth, fifth = course.seeds[3:5]
    here = fix.position
    gap = math.dist(here, fifth[:2])
    if (not .28 <= dt <= .85 or not 5. <= gap <= 12.5 or not 99.9 <= height <= 104.2
            or math.dist(previous, fourth[:2]) > 4.3 or not 1.8 <= here[1]-fourth[1] <= 9.
            or not 318. <= bearing(here, fifth) <= 340.):
        return run
    image = ui.device.image
    if (not ui._has_nav_context() or not _flying(ui) or ui.appear(GET_REWARD) or ui.is_field_locked_on()
            or not ui.is_hp_bar() or not .45 < ui.hp_ratio() <= 1.):
        return None
    # 01:49:51: 6.38m in 0.58s, then 11.50m -> 6.69m -> 3.68m
    # beyond the bend. Waiting for the 5m slowdown missed the whole turn.
    speed = math.dist(previous, here) / dt
    if (not 9. <= speed <= 16. or math.dist(previous, fifth[:2])-gap < 3.
            or abs(angle_diff(bearing(previous, here), bearing(here, fifth))) > 27.
            or gap > speed * (2.*dt + FlyMotion.INPUT_LAG) + FlyMotion.COAST_RUN
            or not (fix.similarity >= .92 and fix.inlier >= .7 and 2. <= fix.camera <= 12.)):
        return run
    inner, _ = _cones(ui.minimap, image, fix)
    if inner is None or not abs(angle_diff(inner, fix.camera)) <= 4.:
        return run
    markers = get_button(MG_RACE_SEED).match_multi(image, search=(255, 80, 975, 619))
    if len(markers) != 1:
        return run
    x, y = markers[0].area.center()
    if not (370 <= x <= 440 and 312 <= y <= 464):
        return run
    mesh = getattr(ui.nav_walk(100000), 'mesh', None)
    if (mesh is None or mesh.tags is None or mesh.vertex_y is None or ui.device.image is not image
            or any(ui.nav_gate_at(100000, p) for p in (previous, here, fifth[:2]))
            or not _clear(ui, mesh, previous, here) or not _clear(ui, mesh, here, fifth[:2])):
        return None
    logger.info(f'T02 pl=10041: slow before seed 5 at {here}, gap={gap:.2f}m, speed={speed:.1f}m/s')
    return False


def river_pass(ui, course, timer, stick, fix, height, rate):
    """None leaves other courses alone. Only two seventh-seed readings can return True."""
    from tasks.explore.minigames.race import Course, _score

    if course.kind != 2 or game_lang() != 'cn' or len(course.seeds) != 16:
        return None
    spec = minigame_spec(10041)
    if spec is None or spec.plane != 100000 or course != Course.from_spec(spec):
        return None
    stick.release()
    stick.fly_vertical_release()
    sixth, seventh = course.seeds[5:7]
    # A cached altitude cannot distinguish the surface from the upper
    # branch. Require the pickup at the sixth seed before entering the gap.
    if (not _valid(fix) or not _flying(ui) or rate or not 101.2 <= height <= 103.
            or math.dist((*fix.position, height), sixth) > 2.4 or timer.reached()):
        return False
    mesh = getattr(ui.nav_walk(spec.plane), 'mesh', None)
    if (mesh is None or mesh.tags is None or mesh.vertex_y is None
            or not _channel(mesh, fix.position) or not _clear(ui, mesh, EXIT, seventh[:2])):
        return False
    for dx in (-.6, 0., .6):
        if not _clear(ui, mesh, (ENTRY[0] + dx, ENTRY[1]), (EXIT[0] + dx, EXIT[1])):
            return False

    logger.info(f'T02 pl=10041: braking over seed six at {fix.position}, estimated height={height:.1f}m')
    previous = None
    last_view = ui.device.image[120:540:8, 240:1060:8].copy()
    phase = steps = 0
    last_move = None
    last_time = timer.current_time()
    plate_at = None
    for _ in ui.loop(skip_first=False, timeout=16.):
        now = timer.current_time()
        if timer.reached() or now - last_time > 2.5 or not _flying(ui, observe_plates=True):
            return False
        last_time = now
        image = ui.device.image
        view = image[120:540:8, 240:1060:8]
        plates = ui.field_kibo_plates()
        if plates:
            # 04:00:16: a plate appeared on the first frame after release
            # at 6/16. Stay stopped. Do not retain any score or position
            # across it. A second sighting or any mid-channel plate aborts.
            if steps or phase or plate_at is not None or len(plates) != 1:
                return False
            logger.info('T02 pl=10041: waiting at seed six for a clear river view')
            plate_at = now
            previous = None
            last_view = view.copy()
            continue
        if plate_at is not None and not steps:
            if now - plate_at > 3.5:
                return False
            # A recompressed copy of the flagged frame is not a new clean view.
            if np.count_nonzero(cv2.absdiff(last_view, view).max(axis=2) > 20) < 8:
                continue
        elif np.array_equal(view, last_view):
            continue
        last_view = view.copy()
        current = ui.minimap.update(image, rotation=False)
        if not _valid(current):
            return False
        here = current.position
        if plate_at is not None and not steps and math.dist(here, sixth[:2]) > 2.4:
            return False
        if (not _channel(mesh, here) or ui.nav_gate_at(spec.plane, here)
                or (not phase and math.dist(here, ENTRY) > 4.5)
                or (phase and (abs(here[0] - ENTRY[0]) > 2.3 or not -370.8 <= here[1] <= -354.))):
            return False
        score = _score(ui, 16)
        if score not in (6, 7):
            return False
        same = (previous is not None and previous[0] == score
                and abs(angle_diff(previous[2], current.camera)) <= 9.)
        drift = math.dist(previous[1], here) if previous is not None else 0.
        if previous is not None and (drift > 3.5 or score < previous[0]):
            return False
        previous = score, here, current.camera
        if score == 7:
            if not phase or math.dist(here, seventh[:2]) > 2.4:
                return False
            if same and not timer.reached():
                logger.info('T02 pl=10041: confirmed 7/16 after the river crossing')
                return True
            continue
        if not same or (not steps and drift > .45):
            continue
        if not phase and math.dist(here, ENTRY) <= .65:
            phase = 1
            logger.info(f'T02 pl=10041: crossing the low river channel from {here}')
        if phase == 1 and here[1] >= EXIT[1] - .65:
            phase = 2
        aim = (ENTRY, EXIT, seventh[:2])[phase]
        gap = math.dist(here, aim)
        if gap <= .5:
            continue
        if steps >= 12 or not _clear(ui, mesh, here, aim):
            return False
        if last_move is not None and math.dist(here, last_move[0]) < .2:
            # The first frame can still predate the release. Never keep
            # pushing into the same obstruction on a stationary fix.
            if now - last_move[1] > 2.5:
                return False
            continue
        if timer.reached() or timer.current_time() - now >= .75:
            continue
        if plate_at is not None and not steps:
            if (timer.current_time() - plate_at > 3.5 or ui.field_special_kibo() is not None
                    or ui.field_kibo_plates() or _close_plate(image)):
                return False
            logger.info(f'T02 pl=10041: clear after two new 6/16 views at {here}')
        angle = bearing(here, aim) - current.camera - GotoController.CONE_OFFSET
        duration = min(550, round(850 * gap / FlyMotion.WALK_SPEED))
        walk_pulse(ui.device, angle, duration)
        steps += 1
        last_move = here, now
    return False
