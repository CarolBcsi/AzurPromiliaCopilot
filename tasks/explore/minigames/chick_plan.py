"""
T05 变身菜鸡: the way through the seeds.

The chick runs, falls off every edge unhurt, and the flight button spreads her leaves: she rises to a fixed height over
the place she stood on and stays there, slowly to be steered. The second tap folds them, she drops. So half of the seeds
stand on roofs or in the air, three above each other where the game wants her to take off.
"""
import math
from dataclasses import dataclass
from dataclasses import field as members
from functools import lru_cache

import numpy as np

from tasks.explore.minigames.chick_field import BODY, CELL, STEP, field

# Metres a second on the ground and with her leaves spread: 142 and 86 strides of 12-13..12-21
RUN = 5.7
GLIDE = 2.5
# Metres the flight button lifts her, and seconds until she is there
LIFT = 7.
LIFT_TIME = 2.6
# Seconds from the tap until her leaves fold by themselves: 35 to 39 in two flights without a second tap
FLIGHT = 33.
# Metres a second she drops, and seconds until she runs again
DROP = 8.
LAND = .4
# Seconds to stop at a place
STOP = .3
# The middle of her body over her feet. A seed is taken from this far
MIDDLE = .6
REACH = 1.2
MOVES = [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)]


@dataclass(frozen=True)
class Step:
    """`how`: run, lift, glide, fold. `points`: (x, z, feet) of the corners. `height`: of her feet at its end"""
    how: str
    points: tuple
    height: float


@dataclass
class Way:
    """What the search keeps of a way so far"""
    time: float
    node: tuple
    left: int
    steps: list = members(default_factory=list)
    # When she took off, in the air
    up: float = 0.


