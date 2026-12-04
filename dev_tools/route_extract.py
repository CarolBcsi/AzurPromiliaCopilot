"""
Walk grids of the route planner, assets/map/<plane>/walk.png + walk.json, from the game's navigation mesh of the
plane's scene (the AzurPromiliaData projection, nav_meshes.json) or, without one, from the map textures
(map_textures.json) and the placements of assets/map/<plane>/objects.json; road networks,
assets/map/<plane>/roads.json, from the paths the game walks its characters along (world_paths) and the trails of
the road ground of the navigation mesh (or of the map texture without one).

    python -m dev_tools.route_extract grid --data /path/to/AzurPromiliaData/apc
    python -m dev_tools.route_extract grid --data ... --check          # exit 1 if a grid is outdated
    python -m dev_tools.route_extract roads --data ...                 # after the grids
    python -m dev_tools.route_extract stats --data ... --tables /path/to/AzurPromiliaData/CN/tables \\
        --out /private/folder                                          # route statistics and plots

From the navigation mesh (the game's own graph of where its characters can walk: 0.5 m radius, 50 degrees, steps
of 0.45 m), a cell is NAV_CELL metres:
- the mesh is rasterised at NAV_RASTER_M as two layers where it has more (a bridge and the river under it): ground
  next to ground that neither layer joins within NAV_CLIFF_M of height is a cliff or a ledge, not ground (not at
  water)
- blocked: NAV_BLOCKED_SHARE of the cell has no ground; also outside the boundary SDFs or farther than PLAYABLE_M
  from every known point, as below
- water: the mesh's water tag; road: its road and path ground materials (tag 4)
- near: ground closer than NAV_CLEAR_M to a blocked part: walked where nothing better is, cheaper ways keep off
- cliff: a cell a cliff higher than NAV_JUMP_M crosses (two pixels of ground no layer joins), on the side of the
  higher ground, is blocked whatever its share (an edge strip is far under half a cell)
- obstacle: NAV_MARK_SHARE of the cell has a scene collider in the body over the mesh's ground (dev_tools/colliders.py:
  what the bake left out, the mesh inside a closed solid), widened by the player's radius; the mesh's paths go round
  it too
- the cells the game walks its characters through (world_paths) are neither cliff nor obstacle: stairs and ramps
  the mesh lacks
- land: the rest
The navmesh.npz of a plane has the mesh's triangles of the playable part and the player's links between its parts
(player_links: steps, jumps, drops, gaps); a link with a scene collider standing between its ends (colliders.json of
the projection, dev_tools/colliders.py) is left out.

From the map textures, a cell is CELL metres, its value a class (walk.json `classes`), the planner turns classes
into costs:
- blocked: farther than PLAYABLE_M from every known point, or outside the boundary and air-wall SDFs of the
  plane (and farther than 30 m from a known point)
- water: a colour model of the map texture trained on the plane itself. Objects stand on land; water-coloured
  areas farther than WATER_FREE_M from any known point are water. A histogram of colour and local texture over
  those labels classifies every pixel: lakes and rivers, not the teal forests the hue alone would take.
- sparse: farther than SPARSE_M from every known point (cliffs, pits, ground the game puts nothing on)
- steep: slope above STEEP of the height field interpolated from the heights of the objects
- land: the rest
Known points are the objects, teleport landings and big-map labels; their cells are always land.
"""
import argparse
import hashlib
import io
import json
import math
import os
import sys
import zipfile

import cv2
import numpy as np

from dev_tools.colliders import Colliders
from dev_tools.keyword_extract import ROOT, Data

GENERATOR_VERSION = 2
CELL = 4.
PLAYABLE_M = 120.
SPARSE_M = 40.
WATER_FREE_M = 25.
WATER_MIN_AREA = 1500.
WATER_RATIO = 10.
STEEP = 1.2
# Pixels of the texture per metre the colour model works at
TEXTURE_PX_PER_M = 1.
CLASSES = {0: 'blocked', 1: 'land', 2: 'water', 3: 'sparse', 4: 'steep'}
BLOCKED, LAND, WATER, SPARSE, STEEP_CLASS = 0, 1, 2, 3, 4
# Walk grids of the navigation mesh
NAV_VERSION = 5
NAV_CELL = 2.
NAV_RASTER_M = 0.5
NAV_CLIFF_M = 1.
NAV_BLOCKED_SHARE = 0.5
NAV_CLEAR_M = 1.25
# A cliff higher than the player jumps (route_extract.LINK_JUMP_M): the cell it crosses is blocked whatever its share
# of ground (a cliff edge is a strip of a pixel or two, far under half a cell: the grid walked up and down them); on
# the side of the higher ground where it runs between two cells, so that a ledge or a bridge over lower ground stays
NAV_JUMP_M = 1.5
# The scene colliders in the body over the mesh's ground (dev_tools/colliders.py: bushes and plants the bake left
# out, rocks placed after it, the mesh's ground inside a closed solid), widened by the player's radius: a cell this
# much of which they cover becomes OBSTACLE (the mesh's paths go round it too), less is near ground
NAV_BODY_RADIUS_M = 0.35
NAV_MARK_SHARE = 0.25
# Tags of the mesh: water, the road and path ground materials
NAV_WATER_TAG, NAV_ROAD_TAG = 1, 4
NAV_CLASSES = {0: 'blocked', 1: 'land', 2: 'water', 5: 'obstacle', 6: 'road', 7: 'near'}
OBSTACLE_CLASS, ROAD_CLASS, NEAR_CLASS = 5, 6, 7
# Planes with objects.json get a grid
GRID_PLANES = (100000, 101000, 200000, 701001)


def _png(array):
    from PIL import Image
    buffer = io.BytesIO()
    Image.fromarray(array).save(buffer, format='PNG', optimize=True)
    return buffer.getvalue()


class Source:
    """Map textures of the projection"""

    def __init__(self, data: Data):
        self.data = data
        self.records = {r['asset_path']: r for r in data.load('map_textures') if r['status'] == 'exported'}

    def image(self, record):
        from PIL import Image
        with Image.open(os.path.join(self.data.folder, record['file'])) as image:
            return np.asarray(image.convert('RGB'))

    def texture(self, plane, scale):
        """
        Args:
            plane (MapPlane):
            scale (float): Output px per texture px

        Returns:
            np.ndarray: RGB texture of the plane at about `scale`, tiles stitched
            list[str]: sha256 of the source files
            float: The exact scale of the returned image
        """
        from PIL import Image
        if plane.tiles:
            rows, cols, cell = plane.tiles
            n = int(round(cell * scale))
            out = np.zeros((rows * n, cols * n, 3), np.uint8)
            shas = []
            for record in sorted(self.records.values(), key=lambda r: r['asset_path']):
                if record['kind'] == 'tile' and record['plane'] == plane.id:
                    with Image.open(os.path.join(self.data.folder, record['file'])) as tile:
                        tile = tile.convert('RGB').resize((n, n), Image.BOX)
                    out[record['row'] * n:(record['row'] + 1) * n, record['col'] * n:(record['col'] + 1) * n] = tile
                    shas.append(record['sha256'])
            return out, shas, n / cell
        record = self.records['Assets/ResourcesAssets/' + plane.texture]
        image = self.image(record)
        size = (int(round(image.shape[1] * scale)), int(round(image.shape[0] * scale)))
        return cv2.resize(image, size, interpolation=cv2.INTER_AREA), [record['sha256']], size[0] / image.shape[1]

    def boundaries(self, plane):
        """
        SDFs of the playable area of a plane, aligned with its texture (< 128 inside): the boundary of 100000 and
        the air wall of the plane (world_area.areaBorderLine), which is stored turned by 180 degrees against the
        map texture (98-99 % of the objects are inside once turned back, 44-90 % without).

        Returns:
            list[tuple[np.ndarray, str]]: (sdf, sha256)
        """
        out = []
        for record in self.records.values():
            if record['kind'] == 'sdf' and record['plane'] == plane.id and 'boundary' in record['asset_path']:
                out.append((self.image(record)[..., 0], record['sha256']))
        record = self.records.get('Assets/ResourcesAssets/' + plane.border) if plane.border else None
        if record is not None:
            out.append((np.ascontiguousarray(np.rot90(self.image(record)[..., 0], 2)), record['sha256']))
        return out


