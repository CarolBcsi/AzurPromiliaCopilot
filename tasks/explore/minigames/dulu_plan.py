"""Which way to run next so that the Dulu ends in the pen, from the rules it flees by.

The rules are the client's behaviour trees bevtree_puzzle_herd_dulu and .._escape: while the player is nearer than 8 m a
Dulu picks a point 3-5 m away every 0.3 s, inside a cone straight away from him (`dulu_pens`: 30 to 90 degrees), and
runs there at 5 m/s. Out of his reach it stops at once and strolls round its first place again after 5 s.
It is faster than he is: it can't be caught, only sent. Where it goes depends on where he stands.

How long it takes from every place of the Dulu and of the player to have it in is worked out beforehand, minutes for a
pen (`dev_tools/dulu_values.py`), and comes as assets/explore/dulu/<id>.npz. In the round she looks one step ahead with
the same rules and takes the direction after which least is left.
"""
import hashlib
import math
import os

import numpy as np

from alasio.ext import env
from alasio.logger import logger

from tasks.explore.minigames.dulu_field import CELL, HALF, SHIFTS

FLEE = 8.
SPEED = 5.
RUN_SPEED = 4.25
STEP = .1
# The values: directions the player may stand in from the Dulu and how far off (at the last one it stands), and seconds
# of one step
SIDES = 36
LAYERS = (3., 4.7, 6.4, 8.1, 9.8)
ONE = .5
# How far beside its way a Dulu runs over one step, share of its cone: a new direction every 0.3 s, they even out in
# part
SPREAD = .4
# Metres from the pen up to which a Dulu may be driven, and what it costs to have it further off: it is let go home
REACH, LOST = 34., 40.
NEVER = 300.
# In the files: every second cell each way, half seconds, 255 for never. All cells and quarters of a second are 7 MB for
# the pens instead of 2 and won no more rounds (simulated, 220 each)
GRID, UNKNOWN = 2, 255
FOLDER = os.path.join(str(env.PROJECT_ROOT), 'assets', 'explore', 'dulu')
# Metres from a Dulu within which she runs by the values, a metre more once she does. Further off she walks to its best
# side, a ring STAND metres from it
NEAR = 9.5
STAND = 8.4
# Seconds another side has to be better than the one she walks to
KEEP = 3.
# She does not go that near to where a Dulu is: it is faster, one she can get to is held by a wall, goes anywhere next.
# Seconds that every metre nearer costs. Simulated, 400 rounds each: 381 won without it, 387 with it
CLOSEST, CLOSER = 2.2, 4.
# It does not move although she is near: it stands in a corner, only its own way home leads out of there
HELD_SECONDS, HELD_METRES, HELD_NEAR = 4., 1.5, 7.


def key(centre, cone, radius, rails, mesh):
    """
    Of everything the values of a pen are worked out from. With another game version or other rules the file does not
    fit any more.

    Args:
        centre: (x, z, height) of the pen
        cone: Degrees of the cone a Dulu flees in
        radius: Radius of the pen
        rails: What stands there, as Ground takes it
        mesh: NavMesh

    Returns:
        str:
    """
    rules = FLEE, SPEED, RUN_SPEED, STEP, SIDES, LAYERS, ONE, SPREAD, REACH, LOST, CELL, HALF, cone, radius
    rails = np.round(np.array([centre, *(r[:3] for r in rails), *((*r[3:], 0) for r in rails)], float) * 100)
    corners = np.concatenate([mesh.vertices[mesh.triangles] - centre[:2], mesh.vertex_y[mesh.triangles][..., None]], 2)
    corners = corners[(np.abs(corners[..., :2]) < HALF).all(2).any(1)]
    parts = repr(rules).encode(), rails.astype(np.int64).tobytes(), np.round(corners * 100).astype(np.int64).tobytes()
    return hashlib.sha256(b'|'.join(parts)).hexdigest()[:16]


