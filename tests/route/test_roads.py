"""
Roads: the network of the game's walking paths, routes over it, and the generator, on hand-made data and on the
generated networks.
"""
import math

import numpy as np

from dev_tools.route_extract import build_roads, road_parts
from tasks.map.keywords import Teleport
from tasks.map.route.planner import plan_route, route_points
from tasks.map.route.roads import ATTACH_M, OFFROAD, RoadNetwork, load_roads, simplify
from tasks.map.route.target import select_targets
from tasks.map.route.walk import BLOCKED, LAND, ROAD, WalkGrid, load_walk


def open_grid(size=100, cell=4.):
    """A 400 m square of land, origin (-200, 200)"""
    return WalkGrid(np.full((size, size), LAND, dtype=np.uint8), cell, (-200., 200.))


def test_route_over_roads():
    # An L-shaped road: west to east along z = 0, then north along x = 100
    nodes = [[x, 0., 0.] for x in range(-100, 101, 10)] + [[100., z, 0.] for z in range(10, 101, 10)]
    edges = [[k, k + 1] for k in range(len(nodes) - 1)]
    roads = RoadNetwork(nodes, edges, plane=1)
    walk = open_grid()
    # From the west end of the road to the end of its north arm: the corner stays, the straight parts go
    route = roads.route(walk, (-105., 5.), (105., 95.))
    assert route.points[-1] == (105., 95.) and (100., 0.) in route.points and len(route.points) <= 4
    assert math.isclose(route.road, 290.) and all(end < 10 for end in route.ends)
    assert math.isclose(route.cost, 290. + OFFROAD * sum(route.ends))
    # Cheaper than walking straight across because off-road metres cost OFFROAD
    assert route.cost < OFFROAD * math.dist((-105., 5.), (105., 95.))
    # Farther than ATTACH_M from every node: no way to the roads
    idx, cost = roads.attach(walk, [(-100., 199.)])
    assert idx[0][0] == -1 and np.isinf(cost[0][0]) and math.dist((-100., 199.), (-100., 0.)) > ATTACH_M


def test_attach_needs_clear_lines():
    # A road from 10 m north of the point to 15 m south of it, its north end behind a wall
    nodes = [[2., 10., 0.], [2., -15., 0.]]
    roads = RoadNetwork(nodes, [[0, 1]], plane=1)
    walk = open_grid()
    i, j = walk.cell_of(2., 6.)
    walk.classes[j, i - 1:i + 2] = BLOCKED
    walk._cost = None
    idx, cost = roads.attach(walk, [(2., 0.)])
    assert idx[0].tolist()[:2] == [1, -1] and math.isclose(cost[0][0], 15.)


def test_bridges_cost_offroad():
    # Two roads 30 m apart, joined by a bridge: going over it costs OFFROAD per metre
    nodes = [[0., 0., 0.], [50., 0., 0.], [80., 0., 0.], [130., 0., 0.]]
    roads = RoadNetwork(nodes, [[0, 1], [2, 3]], bridges=[[1, 2]], plane=1)
    assert math.isclose(roads.node_dist(0, 3), 100. + OFFROAD * 30., rel_tol=1e-5)
    route = roads.route(open_grid(), (0., 1.), (130., 1.))
    assert math.isclose(route.road, 100.) and math.isclose(route.bridges, 30.)
    assert math.isclose(roads.metres, 100.)


def test_simplify():
    points = [(0., 0.), (10., 0.5), (20., 0.), (20., 10.), (20., 20.)]
    assert simplify(points) == [(0., 0.), (20., 0.), (20., 20.)]
    # A point is kept where the shortcut would cross a blocked cell
    walk = open_grid()
    i, j = walk.cell_of(10., 0.)
    walk.classes[j, i] = BLOCKED
    walk._cost = None
    assert (10., 0.5) in simplify(points, walk)


def path(ident, points, users=('ai:bevtree_npc_move',), plane=1):
    return {'id': str(ident), 'plane': plane, 'points': [[x, 0., z] for x, z in points], 'users': list(users)}


def test_build_roads():
    walk = open_grid()
    records = [
        path(1, [(0., 0.), (10., 0.), (20., 0.)]),
        # Meets the first one 5 m north of its end: joined
        path(2, [(20., 5.), (30., 5.), (40., 5.)]),
        # Flying patrols and spawn position lists are not roads
        path(3, [(0., 50.), (10., 50.)], users=('ai:bevtree_common_pathnode_patrol_air',)),
        path(4, [(0., 80.), (10., 80.)], users=('object:randomBornPos',)),
        # A step of 60 m is a jump, the rest of the path stays; the part 60 m away is bridged
        path(5, [(-100., -100.), (-90., -100.), (-30., -100.), (-20., -100.)]),
        path(6, [(5., 5.)], plane=2),
    ]
    roads = build_roads(records, 1, walk, walk)
    stats = roads['stats']
    # Joined where they meet: a node to the nearest node of the other path, the end of the first 5 m from the second
    assert (stats['paths'], stats['dropped']['long'], stats['joins']) == (3, 1, 1)
    assert len(roads['nodes']) == 10
    # The 60 m gap of the fifth path is bridged; its 100 m to the others is more than ROAD_BRIDGE_M
    assert stats['parts'] == [6, 2, 2] and stats['parts_bridged'] == [6, 4] and len(roads['bridges']) == 1
    assert road_parts(10, [tuple(e) for e in roads['edges']]) == stats['parts']


def test_generated_roads():
    roads = load_roads(100000)
    assert len(roads.nodes) > 500 and roads.metres > 10000
    walk = load_walk(100000)
    # The roads are ROAD cells of the walk grid
    i, j = walk.cell_of(*roads.nodes[0])
    assert walk.classes[j, i] == ROAD
    # From 狼嚎平原·星脉节点 to a 岚灵花 behind a 灌木: over the roads, every line clear
    landing = Teleport.find(1000001).landing
    route = route_points(walk, roads, landing, (-199.0, -708.9))
    assert route.road > 50 and max(route.ends) < ATTACH_M
    here = landing
    for point in route.points:
        assert not walk.line(here, point).is_blocked
        here = point


def test_plan_on_roads(planner_clock):
    teleports = [Teleport.find(i) for i in (1000001, 1000002, 1000004, 1000011, 1000013)]
    copper = select_targets(100000, items=['风铜矿'])
    plan = plan_route(copper, teleports, plane=100000)
    stats = plan.stats()
    assert 0.05 < stats['road_share'] < 0.5 and stats['road_end_m'][0] < 30
    without = plan_route(copper, teleports, plane=100000, roads=False).stats()
    assert without['road_share'] == 0 and stats['metres'] < without['metres'] * 1.25


def test_attach_per_walk_grid():
    # The same point joins the roads differently on a grid with an obstacle found by a stuck walk
    roads = RoadNetwork([[2., 10., 0.], [2., -15., 0.]], [[0, 1]], plane=1)
    free, walled = open_grid(), open_grid()
    i, j = walled.cell_of(2., 6.)
    walled.classes[j, i - 1:i + 2] = BLOCKED
    walled._cost = None
    assert roads.attach(free, [(2., 0.)])[0][0].tolist()[:2] == [0, 1]
    assert roads.attach(walled, [(2., 0.)])[0][0].tolist()[:2] == [1, -1]
    assert roads.attach(free, [(2., 0.)])[0][0].tolist()[:2] == [0, 1]
