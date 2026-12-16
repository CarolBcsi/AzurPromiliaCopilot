"""Approach PL10174's two rows of bowls from the dry aisle between them."""

import math

from alasio.base.timer import Timer
from alasio.logger import logger

from module.base.lang import game_lang
from tasks.explore.minigames.altar import _quiet_entrance, fire_child_plan
from tasks.explore.minigames.cage_route import _floor, _samples


def _inside(fires, index, distance):
    """Offset towards the opposite row, perpendicular to this row of five."""
    first = 1 if index <= 5 else 6
    a, b = fires[first], fires[first + 4]
    sign = -1 if first == 1 else 1
    scale = sign * distance / math.dist(a[:2], b[:2])
    return fires[index][0] + (b[1] - a[1]) * scale, fires[index][1] + (a[0] - b[0]) * scale


def _aisle(here, totem, fires, previous, index):
    # A direct walk from the west side stalled against the totem. Routing
    # around the south wall then left the hero outside the row of fires.
    if previous is None:
        if here[0] < totem[0] + 1.:
            yield here[0], totem[1] + math.copysign(2.1, here[1] - totem[1])
        yield -562.2, -23.75
    else:
        yield _inside(fires, previous, 3.2)
    yield _inside(fires, index, 3.2)
    yield _inside(fires, index, 1.55)


def _leg_height(ui, spec, walk, start, end, obstacles):
    line = walk.line(start, end)
    if (line.water or line.steep or line.is_blocked or not ui.nav_flight_clear_of_gates(spec.plane, start, end)):
        return None
    # A departure can start against a solid rim, but must immediately
    # increase clearance. Do not cut through the previous or next bowl.
    for obstacle in obstacles:
        a = math.dist(start, obstacle[:2])
        if a < 1.25 and sum((s - o) * (e - s) for s, e, o in zip(start, end, obstacle)) < 0:
            return None
    height = _floor(walk.mesh, start)
    if height is None:
        return None
    for point in _samples(start, end, .2):
        y = _floor(walk.mesh, point)
        if y is None or abs(y - height) > .4:
            return None
        if any(math.dist(point, o[:2]) < min(1.25, math.dist(start, o[:2])) for o in obstacles):
            return None
        height = y
    return height


def released(ui):
    """PL10174 05:20: the row left during the cast and the lit bowl offered 调查 again two seconds later."""
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    for _ in ui.loop(skip_first=False, timeout=Timer(2.5, count=3)):
        frame = ui.device.image
        if getattr(frame, 'shape', None) != (720, 1280, 3) or not ui.is_in_main():
            return False
        if not any((r.ocr_text or '').replace(' ', '') in ('调查', '調べる')
                   for r in OCR_MG_INTERACT.detect_and_ocr(frame)):
            return True
    return False


def _position(ui, plane):
    """
    Two stationary fixes on changing frames. 12-15 07:52:51 (wave cl): after the second aisle leg the
    watcher saved only two frames in the four seconds of a loaded host and the hero still settled
    between them, so the window ran out. Wait up to six seconds and say why it ends without a fix.
    """
    last = None
    reason = 'timeout'
    for _ in ui.loop(skip_first=False, timeout=Timer(6., count=5)):
        frame = ui.device.image
        if getattr(frame, 'shape', None) != (720, 1280, 3) or not _quiet_entrance(ui):
            logger.info('T14 pl=10174: no quiet frame for the aisle position')
            return None
        # A bright background hid the header for one frame on the way to bowl 6; 19:24:24 (mg-altar8) it stayed hidden
        # over the stairs for the whole window and the visit ended. The header says nothing about where the hero
        # stands: the settled fix decides, and the bowl's own 调查 read (and the counter) still check the challenge.
        fix = ui.minimap.update(frame, rotation=False)
        if (fix.plane != plane or not fix.local or fix.position is None or fix.similarity < .68 or fix.inlier < .42):
            logger.info(f'T14 pl=10174: weak minimap fix {fix.position} {fix.similarity:.2f}/{fix.inlier:.2f}')
            return None
        view = frame[120:540:8, 240:1060:8].tobytes()
        if last and last[1] != view and math.dist(last[0], fix.position) <= .35:
            return fix.position
        reason = 'still moving' if last and math.dist(last[0], fix.position) > .35 else reason
        last = fix.position, view
    logger.info(f'T14 pl=10174: no settled aisle position ({reason})')
    return None


