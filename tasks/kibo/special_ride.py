"""
What shows of a special kibo at the start of a ride, written to the log.

That is when the game searches farther than the 35 m its marker reaches on foot (tasks/kibo/marker.py). How sure that
search is decides if a ride that shows nothing proves anything, and the recordings of it are of five kibo only. So each
start near a known one is written down with what showed when, and one near a kibo that was noticed only later is told as
missed, with the minimap of these seconds. Nothing is decided by it.

    SpecialRide     mount, 38 m to the north, on the left, of a known one: on the screen, left, 41 m, after 0.4 s
    SpecialRide     mount, 12 m to the east, of a known one: NOTHING in 4.0 s, 14 looks
    SpecialRide     MISSED: mount 9 m from it, 35 s ago, NOTHING in 4.0 s, 14 looks

Only `mount` measures the search. A `takeoff` is counted seconds after she got on: its times are too short, and what
showed before that is not seen here. A look is a picture, the screen is searched for the marker once a second.
"""
import math
import time
from collections import deque
from dataclasses import dataclass, field

import numpy as np
from alasio.logger import logger

from tasks.kibo.marker import (
    MINIMAP_CENTER, MINIMAP_RADIUS, MinimapSpecial, SpecialMarker, minimap_special, special_markers)
from tasks.map.control.state import is_riding
from tasks.map.resource.resource import angle_diff, bearing

# Seconds after the start that are looked at: up to 60 m off it shows within 1 s, up to 96 m within 3 s (12-23 to 12-25)
RIDE_WATCH = 4.
# Seconds between two looks where nobody else looks
RIDE_LOOK = .4
# A second start so soon is the same: on the mount, then into the air
RIDE_SAME = 3.
# Metres to a known one for a line, and to one noticed later for a miss, within so many seconds: they walk about
RIDE_KNOWN = 100.
RIDE_MISS = 60.
MISS_SECONDS = 180.
# Minimaps kept of a start, and seconds between two of them. The yellow ring hides the figure for half a second
PICTURES = 6
PICTURE_APART = .4

COMPASS = ('north', 'north-east', 'east', 'south-east', 'south', 'south-west', 'west', 'north-west')


@dataclass
class RideStart:
    time: float
    plane: int
    # Where she got on, world (x, z), None if unknown
    here: tuple
    # 'mount' or 'takeoff'
    how: str = 'mount'
    looks: int = 0
    looked: float = 0.
    # What showed first, '' if nothing did, and how many seconds after the start
    sign: str = ''
    seconds: float = 0.
    # If something that may be its figure was on her arrow
    doubt: bool = False
    over: bool = False
    missed: bool = False
    pictures: list = field(default_factory=list)

    @property
    def told(self):
        """
        Returns:
            str: What showed
        """
        if self.sign:
            return f'{self.sign}, after {self.seconds:.1f} s'
        return f'NOTHING in {self.seconds:.1f} s, {self.looks} looks' + (
            ', a doubtful figure on her arrow' if self.doubt else '')


# The last starts, for every task object like special._LEFT
_RIDES = deque(maxlen=12)


def sign_told(sign, minimap):
    """
    Args:
        sign (SpecialMarker | MinimapSpecial | SpecialPlate):
        minimap (MinimapTracker): Its scale is that of the map she is on

    Returns:
        str: Where and how far
    """
    if isinstance(sign, SpecialMarker):
        return f'on the screen, {sign.side or "in the picture"}, {sign.distance} m'
    if isinstance(sign, MinimapSpecial):
        from tasks.story.marker import star_world
        place = star_world(minimap, sign)
        far = 'on its rim' if sign.on_rim else '' if place is None else f'{math.dist(place, minimap.position):.0f} m'
        return ', '.join(filter(None, ('on the minimap only', compass(sign.bearing), far)))
    return 'its plate only'


def compass(degrees):
    return COMPASS[round(degrees / 45) % 8]


def side_told(here, place, camera):
    """
    Returns:
        str: 'to the north, on the left': on the map, and from the camera if that is known
    """
    way = bearing(here, place)
    told = f'to the {compass(way)}'
    if camera is None:
        return told
    turn = angle_diff(way, camera)
    return told + (', ahead' if abs(turn) <= 45 else ', behind her' if abs(turn) >= 135
                   else ', on the right' if turn > 0 else ', on the left')


