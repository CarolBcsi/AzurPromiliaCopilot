"""
Generate the localisation images of the map planes, assets/map/<plane>/, from the minimap textures
of the game. The counterpart of SRC tasks/map/resource/generate.py, with the game's own tiles as the map.

    python -m dev_tools.map_extract --data /path/to/AzurPromiliaData/apc     # map_textures.json + world_planes.json
    APC_MAP_DATA=/path/to/AzurPromiliaData/apc python -m dev_tools.map_extract
    python -m dev_tools.map_extract --workspace <folder>                       # textures exported by hand
    python -m dev_tools.map_extract ... --plane 100000                        # one plane only
    python -m dev_tools.map_extract ... --check                               # exit 1 if generated files are outdated

Per plane:
    <plane>.webp       the map at the scale of the minimap, cropped to the walkable area, colour
    <plane>.feat.png   SRC style feature map (blur, Canny, x0.5) for the global search
    <plane>.area.png   walkable area at the size of the feature map, from the boundary / air wall SDFs
    <plane>.json       transform world metres <-> image pixels, sources with sha256, data version
Plus assets/map/minimap/arrow.png, the player arrow of the minimap (map node icon of the game).
"""
import argparse
import hashlib
import json
import os
import re
import sys

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT = 'assets/map'
GENERATOR_VERSION = 1

# Minimap pixels per pixel of the declared map size (world_area.mapSize), the same for every map:
# fitted on captures of 100000 and 701001 (8192 declared, 8192 decoded) and 200000 (2048 declared, 1024 decoded).
# The minimap does not zoom while moving.
MINIMAP_SCALE = 0.368
# The planes to generate
PLANES = (100000, 101000, 200000, 701001)
# Walkable area of a plane, the union of SDF textures: 128 is the edge, < 128 inside.
# The air walls (`world_area.areaBorderLine`, MapPlane.border) are stored rotated by 180 degrees against the map
# texture, fitted against the teleport landings and the terrain.
AIRWALL_ROTATION = 180
# Playable outlines no table names (the minimap material uses them), in the orientation of the map
AREA_BOUNDARY = {
    100000: 'Assets/ResourcesAssets/UI/MapMask/Sdf/tex_map_sdf_001_boundary__ig.png',
}
# The walkable area is a coarse SDF (8 m per pixel), keep a margin around it
AREA_DILATE_M = 30
# Margin of image around the walkable area, so a search window around any position stays in the image
IMAGE_PAD_PX = 160
# Feature map, the same preprocessing as SRC
FEAT_SCALE = 0.5
FEAT_BLUR = 5
FEAT_CANNY = (15, 50)
COLOR_QUALITY = 90
ARROW_ICON = 'Assets/Arts/UI/Icon/MapNode/tex_icon_mapnode_ziji.png'
ASSET_PREFIX = 'Assets/ResourcesAssets/'


def asset_path(path):
    """Table paths (UI/Texture/...) and full asset paths to the full asset path"""
    path = path.replace('\\', '/')
    if path.startswith('Assets/'):
        return path
    return ASSET_PREFIX + path


def _int(value):
    return int(round(float(value)))


def _pair(value):
    if isinstance(value, str):
        value = value.split('|')
    if isinstance(value, (int, float)):
        value = (value, value)
    return [float(v) for v in value]


class TextureSource:
    """
    Where the textures come from. Records are keyed by the full asset path:
    {'asset_path', 'file' (absolute), 'sha256', 'width', 'height'}
    """
    version = ''

    def __init__(self):
        self.records = {}
        self.planes = {}

    def record(self, path):
        path = asset_path(path)
        try:
            return self.records[path]
        except KeyError:
            raise SystemExit(f'Texture missing in the source: {path}')

    def load(self, path, alpha=False):
        """
        Returns:
            np.ndarray: RGB or RGBA image
        """
        record = self.record(path)
        image = cv2.imread(record['file'], cv2.IMREAD_UNCHANGED)
        if image is None:
            raise SystemExit(f'Failed to read {record["file"]}')
        if image.ndim == 2:
            image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGRA)
        elif image.shape[2] == 3:
            image = cv2.cvtColor(image, cv2.COLOR_BGR2BGRA)
        image = cv2.cvtColor(image, cv2.COLOR_BGRA2RGBA)
        return image if alpha else np.ascontiguousarray(image[:, :, :3])

    def tiles(self, plane):
        """
        Returns:
            dict: (row, col) -> asset path, row 0 is north, col 0 is west
        """
        out = {}
        for path in self.records:
            res = re.search(rf'/MiniMap/{plane}/tex_miniMap_{plane}_(\d+)_(\d+)\.png$', path)
            if res:
                out[(int(res.group(1)), int(res.group(2)))] = path
        return out


