"""
Soak test of the open-world walk: random teleport + walk tours over the explored part of a map.

    python -m dev_tools.nav_soak --minutes 25
    python -m dev_tools.nav_soak --minutes 25 --seed 3 --teleports 1000001,1000002 --regions 100001,100003,100004

Every tour teleports to a random activated landing and walks to a few targets of objects.json (gatherables,
chests) one after the other, each 20-120 m from the previous one, through the via points of the walk grid.
The tours are drawn from the seed before the run, the same seed gives the same tours whatever the walks do:
two runs with the same seed compare two versions of the walk (e.g. --no-roads, then with the roads).
Every failure is logged with a screenshot of the device (private: log/nav_soak/<run>/, the UID is on it).
A benchmark (--bench) starts every walk where World starts it (World.world_start, select.choose_start): on from
where the walk before ended, or a teleport to the landing that gets there sooner, a landing after a failed walk;
a target no start has a way to is 'unresolved', not walked, and counted apart from the failures.
At the end: walks, success rate, metres per minute, failure classes, as text and log/nav_soak/<run>/summary.json.
Run it while holding the device lock, with the production scheduler stopped.
"""
import argparse
import faulthandler
import json
import math
import os
import random
import sys
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATEGORIES = ('stone', 'ore', 'fruit', 'herb', 'crop', 'tree', 'flower', 'fibre', 'chest')
# Seconds without a walk or a teleport recorded before the run counts as hung
WATCHDOG = 600
# Device or game errors in a row (EmulatorNotRunningError, GameNotRunningError) before the run stops
DEVICE_DEAD = 2