def save(plid, key_, value, folder=FOLDER):
    """
    Args:
        plid: Id of the challenge
        key_: key()
        value: (layers, sides, n, n) seconds
    """
    value = value[:, :, ::GRID, ::GRID]
    cells = np.flatnonzero((value < NEVER).any((0, 1)))
    value = value.reshape(*value.shape[:2], -1)[..., cells]
    value = np.where(value < NEVER, np.minimum(np.round(value * 2), UNKNOWN - 1), UNKNOWN).astype(np.uint8)
    os.makedirs(folder, exist_ok=True)
    # Neighbours differ little: the difference packs to half the size
    np.savez_compressed(os.path.join(folder, f'{plid}.npz'), key=np.array(key_), cells=cells.astype(np.uint16),
                        value=np.diff(value, axis=1, prepend=np.uint8(0)))


def planned(plid):
    """
    Returns:
        bool: Whether this pen is played. 20112 is not: 7 of 20 simulated rounds won, the third Dulu ends in a corner of
            the terrace that only its own way home leads out of
    """
    return os.path.exists(os.path.join(FOLDER, f'{plid}.npz'))


def load(plid, key_, folder=FOLDER):
    """
    Args:
        plid: Id of the challenge
        key_: key(), None to take the file as it is

    Returns:
        Values: None without a file for this pen as it is now
    """
    file = os.path.join(folder, f'{plid}.npz')
    if not os.path.exists(file):
        logger.warning(f'T26 pl={plid}: no plan for this pen')
        return None
    with np.load(file) as data:
        if key_ is not None and str(data['key']) != key_:
            logger.warning(f'T26 pl={plid}: the plan was made for a pen with other data, it is not used '
                           f'(dev_tools.dulu_values makes it again)')
            return None
        value = np.cumsum(data['value'], axis=1, dtype=np.uint8)
        return Values(data['cells'].astype(int), np.where(value == UNKNOWN, NEVER, value / 2.).astype(np.float32))


class Values:
    """
    Seconds by layer and side of her and place of the Dulu.

    Args:
        cells: (m,) places of the grid of the files that have values
        value: (layers, sides, m) seconds
    """

    def __init__(self, cells, value):
        n = self.n = round(2 * HALF / CELL) // GRID
        self.value = np.concatenate([value, np.full((*value.shape[:2], 1), NEVER, np.float32)], 2)
        number = np.full(n * n, -1)
        number[cells] = np.arange(len(cells))
        self.own = number >= 0
        # A fence and what is next to it have the values of the nearest ground: a read may put a Dulu there
        number = number.reshape(n, n)
        for _ in range(2):
            for shift in sorted(SHIFTS, key=lambda s: abs(s[0]) + abs(s[1])):
                number = np.where(number < 0, np.roll(number, shift, (0, 1)), number)
        self.number = np.where(number < 0, len(cells), number).ravel()

    def at(self, layer, side, dulu):
        """
        Args:
            layer: (4, n) numbers
            side: (4, n) numbers
            dulu: (n, 2) metres from the pen

        Returns:
            tuple: (4, 4, n) seconds at the four places of the grid round each Dulu, and how much each of them counts
        """
        x, z = ((dulu + HALF) / CELL - .5).clip(0, GRID * (self.n - 1) - 1e-6).T / GRID
        i, j = x.astype(int), z.astype(int)
        x, z = x - i, z - j
        seconds, weight = [], []
        for dj, di, share in ((0, 0, (1 - x) * (1 - z)), (0, 1, x * (1 - z)), (1, 0, (1 - x) * z), (1, 1, x * z)):
            place = (j + dj) * self.n + i + di
            seconds.append(self.value[layer, side, self.number[place]])
            weight.append((seconds[-1] < NEVER) * share * np.where(self.own[place], 1., .02))
        return np.stack(seconds), np.stack(weight)


