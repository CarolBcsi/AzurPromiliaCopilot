"""
Routes over a plane: the targets are grouped by the nearest unlocked teleport landing, each group is ordered
(nearest neighbour, then 2-opt) and cut into legs of bounded length; every leg starts at a landing point.
Positions are world metres (x, z). The stops are plain data for the walking controller (tasks/map/control):
'via' stops are points of a detour or of the roads, the others are targets.

Where the plane has roads (tasks/map/route/roads.py, the paths the game walks its characters along), a segment
goes over them when that is cheaper than walking straight; an off-road metre costs OFFROAD road metres, so the
costs prefer targets near the roads.

    from tasks.map.route.planner import plan_route
    from tasks.map.route.target import select_targets
    plan = plan_route(select_targets(100000, categories=['chest']), teleports=unlocked)
    for leg in plan.legs:
        teleport(leg.teleport)                  # tasks/map/bigmap, arrive at leg.teleport.landing
        for stop in leg.stops:
            goto(stop.position)                  # 'via': walk through; else interact with stop.target
"""
import math
import time
from dataclasses import dataclass, field
from typing import List, Optional

import numpy as np

from tasks.map.route.objects import plane_id
from tasks.map.route.roads import OFFROAD, RoadRoute, load_roads
from tasks.map.route.target import RouteTarget
from tasks.map.route.walk import load_walk

# Default bounds of a leg: metres walked from the landing, number of targets
MAX_LEG_LENGTH = 1000.
MAX_LEG_STOPS = 30
# Pairs farther apart than this get the straight distance times BLOCKED_FACTOR when their line is blocked,
# closer ones the cost of their line on the walk grid
LINE_PAIRS_M = 250.
BLOCKED_FACTOR = 1.6
# A pair that neither the mesh's directed graph (a drop it cannot climb back) nor the grid's connected parts join
# (joined()) costs this many times its line, each way on its own: the order goes down a drop, not up it
UNREACHABLE_FACTOR = 20.
# Targets closer than LINK_M are one cluster; a cluster farther than REMOTE_M from every landing goes whole to
# the landing nearest to it, so its long approach is walked once
LINK_M = 120.
REMOTE_M = 300.
# Past the leg bounds a new leg starts from a landing if that walk is at most this many metres longer than
# walking on: a fresh start at a known point, without walking out of a remote cluster and back again
RESTART_SLACK = 150.
# Estimates for the statistics: running speed, seconds at a target, seconds of a teleport
RUN_SPEED = 6.
TARGET_SECONDS = 5.
TELEPORT_SECONDS = 10.


@dataclass
class RouteStop:
    # (x, z) metres
    position: tuple
    # Category of the target, 'via' for a point of a detour
    kind: str
    object_id: int = 0
    item_id: int = 0
    ref: int = 0
    target: Optional[RouteTarget] = None

    @property
    def is_via(self):
        return self.kind == 'via'

    def __str__(self):
        return f'RouteStop({self.kind}, ({self.position[0]:.1f}, {self.position[1]:.1f}))'

    __repr__ = __str__


@dataclass
class RouteLeg:
    # Teleport keyword (tasks.map.keywords.Teleport) the leg starts with
    teleport: object
    stops: List[RouteStop] = field(default_factory=list)
    # Metres from the landing over every stop
    length: float = 0.
    # Of these, metres on the roads
    road: float = 0.

    @property
    def offroad(self):
        return self.length - self.road

    @property
    def start(self):
        return self.teleport.landing

    @property
    def targets(self):
        return [stop.target for stop in self.stops if stop.target is not None]

    def __str__(self):
        return f'RouteLeg({self.teleport.cn}, {len(self.targets)} targets, {self.length:.0f} m)'

    __repr__ = __str__


