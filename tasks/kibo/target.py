"""
Where to catch: the camps of kibo near the teleports, and the ones where kibo were found.

A camp is an enemy group of the scene (`assets/map/<plane>/objects.json`, enemy_fixed and enemy_random) whose kibo can
be caught, by KiboSource.fights and random_fights. A camp of enemy_random stands there every day like the others, but
draws its kibo from lists, by the hour and by whether 群星的试炼·一 is done (tasks/base/account.py). The kibo figures of
a scene (category `kibo`) are no camps: they have no enemy group, they wait for a quest or live in a town (issue #74; in
the logs of 12-02..12-24 every catch near one had a camp within 38 m, 105 visits to one without a camp within 60 m gave
nothing). Camps within SPOT_LINK metres of each other are one spot, the player goes to the middle of it and looks around
there. What the visits found is written down (KiboSpotLog), the spots with the most kibo for the time go first.

    from tasks.kibo.target import kibo_spots, landing_teleports
    spots = kibo_spots(100000, teleports=landing_teleports(100000))
"""
import math
import time
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from typing import NamedTuple

from module.config.config_file import ConfigFile
from tasks.kibo.keywords import KiboSource, KiboSpecies
from tasks.kibo.special import RARE_SPECIES
from tasks.map.keywords import Teleport
from tasks.map.route.target import RouteTarget, select_targets
from tasks.world.keywords import WorldBoss

# Maps with camps of kibo and teleports, in the order they are hunted: 新芽山谷 (open ground around the landings),
# 弗利斯城邦 (from 星识等级 25)
KIBO_PLANES = (100000, 101000)
# Maps with figures of kibo, 夏露露村 has only those
FIGURE_PLANES = (100000, 200000, 101000)
# Spots farther than this from every landing point are left out, metres
KIBO_RADIUS = 80.
# Camps this close to the middle camp of a spot belong to the spot, metres
SPOT_LINK = 20.
# A camp this close to a world boss is left out, metres: the boss would join in
BOSS_EXCLUSION_METRES = 25.
# A kibo in sight belongs to a camp within this many metres (12-20: a plate of a camp 33 m away)
NEAR_CAMPS = 45.
# Camps of birds and 摩空球 that hang more than AIR_METRES over any ground the navigation mesh has below them,
# 19 to 113 m: out of reach of a card. Every other camp is less than 10 m up. No species has only these
AIR_METRES = 15.
AIR_CAMPS = frozenset({
    (100000, 494.2, 72.3), (100000, 364, -11.2), (100000, 303.5, -9),
    (101000, -140.4, -22.2), (101000, -212.4, -69.4), (101000, 244.3, 547.4),
})
# Seconds of a teleport and of the look around at a spot, metres a second on the way, to rank spots by their time
TELEPORT_SECONDS = 20.
SPOT_SECONDS = 60.
WAY_SPEED = 6.
# Seconds until a camp is back (`spawnerReborn` 6|600), and one with another rule: 5|1|4 comes back at 04:00, one
# without a rule (加杜 4500136, the only one) most likely not on the same day. Live 12-21: all 9 times the farm came
# back to a camp 17 min to 18 h after a catch there, a kibo is on the kept frames
FIGHT_REBORN_SECONDS = 600
REBORN_DAY = 86400
REBORN_DAILY = '5|1|4'
# Version of the look for plates. Until 0.4.20 (1) a kibo often stood in sight and was not seen: at 11 of 16 camps
# booked empty on 12-21 one of its own kibo is on the frames. The empty looks of an older version do not count
LOOK = 2
# How a camp high above the ground (high.py) is looked at and one of kibo that fly, the empty visits of before are
# forgotten when that changes: True from the ground below (until 0.4.61), and also from 12 m beside it, too far for the
# plates (0.4.62 to 0.4.64). 2: only KiboCollect looked up at kibo that fly. 3: and those of kibo that disguise
# themselves (mimic.py), until 0.4.66 a lump was no kibo
HIGH_LOOK = 4
# Chance of a kibo at a camp never visited (production 12-02..24, with the look of version 1: one in sight on 72 of 188
# visits within 15 m of a camp), and at a spot with a catch or only a lock in the old log that has no visits written
SPOT_PRIOR = 0.38
SPOT_PRIOR_KNOWN = 0.6
SPOT_PRIOR_SEEN = 0.45
# Camps of a spot counted at most for its chance: more of them are rarely all in reach
SPOT_CAMPS = 3
# Levels a kibo may be above the team to be caught at all (RARE_LEVEL_MARGIN and the strongholds have the same)
LEVEL_MARGIN = 5
# Levels above that at which the table alone rules a camp out. Between the two it is visited after all others, and the
# plate there decides
LEVEL_UNSURE = 5
# Species without the card icon on their plate (behaviorType 2 in pet.json, 52 of them), kibo_look() cannot see them:
# they are caught by a sweep in star-link mode. 小浮蝶 / 浮蝶 / 幻蝶 (500043-500045) are not among them: their plates
# carry the icon on the HUD and in star-link mode (live 12-20, 23 frames of the 雾叶密林 camps).
PLATELESS_SPECIES = frozenset({
    500002, 500003, 500004, 500005, 500006, 500007, 500023,
    500046, 500047, 500048, 500054, 500079, 500114, 500115, 500116, 500123, 500124,
    500125, 500126, 500127, 500128, 500147, 500148, 500149, 500164, 500165, 500166,
    500173, 500174, 500175, 500220, 500247, 500248, 500249, 500297, 500304, 500305,
    500313, 500319, 500320, 500357, 500365, 500366, 500368, 500371, 500544, 500573,
    500605, 500748, 500764, 500817, 500819,
})


