"""Leave the transformation spot without walking into Guagua or the original chick."""
import heapq
import math

from alasio.logger import logger

from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.map.resource.resource import angle_diff

# Ground grid of the local search, metres
STEP = .25
# Keep this far from both characters once clear of the start
CLEARANCE = 1.
# The search stays this close to the start
REACH = 6.


def _pair(spec):
    return [spec.object_world_pos(o)[:2] for o in spec.objects_by_tag('npc', 'qb')]


def _clear(pair, start, points):
    """Never closer to a character than at the start, and CLEARANCE once away from it."""
    for a, b in zip(points, points[1:]):
        for p in (a, *_samples(a, b, STEP)):
            if any(math.dist(p, o) < min(CLEARANCE, math.dist(start, o)) - .05 for o in pair):
                return False
    return True


def _floor_ok(walk, a, b, height):
    last = _floor(walk.mesh, a)
    for p in _samples(a, b, STEP):
        y = _floor(walk.mesh, p)
        if y is None or abs(y - height) > 1.2 or (last is not None and abs(y - last) > .5):
            return False
        last = y
    return True


def _route(walk, here, dest, height):
    plan = walk.plan(here, dest[:2], radius=.5, heights=(height, None))
    return [tuple(p) for p in plan.points] if plan.points else None


def around_pair(ui, spec, here, dest, height):
    """
    PL20011 12-15 11:16: the transformation left the chick 0.83 m from Guagua, exactly on the line to the
    first seed (64.7° vs 66.1°), with the original chick 1.74 m south and a wall west. Two strides into
    Guagua moved 0.0 m and the run stopped at 0/25. Walk round the pair on the ground before the first seed.

    Returns:
        list[tuple[float, float]]: Waypoints before dest, or None to keep the direct walk
    """
    if not hasattr(ui, 'nav_walk') or not hasattr(ui, '_has_nav_context') or not ui._has_nav_context():
        return None
    pair = _pair(spec)
    if not pair or min(math.dist(here, o) for o in pair) > 2.5:
        return None
    walk = ui.nav_walk(spec.plane)
    if getattr(walk, 'mesh', None) is None:
        return None
    direct = _route(walk, here, dest, height)
    if direct is None or _clear(pair, here, [here, *direct]):
        return None

    def free(p):
        y = _floor(walk.mesh, p)
        if y is None or abs(y - height) > 1.2:
            return False
        return all(math.dist(p, o) >= min(CLEARANCE, math.dist(here, o)) - .05 for o in pair)

    start = (round(here[0] / STEP), round(here[1] / STEP))
    parent = {start: None}
    queue = [(0., start)]
    expanded = 0
    while queue and expanded < 600:
        cost, cell = heapq.heappop(queue)
        expanded += 1
        p = (cell[0] * STEP, cell[1] * STEP) if cell != start else here
        if cell != start and min(math.dist(p, o) for o in pair) >= CLEARANCE:
            route = _route(walk, p, dest, height)
            if route is not None and _clear(pair, p, [p, *route]):
                cells = []
                while cell is not None and cell != start:
                    cells.append((cell[0] * STEP, cell[1] * STEP))
                    cell = parent[cell]
                via = _pull(walk, pair, here, cells[::-1], height)
                via += [q for q in route[:-1] if math.dist(q, dest[:2]) > .3]
                logger.info(f'T05 pl={spec.id}: round the transformation pair from {here} via {via}')
                return via
        if math.dist(p, here) > REACH:
            continue
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                nxt = (cell[0] + dx, cell[1] + dz)
                if nxt in parent or (not dx and not dz):
                    continue
                q = (nxt[0] * STEP, nxt[1] * STEP)
                if not free(q) or not _floor_ok(walk, p, q, height):
                    continue
                parent[nxt] = cell
                heapq.heappush(queue, (cost + math.hypot(dx, dz), nxt))
    logger.info(f'T05 pl={spec.id}: no ground way round the transformation pair from {here}')
    return None


def _pull(walk, pair, here, cells, height):
    """Keep only the corners of the grid path that a straight stride cannot skip."""
    points, current, i = [], here, 0
    while i < len(cells):
        j = len(cells) - 1
        while j > i and not (_clear(pair, here, [current, cells[j]])
                             and _floor_ok(walk, current, cells[j], height)):
            j -= 1
        points.append(cells[j])
        current, i = cells[j], j + 1
    return points


class CourseCamera:
    """
    PL10104 12-15 11:21: nothing turns the camera during a seed course (10105: 218-225° over whole runs), but
    the cone read beside the blue 「?」 and lantern icons on the platform flipped to 74-101° for up to nine
    frames while the view stayed the same. Strides sent on those reads went north-west instead of south,
    the chick zigzagged round the platform until the columns were deferred and the run stopped at 6/19.
    Lock the camera from the first steady reads and steer with it when a read jumps away.
    """
    STEADY = 4
    SPREAD = 10.
    TOLERANCE = 20.

    def __init__(self, spec_id):
        self.spec_id = spec_id
        self.samples = []
        self.locked = None

    def observe(self, camera):
        if camera is None or self.locked is not None:
            return
        self.samples.append(camera)
        recent = self.samples[-self.STEADY:]
        if len(recent) < self.STEADY:
            return
        centre = recent[0]
        offsets = sorted(angle_diff(c, centre) for c in recent)
        if offsets[-1] - offsets[0] <= self.SPREAD:
            self.locked = (centre + offsets[len(offsets) // 2]) % 360.
            logger.info(f'T05 pl={self.spec_id}: course camera {self.locked:.1f}°')

    def resolve(self, camera):
        if self.locked is None or camera is None:
            return camera
        delta = angle_diff(camera, self.locked)
        last = getattr(self, 'last', None)
        if abs(delta) <= self.TOLERANCE:
            self.locked = (self.locked + .25 * delta) % 360.
            self.last = camera
            return camera
        if last is not None and abs(angle_diff(camera, last)) <= self.TOLERANCE:
            # Live 06:53:30-35 20011: the camera really swung 56 -> 46 -> 32 -> 22 as the chick
            # turned; each read stayed within 15 of the one before. A gradual turn moves the
            # lock, a jump away from the last accepted read (10104: 218 -> 74) does not.
            self.locked = self.last = camera
            return camera
        logger.info(f'T05 pl={self.spec_id}: camera read {camera:.0f}°, steering with the course camera '
                    f'{self.locked:.0f}°')
        return self.locked