@dataclass
class RoutePlan:
    plane: int
    legs: List[RouteLeg]
    # Targets of another plane, or of a plane without a usable teleport
    unreachable: List[RouteTarget]
    # Planning time in seconds
    seconds: float = 0.
    # Straight target-to-target segments before detours: count, crossing water, crossing blocked cells
    segments: int = 0
    segments_water: int = 0
    segments_blocked: int = 0
    # Segments over the roads, the off-road metres at their ends, the metres of the segments walked without them
    segments_road: int = 0
    road_ends: List[float] = field(default_factory=list)
    direct: List[float] = field(default_factory=list)

    @property
    def targets(self):
        return [t for leg in self.legs for t in leg.targets]

    @property
    def length(self):
        return sum(leg.length for leg in self.legs)

    def stats(self):
        """
        Returns:
            dict: legs, targets, metres, metres per target, via points, segment shares, an estimate of the time
        """
        targets = len(self.targets)
        via = sum(1 for leg in self.legs for stop in leg.stops if stop.is_via)
        eta = self.length / RUN_SPEED + targets * TARGET_SECONDS + len(self.legs) * TELEPORT_SECONDS
        return {
            'plane': self.plane, 'legs': len(self.legs), 'targets': targets, 'unreachable': len(self.unreachable),
            'teleports': len({leg.teleport.id for leg in self.legs}), 'metres': round(self.length),
            'metres_per_target': round(self.length / targets, 1) if targets else 0.,
            'longest_leg': round(max((leg.length for leg in self.legs), default=0.)), 'via': via,
            'segments': self.segments,
            'water_share': round(self.segments_water / self.segments, 3) if self.segments else 0.,
            'blocked_share': round(self.segments_blocked / self.segments, 3) if self.segments else 0.,
            'road_share': round(sum(leg.road for leg in self.legs) / max(self.length, 1e-6), 3),
            'road_segments': round(self.segments_road / max(len(self.road_ends) // 2 + len(self.direct), 1), 3),
            'road_end_m': _quantiles(self.road_ends), 'direct_m': _quantiles(self.direct),
            'leg_road_share': _quantiles([leg.road / leg.length for leg in self.legs if leg.length > 0], 3),
            'eta_minutes': round(eta / 60, 1), 'planning_seconds': round(self.seconds, 2),
        }


def _quantiles(values, digits=1):
    """Median, 90th percentile and maximum"""
    if not values:
        return None
    v = np.asarray(values)
    return [round(float(np.median(v)), digits), round(float(np.percentile(v, 90)), digits),
            round(float(v.max()), digits)]


def usable_teleports(plane, teleports):
    """Teleports in `teleports` that land on `plane` (gates have no landing)"""
    plane = plane_id(plane)
    return [t for t in teleports if t.landing and not t.is_gate and t.arrival_plane_id == plane]


def _euclid(points):
    p = np.asarray(points, dtype=np.float64)
    return np.hypot(p[:, None, 0] - p[None, :, 0], p[:, None, 1] - p[None, :, 1])


def walk_costs(walk, starts, ends):
    """
    Walking cost estimates of segments: the cost of the straight line on the walk grid, at least the straight
    distance; a blocked line costs BLOCKED_FACTOR times its length (the detour is not known yet).
    """
    a = np.asarray(starts, dtype=np.float64).reshape(-1, 2)
    b = np.asarray(ends, dtype=np.float64).reshape(-1, 2)
    straight = np.hypot(b[:, 0] - a[:, 0], b[:, 1] - a[:, 1])
    if walk is None or not len(a):
        return straight
    costs = walk.line_costs(a, b)
    return np.where(np.isinf(costs), straight * BLOCKED_FACTOR, np.maximum(costs, straight))


class _Reach:
    """joined() for many pairs at once: the mesh's components and the grid's part of each point"""

    def __init__(self, walk, points):
        self.walk = walk
        self.mesh = walk.mesh if walk is not None else None
        self.sets, self.labels = [], []
        if walk is None:
            return
        component = self.mesh.strong()[0] if self.mesh is not None else None
        for p in points:
            self.sets.append(sorted({int(component[t]) for t in self.mesh.candidates(p)})
                             if self.mesh is not None else [])
            cell = walk.cell_of(*p)
            if walk.contains(*cell):
                i, j = walk.snap(cell)
                self.labels.append(int(walk.labels[j, i]))
            else:
                self.labels.append(-1)

    def factors(self, i, j):
        """UNREACHABLE_FACTOR where neither the mesh's directed graph nor the grid's parts join point i to point j"""
        out = np.ones(len(i))
        if self.walk is None:
            return out
        for n, (u, v) in enumerate(zip(i.tolist(), j.tolist())):
            lu, lv = self.labels[u], self.labels[v]
            if lu < 0 or lv < 0 or (lu and lu == lv):
                continue
            starts, goals = self.sets[u], self.sets[v]
            if starts and goals and any(self.mesh._reachable(c)[goals].any() for c in starts):
                continue
            out[n] = UNREACHABLE_FACTOR
        return out


def distance_matrix(points, walk=None, roads=None):
    """
    Walking cost estimates between points, each way on its own: on the walk grid for pairs closer than
    LINE_PAIRS_M (UNREACHABLE_FACTOR times that a way the mesh does not join), OFFROAD times that when the plane
    has roads, or over the roads where cheaper
    """
    d = _euclid(points)
    if walk is None or len(points) < 2:
        return d
    a, b = np.triu_indices(len(points), 1)
    near = d[a, b] <= LINE_PAIRS_M
    a, b = a[near], b[near]
    points = np.asarray(points, dtype=np.float64)
    costs = walk_costs(walk, points[a], points[b])
    reach = _Reach(walk, points)
    d[a, b] = costs * reach.factors(a, b)
    d[b, a] = costs * reach.factors(b, a)
    if roads is not None:
        d = np.minimum(d * OFFROAD, roads.costs(walk, points, points))
        np.fill_diagonal(d, 0.)
    return d


def cost_matrix(starts, ends, walk=None, roads=None):
    """
    Walking cost estimates from each start to each end, as distance_matrix()

    Returns:
        np.ndarray: (len(starts), len(ends))
    """
    a = np.asarray(starts, dtype=np.float64).reshape(-1, 2)
    b = np.asarray(ends, dtype=np.float64).reshape(-1, 2)
    d = np.hypot(a[:, None, 0] - b[None, :, 0], a[:, None, 1] - b[None, :, 1])
    if walk is None or not len(a) or not len(b):
        return d
    i, j = np.nonzero(d <= LINE_PAIRS_M)
    reach = _Reach(walk, np.concatenate([a, b]))
    d[i, j] = walk_costs(walk, a[i], b[j]) * reach.factors(i, j + len(a))
    if roads is not None:
        d = np.minimum(d * OFFROAD, roads.costs(walk, a, b))
    return d


def route_points(walk, roads, a, b, detours=True):
    """
    The way from a to b: over the roads when that is cheaper than walking straight (OFFROAD times the cost of
    the line on the walk grid), else the line, or the A* detour of the walk grid around lakes and cliffs.

    Returns:
        RoadRoute: Points ending at b, the metres on and off the roads
    """
    a = (float(a[0]), float(a[1]))
    b = (float(b[0]), float(b[1]))
    if roads is not None:
        road = roads.route(walk, a, b)
        if road is not None and road.cost < OFFROAD * float(walk_costs(walk, [a], [b])[0]):
            return road
    if walk is not None and detours:
        found = walk.plan(a, b)
        # No way known: no points, the leg leaves the target unresolved instead of walking the line blind
        points = found.points if found.ok else []
    else:
        points = [b]
    metres, here = 0., a
    for point in points:
        metres += math.hypot(point[0] - here[0], point[1] - here[1])
        here = point
    # A LinkPoint (navmesh.py) stays one: the walk jumps or drops there
    return RoadRoute(points=[p if isinstance(p, tuple) else tuple(p) for p in points], cost=metres, road=0.,
                     ends=(metres, 0.))


def clusters(points, link=None):
    """
    Single-linkage clusters of points closer than `link` metres.

    Returns:
        list[list[int]]: Indices of the points of each cluster
    """
    link = LINK_M if link is None else link
    n = len(points)
    parent = list(range(n))

    def root(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    if n > 1:
        a, b = np.where(np.triu(_euclid(points) <= link, 1))
        for i, j in zip(a.tolist(), b.tolist()):
            ri, rj = root(i), root(j)
            if ri != rj:
                parent[ri] = rj
    out = {}
    for k in range(n):
        out.setdefault(root(k), []).append(k)
    return list(out.values())


def order_tour(d, start=0, passes=30, deadline=None):
    """
    Open tour from `start` over every node: nearest neighbour, then 2-opt.

    Args:
        d (np.ndarray): (n, n) costs, d[i, j] from i to j (not symmetric: a drop is walked one way)
        start (int):
        passes (int): Max 2-opt passes
        deadline (float): time.time() after which 2-opt stops

    Returns:
        list[int]: Node order, starting at `start`
    """
    n = len(d)
    left = set(range(n)) - {start}
    tour = [start]
    while left:
        here = tour[-1]
        nearest = min(left, key=lambda k: d[here, k])
        tour.append(nearest)
        left.remove(nearest)
    tour = np.array(tour)
    for _ in range(passes):
        improved = False
        for i in range(1, n - 1):
            # Reversing tour[i..j] walks its steps the other way: the forward and backward sums of the steps
            forward = np.concatenate([[0.], np.cumsum(d[tour[:-1], tour[1:]])])
            backward = np.concatenate([[0.], np.cumsum(d[tour[1:], tour[:-1]])])
            a, b = tour[i - 1], tour[i]
            j = np.arange(i + 1, n)
            c = tour[j]
            # Next node after j, none after the end of an open tour
            nxt = np.append(tour[i + 2:], -1)
            inside = (backward[j] - backward[i]) - (forward[j] - forward[i])
            after = np.where(nxt >= 0, d[b, np.maximum(nxt, 0)] - d[c, np.maximum(nxt, 0)], 0.)
            delta = d[a, c] - d[a, b] + inside + after
            k = int(np.argmin(delta))
            if delta[k] < -1e-9:
                tour[i:j[k] + 1] = tour[i:j[k] + 1][::-1]
                improved = True
        if not improved or (deadline is not None and time.time() > deadline):
            break
    return [int(k) for k in tour]


def plan_route(targets, teleports, walk=None, plane=None, max_leg_length=MAX_LEG_LENGTH,
               max_leg_stops=MAX_LEG_STOPS, detours=True, time_limit=10., roads=None):
    """
    Args:
        targets (list[RouteTarget]):
        teleports: Unlocked Teleport keywords (any plane, the usable ones are picked)
        walk (WalkGrid): Walk grid of the plane, loaded if None, `False` for straight lines only
        roads (RoadNetwork): Roads of the plane, loaded if None, `False` to walk without them
        plane: MapPlane keyword or id, the plane of the first target if None
        max_leg_length (float): Metres a leg walks from its landing before a teleport is taken again
        max_leg_stops (int): Targets a leg visits before a teleport is taken again
            (both are exceeded where every landing is much farther from the next target than the player)
        detours (bool): Replace straight lines through lakes, cliffs and blocked cells by A* paths
        time_limit (float): Seconds for the 2-opt of all groups

    Returns:
        RoutePlan:
    """
    started = time.time()
    if plane is None:
        plane = targets[0].plane if targets else 0
    plane = plane_id(plane)
    if walk is None:
        walk = load_walk(plane)
    walk = walk or None
    if roads is None:
        roads = load_roads(plane) if walk is not None else None
    roads = roads or None
    teleports = usable_teleports(plane, teleports)
    here = [t for t in targets if t.plane == plane]
    unreachable = [t for t in targets if t.plane != plane]
    if not teleports:
        return RoutePlan(plane=plane, legs=[], unreachable=unreachable + here, seconds=time.time() - started)

    # Groups by the nearest landing, by the cost of the straight line on the grid
    positions = np.array([t.position for t in here], dtype=np.float64).reshape(-1, 2)
    landing_costs = cost_matrix(positions, [t.landing for t in teleports], walk, roads) \
        if here else np.zeros((0, len(teleports)))
    nearest = {id(target): (teleports[int(np.argmin(row))], float(np.min(row)))
               for target, row in zip(here, landing_costs)}
    groups = [[] for _ in teleports]
    for members in clusters(positions):
        costs = landing_costs[members]
        if costs.min() > REMOTE_M:
            # A remote cluster: one landing for all, the one closest to any of its targets
            landing = int(np.argmin(costs.min(axis=0)))
            for k in members:
                groups[landing].append(here[k])
        else:
            for k in members:
                groups[int(np.argmin(landing_costs[k]))].append(here[k])

    order = {id(t): k for k, t in enumerate(here)}
    groups = [sorted(group, key=lambda t: order[id(t)]) for group in groups]
    deadline = started + time_limit
    legs = []
    plan = RoutePlan(plane=plane, legs=legs, unreachable=unreachable)
    for teleport, group in zip(teleports, groups):
        if not group:
            continue
        points = [teleport.landing] + [t.position for t in group]
        d = distance_matrix(points, walk, roads)
        order = order_tour(d, start=0, deadline=deadline)[1:]
        ordered = [group[k - 1] for k in order]
        for leg_targets, leg_teleport in _split(ordered, teleport, nearest, walk, max_leg_length, max_leg_stops,
                                                landings=teleports, unresolved=plan.unreachable):
            legs.append(_leg(leg_teleport, leg_targets, walk, roads, detours, plan))
    plan.seconds = time.time() - started
    return plan


def _cost(walk, roads, a, b):
    return float(cost_matrix([a], [b], walk, roads)[0, 0])


def joined(walk, a, b):
    """
    Whether a walk from a to b can have a plan: the mesh's directed graph joins them, or the walk grid has them in one
    connected part (as its A* snaps the ends). True without a grid or for an end off it.
    """
    if walk is None:
        return True
    mesh = walk.mesh
    if mesh is not None and mesh.reaches(a, b):
        return True
    ca, cb = walk.cell_of(*a), walk.cell_of(*b)
    if not walk.contains(*ca) or not walk.contains(*cb):
        return True
    sa, sb = walk.snap(ca), walk.snap(cb)
    la, lb = walk.labels[sa[1], sa[0]], walk.labels[sb[1], sb[0]]
    if la and la == lb:
        return True
    return bool(la) and walk.snap(sb, part=la) is not None


def _split(ordered, teleport, nearest, walk, max_length, max_stops, landings=(), unresolved=None):
    """
    Cut an ordered group into legs. Past the bounds a new leg starts at the landing nearest to the next target,
    if walking from there is at most RESTART_SLACK longer than walking on: a remote cluster is walked through in
    one leg instead of walking out from the same landing again and again. The bounds are in metres of the walk
    grid, without the off-road factor of the roads. A target that the leg's last point does not join (joined():
    a drop away, another part) starts a new leg at the nearest of `landings` that joins it, the same choice as
    select.choose_start makes for a single target; one that no landing joins goes to `unresolved`, not walked
    blind.
    """
    leg, length, here, start = [], 0., teleport.landing, teleport
    for target in ordered:
        if not joined(walk, here, target.position):
            fit = [t for t in landings if joined(walk, t.landing, target.position)]
            if not fit:
                if unresolved is not None:
                    unresolved.append(target)
                continue
            best = min(fit, key=lambda t: _cost(walk, None, t.landing, target.position))
            if leg:
                yield leg, start
            start, leg, length, here = best, [], 0., best.landing
        step = _cost(walk, None, here, target.position)
        if leg and (length + step > max_length or len(leg) >= max_stops):
            best, _ = nearest[id(target)]
            restart = _cost(walk, None, best.landing, target.position)
            if restart <= step + RESTART_SLACK:
                yield leg, start
                start, leg, length, here, step = best, [], 0., best.landing, restart
        leg.append(target)
        length += step
        here = target.position
    if leg:
        yield leg, start


def _leg(teleport, targets, walk, roads, detours, plan):
    leg = RouteLeg(teleport=teleport)
    here = teleport.landing
    previous_target = None
    for target in targets:
        if walk is not None and previous_target is not None:
            line = walk.line(here, target.position)
            plan.segments += 1
            plan.segments_water += line.water > 0
            plan.segments_blocked += line.is_blocked
        route = route_points(walk, roads, here, target.position, detours=detours)
        points = route.points
        if not points:
            plan.unreachable.append(target)
            continue
        if route.road > 0:
            plan.segments_road += 1
            plan.road_ends.extend(route.ends)
        else:
            plan.direct.append(route.ends[0])
        for point in points[:-1]:
            leg.stops.append(RouteStop(position=point, kind='via'))
        leg.stops.append(RouteStop(position=target.position, kind=target.kind, object_id=target.object_id,
                                   item_id=target.item_id, ref=target.ref, target=target))
        for point in points:
            leg.length += math.hypot(point[0] - here[0], point[1] - here[1])
            here = point
        leg.road += route.road
        previous_target = target
    return leg
