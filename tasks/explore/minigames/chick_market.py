"""Use the open west aisle after the ninth seed at the PL10101 log."""
import math

from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff

# 12:42:11: starting on the east edge of the log, a 1.8 s pulse
# ended at (-360.54, -344.53). On the next stride the chick hit the
# stall at (-359.11, -347.06) and stayed there through seven targets.
# Return through the two cleared stacks and enter the south ramp.
_AISLE = ((-371.8, -351.8), (-368.548, -357.542), (-357.55, -355.25))
_SOUTH = (-355.364, -357.99, 107.245)


def market_step(ui, spec, start, end):
    """Test actual ground on both sides of the stall and at the narrow ramp."""
    if (spec.id != 10101 or game_lang() != 'cn' or spec != minigame_spec(10101)
            or end not in (*_AISLE, _SOUTH[:2]) or not all(map(math.isfinite, start))
            or not .1 <= math.dist(start, end) <= 15. or not ui._has_nav_context()
            or not ui.nav_flight_clear_of_gates(spec.plane, start, end)):
        return False
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return False
    line = walk.line(start, end)
    if line.water or line.steep or line.is_blocked:
        return False
    pair = [spec.object_world_pos(o)[:2] for o in spec.objects_by_tag('npc', 'qb')]
    if len(pair) != 2:
        return False
    # The coarse walk line alone marked the blocked approach as
    # passable. Require a continuous dry floor all the way to the turn.
    previous = None
    for p in (start, *_samples(start, end, .1)):
        y = _floor(mesh, p)
        if (y is None or not 104.5 <= y <= 107.25
                or (previous is not None and abs(y - previous) > .18)
                or any(math.dist(p, q) < 2.7 for q in pair)):
            return False
        previous = y
    return True


def market_transfer(ui, spec, fix, seeds, dest, height, total):
    """Return waypoints only for the measured obstructed approach. No input or score change."""
    if (spec.id != 10101 or spec.type != 5 or spec.plane != 100000 or game_lang() != 'cn'
            or spec != minigame_spec(10101) or total != 18 or len(seeds) != 9 or dest != _SOUTH
            or height != 107.256 or not fix.local or fix.plane != spec.plane or fix.position is None
            or fix.camera is None or not (fix.similarity >= .88 and fix.inlier >= .60)
            or not all(map(math.isfinite, (*fix.position, fix.camera)))):
        return []
    # The successful 21:42 crossing started at (-368.74, -338.04)
    # with a 215° camera. Keep that route, including the first long pulse.
    if (math.dist(fix.position, (-368.16, -338.11)) > .45
            or abs(angle_diff(fix.camera, 323.)) > 8.):
        return []
    layout = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz') if o.spawner == 6021410]
    if len(set(layout)) != total or sorted(seeds) != sorted(layout[9:]):
        return []
    points = (fix.position, *_AISLE, dest[:2])
    if all(market_step(ui, spec, p, q) for p, q in zip(points, points[1:])):
        return list(_AISLE)
    return []


def market_corner(ui, spec, here, corner, following):
    """Do not cut across the transformation pair or the blank strip beside the last ramp."""
    if corner not in _AISLE or following != (*_AISLE, _SOUTH[:2])[_AISLE.index(corner) + 1]:
        return False
    return math.dist(here, corner) <= 2.5 and market_step(ui, spec, here, following)
