"""Approach PL11020 on the ledge connected to the nest, keeping the original objective."""
import math
from dataclasses import replace

from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.stronghold import _dry_height, _nest_path, _other_interactions, approach_point
from tasks.map.route.navmesh import WATER_TAG
from tasks.map.route.target import select_targets

LEDGE = (131., -368.)


def _landing_clear(ui, spec, walk, height):
    """Keep the entire flight arrival circle on the single dry eastern shelf."""
    for i in range(24):
        angle = math.tau * i / 24
        edge = LEDGE[0] + 3.5 * math.sin(angle), LEDGE[1] + 3.5 * math.cos(angle)
        line = walk.line(LEDGE, edge)
        if line.water or line.steep or line.is_blocked or not ui.nav_flight_clear_of_gates(spec.plane, LEDGE, edge):
            return False
        for sample in _samples(LEDGE, edge, .4):
            y = _dry_height(walk.mesh, sample)
            if y is None or abs(y - height) > 1.:
                return False
    return True


def _linked_walk(ui, spec, walk, height, point, obstacles, *, start=LEDGE):
    """Return the verified directed jump on the way to the nest, including after a fight."""
    mesh = walk.mesh
    floor = _dry_height(mesh, point[:2])
    if (floor is None or abs(floor - point[2]) > 1.6
            or any(math.dist(point[:2], other) <= radius for other, radius in obstacles)
            or not _nest_path(ui, spec, start, point)):
        return False
    path = mesh.route(start, point[:2], heights=(height, floor), radius=.6)
    if path.status != 'mesh' or len(path.points) != 3:
        return False
    lip, bank, end = path.points
    if (getattr(lip, 'kind', None) != 'jump' or not 1.3 <= lip.height <= 1.4
            or math.dist(lip, (121.56, -361.55)) > .1 or math.dist(bank, (120.35, -359.75)) > .1
            or hasattr(bank, 'kind') or hasattr(end, 'kind') or math.dist(end, point[:2]) > .1
            or walk.length(start, path.points) > math.dist(start, point[:2]) + 1.):
        return False
    for a, b in zip((start, lip, bank), path.points):
        line = walk.line(a, b)
        if line.water or line.steep or line.is_blocked or not ui.nav_flight_clear_of_gates(spec.plane, a, b):
            return False
        for sample in _samples(a, b, .25):
            if any(math.dist(sample, other) <= radius for other, radius in obstacles):
                return False
            if a is lip:
                # The only gap is the marked jump to the bank.
                continue
            layers = [t for t in mesh.candidates(sample) if mesh.contains(t, sample)]
            if not layers:
                return False
            top = max(layers, key=lambda t: mesh.height(t, sample))
            if mesh.tags[top] == WATER_TAG or abs(mesh.height(top, sample) - point[2]) > 1.:
                return False
    return lip, bank


def nest_bank_target(ui, target):
    """PL11020 only. Movement, guarding, counters and treasure interaction stay with the usual solver."""
    if (target.ref != 11020 or target.plane != 100000 or target.spawner != 29 or game_lang() != 'cn'
            or ui.nav_fly_has_stamina is not False or not ui.collectible_flight_enabled(target.plane)):
        return target
    spec = minigame_spec(target.ref)
    if (not spec or spec.type != 29 or spec.forbid_mount or spec.forbid_fly or target != spec.to_route_target()
            or math.dist(LEDGE, target.position) > spec.range - 3.5):
        return target
    nests = spec.objects_by_spawner(6040908, 6040909)
    guards = spec.objects_by_tag('monster')
    if (len(nests) != 1 or nests[0].spawner != 6040909 or len(guards) != 1 or guards[0].spawner != 99010
            or guards[0].expand_id != 5359):
        return target
    nest = spec.object_world_pos(nests[0])
    guard = spec.object_world_pos(guards[0])
    if (math.dist(nest, (119.863, -358.194, 173.832)) > .1 or math.dist(LEDGE, guard[:2]) < 5.
            or any(ui.nav_gate_at(spec.plane, p) for p in (target.position, LEDGE, nest[:2], guard[:2]))):
        return target
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.vertex_y is None or mesh.tags is None:
        return target
    # 03:32:41: the 186.75m map pin landed at (125.65,-374.2) on
    # the disconnected 162.11m floor. The guard stands on the 173m shelf.
    height, guard_y = _dry_height(mesh, LEDGE), _dry_height(mesh, guard[:2])
    if (height is None or guard_y is None or abs(height - nest[2]) > 1.5 or abs(guard_y - height) > .6
            or ui._nav_target_has_roof(spec.plane, LEDGE, height=height)
            or not ui.nav_flight_clear_of_gates(spec.plane, LEDGE, guard[:2])
            or not _landing_clear(ui, spec, walk, height)):
        return target
    route = mesh.route(LEDGE, guard[:2], heights=(height, guard_y), radius=.6)
    if route.status != 'mesh' or route.points != [guard[:2]] or hasattr(route.points[0], 'kind'):
        return target
    hazards = select_targets(spec.plane, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
    if any(math.dist(o.position, LEDGE) < (12. if o.kind in ('kibo', 'boss') else 5.) for o in hazards):
        return target
    if any(math.dist(LEDGE, p) < radius + 1.5 for p, radius in _other_interactions(spec, (*LEDGE, height))):
        return target
    obstacles = _other_interactions(spec, nest)
    point = approach_point(nest, obstacles)
    if not _linked_walk(ui, spec, walk, height, point, obstacles):
        return target
    return replace(target, position=LEDGE, height=height)
