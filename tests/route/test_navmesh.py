"""
Paths on the navigation mesh (tasks/map/route/navmesh.py): the funnel through a corridor of triangles, where a
point is, unjoined parts; and the walk grid asking the mesh on the real 新芽山谷.
"""
import math

import numpy as np

from tasks.map.route.navmesh import BUCKET_M, CLEARANCE, LinkPoint, NavMesh, _load_navmesh, funnel, load_navmesh
from tasks.map.route.walk import load_walk


def square_mesh(squares):
    """A mesh of 2 m squares (x0, z0) of two triangles each, joined where they share an edge"""
    vertices, index, triangles = [], {}, []

    def vertex(x, z):
        if (x, z) not in index:
            index[(x, z)] = len(vertices)
            vertices.append((x, z))
        return index[(x, z)]

    for x, z in squares:
        a, b, c, d = vertex(x, z), vertex(x + 2, z), vertex(x + 2, z + 2), vertex(x, z + 2)
        triangles += [(a, b, c), (a, c, d)]
    edges = {}
    for t, tri in enumerate(triangles):
        for k in range(3):
            edges.setdefault(frozenset((tri[k], tri[(k + 1) % 3])), []).append(t)
    links = [[] for _ in triangles]
    for pair in edges.values():
        if len(pair) == 2:
            links[pair[0]].append(pair[1])
            links[pair[1]].append(pair[0])
    starts = np.cumsum([0] + [len(n) for n in links])
    return NavMesh(vertices, triangles, [0] * len(triangles), starts, [u for n in links for u in n])


def test_funnel_straight_and_corner():
    # Straight through wide portals: no corner
    assert funnel((0., 0.), (10., 0.), [((5., 2.), (5., -2.))]) == [(10., 0.)]
    # A portal off to the left: one corner at its right end
    assert funnel((0., 0.), (10., 0.), [((4., 6.), (4., 2.))]) == [(4., 2.), (10., 0.)]


def test_corridor_path():
    # An L: east along z 0..2, then north along x 4..6
    mesh = square_mesh([(0, 0), (2, 0), (4, 0), (4, 2), (4, 4)])
    path = mesh.path((1., 1.), (5., 5.))
    assert path[-1] == (5., 5.) and len(path) in (2, 3)
    # Round the inner corner (4, 2), kept off it by the clearance on both of its edges
    for corner in path[:-1]:
        assert CLEARANCE / 2 < math.dist(corner, (4., 2.)) < CLEARANCE * 1.5
    # Where a point is: inside, a little outside, far outside
    assert mesh.locate((5., 5.)) >= 0 and mesh.locate((7., 1.)) >= 0 and mesh.locate((20., 20.)) == -1
    # Two parts not joined: no path
    apart = square_mesh([(0, 0), (10, 0)])
    assert apart.path((1., 1.), (11., 1.)) is None
    # A blocked triangle on the only way: no path either
    blocked = {mesh.locate((3., 1.))}
    assert mesh.path((1., 1.), (5., 5.), blocked=frozenset(blocked)) is None


