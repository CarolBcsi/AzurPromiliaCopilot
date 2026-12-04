"""
The ground of a map for 全图逛街 (Stroll), and how much of it a route sweeps.

The ground is what the player can stand on or reach: the walkable cells of the walk grid (the game's navigation
mesh inside the playable area, tasks/map/route/walk.py), swimming water included. It is kept on a grid of
COVER_CELL metres; a cell counts as swept when its centre is within the radius of the route (the polylines walked,
集中 off) or of a scan (集中 on, a disc around where it was used).

What one account can sweep depends on its state:
- reachable: the ground of the parts of the mesh its activated landings are on (a rock top, a closed garden, an
  island no landing reaches is not walked to);
- fog: a region whose 星脉节点 is not activated is black on the minimap, the walk has no position there; its ground is
  only swept from outside, the rest waits until Explore activates the node;
- gates: walls and buff zones of the scene (WorldGate) that stand for some accounts, the poison boxes of 迹影崖谷 until
  圣树的职责 node 11: their footprint is not walked (no quest progress is read, so they count as standing), their
  ground is swept from outside.
A cell of ground farther than the radius from every walkable cell can not be swept: it is listed with why (FOG,
GATED, NO_LANDING), never dropped silently.

    ground = map_ground(100000)
    walkable = ground.walkable(landings=[t.landing for t in teleports], fogged={100002, 100005})
    swept = ground.sweep([[(x0, z0), (x1, z1), ...]], radius=100.)
    print(ground.share(swept & ground.ground))
"""
import math
from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np

from tasks.map.keywords import MapPlane, MapRegion, Teleport, WorldGate
from tasks.map.keywords.classes import closed_gates
from tasks.map.route.objects import plane_id
from tasks.map.route.walk import BLOCKED, LAND, NEAR, OBSTACLE, ROAD, WATER, load_walk

# Metres per cell of the coverage grid: twice the walk grid. A disc of 100 m is 25 cells, the grids of the big maps
# are 525 and 625 cells wide
COVER_CELL = 4.
# Why ground is not swept
FOG = 'fog'
GATED = 'gated'
NO_LANDING = 'no_landing'
MISSED = 'missed'
REASONS = (FOG, GATED, NO_LANDING, MISSED)
# Classes a stop may be on: dry ground, the roads; NEAR (next to a wall) and WATER only when nothing else is close
STOP_CLASSES = (LAND, ROAD)
STOP_CLASSES_FALLBACK = (NEAR, WATER)


@dataclass
class Gap:
    """A patch of ground that is not swept"""
    # (x, z) metres of its centre
    position: tuple
    # Square metres
    area: float
    # FOG, NO_LANDING or MISSED
    reason: str
    # MapRegion id of most of its cells, 0 if none
    region: int = 0

    def __str__(self):
        return f'Gap({self.reason}, ({self.position[0]:.0f}, {self.position[1]:.0f}), {self.area:.0f} m2)'

    __repr__ = __str__


@dataclass
class Cover:
    """Cells of the coverage grid within a window: mask[j - j0, i - i0]"""
    i0: int
    j0: int
    mask: np.ndarray

    @property
    def slices(self):
        return slice(self.j0, self.j0 + self.mask.shape[0]), slice(self.i0, self.i0 + self.mask.shape[1])

    def full(self, shape):
        out = np.zeros(shape, bool)
        out[self.slices] = self.mask
        return out

    def of(self, grid):
        """The window of a full grid"""
        return grid[self.slices]


