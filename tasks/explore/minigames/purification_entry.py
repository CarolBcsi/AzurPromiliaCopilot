"""Verify an old purification marker before the player arrow covers it."""
import math
from dataclasses import replace

import cv2
import numpy as np

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK
from assets.explore.marker.asset import MG_MARKER_COMPLETE, MG_MARKER_PENDING
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_route import _clear_pad, _floor, _samples
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec, minigame_specs
from tasks.explore.minigames.marker import completed_marker
from tasks.map.minimap.radar import MIN_RADAR_RADIUS_PX, RADAR_SPECS
from tasks.map.resource.const import MINIMAP_CENTER, MINIMAP_CENTER_OFFSET
from tasks.map.resource.resource import load_map
from tasks.map.route.target import select_targets
from tasks.map.world.world import DONE, FAILED, SKIP

# These sites all showed an empty reward slot and no wave objective.
# The 10042 marker was only 14.4px from the arrow. The others were within 2px.
LOOKOUTS = {
    10042: (-717.62, -109.57),
    10043: (-543.4, 237.53),
    10044: (-311.9, -86.78),
    10046: (46.84, -412.64),
    10047: (50.42, -240.99),
}
RADIUS = 2.5


def _hazards(spec):
    return [t.position for t in select_targets(spec.plane, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
            if math.dist(t.position, spec.pos[:2]) < 60.]


def _entry(ui, walk, start, core, hazards):
    """The core triggers at 20m (interaction 1007). Stop inside its edge to read the objective."""
    origin = start[:2]
    distance = math.dist(core[:2], origin)
    if not 20. < distance <= 36.:
        return None
    end = tuple(round(a + (b-a) * 16. / distance, 3) for a, b in zip(core[:2], origin))
    line = walk.line(origin, end)
    if (line.is_blocked or line.water or line.steep or ui.nav_gate_at(walk.plane, end)
            or not ui.nav_flight_clear_of_gates(walk.plane, origin, end)):
        return None
    last = start[2]
    # PL10042's west rim is .96m above the lookout. The first ridge
    # rises another .13m before a smooth descent to the trigger.
    limit = max(4., abs(start[2] - core[2]) + .15)
    for point in (origin, *_samples(origin, end, .5)):
        floor = _floor(walk.mesh, point)
        if (floor is None or abs(floor - last) > .55 or abs(floor - core[2]) > limit
                or any(math.dist(point, obj) < 6. for obj in hazards)):
            return None
        last = floor
    if abs(last - core[2]) > 2.5:
        return None
    plan = walk.plan(origin, end, radius=1.5, heights=(start[2], last))
    if plan.status not in ('straight', 'mesh') or plan.points != [end]:
        return None
    return (*end, last)


def purification_target(ui, target):
    """Change only the stop position and elevation. An unsafe pad leaves the ordinary route intact."""
    point = LOOKOUTS.get(target.ref)
    if (not point or target.kind != 'minigame' or target.spawner != 3 or target.plane != 100000
            or game_lang() != 'cn' or ui.nav_fly_has_stamina is not False or not ui._has_nav_context()):
        return target
    spec = minigame_spec(target.ref)
    if (not spec or spec.is_three_star or spec.forbid_fly or spec.forbid_mount or target != spec.to_route_target()
            or len(spec.objects_by_tag('core')) != 1 or spec.objects_by_tag('core')[0].spawner != 6021280):
        return target
    core = spec.object_world_pos(spec.objects_by_tag('core')[0])
    scale = load_map(spec.plane).px_per_m
    distance = math.dist(point, target.position)
    if (math.dist(point, core[:2]) <= 20. + RADIUS or (distance - RADIUS) * scale < MIN_RADAR_RADIUS_PX
            or (distance + RADIUS) * scale > RADAR_SPECS['minigame'][2]
            or any(other.id != spec.id and math.dist(other.pos[:2], target.position) * scale < 32.
                   for other in minigame_specs(spec.plane))):
        return target
    if any(ui.nav_gate_at(spec.plane, p) for p in (point, core[:2], target.position)):
        return target
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.vertex_y is None or mesh.tags is None:
        return target
    y = _floor(mesh, point)
    if y is None or abs(y - core[2]) > 4. or not _clear_pad(walk, point, y):
        return target
    hazards = _hazards(spec)
    if (any(math.dist(point, p) < 20. for p in hazards)
            or not _entry(ui, walk, (*point, y), core, hazards)):
        return target
    return replace(target, position=point, height=y)


def _other_tent(image, fix, spec):
    """Reject another tent beside the predicted location, including one absent from the catalogue."""
    mp = load_map(spec.plane)
    original = mp.world_to_image(*spec.pos[:2])
    player = mp.world_to_image(*fix.position)
    x, y = [round(a + b + c - d) for a, b, c, d in zip(MINIMAP_CENTER, MINIMAP_CENTER_OFFSET, original, player)]
    area = cv2.cvtColor(image[y-30:y+31, x-28:x+29], cv2.COLOR_RGB2GRAY)
    for asset in (MG_MARKER_COMPLETE, MG_MARKER_PENDING):
        for template in get_button(asset).templates:
            response = cv2.matchTemplate(area, template.image_luma, cv2.TM_CCOEFF_NORMED)
            ys, xs = np.where(response >= .79)
            if np.any((xs-20)**2 + (ys-20)**2 > 4**2):
                return True
    return False


def _quiet(ui):
    image = ui.device.image
    return (getattr(image, 'shape', None) == (720, 1280, 3) and ui.is_in_main() and not ui.appear(POPUP_CONFIRM)
            and not ui.is_flying() and not ui.is_field_combat() and not ui.is_combo() and not ui.is_auto_fighting()
            and not ui._mg_is_challenge_hud() and not ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.75)
            and not enemy_bars(image) and not _close_plate(image) and not _protected(ui))