class Ways:
    """
    The least ways over the floors and through the air of a course.

    A node of the ground is a cell and one of its floors, a node of the air a cell at one height.

    Args:
        things: (x, z, height) of who stands on the course and is not in its data
    """

    def __init__(self, field, things=()):
        self.field = field
        f = field
        self.size = f.rows * f.columns
        layers = self.layers = f.layers
        used = np.flatnonzero(~f.none.ravel())
        # Of each node its cell, and the nodes of a cell by layer
        self.cells = (used // layers).astype(np.int32)
        self.floors = f.floors.ravel()[used]
        nodes = np.full(self.size * layers, -1)
        nodes[used] = np.arange(len(used))
        nodes = self.nodes = nodes.reshape(f.rows, f.columns, layers)
        # Where all of her has room at the height of a floor
        fits = np.stack([self._fits(f.floors[:, :, k]) for k in range(layers)], 2) & ~f.none
        self.next = []
        for dj, di in MOVES:
            to = np.full(nodes.shape, -1)
            for k in range(layers):
                # The neighbour's floor she comes to from this one
                floors = np.roll(f.floors, (-dj, -di), (0, 1))
                none = np.roll(f.none, (-dj, -di), (0, 1))
                roof = np.roll(f.ceilings, (-dj, -di), (0, 1))
                free = np.roll(fits, (-dj, -di), (0, 1))
                there = np.roll(nodes, (-dj, -di), (0, 1))
                y = f.floors[:, :, k:k + 1]
                can = ~none & (floors <= y + STEP)
                layer = np.where(can.any(2), layers - 1 - can[:, :, ::-1].argmax(2), -1)
                at = np.maximum(layer, 0)[..., None]

                def take(values, at=at):
                    return np.take_along_axis(values, at, 2)[..., 0]

                # Down an edge her middle has to have room, on the same floor all of her
                falls = take(floors) < y[..., 0] - STEP
                ok = (layer >= 0) & ~f.none[:, :, k] & (take(roof) >= y[..., 0] + BODY) & (falls | take(free))
                to[:, :, k] = np.where(ok, take(there), -1)
            if dj:
                to[-1 if dj > 0 else 0] = -1
            if di:
                to[:, -1 if di > 0 else 0] = -1
            self.next.append(to.ravel()[used])
        self.costs = [CELL * math.hypot(*m) for m in MOVES]
        self.blocked = np.zeros(self.size, bool)
        for x, z, height in things:
            self.block((x, z), height, radius=.7)
        self.data = [t.copy() for t in self.next], self.blocked.copy()
        self._forget()

    def _forget(self):
        self._grounds, self._skies, self._tables = {}, {}, {}

    def block(self, point, height, radius=.4):
        """Something stands there that is not in the data."""
        f = self.field
        rows, columns = np.indices((f.rows, f.columns))
        x, z = f.place((rows, columns))
        cells = np.hypot(x - point[0], z - point[1]) <= radius
        nodes = np.flatnonzero(cells.ravel()[self.cells] & (np.abs(self.floors - height) < 1.5))
        for table in self.next:
            table[np.isin(table, nodes)] = -1
        self.blocked |= cells.ravel()
        self._forget()

    def unblock(self):
        self.next, self.blocked = [t.copy() for t in self.data[0]], self.data[1].copy()
        self._forget()

    def _fits(self, heights):
        """bool (rows, columns): all of her has room where her feet are at these heights"""
        f = self.field
        out = np.ones(heights.shape, bool)
        for dj, di in f.body:
            floors, roof, none = (np.roll(v, (dj, di), (0, 1)) for v in (f.floors, f.ceilings, f.none))
            can = ~none & (floors <= heights[..., None] + STEP)
            layer = np.where(can.any(2), f.layers - 1 - can[:, :, ::-1].argmax(2), -1)
            top = np.take_along_axis(roof, np.maximum(layer, 0)[..., None], 2)[..., 0]
            out &= (layer >= 0) & (top >= heights + BODY)
        return out

    def _spread(self, start, tables):
        """Least metres from a node, or several, to all, and the node each is reached from."""
        dist = np.full(len(tables[0]), np.inf)
        parent = np.full(len(tables[0]), -1)
        front = np.atleast_1d(start)
        dist[front] = 0.
        while len(front):
            changed = []
            for table, cost in zip(tables, self.costs):
                to = table[front]
                ok = to >= 0
                to, via = to[ok], front[ok]
                far = dist[via] + cost
                better = far < dist[to] - 1e-6
                to, via, far = to[better], via[better], far[better]
                # The last write of a node stays: the nearest one
                order = np.argsort(-far, kind='stable')
                dist[to[order]] = far[order]
                parent[to[order]] = via[order]
                changed.append(to)
            front = np.unique(np.concatenate(changed)) if changed else front[:0]
        return dist.astype(np.float32), parent.astype(np.int32)

    def node(self, point, height):
        """The node of the floor under a place, None without one."""
        f = self.field
        j, i = f.cell(point)
        can = np.flatnonzero(~f.none[j, i] & (f.floors[j, i] <= height + STEP))
        return None if not len(can) else int(self.nodes[j, i, can[-1]])

    def height(self, node):
        return float(self.floors[node])

    def ground(self, start):
        if start not in self._grounds:
            self._grounds[start] = self._spread(start, self.next)
        return self._grounds[start]

    def table(self, height):
        """The neighbours of each cell in the air, by direction"""
        if height in self._tables:
            return self._tables[height]
        free = self.field.air(height) & ~self.blocked.reshape(self.field.rows, self.field.columns)
        nodes = np.arange(self.size).reshape(free.shape)
        tables = []
        for dj, di in MOVES:
            to = np.where(np.roll(free, (-dj, -di), (0, 1)), np.roll(nodes, (-dj, -di), (0, 1)), -1)
            if dj:
                to[-1 if dj > 0 else 0] = -1
            if di:
                to[:, -1 if di > 0 else 0] = -1
            tables.append(to.ravel())
        self._tables[height] = tables
        return tables

    def sky(self, cell, height):
        if (cell, height) not in self._skies:
            self._skies[cell, height] = self._spread(cell, self.table(height))
        return self._skies[cell, height]

    def straight(self, node, point, tables, cells):
        """
        Straight from a node to a place.

        Returns:
            int: The node she ends on, None if something is in the way
        """
        f = self.field
        at = divmod(int(cells[node]), f.columns)
        begin = f.place(at)
        steps = max(1, math.ceil(math.dist(begin, point) / CELL * 3))
        for n in range(1, steps + 1):
            cell = f.cell((begin[0] + (point[0] - begin[0]) * n / steps, begin[1] + (point[1] - begin[1]) * n / steps))
            if cell == at:
                continue
            node = int(tables[MOVES.index((cell[0] - at[0], cell[1] - at[1]))][node])
            if node < 0:
                return None
            at = cell
        return node

    def corners(self, parent, node, tables, cells):
        """
        The way from the start to a node with as few turns as there can be.

        Returns:
            list: Nodes after the start
        """
        nodes = []
        while node >= 0:
            nodes.append(node)
            node = int(parent[node])
        nodes.reverse()
        out, at = [], 0
        while at < len(nodes) - 1:
            to = at + 1
            # Twice as far while it goes straight, then back by halves
            jump = 4
            while jump:
                far = min(to + jump, len(nodes) - 1)
                place = self.field.place(divmod(int(cells[nodes[far]]), self.field.columns))
                if far > to and self.straight(nodes[at], place, tables, cells) == nodes[far]:
                    to, jump = far, jump * 2
                else:
                    jump //= 2
            out.append(nodes[to])
            at = to
        return out


# Heights she flies at are kept in steps of this many metres
LEVEL = .5
# Seconds it takes to come back to a group of seeds
BACK = 5.
# Every how many cells she may take off
COARSE = 3


class Planner:
    """
    Args:
        field (Field): The floors of the course
        seeds: (x, z, height over the challenge) of all seeds
        things: The same of who stands there
    """

    def __init__(self, field, seeds, things=(), lift=LIFT):
        self.field, self.seeds, self.lift = field, tuple(seeds), lift
        self.layers = field.layers
        self.ways = Ways(field, things)
        self.low = [self._beside(s) for s in seeds]
        self.groups = self._groups()
        f = field
        # Where she can take off, and at which level she flies then
        cells = np.zeros((f.rows, f.columns), bool)
        cells[::COARSE, ::COARSE] = True
        spots = set(np.flatnonzero(cells.ravel()).tolist())
        spots |= {self.cell(n) for n in self.low if n is not None}
        self.rises = {}
        for cell in sorted(spots):
            for node in self.ways.nodes.reshape(-1, self.layers)[cell]:
                level = None if node < 0 else self._rise(cell, self.height(node))
                if level is not None:
                    self.rises[int(node)] = level
        by = {}
        for node, level in self.rises.items():
            by.setdefault(level, []).append(node)
        self.by_level = {k: np.array(v) for k, v in by.items()}

    def _groups(self):
        """The seeds that are taken together, as bits: rows and stacks"""
        out = []
        for q, (x, z, y) in enumerate(self.seeds):
            near = [g for g in out if any(g >> p & 1 and math.dist((x, z), s[:2]) < 6 and abs(y - s[2]) < 3.5
                                          for p, s in enumerate(self.seeds))]
            out = [g for g in out if g not in near] + [sum(near) | 1 << q]
        return out

    def _worth(self, way):
        """What the ways are told by: a group left half full costs the way back."""
        return way.time + BACK * sum(way.left & g != 0 for g in self.groups)

    def _beside(self, seed):
        """The node on the ground a seed is taken from: under it, or as near as there is room."""
        best = None
        reach = math.ceil(REACH / CELL)
        j0, i0 = self.field.cell(seed)
        for j in range(max(j0 - reach, 0), min(j0 + reach + 1, self.field.rows)):
            for i in range(max(i0 - reach, 0), min(i0 + reach + 1, self.field.columns)):
                for k in range(self.layers):
                    y = self.field.floors[j, i, k]
                    if self.field.none[j, i, k] or abs(seed[2] - y - MIDDLE) > REACH:
                        continue
                    if self.field.ceilings[j, i, k] < y + BODY:
                        continue
                    node = int(self.ways.nodes[j, i, k])
                    if not any(t[node] >= 0 for t in self.ways.next):
                        continue
                    gap = math.dist((*self.field.place((j, i)), y + MIDDLE), seed)
                    if gap < REACH and (best is None or gap < best[0]):
                        best = gap, node
        return None if best is None else best[1]

    def _rise(self, cell, floor):
        """The level she flies at after a take-off, None if there is something over her."""
        j, i = divmod(cell, self.field.columns)
        for dj, di in self.field.body:
            a, b = j + dj, i + di
            if not (0 <= a < self.field.rows and 0 <= b < self.field.columns):
                return None
            f = self.field.floors[a, b]
            over = self.field.ceilings[a, b][~self.field.none[a, b] & (f <= floor + STEP)]
            if not len(over) or over[-1] < floor + self.lift + BODY:
                return None
        return round((floor + self.lift) / LEVEL)

    def taken(self, left, x, z, low, high):
        """The seeds (bits) she takes going up or down at a place."""
        top = high + MIDDLE + REACH * .7
        return sum(1 << q for q, s in enumerate(self.seeds) if left >> q & 1 and low - .4 <= s[2] <= top
                   and math.dist(s[:2], (x, z)) < REACH * .85)

    def flown(self, q, level):
        """If a seed is taken flying through its column at a level."""
        return abs(self.seeds[q][2] - level * LEVEL - MIDDLE) <= REACH - .15

    def _moves(self, way):
        """All ways that take at least one seed more."""
        kind, at, *rest = way.node
        left = [q for q in range(len(self.seeds)) if way.left >> q & 1]
        f, w = self.field, self.ways
        if kind == 'air':
            level = rest[0]
            y = level * LEVEL
            dist, parent = w.sky(at, y)
            for q in left:
                cell = int(np.ravel_multi_index(f.cell(self.seeds[q]), (f.rows, f.columns)))
                if self.flown(q, level):
                    cell = self._near(dist, cell)
                    if cell is not None:
                        yield self._go(way, dist[cell] / GLIDE, ('air', cell, level), 1 << q,
                                       ('glide', at, cell, y))
                elif self.low[q] is not None and self.height(self.low[q]) < y:
                    cell = self.cell(self.low[q])
                    if np.isfinite(dist[cell]):
                        node = w.node(f.place(divmod(cell, f.columns)), y)
                        if node is not None:
                            end = self.height(node)
                            took = self.taken(way.left, *f.place(divmod(cell, f.columns)), end, y)
                            if took:
                                seconds = dist[cell] / GLIDE + (y - end) / DROP + LAND
                                yield self._go(way, seconds, ('ground', node), took,
                                               ('glide', at, cell, y), ('fold', cell, cell, end))
            node = w.node(f.place(divmod(at, f.columns)), y)
            if node is None:
                return
            end = self.height(node)
            took = self.taken(way.left, *f.place(divmod(at, f.columns)), end, y)
            down = self._go(way, (y - end) / DROP + LAND, ('ground', node), took, ('fold', at, at, end))
            if took:
                yield down
            way, at = down, node
        dist, parent = w.ground(at)
        for q in left:
            node = self.low[q]
            if node is not None and way.left >> q & 1 and np.isfinite(dist[node]):
                yield self._go(way, dist[node] / RUN + STOP, ('ground', node), 1 << q,
                               ('run', at, node, self.height(node)))
        for level, nodes in self.by_level.items():
            far = dist[nodes]
            if not np.isfinite(far).any():
                continue
            y = level * LEVEL
            cells = self.ways.cells[nodes]
            # The stacks first: what the take-off itself takes
            for n in np.flatnonzero(np.isfinite(far) & np.isin(nodes, [v for v in self.low if v is not None])):
                node = int(nodes[n])
                x, z = f.place(divmod(self.cell(node), f.columns))
                took = self.taken(way.left, x, z, self.height(node), self.height(node) + self.lift)
                if took:
                    yield self._go(way, far[n] / RUN + STOP + LIFT_TIME, ('air', self.cell(node), level), took,
                                   ('run', at, node, self.height(node)), ('lift', node, node, y),
                                   after=far[n] / RUN + STOP)
            for q in left:
                if not way.left >> q & 1:
                    continue
                cell = int(np.ravel_multi_index(f.cell(self.seeds[q]), (f.rows, f.columns)))
                fly = self.flown(q, level)
                if not fly and (self.low[q] is None or self.height(self.low[q]) >= y or np.isfinite(dist[self.low[q]])):
                    continue
                goal = self._near_free(cell if fly else self.cell(self.low[q]), y)
                if goal is None:
                    continue
                back, _ = w.sky(goal, y)
                total = far / RUN + back[cells] / GLIDE
                n = int(np.argmin(total))
                if not np.isfinite(total[n]):
                    continue
                node = int(nodes[n])
                x, z = f.place(divmod(self.cell(node), f.columns))
                took = self.taken(way.left, x, z, self.height(node), self.height(node) + self.lift)
                steps = [('run', at, node, self.height(node)), ('lift', node, node, y),
                         ('glide', self.cell(node), goal, y)]
                if fly:
                    yield self._go(way, total[n] + STOP + LIFT_TIME, ('air', goal, level), took | 1 << q, *steps,
                                   after=far[n] / RUN + STOP)
                    continue
                end = w.node(f.place(divmod(goal, f.columns)), y)
                if end is None:
                    continue
                low = self.height(end)
                took |= self.taken(way.left, *f.place(divmod(goal, f.columns)), low, y)
                if took:
                    yield self._go(way, total[n] + STOP + LIFT_TIME + (y - low) / DROP + LAND, ('ground', end), took,
                                   *steps, ('fold', goal, goal, low), after=far[n] / RUN + STOP)

    def first(self, point):
        """
        Returns:
            Way: From a place at the challenge through all seeds
        """
        node = self.ways.node(point, 1.)
        return None if node is None else self.search(('ground', node), beam=10)

    def height(self, node):
        return self.ways.height(node)

    def cell(self, node):
        return int(self.ways.cells[node])

    def reached(self, point):
        """
        Returns:
            np.ndarray: bool per node, all floors she can come to from a place on the ground
        """
        ways, f = self.ways, self.field
        start = np.array([ways.node(point, 1.)])
        seen, flown = np.zeros(len(ways.cells), bool), {}
        while len(start):
            seen |= np.isfinite(ways._spread(start, ways.next)[0])
            new = np.zeros(seen.shape, bool)
            for level, nodes in self.by_level.items():
                y = level * LEVEL
                sky = flown.setdefault(level, np.zeros(ways.size, bool))
                cells = np.unique(ways.cells[nodes[seen[nodes]]])
                cells = cells[~sky[cells]]
                if len(cells):
                    sky |= np.isfinite(ways._spread(cells, ways.table(y))[0])
                under = f.under(y).ravel()
                over = np.flatnonzero(sky & (under >= 0))
                new[ways.nodes.reshape(-1, self.layers)[over, under[over]]] = True
            start = np.flatnonzero(new & ~seen)
        return seen

    def _near(self, dist, cell, reach=REACH * .7):
        """The reached cell nearest to one that has no room itself."""
        if np.isfinite(dist[cell]):
            return cell
        f = self.field
        j, i = divmod(cell, f.columns)
        r = int(reach / CELL)
        best = None
        for a in range(max(j - r, 0), min(j + r + 1, f.rows)):
            for b in range(max(i - r, 0), min(i + r + 1, f.columns)):
                gap = math.hypot(a - j, b - i)
                if gap * CELL <= reach and np.isfinite(dist[a * f.columns + b]) and (best is None or gap < best[0]):
                    best = gap, a * f.columns + b
        return None if best is None else best[1]

    def _near_free(self, cell, y):
        return self._near(np.where(self.field.air(y).ravel(), 0., np.inf), cell)

    def steps(self, way):
        """
        Returns:
            list[tuple[Step, int]]: What to do for a way that was found, and the seeds (bits) that should count by it
        """
        out = []
        place = lambda cell: self.field.place(divmod(cell, self.field.columns))  # noqa: E731
        for how, at, to, height, took in way.steps:
            points = ()
            if how == 'run' and at == to and not out:
                # She is there, but not exactly
                points = (*place(self.cell(at)), height),
            elif how == 'run' and at != to:
                nodes = self.ways.corners(self.ways.ground(at)[1], to, self.ways.next, self.ways.cells)
                points = tuple((*place(self.cell(n)), self.height(n)) for n in nodes)
            elif how == 'glide' and at != to:
                cells = self.ways.corners(self.ways.sky(at, height)[1], to, self.ways.table(height),
                                          range(self.ways.size))
                points = tuple((*place(c), height) for c in cells)
            if not points and how in ('run', 'glide'):
                if out:
                    out[-1] = out[-1][0], out[-1][1] | took
                continue
            if out and points and out[-1][0].how == how:
                # No stop at the seeds on the way
                before, seeds = out.pop()
                points, took = before.points + points, seeds | took
            out.append((Step(how, points, height), took))
        return out

    @staticmethod
    def _go(way, seconds, node, took, *steps, after=None):
        """`after`: seconds until she takes off, None on the ground or for a flight that goes on"""
        steps = [(*step, took if step is steps[-1] else 0) for step in steps]
        up = way.up if after is None else way.time + float(after)
        return Way(way.time + float(seconds), node, way.left & ~took, [*way.steps, *steps], up)

    def search(self, node, left=None, beam=60, limit=150., aloft=0.):
        """
        Args:
            node: ('ground', node) or ('air', cell, level)
            left (int): Bits of the seeds that are still there, None for all
            aloft (float): Seconds she is in the air already

        Returns:
            Way: The one with the most seeds before `limit` seconds, the fastest of them
        """
        every = (1 << len(self.seeds)) - 1
        start = Way(0., node, every if left is None else left, up=-aloft)
        layers = {start.left.bit_count(): {(start.node, start.left): start}}
        best = start
        for count in range(start.left.bit_count(), 0, -1):
            ways = sorted(layers.pop(count, {}).values(), key=self._worth)[:beam]
            for way in ways:
                for new in self._moves(way):
                    if new.time > limit or new.time - new.up > FLIGHT and (
                            new.node[0] == 'air' or new.steps[-1][0] == 'fold'):
                        continue
                    n = new.left.bit_count()
                    kept = layers.setdefault(n, {})
                    old = kept.get((new.node, new.left))
                    if old is None or new.time < old.time:
                        kept[new.node, new.left] = new
                    if (n, new.time) < (best.left.bit_count(), best.time):
                        best = new
        return best


@lru_cache(maxsize=1)
def planner(spec):
    """
    Returns:
        Planner | None: None for a course without data
    """
    course = field(spec)
    if course is None:
        return None
    seeds, people = ([(x, z, y - spec.pos[2]) for x, z, y in map(spec.object_world_pos, spec.objects_by_tag(*tags))]
                     for tags in (('zz',), ('npc', 'qb')))
    return Planner(course, seeds, people)
