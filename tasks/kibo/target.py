"""
Where to catch: the wild kibo of the game data, grouped by the teleport they are near.

Wild kibo are static placements of the scene tables (`assets/map/<plane>/objects.json`, category
`kibo`, ref = KiboSpecies id). A hunt teleports to a landing point and visits the kibo around it,
nearest first, so the targets come in clusters: one per teleport.

    from tasks.kibo.target import kibo_clusters
    for cluster in kibo_clusters(planes=[100000]):
        cluster.teleport, [t.species.cn for t in cluster.targets]
"""
import json
import math
import os
import time
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Iterable, Optional, Tuple

from alasio.ext import env

from tasks.kibo.keywords import KiboSpecies
from tasks.map.keywords import Teleport

# Maps with wild kibo and teleports: 新芽山谷, 弗利斯城邦, 夏露露村
KIBO_PLANES = (100000, 101000, 200000)
# Kibo farther than this from a landing point are not visited, metres
CLUSTER_RADIUS = 60.


@dataclass(frozen=True)
class KiboTarget:
    plane: int
    # (x, z) world metres of the placement
    position: tuple
    # Object id in worldmap_<scene>
    object_id: int
    species: KiboSpecies

    @property
    def key(self):
        """Identity across runs, see KiboCatch.spot_*"""
        return f'{self.plane}:{self.object_id}'

    def distance(self, position):
        return math.hypot(self.position[0] - position[0], self.position[1] - position[1])

    def __str__(self):
        return f'KiboTarget({self.species.cn}, {self.plane}, ({self.position[0]:.1f}, {self.position[1]:.1f}))'

    __repr__ = __str__


@dataclass
class KiboCluster:
    teleport: Teleport
    # Nearest first, then each next one nearest to the previous
    targets: Tuple[KiboTarget, ...] = field(default_factory=tuple)

    @property
    def plane(self):
        return self.teleport.arrival_plane_id

    def __str__(self):
        return f'KiboCluster({self.teleport.cn}, {len(self.targets)} kibo)'

    __repr__ = __str__


@lru_cache(maxsize=None)
def _wild_rows(plane):
    file = os.path.join(str(env.PROJECT_ROOT), 'assets', 'map', str(plane), 'objects.json')
    if not os.path.exists(file):
        return ()
    with open(file, encoding='utf-8') as f:
        data = json.load(f)
    return tuple(tuple(row) for row in data['objects'].get('kibo', ()))


def wild_kibo(plane, species: Optional[Iterable] = None):
    """
    Args:
        plane (int): MapPlane id
        species: KiboSpecies keywords or ids to keep, None for every catchable one

    Returns:
        list[KiboTarget]: Wild placements of catchable species, in the order of the data
    """
    wanted = None if species is None else {int(getattr(s, 'id', s)) for s in species}
    out = []
    for x, z, y, ident, spawner, region, ref in _wild_rows(plane):
        kibo = KiboSpecies.instances.get(ref)
        if kibo is None or not kibo.catchable:
            continue
        if wanted is not None and kibo.id not in wanted:
            continue
        out.append(KiboTarget(plane=plane, position=(x, z), object_id=ident, species=kibo))
    return out


def walk_order(start, targets):
    """
    Nearest neighbour order from a start point, the walk of one cluster

    Args:
        start (tuple): (x, z)
        targets (list[KiboTarget]):

    Returns:
        list[KiboTarget]:
    """
    left = list(targets)
    order = []
    here = start
    while left:
        target = min(left, key=lambda t: t.distance(here))
        left.remove(target)
        order.append(target)
        here = target.position
    return order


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


def kibo_clusters(planes=KIBO_PLANES, species=None, radius=CLUSTER_RADIUS, exclude=(), skip=()):
    """
    Wild kibo grouped by the teleport whose landing point is nearest, best clusters first:
    the most kibo, then the shortest walk to the first one.

    Args:
        planes (iterable[int]):
        species: KiboSpecies keywords or ids, None for any
        radius (float): Metres around the landing point
        exclude (iterable[Teleport]): Teleports not to use
        skip (iterable[str]): KiboTarget.key of the spots to leave out, e.g. caught recently

    Returns:
        list[KiboCluster]:
    """
    skip = set(skip)
    clusters = []
    for plane in planes:
        teleports = landing_teleports(plane, exclude=exclude)
        if not teleports:
            continue
        groups = {}
        for target in wild_kibo(plane, species=species):
            if target.key in skip:
                continue
            teleport = min(teleports, key=lambda t: target.distance(t.landing))
            if target.distance(teleport.landing) > radius:
                continue
            groups.setdefault(teleport, []).append(target)
        for teleport, targets in groups.items():
            clusters.append(KiboCluster(teleport=teleport, targets=tuple(walk_order(teleport.landing, targets))))

    def key(cluster):
        first = cluster.targets[0].distance(cluster.teleport.landing)
        return -len(cluster.targets), round(first, 1), cluster.teleport.id

    clusters.sort(key=key)
    return clusters


def species_options(planes=KIBO_PLANES):
    """
    Species that can be hunted: catchable, with a wild placement on one of the planes

    Returns:
        list[KiboSpecies]: By id
    """
    ids = set()
    for plane in planes:
        ids.update(t.species.id for t in wild_kibo(plane))
    return [KiboSpecies.instances[i] for i in sorted(ids)]


class SpotRecord:
    """
    Spots tried recently and when they may be tried again, kept in the config as text:
    `100000:600313=1764633600,100000:600314=1764640800` (KiboTarget.key = unix time).

        record = SpotRecord(self.config.KiboSpots.Record)
        record.add(target, hours=20)
        self.config.KiboSpots.Record = record.dump()
    """

    def __init__(self, text=''):
        self.spots = {}
        for item in (text or '').split(','):
            key, _, until = item.strip().partition('=')
            if key and until.isdigit():
                self.spots[key] = int(until)

    def dump(self, now=None):
        """
        Returns:
            str: The record without the spots that expired
        """
        now = int(time.time()) if now is None else now
        return ','.join(f'{key}={until}' for key, until in sorted(self.spots.items()) if until > now)

    def add(self, target, hours, now=None):
        """
        Args:
            target (KiboTarget | str): A target or its key
            hours (float): Skip it for this long
        """
        now = int(time.time()) if now is None else now
        key = target if isinstance(target, str) else target.key
        self.spots[key] = now + int(hours * 3600)

    def skipped(self, now=None):
        """
        Returns:
            set[str]: Keys of the spots to leave out now
        """
        now = int(time.time()) if now is None else now
        return {key for key, until in self.spots.items() if until > now}