# The first aisle corner south of the totem (08:07:35 reached at (-567.35,-23.23)). Walks aimed at the old start
# (-567.37,-21.15) beside the totem slid off it to the east (13:52, 16:24) into a blocked strip at x -566.7.
_FIRST_START = (-567.4, -23.2)


def approach_altar_fire(ui, spec, node, here):
    """Only approach. The runner must still identify the nearest bowl and read 调查 twice."""
    if spec.id != 10174 or game_lang() != 'cn' or not ui._has_nav_context():
        return None
    plan = fire_child_plan(spec)
    totems = spec.objects_by_spawner(30100)
    fires = {o.idx: spec.object_world_pos(o) for o in spec.objects_by_spawner(6021523)}
    if (spec.type != 39 or spec.plane != 100000 or spec.parsed_params().get('parentPlayableId') != '10200'
            or not plan or node not in plan or [o.idx for o in plan] != [3, 5, 6, 8, 9, 10]
            or len(totems) != 1 or set(fires) != set(range(1, 11))):
        return False
    totem = spec.object_world_pos(totems[0])
    if (math.dist(totem, (-567.63, -21.08, 168.417)) > .1
            or any(not 10. <= math.dist(fires[i][:2], fires[i+4][:2]) <= 12. for i in (1, 6))):
        return False
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return False
    ordinal = plan.index(node)
    prev = plan[ordinal-1].idx if ordinal else None
    origin = fires[prev] if prev else totem
    start = _position(ui, spec.plane)
    if (start is None or math.dist(here, start) > .8 or math.dist(start, origin[:2]) > (2.3 if prev else 3.)
            or (prev and math.dist(start, _inside(fires, prev, 1.55)) > 1.2)):
        logger.info(f'T14 pl=10174: unconfirmed departure before fire {node.idx}')
        return False
    # 10:20:14 (mg-altar7): from (-569.35,-21.15), 2 m west of the totem, the first leg south had no clear
    # floor and the visit ended; 08:07:31 the leg from (-567.37,-21.15) to (-567.4,-23.2) walked. Go to that
    # corner first (offline: clear from all four recorded starts), the aisle goes on from there.
    obstacles = [totem, *fires.values()]
    if prev is None and math.dist(start, _FIRST_START) > .6:
        height = _leg_height(ui, spec, walk, start, _FIRST_START, list(fires.values()))
        if height is None:
            logger.info(f'T14 pl=10174: no clear step from {start} to the first start')
            return False
        # 13:52:03: a .4 m walk stopped at (-566.7,-21.19), .67 m east, and the leg south from there stuck 1.2 m on.
        for _ in range(2):
            ui._mg_move_to(spec.plane, (*_FIRST_START, height), threshold=.25, speed='walk', allow_fly=False,
                           timeout=8.)
            start = _position(ui, spec.plane)
            if start is None:
                return False
            if math.dist(start, _FIRST_START) <= .35:
                break
        else:
            # 15:10:04: two walks stopped at (-568.07,-21.12) against the totem; the leg check below decides.
            logger.info(f'T14 pl=10174: first start not reached, going on from {start}')
    legs = list(_aisle(start, totem, fires, prev, node.idx))
    logger.info(f'T14 pl=10174: inner aisle from {start} towards fire {node.idx}')
    for i, leg in enumerate(legs):
        final = i == len(legs) - 1
        # Keep each step within the direct precision walk's eight-metre limit.
        for end in _samples(start, leg, 6.):
            if math.dist(start, end) <= .45:
                continue
            height = _leg_height(ui, spec, walk, start, end, obstacles)
            if height is None or (final and abs(height - fires[node.idx][2]) > .8):
                logger.info(f'T14 pl=10174: no clear aisle from {start} to {end}')
                return False
            arrived = ui._mg_move_to(spec.plane, (*end, height), threshold=.45 if final else .7,
                                     speed='walk', allow_fly=False, timeout=9.)
            start = _position(ui, spec.plane)
            # 17:18:01 (mg-altar7): arrived .63 m from the third corner, then the settled fix ended the walk; a
            # leg end is a corner, the next leg's own floor check keeps the path honest.
            if start is None or (not final and not arrived) or math.dist(start, end) > 1.6:
                logger.info(f'T14 pl=10174: leg to {end} ended at {start}')
                return False
    target = fires[node.idx]
    gap = math.dist(start, target[:2])
    return (.4 <= gap <= 2.1 and math.dist(start, legs[-1]) <= 1.1
            and all(math.dist(start, p[:2]) >= gap + .25 for k, p in fires.items() if k != node.idx))
