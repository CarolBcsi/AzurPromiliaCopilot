"""
Extract what of the view the scene fills, from the ways beside a drop, into `assets/combat/route/<scene>_sky.npz` for
tasks/combat/skyline.py. Run dev_tools/combat_route_extract.py first: the ways and the drops come from its file.

The scene are its colliders, leaves have none. The view is known for squares of 2 m round a way up to its last drop: she
has to know where she is before the first.

A file has
- `corner` (x, z, size): of the first square and the metres of one, then row = z, column = x
- `ground` (rows, columns): float32, the height of the ground nearest to each, nan where the view is not known
- `eyes` (2,): metres of the two eyes above it
- `scene` (4, rows, columns, 2, 180): the bytes of a uint32 for every 2 degrees of the horizon, the first is 0 to 2: a
  bit for each 2 degrees up from -20 that the scene fills

Run (the arguments of combat_route_extract, about 15 minutes):
    python -m dev_tools.combat_skyline_extract --data /path/AzurPromiliaData --tables <tables> \
        --index <index.sqlite3> --res <.res> [--apk base.apk] --scene 620 [--check]
"""
import argparse
import sys

import cv2
import numpy as np

from dev_tools import combat_route_extract as extract
from tasks.combat.skyline import CELL, CELLS, LOW

SQUARE = 2
# Metres to a drop from which on a way gets the view, how far round it, and how far the camera is behind her
DROP_NEAR = 3.
AROUND = 25.
CAMERA = 7.
# Metres of the two eyes: the camera is 1.8 m above the ground she stands on if it looks level, more if it looks down
EYES = 1., 3.
DIRECTIONS = 180
# Metres up to which the scene counts in cubes of so many metres, a cell is wider. Nearer than the first is what she
# stands on
LEVELS = (5., 0.1), (14., 0.25), (35., 0.5), (100., 1.), (400., 2.)
NEAREST = 0.8
# Squares that share the points near them
BLOCK = 6


def way_cells(dist, place):
    """
    Args:
        dist (np.ndarray): dist<k> of the route
        place (tuple[int, int]): Cell of the place before

    Returns:
        np.ndarray: bool, the cells of the way from there
    """
    reach = int(extract.JUMP / extract.CELL)
    size = 2 * reach + 1
    far = np.hypot(*np.mgrid[-reach:reach + 1, -reach:reach + 1])
    left = np.pad(np.where(dist == extract.NO_WAY, np.inf, dist / 10), reach, constant_values=np.inf)
    i, j = place
    # The place itself may be none of the ground
    best = int(np.where(np.isfinite(left[i:i + size, j:j + size]), far, np.inf).argmin())
    out = np.zeros(dist.shape, bool)
    while True:
        i, j = i + best // size - reach, j + best % size - reach
        out[i, j] = True
        # The steepest way down
        gain = (left[i + reach, j + reach] - left[i:i + size, j:j + size]) / np.maximum(far, 1)
        best = int(gain.argmax())
        if gain.flat[best] <= 0:
            return out


def far_from(cells):
    """
    Returns:
        np.ndarray: Metres from each cell to the nearest of `cells`
    """
    return cv2.distanceTransform((~cells).astype(np.uint8), cv2.DIST_L2, 5) * extract.CELL


def squares(route):
    """
    Args:
        route (dict): The arrays of extract.scene_route()

    Returns:
        tuple[np.ndarray, np.ndarray]: Corner (x, z) of the first square, the height of the ground for each, nan for
            those that are not needed
    """
    origin = route['origin'].astype(float)
    height = np.full(route['fall'].shape, np.nan)
    for k in range(1, len(route['places'])):
        dist = route[f'dist{k}']
        x, _, z = route['places'][k - 1] - origin
        way = way_cells(dist, (int(z / extract.CELL), int(x / extract.CELL)))
        near = way & (far_from(route['fall']) < DROP_NEAR)
        if near.any():
            on = (dist != extract.NO_WAY) & (far_from(way & (dist >= dist[near].min())) < AROUND)
            height[on] = route[f'height{k}'][on] / 100 + origin[1]
    i, j = np.nonzero(np.isfinite(height))
    # Whole metres, the origin is one too
    low = np.floor([i.min() * extract.CELL - CAMERA, j.min() * extract.CELL - CAMERA])
    size = np.ceil(([i.max() * extract.CELL + CAMERA, j.max() * extract.CELL + CAMERA] - low) / SQUARE).astype(int)
    ground = np.full(size, np.nan, np.float32)
    for a, b in np.ndindex(*size):
        far = np.hypot((i + 0.5) * extract.CELL - low[0] - (a + 0.5) * SQUARE,
                       (j + 0.5) * extract.CELL - low[1] - (b + 0.5) * SQUARE)
        if far.min() < CAMERA:
            ground[a, b] = np.median(height[i, j][far < far.min() + 0.7])
    return np.array([origin[0] + low[1], origin[2] + low[0]]), ground


