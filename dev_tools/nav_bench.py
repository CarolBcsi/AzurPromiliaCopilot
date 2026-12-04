"""
A fixed benchmark of open-world walks for nav_soak --bench: tours from activated landings to objects of
objects.json that a walk can reach, written once to a JSON file so every version walks the same list.

    python -m dev_tools.nav_bench dev_tools/nav_bench_100000.json --seed 11
    python -m dev_tools.nav_soak --bench dev_tools/nav_bench_100000.json

Reachable here means: in an explored region, not on a blocked or water cell of the walk grid, and within
ROAD_NEAR metres of the game's walking paths or LANDING_NEAR metres of a landing. Each tour starts at a landing
and goes through TARGETS objects, each STEP metres from the one before and all within TOUR_RADIUS of the
landing, so a walk after a failure can start at the landing again.
"""
import argparse
import json
import math
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATEGORIES = ('stone', 'ore', 'fruit', 'herb', 'crop', 'tree', 'flower', 'fibre', 'chest')
# Big objects: the character stops at their side, a stall this close is an arrival
BIG = ('stone', 'ore', 'tree')
BLOCKED_BIG = 5.
BLOCKED_SMALL = 3.5
# Teleport nodes (--nodes, what Explore walks to): their 激活星脉节点 row shows within 6 m (WorldInteraction 31)
BLOCKED_NODE = 6.
ROAD_NEAR = 12.
LANDING_NEAR = 60.
STEP = (25., 100.)
TOUR_RADIUS = 150.


def blocked_threshold(category):
    """
    Returns:
        float: Metres from the object within which a stall counts as arrived
    """
    if category == 'node':
        return BLOCKED_NODE
    return BLOCKED_BIG if category in BIG else BLOCKED_SMALL


def make_bench(plane, teleports, regions, tours_per_landing=2, targets=5, seed=0, nodes=False):
    """
    Returns:
        dict: {'plane', 'seed', 'tours': [{'teleport', 'landing', 'walks': [{'category', 'object', 'target'}]}]}
    """
    import numpy as np

    from tasks.map.keywords import MapPlane, MapRegion, Teleport
    from tasks.map.route.objects import load_objects
    from tasks.map.route.roads import load_roads
    from tasks.map.route.walk import BLOCKED, WATER, load_walk

    rng = random.Random(seed)
    walk = load_walk(plane)
    roads = load_roads(plane)
    landings = {t: Teleport.find(t).landing for t in teleports}
    candidates = []
    if nodes:
        # The teleport nodes of the plane, where Explore walks to activate them
        for t in Teleport.instances.values():
            if t.plane_id == MapPlane.find(plane).id and t.position and not t.is_gate:
                candidates.append(('node', t.id, (round(t.position[0], 2), round(t.position[1], 2))))
    for category in CATEGORIES:
        for row in load_objects(plane).rows(category):
            x, z, ident = float(row[0]), float(row[1]), int(row[3])
            region = MapRegion.at(plane, x, z)
            if region is None or region.id not in regions:
                continue
            i, j = walk.cell_of(x, z)
            if not walk.contains(i, j) or walk.classes[j, i] in (BLOCKED, WATER):
                continue
            road = float(np.min(np.hypot(roads.nodes[:, 0] - x, roads.nodes[:, 1] - z)))
            landing = min(math.dist((x, z), p) for p in landings.values())
            if road <= ROAD_NEAR or landing <= LANDING_NEAR:
                candidates.append((category, ident, (round(x, 2), round(z, 2))))
    used = set()
    tours = []
    for teleport, landing in landings.items():
        near = [c for c in candidates if math.dist(c[2], landing) <= TOUR_RADIUS]
        for _ in range(tours_per_landing):
            here, walks = landing, []
            for _ in range(targets):
                options = [c for c in near if c[1] not in used and STEP[0] <= math.dist(here, c[2]) <= STEP[1]]
                if not options:
                    break
                # Every category as likely, then an object of it
                category = rng.choice(sorted({c[0] for c in options}))
                category, ident, target = rng.choice([c for c in options if c[0] == category])
                used.add(ident)
                walks.append(dict(category=category, object=ident, target=list(target)))
                here = target
            if walks:
                tours.append(dict(teleport=teleport, landing=list(landing), walks=walks))
    rng.shuffle(tours)
    return dict(plane=plane, seed=seed, tours=tours)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('file')
    parser.add_argument('--plane', type=int, default=100000)
    parser.add_argument('--teleports', default='1000001,1000002,1000004,1000011,1000012,1000013',
                        help='activated teleports of the account')
    parser.add_argument('--regions', default='100001,100003,100004', help='explored regions')
    parser.add_argument('--tours', type=int, default=2, help='tours per landing')
    parser.add_argument('--targets', type=int, default=5, help='walks per tour')
    parser.add_argument('--seed', type=int, default=11)
    parser.add_argument('--nodes', action='store_true', help='the teleport nodes as targets too (Explore)')
    args = parser.parse_args()
    sys.path.insert(0, ROOT)
    import module  # noqa: F401

    bench = make_bench(args.plane, [int(v) for v in args.teleports.split(',')],
                       {int(v) for v in args.regions.split(',')}, args.tours, args.targets, args.seed, args.nodes)
    with open(args.file, 'w', encoding='utf-8') as f:
        json.dump(bench, f, ensure_ascii=False, indent=1)
    walks = sum(len(t['walks']) for t in bench['tours'])
    print(f'{len(bench["tours"])} tours, {walks} walks -> {args.file}')


if __name__ == '__main__':
    main()
