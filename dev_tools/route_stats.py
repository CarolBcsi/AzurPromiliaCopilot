"""
Statistics and plots of the route planner on the real data (`python -m dev_tools.route_extract stats`).

Plots go to --out, a private folder: they are drawn on the game's map textures and stay out of the repo.
"""
import json
import math
import os
import time

import cv2
import numpy as np

from dev_tools.keyword_extract import Data

# Selections of the statistics: (plane, name, select_targets kwargs)
SELECTIONS = (
    (100000, 'chest', dict(categories=['chest'])),
    (100000, 'astraxiom', dict(categories=['astraxiom'])),
    (100000, 'copper', dict(items=['风铜矿'])),
    (100000, 'building_materials', dict(item_categories=['建材'])),
    (100000, 'flowers', dict(item_categories=['花卉'])),
    (101000, 'astraxiom', dict(categories=['astraxiom'])),
    (101000, 'berries', dict(item_categories=['浆果'])),
    (101000, 'crops', dict(item_categories=['食材'])),
)
PALETTE = [(230, 25, 75), (60, 180, 75), (255, 225, 25), (0, 130, 200), (245, 130, 48), (145, 30, 180),
           (70, 240, 240), (240, 50, 230), (210, 245, 60), (250, 190, 212), (0, 128, 128), (220, 190, 255)]


def game_paths(tables, scene, max_length=60.):
    """Segments of world_path_node of a scene, (a, b) in metres"""
    with open(os.path.join(tables, 'world_path_node.json'), encoding='utf-8') as f:
        rows = json.load(f)['rows']
    segments = []
    for row in rows:
        if row['sceneId'] != scene:
            continue
        points = [tuple(map(float, p.split('#'))) for p in row['pathNode'].split('|') if p]
        for a, b in zip(points, points[1:]):
            if 0 < math.hypot(b[0] - a[0], b[2] - a[2]) <= max_length:
                segments.append(((a[0], a[2]), (b[0], b[2])))
    return segments


def check_walk(walk, segments, objects):
    """How the walk grid treats the game's own paths and the objects (positives: they are walkable)"""
    out = {'game_path_segments': len(segments)}
    if segments:
        lines = [walk.line(a, b) for a, b in segments]
        out['game_paths_blocked'] = round(float(np.mean([line.is_blocked for line in lines])), 4)
        out['game_paths_water'] = round(float(np.mean([line.water > 0 for line in lines])), 4)
        out['game_paths_steep'] = round(float(np.mean([line.steep > 0 for line in lines])), 4)
        out['game_paths_straight'] = round(float(np.mean([line.is_straight for line in lines])), 4)
        # Detour of an A* path between the ends of a game path segment, against its straight length
        rng = np.random.default_rng(1)
        pick = rng.choice(len(segments), size=min(200, len(segments)), replace=False)
        ratios = []
        for k in pick:
            a, b = segments[k]
            via = walk.plan(a, b).points
            if not via:
                continue
            length, here = 0., a
            for point in via:
                length += math.hypot(point[0] - here[0], point[1] - here[1])
                here = point
            ratios.append(length / max(math.hypot(b[0] - a[0], b[1] - a[1]), 1e-6))
        out['game_paths_detour_ratio_p95'] = round(float(np.percentile(ratios, 95)), 3)
    return out


def world_image(data, plane):
    """Overview texture of a plane, world-aligned, about 1024 px"""
    from dev_tools.route_extract import Grid, Source
    source = Source(data)
    texture, _, scale = source.texture(plane, 1024 / plane.texture_size[0])
    grid = Grid(plane, cell=plane.scene_size[0] / 1024)
    return grid.sample(texture, scale), grid


def plot(data, plane, plan, walk, file):
    image, grid = world_image(data, plane)
    image = np.ascontiguousarray(image)

    def px(point):
        return (int((point[0] - grid.origin[0]) / grid.cell), int((grid.origin[1] - point[1]) / grid.cell))

    overlay = image.copy()
    blocked = cv2.resize((walk.classes == 0).astype(np.uint8), (image.shape[1], image.shape[0]),
                         interpolation=cv2.INTER_NEAREST) > 0
    overlay[blocked] = (overlay[blocked] * 0.35).astype(np.uint8)
    for k, leg in enumerate(plan.legs):
        color = PALETTE[k % len(PALETTE)]
        here = leg.start
        cv2.drawMarker(overlay, px(here), (255, 255, 255), cv2.MARKER_STAR, 14, 2)
        for stop in leg.stops:
            cv2.line(overlay, px(here), px(stop.position), color, 2 if not stop.is_via else 1, cv2.LINE_AA)
            if stop.is_via:
                cv2.circle(overlay, px(stop.position), 2, (255, 255, 255), -1)
            else:
                cv2.circle(overlay, px(stop.position), 4, color, -1)
                cv2.circle(overlay, px(stop.position), 4, (0, 0, 0), 1)
            here = stop.position
    stats = plan.stats()
    text = f"{plane.id} {stats['targets']} targets, {stats['legs']} legs, {stats['metres_per_target']} m/target"
    cv2.putText(overlay, text, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2, cv2.LINE_AA)
    cv2.imwrite(file, cv2.cvtColor(overlay, cv2.COLOR_RGB2BGR))


def run_stats(args):
    import module  # noqa: F401
    from tasks.map.keywords import MapPlane, Teleport
    from tasks.map.route.objects import load_objects
    from tasks.map.route.planner import plan_route
    from tasks.map.route.target import select_targets
    from tasks.map.route.walk import load_walk
    data = Data(args.data)
    teleports = list(Teleport.instances.values())
    report = {'walk': {}, 'routes': []}
    for ident in sorted({s[0] for s in SELECTIONS}):
        plane = MapPlane.find(ident)
        walk = load_walk(ident)
        segments = game_paths(args.tables, plane.scene) if args.tables else []
        report['walk'][ident] = check_walk(walk, segments, load_objects(ident))
        print(ident, report['walk'][ident])
    for ident, name, selection in SELECTIONS:
        plane = MapPlane.find(ident)
        targets = select_targets(ident, **selection)
        started = time.time()
        plan = plan_route(targets, teleports)
        straight = plan_route(targets, teleports, detours=False)
        stats = plan.stats()
        stats.update(name=name, straight_metres=round(straight.length), seconds=round(time.time() - started, 2))
        report['routes'].append(stats)
        print(stats)
        if args.out:
            os.makedirs(args.out, exist_ok=True)
            plot(data, plane, plan, load_walk(ident), os.path.join(args.out, f'route_{ident}_{name}.png'))
    if args.out:
        with open(os.path.join(args.out, 'route_stats.json'), 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    return 0
