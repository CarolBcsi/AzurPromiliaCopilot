"""
Walk grids of the route planner, assets/map/<plane>/walk.png + walk.json, from the game's map textures (the
AzurPromiliaData projection, map_textures.json) and the placements of assets/map/<plane>/objects.json.

    python -m dev_tools.route_extract grid --data /path/to/AzurPromiliaData/apc
    python -m dev_tools.route_extract grid --data ... --check          # exit 1 if a grid is outdated
    python -m dev_tools.route_extract stats --data ... --tables /path/to/AzurPromiliaData/CN/tables \\
        --out /private/folder                                          # route statistics and plots

A cell is CELL metres, its value a class (walk.json `classes`), the planner turns classes into costs:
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
import os
import sys

import cv2
import numpy as np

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


def generate(data_folder, planes=GRID_PLANES):
    import module  # noqa: F401
    from tasks.map.keywords import MapPlane
    source = Source(Data(data_folder))
    files = {}
    for ident in planes:
        plane = MapPlane.find(ident)
        path = os.path.join(ROOT, 'assets', 'map', str(ident), 'objects.json')
        with open(path, encoding='utf-8') as f:
            objects = json.load(f)
        classes, meta = build_grid(source, plane, objects)
        files[f'assets/map/{ident}/walk.png'] = _png(classes)
        files[f'assets/map/{ident}/walk.json'] = json.dumps(meta, ensure_ascii=False, indent=1) + '\n'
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
    parser.add_argument('command', choices=('grid', 'stats'))
    parser.add_argument('--data', default=os.environ.get('APC_DATA'),
                        help='AzurPromiliaData project-current output, default $APC_DATA')
    parser.add_argument('--check', action='store_true', help='grid: only report outdated files')
    parser.add_argument('--tables', help='stats: decoded tables of the data repo, for the game paths')
    parser.add_argument('--out', help='stats: folder for the plots (private, not in the repo)')
    args = parser.parse_args(argv)
    if not args.data:
        parser.error('--data or APC_DATA is required')
    if args.command == 'grid':
        files = generate(args.data)
        changed = write(files, check=args.check)
        for path in changed:
            print(('outdated: ' if args.check else 'updated: ') + path)
        print(f'{len(files)} files, {len(changed)} changed')
        return 1 if args.check and changed else 0
    from dev_tools.route_stats import run_stats
    return run_stats(args)


if __name__ == '__main__':
    sys.exit(main())