class SpecialRideLog:
    """
    Mixin of SpecialWatch
    """
    # If she was in the saddle before she took off
    _special_saddle = False
    # SpecialKiboCatch: where the one it goes to was seen last
    _special_at = None

    def fly_takeoff(self, *args, **kwargs):
        self._special_saddle = self.nav_riding
        return super().fly_takeoff(*args, **kwargs)

    def _nav_count(self, key):
        super()._nav_count(key)
        if key == 'mount' or key == 'fly_takeoff' and not self._special_saddle:
            self.special_ride_begins('mount' if key == 'mount' else 'takeoff')

    def special_ride_begins(self, how):
        """She got on the mount, or took off from the ground"""
        minimap, now = self.__dict__.get('minimap'), time.time()
        if minimap is None or _RIDES and now - _RIDES[-1].time < RIDE_SAME:
            return
        self.special_ride_end()
        _RIDES.append(RideStart(now, minimap.plane, minimap.position, how))

    def special_ride_look(self, markers=None, icon=None):
        """
        The first seconds of a ride: what this screenshot shows is kept.

        Args:
            markers (list | None): Signs of a special kibo found on it, None if nobody looked: then this does
            icon (MinimapSpecial | None): Its figure on the minimap
        """
        ride, now, image = _RIDES[-1] if _RIDES else None, time.time(), self.device.image
        if ride is None or ride.over:
            return
        if now - ride.time > RIDE_WATCH:
            self.special_ride_end()
            return
        if image is None or not is_riding(image):
            return
        if markers is None:
            if now - ride.looked < RIDE_LOOK:
                return
            markers = special_markers(image)
            icon = None if markers else minimap_special(image)
        ride.looks += 1
        ride.looked, ride.seconds = now, now - ride.time
        if ride.here is None:
            ride.plane, ride.here = self.minimap.plane, self.minimap.position
        if ride.seconds >= PICTURE_APART * len(ride.pictures) and len(ride.pictures) < PICTURES:
            (x, y), r = MINIMAP_CENTER, MINIMAP_RADIUS + 13
            ride.pictures.append(image[y - r:y + r, x - r:x + r].copy())
        if markers or icon is not None:
            ride.sign = sign_told(markers[0] if markers else icon, self.minimap)
            self.special_ride_end()
        elif not ride.doubt:
            figure = minimap_special(image, near=True)
            ride.doubt = figure is not None
            self.special_weak_keep(figure)

    def special_ride_end(self):
        """The first seconds are over, or it showed: a line if one was known near, or if it is a new one"""
        from tasks.kibo.special import FIGHT_HIDES
        ride = _RIDES[-1] if _RIDES else None
        if ride is None or ride.over:
            return
        ride.over = True
        if not ride.sign and ride.time - max(self._special_hidden_at, self._special_fight_at) < FIGHT_HIDES:
            # Nor does a look tell anything that a fight may have hidden the marker from (12-23 17:36, chased by three)
            ride.looks = 0
        known = self.special_ride_known(ride)
        if known is None:
            if ride.sign:
                logger.attr('SpecialRide', f'{ride.how}, one not known before: {ride.told}')
            return
        if not ride.looks:
            # Nobody looks for one on a way out of a fight: that tells nothing
            return
        metres, place, age = known
        camera = getattr(getattr(self.minimap, 'result', None), 'camera', None)
        logger.attr('SpecialRide', f'{ride.how}, {metres:.0f} m {side_told(ride.here, place, camera)}, of a known one'
                    + (f' ({age / 60:.0f} min ago)' if age >= 60 else '') + f': {ride.told}')
        if not ride.sign and metres <= RIDE_MISS and age < MISS_SECONDS:
            self.special_ride_picture(ride)

    def special_ride_known(self, ride):
        """
        Returns:
            tuple[float, tuple[float, float], float] | None: Metres from the start to the nearest special kibo known on
                its plane, its place and how many seconds ago it was there. None without one within RIDE_KNOWN
        """
        from tasks.kibo.special import _LEFT
        if ride.here is None:
            return None
        places = [(row[1:3], ride.time - row[3]) for row in _LEFT if row[0] == ride.plane]
        if self._special_at is not None and self.minimap.plane == ride.plane:
            places.append((tuple(self._special_at), 0.))
        places = [(math.dist(ride.here, place), place, max(age, 0.)) for place, age in places]
        return min((row for row in places if row[0] <= RIDE_KNOWN), default=None)

    def special_ride_missed(self, plane, place):
        """
        One is noticed now: the starts before near it that showed nothing are misses, one line for all of them. Those
        without a look that counts are none.

        Args:
            plane (int):
            place (tuple[float, float] | None): World (x, z)
        """
        now = time.time()
        if place is None:
            return
        rides = [(math.dist(ride.here, place), ride) for ride in _RIDES
                 if ride.over and ride.looks and not ride.sign and not ride.missed and ride.plane == plane
                 and ride.here is not None and now - ride.time <= MISS_SECONDS]
        rides = [(metres, ride) for metres, ride in rides if metres <= RIDE_MISS]
        if not rides:
            return
        metres, ride = min(rides, key=lambda row: row[0])
        for _, row in rides:
            row.missed = True
        logger.attr('SpecialRide', f'MISSED: {ride.how} {metres:.0f} m from it, {now - ride.time:.0f} s ago, '
                    + ride.told + (f', and {len(rides) - 1} more' if len(rides) > 1 else ''))
        self.special_ride_picture(ride)

    @staticmethod
    def special_ride_picture(ride):
        """The minimaps of its first seconds, nothing else is on the picture"""
        from tasks.combat.boss_catch import mask_and_save_boss_screenshot
        if not ride.pictures:
            return
        row = np.hstack(ride.pictures)
        image = np.zeros((720, 1280, 3), np.uint8)
        image[270:270 + row.shape[0], 90:90 + row.shape[1]] = row
        ride.pictures = []
        mask_and_save_boss_screenshot(image, prefix='special_ride')
