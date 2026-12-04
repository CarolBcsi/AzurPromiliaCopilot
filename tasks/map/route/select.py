"""
Where to start the walk to a target: from where the character stands, or from one of the user's usable landings
after a teleport. One policy for every caller (World.route_leg and world_goto, after a fight), from the mesh's
directed reachability (NavMesh.reaches) and the walk grid's plans (WalkGrid.plan).

    from tasks.map.route.select import choose_start
    choice = choose_start(walk, position, target, landings, radius=3.5)
    if choice.kind == 'teleport':
        ...   # teleport to choice.teleport, then walk choice.path from its landing
    elif choice.kind == 'walk':
        ...   # walk choice.path from here
    else:
        ...   # 'unresolved': no start reaches it, go on with the other targets

Times: walking at WALK_M_PER_S (the 60-walk bench of the whole navigation stack, 94 m per walking minute), a teleport
TELEPORT_S more (the big map, the node, the loading; an estimate). A grid plan where the mesh has no way (an unverified
shortcut) counts GRID_PENALTY times its time, so a landing the mesh reaches wins unless it is much farther.
"""
import math
from typing import NamedTuple

WALK_M_PER_S = 94. / 60.
TELEPORT_S = 25.
GRID_PENALTY = 2.
# Landings planned per choice, the nearest in a straight line among those the mesh reaches (or does not know)
LANDINGS = 6
_UNCONFIRMED_GRID = ('no_route', 'search_limit', 'endpoint_unknown')


class StartChoice(NamedTuple):
    # 'walk', 'teleport' or 'unresolved'
    kind: str
    teleport: object = None
    # WalkPath from the start
    path: object = None
    seconds: float = math.inf


def plan_seconds(path, start):
    """Seconds of a WalkPath from start, GRID_PENALTY for a grid plan the mesh does not confirm"""
    metres, here = 0., start
    for point in path.points:
        metres += math.hypot(point[0] - here[0], point[1] - here[1])
        here = point
    seconds = metres / WALK_M_PER_S
    # A grid way the mesh has none for, or one plan() took over a mesh way with obstacle detours (walk.py,
    # GRID_OVER_DETOUR): unconfirmed by the mesh either way
    if path.status == 'grid' and path.reason in ('no_route', 'search_limit', 'mesh detour longer'):
        seconds *= GRID_PENALTY
    return seconds


def choose_start(walk, position, target, landings=(), radius=0., heights=None):
    """
    Args:
        walk (WalkGrid): the plane's grid (its mesh answers reachability)
        position: (x, z) where the character stands, measured; None if not known (only landings then)
        target: (x, z)
        landings (iterable[Teleport]): the user's usable landing teleports of the plane
        radius (float): the caller's arrival range around the target, metres
        heights: (y of the start, y of the target) where known; with the target's, a landing's start is its
            landing_height, every option keeps to the mesh layers of both ends (the 灯炭矿场 entrance at 208.7 m under
            a cliff at 300 m), and a start whose mesh has no way to the target's layer is left out: the walk grid is
            2D, its way would cross the layers (no start left: 'unresolved', the caller has a way of its own)

    Returns:
        StartChoice:
    """
    mesh = walk.mesh
    target = (float(target[0]), float(target[1]))
    target_y = heights[1] if heights is not None else None
    options = []
    if position is not None:
        here = (float(position[0]), float(position[1]))
        reach = mesh.reaches(here, target, radius=radius, heights=heights) if mesh is not None else None
        if target_y is None or mesh is None or (reach is not False and reach is not None):
            options.append(('walk', None, here, 0., heights))
    ranked = []
    for teleport in landings:
        start = (float(teleport.landing[0]), float(teleport.landing[1]))
        layers = ((getattr(teleport, 'landing_height', 0.) or None), target_y) if target_y is not None else None
        reach = mesh.reaches(start, target, radius=radius, heights=layers) if mesh is not None else None
        if reach is False or (target_y is not None and mesh is not None and reach is None):
            continue
        ranked.append((math.hypot(target[0] - start[0], target[1] - start[1]), teleport, start, layers))
    for _, teleport, start, layers in sorted(ranked, key=lambda r: r[0])[:LANDINGS]:
        options.append(('teleport', teleport, start, TELEPORT_S, layers))
    best = StartChoice('unresolved')
    best_tier = 2
    # The straight line is the least a walk takes: plan in that order, none whose least cannot beat the best verified
    options.sort(key=lambda o: math.hypot(target[0] - o[2][0], target[1] - o[2][1]) / WALK_M_PER_S + o[3])
    for kind, teleport, start, extra, layers in options:
        bound = math.hypot(target[0] - start[0], target[1] - start[1]) / WALK_M_PER_S + extra
        if best_tier == 0 and bound >= best.seconds:
            break
        found = walk.plan(start, target, radius=radius, heights=layers)
        if not found.ok:
            continue
        seconds = plan_seconds(found, start) + extra
        tier = 1 if (mesh is not None and found.status == 'grid' and found.reason in _UNCONFIRMED_GRID) else 0
        if (tier, seconds) < (best_tier, best.seconds):
            best_tier = tier
            best = StartChoice(kind, teleport, found, seconds)
    return best
