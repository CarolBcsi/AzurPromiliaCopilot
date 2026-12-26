"""
T24 阻止捣乱的地息灵: the round itself. She looks while she runs and goes from mole to mole without a stop.

By the game's own data (ast_level_puzzle_whack_mole, pre_puzzle_mole) two moles and a decoy come up at a free hole: one
every 2 to 3 s, in the second half of the round one every 0 to 1 s. A mole can be hit for 3.0 s from its first move, its
question mark floats over it from .5 to 2.8 s. Hit or gone, it may come up elsewhere a second later. That is 26 moles in
70 s for the 10 of three stars. She runs 7 m while one is up, so every mole she sees in time is hers, and what counts is
how many holes she sees. The view stands (12-16 20:21: 88 to 94 degrees over 40 s of runs), so it is turned once, to
where most holes are in it from the place she waits at.
"""
import math
import time
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from alasio.logger import logger

from tasks.combat.field import FIGHT_ATTACK
from tasks.explore.minigames.cage_route import _floor
from tasks.explore.minigames.chick_pilot import Motion
from tasks.explore.minigames.mole_sight import (
    BEHIND, PLAYER_BOX, VIEW_METRES, mark_at, on_screen, screen_angle, visible_moles)
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import angle_diff, bearing

RUN = MotionModel.RUN_SPEED
# Seconds from the first move of a mole to its question mark, and to the moment it can not be hit any more
QUESTION, UP = .5, 3.
# Metres to the hole at which the swing begins. How far it reaches depends on who leads (a whip hit from 4 m, 12-16): a
# round starts with the first, tries the next one after a hit, and leaves one where fewer than this share hit
REACHES, HITS = (1.1, 1.7, 2.3, 2.9, 3.5), .74
# Seconds of a swing in which she does not get on, and from it to the hit
SWING, HIT = .45, .25
# Seconds after a swing before the counter, read twice, can show it, and after which one that did not score has missed
COUNTED, UNCOUNTED = .6, 2.
# Seconds a picture may be old when a swing is decided on it, and the most the swing comes later: a kibo walks
OLD, AHEAD = .6, .5
# And after the look for kibo right before the swing, that takes .2 s on a fast core, .9 s on a slow one
SWING_OLD = 1.
# Seconds without its question mark, where it would be seen, until a mole counts as gone
GONE = .5
# Metres from her post she stays at
AT_POST = .8
# What a swing may meet beside the mole: metres more than it is known to reach, and degrees to a side. A sapling there
# costs 2 points, and nothing tells that one stands in a hole
WIDE, SIDE = .6, 60.
# Pixels of a push: over 70 she runs, at 85 she goes on by herself after it
PUSH = 76


@dataclass
class Mole:
    """
    Attributes:
        early: When its question mark came up at the earliest: after the last picture of the hole without one
        first: When it was seen first, the latest it can have come up
        last: When it was seen last
        looks: Pictures it was seen on
    """
    early: float
    first: float
    last: float
    looks: int = 1

    def there(self, when):
        """How likely it can still be hit at a time, 0 to 1"""
        gone = self.early + UP - QUESTION, self.first + UP - QUESTION
        return min(max((gone[1] - when) / max(gone[1] - gone[0], .01), 0.), 1.)


def clear(here, view, hole, rise=0.):
    """
    How well the question mark over a hole can be read from a place, 0 to 1.

    Args:
        here: (x, z)
        view: Bearing of the camera
        hole: (x, z)
        rise: Metres the hole lies over her feet
    """
    dist, angle = math.dist(here, hole[:2]), angle_diff(bearing(here, hole), view)
    if not VIEW_METRES[0] <= dist <= VIEW_METRES[1] or not on_screen(dist, angle):
        return 0.
    x, y, _ = mark_at(dist, angle, rise)
    left, top, right, bottom = PLAYER_BOX
    if not 40 < x < 1240 or not 130 < y < 640 or left - 10 <= x <= right + 10 and top - 15 <= y <= bottom:
        return 0.
    # The buttons lie over the lower right
    return .5 if x > 850 and y > 380 else 1.


@dataclass(frozen=True)
class Post:
    """Where she waits for a mole, and which way the view looks for the whole round"""
    point: tuple
    view: float


