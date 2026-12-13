"""T29 奇波群落. First clear the groups, then recover the stronghold's own treasure."""
from __future__ import annotations

import math
import re
import time

import numpy as np
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_STRONGHOLD_TREASURE, MG_SUBMAP_CHALLENGE_CHECK
from module.ocr.ocr import Ocr
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.data import minigame_specs
from tasks.map.keywords import WorldInteraction_30, WorldInteraction_120, WorldInteraction_124
from tasks.map.route.objects import load_objects
from tasks.map.world.world import DONE, FAILED, SKIP

OCR_STRONGHOLD_GROUPS = Ocr((164, 249, 207, 277), name='OCR_STRONGHOLD_GROUPS')
OCR_STRONGHOLD_TREASURE = Ocr((138, 279, 180, 305), name='OCR_STRONGHOLD_TREASURE')


def _counter(raw, total):
    # PL11018: the slash of the completed green 3/3 compresses to 313.
    match = re.fullmatch(r'([0-9])[/／1]([0-9])', raw.replace(' ', ''))
    if match and int(match[2]) == total and int(match[1]) <= total:
        return int(match[1])
    return None


def _checked(image, y):
    red, green, blue = np.moveaxis(image[y - 9:y + 10, 35:53].astype(np.int16), 2, 0)
    return np.count_nonzero((green > 120) & (green - red > 45) & (green - blue > 8)) >= 60


def progress(ui, groups):
    if not (ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=0.75) and ui.appear(MG_STRONGHOLD_TREASURE)):
        return None
    image = ui.device.image
    cleared = _counter(OCR_STRONGHOLD_GROUPS.ocr_single_line(image), groups)
    found = _counter(OCR_STRONGHOLD_TREASURE.ocr_single_line(image), 1)
    if cleared is None or found is None:
        return None
    if (cleared == groups) != _checked(image, 263) or bool(found) != _checked(image, 291):
        return None
    return cleared, found


def _other_interactions(spec, target):
    """Exclude competing interactions, including eggs which can share a nest with the treasure."""
    obstacles = []
    objects = load_objects(spec.plane)
    for category, rows in objects.objects.items():
        for x, z, y, ident, spawner, *_ in rows:
            # 550000 is a decorative egg without interactions. The adjacent 550001
            # and 55201x are collectible eggs, world_interact 30 (1 m).
            if ident == spec.wm_id or spawner == 550000:
                continue
            if math.dist((x, z), target[:2]) <= 4.5 and abs(y - target[2]) <= 2.5:
                radius = WorldInteraction_30.range if category == 'kibo_egg' else 2.0
                obstacles.append(((x, z), radius + 0.3))
    for other in minigame_specs(spec.plane):
        if math.dist(other.pos[:2], target[:2]) > other.range + 5:
            continue
        for obj in other.objects:
            if other.id == spec.id and (obj.spawner in (6040908, 6040909) or obj.tag == 'monster'):
                continue
            x, z, y = other.object_world_pos(obj)
            if math.dist((x, z), target[:2]) <= 4.5 and abs(y - target[2]) <= 2.5:
                obstacles.append(((x, z), 2.3))
    return obstacles


def approach_point(target, obstacles):
    """Pick a point on the free side, inside the 2 m range but outside neighbouring prompts."""
    if not obstacles:
        return target
    x, z, y = target
    options = [(x + math.sin(i * math.pi / 12), z + math.cos(i * math.pi / 12), y) for i in range(24)]
    return max(options, key=lambda p: min(math.dist(other, p[:2]) - r for other, r in obstacles))


def _position(ui, spec, target, obstacles):
    fix = ui.minimap.update(ui.device.image, rotation=False)
    here = fix.position
    if (here is None or fix.plane != spec.plane or not fix.local
            or fix.similarity < 0.68 or fix.inlier < 0.42):
        return None
    height = ui.nav_height_here(here)
    if height is None or abs(height - target[2]) > 1.6:
        return None
    clearance = min((math.dist(here, other) - r for other, r in obstacles), default=math.inf)
    if clearance <= 0:
        return None
    # PL11021: 16 fresh readings gave 1.42–1.44 m to the treasure and
    # 1.92–1.94 m to the nearby egg. Keep 0.5 m inside the actual 2 m action
    # radius only when also at least 0.5 m outside every buffered obstacle.
    radius = 1.4
    if spec.objects_by_spawner(6040909) and obstacles and clearance >= 0.5:
        radius = min(WorldInteraction_120.range, WorldInteraction_124.range) - 0.5
    if math.dist(here, target[:2]) > radius:
        return None
    return here


