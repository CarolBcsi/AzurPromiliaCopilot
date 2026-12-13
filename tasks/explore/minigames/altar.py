"""T14 辉印祭坛. Child puzzles repair a pillar, only the parent awards chests."""
from __future__ import annotations

import math
import re
from dataclasses import replace

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK, MG_SUBMAP_RESTART
from module.base.words import has_word
from module.ocr.ocr import Ocr
from tasks.explore.minigames.data import (
    MinigameSpec,
    minigame_spec,
    solve_t08_tile_walk,
    solve_t09_pillar_toggles,
    solve_t13_monument_square,
)
from tasks.explore.minigames.solvers_extra import (
    T14_PILLAR_HAMILTONIAN,
    child_playable_spec,
    parse_t14_child_ids,
)
from tasks.map.world.world import DONE, FAILED, SKIP

OCR_ALTAR_GOALS = Ocr((22, 246, 403, 376), name='OCR_ALTAR_GOALS')
REPAIR = ('修复', '修复石柱')
RINGS = ('上层', '中层', '下层')


def fire_child_plan(spec: MinigameSpec):
    """The altar's rules use playable object IDs. In PL10174 ID zero is the totem, not a fire."""
    params = spec.parsed_params()
    parent_id = params.get('parentPlayableId', '')
    if not parent_id.isdigit():
        return None
    parent = minigame_spec(int(parent_id))
    if not parent or parent.type != 14 or spec.id not in parse_t14_child_ids(parent):
        return None
    fires = spec.objects_by_tag('sz')
    indices = {o.idx: i for i, o in enumerate(fires)}
    if not fires or len(indices) != len(fires) or any(o.spawner != 6021523 for o in fires):
        return None
    totems = {o.idx for o in spec.objects_by_spawner(30100)}
    try:
        initial = [int(t) for t in params['defaultActiveIndexStr'].split(',')]
        active = [str(indices[i]) for i in initial if i not in totems]
        rules = []
        for raw in params['mutualExclusionStr'].split('-'):
            src, dst = raw.split(':')
            targets = ','.join(str(indices[int(i)]) for i in dst.split(','))
            rules.append(f'{indices[int(src)]}:{targets}')
    except (ValueError, KeyError):
        return None
    dense = replace(spec, str_param=f'defaultActiveIndexStr#{",".join(active)}|mutualExclusionStr#{"-".join(rules)}',
                    flt_param='', int_param='')
    return solve_t09_pillar_toggles(dense)


def altar_board_plan(child):
    """Map the rectangular 10215 board onto the existing square solver and restore exact tile positions."""
    params = child.parsed_params()
    try:
        width, depth = (float(params[k]) for k in ('ChessboardColumnSize', 'ChessboardRowSize'))
    except (ValueError, KeyError):
        return None
    floor = child.objects_by_spawner(6021490, 6021500)
    if not floor or not (1 <= width <= 5 and 1 <= depth <= 5):
        return None
    origin = floor[0]
    for tile in floor[1:]:
        dx, dz = tile.dx - origin.dx, tile.dz - origin.dz
        length = math.hypot(dx, dz)
        if abs(length - width) < .02:
            ux, uz = dx / length, dz / length
            break
    else:
        return None
    cells = {}
    objects = []
    for obj in [*floor, *child.objects_by_tag('box')]:
        dx, dz = obj.dx - origin.dx, obj.dz - origin.dz
        u, v = (dx * ux + dz * uz) / width, (dz * ux - dx * uz) / depth
        if max(abs(u - round(u)), abs(v - round(v))) > .03:
            return None
        key = round(u) * 3, round(v) * 3
        if obj.tag == 'box':
            if key not in cells:
                return None
        elif key in cells:
            return None
        else:
            cells[key] = child.object_world_pos(obj)
        objects.append(replace(obj, dx=key[0], dz=key[1], dy=0))
    plan = solve_t13_monument_square(replace(child, pos=(0., 0., 0.), objects=tuple(objects)))
    if not plan:
        return None
    for step in plan:
        if step['action'] == 'toggle_za':
            step['pos'] = cells[step['pos'][:2]]
        else:
            source = cells[step['box_pos'][:2]]
            target = cells[step['to_pos'][:2]]
            scale = 1.75 / math.dist(source[:2], target[:2])
            stand = tuple(a + (a - b) * scale for a, b in zip(source, target))
            step.update(box_pos=source, to_pos=target, stand_pos=stand)
    return plan


