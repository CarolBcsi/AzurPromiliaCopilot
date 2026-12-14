"""PL20115 first drive. Reacquire the same animal against a distant untouched marker."""
import math
import time

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.chest.indicator import arrow_side
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames import dulu
from tasks.explore.minigames.cage_route import _floor
from tasks.explore.minigames.camp_chest import _saddle_colour
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff

FIRST = (728.884, -78.418, 237.42)
EAST = (754.306, -111.535, 235.536)
WEST = (696.8, -115.21, 235.66)
PEN = (720.446, -110.24, 236.917)
EAST_VIEW = (728.90, -74.30)


def east_review(here, last, expected, animal, camera):
    """14:49:01. A small cone error turned a straight drive into two successive sidesteps."""
    return (camera is not None and abs(angle_diff(camera, 147.)) <= 5.
            and math.dist(here, EAST_VIEW) <= .55 and math.dist(last, (729.64, -68.61)) <= .65
            and math.dist(expected, FIRST[:2]) <= 1.6 and math.dist(animal, (728.99, -83.3)) <= 1.)


def _east_projection(image, fix, expected):
    centres = list(dulu.marker_centres(image))
    if len(centres) != 3 or fix.camera is None:
        return None
    left, middle, right = sorted(centres)
    if (math.dist(left, (557, 287)) > 12. or math.dist(middle, (875, 302)) > 18.
            or math.dist(right, (1054, 342)) > 10. or arrow_side(image, right) != 'right'):
        return None
    marks = list(dulu._markers(image, include_distant=True))
    here = fix.position
    angle = dulu._reference_camera(marks, here, EAST)
    if (angle is None or abs(angle_diff(angle, 158.5)) > 4.
            or not 5. <= angle_diff(angle, fix.camera) <= 13.):
        return None
    near, far = sorted(marks, key=lambda mark: mark.distance)
    if (near.point != middle or far.point != left or near.distance != 9 or far.distance != 44
            or abs(math.dist(here, WEST[:2]) - far.distance) < 6.):
        return None
    animal, _ = dulu._track(marks, here, angle, expected)
    if (not animal or not 4.5 <= math.dist(animal, expected) <= 6.5
            or math.dist(expected, PEN[:2]) - math.dist(animal, PEN[:2]) < 4.):
        return None
    return angle, animal


def _projection(image, fix, expected):
    """Only the two on-screen discs carry bearings. The eastern one must still be a left arrow."""
    here = fix.position
    centres = list(dulu.marker_centres(image))
    if len(centres) != 3:
        return None
    left, middle, right = sorted(centres)
    if (math.dist(left, (231, 313)) > 12. or arrow_side(image, left) != 'left'
            or math.dist(middle, (695, 295)) > 22. or math.dist(right, (972, 283)) > 22.):
        return None
    marks = list(dulu._markers(image, include_distant=True))
    camera = dulu._reference_camera(marks, here, WEST)
    if (camera is None or abs(angle_diff(camera, 193.)) > 6.
            or (fix.camera is not None and not abs(angle_diff(camera, fix.camera)) <= 6.)):
        return None
    near, far = sorted(marks, key=lambda mark: mark.distance)
    if (near.point != middle or far.point != right or not 8 <= near.distance <= 10
            or not 51 <= far.distance <= 54 or abs(math.dist(here, EAST[:2]) - far.distance) < 6.):
        return None
    animal, _ = dulu._track(marks, here, camera, expected)
    if (not animal or not 3.5 <= math.dist(animal, expected) <= 7.5
            or math.dist(expected, PEN[:2]) - math.dist(animal, PEN[:2]) < 3.):
        return None
    return camera, animal


def _straight(ui, walk, here, animal, props):
    """The fallback cannot circle, reverse or continue onto a different floor."""
    if dulu._entry_aim(animal, PEN, props) != PEN or dulu._lineup(here, animal, PEN):
        return False
    destination = dulu._drive_target(here, animal, PEN)
    if not 4.5 <= math.dist(here, destination) <= 6.6:
        return False
    return dulu._rear_lane(ui, walk, here, destination, props, (EAST[:2], WEST[:2]), .6)


