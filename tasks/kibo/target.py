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
import math
import time
from collections import Counter

from module.config.config_file import ConfigFile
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
# Hours before a kibo stands again where one was caught. Production 12-07..16: after a catch the 菜鸡 / 加杜 spots of
# 缘岩山地 stayed empty through the next 04:00 and were full again 24-32 h later
RESPAWN_HOURS = 24
# Chance of a kibo at a spot never visited (production 12-07..16: kibo in sight at 21 % of 348 spot visits), and at
# a spot with a catch or only a lock in the old log that has no visits written
SPOT_PRIOR = 0.3
SPOT_PRIOR_KNOWN = 0.6
SPOT_PRIOR_SEEN = 0.45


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

    now = time.time()

    def key(spot):
        value = log.value(spot, now=now) if log is not None else SPOT_PRIOR
        return -value, -spot.item_id, landing_distance(spot, teleports)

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
    Where kibo were found: config/<config name>.kibo.json, spot key -> visits, visits with a kibo there (sighted),
    kibo locked on (seen) and caught, when last.

        log = KiboSpotLog.for_config(self.config)
        log.add(spot)
        log.save()
    """

    def __init__(self, file):
        """
        Args:
            file (ConfigFile):
        """
        self.file = file
        self.spots = file.load().get('spots', {})

    @classmethod
    def for_config(cls, config):
        """
        Args:
            config (Config | str): The config or its name
        """
        return cls(ConfigFile(config, 'kibo'))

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
        entry['time'] = int(time.time() if now is None else now)
        if caught:
            entry['caught'] = entry.get('caught', 0) + 1
            entry['caught_time'] = entry['time']

    def visit(self, spot, sighted, now=None):
        """
        A look at a spot, kibo there or not.

        Args:
            spot (RouteTarget):
            sighted (bool): If a kibo was there (a name plate in sight, a lock, a catch)
        """
        now = int(time.time() if now is None else now)
        entry = self.spots.setdefault(spot.key, {'caught': 0, 'seen': 0, 'position': list(spot.position)})
        entry['visits'] = entry.get('visits', 0) + 1
        if sighted:
            entry['sighted'] = entry.get('sighted', 0) + 1
            entry['sight_time'] = now
        entry['visit_time'] = now

    def value(self, spot, now=None):
        """
        Returns:
            float: The chance of a kibo at a spot now: kibo were there on this share of the visits (an empty spot
                drops after a few visits, one that has kibo on most days stays first), far lower for RESPAWN_HOURS
                after a catch there
        """
        now = time.time() if now is None else now
        entry = self.spots.get(spot.key)
        if entry is None:
            return SPOT_PRIOR
        visits = entry.get('visits', 0)
        if visits:
            value = (entry.get('sighted', 0) + .5) / (visits + 1.5)
        else:
            value = SPOT_PRIOR_KNOWN if entry.get('caught') else (SPOT_PRIOR_SEEN if entry.get('seen') else SPOT_PRIOR)
        caught_time = entry.get('caught_time', 0)
        if caught_time and now - caught_time < RESPAWN_HOURS * 3600:
            value *= .25
        return value

    def save(self):
        self.file.save({'spots': dict(sorted(self.spots.items()))})