class MapGround:
    """
    The ground of one plane on the coverage grid, with its regions and the connected parts of the walk grid.
    Coverage grid cell (i, j): i to the east, j to the south, row 0 at the north edge, as the walk grid.
    """

    def __init__(self, plane, cell=COVER_CELL):
        self.plane = plane_id(plane)
        walk = load_walk(self.plane)
        if walk is None:
            raise FileNotFoundError(f'No walk grid of plane {self.plane}')
        self.walk = walk
        # Fine cells per coverage cell
        self.factor = max(1, int(round(cell / walk.cell)))
        self.cell = walk.cell * self.factor
        self.origin = walk.origin
        f = self.factor
        height, width = -(-walk.height // f), -(-walk.width // f)
        self.shape = (height, width)
        classes = walk.classes
        # Ground of the fine grid: everything but blocked cells, the objects in the way (trees, rocks) included, on the
        # ground the permanent walls leave (inside the border, outside the rings)
        fine_ground = (classes != BLOCKED) & self.fine_playable()
        self.fine_ground = fine_ground
        # Where a character stands and walks on: the cells the walk plans over, not the objects
        self.fine_stand = fine_ground & (classes != OBSTACLE)
        # Connected parts of the standable cells, 4-connected as the walk grid moves
        _, self.fine_parts = cv2.connectedComponents(self.fine_stand.astype(np.uint8), connectivity=4)
        self.ground = self.reduce(fine_ground)
        self.region = self._regions()

    def fine_playable(self):
        """
        Returns:
            np.ndarray: bool on the walk grid, the ground the permanent walls of the plane leave (WorldGate loops, as
                in_playable): inside its border loop, outside its rings (the crystal ring at the centre of 新芽山谷).
                The ground behind the border (most of 终战之痕) is not part of the map in this client
        """
        walk = self.walk
        out = np.ones((walk.height, walk.width), bool)
        for gate in WorldGate.instances.values():
            if gate.plane_id != self.plane or not gate.loop:
                continue
            inside = self.fine_polygons([gate.loop])
            out &= inside if gate.keeps_inside else ~inside
        return out

    def __str__(self):
        return f'MapGround({self.plane}, {self.shape[1]}x{self.shape[0]}x{self.cell:g}m)'

    __repr__ = __str__

    """
    Grids
    """

    def reduce(self, fine):
        """
        Args:
            fine (np.ndarray): bool on the walk grid

        Returns:
            np.ndarray: bool on the coverage grid, a cell is set if any of its fine cells is
        """
        f = self.factor
        if f == 1:
            return fine.copy()
        height, width = self.shape
        padded = np.zeros((height * f, width * f), bool)
        padded[:fine.shape[0], :fine.shape[1]] = fine
        return padded.reshape(height, f, width, f).any(axis=(1, 3))

    def expand(self, coarse):
        """
        Args:
            coarse (np.ndarray): on the coverage grid

        Returns:
            np.ndarray: the same on the walk grid
        """
        f = self.factor
        fine = np.repeat(np.repeat(coarse, f, axis=0), f, axis=1)
        return fine[:self.walk.height, :self.walk.width]

    def cell_of(self, x, z):
        """
        Returns:
            tuple[int, int]: (i, j) on the coverage grid, may be outside
        """
        return int((x - self.origin[0]) // self.cell), int((self.origin[1] - z) // self.cell)

    def centre(self, i, j):
        return self.origin[0] + (i + 0.5) * self.cell, self.origin[1] - (j + 0.5) * self.cell

    def contains(self, i, j):
        return 0 <= i < self.shape[1] and 0 <= j < self.shape[0]

    def to_grid(self, points):
        """
        Args:
            points: (n, 2) world (x, z)

        Returns:
            np.ndarray: (n, 2) float (i, j) coverage grid coordinates, cell centres at k + 0.5
        """
        p = np.asarray(points, np.float64).reshape(-1, 2)
        return np.stack([(p[:, 0] - self.origin[0]) / self.cell, (self.origin[1] - p[:, 1]) / self.cell], axis=1)

    def to_world(self, grid):
        """
        Args:
            grid: (n, 2) float (i, j)

        Returns:
            np.ndarray: (n, 2) world (x, z)
        """
        g = np.asarray(grid, np.float64).reshape(-1, 2)
        return np.stack([self.origin[0] + g[:, 0] * self.cell, self.origin[1] - g[:, 1] * self.cell], axis=1)

    @property
    def cell_area(self):
        return self.cell * self.cell

    def area(self, mask):
        """Square metres of a mask of the coverage grid"""
        return float(np.count_nonzero(mask)) * self.cell_area

    def share(self, mask, of=None):
        """
        Returns:
            float: Part of `of` (the ground) that is in `mask`, 0 to 1
        """
        of = self.ground if of is None else of
        total = np.count_nonzero(of)
        return float(np.count_nonzero(mask & of)) / total if total else 1.

    """
    Regions and fog
    """

    def _regions(self):
        """
        Returns:
            np.ndarray: int32, MapRegion id of each cell of the coverage grid; cells between the polygons belong to
                the nearest region, 0 on a plane without regions
        """
        regions = [r for r in MapRegion.instances.values() if r.plane_id == self.plane and len(r.polygon) >= 3]
        out = np.zeros(self.shape, np.int32)
        if not regions:
            return out
        # Larger regions first, a smaller one drawn over the overlap
        for region in sorted(regions, key=lambda r: -r.size):
            grid = self.to_grid(region.polygon)
            cv2.fillPoly(out, [np.round((grid - 0.5) * 16).astype(np.int32)], int(region.id), lineType=cv2.LINE_8,
                         shift=4)
        if (out == 0).any():
            _, labels = cv2.distanceTransformWithLabels(
                (out == 0).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
            # Label -> region of the drawn cell it stands for
            filled = out != 0
            lookup = np.zeros(labels.max() + 1, np.int32)
            lookup[labels[filled]] = out[filled]
            out = lookup[labels]
        return out

    def fog(self, fogged):
        """
        Args:
            fogged (iterable[int]): MapRegion ids under fog

        Returns:
            np.ndarray: bool on the coverage grid
        """
        fogged = list(fogged)
        if not fogged:
            return np.zeros(self.shape, bool)
        return np.isin(self.region, fogged)

    """
    What one account can walk
    """

    @staticmethod
    def landing_parts(walk, parts, landings):
        """
        Args:
            walk (WalkGrid):
            parts (np.ndarray): int, connected parts of the walk grid, 0 for none
            landings: [(x, z)] where the account can teleport to on this plane

        Returns:
            set[int]: Parts the landings are on, a landing next to a part (on its node object) counts for the nearest
                part within 6 m
        """
        out = set()
        r = int(math.ceil(6. / walk.cell))
        for x, z in landings:
            i, j = walk.cell_of(x, z)
            if not walk.contains(i, j):
                continue
            j0, i0 = max(0, j - r), max(0, i - r)
            window = parts[j0:j + r + 1, i0:i + r + 1]
            ys, xs = np.nonzero(window > 0)
            if not len(xs):
                continue
            d = (xs + i0 - i) ** 2 + (ys + j0 - j) ** 2
            k = int(np.argmin(d))
            out.add(int(window[ys[k], xs[k]]))
        return out

    def fine_walkable(self, landings, fogged=(), blocked=None):
        """
        Args:
            landings: [(x, z)]
            fogged: MapRegion ids under fog
            blocked (np.ndarray): bool on the walk grid, ground not to walk on (the footprints of gates), None if none

        Returns:
            np.ndarray: bool on the walk grid: standable cells outside the fog and the blocked ground that a landing has
                a way to without crossing them (ground behind fogged ground waits for the fog too)
        """
        stand = self.fine_stand
        fog = self.fog(fogged)
        if fog.any() or (blocked is not None and blocked.any()):
            if fog.any():
                stand = stand & ~self.expand(fog)
            if blocked is not None:
                stand = stand & ~blocked
            _, parts = cv2.connectedComponents(stand.astype(np.uint8), connectivity=4)
        else:
            parts = self.fine_parts
        found = self.landing_parts(self.walk, parts, landings)
        if not found:
            return np.zeros(stand.shape, bool)
        return np.isin(parts, list(found))

    def fine_polygons(self, polygons, margin=0.):
        """
        Args:
            polygons: [((x, z), ...)]
            margin (float): Metres the polygons are widened by

        Returns:
            np.ndarray: bool on the walk grid, the cells whose centre is inside one of the polygons
        """
        walk = self.walk
        out = np.zeros((walk.height, walk.width), np.uint8)
        for polygon in polygons:
            p = np.asarray(polygon, np.float64).reshape(-1, 2)
            grid = np.stack([(p[:, 0] - walk.origin[0]) / walk.cell, (walk.origin[1] - p[:, 1]) / walk.cell], axis=1)
            # OpenCV draws pixel k centred at k, the centre of cell k is k + 0.5
            cv2.fillPoly(out, [np.round((grid - 0.5) * 16).astype(np.int32)], 1, lineType=cv2.LINE_8, shift=4)
        r = int(math.ceil(margin / walk.cell))
        if r > 0 and out.any():
            out = cv2.dilate(out, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
        return out > 0

    def walkable(self, landings, fogged=()):
        """
        Returns:
            np.ndarray: bool on the coverage grid, cells with walkable ground of the account
        """
        return self.reduce(self.fine_walkable(landings, fogged))

    def within(self, mask, radius):
        """
        Returns:
            np.ndarray: bool, cells whose centre is within `radius` metres of a set cell of `mask`. Distances are
                between cell centres, made safe by half a cell diagonal: a path anywhere in a set cell is close enough
        """
        if not mask.any():
            return np.zeros(self.shape, bool)
        dist = cv2.distanceTransform(np.where(mask, 0, 255).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
        return dist * self.cell <= radius - self.cell * math.sqrt(0.5)

    """
    Sweeps
    """

    def draw(self, polylines=(), points=()):
        """
        Returns:
            np.ndarray: bool on the coverage grid, the cells the polylines and points are in
        """
        image = np.zeros(self.shape, np.uint8)
        for line in polylines:
            if not len(line):
                continue
            # OpenCV draws pixel k centred at k, the centre of cell k is k + 0.5
            grid = np.round((self.to_grid(line) - 0.5) * 16).astype(np.int32)
            if len(grid) == 1:
                cv2.circle(image, tuple(int(v) for v in grid[0]), 0, 255, -1, lineType=cv2.LINE_8, shift=4)
            else:
                cv2.polylines(image, [grid], False, 255, 1, lineType=cv2.LINE_8, shift=4)
        if len(points):
            grid = np.floor(self.to_grid(points)).astype(np.int64)
            inside = (grid[:, 0] >= 0) & (grid[:, 0] < self.shape[1]) & (grid[:, 1] >= 0) & (grid[:, 1] < self.shape[0])
            image[grid[inside, 1], grid[inside, 0]] = 255
        return image > 0

    def sweep(self, polylines, radius):
        """
        Returns:
            np.ndarray: bool, cells within `radius` of the polylines (a disc of that radius carried along them)
        """
        return self.within(self.draw(polylines=polylines), radius)

    def discs(self, points, radius):
        """
        Returns:
            np.ndarray: bool, cells within `radius` of the points (scans used there)
        """
        return self.within(self.draw(points=points), radius)

    def window(self, polylines=(), points=(), radius=0.):
        """
        Cells within `radius` of polylines and points, computed in their bounding box only.

        Returns:
            Cover: The cells as a window of the coverage grid
        """
        coords = [np.asarray(line, np.float64).reshape(-1, 2) for line in polylines if len(line)]
        if len(points):
            coords.append(np.asarray(points, np.float64).reshape(-1, 2))
        if not coords:
            return Cover(0, 0, np.zeros((0, 0), bool))
        grid = self.to_grid(np.concatenate(coords))
        pad = int(math.ceil(radius / self.cell)) + 2
        i0 = max(0, int(np.floor(grid[:, 0].min())) - pad)
        j0 = max(0, int(np.floor(grid[:, 1].min())) - pad)
        i1 = min(self.shape[1], int(np.ceil(grid[:, 0].max())) + pad + 1)
        j1 = min(self.shape[0], int(np.ceil(grid[:, 1].max())) + pad + 1)
        if i1 <= i0 or j1 <= j0:
            return Cover(0, 0, np.zeros((0, 0), bool))
        image = np.zeros((j1 - j0, i1 - i0), np.uint8)
        shift = np.array([i0, j0], np.float64)
        for line in polylines:
            if not len(line):
                continue
            # OpenCV draws pixel k centred at k, the centre of cell k is k + 0.5
            g = np.round((self.to_grid(line) - shift - 0.5) * 16).astype(np.int32)
            if len(g) == 1:
                cv2.circle(image, tuple(int(v) for v in g[0]), 0, 255, -1, lineType=cv2.LINE_8, shift=4)
            else:
                cv2.polylines(image, [g], False, 255, 1, lineType=cv2.LINE_8, shift=4)
        if len(points):
            g = np.floor(self.to_grid(points) - shift).astype(np.int64)
            inside = (g[:, 0] >= 0) & (g[:, 0] < i1 - i0) & (g[:, 1] >= 0) & (g[:, 1] < j1 - j0)
            image[g[inside, 1], g[inside, 0]] = 255
        if not image.any():
            return Cover(i0, j0, np.zeros(image.shape, bool))
        dist = cv2.distanceTransform(np.where(image > 0, 0, 255).astype(np.uint8), cv2.DIST_L2,
                                     cv2.DIST_MASK_PRECISE)
        return Cover(i0, j0, dist * self.cell <= radius - self.cell * math.sqrt(0.5))

    def gain_map(self, todo, radius):
        """
        Returns:
            np.ndarray: float32, for each cell the number of `todo` cells a disc of `radius` centred there covers
        """
        r = int(math.floor((radius - self.cell * math.sqrt(0.5)) / self.cell))
        size = 2 * r + 1
        yy, xx = np.mgrid[:size, :size] - r
        kernel = ((xx * xx + yy * yy) <= r * r).astype(np.float32)
        return cv2.filter2D(todo.astype(np.float32), -1, kernel, borderType=cv2.BORDER_CONSTANT)

    """
    What is not swept, and why
    """

    def gaps(self, swept, walkable, fogged=(), radius=100., min_area=0., gated=None):
        """
        Args:
            swept (np.ndarray): bool, cells swept
            walkable (np.ndarray): bool, walkable cells of the account (walkable())
            fogged: MapRegion ids under fog
            radius (float):
            min_area (float): Square metres below which a patch is not listed
            gated (np.ndarray): bool on the coverage grid, the footprints of gates, None if none

        Returns:
            list[Gap]: Patches of ground not swept, largest first. FOG: in a region under fog and out of reach from
                outside; GATED: inside the footprint of a gate and out of reach from outside; NO_LANDING: farther than
                the radius from every walkable cell; MISSED: could be swept, the route did not
        """
        todo = self.ground & ~swept
        if not todo.any():
            return []
        reach = self.within(walkable, radius)
        fog = self.fog(fogged)
        gated = np.zeros(self.shape, bool) if gated is None else gated
        reason = np.zeros(self.shape, np.uint8)
        reason[todo & reach] = 3
        reason[todo & ~reach & ~fog & ~gated] = 2
        reason[todo & ~reach & gated] = 4
        reason[todo & ~reach & fog] = 1
        out = []
        for code, name in ((1, FOG), (4, GATED), (2, NO_LANDING), (3, MISSED)):
            mask = (reason == code).astype(np.uint8)
            if not mask.any():
                continue
            n, labels, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
            for k in range(1, n):
                area = float(stats[k, cv2.CC_STAT_AREA]) * self.cell_area
                if area < min_area:
                    continue
                ys, xs = np.nonzero(labels == k)
                # The cell nearest to the centroid, the centroid of a ring lies outside it
                c = centroids[k]
                m = int(np.argmin((xs - c[0]) ** 2 + (ys - c[1]) ** 2))
                position = tuple(float(v) for v in self.centre(xs[m], ys[m]))
                regions = self.region[ys, xs]
                region = int(np.bincount(regions).argmax()) if len(regions) else 0
                out.append(Gap(position=(round(position[0], 1), round(position[1], 1)), area=area, reason=name,
                               region=region))
        return sorted(out, key=lambda g: -g.area)


@lru_cache(maxsize=None)
def _map_ground(plane, cell):
    return MapGround(plane, cell=cell)


def map_ground(plane, cell=COVER_CELL):
    """
    Args:
        plane: MapPlane keyword or plane id

    Returns:
        MapGround: Cached per plane
    """
    return _map_ground(plane_id(plane), float(cell))


def star_nodes(plane):
    """
    Returns:
        dict[int, Teleport]: MapRegion id -> the 星脉节点 that opens its fog, of the regions of a plane
    """
    plane = plane_id(plane)
    return {t.region_id: t for t in Teleport.instances.values()
            if t.plane_id == plane and t.kind == 'star_node' and t.fog_mask and t.region_id}


def fogged_regions(plane, activated):
    """
    Args:
        plane: MapPlane keyword or plane id
        activated (iterable[Teleport]): Teleports the account has activated

    Returns:
        set[int]: MapRegion ids of the plane under fog: their 星脉节点 is not activated
    """
    activated = {t.id for t in activated}
    return {region for region, node in star_nodes(plane).items() if node.id not in activated}


def plane_landings(plane, teleports):
    """
    Returns:
        list[Teleport]: Teleports of `teleports` that land on the plane, gates left out
    """
    plane = MapPlane.find(plane).id
    return [t for t in teleports if t.landing and not t.is_gate and t.arrival_plane_id == plane]


# Metres around the footprint of a gate that are not walked either: the walk passes a few metres off its points
GATE_MARGIN = 4.


def nogo_gates(plane):
    """
    Returns:
        list[WorldGate]: Gates of a plane whose footprint is not walked: the walls and buff zones that may stand for the
            account. No quest progress is read, so every condition is unknown and a gate a quest step removes counts
            as standing (WorldGate.is_up); the box of the map's boundary has no footprint
    """
    return [gate for gate in closed_gates(plane, lambda condition: None) if gate.footprint]


def gate_name(gate):
    """
    Returns:
        str: What removes a gate, e.g. '歧路分途 node 4 (离开璐璐卡家)', 'nothing' if it stands for good
    """
    opens = gate.opens_at
    if not opens:
        return 'nothing'
    from tasks.story.keywords import Quest, QuestStep
    quest = Quest.instances.get(opens[0])
    if quest is None:
        return f'quest {opens[0]} node {opens[1]} (not in this client)'
    text = f'{quest.cn} node {opens[1]}' if opens[1] else quest.cn
    graph = quest.graph
    node = graph.node(opens[1]) if graph is not None and opens[1] else None
    if node is not None and node.objectives:
        step = QuestStep.instances.get(node.objectives[0].step)
        targets = step.target_keywords if step is not None else []
        if targets and targets[0].cn:
            text += f' ({targets[0].cn})'
    return text


def region_gate(region):
    """
    Returns:
        WorldGate | None: The wall that closes a region until a quest step, None if none
    """
    for gate in WorldGate.instances.values():
        if gate.kind == 'air_wall' and region in gate.regions and gate.opens_at:
            return gate
    return None


@dataclass
class Reach:
    """What one account can walk on a map"""
    # Teleports landing on the map
    landings: list
    # MapRegion ids under fog
    fogged: set
    # Gates whose footprint is not walked
    gates: list
    # bool on the walk grid: the footprints of the gates
    blocked: np.ndarray
    # bool on the walk grid and on the coverage grid: the walkable ground
    fine: np.ndarray
    walkable: np.ndarray
    # bool on the coverage grid: the footprints of the gates
    gated: np.ndarray


def account_reach(plane, teleports):
    """
    Args:
        plane: MapPlane keyword or id
        teleports (iterable[Teleport]): Teleports the account has activated

    Returns:
        Reach:
    """
    ground = map_ground(plane)
    teleports = list(teleports)
    landings = plane_landings(plane, teleports)
    fogged = fogged_regions(plane, teleports)
    gates = nogo_gates(plane)
    blocked = ground.fine_polygons([g.footprint for g in gates], margin=GATE_MARGIN)
    fine = ground.fine_walkable([t.landing for t in landings], fogged, blocked=blocked)
    return Reach(landings=landings, fogged=fogged, gates=gates, blocked=blocked, fine=fine,
                 walkable=ground.reduce(fine), gated=ground.reduce(blocked))