def target_species(target):
    """
    Returns:
        KiboSpecies | None: The species a spot is visited for (spot_target), None if the data does not tell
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


def near_world_boss(plane, position):
    """
    Returns:
        bool: If a world boss stands within BOSS_EXCLUSION_METRES
    """
    return any(boss.plane_id == plane and math.dist(position, boss.position[:2]) <= BOSS_EXCLUSION_METRES
               for boss in WorldBoss.all())


class CampFight(NamedTuple):
    plane: int
    x: float
    z: float
    # 'enemy_fixed' or 'enemy_random'
    kind: str
    # world_enemy_group
    group: int
    # Highest level of its enemies at the map levels I to VII, 0 where the map has none
    levels: tuple
    # Of the time this group is the one that stands there, 1 for a camp with the same kibo always
    share: float = 1.


def camp_fights(source, trial=None):
    """
    The one rule for where a species is caught in the open world, bosses apart (tasks/combat/boss_catch.py). Fights
    that wait for a quest are not in the data (initStatus, docs/DATA.md).

    Args:
        source (KiboSource | None):
        trial (bool | None): If 群星的试炼·一 is done (first_trial_load()), it changes the kibo of the random camps.
            None if not known: both lists, each for half the time

    Returns:
        list[CampFight]: Of its fights the camps: no boss, none next to a world boss, none high in the air. Several of
            one random camp if the species is on several of its lists
    """
    if source is None:
        return []
    fights = [CampFight(*f) for f in source.fights if f[3] != 'boss']
    for plane, x, z, group, levels, when, hours, weight in source.random_fights:
        if when and trial is not None and trial != (when == 'after'):
            continue
        share = weight / 100 * (0.5 if hours else 1.) * (0.5 if when and trial is None else 1.)
        fights.append(CampFight(plane, x, z, 'enemy_random', group, levels, share))
    return [f for f in fights if f[:3] not in AIR_CAMPS and not near_world_boss(f.plane, f[1:3])]


@dataclass(frozen=True)
class KiboCamp:
    # Kind enemy_fixed or enemy_random, `ref` the enemy group or the row of world_enemy_group_random
    target: RouteTarget
    # KiboSpecies ids of its kibo, the catchable ones
    species: tuple
    # Highest level of its enemies at the map levels I to VII, 0 where the map has none
    levels: tuple
    # Of the time one of these kibo stands there, 0.5 for a camp of the night
    share: float = 1.

    def level(self, map_level):
        """
        Args:
            map_level (int): 1 to 7, 0 if not known: the lowest the map has

        Returns:
            int:
        """
        if map_level and self.levels[map_level - 1]:
            return self.levels[map_level - 1]
        return next((level for level in self.levels if level), 0)


@lru_cache(maxsize=None)
def _camps(plane, trial=None):
    found = {}
    for source in KiboSource.instances.values():
        kibo = KiboSpecies.instances.get(source.id)
        if kibo is None or not kibo.catchable:
            continue
        for fight in camp_fights(source, trial):
            if fight.plane == plane:
                groups = found.setdefault((fight.x, fight.z, fight.kind), {})
                groups.setdefault(fight.group, (set(), fight))[0].add(source.id)
    camps = []
    for target in select_targets(plane, categories=['enemy_fixed', 'enemy_random']) if found else ():
        groups = found.get((*target.position, target.kind), {})
        if target.kind == 'enemy_fixed':
            groups = {k: v for k, v in groups.items() if k == target.ref}
        if groups:
            fights = [fight for _, fight in groups.values()]
            camps.append(KiboCamp(
                target=target, species=tuple(sorted(set().union(*(species for species, _ in groups.values())))),
                levels=tuple(map(max, zip(*(fight.levels for fight in fights)))),
                share=min(sum(fight.share for fight in fights), 1.)))
    return tuple(camps)


def kibo_camps(plane, species=None, trial=None):
    """
    Args:
        plane (int): MapPlane id
        species: KiboSpecies keywords or ids to keep, None for every catchable one: then without the camps that are
            empty by day or by night, and those of the 珍迹 kibo, which stand at one of many places and belong to
            KiboRare
        trial (bool | None): See camp_fights()

    Returns:
        list[KiboCamp]:
    """
    if species is None:
        return [camp for camp in _camps(plane, trial)
                if camp.share > 0.99 and not RARE_SPECIES.issuperset(camp.species)]
    wanted = {getattr(s, 'id', s) for s in species}
    return [camp for camp in _camps(plane, trial) if wanted & set(camp.species)]


def camp_species(plane, map_level, trial=None):
    """
    Args:
        plane (int): MapPlane id
        map_level (int): 1 to 7
        trial (bool | None): See camp_fights()

    Returns:
        set[int]: KiboSpecies ids with a camp at that level of the map
    """
    return {s for camp in _camps(plane, trial) if camp.levels[map_level - 1] for s in camp.species}


def reborn_seconds(rule):
    """
    Args:
        rule (str): spawnerReborn of a camp

    Returns:
        int: Seconds until it is back, REBORN_DAY for one that takes until 04:00
    """
    kind, _, seconds = str(rule or '').partition('|')
    return int(seconds) if kind in ('1', '6') and seconds.isdigit() else REBORN_DAY


def camp_reborn(plane, position):
    """
    Returns:
        int: Seconds until the first of the camps within SPOT_LINK of a place is back
    """
    return min((reborn_seconds(camp.target.reborn) for camp in _camps(plane)
                if math.dist(camp.target.position, position) <= SPOT_LINK), default=FIGHT_REBORN_SECONDS)


def near_camps(spot, metres=NEAR_CAMPS, trial=None):
    """
    Args:
        spot (RouteTarget): A spot, or where she stands
        trial (bool | None): See camp_fights()

    Returns:
        list[KiboCamp]: Those the kibo in sight there may belong to, those of the spot itself if it has any
    """
    rows = [(math.dist(camp.target.position, spot.position), camp) for camp in _camps(spot.plane, trial)]
    return [camp for d, camp in rows if d <= SPOT_LINK] or [camp for d, camp in rows if d <= metres]


def species_around(spot, metres=NEAR_CAMPS, trial=None):
    """
    Args:
        spot (RouteTarget):
        metres (float):
        trial (bool | None): See camp_fights()

    Returns:
        set[int]: KiboSpecies ids with a camp there, wanted or not, also those too strong for the team
    """
    return {s for camp in _camps(spot.plane, trial) if math.dist(camp.target.position, spot.position) <= metres
            for s in camp.species}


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
    near = {t: [o for o in placements if math.dist(t.position, o.position) <= link] for t in placements}
    left = dict.fromkeys(placements)
    groups = []
    while left:
        leader = max(left, key=lambda t: (sum(o in left for o in near[t]), -t.object_id))
        group = [t for t in near[leader] if t in left]
        groups.append(group)
        for target in group:
            del left[target]
    return groups


def spot_target(group, species=(), first_of=()):
    """
    A spot as one route target: the middle of its placements, the key of its first placement

    Args:
        group (list[RouteTarget]): Placements of one spot
        species (iterable[int]): KiboSpecies ids of its kibo, one per kibo
        first_of (iterable[int]): Species that go before the others

    Returns:
        RouteTarget: kind 'kibo', `item_id` the number of placements, `ref` the species to look for: one of `first_of`,
            else one with a plate to see, the most common of them
    """
    first = min(group, key=lambda t: t.object_id)
    count = Counter(species)
    ref = max(sorted(count), key=lambda s: (s in first_of, s not in PLATELESS_SPECIES, count[s]), default=0)
    x = sum(t.position[0] for t in group) / len(group)
    z = sum(t.position[1] for t in group) / len(group)
    return RouteTarget(position=(round(x, 1), round(z, 1)), kind='kibo', object_id=first.object_id,
                       spawner=first.spawner, plane=first.plane, height=first.height, region=first.region,
                       item_id=len(group), ref=ref, appear=first.appear,
                       reborn=min((t.reborn for t in group), key=reborn_seconds))


def spot_seconds(metres):
    """
    Returns:
        float: Of a visit from a landing so many metres away
    """
    return TELEPORT_SECONDS + metres / WAY_SPEED + SPOT_SECONDS


def kibo_spots(plane, teleports, species=None, radius=KIBO_RADIUS, far=0., log=None, missing=(), team=None,
               map_level=0, fog=(), trial=None):
    """
    Args:
        plane (int): MapPlane id
        teleports (list[Teleport]): Teleports that may be used
        species: KiboSpecies keywords or ids, None for any catchable kibo
        radius (float): Metres around the landing points
        far (float): The same for the spots of the species of `missing`, if larger
        log (KiboSpotLog): What the visits found so far
        missing (iterable[int]): Species wanted most: a spot with one of them is a spot of that species (`ref`)
        team (int): Level of the weakest character, None if not known
        map_level (int): Level of the map, 0 if not known
        fog (iterable[int]): MapRegion ids under fog, the minimap gives no position there
        trial (bool | None): See camp_fights()

    Returns:
        list[RouteTarget]: Spots near the landing points: those with a species of `missing`, then the most kibo for
            the time. Camps above the team by LEVEL_MARGIN come last, but not of species without a plate to read; those
            far above it are left out. Without a known team the low levels come first
    """
    camps = {}
    for camp in kibo_camps(plane, species=species, trial=trial):
        metres = max(radius, far) if set(missing) & set(camp.species) else radius
        if landing_distance(camp.target, teleports) > metres + SPOT_LINK:
            continue
        if team and camp.level(map_level) > team + LEVEL_MARGIN + LEVEL_UNSURE:
            continue
        if camp.target.region not in fog:
            camps[camp.target.key] = camp
    wanted = {getattr(s, 'id', s) for s in species or ()}
    now = time.time()
    spots = []
    for group in group_spots([camp.target for camp in camps.values()]):
        members = [camps[t.key] for t in group]
        there = [s for camp in members for s in camp.species if not wanted or s in wanted]
        spot = spot_target(group, species=there, first_of=missing)
        metres = landing_distance(spot, teleports)
        if metres > (max(radius, far) if spot.ref in missing else radius):
            continue
        level = max(camp.level(map_level) for camp in members)
        late = level > team + LEVEL_MARGIN if team else level // 10
        if team and late and spot.ref in PLATELESS_SPECIES:
            # No plate that could say it is weaker than the tables have it
            continue
        value = log.value(spot, now=now) if log is not None else spot_prior(spot)
        spots.append(((late, spot.ref not in missing, -value / spot_seconds(metres), spot.object_id), spot))
    return [spot for _, spot in sorted(spots, key=lambda row: row[0])]


def has_camp(species, planes=KIBO_PLANES):
    """
    Args:
        species (iterable[KiboSpecies | int]):

    Returns:
        bool: If one of them has a camp on one of the planes
    """
    return any(kibo_camps(plane, species=species) for plane in planes)


@lru_cache(maxsize=None)
def figure_species():
    """
    Returns:
        frozenset[int]: Ids of the catchable species that have a figure in the scenes, with or without a camp. All of
            them were options once: they stay, marked where nothing can be caught, or a config with one of them would
            go to another species without a word
    """
    return frozenset(target.ref for plane in FIGURE_PLANES for target in select_targets(plane, categories=['kibo'])
                     if target.ref in KiboSpecies.instances and KiboSpecies.instances[target.ref].catchable)


def species_options():
    """
    Returns:
        list[KiboSpecies]: Species that can be hunted, by id: with a camp, or once an option (figure_species)
    """
    ids = {s for plane in KIBO_PLANES for camp in _camps(plane) for s in camp.species} | figure_species()
    return [KiboSpecies.instances[i] for i in sorted(ids)]


def spot_prior(spot):
    """
    Returns:
        float: Chance of a kibo at a spot never visited, by its camps
    """
    return 1 - (1 - SPOT_PRIOR) ** min(max(spot.item_id, 1), SPOT_CAMPS)


def only_found(visits, found):
    """
    Returns:
        list[int]: [visits, visits that found a kibo] of an older look (LOOK) without its empty ones
    """
    return [min(visits, found)] * 2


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
        data = file.load()
        self.spots = data.get('spots', {})
        if data.get('look', 1) != LOOK:
            for entry in self.spots.values():
                entry.update(zip(('visits', 'sighted'), only_found(entry.get('visits', 0), entry.get('sighted', 0))))
        if self.spots and data.get('high') != HIGH_LOOK:
            from tasks.kibo.high import is_overlooked
            for key, entry in self.spots.items():
                if entry.get('visits') and is_overlooked(
                        int(key.split(':')[0]), entry['position'], data.get('high')):
                    entry['visits'] = entry.get('sighted', 0)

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
                drops after a few visits, one that has kibo on most days stays first), far lower after a catch
                there until the camp is back
        """
        now = time.time() if now is None else now
        entry = self.spots.get(spot.key)
        if entry is None:
            return spot_prior(spot)
        visits = entry.get('visits', 0)
        if visits:
            value = (entry.get('sighted', 0) + .5) / (visits + 1.5)
        else:
            value = (SPOT_PRIOR_KNOWN if entry.get('caught') else SPOT_PRIOR_SEEN if entry.get('seen')
                     else spot_prior(spot))
        caught_time = entry.get('caught_time', 0)
        if now - caught_time < REBORN_DAY and now - caught_time < camp_reborn(spot.plane, spot.position):
            value *= .25
        return value

    def save(self):
        # The visits of camps nobody looked up at are forgotten, see forget_high() in high.py
        self.file.save({'look': LOOK, 'high': HIGH_LOOK, 'spots': dict(sorted(self.spots.items()))})