class Grid:
    """World-aligned cells of a plane, row 0 at the north edge"""

    def __init__(self, plane, cell=CELL):
        self.plane = plane
        self.cell = cell
        self.width = int(np.ceil(plane.scene_size[0] / cell))
        self.height = int(np.ceil(plane.scene_size[1] / cell))
        # World (x, z) of the north-west corner
        self.origin = (plane.centre[0] - plane.scene_size[0] / 2, plane.centre[1] + plane.scene_size[1] / 2)

    def cell_of(self, x, z):
        return int((x - self.origin[0]) // self.cell), int((self.origin[1] - z) // self.cell)

    def centres(self):
        i = np.arange(self.width)
        j = np.arange(self.height)
        x = self.origin[0] + (i + 0.5) * self.cell
        z = self.origin[1] - (j + 0.5) * self.cell
        return np.meshgrid(x, z)

    def sample(self, image, scale, px=1):
        """
        Sample a texture-aligned image (texture px * scale) at `px` points per cell side, world-aligned.

        Returns:
            np.ndarray: (height * px, width * px, ...) image
        """
        sub = (np.arange(px) + 0.5) / px
        i = (np.arange(self.width)[:, None] + sub[None, :]).ravel()
        j = (np.arange(self.height)[:, None] + sub[None, :]).ravel()
        x = self.origin[0] + i * self.cell
        z = self.origin[1] - j * self.cell
        xx, zz = np.meshgrid(x, z)
        plane = self.plane
        k = plane.px_per_m
        cos, sin = plane._rotation
        du, dv = (xx - plane.centre[0]) * k, (plane.centre[1] - zz) * k
        u = (plane.texture_size[0] / 2 + du * cos - dv * sin) * scale
        v = (plane.texture_size[1] / 2 + du * sin + dv * cos) * scale
        return cv2.remap(image, u.astype(np.float32), v.astype(np.float32), cv2.INTER_NEAREST,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=0)


def known_points(plane, objects):
    """(x, z, y or None) of objects, teleport landings and map labels of the plane"""
    from tasks.map.keywords import MapLabel, Teleport
    points = [(r[0], r[1], r[2]) for rows in objects['objects'].values() for r in rows]
    points += [(t.landing[0], t.landing[1], None) for t in Teleport.instances.values()
               if t.landing and t.arrival_plane_id == plane.id]
    points += [(label.position[0], label.position[1], None) for label in MapLabel.instances.values()
               if label.plane_id == plane.id]
    return points


def water_model(rgb, land, far, hue):
    """
    Colour + texture histogram classifier of water, trained on labels of the plane itself.

    Args:
        rgb: (h, w, 3) uint8 texture, world-aligned
        land: bool, pixels of known points (land labels)
        far: bool, pixels farther than WATER_FREE_M from any known point
        hue: bool, water-coloured pixels

    Returns:
        np.ndarray: bool water
    """
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    mean = cv2.blur(gray, (5, 5))
    std = np.sqrt(np.maximum(cv2.blur(gray * gray, (5, 5)) - mean * mean, 0))
    q = (rgb >> 3).astype(np.int32)
    key = ((q[..., 0] * 32 + q[..., 1]) * 32 + q[..., 2]) * 4 + np.minimum(std / 6, 3).astype(np.int32)
    labels = (hue & far).astype(np.uint8)
    n, components, stats, _ = cv2.connectedComponentsWithStats(labels, 8)
    area = stats[:, cv2.CC_STAT_AREA] / TEXTURE_PX_PER_M ** 2
    water_labels = np.isin(components, np.where(area >= WATER_MIN_AREA)[0][1:])
    size = 32 ** 3 * 4
    wet = np.bincount(key[water_labels], minlength=size).astype(np.float64)
    dry = np.bincount(key[cv2.dilate(land.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0],
                      minlength=size).astype(np.float64)
    ratio = (wet / max(wet.sum(), 1) + 1e-7) / (dry / max(dry.sum(), 1) + 1e-7)
    water = ratio[key] > WATER_RATIO
    return cv2.morphologyEx(water.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0


def build_grid(source: Source, plane, objects):
    """
    Returns:
        np.ndarray: uint8 classes, (height, width)
        dict: walk.json
    """
    grid = Grid(plane)
    points = known_points(plane, objects)
    # Texture at about TEXTURE_PX_PER_M, sampled world-aligned at the same resolution
    texture, shas, scale = source.texture(plane, min(1., TEXTURE_PX_PER_M / plane.px_per_m))
    px = int(round(CELL * TEXTURE_PX_PER_M))
    rgb = grid.sample(texture, scale, px)
    fine = Grid(plane, CELL / px)

    def mark(g, shape):
        out = np.zeros(shape, np.uint8)
        for x, z, _ in points:
            i, j = g.cell_of(x, z)
            if 0 <= i < shape[1] and 0 <= j < shape[0]:
                out[j, i] = 1
        return out

    land_px = mark(fine, rgb.shape[:2]) > 0
    dist_px = cv2.distanceTransform((~land_px).astype(np.uint8), cv2.DIST_L2, 5) * fine.cell
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    hue = (h >= 80) & (h <= 110) & (s >= 60) & (v >= 70)
    inside = rgb.any(axis=2)
    water_px = water_model(rgb, land_px, (dist_px > WATER_FREE_M) & inside, hue & inside)
    water = cv2.resize(water_px.astype(np.float32), (grid.width, grid.height), interpolation=cv2.INTER_AREA) > 0.5

    known = mark(grid, (grid.height, grid.width))
    dist = cv2.distanceTransform((known == 0).astype(np.uint8), cv2.DIST_L2, 5) * CELL
    blocked = dist > PLAYABLE_M
    boundaries = source.boundaries(plane)
    if boundaries:
        inside = np.zeros((grid.height, grid.width), bool)
        for sdf, sha in boundaries:
            inside |= grid.sample(sdf, sdf.shape[1] / plane.texture_size[0]) < 128
            shas.append(sha)
        blocked |= ~inside & (dist > 30)
    # Height field from the objects: mean per cell, filled and smoothed, slope = |gradient|
    total = np.zeros((grid.height, grid.width), np.float32)
    count = np.zeros_like(total)
    for x, z, y in points:
        i, j = grid.cell_of(x, z)
        if y is not None and 0 <= i < grid.width and 0 <= j < grid.height:
            total[j, i] += y
            count[j, i] += 1
    heights = np.where(count > 0, total / np.maximum(count, 1), 0).astype(np.float32)
    heights = cv2.inpaint(heights, (count == 0).astype(np.uint8), 5, cv2.INPAINT_TELEA)
    gz, gx = np.gradient(cv2.GaussianBlur(heights, (5, 5), 1.5), CELL)
    steep = np.hypot(gx, gz) > STEEP

    classes = np.full((grid.height, grid.width), LAND, np.uint8)
    classes[dist > SPARSE_M] = SPARSE
    classes[steep] = STEEP_CLASS
    classes[water] = WATER
    classes[blocked] = BLOCKED
    classes[known > 0] = LAND
    meta = {
        'plane': plane.id, 'scene': plane.scene, 'cell': CELL, 'size': [grid.width, grid.height],
        'origin': [round(grid.origin[0], 3), round(grid.origin[1], 3)],
        'classes': {str(k): v for k, v in CLASSES.items()},
        'generator': {'version': GENERATOR_VERSION, 'playable_m': PLAYABLE_M, 'sparse_m': SPARSE_M,
                      'water_free_m': WATER_FREE_M, 'water_min_area': WATER_MIN_AREA, 'water_ratio': WATER_RATIO,
                      'steep': STEEP, 'texture_px_per_m': TEXTURE_PX_PER_M},
        'data': source.data.version.replace('\n# Data: ', '; '),
        'sources': hashlib.sha256(''.join(sorted(shas)).encode()).hexdigest(),
        'share': {CLASSES[k]: round(float((classes == k).mean()), 4) for k in CLASSES},
        'check': check_objects(classes, grid, objects, water),
    }
    return classes, meta


def nav_raster(mesh, origin, width, height, res=NAV_RASTER_M):
    """
    The navigation mesh on a world-aligned raster, as two layers where layers overlap (a bridge and the river under
    it, a ledge over the ground): the top one and the bottom one.

    Args:
        mesh: npz of the projection (vertices, triangles, tags)
        origin: World (x, z) of the north-west corner
        width, height: Pixels
        res: Metres a pixel

    Returns:
        np.ndarray: int32 triangle of the top layer per pixel, -1 without ground
        np.ndarray: int32 triangle of the bottom layer
        np.ndarray: float32 heights of the top layer, nan without ground
        np.ndarray: float32 heights of the bottom layer
    """
    vertices = mesh['vertices'].astype(np.float64)
    tris = vertices[mesh['triangles'].astype(np.int64)]
    px = np.stack([(tris[:, :, 0] - origin[0]) / res, (origin[1] - tris[:, :, 2]) / res], axis=-1)
    points = np.round(px * 16).astype(np.int32)
    inside = np.nonzero((px[:, :, 0].max(axis=1) >= 0) & (px[:, :, 0].min(axis=1) < width)
                        & (px[:, :, 1].max(axis=1) >= 0) & (px[:, :, 1].min(axis=1) < height))[0]
    top = np.full((height, width), -1, np.int32)
    bottom = np.full((height, width), -1, np.int32)
    # Painted in order, the last one stays: the highest on top, the lowest at the bottom
    for k in inside[np.argsort(tris[inside, :, 1].max(axis=1), kind='stable')]:
        cv2.fillConvexPoly(top, points[k], int(k), lineType=cv2.LINE_8, shift=4)
    for k in inside[np.argsort(-tris[inside, :, 1].min(axis=1), kind='stable')]:
        cv2.fillConvexPoly(bottom, points[k], int(k), lineType=cv2.LINE_8, shift=4)
    # Height planes y = a x + b z + c of the triangles, the mean height of an upright one
    p0, p1, p2 = tris[:, 0], tris[:, 1], tris[:, 2]
    normal = np.cross(p1 - p0, p2 - p0)
    flat = np.abs(normal[:, 1]) > 1e-6
    ny = np.where(flat, normal[:, 1], 1.)
    a = np.where(flat, -normal[:, 0] / ny, 0.)
    b = np.where(flat, -normal[:, 2] / ny, 0.)
    c = np.where(flat, p0[:, 1] - a * p0[:, 0] - b * p0[:, 2], tris[:, :, 1].mean(axis=1))
    low, high = tris[:, :, 1].min(axis=1), tris[:, :, 1].max(axis=1)

    def heights(ids):
        out = np.full(ids.shape, np.nan, np.float32)
        jj, ii = np.nonzero(ids >= 0)
        k = ids[jj, ii]
        x = origin[0] + (ii + 0.5) * res
        z = origin[1] - (jj + 0.5) * res
        out[jj, ii] = np.clip(a[k] * x + b[k] * z + c[k], low[k], high[k])
        return out

    return top, bottom, heights(top), heights(bottom)


def cliff_edges(top, bottom, water, step=NAV_CLIFF_M):
    """
    Ground pixels next to ground that no layer of either joins within `step` metres of height: a cliff or a ledge
    (the shores of water are not). Two layers more than `step` apart in a strip under 1.5 m wide are where the
    triangles of the ground above and below a cliff meet on the raster, an edge too; wider, they are a bridge or a
    ledge over the ground, both walked.

    Args:
        top, bottom: float32 heights of the two layers, nan without ground
        water: bool
    """
    overlap = ((top - bottom) > step).astype(np.uint8)
    edge = (overlap > cv2.morphologyEx(overlap, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)))
    h, w = top.shape
    for dj, di in ((0, 1), (1, 0)):
        here = (top[:h - dj, :w - di], bottom[:h - dj, :w - di])
        there = (top[dj:, di:], bottom[dj:, di:])
        gap = np.full(here[0].shape, np.inf, np.float32)
        for u in here:
            for v in there:
                gap = np.fmin(gap, np.abs(u - v))
        both = ~np.isnan(here[0]) & ~np.isnan(there[0])
        jump = both & (gap > step) & ~(water[:h - dj, :w - di] | water[dj:, di:])
        edge[:h - dj, :w - di] |= jump
        edge[dj:, di:] |= jump
    return edge


def cliff_cells(top, bottom, water, k, step=NAV_JUMP_M, side='high'):
    """
    The cells a cliff higher than `step` crosses: 4-neighbour pixels of ground that no layer of either joins within
    `step` (not at water). Not the strips where the triangles above and below a cliff overlap on the raster (two
    layers in a pixel, cliff_edges): blocking those too took 6 % of the largest part of 弗利斯城邦's grid, its
    terraces and stairs, and 450 of its objects.

    Args:
        top, bottom: float32 heights of the two layers, nan without ground
        water: bool
        k: pixels a cell side
        side: where the two pixels are in two cells, block the cell of the 'high' one, the 'low' one or 'both'

    Returns:
        np.ndarray: bool (height / k, width / k)
    """
    h, w = top.shape
    out = np.zeros((h // k, w // k), bool)
    for dj, di in ((0, 1), (1, 0)):
        here = (top[:h - dj, :w - di], bottom[:h - dj, :w - di])
        there = (top[dj:, di:], bottom[dj:, di:])
        gap = np.full(here[0].shape, np.inf, np.float32)
        for u in here:
            for v in there:
                gap = np.fmin(gap, np.abs(u - v))
        both = ~np.isnan(here[0]) & ~np.isnan(there[0])
        jj, ii = np.nonzero(both & (gap > step) & ~(water[:h - dj, :w - di] | water[dj:, di:]))
        higher = np.fmax(here[0], here[1])[jj, ii] > np.fmax(there[0], there[1])[jj, ii]
        a = (jj // k, ii // k)
        b = ((jj + dj) // k, (ii + di) // k)
        same = (a[0] == b[0]) & (a[1] == b[1])
        pick = []
        if side in ('high', 'both'):
            pick.append((np.where(higher, a[0], b[0]), np.where(higher, a[1], b[1])))
        if side in ('low', 'both'):
            pick.append((np.where(higher, b[0], a[0]), np.where(higher, b[1], a[1])))
        pick.append((a[0][same], a[1][same]))
        for cj, ci in pick:
            ok = (cj < out.shape[0]) & (ci < out.shape[1])
            out[cj[ok], ci[ok]] = True
    return out


def path_cells(records, plane, grid):
    """
    Cells along the steps of the paths the game walks its characters on (walked_paths; a step longer than ROAD_STEP_M
    is a jump between spawn positions, not walked).

    Returns:
        np.ndarray: bool (grid.height, grid.width)
    """
    out = np.zeros((grid.height, grid.width), bool)
    for record in walked_paths(records, plane.id):
        points = [(x, z) for x, _, z in record['points']]
        for a, b in zip(points, points[1:]):
            length = math.hypot(b[0] - a[0], b[1] - a[1])
            if length > ROAD_STEP_M:
                continue
            t = np.linspace(0., 1., max(2, int(math.ceil(length / (grid.cell / 4))) + 1))
            i = np.floor((a[0] + (b[0] - a[0]) * t - grid.origin[0]) / grid.cell).astype(np.int64)
            j = np.floor((grid.origin[1] - (a[1] + (b[1] - a[1]) * t)) / grid.cell).astype(np.int64)
            ok = (i >= 0) & (i < grid.width) & (j >= 0) & (j < grid.height)
            out[j[ok], i[ok]] = True
    return out


def build_nav_grid(source, plane, objects, mesh, record, colliders=None, cliff_side='high', walked=None):
    """
    Args:
        colliders (Colliders): the scene's colliders, None for the mesh alone
        cliff_side: cliff_cells()
        walked: bool cells the game walks its characters through (path_cells): no cliff, no collider there (stairs
            and ramps the mesh lacks, the IK colliders of steps)

    Returns:
        np.ndarray: uint8 classes, (height, width)
        dict: walk.json
        np.ndarray: bool, cells outside the playable area
    """
    grid = Grid(plane, NAV_CELL)
    k = int(round(NAV_CELL / NAV_RASTER_M))
    ids, under, top, bottom = nav_raster(mesh, grid.origin, grid.width * k, grid.height * k)
    tags = np.where(ids >= 0, mesh['tags'][np.maximum(ids, 0)], 255)
    water = tags == NAV_WATER_TAG
    road = (tags == NAV_ROAD_TAG) | (np.where(under >= 0, mesh['tags'][np.maximum(under, 0)], 255) == NAV_ROAD_TAG)
    edge = cliff_edges(top, bottom, water)
    hole = ((ids < 0) | edge) & ~water
    # The scene colliders in the body over the mesh's walkable ground, widened by the player's radius
    walked = np.zeros((grid.height, grid.width), bool) if walked is None else walked
    marks = np.zeros(hole.shape, bool)
    if colliders is not None:
        found, _ = colliders.marks(grid.origin, NAV_RASTER_M, np.where(water, np.nan, top),
                                   np.where(water, np.nan, bottom))
        r = int(math.ceil(NAV_BODY_RADIUS_M / NAV_RASTER_M))
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
        marks = cv2.dilate((found & ~hole).astype(np.uint8), kernel).astype(bool) & ~hole & ~water
        marks &= ~np.repeat(np.repeat(walked, k, axis=0), k, axis=1)
    clear = cv2.distanceTransform((~(hole | marks)).astype(np.uint8), cv2.DIST_L2, 5) * NAV_RASTER_M

    def pool(image, how='mean'):
        cells = image.reshape(grid.height, k, grid.width, k)
        return cells.mean(axis=(1, 3)) if how == 'mean' else cells.min(axis=(1, 3))

    f_hole, f_water, f_road = pool(hole.astype(np.float32)), pool(water.astype(np.float32)), \
        pool(road.astype(np.float32))
    f_mark = pool(marks.astype(np.float32))
    nearest = pool(clear, 'min')
    cliffs = cliff_cells(top, bottom, water, k, side=cliff_side)
    # The playable area as for the texture grids: the boundary SDFs and the known points
    points = known_points(plane, objects)
    known = np.zeros((grid.height, grid.width), np.uint8)
    for x, z, _ in points:
        i, j = grid.cell_of(x, z)
        if 0 <= i < grid.width and 0 <= j < grid.height:
            known[j, i] = 1
    dist = cv2.distanceTransform((known == 0).astype(np.uint8), cv2.DIST_L2, 5) * NAV_CELL
    outside = dist > PLAYABLE_M
    shas = [record['sha256']]
    boundaries = source.boundaries(plane)
    if boundaries:
        inside = np.zeros((grid.height, grid.width), bool)
        for sdf, sha in boundaries:
            inside |= grid.sample(sdf, sdf.shape[1] / plane.texture_size[0]) < 128
            shas.append(sha)
        outside |= ~inside & (dist > 30)
    ground = f_hole < NAV_BLOCKED_SHARE
    classes = np.full((grid.height, grid.width), BLOCKED, np.uint8)
    classes[ground] = LAND
    classes[ground & (f_road >= 0.5)] = ROAD_CLASS
    classes[ground & (nearest < NAV_CLEAR_M)] = NEAR_CLASS
    classes[ground & (f_mark >= NAV_MARK_SHARE)] = OBSTACLE_CLASS
    classes[f_water >= 0.5] = WATER
    classes[cliffs & ~walked] = BLOCKED
    classes[outside] = BLOCKED
    settings = record.get('settings') or {}
    meta = {
        'plane': plane.id, 'scene': plane.scene, 'cell': NAV_CELL, 'size': [grid.width, grid.height],
        'origin': [round(grid.origin[0], 3), round(grid.origin[1], 3)],
        'classes': {str(c): v for c, v in NAV_CLASSES.items()},
        'generator': {'version': NAV_VERSION, 'source': 'nav_mesh', 'raster_m': NAV_RASTER_M, 'cliff_m': NAV_CLIFF_M,
                      'blocked_share': NAV_BLOCKED_SHARE, 'clear_m': NAV_CLEAR_M, 'playable_m': PLAYABLE_M,
                      'jump_m': NAV_JUMP_M, 'cliff_side': cliff_side,
                      'body_radius_m': NAV_BODY_RADIUS_M if colliders is not None else None,
                      'mark_share': NAV_MARK_SHARE if colliders is not None else None},
        'cells': {'cliff': int((cliffs & ~outside & ~walked).sum()), 'collider': int((classes == OBSTACLE_CLASS).sum()),
                  'walked': int(walked.sum())},
        'nav_mesh': {'scene': record['scene'], 'art_scene': record['art_scene'], 'triangles': record['triangles'],
                     'character_radius': settings.get('characterRadius'), 'max_slope': settings.get('maxSlope'),
                     'climb': settings.get('walkableClimb')},
        'data': source.data.version.replace('\n# Data: ', '; '),
        'sources': hashlib.sha256(''.join(sorted(shas)).encode()).hexdigest(),
        'share': {name: round(float((classes == c).mean()), 4) for c, name in NAV_CLASSES.items()},
        'check': check_objects(classes, grid, objects, f_water >= 0.5),
    }
    return classes, meta, outside


# Player links between parts of the navigation mesh: the mesh is split by what the game's characters do not climb
# (0.45 m), the player steps a little higher, jumps and drops [the limits are estimates, unverified live]
LINK_STEP_M = 0.6
LINK_STEP_GAP_M = 0.8
LINK_JUMP_M = 1.5
LINK_JUMP_GAP_M = 1.5
LINK_GAP_M = 2.5
LINK_DROP_M = 6.
LINK_DROP_GAP_M = 3.
# Border edges are sampled every LINK_SAMPLE_M; between two parts, one link of a kind per LINK_SPACING_M; parts of
# fewer triangles than LINK_MIN_PART (a rock top) get none
LINK_SAMPLE_M = 1.
LINK_SPACING_M = 3.
LINK_MIN_PART = 10
# The ground between the two ends may be at most this much higher than the higher end (no wall in between); so
# may the top of a scene collider between them (a rock, a wall, a trunk: dev_tools/colliders.py, on a raster of
# LINK_COLLIDER_M), but for what is overhead (its underside more than the body over the higher end: a crown, a bridge)
LINK_CLEAR_M = 0.5
LINK_COLLIDER_M = 0.25
# Kinds: walked up a step, jumped up, dropped down (one way), jumped across a gap, bounce/jump pad
LINK_KINDS = {1: 'step', 2: 'jump', 3: 'drop', 4: 'gap', 5: 'pad'}
PAD_SPAWNER_ID = 8001410
PAD_KIND = 5


def border_samples(mesh, heights, portal_links, starts):
    """
    Points along the border edges of the mesh (an edge no other triangle joins), every LINK_SAMPLE_M.

    Returns:
        dict: arrays x, z, y, triangle, normal (n, 2) pointing out of the triangle
    """
    tri = mesh.triangles
    n_vertices = len(mesh.vertices)
    edges = np.concatenate([tri[:, [0, 1, 2]], tri[:, [1, 2, 0]], tri[:, [2, 0, 1]]])
    owner = np.tile(np.arange(len(tri)), 3)
    key = np.minimum(edges[:, 0], edges[:, 1]) * (n_vertices + 1) + np.maximum(edges[:, 0], edges[:, 1])
    unique, inverse, count = np.unique(key, return_inverse=True, return_counts=True)
    border = count[inverse] == 1
    # An edge where tiles meet is joined by a portal of its own (portal_links), not a border
    if len(portal_links):
        src = np.searchsorted(starts, np.asarray(portal_links), side='right') - 1
        for t, (p, q) in zip(src.tolist(), mesh.portals[np.asarray(portal_links)].tolist()):
            for k in (t, t + len(tri), t + 2 * len(tri)):
                a, b = mesh.vertices[edges[k, 0]], mesh.vertices[edges[k, 1]]
                d = b - a
                length = math.hypot(*d)
                if length < 1e-6:
                    continue
                off = [abs(d[0] * (r[1] - a[1]) - d[1] * (r[0] - a[0])) / length for r in (p, q)]
                if max(off) < 0.05:
                    border[k] = False
    k = np.nonzero(border)[0]
    a, b, c = mesh.vertices[edges[k, 0]], mesh.vertices[edges[k, 1]], mesh.vertices[edges[k, 2]]
    ya, yb = heights[edges[k, 0]], heights[edges[k, 1]]
    d = b - a
    length = np.hypot(d[:, 0], d[:, 1])
    normal = np.stack([d[:, 1], -d[:, 0]], 1) / np.maximum(length, 1e-9)[:, None]
    flip = ((c - a) * normal).sum(axis=1) > 0
    normal[flip] *= -1
    count = np.maximum(1, np.round(length / LINK_SAMPLE_M)).astype(np.int64)
    edge = np.repeat(np.arange(len(k)), count)
    first = np.repeat(np.cumsum(count) - count, count)
    t = (np.arange(len(edge)) - first + 0.5) / count[edge]
    xz = a[edge] + d[edge] * t[:, None]
    return {'x': xz[:, 0], 'z': xz[:, 1], 'y': ya[edge] + (yb - ya)[edge] * t, 'triangle': owner[k][edge],
            'normal': normal[edge]}


def player_links(mesh, heights, portal_links, starts, fine, top, min_part=LINK_MIN_PART, colliders=None):
    """
    Links between parts of the mesh the player gets across: a step, a jump up, a drop (one way) or a jump across a
    gap, where border edges of two parts face each other within the LINK_* limits and no higher ground or collider
    is between.

    Args:
        mesh (NavMesh): the triangles of the plane
        heights: (n,) height of each vertex
        portal_links, starts: the connections where tiles meet, the CSR starts of the connections
        fine (Grid): the raster of `top`
        top: float32 height of the top layer of the mesh, nan without ground
        min_part (int): Parts of fewer triangles get no links
        colliders (Colliders): the scene's colliders, None to look at the mesh alone

    Returns:
        dict: arrays src, dst (triangles), points (k, 6) x0, z0, y0, x1, z1, y1 and kind (LINK_KINDS); blocked, the
            links a collider stood in the way of
    """
    samples = border_samples(mesh, heights, portal_links, starts)
    part = mesh.parts[samples['triangle']]
    big = mesh.sizes[part] >= min_part
    x, z, y, normal = samples['x'][big], samples['z'][big], samples['y'][big], samples['normal'][big]
    triangle, part = samples['triangle'][big], part[big]
    reach = LINK_DROP_GAP_M
    kx, kz = np.floor(x / reach).astype(np.int64), np.floor(z / reach).astype(np.int64)
    buckets = {}
    for n, key in enumerate(zip(kx.tolist(), kz.tolist())):
        buckets.setdefault(key, []).append(n)
    found = []
    for (bx, bz), members in buckets.items():
        src = np.asarray(members)
        dst = np.asarray([m for dx in (-1, 0, 1) for dz in (-1, 0, 1) for m in buckets.get((bx + dx, bz + dz), ())])
        dxs = x[dst][None, :] - x[src][:, None]
        dzs = z[dst][None, :] - z[src][:, None]
        dist = np.hypot(dxs, dzs)
        ok = (part[dst][None, :] != part[src][:, None]) & (dist <= reach) & (dist > 1e-3)
        # Off the edge of the one, onto the edge of the other
        ok &= dxs * normal[src][:, :1] + dzs * normal[src][:, 1:] > 0.1 * dist
        ok &= -(dxs * normal[dst][None, :, 0] + dzs * normal[dst][None, :, 1]) > 0.1 * dist
        i, j = np.nonzero(ok)
        for s, t in zip(src[i].tolist(), dst[j].tolist()):
            found.append((s, t))
    out = {'src': [], 'dst': [], 'points': [], 'kind': [], 'blocked': 0}
    if not found:
        return out
    found = np.asarray(found)
    s, t = found[:, 0], found[:, 1]
    dist = np.hypot(x[t] - x[s], z[t] - z[s])
    dy = y[t] - y[s]
    kind = np.zeros(len(s), np.int64)
    level = np.abs(dy) <= LINK_STEP_M
    kind[level & (dist <= LINK_STEP_GAP_M)] = 1
    kind[level & (dist > LINK_STEP_GAP_M) & (dist <= LINK_GAP_M)] = 4
    kind[(dy > LINK_STEP_M) & (dy <= LINK_JUMP_M) & (dist <= LINK_JUMP_GAP_M)] = 2
    kind[(dy < -LINK_STEP_M) & (-dy <= LINK_DROP_M) & (dist <= LINK_DROP_GAP_M)] = 3
    keep = kind > 0
    s, t, dist, kind = s[keep], t[keep], dist[keep], kind[keep]
    cost = dist + np.asarray([0., 1., 3., 2., 3.])[kind]
    blocking = _link_colliders(colliders, fine, x, z, s, t, dist)
    order = np.argsort(cost, kind='stable')
    kept = {}
    for n in order.tolist():
        key = (int(part[s[n]]), int(part[t[n]]), int(kind[n]))
        here = (x[s[n]], z[s[n]])
        if any(math.hypot(here[0] - p[0], here[1] - p[1]) < LINK_SPACING_M for p in kept.get(key, ())):
            continue
        # No higher ground between the two ends: a wall or a rock in the way
        a, b = (x[s[n]], z[s[n]]), (x[t[n]], z[t[n]])
        samples_n = max(2, int(dist[n] / 0.25))
        clear = True
        for f in np.linspace(0.15, 0.85, samples_n):
            i, j = fine.cell_of(a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
            if 0 <= i < fine.width and 0 <= j < fine.height:
                h = top[j, i]
                if not np.isnan(h) and h > max(y[s[n]], y[t[n]]) + LINK_CLEAR_M:
                    clear = False
                    break
        if not clear:
            continue
        if blocking is not None and blocking(a, b, max(y[s[n]], y[t[n]])):
            out['blocked'] += 1
            continue
        kept.setdefault(key, []).append(here)
        # Take off a little inside the edge, land a little inside the other
        start = (a[0] - 0.3 * normal[s[n], 0], a[1] - 0.3 * normal[s[n], 1])
        end = (b[0] - 0.5 * normal[t[n], 0], b[1] - 0.5 * normal[t[n], 1])
        out['src'].append(int(triangle[s[n]]))
        out['dst'].append(int(triangle[t[n]]))
        out['points'].append([start[0], start[1], float(y[s[n]]), end[0], end[1], float(y[t[n]])])
        out['kind'].append(int(kind[n]))
    return out


def _link_colliders(colliders, fine, x, z, s, t, dist):
    """
    The colliders over the lines of the candidate links between 15 % and 85 % of the way, on a raster of
    LINK_COLLIDER_M with the corner of `fine`.

    Returns:
        callable: (a, b, higher) -> True if a collider stands in the way of the line a -> b whose higher end is at
            `higher`: its top more than LINK_CLEAR_M over it, and it is not overhead (its underside there more than
            the body over it); None without colliders
    """
    if colliders is None or not len(s):
        return None
    from dev_tools.colliders import BODY_M
    res = LINK_COLLIDER_M
    origin = fine.origin
    width, height = int(math.ceil(fine.width * fine.cell / res)), int(math.ceil(fine.height * fine.cell / res))
    mask = np.zeros((height, width), bool)

    def pixels(a, b, length):
        # Every half pixel, so that each pixel the line crosses is looked at
        f = np.linspace(0.15, 0.85, max(2, int(math.ceil(0.7 * length / (res / 2))) + 1))
        i = np.floor((a[0] + (b[0] - a[0]) * f - origin[0]) / res).astype(np.int64)
        j = np.floor((origin[1] - (a[1] + (b[1] - a[1]) * f)) / res).astype(np.int64)
        ok = (i >= 0) & (i < width) & (j >= 0) & (j < height)
        return j[ok], i[ok]

    for n in range(len(s)):
        j, i = pixels((x[s[n]], z[s[n]]), (x[t[n]], z[t[n]]), dist[n])
        mask[j, i] = True
    tops = colliders.tops(origin, res, mask)

    def blocking(a, b, higher):
        j, i = pixels(a, b, math.hypot(b[0] - a[0], b[1] - a[1]))
        for p in (j * width + i).tolist():
            for top, lowest, underside in tops.get(p, ()):
                if top > higher + LINK_CLEAR_M and not (underside and lowest > higher + BODY_M):
                    return True
        return False

    return blocking


def _npz(arrays):
    """A .npz of the arrays, the same bytes for the same arrays (no time stamps)"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, array in arrays.items():
            data = io.BytesIO()
            np.lib.format.write_array(data, np.ascontiguousarray(array), allow_pickle=False)
            info = zipfile.ZipInfo(f'{name}.npy', date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data.getvalue())
    return buffer.getvalue()


def portal_overlap(a0, a1, b0, b1, tolerance=0.01):
    """
    The common part of two edges on one line (a T-junction where tiles of the mesh meet), None if there is none.

    Returns:
        tuple: ((x, z), (x, z)) ends of the common part
    """
    a0, a1, b0, b1 = (np.asarray(p, np.float64) for p in (a0, a1, b0, b1))
    d = a1 - a0
    length = float(np.hypot(*d))
    if length < 1e-6:
        return None
    u = d / length
    for p in (b0, b1):
        if abs(u[0] * (p[1] - a0[1]) - u[1] * (p[0] - a0[0])) > tolerance:
            return None
    t = sorted([(float(np.dot(b0 - a0, u)), 0), (float(np.dot(b1 - a0, u)), 1)])
    lo, hi = max(0., t[0][0]), min(length, t[1][0])
    if hi - lo < tolerance:
        return None
    return tuple((a0 + u * lo).tolist()), tuple((a0 + u * hi).tolist())


def _tables_dir(data_folder, tables_folder=None):
    if tables_folder:
        return tables_folder
    sibling = os.path.join(os.path.dirname(os.path.abspath(data_folder)), 'CN', 'tables')
    return sibling if os.path.isdir(sibling) else None


def _scene_pads(tables_folder, scene):
    """Jump/bounce pads (`spawnerId=8001410`) with `endPos` from `worldmap_<scene>.json`."""
    if not tables_folder:
        return []
    path = os.path.join(tables_folder, f'worldmap_{scene}.json')
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    rows = data.get('rows', ()) if isinstance(data, dict) else data
    out = []
    for row in rows:
        if row.get('spawnerId') != PAD_SPAWNER_ID:
            continue
        pos = row.get('position') or ''
        ep = row.get('expandParams') or ''
        if '|' not in pos or 'endPos#' not in ep:
            continue
        px, py, pz = (float(v) for v in pos.split('|'))
        params = dict(item.split('#', 1) for item in ep.split('|') if '#' in item)
        if 'endPos' not in params:
            continue
        ex, ey, ez = (float(v) for v in params['endPos'].split(','))
        out.append(((px, py, pz), (ex, ey, ez)))
    return out


def pad_links(mesh, pads):
    """One-way jump/bounce pad links (`LINK_KINDS[5] == 'pad'`) between nearest height-matched triangles."""
    src, dst, points, kind = [], [], [], []
    for (px, py, pz), (ex, ey, ez) in pads:
        sc = mesh.candidates((px, pz), height=py)
        dc = mesh.candidates((ex, ez), height=ey)
        if not sc or not dc:
            continue
        s, d = int(sc[0]), int(dc[0])
        if s == d:
            continue
        src.append(s)
        dst.append(d)
        points.append([px, pz, py, ex, ez, ey])
        kind.append(PAD_KIND)
    return {'src': src, 'dst': dst, 'points': points, 'kind': kind}


def nav_asset(mesh, grid, outside, colliders=None, pads=()):
    """
    The navigation mesh of the playable part of a plane for the route planner (tasks/map/route/navmesh.py):
    triangles whose centre is in the playable area, their connections and the portal of each connection.

    Returns:
        bytes: navmesh.npz: vertices <f4 (n, 2) x, z; triangles <i4 (m, 3); tags u1 (m,); link_starts <i4 (m + 1,);
            links <i4 (k,); portal_links <i4 (p,) the connections that share no edge of two vertices (where tiles
            meet) and portal_points <f4 (p, 4) their portals x0, z0, x1, z1
        dict: Counts
    """
    vertices = mesh['vertices'][:, [0, 2]].astype(np.float64)
    triangles = mesh['triangles'].astype(np.int64)
    centre = vertices[triangles].mean(axis=1)
    i = np.floor((centre[:, 0] - grid.origin[0]) / grid.cell).astype(np.int64)
    j = np.floor((grid.origin[1] - centre[:, 1]) / grid.cell).astype(np.int64)
    inside = (i >= 0) & (i < grid.width) & (j >= 0) & (j < grid.height)
    keep = np.zeros(len(triangles), bool)
    keep[inside] = ~outside[j[inside], i[inside]]
    index = np.full(len(triangles), -1, np.int64)
    index[keep] = np.arange(int(keep.sum()))
    kept = triangles[keep]
    used = np.unique(kept)
    vertex_index = np.full(len(vertices), -1, np.int64)
    vertex_index[used] = np.arange(len(used))
    starts, links = mesh['link_starts'].astype(np.int64), mesh['links'].astype(np.int64)
    src = np.repeat(np.arange(len(triangles)), np.diff(starts))
    ok = keep[src] & keep[links]
    src, dst = src[ok], links[ok]
    # Sorted by triangle, as CSR
    order = np.lexsort((index[dst], index[src]))
    src, dst = src[order], dst[order]
    out_starts = np.searchsorted(index[src], np.arange(int(keep.sum()) + 1)).astype(np.int32)
    shared = (triangles[src][:, :, None] == triangles[dst][:, None, :]).any(axis=2).sum(axis=1)
    special = np.nonzero(shared != 2)[0]
    portal_links, portal_points = [], []
    for k in special.tolist():
        a, b = triangles[src[k]], triangles[dst[k]]
        found = None
        for ea in ((a[0], a[1]), (a[1], a[2]), (a[2], a[0])):
            for eb in ((b[0], b[1]), (b[1], b[2]), (b[2], b[0])):
                found = found or portal_overlap(vertices[ea[0]], vertices[ea[1]], vertices[eb[0]], vertices[eb[1]])
        if found is not None:
            portal_links.append(k)
            portal_points.append([*found[0], *found[1]])
    # A connection without a portal (touching at a corner) is not walked through
    drop = np.setdiff1d(special, np.asarray(portal_links, np.int64))
    if len(drop):
        keep_link = np.ones(len(src), bool)
        keep_link[drop] = False
        new_position = np.cumsum(keep_link) - 1
        portal_links = new_position[np.asarray(portal_links, np.int64)].tolist() if portal_links else []
        src, dst = src[keep_link], dst[keep_link]
        out_starts = np.searchsorted(index[src], np.arange(int(keep.sum()) + 1)).astype(np.int32)
    arrays = {
        'vertices': vertices[used].astype(np.float32), 'triangles': vertex_index[kept].astype(np.int32),
        'tags': mesh['tags'][keep].astype(np.uint8), 'link_starts': out_starts,
        'links': index[dst].astype(np.int32), 'portal_links': np.asarray(portal_links, np.int32),
        'portal_points': np.asarray(portal_points, np.float32).reshape(-1, 4),
    }
    # Links of the player between the parts of the mesh
    from tasks.map.route.navmesh import NavMesh
    vertex_y = mesh['vertices'][used, 1].astype(np.float64)
    navmesh = NavMesh(arrays['vertices'], arrays['triangles'], arrays['tags'], arrays['link_starts'],
                      arrays['links'], arrays['portal_links'], arrays['portal_points'], vertex_y=vertex_y)
    fine = Grid(grid.plane, NAV_RASTER_M)
    _, _, top, _ = nav_raster(mesh, fine.origin, fine.width, fine.height)
    found = player_links(navmesh, vertex_y, arrays['portal_links'],
                         arrays['link_starts'], fine, top, colliders=colliders)
    p_src = list(found['src'])
    p_dst = list(found['dst'])
    p_points = list(found['points'])
    p_kind = list(found['kind'])
    if pads:
        pad_found = pad_links(navmesh, pads)
        p_src.extend(pad_found['src'])
        p_dst.extend(pad_found['dst'])
        p_points.extend(pad_found['points'])
        p_kind.extend(pad_found['kind'])
    arrays.update(player_src=np.asarray(p_src, np.int32), player_dst=np.asarray(p_dst, np.int32),
                  player_points=np.asarray(p_points, np.float32).reshape(-1, 6),
                  player_kind=np.asarray(p_kind, np.uint8))
    # Heights of the vertices (the layers: a bridge over the ground), and the strong components of the directed
    # graph of the connections and the links (a drop joins one way): exact reachability for the planner
    arrays['vertex_y'] = vertex_y.astype(np.float32)
    linked = NavMesh(arrays['vertices'], arrays['triangles'], arrays['tags'], arrays['link_starts'], arrays['links'],
                     arrays['portal_links'], arrays['portal_points'], player_src=arrays['player_src'],
                     player_dst=arrays['player_dst'], player_points=arrays['player_points'],
                     player_kind=arrays['player_kind'])
    components, component_starts, component_links = linked.strong()
    arrays.update(components=components.astype(np.int32), component_starts=component_starts.astype(np.int32),
                  component_links=component_links.astype(np.int32))
    counts = {'triangles': int(keep.sum()), 'vertices': int(len(used)), 'links': int(len(dst)),
              'portal_links': len(portal_links), 'links_dropped': int(len(drop)),
              'player_links': {LINK_KINDS[k]: c for k in LINK_KINDS
                               if (c := int(sum(1 for v in p_kind if v == k))) or k != PAD_KIND},
              'player_links_blocked': found['blocked'], 'components': int(len(component_starts) - 1),
              'component_links': int(len(component_links))}
    return _npz(arrays), counts


def check_objects(classes, grid, objects, water):
    """Share of the objects of each category on water before the known-point override, and on blocked cells"""
    out = {}
    for category, rows in sorted(objects['objects'].items()):
        wet = blocked = n = 0
        for row in rows:
            i, j = grid.cell_of(row[0], row[1])
            if 0 <= i < grid.width and 0 <= j < grid.height:
                n += 1
                wet += bool(water[j, i])
                blocked += classes[j, i] == BLOCKED
        if n:
            out[category] = {'objects': n, 'on_water': round(wet / n, 4), 'blocked': round(blocked / n, 4)}
    return out


def generate(data_folder, planes=GRID_PLANES, tables_folder=None):
    import module  # noqa: F401
    from tasks.map.keywords import MapPlane
    data = Data(data_folder)
    source = Source(data)
    tables = _tables_dir(data_folder, tables_folder)
    meshes = {}
    if os.path.exists(os.path.join(data.folder, 'nav_meshes.json')):
        meshes = {r['scene']: r for r in data.load('nav_meshes') if r['status'] == 'exported'}
    paths = data.load('world_paths') if os.path.exists(os.path.join(data.folder, 'world_paths.json')) else None
    files = {}
    for ident in planes:
        plane = MapPlane.find(ident)
        path = os.path.join(ROOT, 'assets', 'map', str(ident), 'objects.json')
        with open(path, encoding='utf-8') as f:
            objects = json.load(f)
        record = meshes.get(plane.scene)
        if record is not None:
            mesh = np.load(os.path.join(data.folder, record['file']))
            colliders = Colliders.load(data, plane.scene)
            walked = path_cells(paths, plane, Grid(plane, NAV_CELL)) if paths is not None else None
            classes, meta, outside = build_nav_grid(source, plane, objects, mesh, record, colliders=colliders,
                                                    walked=walked)
            files[f'assets/map/{ident}/navmesh.npz'], meta['nav_mesh']['asset'] = nav_asset(
                mesh, Grid(plane, NAV_CELL), outside, colliders=colliders, pads=_scene_pads(tables, plane.scene))
            if colliders is not None:
                meta['colliders'] = {'scene': plane.scene, 'sha256': next(
                    r['sha256'] for r in data.load('colliders') if r['scene'] == plane.scene)}
        else:
            classes, meta = build_grid(source, plane, objects)
        files[f'assets/map/{ident}/walk.png'] = _png(classes)
        files[f'assets/map/{ident}/walk.json'] = json.dumps(meta, ensure_ascii=False, indent=1) + '\n'
    return files


"""
Roads
"""
ROAD_VERSION = 2
ROAD_PLANES = (100000, 101000, 200000)
# A path step longer than this is a jump between spawn positions, not a walk
ROAD_STEP_M = 40.
# Rise per horizontal metre above this is a climb or a fall
ROAD_SLOPE = 1.
# Nodes of different paths closer than this, with a clear line on the walk grid, are joined
ROAD_LINK_M = 15.
# Path points closer than this are one node
ROAD_MERGE_M = 1.5
# Parts of the network that do not meet are bridged by the shortest clear line between them up to this long,
# an off-road segment inside the network
ROAD_BRIDGE_M = 80.
# Behaviour trees of flying characters
ROAD_FLYING = ('_air',)


"""
Trails drawn on the map textures
"""
# Metres per pixel of the world-aligned image the trails are found on
TRAIL_PX_M = 0.7
# Lighter than the ground around by TRAIL_CONTRAST over TRAIL_KERNEL_M: narrower than that is a line, wider an area
TRAIL_KERNEL_M = 9.
TRAIL_CONTRAST = 22
# Trail colour in OpenCV Lab: tan, not the grass (a < 107), not the whiter outlines of tree crowns (L > 215, b < 142)
TRAIL_L = (120, 215)
TRAIL_A = (107, 128)
TRAIL_B = 142
# Skeleton spurs shorter than this are pruned
TRAIL_SPUR_M = 8.
# A part of the trail network needs TRAIL_CHAIN_M metres a chain on average (the outlines of tree crowns, cliffs
# and fences make meshes of short chains), TRAIL_JOINED_CHAIN_M if it joins the roads; and TRAIL_PART_M metres if
# it does not
TRAIL_PART_M = 80.
TRAIL_CHAIN_M = 12.
TRAIL_JOINED_CHAIN_M = 8.
# A trail point this close to a road node joins the roads
TRAIL_JOIN_M = 10.
TRAIL_SIMPLIFY_M = 2.5
# A trail this close to the game's paths is the same way, left out
TRAIL_COVERED_M = 6.


def trail_mask(rgb, px_m=TRAIL_PX_M):
    """
    Args:
        rgb: World-aligned RGB of the map texture, px_m metres a pixel

    Returns:
        np.ndarray: bool, pixels of trails
    """
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    size = int(round(TRAIL_KERNEL_M / px_m)) | 1
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
    tophat = cv2.morphologyEx(lab[..., 0], cv2.MORPH_TOPHAT, kernel)
    lightness, a, b = (lab[..., k].astype(np.int32) for k in range(3))
    mask = (tophat >= TRAIL_CONTRAST) & (lightness >= TRAIL_L[0]) & (lightness <= TRAIL_L[1]) \
        & (a >= TRAIL_A[0]) & (a <= TRAIL_A[1]) & (b >= TRAIL_B)
    mask = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    n, components, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    keep = np.zeros(n, bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] * px_m * px_m >= 20.
    return keep[components]


def road_ground(mask, px_m=TRAIL_PX_M):
    """The road ground of the navigation mesh as trail pixels: gaps closed, specks of under 20 m2 left out"""
    mask = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    n, components, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    keep = np.zeros(n, bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] * px_m * px_m >= 20.
    return keep[components]


def thinning(mask):
    """Zhang-Suen thinning of a bool mask, the skeleton"""
    img = mask.astype(np.uint8).copy()
    img[0, :] = img[-1, :] = img[:, 0] = img[:, -1] = 0
    changed = True
    while changed:
        changed = False
        for step in (0, 1):
            p = np.pad(img, 1)
            p2, p3, p4, p5 = p[:-2, 1:-1], p[:-2, 2:], p[1:-1, 2:], p[2:, 2:]
            p6, p7, p8, p9 = p[2:, 1:-1], p[2:, :-2], p[1:-1, :-2], p[:-2, :-2]
            ring = [p2, p3, p4, p5, p6, p7, p8, p9, p2]
            count = sum(q.astype(np.int32) for q in ring[:8])
            turns = sum(((ring[k] == 0) & (ring[k + 1] == 1)).astype(np.int32) for k in range(8))
            if step == 0:
                c1, c2 = (p2 * p4 * p6) == 0, (p4 * p6 * p8) == 0
            else:
                c1, c2 = (p2 * p4 * p8) == 0, (p2 * p6 * p8) == 0
            remove = (img == 1) & (count >= 2) & (count <= 6) & (turns == 1) & c1 & c2
            if remove.any():
                img[remove] = 0
                changed = True
    return img.astype(bool)


def skeleton_chains(skeleton):
    """
    Chains of skeleton pixels between ends and junctions, and the loops.

    Returns:
        list[list[tuple[int, int]]]: (row, col) pixels of each chain
    """
    ys, xs = np.nonzero(skeleton)
    index = {(y, x): k for k, (y, x) in enumerate(zip(ys.tolist(), xs.tolist()))}
    pixels = list(index)
    nbrs = [[] for _ in pixels]
    for (y, x), k in index.items():
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            j = index.get((y + dy, x + dx))
            if j is not None:
                nbrs[k].append(j)
        # A diagonal step only where no orthogonal pixel already links the two
        for dy, dx in ((-1, -1), (-1, 1), (1, -1), (1, 1)):
            j = index.get((y + dy, x + dx))
            if j is not None and (y + dy, x) not in index and (y, x + dx) not in index:
                nbrs[k].append(j)
    degree = [len(n) for n in nbrs]
    seen = set()
    out = []

    def walk(start, first):
        chain = [start, first]
        seen.add((start, first))
        seen.add((first, start))
        prev, cur = start, first
        while degree[cur] == 2 and cur != start:
            nxt = nbrs[cur][0] if nbrs[cur][0] != prev else nbrs[cur][1]
            if (cur, nxt) in seen:
                break
            seen.add((cur, nxt))
            seen.add((nxt, cur))
            chain.append(nxt)
            prev, cur = cur, nxt
        return chain

    for k in range(len(pixels)):
        if degree[k] != 2:
            for j in nbrs[k]:
                if (k, j) not in seen:
                    out.append(walk(k, j))
    for k in range(len(pixels)):
        if degree[k] == 2 and not any((k, j) in seen for j in nbrs[k]):
            out.append(walk(k, nbrs[k][0]))
    return [[pixels[k] for k in chain] for chain in out]


def _polyline_length(points):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:]))


def extract_trails(rgb, origin, road_nodes, px_m=TRAIL_PX_M, mask=None):
    """
    Trails of a world-aligned image of the map texture, or of a mask of trail pixels.

    Args:
        rgb: (h, w, 3), row 0 at the north edge
        origin: World (x, z) of the north-west corner
        road_nodes: (n, 2) metres, nodes of the roads of the game's paths
        px_m (float): Metres a pixel
        mask: bool (h, w) trail pixels instead of the ones of the texture, e.g. the road ground of the navigation
            mesh

    Returns:
        list[list[tuple[float, float]]]: Polylines in world metres, simplified
        dict: Statistics
    """
    from tasks.map.route.roads import simplify
    skeleton = thinning(trail_mask(rgb, px_m) if mask is None else mask)
    chains = []
    for chain in skeleton_chains(skeleton):
        points = [(origin[0] + (x + 0.5) * px_m, origin[1] - (y + 0.5) * px_m) for y, x in chain]
        chains.append(points)
    stats = {'skeleton_m': round(sum(_polyline_length(c) for c in chains))}

    def end(point):
        return round(point[0], 2), round(point[1], 2)

    # Spurs: short chains with a free end
    for _ in range(3):
        degree = {}
        for chain in chains:
            for point in (chain[0], chain[-1]):
                degree[end(point)] = degree.get(end(point), 0) + 1
        kept = [c for c in chains if not (_polyline_length(c) < TRAIL_SPUR_M
                                           and (degree[end(c[0])] == 1 or degree[end(c[-1])] == 1))]
        if len(kept) == len(chains):
            break
        chains = kept
    # Parts: what joins the roads, or a long network of long chains
    parent = {}

    def root(k):
        parent.setdefault(k, k)
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    for chain in chains:
        a, b = root(end(chain[0])), root(end(chain[-1]))
        if a != b:
            parent[a] = b
    metres, count, joined = {}, {}, set()
    nodes = np.asarray(road_nodes, dtype=np.float64).reshape(-1, 2)
    for chain in chains:
        part = root(end(chain[0]))
        metres[part] = metres.get(part, 0.) + _polyline_length(chain)
        count[part] = count.get(part, 0) + 1
        if len(nodes):
            p = np.asarray(chain[::4] + [chain[-1]])
            d = np.hypot(p[:, None, 0] - nodes[None, :, 0], p[:, None, 1] - nodes[None, :, 1])
            if d.min() <= TRAIL_JOIN_M:
                joined.add(part)
    out = []
    for chain in chains:
        part = root(end(chain[0]))
        mean = metres[part] / count[part]
        if part in joined and mean >= TRAIL_JOINED_CHAIN_M \
                or metres[part] >= TRAIL_PART_M and mean >= TRAIL_CHAIN_M:
            out.append(simplify(chain, None, TRAIL_SIMPLIFY_M))
    parts = {root(end(c[0])) for c in out}
    stats.update(chains=len(out), metres=round(sum(_polyline_length(c) for c in out)),
                 parts=len(parts), parts_joined=len(parts & joined))
    return out, stats


def segment_distance(points, segments):
    """
    Returns:
        np.ndarray: (len(points),) metres from each point to the nearest segment
    """
    p = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    if not len(segments) or not len(p):
        return np.full(len(p), np.inf)
    seg = np.asarray(segments, dtype=np.float64).reshape(-1, 2, 2)
    a, ab = seg[:, 0], seg[:, 1] - seg[:, 0]
    out = np.full(len(p), np.inf)
    for k in range(0, len(p), 256):
        q = p[k:k + 256, None, :] - a[None, :, :]
        t = np.clip((q * ab[None]).sum(-1) / np.maximum((ab * ab).sum(-1), 1e-9)[None], 0., 1.)
        d = np.hypot(*(q - t[..., None] * ab[None]).transpose(2, 0, 1))
        out[k:k + 256] = d.min(axis=1)
    return out


def trail_new_parts(trails, segments):
    """
    The parts of trails farther than TRAIL_COVERED_M from the game's paths, each with the covered point before
    and after it so it joins them.

    Returns:
        list[list[tuple]]: Polylines
        int: Metres of trail left out as covered
    """
    out, covered = [], 0.
    for polyline in trails:
        near = segment_distance(polyline, segments) <= TRAIL_COVERED_M
        run = []
        for k, point in enumerate(polyline):
            if near[k]:
                if run:
                    out.append(run + [point])
                    run = []
                if k + 1 < len(polyline) and near[k + 1]:
                    covered += math.hypot(polyline[k + 1][0] - point[0], polyline[k + 1][1] - point[1])
                elif k + 1 < len(polyline):
                    run = [point]
            else:
                run.append(point)
        if len(run) > 1:
            out.append(run)
    return out, round(covered)


def walked_paths(records, plane):
    """
    Paths of a plane that characters walk: not the flying patrols, not the spawn position lists
    (objects drawing randomBornPos from them and nothing walking them)
    """
    out = []
    for record in records:
        users = record['users']
        if record['plane'] != plane or len(record['points']) < 2:
            continue
        if any(flag in user for user in users for flag in ROAD_FLYING):
            continue
        if users and all(user.startswith('object:') for user in users):
            continue
        out.append(record)
    return out


def build_roads(records, plane, walk, base, trails=()):
    """
    Args:
        records: world_paths of the projection
        plane (int):
        walk (WalkGrid): The grid with its obstacles, for the joins
        base (WalkGrid): The generated grid, for the path steps (the characters walk them)
        trails: Polylines [(x, z), ...] of the trails of the map texture

    Returns:
        dict: roads.json
    """
    nodes, owner, edges, trail_edges = [], [], set(), set()
    cells = {}

    def node(x, z, y, path):
        key = (int(x // ROAD_MERGE_M), int(z // ROAD_MERGE_M))
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                for k in cells.get((key[0] + dx, key[1] + dz), ()):
                    if math.hypot(nodes[k][0] - x, nodes[k][1] - z) <= ROAD_MERGE_M:
                        owner[k].add(path)
                        return k
        nodes.append([round(x, 2), round(z, 2), round(y, 2) if y is not None else None])
        owner.append({path})
        cells.setdefault(key, []).append(len(nodes) - 1)
        return len(nodes) - 1

    paths = walked_paths(records, plane)
    dropped = {'long': 0, 'steep': 0, 'blocked': 0}
    for record in paths:
        previous = None
        for x, y, z in record['points']:
            k = node(x, z, y, record['id'])
            if previous is not None and previous != k:
                a, b = nodes[previous], nodes[k]
                length = math.hypot(b[0] - a[0], b[1] - a[1])
                if length > ROAD_STEP_M:
                    dropped['long'] += 1
                elif abs(b[2] - a[2]) > ROAD_SLOPE * max(length, 1.):
                    dropped['steep'] += 1
                elif base.line(a[:2], b[:2]).is_blocked:
                    dropped['blocked'] += 1
                else:
                    edges.add((min(previous, k), max(previous, k)))
            previous = k
    # Trails: what the game's paths do not cover already; a step over water or out of the playable area is not
    # walked
    trails, covered = trail_new_parts(trails, [(nodes[i][:2], nodes[j][:2]) for i, j in edges])
    trail_dropped = {'water': 0, 'blocked': 0, 'covered_m': covered}
    for number, polyline in enumerate(trails):
        previous = None
        for x, z in polyline:
            k = node(x, z, None, f'trail:{number}')
            if previous is not None and previous != k:
                line = base.line(nodes[previous][:2], nodes[k][:2])
                if line.blocked > 0:
                    trail_dropped['blocked'] += 1
                elif line.water > 0:
                    trail_dropped['water'] += 1
                else:
                    trail_edges.add((min(previous, k), max(previous, k)))
            previous = k
    # Join the paths where they meet: a node to the nearest node of each other path or trail, nearest pairs first
    joins = 0
    if nodes:
        xz = np.array([n[:2] for n in nodes])
        d = np.hypot(xz[:, None, 0] - xz[None, :, 0], xz[:, None, 1] - xz[None, :, 1])
        a, b = np.nonzero(np.triu(d <= ROAD_LINK_M, 1))
        order = np.argsort(d[a, b], kind='stable')
        joined = [set() for _ in nodes]
        for i, j in zip(a[order].tolist(), b[order].tolist()):
            if owner[i] & owner[j] or (i, j) in edges or (i, j) in trail_edges:
                continue
            if owner[j] & joined[i] or owner[i] & joined[j]:
                continue
            if nodes[i][2] is not None and nodes[j][2] is not None \
                    and abs(nodes[i][2] - nodes[j][2]) > ROAD_SLOPE * max(d[i, j], 1.):
                continue
            if walk.line(nodes[i][:2], nodes[j][:2]).is_straight:
                edges.add((i, j))
                joined[i] |= owner[j]
                joined[j] |= owner[i]
                joins += 1
    # Nodes on an edge only, numbered again
    used = sorted({k for edge in edges | trail_edges for k in edge})
    index = {k: n for n, k in enumerate(used)}
    out_edges = sorted((index[i], index[j]) for i, j in edges)
    out_trails = sorted((index[i], index[j]) for i, j in trail_edges)
    out_nodes = [nodes[k] for k in used]
    bridges = road_bridges(out_nodes, out_edges + out_trails, walk)

    def metres(pairs):
        return round(sum(math.hypot(out_nodes[j][0] - out_nodes[i][0], out_nodes[j][1] - out_nodes[i][1])
                         for i, j in pairs))

    return {
        'plane': plane, 'nodes': out_nodes, 'edges': [list(e) for e in out_edges],
        'trails': [list(e) for e in out_trails], 'bridges': [list(e) for e in bridges],
        'generator': {'version': ROAD_VERSION, 'step_m': ROAD_STEP_M, 'slope': ROAD_SLOPE, 'link_m': ROAD_LINK_M,
                      'merge_m': ROAD_MERGE_M, 'bridge_m': ROAD_BRIDGE_M, 'trail_px_m': TRAIL_PX_M,
                      'trail_kernel_m': TRAIL_KERNEL_M, 'trail_contrast': TRAIL_CONTRAST, 'trail_l': TRAIL_L,
                      'trail_a': TRAIL_A, 'trail_b': TRAIL_B, 'trail_spur_m': TRAIL_SPUR_M,
                      'trail_part_m': TRAIL_PART_M, 'trail_chain_m': TRAIL_CHAIN_M,
                      'trail_joined_chain_m': TRAIL_JOINED_CHAIN_M, 'trail_join_m': TRAIL_JOIN_M,
                      'trail_covered_m': TRAIL_COVERED_M},
        'stats': {'paths': len(paths), 'nodes': len(out_nodes), 'edges': len(out_edges), 'joins': joins,
                  'metres': metres(out_edges), 'dropped': dropped, 'trails': len(out_trails),
                  'trail_metres': metres(out_trails), 'trail_dropped': trail_dropped,
                  'bridges': len(bridges), 'bridge_metres': metres(bridges),
                  'parts': road_parts(len(out_nodes), out_edges + out_trails),
                  'parts_bridged': road_parts(len(out_nodes), out_edges + out_trails + bridges)},
    }


def road_parts(n, edges):
    """
    Returns:
        list[int]: Sizes of the connected parts, largest first
    """
    parent = list(range(n))

    def root(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    for i, j in edges:
        parent[root(i)] = root(j)
    sizes = {}
    for k in range(n):
        sizes[root(k)] = sizes.get(root(k), 0) + 1
    return sorted(sizes.values(), reverse=True)


def road_bridges(nodes, edges, walk):
    """
    Shortest clear lines between parts of the network that do not meet (Kruskal over the parts), up to
    ROAD_BRIDGE_M long and not steeper than ROAD_SLOPE.

    Returns:
        list[tuple[int, int]]:
    """
    n = len(nodes)
    if n < 2:
        return []
    parent = list(range(n))

    def root(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    for i, j in edges:
        parent[root(i)] = root(j)
    xz = np.array([node[:2] for node in nodes])
    d = np.hypot(xz[:, None, 0] - xz[None, :, 0], xz[:, None, 1] - xz[None, :, 1])
    a, b = np.nonzero(np.triu(d <= ROAD_BRIDGE_M, 1))
    order = np.argsort(d[a, b], kind='stable')
    bridges = []
    for i, j in zip(a[order].tolist(), b[order].tolist()):
        ri, rj = root(i), root(j)
        if ri == rj:
            continue
        if nodes[i][2] is not None and nodes[j][2] is not None \
                and abs(nodes[i][2] - nodes[j][2]) > ROAD_SLOPE * max(d[i, j], 1.):
            continue
        if not walk.line(nodes[i][:2], nodes[j][:2]).is_straight:
            continue
        parent[ri] = rj
        bridges.append((i, j))
    return sorted(bridges)


def generate_roads(data_folder, planes=ROAD_PLANES):
    import module  # noqa: F401
    from tasks.map.route.objects import load_objects
    from tasks.map.route.walk import OBSTACLE_CATEGORIES, WalkGrid
    from tasks.map.keywords import MapPlane
    data = Data(data_folder)
    source = Source(data)
    meshes = {}
    if os.path.exists(os.path.join(data.folder, 'nav_meshes.json')):
        meshes = {r['scene']: r for r in data.load('nav_meshes') if r['status'] == 'exported'}
    records = data.load('world_paths')
    sha = data.manifest['files']['world_paths']['sha256']
    files = {}
    for ident in planes:
        plane = MapPlane.find(ident)
        folder = os.path.join(ROOT, 'assets', 'map', str(ident))
        base = WalkGrid.from_files(folder, ident)
        # The grid as the planner loads it, without the roads this generates
        walk = WalkGrid.from_files(folder, ident)
        objects = load_objects(ident)
        walk.add_obstacles([(r[0], r[1]) for category in OBSTACLE_CATEGORIES for r in objects.rows(category)])
        grid = Grid(plane, cell=TRAIL_PX_M)
        paths = walked_paths(records, ident)
        path_nodes = [(x, z) for record in paths for x, _, z in record['points']]
        record = meshes.get(plane.scene)
        if record is not None:
            # Trails of the road and path ground of the navigation mesh, world-aligned at TRAIL_PX_M
            mesh = np.load(os.path.join(data.folder, record['file']))
            ids, under, _, _ = nav_raster(mesh, grid.origin, grid.width, grid.height, res=TRAIL_PX_M)
            tags = mesh['tags']
            mask = road_ground((np.where(ids >= 0, tags[np.maximum(ids, 0)], 255) == NAV_ROAD_TAG)
                               | (np.where(under >= 0, tags[np.maximum(under, 0)], 255) == NAV_ROAD_TAG))
            trails, trail_stats = extract_trails(None, grid.origin, path_nodes, mask=mask)
            sources = {'world_paths': sha, 'nav_mesh': record['sha256']}
        else:
            # Trails of the map texture, world-aligned at TRAIL_PX_M
            texture, shas, scale = source.texture(plane, 1. / (TRAIL_PX_M * plane.px_per_m))
            trails, trail_stats = extract_trails(grid.sample(texture, scale), grid.origin, path_nodes)
            sources = {'world_paths': sha,
                       'map_textures': hashlib.sha256(''.join(sorted(shas)).encode()).hexdigest()}
        roads = build_roads(records, ident, walk, base, trails)
        roads['generator']['trail_source'] = 'nav_mesh' if record is not None else 'map_texture'
        roads['stats']['trail_extract'] = trail_stats
        roads['data'] = data.version.replace('\n# Data: ', '; ')
        roads['sources'] = sources
        files[f'assets/map/{ident}/roads.json'] = json.dumps(roads, ensure_ascii=False, separators=(',', ':')) + '\n'
    return files


def write(files, check=False):
    changed = []
    for path, content in sorted(files.items()):
        full = os.path.join(ROOT, path)
        data = content.encode('utf-8') if isinstance(content, str) else content
        old = None
        if os.path.exists(full):
            with open(full, 'rb') as f:
                old = f.read()
        if old == data:
            continue
        changed.append(path)
        if not check:
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, 'wb') as f:
                f.write(data)
    return changed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=('grid', 'roads', 'stats'))
    parser.add_argument('--data', default=os.environ.get('APC_DATA'),
                        help='AzurPromiliaData project-current output, default $APC_DATA')
    parser.add_argument('--check', action='store_true', help='grid, roads: only report outdated files')
    parser.add_argument('--tables', help='stats: decoded tables of the data repo, for the game paths')
    parser.add_argument('--out', help='stats: folder for the plots (private, not in the repo)')
    args = parser.parse_args(argv)
    if not args.data:
        parser.error('--data or APC_DATA is required')
    if args.command in ('grid', 'roads'):
        files = generate(args.data, tables_folder=args.tables) if args.command == 'grid' else generate_roads(args.data)
        changed = write(files, check=args.check)
        for path in changed:
            print(('outdated: ' if args.check else 'updated: ') + path)
        print(f'{len(files)} files, {len(changed)} changed')
        return 1 if args.check and changed else 0
    from dev_tools.route_stats import run_stats
    return run_stats(args)


if __name__ == '__main__':
    sys.exit(main())