def test_mesh_on_the_real_plane():
    mesh = load_navmesh(100000)
    walk = load_walk(100000)
    assert mesh is not None and walk.mesh is mesh
    # A walk of the nav bench: 31 m from 倚风林地's landing to a flower
    a, b = (-347.056, -343.329), (-374.4, -347.7)
    via = mesh.path(a, b)
    assert via is not None and via[-1] == b
    # On the mesh all the way, about as long as the straight line
    seq = [a] + via
    length = sum(math.dist(p, q) for p, q in zip(seq, seq[1:]))
    assert length < math.dist(a, b) * 1.2
    for p, q in zip(seq, seq[1:]):
        for t in np.linspace(0.05, 0.95, 10):
            point = (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
            assert mesh.locate(point, metres=1.) >= 0
    # The walk grid takes it
    assert walk.path(a, b) == via


def test_tables_piece_by_piece():
    # 夏露露村: the raster drawn where it is asked for is the one drawn whole
    mesh = _load_navmesh.__wrapped__(200000)
    _, _, width, height = mesh._bounds
    pieces = mesh._pixels(0, width, 0, height).copy()
    corner = mesh._pixels(130, 141, 60, 71).copy()
    assert mesh._raster is None
    whole = mesh._locator()[0]
    assert np.array_equal(pieces, whole) and np.array_equal(corner, whole[60:71, 130:141])
    # The triangles near a box are those a look at every one of them finds
    corners = mesh.vertices[mesh.triangles]
    first, last = (np.floor(f(axis=1) / BUCKET_M) for f in (corners.min, corners.max))
    rng = np.random.default_rng(3)
    for t in rng.integers(0, len(mesh.triangles), 40):
        low = mesh.centres[t] + rng.uniform(-6., 6., 2)
        high = low + rng.uniform(0., 20., 2)
        near = (first <= np.floor(high / BUCKET_M)).all(axis=1) & (last >= np.floor(low / BUCKET_M)).all(axis=1)
        assert mesh._near(low, high).tolist() == np.nonzero(near)[0].tolist()
    assert not len(mesh._near((9000., 9000.), (9001., 9001.)))


def test_parts():
    mesh = square_mesh([(0, 0), (2, 0), (10, 0), (12, 0), (14, 0), (30, 0)])
    assert mesh.parts.tolist() == [0] * 4 + [4] * 6 + [10] * 2
    assert mesh.sizes[[0, 4, 10]].tolist() == [4, 6, 2]


def mesh_with_heights(squares):
    """square_mesh with a height per square: [(x0, z0, y), ...]; returns NavMesh, vertex heights"""
    vertices, triangles, heights = [], [], []
    for x, z, y in squares:
        base = len(vertices)
        vertices += [(x, z), (x + 2, z), (x + 2, z + 2), (x, z + 2)]
        heights += [y] * 4
        triangles += [(base, base + 1, base + 2), (base, base + 2, base + 3)]
    links = [[2 * (k // 2) + (1 - k % 2)] for k in range(len(triangles))]
    starts = np.cumsum([0] + [len(n) for n in links])
    mesh = NavMesh(vertices, triangles, [0] * len(triangles), starts, [u for n in links for u in n])
    return mesh, np.array(heights, float)


def test_player_links_and_paths():
    from dev_tools.route_extract import player_links
    # Ground at x 0..2; a ledge 1 m higher 0.6 m east of it; a terrace 4 m higher 0.6 m north of the ground; two
    # parts on one level 3 m apart (too far)
    mesh, heights = mesh_with_heights([(0, 0, 0.), (2.6, 0, 1.), (0, 2.6, 4.), (10, 0, 0.), (15, 0, 0.)])

    class Fine:
        width = height = 1
        origin = (0., 0.)

        @staticmethod
        def cell_of(x, z):
            return -1, -1

    found = player_links(mesh, heights, np.zeros(0, np.int64), np.asarray(mesh._starts), Fine, np.full((1, 1), np.nan),
                         min_part=1)
    kinds = {(int(mesh.parts[s]), int(mesh.parts[d])): k for s, d, k in zip(found['src'], found['dst'], found['kind'])}
    ground, ledge, terrace = (int(mesh.parts[mesh.locate(p)]) for p in ((1., 1.), (3.6, 1.), (1., 3.6)))
    # Up the 1 m ledge: a jump, back down: a drop; the 4 m terrace only down from it
    assert kinds[(ground, ledge)] == 2 and kinds[(ledge, ground)] == 3
    assert kinds[(terrace, ground)] == 3 and (ground, terrace) not in kinds
    far = (int(mesh.parts[mesh.locate((11., 1.))]), int(mesh.parts[mesh.locate((16., 1.))]))
    assert far not in kinds and far[::-1] not in kinds
    # The mesh with the links: the way onto the ledge goes over a jump, its point carries the kind
    linked = NavMesh(mesh.vertices, mesh.triangles, mesh.tags, np.asarray(mesh._starts)[:len(mesh.triangles) + 1],
                     np.asarray(mesh._links), player_src=found['src'], player_dst=found['dst'],
                     player_points=found['points'], player_kind=found['kind'])
    path = linked.path((1., 1.), (4., 1.))
    jumps = [p for p in path if isinstance(p, LinkPoint)]
    assert path[-1] == (4., 1.) and len(jumps) == 1 and jumps[0].kind == 'jump' and jumps[0].height == 1.
    # Down from the terrace: a drop; up onto it there is no way
    assert [p.kind for p in linked.path((1., 4.), (1., 1.)) if isinstance(p, LinkPoint)] == ['drop']
    assert linked.path((1., 1.), (1., 4.)) is None


def test_player_links_and_colliders():
    from dev_tools.route_extract import player_links
    from tests.route.test_colliders import place, scene
    mesh, heights = mesh_with_heights([(0, 0, 0.), (2.6, 0, 1.), (0, 2.6, 4.)])

    class Fine:
        # The raster of the colliders' check: 0.5 m from the corner (-1, 6); the mesh's own heights are not looked at
        width, height, cell, origin = 40, 20, 0.5, (-1., 6.)

        @staticmethod
        def cell_of(x, z):
            return -1, -1

    def links(colliders):
        found = player_links(mesh, heights, np.zeros(0, np.int64), np.asarray(mesh._starts), Fine,
                             np.full((1, 1), np.nan), min_part=1, colliders=colliders)
        return {(int(mesh.parts[s]), int(mesh.parts[d])): k for s, d, k in zip(found['src'], found['dst'],
                                                                                found['kind'])}, found['blocked']

    ground, ledge, terrace = (int(mesh.parts[mesh.locate(p)]) for p in ((1., 1.), (3.6, 1.), (1., 3.6)))
    # A wall 3 m high between the ground and the ledge: no jump, no drop there; the terrace's drop stays
    wall = scene([(2, place(2.3, 1.5, 1., 0.3, 3., 2.), 0, 0, 0, 0)])
    kinds, blocked = links(wall)
    assert (ground, ledge) not in kinds and (ledge, ground) not in kinds and blocked >= 2
    assert kinds[(terrace, ground)] == 3
    # A crown 8-9 m up over the gap is overhead: the links stay (at 5-6 m it would stand in the way of the drop from
    # the 4 m terrace)
    crown = scene([(2, place(2.3, 8.5, 1., 0.6, 1., 2.), 0, 0, 0, 0)])
    kinds, blocked = links(crown)
    assert kinds[(ground, ledge)] == 2 and kinds[(ledge, ground)] == 3 and blocked == 0


def test_real_3d_layers_and_jump_pads():
    from tasks.map.keywords import Teleport
    from tasks.map.route.navmesh import prune_ground_span
    from tasks.map.route.select import choose_start
    from tasks.map.route.walk import load_walk

    walk100 = load_walk(100000)
    m100 = walk100.mesh
    comp100 = m100.strong()[0]
    main_comp = int(np.bincount(comp100).argmax())
    land100 = [t for t in Teleport.instances.values() if t.arrival_plane_id == 100000 and t.landing and not t.is_gate]
    tp100101 = Teleport.find(100101)

    # TP 100101 must select main ground comp (~109.4m), never overhead 7-tri comp (~145.4m), even when height=None
    c_none = m100.candidates(tp100101.landing)
    c_h = m100.candidates(tp100101.landing, height=tp100101.landing_height)
    assert int(comp100[c_none[0]]) == main_comp and [int(comp100[t]) for t in c_h] == [main_comp]

    # 钻山蜥 & road stay on main_comp (LAND/ROAD), never drop to submerged WATER comp
    for pos in ((307.3, -139.7), (316.6, -152.2)):
        top = m100.candidates(pos, radius=3.5, height=103.66)[0]
        assert int(comp100[top]) == main_comp and m100.tags[top] != 1
        route = m100.route(tp100101.landing, pos, radius=3.5, heights=(tp100101.landing_height, 103.66))
        assert route.status == 'mesh' and not [p for p in route.points if isinstance(p, LinkPoint)]

    # 炎晶甲 must select verified 倚风林地 mesh (~537m) over unconfirmed 缘岩山地 grid fallback
    ch_yj = choose_start(walk100, tp100101.landing, (618.2, -141.5), landings=land100, radius=3.5,
                         heights=(tp100101.landing_height, 193.2))
    assert ch_yj.kind == 'teleport' and ch_yj.teleport.id == 1000002 and ch_yj.path.status == 'mesh'

    # Spire chests (4000003, 4000019) and -85m cavern ore (5900385) must be cleanly unresolved
    for pos, h in (((585.3, 7.0), 241.3), ((590.4, 10.7), 280.8), ((590.9, -50.3), 113.6)):
        assert choose_start(walk100, tp100101.landing, pos, landings=land100, radius=3.5,
                            heights=(tp100101.landing_height, h)).kind == 'unresolved'

    # Jump-pad counts (39 on 100000, 16 on 101000) and real routes via 1300833/1300834 and 1301305
    assert int((m100.link_kinds == 5).sum()) == 39
    walk101 = load_walk(101000)
    assert int((walk101.mesh.link_kinds == 5).sum()) == 16

    ch_ff = choose_start(walk100, None, (203.6, -614.1), landings=land100, radius=3.5, heights=(None, 177.24))
    assert ch_ff.kind == 'teleport' and ch_ff.path.status == 'mesh'
    ff_pads = [p for p in ch_ff.path.points if getattr(p, 'kind', None) == 'pad']
    assert ff_pads and math.dist(ff_pads[0], (116.6, -538.72)) < 0.2
    ex_pads = [p for p in walk100.plan((203.6, -614.1), (260.0, -640.0), radius=3.5, heights=(177.24, None)).points
               if getattr(p, 'kind', None) == 'pad']
    assert ex_pads and math.dist(ex_pads[0], (216.57, -642.97)) < 0.2

    land101_locked = [t for t in Teleport.instances.values()
                      if t.arrival_plane_id == 101000 and t.landing and not t.is_gate and '执言者祭坛' not in t.cn]
    ch_altar = choose_start(walk101, None, (676.50, 1092.36), landings=land101_locked, radius=3.5,
                            heights=(None, 289.6))
    assert ch_altar.kind == 'teleport' and ch_altar.path.status == 'mesh'
    altar_pads = [p for p in ch_altar.path.points if getattr(p, 'kind', None) == 'pad']
    assert altar_pads and math.dist(altar_pads[0], (661.42, 1128.06)) < 0.2

    # Micro-cluster & duplicate pruning keeps LinkPoint, its landing, obstacle corner, and target
    pad_pt = LinkPoint(10.0, 10.0, 'pad', 12.0)
    sample = [(-157.0, 708.7), (-157.0, 708.6), (-132.4, 698.8), (-131.7, 698.7), (-131.7, 698.7)]
    pruned = prune_ground_span((-156.1, 711.7), sample)
    assert (-157.0, 708.6) not in pruned and pruned.count((-131.7, 698.7)) == 1
    detoured = walk100.obstacle_detour((10.0, 0.0), [pad_pt, (10.0, 20.0), (15.0, 25.0)],
                                       np.zeros_like(walk100.classes, dtype=bool))
    assert isinstance(detoured[0], LinkPoint) and detoured[0].kind == 'pad' and detoured[-1] == (15.0, 25.0)


def test_overhang_cutout_edge_still_reaches_ground_layer():
    """Bumping a cutout edge 2 cm outside ground under a sky-roof 54 m overhead still finds the ground layer."""
    mesh = load_navmesh(101000)
    assert mesh.reaches((-237.2, 1026.3), (-199.6, 993.7), radius=3.5, heights=(None, 355.7)) is True
    assert mesh.reaches((-212.1, 1011.3), (-198.4, 993.2), radius=3.5, heights=(None, 354.2)) is True
