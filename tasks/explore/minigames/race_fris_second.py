"""PL20041: brake on the first pickup and follow the second blue marker across level water."""
import math

import cv2
import numpy as np
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK, MG_SUBMAP_RESTART
from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_route import _samples
from tasks.explore.minigames.camps import _close_plate
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.navmesh import WATER_TAG


def _marker(image):
    # 13:45:17/18: the next blue indicator was left of the central
    # search area at (496,287), then (406,307) as the distance fell.
    hits = get_button(MG_RACE_SEED).match_multi(image, search=(128, 110, 1010, 616))
    return tuple(hits[0].area.center()) if len(hits) == 1 else None


def _safe(ui):
    if (getattr(ui.device.image, 'shape', None) != (720, 1280, 3) or not ui.is_in_main()
            or ui.appear(POPUP_CONFIRM) or ui.is_field_combat() or ui.is_combo() or ui.is_auto_fighting()
            or not ui.is_mounted() or not ui.is_flying() or not ui.is_fly_up_visible() or ui.is_fly_up_locked()
            or ui.nav_fly_has_stamina is not False or ui.field_special_kibo() is not None
            or ui.field_kibo_plates() or _close_plate(ui.device.image) or enemy_bars(ui.device.image)):
        return False
    stamina = ui.flight_stamina()
    return stamina is None or stamina >= ui.FLY_STAMINA_LAND_MIN


def _river(ui, mesh, fix, first, second):
    p = fix.position
    if (not fix.local or fix.plane != 101000 or p is None or fix.camera is None
            or not all(map(math.isfinite, (*p, fix.camera))) or not (fix.similarity >= .88 and fix.inlier >= .5)
            or ui.nav_gate_at(101000, p) or ui.nav_gate_at(101000, second)
            or not ui.nav_flight_clear_of_gates(101000, p, second)):
        return False
    x, z = p[0] - first[0], p[1] - first[1]
    dx, dz = second[0] - first[0], second[1] - first[1]
    length = math.hypot(dx, dz)
    if not (-2.4 <= (x*dx + z*dz) / length <= length + 5.5 and abs(x*dz - z*dx) / length <= 3.):
        return False
    # Both orbs are above the same 240.99 m water. A 1.1 s held descent
    # for the 0.97 m difference would integrate 7.15 m before release.
    for q in (p, *_samples(p, second, .65)):
        tiles = [t for t in mesh.candidates(q) if mesh.contains(t, q)]
        if not tiles or any(mesh.tags[t] != WATER_TAG or not abs(mesh.height(t, q) - 240.99) <= .35 for t in tiles):
            return False
    return True


def _reflection(ui):
    # 13:45:23: the white heading over the rock scored .818 at threshold
    # 215 and .891 at 228. This permits one stationary reread only.
    return (ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.67)
            and ui.match_white(MG_SUBMAP_CHALLENGE_CHECK, threshold=228, similarity=.88)
            and ui.appear(MG_SUBMAP_RESTART, similarity=.68))


def fris_second(ui, course, timer, stick, fix, height, rate, now):
    """Return True only after fresh 2/14 readings at the second orb, never from a predicted crossing."""
    from tasks.explore.minigames.race import Course, _active, _score

    if (game_lang() != 'cn' or course.kind != 2 or len(course.seeds) != 14
            or course != Course.from_spec(minigame_spec(20041)) or not hasattr(fix, 'plane')):
        return None
    first, second = course.seeds[:2]
    if (rate or not abs(height - first[2]) <= .5 or not .9 <= first[2] - second[2] <= 1.1
            or 1 not in course.boosts or not 0. <= now <= 10.
            or (fix.position is not None and math.dist(fix.position, first[:2]) > 2.4)):
        return None
    stick.release()
    stick.fly_vertical_release()
    if (timer.reached() or not 0. <= timer.current_time() - now <= 1.2 or not ui._has_nav_context()
            or not _active(ui) or not _safe(ui)):
        return False
    mesh = getattr(ui.nav_walk(101000), 'mesh', None)
    if (mesh is None or mesh.vertex_y is None or mesh.tags is None
            or not _river(ui, mesh, fix, first[:2], second[:2])
            or math.dist(fix.position, first[:2]) > 2.4):
        return False
    # The caller already read 1/14. Require the next-orb marker in the
    # same frame, and independently read 1/14 again after releasing.
    marker = _marker(ui.device.image)
    if not marker or not (395 <= marker[0] <= 690 and 205 <= marker[1] <= 408):
        return False
    last_view = ui.device.image[120:540:8, 240:1060:8].copy()
    stamp = now
    prior = fix
    last_gap = None
    prior_count = 1
    paused = False
    steps = 0
    for _ in ui.loop(skip_first=False, timeout=16.):
        t = timer.current_time()
        dt = t - stamp
        image = ui.device.image
        if timer.reached() or t - now > 16. or not 0. < dt <= 2.5 or not _safe(ui):
            return False
        current = ui.minimap.update(image, rotation=False)
        if not _river(ui, mesh, current, first[:2], second[:2]):
            return False
        view = image[120:540:8, 240:1060:8]
        if np.count_nonzero(cv2.absdiff(view, last_view).max(axis=2) > 20) < 8:
            continue
        p = current.position
        gap = math.dist(p, second[:2])
        if math.dist(p, prior.position) > min(12., 15. * dt + .4):
            return False
        stamp, last_view = t, view.copy()
        if not _active(ui):
            stick.release()
            stick.fly_vertical_release()
            if paused or prior_count != 1 or not _reflection(ui):
                return False
            logger.info('T02 pl=20041: brake at the reflected heading and reread the live counter')
            paused, prior_count, prior = True, None, current
            continue
        count = _score(ui, 14)
        if count not in (1, 2) or timer.reached() or timer.current_time() - now > 16.:
            return False
        if count == 2:
            if not steps or gap > (5.5 if prior_count == 2 else 2.4):
                return False
            if prior_count == 2:
                logger.info(f'T02 pl=20041: verified second orb 2/14 at {p}')
                return True
            prior_count, prior = 2, current
            continue
        if prior_count == 2:
            return False
        if prior_count is None:
            prior_count, prior = count, current
            continue
        if abs(angle_diff(current.camera, prior.camera)) > 12.:
            return False
        prior = current
        if gap <= 1.4:
            continue
        marker = _marker(image)
        if not marker or not (275 <= marker[0] <= 880 and 165 <= marker[1] <= 485):
            return False
        heading = angle_diff(bearing(p, second), current.camera + GotoController.CONE_OFFSET)
        if abs(heading) > 55. or (marker[0] - 640.) * heading < -420.:
            return False
        if steps >= 9 or (last_gap is not None and gap > last_gap + .6):
            return False
        if (last_gap is not None and gap > last_gap - .3) or timer.current_time() - t > .75:
            continue
        if not _safe(ui) or timer.reached() or timer.current_time() - now > 16. or timer.current_time() - t > .75:
            return False
        # A continuous run missed by 4.3 m and reached 37 m beyond the
        # target. Release on the input stream before taking a new image.
        duration = min(680, max(90, round(1000 * (gap - .85) / 8.)))
        logger.info(f'T02 pl=20041: second orb at {gap:.1f}m, level pulse {duration}ms')
        walk_pulse(ui.device, heading, duration)
        last_gap, steps = gap, steps + 1
    return False