def plan_post(walk, sign, holes, reach=7., step=.5):
    """
    The post and the view from which most holes are seen, near to them: a metre more on the average costs as much as
    one hole less in view (weighed by simulated rounds).

    Args:
        walk: WalkGrid of the plane with its navmesh
        sign: (x, z) of the board, it hides what is behind it
        holes: (x, z, y)

    Returns:
        Post: None without a place on the ground
    """
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.vertex_y is None:
        return None
    level = [h[2] for h in holes]
    middle = tuple(float(np.mean([h[k] for h in holes])) for k in (0, 1))
    options = []
    for view in range(0, 360, 10):
        for dx in np.arange(-reach, reach + .1, step):
            for dz in np.arange(-reach, reach + .1, step):
                here = float(middle[0] + dx), float(middle[1] + dz)
                far = [math.dist(here, h[:2]) for h in holes]
                if min(far) < .8:
                    continue
                worth = sum(clear(here, view, h, h[2] - sum(level) / len(level)) * min(1., 1.3 - d / 14.)
                            for h, d in zip(holes, far))
                options.append((worth - sum(far) / len(far) - .03 * math.dist(here, sign[:2]), here, view))
    options.sort(reverse=True)
    good = {}
    for _, here, view in options:
        if here not in good:
            floor, line = _floor(mesh, here), walk.line(sign[:2], here)
            good[here] = None if floor is None or line.is_blocked or line.water or line.steep or any(
                walk.line(here, h[:2]).is_blocked or walk.line(here, h[:2]).water for h in holes) else floor
        if good[here] is None or not _open(walk, mesh, here, good[here], view, sign, holes):
            continue
        return Post(point=(round(here[0], 1), round(here[1], 1)), view=float(view))
    return None


@lru_cache(maxsize=8)
def post_for(plane, sign, holes):
    """The post of a field, worked out once"""
    from tasks.map.route.walk import load_walk

    return plan_post(load_walk(plane), sign, holes)


def _open(walk, mesh, here, floor, view, sign, holes):
    """If the camera has its place behind her and the board does not stand before it"""
    turn = math.radians(view)
    for back in (1., 2., 3., 4.):
        x, z = here[0] - back * math.sin(turn), here[1] - back * math.cos(turn)
        ground = _floor(mesh, (x, z))
        if ground is None or abs(ground - floor) > 1.5 or walk.line(here, (x, z)).is_blocked:
            return False
    camera = here[0] - BEHIND * math.sin(turn), here[1] - BEHIND * math.cos(turn)
    board = math.dist(camera, sign[:2])
    # 1.4 m wide with its posts
    wide = math.degrees(math.atan2(1., max(board, .1)))
    return board > 1. and not any(
        math.dist(camera, h[:2]) > board and abs(angle_diff(bearing(camera, h), bearing(camera, sign))) < wide
        for h in holes)