def points(triangles, size):
    """
    Returns:
        np.ndarray: (n, 3) a point of the triangles for each cube of `size` metres they go through
    """
    a, b, c = np.moveaxis(triangles, 1, 0)
    longest = np.linalg.norm([b - a, c - a, c - b], axis=2).max(axis=0)
    parts = np.ceil(longest / (size * 0.8)).clip(1, 600).astype(int)
    out = []
    for n in np.unique(parts):
        u, v = (w[:, None] / n for w in np.nonzero(np.tri(n + 1, dtype=bool)[::-1]))
        same = np.flatnonzero(parts == n)
        for some in np.array_split(same, len(same) * len(u) // 1_000_000 + 1):
            where = a[some, None] + u * (b - a)[some, None] + v * (c - a)[some, None]
            out.append(one_each(where.reshape(-1, 3), size))
    return one_each(np.concatenate(out), size).astype(np.float32)


def one_each(where, size):
    x, y, z = np.floor(where / size).astype(np.int64).T + 100000
    return where[np.unique(x << 40 | y << 20 | z, return_index=True)[1]]


def scene_view(corner, ground, triangles):
    """
    Args:
        corner, ground: squares()
        triangles (np.ndarray): (n, 3, 3) the scene

    Returns:
        np.ndarray: (rows, columns, eyes, directions) uint32, a bit for each cell the scene fills
    """
    def beside(where, low, high, metres):
        return where[((where[:, [0, 2]] > low - metres) & (where[:, [0, 2]] < high + metres)).all(axis=1)]

    low, high = corner, corner + np.array(ground.shape[::-1]) * SQUARE
    levels = []
    for metres, size in LEVELS:
        inside = ((triangles.max(axis=1)[:, [0, 2]] > low - metres)
                  & (triangles.min(axis=1)[:, [0, 2]] < high + metres)).all(axis=1)
        levels.append(beside(points(triangles[inside], size), low, high, metres))
    out = np.zeros((*ground.shape, len(EYES), DIRECTIONS), np.uint32)
    known = np.argwhere(np.isfinite(ground))
    for block in np.unique(known // BLOCK, axis=0):
        low = corner + block[::-1] * BLOCK * SQUARE
        near = [beside(level, low, low + BLOCK * SQUARE, metres)
                for level, (metres, _) in zip(levels, LEVELS, strict=True)]
        for a, b in known[(known // BLOCK == block).all(axis=1)]:
            x, z = corner + (np.array([b, a]) + 0.5) * SQUARE
            fills = np.zeros((len(EYES), DIRECTIONS, CELLS), bool)
            least = NEAREST
            for level, (metres, _) in zip(near, LEVELS, strict=True):
                far = np.hypot(level[:, 0] - x, level[:, 2] - z)
                some = (far >= least) & (far < metres)
                least = metres
                way = np.degrees(np.arctan2(level[some, 0] - x, level[some, 2] - z)) % 360 * DIRECTIONS / 360
                for eye, up in enumerate(EYES):
                    over = np.degrees(np.arctan2(level[some, 1] - ground[a, b] - up, far[some]))
                    cell = np.floor((over - LOW) / CELL).astype(int)
                    seen = (cell >= 0) & (cell < CELLS)
                    fills[eye, way[seen].astype(int) % DIRECTIONS, cell[seen]] = True
            out[a, b] = fills @ (1 << np.arange(CELLS, dtype=np.uint64))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--data', required=True, help='AzurPromiliaData, for its reader of the client')
    parser.add_argument('--tables', required=True)
    parser.add_argument('--index', required=True)
    parser.add_argument('--res', required=True)
    parser.add_argument('--apk')
    parser.add_argument('--scene', type=int, required=True)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    sys.path.insert(0, args.data)
    art = {r['id']: r['artScene'] for r in extract.Tables(args.tables).rows('world_city')}[args.scene]
    with np.load(extract.OUT / f'{args.scene}.npz') as data:
        route = dict(data)
    corner, ground = squares(route)
    print(f'{args.scene} {art}, {np.isfinite(ground).sum()} of {ground.size} squares from {corner}')
    reach = LEVELS[-1][0]
    low, high = np.array([corner - reach, corner + np.array(ground.shape[::-1]) * SQUARE + reach])
    triangles = extract.load_colliders(args, art, np.insert(low, 1, -1000.), np.insert(high, 1, 1000.))
    scene = scene_view(corner, ground, triangles)
    data = extract.npz({
        'corner': np.array([*corner, SQUARE]), 'ground': ground, 'eyes': np.array(EYES),
        'scene': np.moveaxis(scene.astype('<u4').view(np.uint8).reshape(*scene.shape, 4), -1, 0)})
    path = extract.OUT / f'{args.scene}_sky.npz'
    changed = not path.exists() or path.read_bytes() != data
    if args.check:
        print('changed:', changed)
        return int(changed)
    path.write_bytes(data)
    print(f'write {path} {len(data)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