def recover_first(ui, spawn, pen, props, expected, last, budget, *, east=False):
    """No inputs. Require two fresh projections and 0/3 on both, never infer a delivery."""
    from tasks.explore.minigames.escort import _herd_count

    spec = minigame_spec(20115)
    stand = EAST_VIEW if east else (729.74, -75.16)
    radius = .55 if east else 1.
    origin = (729.64, -68.61) if east else (731.44, -69.3)
    if (game_lang() != 'cn' or not spec or spec.type != 26 or spec.plane != 101000
            or spawn != FIRST or pen != PEN or not math.dist(expected, FIRST[:2]) <= 1.6
            or not math.dist(last, origin) <= (.65 if east else 2.) or ui.minimap.plane != spec.plane
            or ui.minimap.position is None or not math.dist(ui.minimap.position, stand) <= radius
            or (not east and getattr(getattr(ui.minimap, 'result', None), 'camera', False) is not None)
            or not ui._has_nav_context() or budget.reached()
            or getattr(ui.device.image, 'shape', None) != (720, 1280, 3)):
        return None
    animals = [spec.object_world_pos(o) for o in spec.objects_by_tag('qibo') if o.spawner == 112]
    if (sorted(animals) != sorted((FIRST, EAST, WEST))
            or [spec.object_world_pos(o) for o in spec.objects_by_tag('trigger')] != [PEN]
            or [spec.object_world_pos(o)[:2] for o in spec.objects_by_spawner(6040750, 6021850)] != list(props)):
        return None
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return None
    prior = None
    previous = ui.device.image[120:540:8, 240:1060:8].copy()
    for _ in ui.loop(skip_first=False, timeout=Timer(3.2, count=2)):
        now = time.monotonic()
        image = ui.device.image
        if (budget.reached() or getattr(image, 'shape', None) != (720, 1280, 3)
                or not ui.is_in_main() or not dulu.escort_hud(ui) or ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD)
                or ui.is_mounted() or ui.is_flying() or ui.is_field_combat() or ui.is_auto_fighting()
                or ui.is_field_locked_on() or ui.is_combo() or ui.joystick.is_down or enemy_bars(image)
                or _saddle_colour(image) != 'white' or not ui.is_hp_bar() or not .98 <= ui.hp_ratio() <= 1.):
            return None
        fix = ui.minimap.update(image, rotation=False)
        here = fix.position
        if (not fix.local or fix.plane != spec.plane or here is None or not math.dist(here, stand) <= radius
                or not (fix.similarity >= .86 and fix.inlier >= .6) or ui.nav_gate_at(spec.plane, here)
                or _protected(ui) or _close_plate(image)):
            return None
        height = _floor(mesh, here)
        tracked = ui.nav_height_here(here)
        if (height is None or not abs(height - FIRST[2]) <= 1.
                or (tracked is not None and not abs(height - tracked) <= 1.25)):
            return None
        view = image[120:540:8, 240:1060:8]
        if np.count_nonzero(cv2.absdiff(view, previous).max(axis=2) > 20) < 8:
            continue
        previous = view.copy()
        pair = (_east_projection if east else _projection)(image, fix, expected)
        if not pair or _herd_count(ui, 3) != 0:
            return None
        camera, animal = pair
        if prior:
            if (now - prior[0] > 2. or math.dist(prior[1], here) > .25
                    or abs(angle_diff(prior[2], camera)) > 4. or math.dist(prior[3], animal) > .75
                    or not _straight(ui, walk, here, animal, props) or budget.reached()
                    or time.monotonic() - now > 1.):
                return None
            ui.map_camera = (camera + GotoController.CONE_OFFSET) % 360.
            logger.info(f'T26 pl=20115: first Dulu reacquired from the {"east" if east else "west"} at {here}')
            return animal
        prior = now, here, camera, animal
    return None
