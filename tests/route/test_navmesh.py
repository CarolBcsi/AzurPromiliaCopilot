"""
Paths on the navigation mesh (tasks/map/route/navmesh.py): the funnel through a corridor of triangles, where a
point is, unjoined parts; and the walk grid asking the mesh on the real 新芽山谷.
"""
import math

import numpy as np

from tasks.map.route.navmesh import CLEARANCE, NavMesh, funnel, load_navmesh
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
