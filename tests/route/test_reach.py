"""
Directed reachability and explicit plan results (tasks/map/route: navmesh.reaches / route, walk.plan, select,
planner's directed costs) on synthetic meshes and grids: a one-way drop, a search box too small for a U-shaped way, a
bridge over the ground, a disconnected grid, the start chosen among landings, and costs that differ by direction.
"""
from collections import deque

import numpy as np

import tasks.map.route.navmesh as navmesh
from tasks.map.route.navmesh import NavMesh, strong_components
from tasks.map.route.planner import distance_matrix, order_tour
from tasks.map.route.select import choose_start
from tasks.map.route.walk import BLOCKED, LAND, WalkGrid
from tests.route.test_navmesh import square_mesh


def bfs(starts, links, n, a):
    seen, queue = {a}, deque([a])
    while queue:
        t = queue.popleft()
        for k in range(starts[t], starts[t + 1]):
            if links[k] not in seen:
                seen.add(links[k])
                queue.append(links[k])
    return seen


def test_strong_components_against_search():
    # 0 <-> 1 -> 2 <-> 3, 3 -> 4, 4 -> 2 (a cycle 2-3-4), 5 alone
    edges = {0: [1], 1: [0, 2], 2: [3], 3: [2, 4], 4: [2], 5: []}
    starts = np.cumsum([0] + [len(edges[k]) for k in range(6)])
    links = [u for k in range(6) for u in edges[k]]
    comp, cs, cl = strong_components(starts, links, 6)
    assert comp[0] == comp[1] and comp[2] == comp[3] == comp[4] and len(set(comp.tolist())) == 3
    # reachability over the components agrees with a plain search from every node
    for a in range(6):
        found = {int(comp[a])}
        stack = [int(comp[a])]
        while stack:
            c = stack.pop()
            for k in range(cs[c], cs[c + 1]):
                if int(cl[k]) not in found:
                    found.add(int(cl[k]))
                    stack.append(int(cl[k]))
        assert {b for b in range(6) if int(comp[b]) in found} == bfs(starts, links, 6, a)


def drop_mesh():
    """Two strips of squares, x 0..8 at z 0..2 and x 0..8 at z 10..12, a one-way drop from the upper to the lower"""
    mesh = square_mesh([(x, 0) for x in range(0, 8, 2)] + [(x, 10) for x in range(0, 8, 2)])
    return NavMesh(mesh.vertices, mesh.triangles, mesh.tags, np.asarray(mesh._starts), np.asarray(mesh._links),
                   player_src=[mesh.locate((1., 11.))], player_dst=[mesh.locate((1., 1.))],
                   player_points=[[1., 10.5, 4., 1., 1.5, 0.]], player_kind=[3])


def test_reaches_one_way():
    mesh = drop_mesh()
    assert mesh.reaches((7., 11.), (7., 1.)) is True
    assert mesh.reaches((7., 1.), (7., 11.)) is False
    assert mesh.reaches((7., 1.), (50., 50.)) is None
    down = mesh.route((7., 11.), (7., 1.))
    assert down.status == 'mesh' and any(getattr(p, 'kind', None) == 'drop' for p in down.points)
    assert mesh.route((7., 1.), (7., 11.))[1:] == ('no_route', 'graph')
    assert mesh.route((7., 1.), (50., 50.)).status == 'endpoint_unknown'
    # a goal region: 1.5 m from the strip's end, reached with radius 2, the way ends on the mesh
    off = (9.5, 1.)
    assert mesh.reaches((1., 1.), off) is None or mesh.reaches((1., 1.), off) is True
    region = mesh.route((1., 1.), off, radius=2.)
    assert region.status == 'mesh' and region.points[-1] == (8.0, 1.0)


def test_search_limit_is_not_a_missing_way(monkeypatch):
    # A U: down x 0..2, along z 0..2, up x 18..20; the ends 18 m apart, the way 40 m
    squares = [(0, z) for z in range(0, 20, 2)] + [(x, 0) for x in range(2, 18, 2)] + [(18, z) for z in range(0, 20, 2)]
    mesh = square_mesh(squares)
    a, b = (1., 19.), (19., 19.)
    assert mesh.reaches(a, b) is True
    monkeypatch.setattr(navmesh, 'SEARCH_MARGIN', 5.)
    # the box of the ends (5 m round them) leaves the bottom of the U out, the retry 4 times wider finds it
    assert mesh.route(a, b).status == 'mesh'
    monkeypatch.setattr(navmesh, 'RETRY_FACTOR', 1)
    assert mesh.route(a, b)[1:] == ('search_limit', 'margin')
    monkeypatch.setattr(navmesh, 'SEARCH_MARGIN', 100.)
    monkeypatch.setattr(navmesh, 'SEARCH_LIMIT', 3)
    assert mesh.route(a, b)[1:] == ('search_limit', 'limit')