def _active(ui):
    return (ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.76)
            or ui.appear(MG_SUBMAP_RESTART, similarity=.78))


def repaired(rows):
    """Read only the altar's aggregate repair objective. A child counter may also end in /3."""
    values = set()
    for row in rows:
        text = ''.join(row.ocr_text.split())
        if '石柱' not in text or not has_word(text, '修复'):
            continue
        match = re.search(r'(?<!\d)([0-3])[/／]3(?!\d)', text)
        if match:
            values.add(int(match[1]))
    return next(iter(values)) if len(values) == 1 else None


def _count(ui, wait=3.0):
    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(wait)):
        if not ui.is_in_main() or not _active(ui):
            previous = None
            continue
        now = repaired(OCR_ALTAR_GOALS.detect_and_ocr(ui.device.image))
        if now is not None and now == previous:
            return now
        previous = now
    return None


def _press(ui, pos, labels, *, layer=None):
    """Require one exact stable action at a stationary position. Never substitute a different layer."""
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    previous = None
    for _ in ui.loop(skip_first=False, timeout=Timer(3.5)):
        if not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_field_combat():
            return False
        if (layer is not None or labels == REPAIR) and not _active(ui):
            return False
        fix = ui.minimap.update(ui.device.image, rotation=False)
        if (fix.position is None or fix.similarity < .68 or fix.inlier < .42
                or math.dist(fix.position, pos[:2]) > 2.8):
            previous = None
            continue
        rows = [r for r in OCR_MG_INTERACT.detect_and_ocr(ui.device.image) if r.ocr_text.strip() in labels]
        if layer is not None:
            if sorted(r.ocr_text.strip() for r in rows) != sorted(RINGS):
                previous = None
                continue
            rows = [r for r in rows if r.ocr_text.strip() == RINGS[layer]]
        if len(rows) != 1:
            previous = None
            continue
        row = rows[0]
        if previous is not None:
            last_pos, last_text, last_centre = previous
            if (math.dist(fix.position, last_pos) <= .45 and row.ocr_text == last_text
                    and math.dist(row.center, last_centre) <= 8):
                ui.device.click(row.button)
                if layer is None:
                    ui._mg_settle(.85)
                return True
        previous = fix.position, row.ocr_text, row.center
    return False


def _walk(ui, spec, position, radius=2.1):
    if not ui._mg_move_to(spec.plane, position, threshold=radius, allow_fly=not spec.forbid_fly, timeout=28.):
        return False
    ui._mg_dismount()
    if not ui.is_in_main() or ui.appear(POPUP_CONFIRM):
        return False
    fix = ui.minimap.update(ui.device.image, rotation=False)
    if fix.position is None or fix.similarity < .68 or fix.inlier < .42:
        return False
    height = ui.nav_height_here(fix.position)
    return (math.dist(fix.position, position[:2]) <= radius + .5
            and (height is None or abs(height - position[2]) <= 3.))


def _rotary(ui, spec, pos, before):
    """Without a live response to a turn, never continue through the remaining combinations."""
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    if not _walk(ui, spec, pos):
        return FAILED
    for layer in T14_PILLAR_HAMILTONIAN:
        if not _press(ui, pos, RINGS, layer=layer):
            return FAILED
        # Require a full disappearance/reappearance cycle before another turn. A lone
        # missed OCR read must not advance the sequence.
        absent = 0
        for _ in ui.loop(skip_first=False, timeout=Timer(3.5)):
            if not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or not _active(ui):
                return FAILED
            labels = {r.ocr_text.strip() for r in OCR_MG_INTERACT.detect_and_ocr(ui.device.image)}
            if not labels.intersection(RINGS):
                absent += 1
                if absent >= 2 and _count(ui, wait=1.5) == before + 1:
                    return DONE
            elif absent >= 2 and labels.issuperset(RINGS):
                break
            else:
                absent = 0
        else:
            return FAILED
    return FAILED