def plan_kind(walk, a, b, radius=0., heights=None):
    """
    Returns:
        str: The status of the walk grid's plan from a to b (WalkGrid.plan): 'straight', 'mesh' (a way on the game's
            navigation mesh), 'grid' (A* on the walk grid, the mesh has none), 'no_route', 'search_limit',
            'endpoint_unknown'; 'none' without a walk grid
    """
    if walk is None:
        return 'none'
    return walk.plan(a, b, radius=radius, heights=heights).status


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--config', default='apc')
    parser.add_argument('--minutes', type=float, default=None, help='default 25, a benchmark runs to its end')
    parser.add_argument('--seed', type=int, default=None)
    parser.add_argument('--plane', type=int, default=100000)
    parser.add_argument('--teleports', default='', help='teleport ids to start from, default every one of the map')
    parser.add_argument('--regions', default='', help='region ids the targets may be in, default all')
    parser.add_argument('--targets', type=int, default=4, help='targets per tour')
    parser.add_argument('--out', default=os.path.join(ROOT, 'log', 'nav_soak'))
    parser.add_argument('--baseline', action='store_true',
                        help='the straight walk only: no walk grid via points, no detours, no mount')
    parser.add_argument('--no-roads', action='store_true',
                        help='the walk grid without its roads and object obstacles')
    parser.add_argument('--route', action='store_true',
                        help='walk the way of the route planner, over the roads where cheaper, as waypoints')
    parser.add_argument('--bench', default='',
                        help='walk the fixed tours of a benchmark file (dev_tools/nav_bench.py), every walk once')
    parser.add_argument('--chain', action='store_true',
                        help='bench with --walk-on: after a failed walk go on from where it stopped (before 12-03: '
                             'one failure handed its end to the next walks), default back to the landing of the tour')
    parser.add_argument('--walk-on', action='store_true',
                        help='bench: every walk from where the one before ended, no choice of the start (before '
                             '12-03 22:00)')
    parser.add_argument('--fresh', action='store_true',
                        help='nothing remembered by earlier runs (obstacles, walked cells), the run keeps its own')
    parser.add_argument('--no-mount', action='store_true',
                        help='every walk on foot (the dash on long legs)')
    parser.add_argument('--no-fly', action='store_true',
                        help='disable universal flying mount navigation (ground/mesh only, for A/B benchmarks)')
    parser.add_argument('--no-dash', action='store_true',
                        help='no dash on foot (before 12-04 18:00)')
    parser.add_argument('--tours', default='',
                        help='bench: these tours only, 1-based, e.g. 8,11')
    args = parser.parse_args()
    sys.path.insert(0, ROOT)
    import module  # noqa: F401
    from alasio.logger import logger
    from module.config.config_file import ConfigFile
    from tasks.base.page import page_main
    from tasks.map.control.waypoint import Waypoint
    from tasks.map.keywords import MapRegion, Teleport
    from tasks.map.route.objects import load_objects
    from tasks.map.route.planner import route_points
    from tasks.map.route.roads import load_roads
    from tasks.map.world.world import World
    from dev_tools.nav_bench import blocked_threshold

    class NavSoak(World):
        # World.nav_relocate: in the fog of war the big map tells where the player is

        def mount_set(self, ride):
            ok = super().mount_set(ride)
            if not ok and self.is_mount_available():
                # What the HUD shows when it does not take the tap
                screenshot(f'mount_{"on" if ride else "off"}_refused')
            return ok

    if args.no_roads:
        NavSoak.NAV_ROADS = False
    if args.baseline:
        NavSoak.NAV_GRID = False
        NavSoak.REPLAN_MAX = 0
        NavSoak.map_mount = False
    if args.no_mount:
        NavSoak.map_mount = False
    if args.no_fly:
        NavSoak.NAV_FLY = False
    if args.no_dash:
        NavSoak.NAV_DASH = False

    rng = random.Random(args.seed)
    run = time.strftime('%Y%m%d_%H%M%S')
    out = os.path.join(args.out, run)
    os.makedirs(out, exist_ok=True)
    self = NavSoak(args.config)
    self.device.disable_stuck_detection()
    # The teleports found locked by earlier runs of the config: a start choice leaves them out (read, not saved)
    self.world_teleports_load()
    if args.fresh:
        # What earlier runs remembered changes the plans: a fresh run starts from the walk grid alone
        self._learned_file = lambda plane: ConfigFile('fresh', f'walk_{plane}', folder=out)
        self._blocked_file = lambda plane: ConfigFile('fresh', f'nav_{plane}', folder=out)
    bench = None
    if args.bench:
        with open(args.bench, encoding='utf-8') as f:
            bench = json.load(f)
        if 'plane' in bench:
            args.plane = int(bench['plane'])
    # Indoors (no map on the minimap, the big map does not open) every teleport would fail: out through the homestead
    # first, as World does (12-04 14:55: a probe tapped the big map for an hour from indoors)
    self.ui_goto_main()
    self.device.screenshot()
    start_indoors = self.is_indoors()
    if start_indoors:
        logger.info('Soak: indoors at the start, out through the homestead')
        if not self.world_leave_indoors(args.plane):
            logger.error('Soak: indoors and no way out, stop')
            return

    teleports = [t for t in Teleport.instances.values()
                 if t.arrival_plane_id == args.plane and t.landing and not t.is_gate]
    if args.teleports:
        wanted = {int(v) for v in args.teleports.split(',')}
        teleports = [t for t in teleports if t.id in wanted]
    regions = {int(v) for v in args.regions.split(',')} if args.regions else None
    objects = load_objects(args.plane)
    heights = {('node', t.id): float(t.height) for t in Teleport.instances.values() if t.height}
    candidates = []
    for category in CATEGORIES:
        for row in objects.rows(category):
            x, z, y, ident = row[0], row[1], row[2], row[3]
            heights[(category, ident)] = float(y)
            if regions is not None:
                region = MapRegion.at(args.plane, x, z)
                if region is None or region.id not in regions:
                    continue
            if self.nav_gate_at(args.plane, (x, z)) is not None:
                # A region closed to the walks until its quests are done (迹影崖谷: an air wall, poison)
                continue
            candidates.append((category, ident, (x, z)))
    logger.info(f'Soak: {len(teleports)} teleports, {len(candidates)} targets')

    # The tours, drawn before the run: a landing (never the one of the tour before, the character's own
    # arrow covers the node on the big map) and a chain of targets, each 20-120 m from the one before.
    # A benchmark brings its own tours
    plan = []
    last_teleport = None
    if bench is not None:
        only = {int(v) for v in args.tours.split(',')} if args.tours else None
        for number, tour in enumerate(bench['tours'], start=1):
            if only is not None and number not in only:
                continue
            teleport = Teleport.find(tour['teleport'])
            if teleport not in teleports:
                teleports.append(teleport)
            plan.append((teleport, [(w['category'], w['object'], tuple(w['target'])) for w in tour['walks']]))
    for _ in range(0 if args.bench else 200):
        teleport = rng.choice([t for t in teleports if t.id != last_teleport] or teleports)
        last_teleport = teleport.id
        chain = []
        here = teleport.landing
        for _ in range(args.targets):
            options = [c for c in candidates if 20 <= math.dist(here, c[2]) <= 120]
            if not options:
                break
            chain.append(rng.choice(options))
            here = chain[-1][2]
        plan.append((teleport, chain))

    # A walk that hangs (12-03 07:17 bench: no line for 17 min, every thread in a futex wait after a big map
    # read) dumps the stacks of all threads into the log and ends the run, walks.jsonl keeps what was walked
    faulthandler.enable()
    faulthandler.dump_traceback_later(WATCHDOG, exit=True)

    walks = []
    failures = []
    start = time.time()
    minutes = args.minutes if args.minutes is not None else (1e6 if args.bench else 25.)
    deadline = start + minutes * 60
    tours = 0
    failed = {}

    def screenshot(name):
        file = os.path.join(out, f'{len(walks):03d}_{name}.png')
        try:
            import cv2
            cv2.imwrite(file, cv2.cvtColor(self.device.image, cv2.COLOR_RGB2BGR))
        except Exception as e:
            logger.warning(f'Screenshot failed: {e}')
            return ''
        return file

    def record(**kwargs):
        faulthandler.dump_traceback_later(WATCHDOG, exit=True)
        walks.append(kwargs)
        with open(os.path.join(out, 'walks.jsonl'), 'a', encoding='utf-8') as f:
            f.write(json.dumps(kwargs, ensure_ascii=False) + '\n')

    # Errors of a dead device or game in a row: the run stops after DEVICE_DEAD of them (12-03 11:14 the
    # container died, the soak went on tour after tour); production restarts the device and the game
    dead = [0]

    def device_error(e):
        if type(e).__name__ in ('EmulatorNotRunningError', 'GameNotRunningError', 'RequestHumanTakeover'):
            dead[0] += 1
        else:
            dead[0] = 0

    for teleport, chain in plan:
        if time.time() >= deadline or dead[0] >= DEVICE_DEAD:
            if dead[0] >= DEVICE_DEAD:
                logger.error(f'Soak: {dead[0]} device errors in a row, stop')
            break
        if teleport not in teleports:
            continue
        tours += 1
        logger.hr(f'Soak tour {tours}: {teleport.cn}', level=1)
        t0 = time.time()
        try:
            self.device.screenshot()
            ok = self.teleport(teleport)
        except Exception as e:
            logger.error(f'Teleport raised {type(e).__name__}: {e}')
            device_error(e)
            ok = False
        if not ok:
            file = screenshot('teleport_failed')
            record(kind='teleport', teleport=teleport.id, result='teleport_failed', seconds=time.time() - t0,
                   screenshot=file)
            # Twice: the first one may be the landing the character stood on, its arrow covers the node
            failed[teleport.id] = failed.get(teleport.id, 0) + 1
            if teleport in self.teleport_locked and failed[teleport.id] >= 2:
                teleports.remove(teleport)
            continue
        record(kind='teleport', teleport=teleport.id, result='ok', seconds=round(time.time() - t0, 1))
        dead[0] = 0
        self.map_init(args.plane, position=teleport.landing)
        self.nav_height_set(teleport.landing_height, teleport.landing)
        here = teleport.landing
        # A failed walk before: the next one starts at a landing if one has a way there, as World does
        trapped = False
        for category, ident, target in chain:
            if time.time() >= deadline:
                break
            blocked = blocked_threshold(category) if args.bench else 3.5
            target_height = heights.get((category, ident))
            start_kind, start_teleport = 'walk', None
            if args.bench and not args.walk_on:
                t0 = time.time()
                try:
                    self.ui_ensure(page_main)
                    choice = self.world_start(args.plane, target, self.minimap.position, radius=blocked,
                                              landing=trapped, height=target_height)
                except Exception as e:
                    logger.error(f'Start raised {type(e).__name__}: {e}')
                    logger.error(traceback.format_exc())
                    device_error(e)
                    break
                trapped = False
                if choice is not None:
                    start_kind = choice.kind
                if start_kind == 'teleport':
                    start_teleport = choice.teleport.id
                    record(kind='teleport', teleport=start_teleport, result='ok', reason='start',
                           seconds=round(time.time() - t0, 1))
                    here = choice.teleport.landing
                if start_kind == 'unresolved':
                    entry = dict(kind='walk', tour=tours, teleport=teleport.id, category=category, object=ident,
                                 start_kind='unresolved', start=[round(v, 1) for v in here], target=list(target),
                                 straight=round(math.dist(here, target), 1), result='unresolved', stats={},
                                 reach=self.nav_reaches(here, target, args.plane, metres=blocked),
                                 reach_landing=self.nav_reaches(teleport.landing, target, args.plane, metres=blocked),
                                 seconds=round(time.time() - t0, 1), final=None, error=None)
                    record(**entry)
                    logger.info(f'Soak walk: {entry}')
                    continue
            straight = math.dist(here, target)
            stats_before = dict(self.nav_stats)
            t0 = time.time()
            road = None
            walk_heights = (self.nav_height_here(here), target_height) if target_height is not None else None
            plan = plan_kind(self.nav_walk(args.plane), here, target, radius=blocked, heights=walk_heights)
            # Whether the game's mesh has a way there at all, one-way drops only downhill: from where the walk
            # starts, and from the landing of the tour
            reach = self.nav_reaches(here, target, args.plane, metres=blocked)
            reach_landing = self.nav_reaches(teleport.landing, target, args.plane, metres=blocked)
            try:
                self.ui_ensure(page_main)
                waypoints = [Waypoint(target, threshold=2., blocked_threshold=blocked, height=target_height)]
                if args.route:
                    way = route_points(self.nav_walk(args.plane), load_roads(args.plane), here, target)
                    road = round(way.road, 1)
                    waypoints = [Waypoint(tuple(p)) for p in way.points[:-1]] + waypoints
                result = self.goto(*waypoints)
                final = self.minimap.position
                outcome = result[-1] if result else 'none'
            except Exception as e:
                logger.error(f'Goto raised {type(e).__name__}: {e}')
                logger.error(traceback.format_exc())
                device_error(e)
                final, outcome = None, f'error:{type(e).__name__}'
            else:
                dead[0] = 0
            seconds = time.time() - t0
            error = math.dist(final, target) if final is not None else None
            stats = {k: v - stats_before.get(k, 0) for k, v in self.nav_stats.items() if v - stats_before.get(k, 0)}
            entry = dict(kind='walk', tour=tours, teleport=teleport.id, category=category, object=ident, stats=stats,
                         start_kind=start_kind, start_teleport=start_teleport,
                         road=road, plan=plan, reach=reach, reach_landing=reach_landing,
                         start=[round(v, 1) for v in here], target=list(target), straight=round(straight, 1),
                         result=outcome, seconds=round(seconds, 1),
                         final=[round(v, 1) for v in final] if final else None,
                         error=round(error, 2) if error is not None else None)
            if outcome != 'arrive':
                entry['screenshot'] = screenshot(outcome.replace(':', '_'))
                failures.append(entry)
            record(**entry)
            logger.info(f'Soak walk: {entry}')
            if final is None or outcome.startswith('error'):
                break
            stuck_here = outcome != 'arrive' and (math.dist(here, final) < 3 or stats.get('trapped'))
            if args.bench and not args.walk_on:
                # The start of the next walk is chosen, a landing first after this failure
                trapped = outcome != 'arrive'
            elif args.bench and outcome != 'arrive' and (stuck_here or not args.chain):
                # A benchmark walks the rest of the tour from the landing again, as World starts again at the landing
                # of a leg after a stuck stop; --chain: only when it did not get away from where it stood (one
                # failure then handed its end to the next walks, 12-03 14:29 four walks after one)
                logger.info('Bench: failed, back to the landing')
                if not self.teleport(teleport):
                    break
                self.map_init(args.plane, position=teleport.landing)
                self.nav_height_set(teleport.landing_height, teleport.landing)
                final = teleport.landing
            elif stuck_here:
                # Did not get away from where it stood, or caught where it moves in no direction: teleport out
                logger.info('Soak: stuck where it stands, next tour')
                break
            here = final

    # Summary
    walk_entries = [w for w in walks if w.get('kind') == 'walk']
    arrived = [w for w in walk_entries if w['result'] == 'arrive']
    unresolved = [w for w in walk_entries if w['result'] == 'unresolved']
    walked = [w for w in walk_entries if w['result'] != 'unresolved']
    classes = {}
    for w in walked:
        if w['result'] != 'arrive':
            near = w['error'] is not None and w['error'] <= 5
            result = 'trapped' if w['stats'].get('trapped') else w['result']
            key = f'{result}_{"near" if near else "far"}'
            classes[key] = classes.get(key, 0) + 1
    teleport_entries = [w for w in walks if w.get('kind') == 'teleport']
    walking = sum(w['seconds'] for w in walked)
    elapsed = time.time() - start
    summary = dict(
        run=run, baseline=args.baseline, roads=not args.no_roads, route=args.route, seed=args.seed,
        bench=os.path.basename(args.bench) if args.bench else None, fresh=args.fresh, chain=args.chain,
        mount=not args.no_mount and not args.baseline, dash=not args.no_dash, start_indoors=start_indoors,
        dashes=sum(w['stats'].get('dash', 0) for w in walk_entries),
        arrived_within_3_5=sum(1 for w in arrived if w['error'] is not None and w['error'] <= 3.5),
        minutes=round(elapsed / 60, 1), tours=tours,
        teleports=len(teleport_entries),
        teleports_failed=sum(1 for w in teleport_entries if w['result'] != 'ok'),
        walks=len(walk_entries), arrived=len(arrived),
        # Counted apart: targets no start had a way to, not walked; success is of the walks walked
        unresolved=len(unresolved), walked=len(walked),
        success=round(len(arrived) / len(walked), 3) if walked else None,
        success_of_all=round(len(arrived) / len(walk_entries), 3) if walk_entries else None,
        starts={kind: [sum(1 for w in walked if w.get('start_kind') == kind),
                       sum(1 for w in arrived if w.get('start_kind') == kind)]
                for kind in sorted({w.get('start_kind') for w in walked if w.get('start_kind')})},
        start_teleports=sum(1 for w in teleport_entries if w.get('reason') == 'start'),
        metres=round(sum(w['straight'] for w in arrived), 1),
        metres_per_walk_minute=round(sum(w['straight'] for w in arrived) / (walking / 60), 1) if walking else None,
        metres_per_minute=round(sum(w['straight'] for w in arrived) / (elapsed / 60), 1) if elapsed else None,
        error_mean=round(sum(w['error'] for w in arrived if w['error'] is not None) / len(arrived), 2)
        if arrived else None,
        failures=classes,
        plans={kind: [sum(1 for w in walked if w.get('plan') == kind),
                      sum(1 for w in arrived if w.get('plan') == kind)]
               for kind in sorted({w.get('plan') for w in walked if w.get('plan')})},
        # [walks, arrived] by whether the mesh has a way from the landing / from the start: True, False, None (off)
        reach_landing={str(v): [sum(1 for w in walk_entries if w.get('reach_landing') is v),
                                sum(1 for w in arrived if w.get('reach_landing') is v)] for v in (True, False, None)},
        reach_start={str(v): [sum(1 for w in walk_entries if w.get('reach') is v),
                              sum(1 for w in arrived if w.get('reach') is v)] for v in (True, False, None)},
        nav_stats=dict(self.nav_stats),
    )
    faulthandler.cancel_dump_traceback_later()
    with open(os.path.join(out, 'summary.json'), 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    print('SOAK', json.dumps(summary, ensure_ascii=False))
    for entry in failures:
        print('FAIL', json.dumps(entry, ensure_ascii=False))


if __name__ == '__main__':
    main()
