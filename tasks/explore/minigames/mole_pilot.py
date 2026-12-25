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
    GLYPH_AT, MOUND_FROM_QUESTION, PLAYER_BOX, VIEW_METRES, mound_y, on_screen, project_x, screen_angle, visible_moles)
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
# Seconds without its question mark, where it would be seen, until a mole counts as gone
GONE = .5
# Metres from her post she stays at
AT_POST = .8
# Pixels of a push: over 70 she runs, at 85 she goes on by herself after it
PUSH = 76
# Metres the camera hangs behind her
BEHIND = 4.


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
    size = GLYPH_AT / (dist + BEHIND)
    x = project_x(dist, angle) - MOUND_FROM_QUESTION[0] * size
    y = mound_y(dist, rise) - MOUND_FROM_QUESTION[1] * size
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
    for back in range(1, int(BEHIND) + 1):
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
        see: visible_moles, or what stands for it
    """

    def __init__(self, ui, spec, holes, post, floor=None, see=visible_moles, clock=time.time):
        self.ui, self.spec, self.holes, self.post = ui, spec, [tuple(h) for h in holes], post
        self.floor, self.see, self.clock = floor, see, clock
        self.motion = Motion()
        # Bearings of the view, of the minimap and by the moles seen
        self.views = []
        # Hole: when its question mark was seen first and last, times of pictures
        self.moles = {}
        # Hole: when the swing at it hits, and since when its mole was seen, times of pictures
        self.struck = {}
        # When the last look was, the last swing, and seconds between two looks
        self.looked, self.swing, self.took = None, -math.inf, .35
        # Until when the swing holds her
        self.busy = 0.
        self.strikes = 0
        # Hits and misses from each of REACHES, the one in use, and the one of the last swing until it is known
        self.tally = [[0, 0] for _ in REACHES]
        self.rung, self.swung = 0, None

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
        self.motion.fix(here, taken)
        self.views = [*self.views[-40:], fix.camera]
        view, floor = self.view, self.floor(here) if self.floor is not None else None
        shown = set()
        for dist, hole, _, column in self.see(image, here, view, self.holes, floor):
            hole = tuple(hole)
            shown.add(hole)
            if dist > 2.5:
                # Where it stands on the screen tells the view better than the cone
                self.views += [(bearing(here, hole) - screen_angle(column, dist)) % 360.] * 2
            hit, begun = self.struck.get(hole, (-math.inf, taken))
            if taken < hit:
                continue
            # Still there right after the swing it was missed, it did not come up anew
            again = taken - hit < .6 and hole not in self.moles
            if again and taken - begun < UP - QUESTION - .5:
                self._learn(1)
            first, last = self.moles.get(hole, (begun if again else taken, taken))
            # One mole does not show it that long: the next one came up there
            self.moles[hole] = (taken if taken - first > UP - QUESTION else first), taken
        for hole, (first, last) in list(self.moles.items()):
            rise = 0. if floor is None else hole[2] - floor
            if (taken - first > UP - QUESTION + .2 or
                    hole not in shown and taken - last > GONE and clear(here, view, hole, rise) == 1.):
                del self.moles[hole]

    def lost(self, seconds=1.):
        """If her place was not read for a while"""
        return self.looked is None or self.clock() - self.looked > seconds

    def swung_within(self, seconds):
        return self.clock() - self.swing < seconds

    def scored(self):
        """The counter went up"""
        self._learn(0)

    def _learn(self, met):
        """How far her swing reaches, by the last one: 0 it met the mole, 1 it did not"""
        if self.swung is None:
            return
        self.tally[self.swung][met] += 1
        self.swung = None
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
        for hole, (first, _) in self.moles.items():
            dist = math.dist(here, hole[:2])
            run = max(0., dist - REACHES[self.rung]) / RUN
            if when + run + HIT < first - QUESTION + UP + .15 and (best is None or run < best[0]):
                best = run, dist, hole
        if best is None:
            self._wait(here, begin - now)
            return
        run, dist, hole = best
        self._go(bearing(here, hole), begin - now)
        if run > self.took + .1:
            return
        if clear is not None and not clear():
            self.halt()
            return
        then = self.clock()
        later = max(begin + run - then, 0.)
        self.ui.joystick.tap(FIGHT_ATTACK, delay_ms=round(later * 1000))
        self.strikes += 1
        gap = min(dist, REACHES[self.rung])
        self.swung = max((k for k, reach in enumerate(REACHES) if reach <= gap + .1), default=None)
        logger.info(f'T24 pl={self.spec.id}: strike at {hole[:2]} from {gap:.1f} m, {dist:.1f} m before the run, '
                    f'up for {when + run - self.moles[hole][0] + QUESTION:.1f}s')
        hit = self.swing = then + later
        self.motion.push(hit)
        self.busy = hit + SWING
        self.struck[hole] = hit + self.motion.delay + HIT, self.moles.pop(hole)[0]

    def _wait(self, here, after):
        if math.dist(here, self.post.point) > AT_POST:
            self._go(bearing(here, self.post.point), after)
        else:
            self.halt(after)

    def _go(self, angle, after=0.):
        joystick, then = self.ui.joystick, self.clock() + max(after, 0.)
        joystick.camera = (self.view + GotoController.CONE_OFFSET) % 360.
        joystick.steer(angle, radius=PUSH, after=after)
        self.motion.push(then, angle, RUN)

    def halt(self, after=0.):
        """Lets the stick go: at her post, and where she must not do anything"""
        if self.ui.joystick.is_down:
            then = self.clock() + max(after, 0.)
            self.ui.joystick.release(after=after)
            self.motion.push(then)