class Drive:
    """
    The seconds it takes to bring a Dulu in, for every place of the Dulu and of the player round it.

    Args:
        ground: Ground round the pen
        radius: Radius of the pen
        cone: Degrees of the cone a Dulu flees in
        values: Values
    """

    def __init__(self, ground, radius, cone, values=None):
        self.ground, self.radius, self.values = ground, radius, values
        spread = math.radians(cone) * SPREAD
        self.cone = (0., -spread, spread)
        self.way = ground.to_pen(radius)

    def _round(self, rel):
        """
        Args:
            rel: (n, 2) metres from the Dulu to her

        Returns:
            tuple: (4, n) layer * SIDES + side of the four values round her, (4, n) their shares
        """
        side = np.arctan2(rel[:, 0], rel[:, 1]) / (2 * math.pi) * SIDES
        low = np.floor(side).astype(int)
        apart = np.interp(np.hypot(rel[:, 0], rel[:, 1]), LAYERS, np.arange(len(LAYERS)))
        layer = np.minimum(apart.astype(int), len(LAYERS) - 2)
        share, far = side - low, apart - layer
        at = np.stack([(layer + i) * SIDES + (low + k) % SIDES for i in (0, 1) for k in (0, 1)])
        return at, np.stack([(far if i else 1 - far) * (share if k else 1 - share) for i in (0, 1) for k in (0, 1)])

    def _reached(self, players, dulu, states):
        """
        Returns:
            np.ndarray: (4, n) whether she gets to the places of _round in a straight line. Without that the values went
                through a fence: she stood inside the pen of 20112 for 100 s, the Dulu 8 m off behind the fence
        """
        layer, side = np.divmod(states, SIDES)
        a = side * 2 * math.pi / SIDES
        to = dulu + np.array(LAYERS)[layer][..., None] * np.stack([np.sin(a), np.cos(a)], -1)
        return np.all([self.ground.is_free(players + part * (to - players)) for part in (.25, .5, .75, 1.)], axis=0)

    def _step(self, players, run, dulu, aside):
        """She runs in one direction for ONE, the Dulu flee from her."""
        c, s = np.cos(aside), np.sin(aside)
        inside = np.full(len(players), np.inf)
        steps = round(ONE / STEP)
        for i in range(steps):
            moved = players + run * RUN_SPEED * STEP
            players = np.where(self.ground.is_free(moved)[:, None], moved, players)
            away = dulu - players
            apart = np.maximum(np.hypot(away[:, 0], away[:, 1]), 1e-6)
            dx, dz = (away / apart[:, None] * SPEED * STEP).T
            moved = self._slide(dulu, dx * c + dz * s, dz * c - dx * s)
            dulu = np.where((apart < FLEE)[:, None], moved, dulu)
            there = np.hypot(*(dulu - self.ground.centre).T) <= self.radius
            inside = np.where(there & np.isinf(inside), (i + 1) * STEP, inside)
        return players, dulu, inside

    def _slide(self, points, dx, dz):
        """Move points, along a wall if one is in the way."""
        moved = points + np.stack(np.broadcast_arrays(dx, dz), -1)
        held = np.flatnonzero(~self.ground.is_free(moved))
        if not len(held):
            return moved
        dx, dz = (np.broadcast_to(v, len(points))[held] for v in (dx, dz))
        moved[held] = points[held]
        for a in (.6, -.6, 1.2, -1.2):
            c, s = math.cos(a), math.sin(a)
            to = points[held] + np.stack([dx * c + dz * s, dz * c - dx * s], 1) * max(c, .35)
            ok = self.ground.is_free(to)
            moved[held[ok]] = to[ok]
            held, dx, dz = held[~ok], dx[~ok], dz[~ok]
            if not len(held):
                break
        return moved

    def left(self, players, dulu):
        """Seconds still needed, for (n, 2) players and Dulu."""
        rel = players - dulu
        states, weight = self._round(rel)
        layer, side = np.divmod(states, SIDES)
        seconds, share = self.values.at(layer, side, dulu - self.ground.centre)
        weight = share * weight * self._reached(players, dulu, states)
        total = weight.sum((0, 1))
        late = np.maximum(np.hypot(rel[:, 0], rel[:, 1]) - LAYERS[-1], 0.) / RUN_SPEED
        return np.where(total > .0005, (seconds * weight).sum((0, 1)) / np.maximum(total, .0005) + late, NEVER)

    def flee(self, last, here, dulu, seconds):
        """Where a Dulu is after the player went from one place to another."""
        dulu = np.array([dulu], float)
        steps = max(1, round(seconds / STEP))
        for i in range(steps):
            share = (i + 1) / steps
            away = dulu - [[last[0] + (here[0] - last[0]) * share, last[1] + (here[1] - last[1]) * share]]
            r = max(float(np.hypot(*away[0])), 1e-6)
            if r < FLEE:
                dulu = self._slide(dulu, *(away / r * SPEED * seconds / steps).T)
        return tuple(map(float, dulu[0]))

    def push(self, here, headings, dulu):
        """
        Args:
            here: (x, z) or (n, 2)
            headings: (n,) degrees she runs in for one step
            dulu: (x, z)

        Returns:
            np.ndarray: (n,) seconds until the Dulu is in, on average over the directions it may flee in
        """
        n = len(headings)
        players = np.tile(np.broadcast_to(np.asarray(here, float), (n, 2)), (3, 1))
        run = np.stack([np.sin(np.radians(headings)), np.cos(np.radians(headings))], 1)
        players, after, inside = self._step(players, np.tile(run, (3, 1)), np.tile(np.asarray(dulu, float), (3 * n, 1)),
                                            np.repeat(self.cone, n))
        near = CLOSER * np.maximum(CLOSEST - np.hypot(*(players - dulu).T), 0.)
        return np.where(np.isfinite(inside), inside, ONE + self.left(players, after) + near).reshape(3, n).mean(0)

    def heading(self, here, dulu):
        """
        Returns:
            float: Degrees to run in next, None if no way of hers brings it in
        """
        straight = math.degrees(math.atan2(dulu[0] - here[0], dulu[1] - here[1]))
        turns = np.arange(-180., 180., 10.)
        cost = self.push(here, straight + turns, dulu) + np.abs(turns) / 400.
        best = int(np.argmin(cost))
        return float((straight + turns[best]) % 360) if cost[best] < NEVER / 2 else None

    def stand(self, here, dulu, others=(), keep=None):
        """
        Way of the player to the best side of a Dulu.

        Args:
            here: (x, z) of the player
            dulu: (x, z)
            others: (x, z) of the Dulu that better stay where they are
            keep: Place she is on the way to. A Dulu left alone strolls about, for that she does not turn back

        Returns:
            np.ndarray: (n, n) seconds times RUN_SPEED until the Dulu is in the pen, by walking from each cell to a
                side and pushing from there
        """
        ground = self.ground
        x, z = ground.x + ground.centre[0], ground.z + ground.centre[1]
        apart = np.hypot(x - dulu[0], z - dulu[1])
        ring = np.flatnonzero((np.abs(apart - STAND) < .6) & ground.free)
        start = np.full(ground.free.shape, np.inf)
        places = np.stack([x.ravel()[ring], z.ravel()[ring]], 1)
        start.ravel()[ring] = self.sure(places, dulu) * RUN_SPEED
        if keep is not None:
            start += KEEP * RUN_SPEED * (np.hypot(x - keep[0], z - keep[1]) > 4.)
        weight = 1. + 4. * (apart < FLEE) + 2. * ground.edge
        for o in others:
            weight += 1.5 * (np.hypot(x - o[0], z - o[1]) < FLEE)
        low = np.minimum(here, dulu) - ground.centre - 14. + HALF
        high = np.maximum(here, dulu) - ground.centre + 14. + HALF
        # A misread may lie outside
        i0, j0 = np.clip(low / CELL, 0, ground.n - 40).astype(int)
        i1, j1 = np.clip(high / CELL, 40, ground.n).astype(int)
        field = ground.spread(start, weight, np.s_[j0:j1, i0:i1])
        if np.isfinite(ground.at(field, [ground.nearest(here)])[0]):
            return field
        return ground.spread(start, weight)

    def sure(self, places, dulu):
        """Seconds needed from places round a Dulu, reached to a metre: a side that only works from one spot is none."""
        away = places - dulu
        aside = np.stack([away[:, 1], -away[:, 0]], 1) / np.maximum(np.hypot(*away.T), 1e-6)[:, None]
        cost = np.stack([self.left(p, np.broadcast_to(np.asarray(dulu, float), p.shape))
                         for p in (places, places + aside, places - aside)])
        return np.where(cost[0] < NEVER, (2 * cost[0] + np.minimum(cost[1:], cost[0] + 15.).sum(0)) / 4, NEVER)