class ProjectionSource(TextureSource):
    """
    The decoded data of AzurPromiliaData: map_textures.json and world_planes.json in the projection folder
    """

    def __init__(self, folder):
        super().__init__()
        self.folder = os.path.abspath(folder)
        with open(os.path.join(self.folder, 'map_textures.json'), encoding='utf-8') as f:
            rows = json.load(f)
        for row in rows:
            # The sha256 of the decoded PNG is the same whatever file format the data uses
            self.records[row['asset_path']] = dict(
                asset_path=row['asset_path'], file=os.path.join(self.folder, row['file']),
                sha256=row.get('png_sha256') or row['sha256'], width=row['width'], height=row['height'])
        with open(os.path.join(self.folder, 'world_planes.json'), encoding='utf-8') as f:
            for row in json.load(f):
                name = row['name']
                if isinstance(name, dict):
                    name = name.get('zh-CN', '')
                self.planes[int(row['id'])] = dict(
                    id=int(row['id']), name=name,
                    scene=int(row['scene']), texture=row['texture'], tiles=row.get('tiles'),
                    map_offset=_pair(row['map_offset']), scene_size=_pair(row['scene_size']),
                    map_size=_pair(row['map_size']), rotation=float(row.get('rotation') or 0),
                    border=row.get('border') or '')
        manifest = os.path.join(self.folder, 'manifest.json')
        if os.path.exists(manifest):
            with open(manifest, encoding='utf-8') as f:
                manifest = json.load(f)
            self.version = f'client {manifest.get("client_version")}, resources ' + \
                           str(manifest.get('resource_versions', {}).get('default_package', ''))


class WorkspaceSource(TextureSource):
    """
    Textures exported by hand (export_tex.py): <workspace>/minimap/<plane>/export.json, minimap/single/export.json,
    icons/mapnode/export.json, planes from samples/planes.json. Used before map_textures.json landed.
    """
    # world_area.areaBorderLine, samples/planes.json does not have it
    BORDER = {
        100000: 'UI/MapMask/Sdf/tex_airwall_forestfield_01_CE3_SDF__ig.png',
        101000: 'UI/MapMask/Sdf/tex_airwall_neutralfield_02_SDF__ig.png',
        200000: 'UI/MapMask/Sdf/tex_airwall_charluluvillage_01_SDF__ig.png',
    }

    def __init__(self, folder):
        super().__init__()
        self.folder = os.path.abspath(folder)
        for index in self._indexes():
            base = os.path.dirname(index)
            with open(index, encoding='utf-8') as f:
                for row in json.load(f):
                    if not row.get('file') or not row.get('path'):
                        continue
                    self.records[row['path']] = dict(
                        asset_path=row['path'], file=os.path.join(base, row['file']),
                        sha256=row['sha256'], width=row['width'], height=row['height'])
        with open(os.path.join(self.folder, 'samples/planes.json'), encoding='utf-8') as f:
            for row in json.load(f):
                tiles = row.get('tiles')
                if tiles:
                    rows, cols, cell = (int(v) for v in tiles.split('|'))
                    tiles = dict(rows=rows, cols=cols, cell=cell)
                self.planes[int(row['id'])] = dict(
                    id=int(row['id']), name=row['name'], scene=int(row['scene']), texture=row['texture'],
                    tiles=tiles, map_offset=_pair(row['map_offset']), scene_size=_pair(row['scene_size']),
                    map_size=_pair(row['map_size']), rotation=float(row.get('rotation') or 0),
                    border=self.BORDER.get(int(row['id']), ''))
        version = os.path.join(self.folder, 'minimap/version.json')
        if os.path.exists(version):
            with open(version, encoding='utf-8') as f:
                version = json.load(f)
            self.version = f'client {version["client_version"]}, resources ' \
                           f'{version["resource_versions"]["default_package"]}'

    def _indexes(self):
        for sub in ('minimap', 'icons'):
            folder = os.path.join(self.folder, sub)
            if not os.path.isdir(folder):
                continue
            for name in sorted(os.listdir(folder)):
                index = os.path.join(folder, name, 'export.json')
                if os.path.exists(index):
                    yield index


def encode_png(image):
    if image.ndim == 3:
        code = cv2.COLOR_RGBA2BGRA if image.shape[2] == 4 else cv2.COLOR_RGB2BGR
        image = cv2.cvtColor(image, code)
    ok, data = cv2.imencode('.png', image, [cv2.IMWRITE_PNG_COMPRESSION, 9])
    assert ok
    return data.tobytes()


