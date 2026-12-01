"""
Grey images of the map textures, what the big map is matched against (tasks/map/bigmap/view.py).

    python -m tasks.map.bigmap.generate --textures /path/to/minimap [--plane 100000 --plane 101000]

`--textures` is a folder with the textures exported from the game client, searched recursively:
the tiles tex_miniMap_<plane>_<row>_<col>.png of a tiled map (row 0 = north, col 0 = west), or the
single picture tex_miniMap_<plane>.png. The output is assets/map/bigmap/texture/<plane>.webp: grey,
0.25 px per declared map px (2048 px for the 8192 px maps of 新芽山谷 and 弗利斯城邦), lossy WebP, plus
texture.json with the source files and their sha256. Matching does not see the compression.
"""
import argparse
import hashlib
import json
import os
import re
import sys

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
OUTPUT = os.path.join(ROOT, 'assets', 'map', 'bigmap', 'texture')
# Image px per declared map px (world_area.mapSize)
IMAGE_SCALE = 0.25
WEBP_QUALITY = 90


def sha256(file):
    with open(file, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def find_textures(folder, plane):
    """
    Returns:
        dict: {(row, col): file} of a tiled map, or {(): file} of a single picture
    """
    tiles = {}
    single = None
    regex_tile = re.compile(rf'tex_miniMap_{plane}_(\d+)_(\d+)\.(png|webp)$')
    regex_single = re.compile(rf'tex_miniMap_{plane}\.(png|webp)$')
    for path, _, files in os.walk(folder):
        for file in sorted(files):
            res = regex_tile.match(file)
            if res:
                tiles[(int(res.group(1)), int(res.group(2)))] = os.path.join(path, file)
                continue
            if regex_single.match(file) and single is None:
                single = os.path.join(path, file)
    if tiles:
        return tiles
    if single:
        return {(): single}
    return {}


def load_rgb(file):
    image = cv2.imread(file, cv2.IMREAD_UNCHANGED)
    if image is None:
        raise FileNotFoundError(file)
    if image.ndim == 2:
        return cv2.cvtColor(image, cv2.COLOR_GRAY2RGB)
    return cv2.cvtColor(image[:, :, :3], cv2.COLOR_BGR2RGB)


def generate(plane, folder):
    """
    Args:
        plane (MapPlane):
        folder (str): Exported textures

    Returns:
        dict: Record of texture.json
    """
    textures = find_textures(folder, plane.id)
    if not textures:
        raise FileNotFoundError(f'No texture of {plane} in {folder}')
    width, height = plane.texture_size
    # image px per decoded texture px
    scale = IMAGE_SCALE * plane.map_size[0] / width
    out_w, out_h = int(round(width * scale)), int(round(height * scale))

    if () in textures:
        image = load_rgb(textures[()])
        if image.shape[1] != width or image.shape[0] != height:
            raise ValueError(f'{textures[()]} is {image.shape[1]}x{image.shape[0]}, expected {width}x{height}')
        image = cv2.resize(image, (out_w, out_h), interpolation=cv2.INTER_AREA)
    else:
        rows, cols, cell = plane.tiles
        if len(textures) != rows * cols:
            raise ValueError(f'{plane} has {rows}x{cols} tiles, found {len(textures)}')
        out_cell = int(round(cell * scale))
        image = np.zeros((rows * out_cell, cols * out_cell, 3), dtype=np.uint8)
        for (row, col), file in textures.items():
            tile = load_rgb(file)
            tile = cv2.resize(tile, (out_cell, out_cell), interpolation=cv2.INTER_AREA)
            image[row * out_cell:(row + 1) * out_cell, col * out_cell:(col + 1) * out_cell] = tile

    grey = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    os.makedirs(OUTPUT, exist_ok=True)
    file = os.path.join(OUTPUT, f'{plane.id}.webp')
    cv2.imwrite(file, grey, [cv2.IMWRITE_WEBP_QUALITY, WEBP_QUALITY])
    print(f'{plane} {plane.cn}: {len(textures)} texture(s) -> {file} {grey.shape[1]}x{grey.shape[0]}')
    return {
        'plane': plane.id,
        'file': f'{plane.id}.webp',
        'size': [grey.shape[1], grey.shape[0]],
        'image_scale': scale,
        'source': [
            {'file': os.path.basename(f), 'sha256': sha256(f)}
            for _, f in sorted(textures.items())
        ],
    }


def main():
    parser = argparse.ArgumentParser(prog='python -m tasks.map.bigmap.generate')
    parser.add_argument('--textures', required=True, help='folder of the exported minimap textures')
    parser.add_argument('--plane', type=int, action='append', default=[], help='plane id, repeatable')
    args = parser.parse_args()

    sys.path.insert(0, ROOT)
    from tasks.map.bigmap.keywords import MapPlane
    planes = args.plane or [100000, 101000, 200000]

    index_file = os.path.join(OUTPUT, 'texture.json')
    index = {}
    if os.path.exists(index_file):
        with open(index_file, encoding='utf-8') as f:
            index = {row['plane']: row for row in json.load(f)}
    for plane in planes:
        index[plane] = generate(MapPlane.find(plane), args.textures)
    with open(index_file, 'w', encoding='utf-8') as f:
        json.dump([index[k] for k in sorted(index)], f, ensure_ascii=False, indent=1)
        f.write('\n')


if __name__ == '__main__':
    main()
