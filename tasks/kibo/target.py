"""
Where to catch: the wild kibo of the game data near the teleports.

Wild kibo are static placements of the scene tables (`assets/map/<plane>/objects.json`, category `kibo`,
ref = KiboSpecies id), the route planner (tasks/map/route) selects and orders them like any other target.
Only the ones a short walk from a landing point are visited: a catch needs one or ten kibo, not all of them.

    from tasks.kibo.target import kibo_targets, landing_teleports
    targets = kibo_targets(100000, teleports=landing_teleports(100000))
"""
import math

from tasks.kibo.keywords import KiboSpecies
from tasks.map.keywords import Teleport
from tasks.map.route.target import select_targets

# Maps with wild kibo and teleports, in the order they are hunted: 新芽山谷 (open ground around the landings),
# 夏露露村, 弗利斯城邦 (from 星识等级 25)
KIBO_PLANES = (100000, 200000, 101000)
# Kibo farther than this from every landing point are left out, metres
KIBO_RADIUS = 80.


def target_species(target):
    """
    Returns:
        KiboSpecies | None: Species of a wild kibo target, None if the data does not tell
    """
    return KiboSpecies.instances.get(target.ref)


def landing_teleports(plane, exclude=()):
    """
    Teleports that land on a plane, gates excluded

    Args:
        plane (int):
        exclude (iterable[Teleport]): e.g. the ones found locked

    Returns:
        list[Teleport]:
    """
    exclude = set(exclude)
    return [t for t in Teleport.instances.values()
            if t.kind != 'gate' and t.landing and t.arrival_plane_id == plane and t not in exclude]


def landing_distance(target, teleports):
    """
    Returns:
        float: Metres from the target to the nearest landing point, inf without teleports
    """
    return min((math.hypot(target.position[0] - t.landing[0], target.position[1] - t.landing[1])
                for t in teleports), default=math.inf)


def kibo_targets(plane, teleports, species=None, radius=KIBO_RADIUS):
    """
    Args:
        plane (int): MapPlane id
        teleports (list[Teleport]): Teleports that may be used
        species: KiboSpecies keywords or ids to keep, None for every catchable one
        radius (float): Metres around the landing points

    Returns:
        list[RouteTarget]: Wild kibo of catchable species, nearest to a landing point first
    """
    if species:
        found = select_targets(plane, species=species)
    else:
        found = select_targets(plane, categories=['kibo'])
    targets = []
    for target in found:
        kibo = target_species(target)
        if target.kind != 'kibo' or kibo is None or not kibo.catchable:
            continue
        if landing_distance(target, teleports) > radius:
            continue
        targets.append(target)
    targets.sort(key=lambda t: landing_distance(t, teleports))
    return targets


def species_options(planes=KIBO_PLANES):
    """
    Species that can be hunted: catchable, with a wild placement on one of the planes

    Returns:
        list[KiboSpecies]: By id
    """
    ids = set()
    for plane in planes:
        for target in select_targets(plane, categories=['kibo']):
            kibo = target_species(target)
            if kibo is not None and kibo.catchable:
                ids.add(kibo.id)
    return [KiboSpecies.instances[i] for i in sorted(ids)]
