"""PL20116. Separate the short climb above the water from the flight to the second orb."""
import math

import cv2
import numpy as np
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD
from tasks.explore.minigames.cage_route import _samples
from tasks.explore.minigames.race_ascent import _range_marker
from tasks.explore.minigames.race_fris_first import _corridor, _course, _marker
from tasks.explore.minigames.race_river import _flying
from tasks.map.control.joystick import CONTACT_ACTION, FLY_UP_BUTTON, walk_pulse
from tasks.map.control.waypoint import GotoController
from tasks.map.minimap.minimap import MinimapResult
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.navmesh import WATER_TAG


def _water(ui, mesh, a, b):
    """The riverbed is at 229–233 m. No obstruction is allowed above the 234.41 m surface."""
    if not ui.nav_flight_clear_of_gates(101000, a, b):
        return False
    for p in (a, *_samples(a, b, .45)):
        if ui.nav_gate_at(101000, p):
            return False
        water = False
        for t in mesh.candidates(p):
            if not mesh.contains(t, p):
                continue
            y = mesh.height(t, p)
            if mesh.tags[t] == WATER_TAG:
                if not abs(y - 234.41) <= .25:
                    return False
                water = True
            elif not y < 234.:
                return False
        if not water:
            return False
    return True


def _safe(ui):
    return (_flying(ui) and not ui.appear(GET_REWARD) and not ui.is_field_locked_on()
            and ui.is_hp_bar() and ui.hp_ratio() == 1.)


def _lift_view(image, here, second):
    # 01:58:15: the first pickup has settled 4.9m past #1. The #2
    # marker reads 21m, 20.25m horizontally and 3.40m above #1.
    label = _range_marker(image)
    if not label or not 19 <= label[2] <= 23 or not 570 <= label[0] <= 636 or not 156 <= label[1] <= 226:
        return None
    gap = math.dist(here, second[:2])
    if not 19.5 <= gap <= 22. or abs(label[2] - math.hypot(gap, 3.397)) > 1.:
        return None
    return label


def fris_lift_second(ui, course, timer, stick, begin):
    """Enter only at the verified 1/13 coast. No time extension or inferred second pickup."""
    from tasks.explore.minigames.race import _score, crossed

    if _course(course) != 20116:
        return None
    start = getattr(ui.minimap, 'result', None)
    if not isinstance(start, MinimapResult):
        return None
    first, second = course.seeds[:2]
    stick.release()
    stick.fly_vertical_release()
    if (timer.reached() or not ui._has_nav_context() or not 3.3 <= second[2] - first[2] <= 3.5
            or not _corridor(ui, start, first[:2], second[:2]) or not _safe(ui)):
        return False
    mesh = getattr(ui.nav_walk(101000), 'mesh', None)
    if (mesh is None or mesh.tags is None or mesh.vertex_y is None or not _water(ui, mesh, first[:2], second[:2])
            or not _water(ui, mesh, start.position, second[:2])):
        return False
    last_view = ui.device.image[120:540:8, 240:1060:8].copy()
    previous = start.position
    stamp = begin
    initial = None
    lifted = contact = confirming = False
    last_step = None
    steps = 0

    def fresh(image, t):
        return (image is ui.device.image and not timer.reached()
                and t <= timer.current_time() <= min(t + .8, begin + 16.))

    for _ in ui.loop(skip_first=False, timeout=16.):
        now = timer.current_time()
        image = ui.device.image
        dt = now - stamp
        if (timer.reached() or now - begin > 16. or not 0. < dt <= 2.5
                or getattr(image, 'shape', None) != (720, 1280, 3)):
            return False
        fix = ui.minimap.update(image, rotation=False)
        if (not _corridor(ui, fix, first[:2], second[:2]) or not _safe(ui)
                or not 11. <= fix.camera <= 26. or image is not ui.device.image):
            return False
        here = fix.position
        gap = math.dist(here, second[:2])
        if (math.dist(previous, here) > min(10., max(1., dt * 16.))
                or not _water(ui, mesh, previous, here) or not _water(ui, mesh, here, second[:2])):
            return False
        view = image[120:540:8, 240:1060:8]
        if np.count_nonzero(cv2.absdiff(last_view, view).max(axis=2) > 20) < 8:
            continue
        moved = math.dist(previous, here)
        if steps and crossed(previous, here, second, max_span=10.):
            contact = True
        stamp, previous, last_view = now, here, view.copy()
        count = _score(ui, 13)
        if count not in (1, 2) or timer.reached() or timer.current_time() > begin + 16. or image is not ui.device.image:
            return False
        if count == 2:
            if not contact or gap > 5.5 or not _safe(ui) or not fresh(image, now):
                return False
            if confirming:
                logger.info(f'T02 pl=20116: confirmed second pickup 2/13 at {here}')
                return True
            confirming = True
            continue
        if confirming:
            return False
        if not lifted:
            if math.dist(here, start.position) > .85:
                return False
            label = _lift_view(image, here, second)
            if not label:
                initial = None
                continue
            if (not initial or moved > .35 or math.dist(label[:2], initial[:2]) > 5. or initial[2] != label[2]):
                initial = label
                continue
            if not _safe(ui) or not fresh(image, now):
                return False
            # One held rise drove the next marker from y=189 to 436
            # and then 551 with 4.30m still to go. Queue the release
            # before reading the next image, as on the first orb.
            logger.info(f'T02 pl=20116: lift once from rest at {here} towards seed 2')
            stick.tap(FLY_UP_BUTTON, contact=CONTACT_ACTION, wait_ms=480)
            lifted = True
            continue
        if contact or gap <= 1.4:
            continue
        if steps >= 9 or (last_step and gap > last_step + .6):
            return False
        marker = _marker(image)
        if not marker or not 500 <= marker[0] <= 780 or marker[1] > 485:
            return False
        if not steps:
            if math.dist(here, start.position) > .85 or abs(marker[0] - initial[0]) > 18:
                return False
            if marker[1] < initial[1] + 35:
                continue
        # The old long run crossed from 4.3m short to 5.98m beyond
        # the orb in .59s. Never steer back on the clamped bottom icon.
        heading = angle_diff(bearing(here, second), fix.camera + GotoController.CONE_OFFSET)
        if marker[1] < 180 or abs(heading) > 32. or (marker[0] - 640.) * heading < -420.:
            return False
        if (last_step and gap > last_step - .35) or not fresh(image, now):
            continue
        if not _safe(ui) or not fresh(image, now):
            return False
        duration = min(680, max(90, round(1000 * (gap - .85) / 8.)))
        walk_pulse(ui.device, heading, duration)
        last_step, steps = gap, steps + 1
    return False
