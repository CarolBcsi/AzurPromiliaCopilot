"""
Kibo camps high above the ground, and those of kibo that fly: over the top of the picture for who stands below. She
looks at a high camp from some metres beside it with the view lifted, near enough for the plates to show (PLATE_SHOWN),
and star-link reaches it from there.

    camp, height = high_camp_at(100000, (372.4, -129.7))
    stand = high_stand(walk, 100000, camp, height, start=here)
"""
import math
import re
from functools import cache

from tasks.kibo.keywords import KiboSource, KiboSpecies
from tasks.kibo.keywords.pack import FLYING
from tasks.kibo.mimic import mimics_at
from tasks.kibo.plate_view import PLATE_SHOWN
from tasks.kibo.stand import (
    OTHER_CAMPS, SAME_CAMP, STAND_HEIGHT, STAND_TURN, Stand, attackers_near, ground_heights, is_dry, is_sight_free)
from tasks.kibo.target import camp_fights, kibo_camps
from tasks.map.resource.const import CAMERA_BACK, CAMERA_FOCAL
from tasks.map.route.walk import STEEP, load_walk

# Metres above the ground below it. 焰火雀 and 火烈鹰 sit up to 9 m up: eleven visits below five of their camps found
# nobody, and at two of these they were there with the view lifted twice (live 12-26)
HIGH_METRES = 3.
# The ground of a camp may be so much higher than the camp itself: the edge of a rock in the mesh
GROUND_OVER = 1.5
# Metres from the camp to the place, the best first. Side and height together stay within PLATE_SHOWN: from 12 m beside
# a camp 9 m up (live 12-27) three birds were in the picture and none had a plate. One further back in the list is worth
# it from so many metres of a shorter way on
HIGH_FAR = (6., 5., 7., 4., 8., 9., 10.)
HIGH_MORE = 3.
# Metres of way a place outside of every alarm is worth
HIGH_ALARM = 1000.
# Degrees of one lift. The view is lifted once and then once more: the first shows up to 50 degrees up, the second 25 to
# 80, and birds fly about their place
HIGH_LIFT = 27.
HIGH_LIFTS = 2
# Degrees up to its plate at most
HIGH_UP = 50.
# Landings next to the camp from which a way to the place is looked for
HIGH_LANDINGS = 6
# Key of a camp of the farm (with its species) or of a stop of the collection -> plane, x, z in whole metres
SPOT_KEY = re.compile(r'fight:(?:\d+:)?(\d+):(-?\d+),(-?\d+)$')


def is_overlooked(plane, position, since=None):
    """
    Args:
        since (int | None): HIGH_LOOK (target.py) of the visits

    Returns:
        bool: If an empty visit of that time to the camp there tells nothing: nobody looked up yet, or its kibo
            disguise themselves and were taken for stones
    """
    return since != 3 and is_above(plane, position) or bool(mimics_at(plane, position))


def forget_high(learned, since=None):
    """
    Drop the empty visits from before HIGH_LOOK, see is_overlooked()

    Args:
        learned (dict[str, list[int]]): Spot key -> [visits, visits that found a kibo], changed in place
        since (int | None): HIGH_LOOK of the visits
    """
    for key in list(learned):
        spot = SPOT_KEY.match(key)
        if spot is None or not is_overlooked(int(spot[1]), (int(spot[2]), int(spot[3])), since):
            continue
        found = learned[key][1]
        if found:
            learned[key] = [found, found]
        else:
            del learned[key]


def ground_below(walk, camp, height):
    """
    Returns:
        float | None: Height of the ground under a camp, None if none is known there
    """
    return max((h for h in ground_heights(walk, camp) if h <= height + GROUND_OVER), default=None)


@cache
def high_camps(plane):
    """
    Returns:
        dict[tuple[float, float], float]: Kibo camps HIGH_METRES or more above the ground -> their height. One without
            known ground below it is none of them
    """
    walk = load_walk(plane)
    out = {}
    for camp in kibo_camps(plane, species=KiboSpecies.instances) if walk is not None else ():
        place, height = tuple(camp.target.position), camp.target.height
        ground = ground_below(walk, place, height)
        if ground is not None and height - ground > HIGH_METRES:
            out[place] = height
    return out


def high_camp_at(plane, position):
    """
    Args:
        plane (int):
        position (tuple[float, float]): Of a spot, of one camp or the middle of several

    Returns:
        tuple[tuple[float, float], float] | None: Place and height of the camp there, None if that is on the ground
    """
    camps = [tuple(camp.target.position) for camp in kibo_camps(plane, species=KiboSpecies.instances)]
    camp = min(camps, key=lambda place: math.dist(place, position), default=None)
    if camp is None or math.dist(camp, position) > SAME_CAMP or camp not in high_camps(plane):
        return None
    return camp, high_camps(plane)[camp]