def encode_webp(image, quality):
    ok, data = cv2.imencode('.webp', cv2.cvtColor(image, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_WEBP_QUALITY, quality])
    assert ok
    return data.tobytes()


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def map_feature(image):
    """
    SRC map_image_preprocess on the map, then x0.5.
    The tracker applies the same to the minimap, see tasks/map/minimap/utils.py
    """
    image = cv2.GaussianBlur(image, (FEAT_BLUR, FEAT_BLUR), 0)
    image = cv2.Canny(image, *FEAT_CANNY)
    return cv2.resize(image, None, fx=FEAT_SCALE, fy=FEAT_SCALE, interpolation=cv2.INTER_AREA)


class PlaneGenerator:
    def __init__(self, source: TextureSource, plane: int):
        self.source = source
        self.plane = plane
        self.info = source.planes[plane]
        self.sources = []

    def use(self, path, **extra):
        record = self.source.record(path)
        self.sources.append(dict(path=record['asset_path'], sha256=record['sha256'], **extra))
        return path

    def texture(self):
        """
        Returns:
            np.ndarray: The whole map texture in RGB, row 0 is north
        """
        tiles = self.info['tiles']
        if not tiles:
            return self.source.load(self.use(self.info['texture']))
        found = self.source.tiles(self.plane)
        rows, cols, cell = tiles['rows'], tiles['cols'], tiles['cell']
        if len(found) != rows * cols:
            raise SystemExit(f'Plane {self.plane}: {len(found)} tiles found, expect {rows}x{cols}')
        image = np.zeros((rows * cell, cols * cell, 3), dtype=np.uint8)
        for (row, col), path in sorted(found.items()):
            tile = self.source.load(self.use(path))
            if tile.shape[:2] != (cell, cell):
                raise SystemExit(f'Tile {path} is {tile.shape[1]}x{tile.shape[0]}, expect {cell}')
            image[row * cell:(row + 1) * cell, col * cell:(col + 1) * cell] = tile
        return image

    def area_sdf(self, size):
        """
        Args:
            size: (width, height) of the texture

        Returns:
            np.ndarray: bool, walkable on the texture grid of `size`
        """
        sdfs = []
        if self.plane in AREA_BOUNDARY:
            sdfs.append((AREA_BOUNDARY[self.plane], 0))
        if self.info.get('border'):
            sdfs.append((asset_path(self.info['border']), AIRWALL_ROTATION))
        if not sdfs:
            return np.ones((size[1], size[0]), dtype=bool)
        area = np.zeros((size[1], size[0]), dtype=bool)
        for path, rotation in sdfs:
            sdf = self.source.load(self.use(path, rotation=rotation))
            sdf = cv2.cvtColor(sdf, cv2.COLOR_RGB2GRAY)
            sdf = np.rot90(sdf, k=int(rotation) // 90 % 4)
            sdf = cv2.resize(np.ascontiguousarray(sdf), size, interpolation=cv2.INTER_LINEAR)
            area |= sdf < 128
        return area

    def generate(self):
        info = self.info
        texture = self.texture()
        height, width = texture.shape[:2]
        scene_w, scene_h = info['scene_size']
        cx, cz = info['map_offset']
        texture_px_per_m = width / scene_w
        if abs(height / scene_h - texture_px_per_m) > 1e-6:
            raise SystemExit(f'Plane {self.plane}: texture is not square in metres')
        # Minimap px per decoded texture px
        scale = MINIMAP_SCALE * info['map_size'][0] / width

        # The map at the scale of the minimap
        full_w = int(round(width * scale))
        full_h = int(round(height * scale))
        image = cv2.resize(texture, (full_w, full_h), interpolation=cv2.INTER_AREA)
        px_per_m = full_w / scene_w

        # Walkable area on the grid of the full image, cropped with a margin
        area = self.area_sdf((full_w, full_h)).astype(np.uint8) * 255
        dilate = int(round(AREA_DILATE_M * px_per_m)) * 2 + 1
        area = cv2.dilate(area, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (dilate, dilate)))
        ys, xs = np.nonzero(area)
        # Crop on even pixels, so the feature map at x0.5 starts on a pixel boundary
        x1 = max(int(xs.min()) - IMAGE_PAD_PX, 0) // 2 * 2
        y1 = max(int(ys.min()) - IMAGE_PAD_PX, 0) // 2 * 2
        x2 = min(int(xs.max()) + IMAGE_PAD_PX, full_w) // 2 * 2
        y2 = min(int(ys.max()) + IMAGE_PAD_PX, full_h) // 2 * 2
        image = np.ascontiguousarray(image[y1:y2, x1:x2])
        area = np.ascontiguousarray(area[y1:y2, x1:x2])
        # The world centre of the map (map_offset) is the centre of the texture
        centre_px = (full_w / 2 - x1, full_h / 2 - y1)

        feat = map_feature(image)
        area = cv2.resize(area, (feat.shape[1], feat.shape[0]), interpolation=cv2.INTER_AREA)
        area = np.where(area >= 128, np.uint8(255), np.uint8(0))

        name = str(self.plane)
        files = {
            f'{name}.webp': encode_webp(image, COLOR_QUALITY),
            f'{name}.feat.png': encode_png(feat),
            f'{name}.area.png': encode_png(area),
        }
        meta = {
            'plane': self.plane,
            'name': info['name'],
            'scene': info['scene'],
            'data': self.source.version,
            'generator': dict(version=GENERATOR_VERSION, feat_blur=FEAT_BLUR, feat_canny=list(FEAT_CANNY),
                              area_dilate_m=AREA_DILATE_M, color_quality=COLOR_QUALITY),
            'texture': dict(size=[width, height], px_per_m=round(texture_px_per_m, 9),
                            map_offset=[cx, cz], scene_size=[scene_w, scene_h], rotation=info['rotation']),
            # Minimap pixels per decoded texture pixel
            'minimap_scale': round(scale, 9),
            # The image is the texture, the world turned clockwise by `rotation` (game convention, mapRotation):
            # du = (x - centre_x) * px_per_m, dv = (centre_z - z) * px_per_m,
            # u = centre_u + du * cos - dv * sin, v = centre_v + du * sin + dv * cos,
            # pixel (i, j) covers [i, i+1) x [j, j+1)
            'image': dict(file=f'{name}.webp', size=[image.shape[1], image.shape[0]], px_per_m=round(px_per_m, 9),
                          rotation=info['rotation'], centre=[cx, cz],
                          centre_px=[round(centre_px[0], 6), round(centre_px[1], 6)],
                          sha256=sha256(files[f'{name}.webp'])),
            'feat': dict(file=f'{name}.feat.png', size=[feat.shape[1], feat.shape[0]], scale=FEAT_SCALE,
                         sha256=sha256(files[f'{name}.feat.png'])),
            'area': dict(file=f'{name}.area.png', size=[area.shape[1], area.shape[0]], scale=FEAT_SCALE,
                         sha256=sha256(files[f'{name}.area.png'])),
            'sources': self.sources,
        }
        files[f'{name}.json'] = (json.dumps(meta, ensure_ascii=False, indent=1) + '\n').encode('utf-8')
        return {f'{OUTPUT}/{name}/{k}': v for k, v in files.items()}


