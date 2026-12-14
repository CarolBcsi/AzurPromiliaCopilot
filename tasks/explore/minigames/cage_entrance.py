"""PL20399: account for the westward coast after landing at the rescue trigger."""
import math
from dataclasses import replace

from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _clear_pad, _floor, _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.escort import escort_route_target
from tasks.map.route.target import select_targets

# 06:29:53: after the original arrival the player coasted to (901.62, 1080.64),
# 3.74 m from trigger02. The same offset from this pad leaves a 3.35 m gap.
PAD = (905., 1083.1)


def _lane(ui, walk, start, end, hazards):
    a, b = start[:2], end[:2]
    line = walk.line(a, b)
    if (line.water or line.steep or line.is_blocked or not ui.nav_flight_clear_of_gates(walk.plane, a, b)):
        return False
    for point in (a, *_samples(a, b, .35)):
        y = _floor(walk.mesh, point)
        if (y is None or not abs(y - start[2]) <= 1. or ui.nav_gate_at(walk.plane, point)
                or any(math.dist(point, obj) < 10. for obj in hazards)):
            return False
    if abs(y - end[2]) > 1.:
        return False
    route = walk.mesh.route(a, b, heights=(start[2], end[2]), radius=.6)
    return route.status == 'mesh' and route.points == [b] and not hasattr(route.points[0], 'kind')


def entrance_target(ui, target):
    """Keep the original trigger as the fallback, including all its obstacle and gate checks."""
    if target.ref == 20398 and target.plane == 101000 and game_lang() == 'cn':
        from tasks.explore.minigames.cage_north import north_target

        return north_target(ui, target)
    original = escort_route_target(target)
    if (target.ref != 20399 or target.plane != 101000 or original == target or game_lang() != 'cn'
            or ui.nav_fly_has_stamina is not False or not ui._has_nav_context()
            or not ui.collectible_flight_enabled(target.plane) or not ui.nav_fly_allowed(target.plane)):
        return original
    spec = minigame_spec(20399)
    if not spec or target != spec.to_route_target() or spec.forbid_mount or spec.forbid_fly:
        return original
    positions = []
    for tag, spawner in (('trigger02', 6040030), ('outCagePoint', 6021400), ('group01', 99010)):
        parts = spec.objects_by_tag(tag)
        if len(parts) != 1 or parts[0].spawner != spawner or (tag == 'group01' and parts[0].expand_id != 9510):
            return original
        positions.append(spec.object_world_pos(parts[0]))
    trigger, exit_point, guard = positions
    if (original != replace(target, position=trigger[:2], height=original.height)
            or math.dist(PAD, trigger[:2]) > 3.6 or not 1. <= math.dist(PAD, guard[:2]) <= 3.5
            or not 2.25 < math.dist(PAD, target.position) <= 5.):
        return original
    # The outer route filters see only the cage and the final candidate.
    # Check the intermediate trigger explicitly before substituting the pad.
    plane = spec.plane
    if (any(ui.nav_gate_at(plane, p) for p in (target.position, original.position, guard[:2], exit_point[:2], PAD))
            or not ui.nav_flight_clear_of_gates(plane, trigger[:2], target.position)
            or not ui.nav_flight_clear_of_gates(plane, PAD, target.position)):
        return original
    walk = ui.nav_walk(plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or walk.plane != plane or mesh.vertex_y is None or mesh.tags is None:
        return original
    y = _floor(mesh, PAD)
    h = _floor(mesh, original.position)
    if (y is None or h is None or not abs(y - trigger[2]) <= .5 or not abs(h - original.height) <= .1
            or ui._nav_target_has_roof(plane, PAD, height=y) or not _clear_pad(walk, PAD, y)
            or not _clear_pad(walk, original.position, h)):
        return original
    # Both neighbouring groups are 6104 (property 2020): 6 m patrol + 4 m
    # alert. Keep even the 2.25 m landing circle outside that envelope.
    enemies = select_targets(plane, categories=['enemy_fixed', 'enemy_random', 'boss', 'kibo'])
    hazards = [obj.position for obj in enemies if math.dist(PAD, obj.position) < 30.]
    if not hazards or any(math.dist(PAD, p) < 12.25 for p in hazards):
        return original
    if not _lane(ui, walk, (*original.position, h), exit_point, hazards):
        return original
    if not all(_lane(ui, walk, (*PAD, y), dest, hazards) for dest in positions):
        return original
    return replace(target, position=PAD, height=y)