def _treasure_row(image):
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    # ？？？ is an actual 2 m action-77 row (world_interact 124). The unrelated
    # 神秘的蛋？？ is action 12. Do not select either row if there is more than one.
    rows = OCR_MG_INTERACT.detect_and_ocr(image)
    if len(rows) != 1:
        return None
    row = rows[0]
    x, y = row.center
    if not 774 <= x <= 920 or abs(y - 364) > 10:
        return None
    text = row.ocr_text.replace(' ', '').replace('？', '?')
    for action in (WorldInteraction_120, WorldInteraction_124):
        if action.action == 77 and action.range == 2 and text == action.cn.replace('？', '?'):
            return action.id, row.button
    return None


def _combat(ui):
    return bool(ui.is_field_combat() or ui.is_combo() or enemy_bars(ui.device.image))


def _nest_path(ui, spec, here, point):
    """Verify a longer on-foot re-entry, never use a guessed layer to authorise an interaction."""
    from tasks.map.route.navmesh import WATER_TAG

    mesh = getattr(ui.nav_walk(spec.plane), 'mesh', None)
    if mesh is None or mesh.vertex_y is None:
        return False
    # PL11021 at 10:08:17: the marker height was 172.66 m, but the
    # only walkable layer at the actual landing was 159.2 m (nest 159.8).
    triangles = [t for t in mesh.candidates(here) if mesh.contains(t, here)]
    if not triangles or any(mesh.tags[t] == WATER_TAG for t in triangles):
        return False
    heights = [float(mesh.height(t, here)) for t in triangles]
    if max(heights) - min(heights) > .8 or abs(heights[0] - point[2]) > 3.:
        return False
    route = mesh.route(here, point[:2], heights=(heights[0], point[2]), radius=1.3)
    if route.status != 'mesh' or not route.points:
        return False
    # PL11021 and PL20094 have a small jump into the nest. Never drop
    # onto a lower floor or circle the entire cliff to look for a HUD.
    length = 0.
    prev = here
    for pos in route.points:
        if hasattr(pos, 'kind') and (pos.kind not in ('jump', 'step') or abs(pos.height) > 1.6):
            return False
        if not ui.nav_flight_clear_of_gates(spec.plane, prev, pos):
            return False
        length += math.dist(prev, pos)
        prev = pos
    return length <= math.dist(here, point[:2]) + 6.


def _reenter(ui, spec, target):
    """An arrival at the route marker can leave the nest outside the objective trigger."""
    fix = ui.minimap.update(ui.device.image, rotation=False)
    if (fix.position is None or not fix.local or fix.plane != spec.plane
            or fix.similarity < .68 or fix.inlier < .42):
        return False
    distance = math.dist(fix.position, target[:2])
    if not 2.5 < distance <= 21. or math.dist(fix.position, spec.pos[:2]) > spec.range:
        return False
    point = approach_point(target, _other_interactions(spec, target))
    if distance <= 8.:
        height = ui.nav_height_here(fix.position)
        if height is None or abs(height - target[2]) > 3.:
            return False
    elif not _nest_path(ui, spec, fix.position, point):
        logger.info(f'T29 pl={spec.id}: no short same-layer path to the nest from {fix.position}')
        return False
    logger.info(f'T29 pl={spec.id}: recheck the objective near the nest from {fix.position}, {distance:.1f}m')
    ui._mg_move_to(spec.plane, point, threshold=1.5 if distance <= 8. else 3.,
                   speed='walk' if distance <= 8. else 'run', allow_fly=False,
                   timeout=9. if distance <= 8. else 20.)
    return True