def _child(ui, child, before):
    """Run the child interaction, leaving repair and its verification to the parent."""
    if child.objects_by_spawner(6021523):
        return ui.solve_t09_spirit_steps(child)
    if child.objects_by_spawner(6040720):
        from tasks.explore.minigames.tiles import TileWalk

        path = solve_t08_tile_walk(child)
        if not path:
            return FAILED
        # The child has no reward object. Reuse the walk and counter without the chest
        # stage, and never press the parent restart button while on a child.
        board = TileWalk(ui, replace(child, can_restart=False))
        return DONE if board.walk(path) else FAILED
    if child.objects_by_spawner(6021490):
        from tasks.explore.minigames.monument import MonumentSquare

        plan = altar_board_plan(child)
        if not plan:
            return SKIP

        class AltarBoard(MonumentSquare):
            def _reward(self):
                # The last verified slide merely permits checking the repair. No local chest.
                return DONE

        return AltarBoard(ui, child).run(plan)
    if child.objects_by_spawner(99010):
        if ui.field_special_kibo() is not None:
            return SKIP
        result = ui.field_fight(timeout=90, provoke=False, shiny_action='abort')
        if result in ('shiny', 'shiny_starlink', 'avoid'):
            return SKIP
        return DONE if result == 'win' else FAILED
    # Both spawners use blueprint 300088 and altar_organ_03/06 (列序石柱).
    # Never attack them or cast an unrelated Kibo puzzle ability.
    pillars = child.objects_by_spawner(6021530, 6040900)
    if pillars:
        # Stop on the first unverified action. Two nearby pillars can belong to the same
        # objective. Only the aggregate count can establish that the objective advanced.
        obj = min(pillars, key=lambda p: math.hypot(p.dx, p.dz))
        return _rotary(ui, child, child.object_world_pos(obj), before)
    return SKIP


def altar(ui, spec: MinigameSpec):
    """Activate the parent, resolve each objective, and require three verified repairs before claiming."""
    ids = parse_t14_child_ids(spec)
    main = spec.objects_by_tag('main')
    if len(set(ids)) != 3 or len(main) != 1:
        return SKIP
    children = [child_playable_spec(spec, cid) for cid in ids]
    for cid, child in zip(ids, children):
        if (child is None or child.type != 39 or child.id != cid or len(child.objects_by_spawner(30100)) != 1
                or child.parsed_params().get('parentPlayableId', str(spec.id)) != str(spec.id)):
            return SKIP
    origin = spec.object_world_pos(main[0])
    if not _walk(ui, spec, origin, 2.2):
        return FAILED
    if not _active(ui):
        if not _press(ui, origin, ('调查', '开启玩法', '开启挑战')):
            return FAILED
        if not ui.is_in_main():
            ui._mg_dismiss_intro(start_drawer=False)
    count = _count(ui)
    if count is None:
        logger.info(f'T14 pl={spec.id}: parent repair count unavailable')
        return FAILED
    if count in (1, 2):
        # The game permits free choice of which pillar to repair. Never assume a partial
        # count means the first N children in asset order have been solved.
        logger.info(f'T14 pl={spec.id}: {count}/3 repairs, child identities not confirmed')
        return FAILED
    if count == 0:
        for before, child in enumerate(children):
            pillar = child.object_world_pos(child.objects_by_spawner(30100)[0])
            logger.info(f'T14 pl={spec.id}: child {child.id} at {pillar}, {before}/3')
            if not _walk(ui, child, pillar, 2.5):
                return FAILED
            if _count(ui) != before:
                return FAILED
            # A bare pillar has no puzzle in the data. Use its own verified repair prompt.
            if len(child.objects) > 1:
                result = _child(ui, child, before)
                if result != DONE:
                    return SKIP if result == SKIP else FAILED
                current = _count(ui)
                if current == before + 1:
                    continue
                if current != before:
                    return FAILED
                if not _walk(ui, child, pillar, 2.5):
                    return FAILED
            if not _press(ui, pillar, REPAIR) or _count(ui, wait=5.) != before + 1:
                return FAILED
        if not _walk(ui, spec, origin, 2.2):
            return FAILED
    return ui._mg_claim_all_rewards(spec, require_chest=True)
