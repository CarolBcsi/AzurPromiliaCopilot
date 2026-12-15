"""Approach the south stack from the open side of the courtyard on the town course."""
import math

from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.data import minigame_spec


def _clear(ui, spec, walk, start, end):
    line = walk.line(start, end)
    if (line.is_blocked or line.water or line.steep
            or not ui.nav_flight_clear_of_gates(spec.plane, start, end)):
        return False
    pair = [spec.object_world_pos(o)[:2] for o in spec.objects_by_tag('npc', 'qb')]
    y = _floor(walk.mesh, start)
    # 11:25:26: the chick stood at (672.73, 517.69), 0.4 m off the mesh edge
    # beside the garden post. Allow that much off the mesh at the start only.
    edge = .6 if y is None else 0.
    for point in _samples(start, end, .25):
        floor = _floor(walk.mesh, point)
        if floor is None and math.dist(start, point) <= edge:
            continue
        if (floor is None or not 203.2 <= floor <= 204.6 or (y is not None and abs(floor - y) > .3)
                or any(math.dist(point, o) < min(2., math.dist(start, o)) for o in pair)):
            return False
        y = floor
    return y is not None and 203.2 <= y <= 204.6


def opening(ui, spec, here, seeds):
    """Only for the original ground start. Take neither the solid west wall nor a shortcut through Guagua."""
    if (spec.id != 20010 or game_lang() != 'cn' or spec != minigame_spec(20010)
            or spec.plane != 101000 or not ui._has_nav_context() or len(seeds) != 26):
        return None
    stack = sorted(p for p in seeds if p[:2] == (675.049, 494.323))
    # 12-15 11:25: after walking round Guagua for the transformation row the
    # chick started at (672.73, 517.69), west of the old window, and the
    # first pulse west ran into the garden fence. Start from either side.
    if ([p[2] for p in stack] != [205.189, 208.079, 210.429]
            or not 672.2 <= here[0] <= 674.65 or not 516.3 <= here[1] <= 518.1):
        return None
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.tags is None or mesh.vertex_y is None:
        return None
    # 10:10: a westward pulse stopped at (672.65, 517.61). The gate
    # south of the pair and the passage west of the next wall are clear.
    corners = [(676.6, 517.7), (676.6, 512.45), (671.3, 512.45), (671.3, 505.)]
    # From the west the straight line east passes 1.44 m from Guagua.
    # Go round the north side of the pair first.
    for lead in ([], [(673.85, 518.6)]):
        points = [here, *lead, *corners, stack[0][:2]]
        if all(_clear(ui, spec, walk, a, b) for a, b in zip(points, points[1:])):
            return stack[0], [*lead, *corners]
    return None


def courtyard_step(ui, spec, start, end):
    """Recheck the actual position after a stride before cutting a corner or steering again."""
    return _clear(ui, spec, ui.nav_walk(spec.plane), start, end)