def inspect_purification(ui, spec, stop):
    """Return None only after a safe approach to the live objective. Never interact from the lookout."""
    if (spec.id not in LOOKOUTS or spec != minigame_spec(spec.id)
            or stop.position != LOOKOUTS[spec.id] or stop.target != purification_target(ui, spec.to_route_target())
            or stop.target.position != stop.position or not _quiet(ui)):
        return SKIP
    if ui.is_mounted():
        ui._mg_dismount()
    walk = ui.nav_walk(spec.plane)
    core = spec.object_world_pos(spec.objects_by_tag('core')[0])
    view = previous = None
    unknown = 0
    for _ in ui.loop(skip_first=False, timeout=Timer(6., count=3)):
        if not _quiet(ui) or ui.is_mounted():
            return SKIP
        image = ui.device.image
        fix = ui.minimap.update(image, rotation=False)
        here = fix.position
        if (here is None or not fix.local or fix.plane != spec.plane or not all(map(math.isfinite, here))
                or not (fix.similarity >= .8 and fix.inlier >= .5) or math.dist(here, stop.position) > RADIUS
                or ui.nav_gate_at(spec.plane, here) or ui.field_special_kibo() is not None):
            return SKIP
        y, tracked = _floor(walk.mesh, here), ui.nav_height_here(here)
        if (y is None or abs(y - stop.target.height) > 1.25 or (tracked is not None and abs(tracked - y) > 1.25)
                or _other_tent(image, fix, spec)):
            return SKIP
        sample = image[60:600:8, 150:1100:8]
        if view is not None and np.count_nonzero(cv2.absdiff(view, sample).max(axis=2) > 20) < 8:
            continue
        view = sample.copy()
        state = completed_marker(image, fix, spec)
        stable = previous is not None and previous[0] is state and math.dist(previous[1], here) <= .35
        previous = state, here
        unknown = unknown + 1 if stable and state is None else 0
        if not stable:
            continue
        if state is True:
            ui._mg_checked_camp = spec.id
            logger.info(f'T03 pl={spec.id}: verified completion tick at the original marker from {here}')
            return DONE
        # A bare tent or three inconclusive views only permit an ordinary
        # approach. They say nothing about completion, waves or rewards.
        if state is None and unknown < 2:
            continue
        goal = _entry(ui, walk, (*here, y), core, _hazards(spec))
        if goal is None or not _quiet(ui):
            return SKIP
        logger.info(f'T03 pl={spec.id}: approach the purification field at {goal[:2]} from {here}')
        if not ui._mg_move_to(spec.plane, goal, threshold=1.5, speed='walk', allow_fly=False, timeout=22.):
            return FAILED
        return None
    return FAILED
