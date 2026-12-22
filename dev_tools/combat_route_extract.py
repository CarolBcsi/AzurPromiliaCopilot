"""
Extract the ways between the places of a dungeon fought by hand into `assets/combat/route/<scene>.npz`, with
`assets/combat/route/index.json`: dungeon id -> scene.

A stage of 危机讨伐 has up to four places (前往调查, a wave at each). Their positions are the objects of its scene with
`autoBattleIndex` (`worldmap_<scene>`), the way is the shortest one on the navigation mesh of the scene's art. No table
links a dungeon to its scene: it is the only one with the same enemies, as many of each, and the same waves
(`dungeon.enemy`, `dungeon.difficultIndex`; one scene for each of the 46 stages, client 1.0.1).

A file has for every way k (from place k to place k + 1, k = 0 the way to the first one):
- `dist<k>`: uint16, metres of the way left to the place, in 0.1 m; 65535 where there is no way
- `height<k>`: int16, height of the ground there above `origin`, in cm
and `origin` (x, y, z of the corner of cell 0, 0; row = z, column = x), `cell` (metres), `places` (n, 3), `known` (n,):
if the mesh has the whole way from the place before.

Run (needs the client's resources and the decoded tables, see docs/DATA.md):
    .venv/bin/python -m dev_tools.combat_route_extract --data /path/AzurPromiliaData --tables <tables> \
        --index <index.sqlite3> --res <.res> [--apk base.apk] [--check]
"""
import argparse
import heapq
import io
import json
import math
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

OUT = Path('assets/combat/route')
CELL = 0.5
# Metres kept round the places, metres of a way kept past its start
MARGIN = 40
BEYOND = 40
# Two grounds of a cell this far apart are two layers
LAYER = 0.5
# What the character gets over between two pieces of the mesh: metres of a gap, up, down
JUMP, UP, DOWN = 2.5, 1.5, 6.
STEP = 0.6
# Spawners: the place to investigate, a group of enemies
SPAWNER_PLACE = 6021401
SPAWNER_ENEMY = 99016
NO_WAY = 65535


class Tables:
    def __init__(self, folder):
        self.folder = Path(folder)

    def rows(self, name):
        return json.loads((self.folder / f'{name}.json').read_text(encoding='utf-8'))['rows']


def scene_objects(tables):
    """
    Returns:
        dict: scene id -> objects, of the scenes with an order for auto battle
    """
    out = {}
    for file in sorted(tables.folder.glob('worldmap_*.json')):
        match = re.fullmatch(r'worldmap_(\d+)', file.stem)
        if match:
            rows = tables.rows(file.stem)
            if any('autoBattleIndex#' in str(r['expandParams']) for r in rows):
                out[int(match[1])] = rows
    return out


def match_scenes(tables, scenes):
    """
    Returns:
        dict: dungeon id -> scene id, for the stages of 危机讨伐
    """
    pack = {r['id']: r['enemyId'] for r in tables.rows('enemy_pack')}
    groups = {r['id']: r['enemyList'] for r in tables.rows('world_enemy_group')}
    dungeons = {r['id']: r for r in tables.rows('dungeon')}
    have = {}
    for scene, rows in scenes.items():
        enemies, waves = Counter(), set()
        for r in rows:
            if r['spawnerId'] == SPAWNER_ENEMY and r['expandId'] in groups:
                waves.add(r['id'])
                enemies.update(pack.get(int(e), int(e)) for e in str(groups[r['expandId']]).split('|') if e)
        have[scene] = enemies, waves
    out = {}
    for stage in tables.rows('dungeon_crisiscrusade'):
        dungeon = dungeons[stage['dungeonId']]
        want = Counter()
        for part in dungeon['enemy'].split('|'):
            enemy, _, count = part.partition('#')
            want[int(enemy)] += int(count or 1)
        waves = {int(p.split('#')[0]) for p in dungeon['difficultIndex'].split('|') if p}
        found = [s for s, (enemies, ids) in have.items() if enemies == want and waves <= ids]
        if len(found) != 1:
            raise ValueError(f'Dungeon {dungeon["id"]}: scenes {found}')
        out[dungeon['id']] = found[0]
    return out


