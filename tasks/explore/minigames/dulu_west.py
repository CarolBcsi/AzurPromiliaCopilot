"""PL20002: get behind the western Dulu without sending it toward the retaining wall."""
import math

import cv2
import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from module.base.lang import game_lang
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.cage_route import _floor
from tasks.explore.minigames.camp_chest import _saddle_colour
from tasks.explore.minigames.camps import _close_plate, _protected
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.dulu import _flank_clearance, _lineup, escort_hud, herd_locked
from tasks.explore.minigames.herd_route import _dry_lane
from tasks.map.route.target import select_targets

HERD = ((389.097, 425.86, 206.311), (412.847, 422.81, 204.777), (418.407, 411.87, 204.029))
PEN = (393.887, 407.66, 206.135)
TURN = (382., 443.)
REAR = (386., 435.)


def _route(ui, walk, start, end, obstacles):
    """The straight chord is not the walk. Certify the planner's ground route around the wall."""
    heights = _floor(walk.mesh, start), _floor(walk.mesh, end)
    if None in heights:
        return False
    plan = walk.plan(start, end, radius=1., heights=heights)
    if (plan.status not in ('mesh', 'straight') or not plan.points or plan.points[-1] != end
            or len(plan.points) > 32):
        return False
    length = 0.
    for point in plan.points:
        if (hasattr(point, 'kind') or not all(map(math.isfinite, point)) or ui.nav_gate_at(walk.plane, point)
                or _flank_clearance(start, point, obstacles) < 7.5 or not _dry_lane(ui, walk, start, point)):
            return False
        length += math.dist(start, point)
        start = point
    return length <= (60. if end == TURN else 12.)


def _batch(ui, spec, here):
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return None
    # 14:58:21: the nominal west flank routed through (389.1,421.4),
    # 4.46 m from the animal. The northern turn stays outside all three
    # flight zones. The old 1.5 m arrival disc intersected the wall.
    animals = [p[:2] for p in HERD]
    obstacles = animals + [o.position for o in select_targets(
        spec.plane, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
        if math.dist(o.position, spec.pos[:2]) <= 70.]
    if (_lineup(REAR, animals[0], PEN) or not _dry_lane(ui, walk, REAR, animals[0])
            or not _route(ui, walk, here, TURN, obstacles) or not _route(ui, walk, TURN, REAR, obstacles)):
        return None
    batch = []
    for point in (TURN, REAR):
        for i in range(16):
            angle = i * math.tau / 16
            edge = point[0] + math.cos(angle), point[1] + math.sin(angle)
            if (not _dry_lane(ui, walk, point, edge) or ui.nav_gate_at(spec.plane, edge)
                    or _flank_clearance(point, edge, obstacles) < 7.5):
                return None
        batch.append(((*point, _floor(mesh, point)), 1.))
    return batch


def west_approach(ui, spec, ordered, pen, budget):
    """Only before the first drive. A detour never counts as delivery."""
    from tasks.explore.minigames.escort import _herd_count

    if (game_lang() != 'cn' or spec.id != 20002 or spec != minigame_spec(20002) or spec.plane != 101000
            or spec.type != 26 or pen != PEN or tuple(ordered) != HERD or not ui._has_nav_context()
            or [spec.object_world_pos(o) for o in spec.objects_by_tag('trigger')] != [PEN]
            or sorted(spec.object_world_pos(o) for o in spec.objects_by_tag('qibo') if o.spawner == 112) != list(HERD)):
        return None
    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(6., count=3)):
        image = ui.device.image
        if (budget.reached() or getattr(image, 'shape', None) != (720, 1280, 3) or not ui.is_in_main()
                or not escort_hud(ui) or ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD) or ui.is_mounted()
                or ui.is_flying() or ui.is_field_combat() or ui.is_auto_fighting() or ui.is_combo()
                or herd_locked(ui) or _saddle_colour(image) != 'white' or enemy_bars(image)
                or not ui.is_hp_bar() or not .98 <= ui.hp_ratio() <= 1.):
            return None
        fix = ui.minimap.update(image, rotation=False)
        if _protected(ui) or _close_plate(image):
            return None
        here = fix.position
        if (not fix.local or fix.plane != spec.plane or here is None
                or not (fix.similarity >= .68 and fix.inlier >= .42)):
            previous = None
            continue
        if (not math.dist(here, (393.877, 411.08)) <= 2.6 or ui.nav_gate_at(spec.plane, here)
                or _herd_count(ui, 3) != 0):
            return None
        sample = image[120:540:8, 240:1060:8]
        if previous is not None and math.dist(previous[0], here) <= .3:
            if np.count_nonzero(cv2.absdiff(sample, previous[1]).max(axis=2) > 20) < 8:
                continue
            batch = _batch(ui, spec, here)
            if not batch or budget.reached() or _protected(ui) or _close_plate(image):
                return None
            logger.info(f'T26 pl=20002: reach the western rear around the north end from {here}')
            return batch
        previous = here, sample.copy()
    return None