def _claim(ui, spec, target, groups):
    obstacles = _other_interactions(spec, target)
    point = approach_point(target, obstacles)
    fix = ui.minimap.update(ui.device.image, rotation=False)
    if (fix.position is None or fix.plane != spec.plane or not fix.local
            or fix.similarity < .68 or fix.inlier < .42):
        return FAILED
    # PL11021: the detour around a tree ended 6m from the treasure, after spending
    # the whole timeout walking to the first bend. Approach the nest in two stages.
    if math.dist(fix.position, point[:2]) > 8.:
        ui._mg_move_to(spec.plane, point, threshold=3.0, speed='run', allow_fly=False, timeout=24.)
        if not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or _combat(ui):
            return FAILED
        if ui.field_special_kibo() is not None or ui.field_kibo_plates():
            return SKIP
        fix = ui.minimap.update(ui.device.image, rotation=False)
        if (fix.position is None or not fix.local or fix.similarity < .68 or fix.inlier < .42
                or math.dist(fix.position, point[:2]) > 8.):
            return FAILED
    if not ui._mg_move_to(spec.plane, point, threshold=0.65, speed='walk', allow_fly=False, timeout=12.):
        if not ui.is_in_main() or _position(ui, spec, target, obstacles) is None:
            return FAILED
    previous = None
    for _ in ui.loop(skip_first=False, timeout=8.):
        if not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or _combat(ui):
            return FAILED
        if ui.field_special_kibo() is not None or ui.field_kibo_plates():
            return SKIP
        here = _position(ui, spec, target, obstacles)
        if here is None or progress(ui, groups) != (groups, 0):
            previous = None
            continue
        row = _treasure_row(ui.device.image)
        if row is None:
            previous = None
            continue
        if previous and previous[0] == row[0] and math.dist(previous[1], here) < 0.4:
            logger.info(f'T29 pl={spec.id}: at {here}, treasure action {row[0]}, cleared {groups}/{groups}')
            ui.device.click(row[1])
            break
        previous = row[0], here
    else:
        return FAILED

    # One click only. PL11018 showed the green 1/1 for only one captured frame
    # before the quest tracker replaced it. Require both green ticks and a second
    # reading or a clean HUD transition after the verified 0/1 -> 1/1 change.
    completed = False
    for _ in ui.loop(skip_first=False, timeout=8.):
        if ui.appear(POPUP_CONFIRM) or not ui.is_in_main():
            return FAILED
        state = progress(ui, groups)
        if completed and (state == (groups, 1) or (state is None and not ui._mg_is_challenge_hud())):
            logger.info(f'T29 pl={spec.id}: treasure counter confirmed 1/1')
            return DONE
        completed = state == (groups, 1)
    return FAILED


def clear_stronghold(ui, spec):
    treasure = spec.objects_by_spawner(6040908, 6040909)
    guards = spec.objects_by_tag('monster')
    params = spec.parsed_params()
    if (spec.type != 29 or len(treasure) != 1 or not guards or any(o.spawner != 99010 for o in guards)
            or params.get('challengetag01') != 'puzzle_stronghold_clean'
            or params.get('challengetag02') != 'puzzle_stronghold_chest'):
        return SKIP
    target = spec.object_world_pos(treasure[0])
    ui._mg_dismount()
    remaining = [spec.object_world_pos(o) for o in guards]
    deadline = time.monotonic() + 220
    previous = None
    missed = 0
    first_miss = None
    approached = False
    for _ in ui.loop(skip_first=False, timeout=220.):
        if not ui.is_in_main() or ui.appear(POPUP_CONFIRM):
            return FAILED
        if ui.field_special_kibo() is not None or ui.field_kibo_plates():
            return SKIP
        state = progress(ui, len(guards))
        if state is None:
            previous = None
            if first_miss is None:
                first_miss = time.monotonic()
            missed += 1
            # At 06:05:42 PL11021 showed the quest tracker on five consecutive
            # frames, then both challenge rows at 4.4 s. At 10:08:17 the old
            # four-frame timeout stopped just 1.9 s into that same transition.
            if missed < 4 or time.monotonic() - first_miss < 5.5:
                continue
            if not approached and not _combat(ui):
                approached = True
                if not _reenter(ui, spec, target):
                    return FAILED
                missed = 0
                first_miss = None
                continue
            if missed >= 6:
                return FAILED
            continue
        missed = 0
        first_miss = None
        if state != previous:
            previous = state
            continue
        previous = None
        cleared, found = state
        if found:
            return FAILED
        if cleared == len(guards):
            return _claim(ui, spec, target, len(guards))
        if _combat(ui):
            budget = deadline - time.monotonic()
            if budget < 1:
                return FAILED
            result = ui.field_fight(provoke=False, timeout=min(budget, 110), shiny_action='abort')
            if result in ('shiny', 'shiny_starlink', 'avoid'):
                return SKIP
            if result not in ('win', 'none', 'timeout'):
                return FAILED
            continue
        fix = ui.minimap.update(ui.device.image, rotation=False)
        if (fix.position is None or fix.plane != spec.plane or fix.similarity < 0.68 or fix.inlier < 0.42
                or math.dist(fix.position, spec.pos[:2]) > spec.range or not remaining):
            return FAILED
        guard = min(remaining, key=lambda pos: math.dist(fix.position, pos[:2]))
        remaining.remove(guard)
        if not ui._mg_move_to(spec.plane, guard, threshold=3.0, allow_fly=False, timeout=20.):
            return FAILED
        ui._mg_settle(1.0)
    return FAILED