def scene_places(rows):
    """
    Returns:
        list[tuple]: x, y, z of the places to investigate, in their order
    """
    places = []
    for r in rows:
        index = re.search(r'autoBattleIndex#(\d+)', str(r['expandParams']))
        if index and r['spawnerId'] == SPAWNER_PLACE:
            places.append((int(index[1]), tuple(float(v) for v in r['position'].split('|'))))
    return [p for _, p in sorted(places)]


def load_mesh(args, art):
    sys.path.insert(0, args.data)
    from promilia_data import navmesh
    from promilia_data.inventory import indexed_bundles
    from promilia_data.source import ResourceSource
    paths = json.loads((Path(args.tables).parent / 'asset-paths.json').read_text(encoding='utf-8'))
    prefix = f'{navmesh.NAV_PREFIX}{art}/'
    files = {r['path'][len(prefix):]: r['bundle_id'] for r in paths[navmesh.NAV_PACKAGE].values()
             if (r.get('path') or '').startswith(prefix)}
    specs = {s['bundle_id']: s for s in indexed_bundles(Path(args.index), navmesh.NAV_PACKAGE, set(files.values()))}
    source = ResourceSource(apk=Path(args.apk) if args.apk else None, res=Path(args.res))

    def read(name):
        return source.bundle(navmesh.NAV_PACKAGE, specs[files[name]], max_bytes=256 * 1024 * 1024)[0]

    graph = navmesh.read_settings(read('graph_settings.bytes'))['graphs'][navmesh.MAIN_GRAPH]
    mesh = navmesh.decode_graph(graph, read('graph0_tile_offset.bytes'), read('graph0_tile.bytes'))
    return np.asarray(mesh['vertices'], np.float64).reshape(-1, 3), np.asarray(mesh['triangles']).reshape(-1, 3)


def raster(vertices, triangles, origin, shape):
    """
    Returns:
        dict: (row, column) -> heights of the grounds there
    """
    height, width = shape
    ground = defaultdict(list)
    for triangle in triangles:
        a, b, c = vertices[triangle]
        low = np.floor((np.minimum(np.minimum(a, b), c) - origin) / CELL).astype(int)
        high = np.floor((np.maximum(np.maximum(a, b), c) - origin) / CELL).astype(int)
        i0, i1, j0, j1 = max(low[2], 0), min(high[2], height - 1), max(low[0], 0), min(high[0], width - 1)
        area = (b[2] - c[2]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[2] - c[2])
        if i1 < i0 or j1 < j0 or abs(area) < 1e-9:
            continue
        column, row = np.meshgrid(np.arange(j0, j1 + 1), np.arange(i0, i1 + 1))
        x, z = origin[0] + (column + 0.5) * CELL, origin[2] + (row + 0.5) * CELL
        u = ((b[2] - c[2]) * (x - c[0]) + (c[0] - b[0]) * (z - c[2])) / area
        v = ((c[2] - a[2]) * (x - c[0]) + (a[0] - c[0]) * (z - c[2])) / area
        w = 1 - u - v
        inside = (u >= -1e-6) & (v >= -1e-6) & (w >= -1e-6)
        y = u * a[1] + v * b[1] + w * c[1]
        for i, j, h in zip(row[inside].tolist(), column[inside].tolist(), y[inside].tolist()):
            layers = ground[i, j]
            if all(abs(h - other) > LAYER for other in layers):
                layers.append(h)
    return ground


def nearest(ground, origin, place, reach=8):
    i, j = int((place[2] - origin[2]) / CELL), int((place[0] - origin[0]) / CELL)
    best = min(((math.hypot(di, dj) * CELL + abs(h - place[1]), (i + di, j + dj, h))
                for di in range(-reach, reach + 1) for dj in range(-reach, reach + 1)
                for h in ground.get((i + di, j + dj), ())), default=None)
    if best is None:
        raise ValueError(f'No ground at {place}')
    return best[1]