@cache
def flying_camps(plane):
    """
    Returns:
        tuple[tuple[float, float], ...]: Camps of kibo that fly about, high above the ground or not
    """
    return tuple({fight[1:3] for source in KiboSource.instances.values() for fight in camp_fights(source)
                  if fight.plane == plane and fight.group in FLYING})


def is_flying_near(plane, position):
    """
    Returns:
        bool: If she stands at a camp whose kibo fly: one may be right above her, out of the level view (live 12-27)
    """
    return position is not None and any(math.dist(camp, position) <= SAME_CAMP for camp in flying_camps(plane))


def is_above(plane, position):
    """
    Returns:
        bool: If a level view may not show the kibo of the camp there
    """
    return high_camp_at(plane, position) is not None or is_flying_near(plane, position)


def is_reached(walk, point, height, starts):
    """
    Returns:
        bool: If the mesh has a way to ground of that height from one of `starts`, True where the mesh does not know
    """
    if walk.mesh is None or not starts:
        return True
    return any(walk.mesh.reaches(start, point, heights=(None, height)) is not False for start in starts)


def high_stand(walk, plane, camp, height, start=None, landings=()):
    """
    Args:
        walk (WalkGrid | None): Of the plane
        plane (int):
        camp (tuple[float, float]): A camp high above the ground
        height (float): Its own
        start (tuple[float, float] | None): Where she comes from, the nearest side is taken
        landings (iterable[tuple[float, float]]): Where she could come from as well

    Returns:
        Stand | None: Dry and level ground HIGH_FAR metres off with a way to it, near enough for the plates and the camp
            in the picture of a lifted view. Outside of every alarm if there is such a place: those of the bats of
            弗利斯城邦 reach further than their plates show. `free` if nothing is known to stand between, such a place
            comes before all others. Where the mesh has no way to the ground under the camp either, on some plateaus,
            the walk grid or a flight has to do for the place as well. None if there is none
    """
    if walk is None:
        return None
    others = attackers_near(plane, camp, metres=OTHER_CAMPS)
    places = []
    for more, far in enumerate(HIGH_FAR):
        for turn in range(0, 360, STAND_TURN):
            point = (camp[0] + far * math.sin(math.radians(turn)), camp[1] + far * math.cos(math.radians(turn)))
            i, j = walk.cell_of(*point)
            if not is_dry(walk, point) or walk.classes[j, i] == STEEP:
                continue
            way = (math.dist(point, start) if start is not None else 0.) + HIGH_MORE * more
            if any(math.dist(point, row[:2]) < row.outside - 0.1 for row in others):
                way += HIGH_ALARM
            for here in ground_heights(walk, point):
                stand = Stand((round(point[0], 1), round(point[1], 1)), tuple(camp), far, here, rise=height - here)
                # From above as well, but not from a rock over it
                if stand.rise >= -STAND_HEIGHT and stand.up <= HIGH_UP and stand.away <= PLATE_SHOWN:
                    places.append((way, stand))
    starts = ([start] if start is not None else []) + sorted(
        landings, key=lambda landing: math.dist(landing, camp))[:HIGH_LANDINGS]
    ground = ground_below(walk, camp, height)
    cut_off = ground is not None and not is_reached(walk, camp, ground, starts)
    behind = None
    for _, stand in sorted(places):
        if not cut_off and not is_reached(walk, stand.position, stand.height, starts):
            continue
        if is_sight_free(walk, stand.position, camp, stand.height, height):
            return stand
        behind = behind or stand._replace(free=False)
    return behind


def sight_of(point, pitch, metres):
    """
    The view_angle() of a view that looks up. The camera goes round her, up and down too: turned by these degrees it has
    in the middle what it saw at the point. From the camera itself they are 5 of 17 less at 12 m.

    Args:
        point (tuple[float, float]): On the screen
        pitch (float): Degrees the view looks up
        metres (float): How far it is from her

    Returns:
        tuple[float, float]: For her, degrees to the side of the view, and up from the level
    """
    x, y = point[0] - 640, 360 - point[1]
    pitch = math.radians(pitch)
    far = math.hypot(CAMERA_FOCAL, x, y)
    # Metres from the camera, CAMERA_BACK behind her in the direction of the view
    cos = CAMERA_FOCAL / far
    along = CAMERA_BACK * cos + math.sqrt(max(metres, CAMERA_BACK) ** 2 - CAMERA_BACK ** 2 * (1 - cos ** 2))
    x, y, z = x * along / far, y * along / far, CAMERA_FOCAL * along / far - CAMERA_BACK
    ahead = z * math.cos(pitch) - y * math.sin(pitch)
    up = z * math.sin(pitch) + y * math.cos(pitch)
    return math.degrees(math.atan2(x, ahead)), math.degrees(math.atan2(up, math.hypot(x, ahead)))
