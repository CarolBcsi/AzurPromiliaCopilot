"""
Where to catch: habitat spots of wild kibo near the teleports, and the spots where kibo were found.

The static placements of the scene tables (`assets/map/<plane>/objects.json`, category `kibo`) tell where kibo
live, not which kibo stands there today: the server refreshes them at 04:00 and the species seen live differ from
the data. So placements are grouped into spots (placements within SPOT_LINK metres of each other), the player
goes to the middle of a spot and looks around there. Spots where kibo were caught are written down
(KiboSpotLog) and visited first next time.

    from tasks.kibo.target import kibo_spots, landing_teleports
    spots = kibo_spots(100000, teleports=landing_teleports(100000))
"""
import json
import math
import os
import time
from collections import Counter

from alasio.ext import env

from tasks.kibo.keywords import KiboSpecies
from tasks.map.keywords import Teleport
from tasks.map.route.target import RouteTarget, select_targets

# Maps with wild kibo and teleports, in the order they are hunted: 新芽山谷 (open ground around the landings),
# 夏露露村, 弗利斯城邦 (from 星识等级 25)
KIBO_PLANES = (100000, 200000, 101000)
# Spots farther than this from every landing point are left out, metres
KIBO_RADIUS = 80.
# Placements this close to the middle placement of a spot belong to the spot, metres
SPOT_LINK = 20.


def target_species(target):
    """
    Returns:
        KiboSpecies | None: Most common species of a spot in the data, None if the data does not tell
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


def wild_placements(plane, species=None):
    """
    Args:
        plane (int): MapPlane id
        species: KiboSpecies keywords or ids to keep, None for every catchable one

    Returns:
        list[RouteTarget]: Wild kibo placements of catchable species
    """
    found = select_targets(plane, species=species) if species else select_targets(plane, categories=['kibo'])
    out = []
    for target in found:
        kibo = target_species(target)
        if target.kind == 'kibo' and kibo is not None and kibo.catchable:
            out.append(target)
    return out


def group_spots(placements, link=SPOT_LINK):
    """
    Group placements into spots that star-link reaches from their middle: the placement with the most others
    within `link` metres takes all of them, then the next one among the rest

    Args:
        placements (list[RouteTarget]):
        link (float):

    Returns:
        list[list[RouteTarget]]: Groups, the biggest first
    """
    left = list(placements)
    groups = []
    while left:
        def neighbours(target):
            return [t for t in left if math.dist(target.position, t.position) <= link]

        leader = max(left, key=lambda t: (len(neighbours(t)), -t.object_id))
        group = neighbours(leader)
        groups.append(group)
        left = [t for t in left if t not in group]
    return groups


def spot_target(group):
    """
    A spot as one route target: the middle of its placements, the key of its first placement

    Args:
        group (list[RouteTarget]): Placements of one spot

    Returns:
        RouteTarget: kind 'kibo', `ref` the most common species, `item_id` the number of placements
    """
    first = min(group, key=lambda t: t.object_id)
    x = sum(t.position[0] for t in group) / len(group)
    z = sum(t.position[1] for t in group) / len(group)
    species = Counter(t.ref for t in group).most_common(1)[0][0]
    return RouteTarget(position=(round(x, 1), round(z, 1)), kind='kibo', object_id=first.object_id,
                       spawner=first.spawner, plane=first.plane, height=first.height, region=first.region,
                       item_id=len(group), ref=species, reborn=first.reborn, appear=first.appear)


def kibo_spots(plane, teleports, species=None, radius=KIBO_RADIUS, log=None):
    """
    Args:
        plane (int): MapPlane id
        teleports (list[Teleport]): Teleports that may be used
        species: KiboSpecies keywords or ids, None for any catchable kibo
        radius (float): Metres around the landing points
        log (KiboSpotLog): Spots where kibo were caught or seen, they come first

    Returns:
        list[RouteTarget]: Spots near the landing points, the most kibo first: caught there, seen there, then
            placements of the data
    """
    spots = []
    for group in group_spots(wild_placements(plane, species=species)):
        spot = spot_target(group)
        if landing_distance(spot, teleports) <= radius:
            spots.append(spot)

    def key(spot):
        caught = log.caught(spot) if log is not None else 0
        seen = log.seen(spot) if log is not None else 0
        return -caught, -seen, -spot.item_id, landing_distance(spot, teleports)

    spots.sort(key=key)
    return spots


def species_options(planes=KIBO_PLANES):
    """
    Species that can be hunted: catchable, with a wild placement on one of the planes

    Returns:
        list[KiboSpecies]: By id
    """
    ids = set()
    for plane in planes:
        ids.update(t.ref for t in wild_placements(plane))
    return [KiboSpecies.instances[i] for i in sorted(ids)]


class KiboSpotLog:
    """
    Where kibo were caught: config/<config name>.kibo.json, spot key -> number caught and when last.

        log = KiboSpotLog.for_config(self.config.config_name)
        log.add(spot)
        log.save()
    """

    def __init__(self, file):
        self.file = file
        self.spots = {}
        if os.path.exists(file):
            with open(file, encoding='utf-8') as f:
                self.spots = json.load(f).get('spots', {})

    @classmethod
    def for_config(cls, config_name):
        return cls(os.path.join(str(env.PROJECT_ROOT), 'config', f'{config_name}.kibo.json'))

    def caught(self, spot):
        """
        Returns:
            int: Kibo caught at a spot so far
        """
        return self.spots.get(spot.key, {}).get('caught', 0)

    def seen(self, spot):
        """
        Returns:
            int: Kibo locked on at a spot so far, caught or not
        """
        return self.spots.get(spot.key, {}).get('seen', 0)

    def add(self, spot, caught=True, now=None):
        """
        Args:
            spot (RouteTarget):
            caught (bool): False for a kibo locked on but not caught
        """
        entry = self.spots.setdefault(spot.key, {'caught': 0, 'seen': 0, 'position': list(spot.position)})
        entry['seen'] = entry.get('seen', 0) + 1
        if caught:
            entry['caught'] = entry.get('caught', 0) + 1
        entry['time'] = int(time.time() if now is None else now)

    def save(self):
        os.makedirs(os.path.dirname(self.file) or '.', exist_ok=True)
        temp = self.file + '.tmp'
        with open(temp, 'w', encoding='utf-8') as f:
            json.dump({'version': 1, 'spots': dict(sorted(self.spots.items()))}, f, separators=(',', ':'))
        os.replace(temp, self.file)
