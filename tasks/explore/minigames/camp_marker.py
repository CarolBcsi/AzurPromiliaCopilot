"""Verify the PL10195 tent from outside the guard area after a protected visit."""
import math
from dataclasses import replace

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_route import _clear_pad, _floor
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.marker import MarkerConfirmation
from tasks.map.minimap.radar import MIN_RADAR_RADIUS_PX, RADAR_SPECS
from tasks.map.resource.resource import load_map
from tasks.map.route.target import select_targets
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED, SKIP

# East of the camp, 40px from the tent and 23m from group 9500.
CAMP_LOOKOUT = (-280., -637.)
LOOKOUT_RADIUS = 3.6


def camp_marker_target(target):
    """Keep the original record key. An unsuitable lookout leaves the ordinary route intact."""
    if target.ref != 10195 or target.plane != 100000 or target.spawner != 12 or game_lang() != 'cn':
        return target
    spec = minigame_spec(target.ref)
    if (not spec or spec.is_three_star or spec.forbid_fly or spec.forbid_mount
            or target != spec.to_route_target()):
        return target
    guards = spec.objects_by_spawner(99010, 99016)
    if len(guards) != 1 or math.dist(spec.object_world_pos(guards[0])[:2], CAMP_LOOKOUT) < 20.:
        return target
    distance = math.dist(spec.pos[:2], CAMP_LOOKOUT)
    scale = load_map(spec.plane).px_per_m
    if ((distance - LOOKOUT_RADIUS) * scale < MIN_RADAR_RADIUS_PX
            or (distance + LOOKOUT_RADIUS) * scale > RADAR_SPECS['minigame'][2]):
        return target
    walk = load_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.vertex_y is None or mesh.tags is None:
        return target
    height = _floor(mesh, CAMP_LOOKOUT)
    if height is None or not _clear_pad(walk, CAMP_LOOKOUT, height):
        return target
    hazards = select_targets(spec.plane, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
    if any(math.dist(obj.position, CAMP_LOOKOUT) < 20. for obj in hazards):
        return target
    return replace(target, position=CAMP_LOOKOUT, height=height)


def observe_camp_marker(ui, spec):
    """Read only the original tent. No movement, attacks or interactions from this stop."""
    if spec.id != 10195 or spec != minigame_spec(10195) or not ui._has_nav_context():
        return SKIP
    target = camp_marker_target(spec.to_route_target())
    if (target.position != CAMP_LOOKOUT or ui.nav_gate_at(spec.plane, CAMP_LOOKOUT)
            or ui.nav_gate_at(spec.plane, spec.pos[:2])):
        return SKIP
    mesh = getattr(ui.nav_walk(spec.plane), 'mesh', None)
    if mesh is None or mesh.vertex_y is None or mesh.tags is None:
        return SKIP
    marker = MarkerConfirmation(spec)
    last_view = None
    for _ in ui.loop(skip_first=False, timeout=Timer(7., count=3)):
        image = ui.device.image
        if (getattr(image, 'shape', ()) != (720, 1280, 3) or not ui.is_in_main() or ui.appear(POPUP_CONFIRM)
                or ui._mg_is_challenge_hud() or ui.is_flying() or ui.is_mounted() or ui.is_field_combat()
                or ui.is_auto_fighting() or ui.is_combo() or enemy_bars(image)):
            return SKIP
        fix = ui.minimap.update(image, rotation=False)
        if fix.plane != spec.plane or _protected(ui) or _close_plate(image):
            return SKIP
        if (fix.position is None or not all(map(math.isfinite, fix.position)) or not fix.local
                or not (fix.similarity >= .68 and fix.inlier >= .42)):
            marker = MarkerConfirmation(spec)
            continue
        here = fix.position
        floor = _floor(mesh, here)
        tracked = ui.nav_height_here(here)
        if (math.dist(here, CAMP_LOOKOUT) > LOOKOUT_RADIUS or ui.nav_gate_at(spec.plane, here)
                or floor is None or abs(floor - target.height) > 1.25
                or (tracked is not None and abs(tracked - floor) > 1.5)):
            return SKIP
        view = image[120:540:8, 240:1060:8].tobytes()
        if view == last_view:
            continue
        last_view = view
        confirmed = marker.observe(image, fix)
        if confirmed is True:
            logger.info(f'T12 pl={spec.id}: verified prior completion from the east lookout at {here}')
            ui._mg_checked_camp = spec.id
            return DONE
        if confirmed is False:
            logger.info(f'T12 pl={spec.id}: confirmed unmarked tent at {here}, defer ordinary visit')
            return FAILED
    logger.info(f'T12 pl={spec.id}: inconclusive lookout, leaving the camp untouched')
    return SKIP
