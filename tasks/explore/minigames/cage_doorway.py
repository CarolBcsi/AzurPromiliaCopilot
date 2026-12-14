"""Reacquire the PL11010 passage floor after an off-mesh height estimate at its door."""
import math

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_route import PASSAGE_BENDS, _segment_height
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff
from tasks.map.route.navmesh import WATER_TAG

_EXIT = (-65.2, 343.6)


def _extrapolated(ui, mesh, point):
    """19:00:12. The estimated 165.05m came from a triangle 3.53m away."""
    tracked = ui.nav_height_here(point)
    if (tracked is None or not 164.7 <= tracked <= 165.4 or ui.nav_height_at is None
            or not math.dist(ui.nav_height_at, point) <= .05):
        return False
    candidates = mesh.candidates(point, height=tracked)
    if not candidates:
        return False
    triangle = candidates[0]
    return (mesh.tags[triangle] != WATER_TAG and not mesh.contains(triangle, point)
            and 3. <= mesh.distance([triangle], point)[0] <= 4.
            and abs(mesh.height(triangle, point) - tracked) <= .03)


def _direct(ui, walk, target, a, b, low, high):
    actual = _segment_height(ui, walk, a, b, low, target)
    if actual is None or not abs(actual - high) <= .12:
        return False
    path = walk.mesh.route(a, b, heights=(low, high), radius=.1)
    return path.status == 'mesh' and path.points == [b] and not hasattr(path.points[0], 'kind')


def _floor_at_door(ui, walk, target, origin, height, fix):
    first, doorway = PASSAGE_BENDS
    point = fix.position
    if (not fix.local or fix.plane != target.plane or point is None or not all(map(math.isfinite, point))
            or not (fix.similarity >= .89 and fix.inlier >= .55) or getattr(fix, 'camera', None) is None
            or not math.isfinite(fix.camera) or not math.dist(point, doorway) <= .4
            or not math.dist(origin, first) <= 1. or not abs(height - 161.95) <= .25
            or any(ui.nav_gate_at(target.plane, p) for p in (origin, point, _EXIT))):
        return None
    mesh = walk.mesh
    # The roof is at 190.6m and the lower valley is at 139.2m.
    # Only a single dry surface in the passage band may be used.
    levels = []
    for t in mesh.candidates(point):
        if not mesh.contains(t, point):
            continue
        y = mesh.height(t, point)
        if not math.isfinite(y):
            return None
        if 150. <= y <= 178.:
            if mesh.tags[t] == WATER_TAG or abs(y - 161.925) > .08:
                return None
            levels.append(y)
    if not levels or max(levels) - min(levels) > .04:
        return None
    floor = levels[0]
    for end, end_y in ((origin, height), (_EXIT, 163.303)):
        if (not _direct(ui, walk, target, point, end, floor, end_y)
                or not _direct(ui, walk, target, end, point, end_y, floor)):
            return None
    return floor


def recheck_doorway(ui, target, walk, origin, height, fix, following):
    """Do not move. Only replace a known extrapolation after two fresh fixes at the second bend."""
    mesh = getattr(walk, 'mesh', None)
    if (game_lang() != 'cn' or target != minigame_spec(11010).to_route_target()
            or following != _EXIT or hasattr(following, 'kind') or ui.minimap.plane != target.plane
            or mesh is None or mesh.vertex_y is None or mesh.tags is None or not ui._has_nav_context()
            or _floor_at_door(ui, walk, target, origin, height, fix) is None
            or not _extrapolated(ui, mesh, fix.position)):
        return None
    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(4., count=3)):
        frame = ui.device.image
        if (getattr(frame, 'shape', None) != (720, 1280, 3) or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
                or ui.nav_riding or ui.nav_flying or ui.is_mounted() or ui.is_flying() or ui.is_field_combat()
                or ui.is_combo() or ui.is_auto_fighting() or ui.joystick.is_down or ui.nav_interrupted()
                or ui.is_locked_on(frame) or enemy_bars(frame) or _protected(ui) or _close_plate(frame)):
            return None
        current = ui.minimap.update(frame, rotation=False)
        floor = _floor_at_door(ui, walk, target, origin, height, current)
        if (floor is None or not math.dist(current.position, fix.position) <= .25
                or not _extrapolated(ui, mesh, fix.position) or ui.device.image is not frame):
            return None
        scene = cv2.resize(frame[120:540, 240:1060], (103, 53), interpolation=cv2.INTER_AREA)
        if (previous and math.dist(previous[0], current.position) <= .18
                and abs(angle_diff(previous[1], current.camera)) <= 6.
                and np.count_nonzero(cv2.absdiff(scene, previous[2]).max(axis=2) > 10) >= 10):
            ui.nav_height_set(floor, current.position)
            logger.info(f'T28 pl=11010: verified the passage floor at {current.position}, y={floor:.2f}')
            return current.position, floor
        previous = current.position, current.camera, scene
    return None
