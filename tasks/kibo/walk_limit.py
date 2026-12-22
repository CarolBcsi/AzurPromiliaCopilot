"""
How long the way to a kibo takes, and when to give a walk up. For the walks to one of many stops (KiboCollect,
KiboFarm, KiboRare): the next stop is worth more than the end of this walk (live 12-23: 257 s and 140 s for two stops
that were never reached, half of the slot).
"""
import math
import time
from dataclasses import dataclass

from alasio.logger import logger

# Seconds of a teleport with the page of the big map (live 12-23: 24 to 38)
TELEPORT_SECONDS = 30.
# Way of the walk against the straight line, where no route is planned
DETOUR = 1.3
# A walk that did not come PROGRESS_METRES nearer in PROGRESS_SECONDS is over
PROGRESS_METRES = 5.
PROGRESS_SECONDS = 15.
# So is one that takes this many times the planned seconds, short ones have LEAST_SECONDS
OVERTIME = 1.5
LEAST_SECONDS = 25.
# Seconds a frame counts for at most without getting nearer: a slow host has frames of 2 s and more, and one or two of
# them say nothing. The planned seconds are on the clock, a longer gap than HANDLED_SECONDS was a fight or a page
FRAME_SECONDS = 1.
HANDLED_SECONDS = 10.
# She stands elsewhere, awake at a landing or moved by a fight, and the walk is planned anew: so many metres from the
# last look, fewer after PAUSE_SECONDS without one
JUMP_METRES = 20.
MOVED_METRES = 10.
PAUSE_SECONDS = 2.5


@dataclass(frozen=True)
class Pace:
    """
    Metres a second, for the seconds of a way. Fitted to 337 walks of 12-20..23 (median by distance): 75 m on foot
    15 s, 242 m 55 s; in the air 34 m 20 s, 94 m 26 s, 175 m 41 s, takeoff and landing included.
    """
    ground: float = 6.
    # 0 if the character has no mount that flies without stamina
    fly: float = 0.
    fly_seconds: float = 14.

    def seconds(self, metres, straight=None):
        """
        Args:
            metres (float): Of the route on the ground, inf if there is none
            straight (float): Of the way through the air
        """
        walk = metres / self.ground
        return min(walk, self.air(straight)) if self.fly and straight is not None else walk

    def air(self, straight):
        """
        Args:
            straight (float): Metres

        Returns:
            float: Seconds, with those of a slow mount if it is not known to fly without stamina
        """
        return straight / (self.fly or 4.) + self.fly_seconds


ON_FOOT = Pace()


class WalkLimit:
    """
    One walk along `points`, asked on every frame of it.
    """

    def __init__(self, points, pace):
        """
        Args:
            points (list[tuple[float, float]]): Via points and the target
            pace (Pace):
        """
        self.pace = pace
        # Time of the last frame, time and place of the last one with a position
        self.last = None
        self.seen = None
        self.start([(float(p[0]), float(p[1])) for p in points])

    def start(self, points):
        self.points = points
        self.left = [0.] * len(points)
        for k in range(len(points) - 2, -1, -1):
            self.left[k] = self.left[k + 1] + math.dist(points[k], points[k + 1])
        self.next = 0
        self.planned = None
        self.straight = 0.
        # Seconds on the clock and in frames, and the shortest way left with the seconds in frames when it was
        self.clock = 0.
        self.walked = 0.
        self.best = None
        self.best_at = 0.

    def way_left(self, position):
        """
        Metres to go along the points. Only the next ones count: of a way round a lake the end is near all the time.
        A sharp turn back is skipped too early, none of 2777 real ways has one (12-23).
        """
        while self.next + 1 < len(self.points):
            leg = self.left[self.next] - self.left[self.next + 1]
            if math.dist(position, self.points[self.next]) > 6. \
                    and math.dist(position, self.points[self.next + 1]) >= leg:
                break
            self.next += 1
        return math.dist(position, self.points[self.next]) + self.left[self.next]

    def step(self, position, flying=False, now=None):
        """
        Args:
            position (tuple[float, float] | None): None if not known
            flying (bool): Climbing brings nobody nearer, in the air only the planned seconds count

        Returns:
            str: '' to walk on, or why the walk is over
        """
        now = time.time() if now is None else now
        gap = now - self.last if self.last is not None else 0.
        self.walked += min(gap, FRAME_SECONDS)
        self.clock += gap if gap <= HANDLED_SECONDS else FRAME_SECONDS
        self.last = now
        if position is None:
            return ''
        if self.seen is not None:
            moved = math.dist(position, self.seen[1])
            if moved > JUMP_METRES or (moved > MOVED_METRES and now - self.seen[0] > PAUSE_SECONDS):
                self.start(self.points[-1:])
        self.seen = now, position
        if self.planned is None:
            self.straight = math.dist(position, self.points[-1])
            self.planned = self.pace.seconds(self.way_left(position), self.straight)
        if flying:
            # The walk decides for itself when it flies
            self.planned = max(self.planned, self.pace.air(self.straight))
            # It leaves the points of the ground
            self.next = min(range(len(self.points)), key=lambda k: math.dist(position, self.points[k]) + self.left[k])
        left = self.way_left(position)
        if self.clock > max(self.planned * OVERTIME, LEAST_SECONDS):
            return f'{self.clock:.0f} s for a way of {self.planned:.0f} s'
        if self.best is None or flying or left <= self.best - PROGRESS_METRES:
            self.best, self.best_at = left, self.walked
        elif self.walked - self.best_at > PROGRESS_SECONDS:
            return f'no nearer than {self.best:.0f} m in {self.walked - self.best_at:.0f} s'
        return ''


class WalkLimitMixin:
    """
    For a World task: kibo_goto() is world_goto() with a WalkLimit.
    """
    # Why the last kibo_goto() was given up, '' if it was not
    walk_given_up = ''
    _walk_limit = None
    _walk_limited = False

    def kibo_pace(self):
        """
        Returns:
            Pace: Of the character, as far as its mounts are known by now
        """
        if self.nav_fly_has_stamina is False:
            return Pace(fly=6.5)
        return ON_FOOT

    def kibo_goto(self, plane, position, **kwargs):
        """
        Args:
            plane (MapPlane | int):
            position (tuple[float, float]):
            kwargs: See world_goto()

        Returns:
            bool: If arrived. If not, `walk_given_up` tells whether the way is a bad one

        Pages:
            in: Any
            out: page_main
        """
        self.walk_given_up = ''
        self._walk_limited = True
        try:
            return bool(self.world_goto(plane, position, **kwargs))
        finally:
            self._walk_limited = False

    def route_walk(self, via, stop, threshold=None, height=None):
        # Walks inside of this one, e.g. to a special kibo met on the way, have no limit
        outer, self._walk_limit = self._walk_limit, None
        if self._walk_limited:
            self._walk_limited = False
            self._walk_limit = WalkLimit([*via, stop.position], self.kibo_pace())
        try:
            return super().route_walk(via, stop, threshold=threshold, height=height)
        finally:
            self._walk_limit = outer

    def nav_interrupts(self):
        checks = super().nav_interrupts()
        # Armed while the walk itself goes on, not while something met on it is handled
        if self._walk_limit is not None and self._special_armed:
            checks = checks + [self.is_walk_over]
        return checks

    def is_walk_over(self):
        """
        Returns:
            bool: If the walk of kibo_goto() is given up
        """
        self.walk_given_up = self._walk_limit.step(self.minimap.position, flying=self.nav_flying)
        if self.walk_given_up:
            logger.warning(f'Walk given up: {self.walk_given_up}')
        return bool(self.walk_given_up)
