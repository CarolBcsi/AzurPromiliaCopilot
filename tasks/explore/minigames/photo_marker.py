"""Recheck the original tent from a clear vantage point at scenic and fire challenges."""
import math
from dataclasses import replace

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _clear_pad, _floor, _level_passage_pad
from tasks.explore.minigames.data import minigame_spec, minigame_specs
from tasks.explore.minigames.marker import MarkerConfirmation
from tasks.explore.minigames.purification_entry import _hazards, _other_tent, _quiet
from tasks.map.minimap.radar import MIN_RADAR_RADIUS_PX, RADAR_SPECS
from tasks.map.resource.resource import load_map
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED, SKIP

# 10148: panning 182° -> 138° in place moved the blue light from x604 to
# x980. The nearby tent was behind the player. Mechanism 2610106 and
# the wild pair are 13 m south of it. Observe from the north valley.
# 10149: the 2.2 m roof scan catches the terrace at (633, -269).
# Two metres east keeps the tent in view and allows the normal aerial route.
PHOTO_LOOKOUTS = {10148: (-394., 187.), 10149: (635., -269.)}
_BEAMS = {10148: (-399.53, 172.76, 171.892), 10149: (614.737, -248.638, 219.1)}
# The nearest bowl puts both tents within 16.5 px of the player arrow.
# From the PL10149 lookout PL10162's tick appeared at (117, 156).
FIRE_LOOKOUTS = {10162: PHOTO_LOOKOUTS[10149], 10164: (384., -323.)}
_RADIUS = 3.


def photo_marker_target(target):
    """Keep the original route identity. An invalid observation pad leaves the target unchanged."""
    point = PHOTO_LOOKOUTS.get(target.ref)
    if not point or target.spawner != 21 or target.plane != 100000 or game_lang() != 'cn':
        return target
    spec = minigame_spec(target.ref)
    if (not spec or spec.is_three_star or spec.forbid_fly or spec.forbid_mount
            or target != spec.to_route_target()):
        return target
    beams = spec.objects_by_spawner(30127)
    if len(beams) != 1 or spec.object_world_pos(beams[0]) != _BEAMS[spec.id]:
        return target
    return _lookout(target, point, spec)


def fire_marker_target(target):
    point = FIRE_LOOKOUTS.get(target.ref)
    if not point or target.spawner != 9 or target.plane != 100000 or game_lang() != 'cn':
        return target
    spec = minigame_spec(target.ref)
    if (not spec or spec.is_three_star or spec.forbid_fly or spec.forbid_mount
            or target != spec.to_route_target()):
        return target
    count, spawner = (5, 6021521) if target.ref == 10162 else (6, 6021522)
    bowls = spec.objects_by_tag('sz')
    if (len(bowls) != count or any(o.spawner != spawner for o in bowls)
            or len(spec.objects_by_spawner(50030)) != 1):
        return target
    return _lookout(target, point, spec)


def _lookout(target, point, spec):
    scale = load_map(spec.plane).px_per_m
    distance = math.dist(point, target.position)
    if (not MIN_RADAR_RADIUS_PX < (distance - _RADIUS) * scale
            or not (distance + _RADIUS) * scale < RADAR_SPECS['minigame'][2]
            or any(t.id != spec.id and math.dist(t.pos[:2], target.position) * scale < 32.
                   for t in minigame_specs(spec.plane))
            or any(math.dist(point, p) < 20. for p in _hazards(spec))):
        return target
    walk = load_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return target
    height = _floor(mesh, point)
    if (height is None or not _clear_pad(walk, point, height)
            or not _level_passage_pad(mesh, point, height)):
        return target
    return replace(target, position=point, height=height)


def observe_photo_marker(ui, spec):
    """Read only. DONE = two ticks, FAILED = two pending tents, SKIP = no safe verdict."""
    fire = spec.type == 9
    point = (FIRE_LOOKOUTS if fire else PHOTO_LOOKOUTS).get(spec.id)
    if not point or spec != minigame_spec(spec.id) or not ui._has_nav_context():
        return SKIP
    target = (fire_marker_target if fire else photo_marker_target)(spec.to_route_target())
    if target.position != point or ui.nav_gate_at(spec.plane, point) or ui.nav_gate_at(spec.plane, spec.pos[:2]):
        return SKIP
    mesh = getattr(ui.nav_walk(spec.plane), 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return SKIP
    marker = MarkerConfirmation(spec)
    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(7., count=3)):
        image = ui.device.image
        if getattr(image, 'shape', None) != (720, 1280, 3):
            return SKIP
        fix = ui.minimap.update(image, rotation=False)
        if fix.plane != spec.plane or not _quiet(ui) or ui.is_mounted():
            return SKIP
        here = fix.position
        if (not fix.local or here is None or not all(map(math.isfinite, here))
                or not (fix.similarity >= .8 and fix.inlier >= .5)):
            marker = MarkerConfirmation(spec)
            continue
        if math.dist(here, point) > _RADIUS or ui.nav_gate_at(spec.plane, here):
            return SKIP
        floor, tracked = _floor(mesh, here), ui.nav_height_here(here)
        if (floor is None or not abs(floor - target.height) <= 1.25
                or (tracked is not None and not abs(tracked - floor) <= 1.5)
                or _other_tent(image, fix, spec)):
            return SKIP
        # Re-encoding a frozen scene changed individual pixels by up to
        # 28, but no averaged block changed by more than 6. Ignore the HUD.
        scene = cv2.resize(image[120:540, 240:1060], (103, 53), interpolation=cv2.INTER_AREA)
        if previous is not None and np.count_nonzero(cv2.absdiff(previous, scene).max(axis=2) > 10) < 10:
            continue
        previous = scene
        confirmed = marker.observe(image, fix)
        if confirmed is True:
            logger.info(f'T{spec.type:02d} pl={spec.id}: verified a prior completion tick from {here}')
            return DONE
        if confirmed is False:
            logger.info(f'T{spec.type:02d} pl={spec.id}: confirmed a pending tent, revisit the original challenge')
            return FAILED
    return SKIP