def ways(ground, goal, jump=False):
    """
    Args:
        jump (bool): If gaps are jumped. A thin wall is a gap of the mesh too, so only where no way is without it

    Returns:
        dict: (row, column, height) -> metres of the way from there to the goal, walls kept a metre away where there is
            room, a jump dearer than a walk
    """
    reach = int(JUMP / CELL) if jump else 1
    offsets = [(di, dj, math.hypot(di, dj) * CELL) for di in range(-reach, reach + 1) for dj in range(-reach, reach + 1)
               if 0 < math.hypot(di, dj) <= max(reach, 1.5)]
    offsets.sort(key=lambda o: o[2])

    def beside_wall(i, j):
        return any((i + di, j + dj) not in ground for di in (-1, 0, 1) for dj in (-1, 0, 1))

    done, best, heap = set(), {goal: 0.}, [(0., goal)]
    while heap:
        cost, node = heapq.heappop(heap)
        if node in done:
            continue
        done.add(node)
        i, j, h = node
        for di, dj, length in offsets:
            for other in ground.get((i + di, j + dj), ()):
                # Walked from `other` to `h`: the search goes backwards
                rise = h - other
                if max(abs(di), abs(dj)) == 1 and abs(rise) <= STEP:
                    step = length * (1.8 if beside_wall(i + di, j + dj) else 1)
                elif jump and -DOWN <= rise <= UP:
                    step = length * 1.5 + 4 + abs(rise) * 2
                else:
                    continue
                key = (i + di, j + dj, other)
                if cost + step < best.get(key, math.inf):
                    best[key] = cost + step
                    heapq.heappush(heap, (cost + step, key))
    return best


def scene_route(places, vertices, triangles):
    points = np.array(places)
    origin = np.floor(points.min(axis=0) - MARGIN)
    top = np.ceil(points.max(axis=0) + MARGIN)
    shape = int((top[2] - origin[2]) / CELL), int((top[0] - origin[0]) / CELL)
    ground = raster(vertices, triangles, origin, shape)
    arrays = {'origin': origin.astype(np.float32), 'cell': np.float32(CELL), 'places': points.astype(np.float32)}
    known = []
    for k, place in enumerate(places):
        for jump in (False, True):
            best = ways(ground, nearest(ground, origin, place), jump)
            start = best.get(nearest(ground, origin, places[k - 1])) if k else 0.
            if start is not None:
                break
        known.append(start is not None)
        limit = (start or 0.) + BEYOND
        dist, height = np.full(shape, NO_WAY, np.uint16), np.zeros(shape, np.int16)
        for (i, j, h), cost in best.items():
            value = round(cost * 10)
            if cost <= limit and value < dist[i, j]:
                dist[i, j] = value
                height[i, j] = round((h - origin[1]) * 100)
        arrays[f'dist{k}'], arrays[f'height{k}'] = dist, height
        length = 'not on the mesh' if start is None else f'{start:.1f} m' + (', with jumps' if jump else '')
        print(f'  way {k}: {length if k else "to the first place"}')
    arrays['known'] = np.array(known)
    return arrays


def npz(arrays):
    """
    Returns:
        bytes: The same for the same arrays, without the time of the run
    """
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, array in arrays.items():
            part = io.BytesIO()
            np.save(part, array)
            archive.writestr(zipfile.ZipInfo(f'{name}.npy', (1980, 1, 1, 0, 0, 0)), part.getvalue(),
                             zipfile.ZIP_DEFLATED, 9)
    return stream.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--data', required=True, help='AzurPromiliaData, for its reader of the client')
    parser.add_argument('--tables', required=True)
    parser.add_argument('--index', required=True)
    parser.add_argument('--res', required=True)
    parser.add_argument('--apk')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    tables = Tables(args.tables)
    scenes = scene_objects(tables)
    art = {r['id']: r['artScene'] for r in tables.rows('world_city')}
    index, files = {}, {}
    for dungeon, scene in sorted(match_scenes(tables, scenes).items()):
        places = scene_places(scenes[scene])
        if len(places) < 2:
            # One place: she stands in it when the fight begins
            continue
        index[str(dungeon)] = scene
        if scene not in files:
            print(f'{scene} {art[scene]}, {len(places)} places')
            files[scene] = npz(scene_route(places, *load_mesh(args, art[scene])))
    out = {OUT / f'{scene}.npz': data for scene, data in files.items()}
    out[OUT / 'index.json'] = (json.dumps(index, indent=0) + '\n').encode()
    changed = [path for path, data in out.items() if not path.exists() or path.read_bytes() != data]
    if args.check:
        print('changed:', [str(p) for p in changed])
        return 1 if changed else 0
    OUT.mkdir(parents=True, exist_ok=True)
    for path in changed:
        path.write_bytes(out[path])
        print(f'write {path} {len(out[path])}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