class Pilot:
    """
    Args:
        holes: (x, z, y) of the holes
        post (Post):
        floor: ((x, z)) -> height of the ground or None
        free: ((x, z), (x, z)) -> if she can run straight from one to the other
        see: visible_moles, or what stands for it
    """

    def __init__(self, ui, spec, holes, post, floor=None, free=None, see=visible_moles, clock=time.time):
        self.ui, self.spec, self.holes, self.post = ui, spec, [tuple(h) for h in holes], post
        self.floor, self.free, self.see, self.clock = floor, free, see, clock
        self.motion = Motion()
        # Bearings of the view, by the cone of the minimap and by the moles seen
        self.views = []
        # Hole: Mole, and when the hole was last seen without one, times of pictures
        self.moles, self.empty = {}, {}
        # Hole: when the swing at it hits, and since when its mole was seen, times of pictures
        self.struck = {}
        # When the last look was, the last swing, and seconds between two looks
        self.looked, self.swing, self.took = None, -math.inf, .35
        # When the last picture was taken, and where she was on it
        self.taken, self.place = -math.inf, None
        # Until when the swing holds her
        self.busy = 0.
        self.strikes = 0
        # Hits and misses from each of REACHES, the one in use, and the swings not known yet: (when, which reach, hole,
        # if the mole was up for sure)
        self.tally = [[0, 0] for _ in REACHES]
        self.rung, self.swings = 0, []

    @property
    def view(self):
        """
        The view stands for the whole round, the middle of all readings is it: a third of them were 18 degrees off
        (20267, 20505)
        """
        off = sorted(angle_diff(v, self.views[-1]) for v in self.views)
        return (self.views[-1] + off[len(off) // 2]) % 360.

    def look(self, image, fix, now, taken=None):
        """
        Args:
            image: Screenshot
            fix: Of the minimap on it, a good one
            now: clock()
            taken: When the picture was taken, None if the device does not tell
        """
        if self.looked is not None:
            self.took += .3 * (min(now - self.looked, 1.) - self.took)
        self.looked = now
        taken = taken if isinstance(taken, float) else now - .1
        here = fix.position
        self.taken, self.place = taken, here
        self.motion.fix(here, taken)
        for swing in [s for s in self.swings if now - s[0] > UNCOUNTED]:
            if swing[3]:
                self._learn(swing, 1)
            else:
                # It may have come too late: 3 of the 9 at 20267 12-26 did, each taken for one that fell short
                self.swings.remove(swing)
        self.views = [*self.views[-40:], (fix.camera + GotoController.CONE_OFFSET) % 360.]
        view, floor = self.view, self.floor(here) if self.floor is not None else None
        shown = set()
        for dist, hole, (column, _) in self.see(image, here, view, self.holes, floor):
            hole = tuple(hole)
            shown.add(hole)
            if dist > 2.5 and abs(angle_diff(bearing(here, hole), view)) < 90.:
                # Where its mark is on the screen tells the view better than the cone
                self.views += [(bearing(here, hole) - screen_angle(column, dist)) % 360.] * 2
            hit, struck = self.struck.get(hole, (-math.inf, None))
            if taken < hit:
                continue
            mole = self.moles.get(hole)
            if mole is None and struck is not None and taken - hit < .6 and taken - struck.first < UP - QUESTION - .5:
                # Still there right after the swing it was missed, it did not come up anew
                for swing in [s for s in self.swings if s[2] == hole]:
                    self._learn(swing, 1)
                mole = struck
            if mole is None or taken - mole.first > UP - QUESTION:
                # One mole does not show it that long: the next one came up there
                early = max(self.empty.get(hole, -math.inf), hit, taken - UP + QUESTION)
                self.moles[hole] = Mole(min(early, taken), taken, taken)
            else:
                mole.last, mole.looks = taken, mole.looks + 1
                self.moles[hole] = mole
        for hole in self.holes:
            if hole in shown:
                continue
            rise, mole = 0. if floor is None else hole[2] - floor, self.moles.get(hole)
            seen = clear(here, view, hole, rise) == 1.
            if mole is None:
                if seen:
                    self.empty[hole] = taken
            elif taken - mole.first > UP - QUESTION + .2 or seen and taken - mole.last > GONE:
                del self.moles[hole]

    def lost(self, seconds=1.):
        """If her place was not read for a while"""
        return self.looked is None or self.clock() - self.looked > seconds

    def swung_within(self, seconds):
        return self.clock() - self.swing < seconds

    def scored(self):
        """The counter went up: by the last swing that is old enough for it"""
        known = [s for s in self.swings if self.clock() - s[0] > COUNTED] or self.swings
        if known:
            self._learn(known[-1], 0)

    def _learn(self, swing, met):
        """How far a swing reaches, by one of them: 0 it met the mole, 1 it did not. The ones before it stay unknown"""
        self.swings = self.swings[self.swings.index(swing) + 1:]
        self.tally[swing[1]][met] += 1
        self.rung = 0
        for k, (hits, misses) in enumerate(self.tally):
            # One not tried yet counts as good, after a hit from the one before
            if (hits + 1.) / (hits + misses + 1.34) < HITS or k and not any(h for h, _ in self.tally[k - 1:]):
                break
            self.rung = k

    def act(self, clear=None):
        """
        The next order: to the mole she is at first, else back to her post.

        Args:
            clear: () -> bool, asked right before a swing: if nothing stands there that it must not hit
        """
        now = self.clock()
        if self.motion.place is None or now < self.busy - self.took:
            return
        begin = max(now, self.busy)
        # When and where the order takes hold, in the time of the pictures
        when = begin + self.motion.delay
        here = self.motion.at(when)
        best = None
        for hole, mole in self.moles.items():
            dist, around = math.dist(here, hole[:2]), self._around(here, hole)
            if around:
                # The plan checked the ways from the post
                dist = math.dist(here, self.post.point) + math.dist(self.post.point, hole[:2])
            if not around and not self._alone(here, hole, dist):
                continue
            run = max(0., dist - REACHES[self.rung]) / RUN
            worth = mole.there(when + run + HIT - .15) / (run + SWING + HIT)
            if worth > 0. and (best is None or worth > best[0]):
                best = worth, run, dist, hole, around
        if best is None:
            self._wait(here, begin - now)
            return
        _, run, dist, hole, around = best
        self._go(bearing(here, self.post.point if around else hole), begin - now)
        if around or run > min(self.took, AHEAD) + .1 or now - self.taken > OLD or not self._shown(hole):
            return
        if self.moles[hole].looks < 2 and self.moles[hole].last < self.taken:
            # Read once and not on the last picture: it may have been another one's
            return
        if clear is not None and not clear():
            self.halt()
            return
        then = self.clock()
        if then - self.taken > SWING_OLD:
            # The search for kibo takes up to a second on a slow computer. One may have come near since the picture
            self.halt()
            return
        later, mole = max(begin + run - then, 0.), self.moles.pop(hole)
        self.ui.joystick.tap(FIGHT_ATTACK, delay_ms=round(later * 1000))
        self.strikes += 1
        gap = min(dist, REACHES[self.rung])
        rung = max((k for k, reach in enumerate(REACHES) if reach <= gap + .1), default=0)
        logger.info(f'T24 pl={self.spec.id}: strike at {hole[:2]} from {gap:.1f} m, {dist:.1f} m before the run, '
                    f'up for {when + run - mole.first + QUESTION:.1f} to {when + run - mole.early + QUESTION:.1f}s, '
                    f'seen on {mole.looks} pictures')
        hit = self.swing = then + later
        self.swings.append((hit, rung, hole, mole.there(when + run + HIT) == 1.))
        self.motion.push(hit)
        self.busy = hit + SWING
        self.struck[hole] = hit + self.motion.delay + HIT, mole

    def _alone(self, here, hole, dist):
        """If a swing at a hole, begun as far from it as she does now, meets no other hole"""
        gap = min(dist, REACHES[self.rung])
        at = tuple(h + (p - h) * gap / max(dist, .01) for h, p in zip(hole, here))
        facing = bearing(at, hole) if gap > .1 else bearing(here, hole)
        return not any(math.dist(at, other[:2]) < gap + WIDE and abs(angle_diff(bearing(at, other), facing)) < SIDE
                       for other in self.holes if other != hole)

    def _around(self, here, hole):
        """If she has to go to a hole by the post. Seen there she has been to it, wherever she runs on to until now"""
        return (self.free is not None and not self.free(here, hole[:2])
                and min(math.dist(p, self.post.point) for p in (here, self.place)) > AT_POST)

    def _shown(self, hole):
        """If the place of a hole is on the last picture, and with it what stands there"""
        return on_screen(math.dist(self.place, hole[:2]), angle_diff(bearing(self.place, hole), self.view))

    def _wait(self, here, after):
        if math.dist(here, self.post.point) > AT_POST:
            self._go(bearing(here, self.post.point), after)
        else:
            self.halt(after)

    def _go(self, angle, after=0.):
        joystick, then = self.ui.joystick, self.clock() + max(after, 0.)
        joystick.camera = self.view
        joystick.steer(angle, radius=PUSH, after=after)
        self.motion.push(then, angle, RUN)

    def halt(self, after=0.):
        """Lets the stick go: at her post, and where she must not do anything"""
        if self.ui.joystick.is_down:
            then = self.clock() + max(after, 0.)
            self.ui.joystick.release(after=after)
            self.motion.push(then)