def test_layers():
    # The ground at 0 m and a bridge at 5 m over the same squares, not joined
    ground = square_mesh([(0, 0), (2, 0)])
    n = len(ground.vertices)
    vertices = np.concatenate([ground.vertices, ground.vertices])
    triangles = np.concatenate([ground.triangles, ground.triangles + n])
    links = np.asarray(ground._links)
    starts = np.asarray(ground._starts)
    mesh = NavMesh(vertices, triangles, [0] * len(triangles), np.concatenate([starts, starts[1:] + starts[-1]]),
                   np.concatenate([links, links + len(ground.triangles)]),
                   vertex_y=np.concatenate([np.zeros(n), np.full(n, 5.)]))
    point = (1., 1.5)
    both = mesh.candidates(point)
    assert len(both) == 2
    low, high = mesh.candidates(point, height=0.3), mesh.candidates(point, height=4.8)
    assert len(low) == len(high) == 1 and low != high
    assert mesh.height(high[0], point) == 5.
    # from the bridge to the ground: no way; on the bridge: one
    assert mesh.reaches((1., 1.5), (3., 1.5), heights=(5., 0.)) is False
    assert mesh.reaches((1., 1.5), (3., 1.5), heights=(5., 5.)) is True


def test_plan_never_walks_blind():
    classes = np.full((20, 40), LAND, np.uint8)
    classes[:, 18:22] = BLOCKED
    grid = WalkGrid(classes, cell=2., origin=(0., 40.), plane=1)
    grid._mesh = False
    found = grid.plan((5., 20.), (75., 20.))
    assert (found.points, found.status, found.ok) == ([], 'no_route', False)
    found = grid.plan((5., 20.), (25., 30.))
    assert found.status == 'straight' and found.points == [(25., 30.)]
    # path() keeps the old fallback until its callers use plan()
    assert grid.path((5., 20.), (75., 20.)) == [(75., 20.)]


def test_choose_start():
    mesh = drop_mesh()
    grid = WalkGrid(np.full((10, 10), LAND, np.uint8), cell=2., origin=(0., 14.), plane=1)
    grid._mesh = mesh
    # the grid alone would walk anywhere: block the line between the strips so only the mesh decides
    grid.classes[2:6, :] = BLOCKED
    upper = type('T', (), {'landing': (7., 11.), 'id': 1})()
    lower = type('T', (), {'landing': (7., 1.), 'id': 2})()
    # standing on the lower strip, the upper one cannot be walked to; the upper landing reaches it
    target = (1., 11.)
    choice = choose_start(grid, (5., 1.), target, landings=[upper, lower])
    assert choice.kind == 'teleport' and choice.teleport is upper and choice.path.ok
    # standing on the upper strip: walk down the drop
    choice = choose_start(grid, (7., 11.), (5., 1.), landings=[lower])
    assert choice.kind == 'walk' and choice.path.status == 'mesh'
    # nothing reaches a point off every mesh and grid
    assert choose_start(grid, (5., 1.), (30., 30.), landings=[upper]).kind == 'unresolved'


def test_directed_costs_and_order():
    mesh = drop_mesh()
    grid = WalkGrid(np.full((10, 10), LAND, np.uint8), cell=2., origin=(0., 14.), plane=1)
    grid.classes[2:6, :] = BLOCKED
    grid._mesh = mesh
    up, down = (7., 11.), (7., 1.)
    d = distance_matrix([up, down], grid)
    assert d[0, 1] < d[1, 0]
    # 2-opt with costs that differ by direction: the best open tour from 0 is 0 2 1, a symmetric reading would not
    # tell it from 0 1 2
    costs = np.array([[0., 1., 2.], [9., 0., 9.], [9., 1., 0.]])
    assert order_tour(costs, start=0) == [0, 2, 1]