def generate_arrow(source: TextureSource):
    record = source.record(ARROW_ICON)
    icon = source.load(ARROW_ICON, alpha=True)
    data = encode_png(icon)
    meta = dict(data=source.version, source=dict(path=record['asset_path'], sha256=record['sha256']),
                file='arrow.png', size=[icon.shape[1], icon.shape[0]], sha256=sha256(data))
    return {
        f'{OUTPUT}/minimap/arrow.png': data,
        f'{OUTPUT}/minimap/arrow.json': (json.dumps(meta, ensure_ascii=False, indent=1) + '\n').encode('utf-8'),
    }


def write(files, root=ROOT, check=False):
    """Write changed files only. Returns the list of changed paths."""
    changed = []
    for path, data in sorted(files.items()):
        full = os.path.join(root, path)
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
    parser.add_argument('--data', default=os.environ.get('APC_MAP_DATA'),
                        help='AzurPromiliaData projection with map_textures.json, default $APC_MAP_DATA')
    parser.add_argument('--workspace', default=os.environ.get('APC_MAP_WORKSPACE'),
                        help='folder of textures exported by hand, default $APC_MAP_WORKSPACE')
    parser.add_argument('--plane', type=int, action='append', help='plane id, repeatable, default all known')
    parser.add_argument('--check', action='store_true', help='only report outdated files')
    args = parser.parse_args(argv)
    if args.data:
        source = ProjectionSource(args.data)
    elif args.workspace:
        source = WorkspaceSource(args.workspace)
    else:
        parser.error('--data or --workspace is required')
    planes = args.plane or PLANES
    files = generate_arrow(source)
    for plane in planes:
        print(f'Plane {plane}', flush=True)
        files.update(PlaneGenerator(source, plane).generate())
    changed = write(files, check=args.check)
    for path in changed:
        print(('outdated: ' if args.check else 'updated: ') + path)
    print(f'{len(files)} files, {len(changed)} changed')
    return 1 if args.check and changed else 0


if __name__ == '__main__':
    sys.exit(main())
