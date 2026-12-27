"""
Kibo that disguise themselves (炎晶甲, 蓝晶刺, 蓝宝刺, 蓝角刺, 赤晶甲, 菜鸡): they lie there without a plate, those of
crystal as a lump of the ground they live on. Live 12-28 at night 炎晶甲 lay 1 m beside her and 蓝晶刺 2.5 m, both in
the pictures of the look round, and both camps were booked as empty. By day 炎晶甲 had stood there awake twice, with a
plate. The tables have a sleep at night for them (PlayNightAnim_1#Sleep2).

So a camp with one that was never caught is looked at from some metres beside it: the plates show from there, and a
lump is in front of her, where star-link can be aimed at it. Right on top of it, it is beside or behind her.
"""
import math
from functools import cache

from tasks.kibo.keywords import KiboSource
from tasks.kibo.keywords.pack import MIMICS
from tasks.kibo.stand import (
    OTHER_CAMPS, SAME_CAMP, STAND_HEIGHT, STAND_TURN, Stand, attackers_near, ground_heights, is_dry, is_sight_free)
from tasks.kibo.target import camp_fights

MIMIC_SPECIES = frozenset(species for members in MIMICS.values() for species in members)
# Metres from the camp to the place, the best first: the lumps lay up to 4 m from the middle of their camps, and the
# plates show from PLATE_SHOWN on
MIMIC_FAR = (7., 6., 8.)
# Metres past the camp she walks to wake one, and how close to the middle she goes on the way
MIMIC_PAST = 5.
MIMIC_OVER = 1.5
# Visits of a day that see nobody at a camp whose kibo may lie there in disguise, and how many of them at most by day,
# or by night, of the game: the hours it lies there are not known yet
HIDDEN_VISITS = 3
HIDDEN_ALIKE = 2
# Game hours from and to which it is day, by the sun: no table has them
DAY_HOURS = (6, 18)


@cache
def mimic_camps():
    """
    Returns:
        dict[int, dict[tuple[float, float], frozenset[int]]]: Plane -> place of a camp -> KiboSpecies ids there that
            disguise themselves
    """
    out = {}
    for source in KiboSource.instances.values():
        for fight in camp_fights(source):
            if species := MIMICS.get(fight.group):
                rows = out.setdefault(fight.plane, {})
                place = fight.x, fight.z
                rows[place] = rows.get(place, frozenset()) | set(species)
    return out


def mimics_at(plane, position, metres=SAME_CAMP):
    """
    Returns:
        frozenset[int]: KiboSpecies ids of the camps within `metres` that disguise themselves
    """
    rows = mimic_camps().get(plane, {})
    return frozenset().union(*(species for place, species in rows.items() if math.dist(place, position) <= metres))


def mimic_stand(walk, plane, camp, height=None, start=None):
    """
    Args:
        walk (WalkGrid | None): Of the plane
        plane (int):
        camp (tuple[float, float]):
        height (float | None): Of its ground
        start (tuple[float, float] | None): Where she comes from, the nearest side is taken

    Returns:
        Stand | None: Some metres beside the camp with free sight, outside of the alarm of all others, None if there is
            no such place
    """
    if walk is None:
        return None
    others = attackers_near(plane, camp, metres=OTHER_CAMPS)
    if height is None:
        height = next(iter(ground_heights(walk, camp)), None)
    for far in MIMIC_FAR:
        places = []
        for turn in range(0, 360, STAND_TURN):
            point = (camp[0] + far * math.sin(math.radians(turn)), camp[1] + far * math.cos(math.radians(turn)))
            here = min(ground_heights(walk, point), key=lambda h: abs(h - height), default=None) \
                if height is not None else None
            if any(math.dist(point, row[:2]) < row.outside for row in others) \
                    or height is not None and (here is None or abs(here - height) > STAND_HEIGHT) \
                    or not is_dry(walk, point) or not is_sight_free(walk, point, camp, here, height):
                continue
            places.append((math.dist(point, start) if start is not None else 0., point, here))
        if places:
            _, point, here = min(places, key=lambda row: row[0])
            return Stand((round(point[0], 1), round(point[1], 1)), tuple(camp), far, here, hidden=True)
    return None


def is_day(hour):
    """
    Args:
        hour (float | None): Of the game clock

    Returns:
        bool | None: None if it was not read
    """
    return None if hour is None else DAY_HOURS[0] <= hour < DAY_HOURS[1]


def is_hidden_left(visits, day, proven=()):
    """
    Args:
        visits (list[float | None]): Game hours of the visits today that saw nobody
        day (bool | None): If it is day in the game, None if that is not known
        proven (iterable[bool]): Whether star-link caught one in disguise by day, by night: no limit then

    Returns:
        bool: If one more visit is worth it now
    """
    if day is not None and day in proven:
        return True
    alike = day is not None and [is_day(hour) for hour in visits].count(day) >= HIDDEN_ALIKE
    return len(visits) < HIDDEN_VISITS and not alike


def past_camp(walk, plane, stand):
    """
    Args:
        walk (WalkGrid | None): Of the plane
        plane (int):
        stand (Stand):

    Returns:
        list[tuple[float, float]]: Places to walk over from there to wake one: the middle of the camp and MIMIC_PAST
            behind it, those that are ground to stand on and outside of the alarm of all others
    """
    bearing = math.radians(stand.bearing)
    beyond = (stand.camp[0] + MIMIC_PAST * math.sin(bearing), stand.camp[1] + MIMIC_PAST * math.cos(bearing))
    others = attackers_near(plane, stand.camp, metres=OTHER_CAMPS)
    return [point for point in (stand.camp, beyond) if (walk is None or is_dry(walk, point))
            and all(math.dist(point, row[:2]) >= row.outside for row in others)]


def mimic_sweep(side=192, step=24):
    """
    Low over the ground, where a lump lies: straight ahead, then to both sides. The camp is ahead of her, the lumps
    lie within 30 degrees of that.

    Yields:
        tuple[int, int]: (dx, dy) finger px from the throw button
    """
    yield from ((0, 22), (0, 0), (0, 40))
    for dx in range(step, side + 1, step):
        yield dx, 22
    for dx in range(side, -side - 1, -step):
        yield dx, 0
    for dx in range(-side, 0, step):
        yield dx, 22
    yield 0, 22