class Driver:
    """
    Decides on every look which way to run, for one target after the other.

    Args:
        drive: Drive
    """
    def __init__(self, drive):
        self.drive, self.ground = drive, drive.ground
        self.pushing = False
        self.keep = self.field = self.target = None
        # (Dulu, seconds she was near without moving it), time of the last look
        self.held, self.last = None, None

    def new(self):
        """Another Dulu, or another side of the same one."""
        self.pushing = False
        self.keep = self.field = self.target = None

    def cost(self, here, dulu):
        """Rough seconds to bring one in, to choose which."""
        return (float(self.ground.at(self.drive.way, [dulu])[0]) * 2 + math.dist(here, dulu)) / RUN_SPEED

    def decide(self, here, dulu, others, now, push=True):
        """
        Args:
            push: Whether to push once she is near, or only go there

        Returns:
            tuple: (degrees to run in or None to stand, whether that pushes the Dulu, place she is on the way to)
        """
        if self.held is None or math.dist(self.held[0], dulu) > HELD_METRES:
            self.held = dulu, 0.
        elif math.dist(here, dulu) < HELD_NEAR:
            self.held = self.held[0], self.held[1] + min(now - self.last, 1.)
        self.last = now
        heading, place = self._decide(here, dulu, others, push)
        return heading, self.pushing, place

    def cornered(self, dulu):
        """Whether it does not move any more although she is near."""
        return (self.held is not None and self.held[1] > HELD_SECONDS
                and math.dist(self.held[0], dulu) <= HELD_METRES)

    def block(self, point, radius):
        """Something stands there that is not in the data. Never the way into the pen"""
        self.ground.block(point, min(radius, math.dist(point, self.ground.centre) - self.drive.radius - 1.))
        self.field = None

    def _way_out(self, here):
        """The nearest place with a way to the Dulu, None if she stands on one: Guagua's stones leave none (12039)."""
        ground = self.ground
        if np.isfinite(ground.at(self.field, [ground.nearest(here)])[0]) or not np.isfinite(self.field).any():
            return None
        x, z = ground.x + ground.centre[0], ground.z + ground.centre[1]
        gap = np.where(np.isfinite(self.field), np.hypot(x - here[0], z - here[1]), np.inf)
        j, i = np.unravel_index(int(np.argmin(gap)), gap.shape)
        return float(x[j, i]), float(z[j, i])

    def _decide(self, here, dulu, others, push):
        heading = None
        if push and math.dist(here, dulu) < NEAR + self.pushing:
            heading = self.drive.heading(here, dulu)
        self.pushing = heading is not None
        if self.pushing:
            self.keep = self.field = None
            return heading, dulu
        if (self.field is None or math.dist(self.target, dulu) > 1.2
                or not np.isfinite(self.ground.at(self.field, [self.ground.nearest(here)])[0])):
            self.field, self.target = self.drive.stand(here, dulu, others, self.keep), dulu
        way_out = self._way_out(here)
        if way_out is not None:
            return math.degrees(math.atan2(way_out[0] - here[0], way_out[1] - here[1])) % 360, way_out
        to, self.keep = self.ground.down(self.field, here)
        if math.dist(to, here) <= .3:
            return None, self.keep
        return math.degrees(math.atan2(to[0] - here[0], to[1] - here[1])) % 360, self.keep
