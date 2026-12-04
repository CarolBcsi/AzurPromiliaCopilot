"""
The mesh's way round an obstacle it does not know (tasks/map/route/walk.py: mesh_route, obstacle_detour, plan): the
walk grid goes round the obstacle on that part of the way, where leaving out the triangle cut the goal off when the
obstacle stood next to it (弗利斯城邦, the manor front, 12-04); plan() keeps the grid's own way where it is shorter.
"""
import math

import numpy as np

from tasks.map.route.walk import GRID_OVER_DETOUR, LAND, OBSTACLE, WalkGrid
from tests.route.test_navmesh import square_mesh


def corridor(obstacle_cells, wall=False, narrow=False):
    """
    A corridor of mesh along x 0..60 on an open walk grid (x 0..80, z 0..40, 2 m cells): 10 m wide (z 10..20), or
    2 m wide (z 14..16, `narrow`) where the triangles under a bush are the only way on
    """
    classes = np.full((20, 40), LAND, np.uint8)
    for i, j in obstacle_cells:
        classes[j, i] = OBSTACLE
    if wall:
        classes[:, 20] = OBSTACLE
    grid = WalkGrid(classes, cell=2., origin=(0., 40.), plane=1)
    rows = range(14, 16, 2) if narrow else range(10, 20, 2)
    grid._mesh = square_mesh([(x, z) for x in range(0, 60, 2) for z in rows])
    return grid


def crosses(grid, a, points):
    obstacles = grid.mesh_obstacles()
    here = a
    for point in points:
        if grid._crossings(here, point, obstacles, set()):
            return True
        here = point
    return False


def test_detour_round_an_obstacle_near_the_goal():
    # A bush of 3 x 3 cells on the only way of the mesh, 12 m before the goal: x 40..46, z 12..18 (cells i 20..22,
    # j 11..13); without its triangles the mesh has no way on, the grid has room round it
    grid = corridor([(i, j) for i in (20, 21, 22) for j in (11, 12, 13)], narrow=True)
    a, b = (2., 15.), (58., 15.)
    found = grid.mesh_route(a, b)
    assert (found.status, found.reason) == ('mesh', 'grid detour')
    assert found.points[-1] == b
    # Round the bush, not through it, and not much longer than the straight way
    assert not crosses(grid, a, found.points)
    length = sum(math.dist(p, q) for p, q in zip([a] + found.points, found.points))
    assert length < math.dist(a, b) + 10.
    # Away from the bush the way is the mesh's straight line: the detour leaves it 6 m before the bush
    assert grid.mesh.route(a, b).points == [b]
    assert 33. < found.points[0][0] < 36. and found.points[0][1] == 15.


def test_clean_mesh_way_is_kept():
    # In a wide corridor the mesh finds a clean way round the bush's triangles: it is taken, not a detour
    grid = corridor([(i, j) for i in (20, 21, 22) for j in (11, 12, 13)])
    found = grid.mesh_route((2., 15.), (58., 15.))
    assert (found.status, found.reason) == ('mesh', 'found') and not crosses(grid, (2., 15.), found.points)


def test_no_way_round_falls_back_to_the_triangles():
    # A wall of obstacles across the whole grid: the grid has no way round, the mesh without its triangles none
    grid = corridor([], wall=True)
    found = grid.mesh_route((2., 15.), (58., 15.))
    assert found.status != 'mesh' or not crosses(grid, (2., 15.), found.points)


def test_clear_way_is_the_mesh_way():
    grid = corridor([])
    found = grid.mesh_route((2., 15.), (58., 15.))
    assert (found.status, found.reason) == ('mesh', 'found') and found.points[-1] == (58., 15.)


def test_plan_keeps_the_detour_unless_the_grid_is_much_shorter():
    grid = corridor([(i, j) for i in (20, 21, 22) for j in (11, 12, 13)], narrow=True)
    a, b = (2., 15.), (58., 15.)
    found = grid.plan(a, b)
    detour = grid.mesh_route(a, b)
    cells = grid.astar(a, b)
    own = grid.simplify(a, b, cells)
    # The mesh's with its detour, unless the grid's own is much shorter
    if grid.length(a, own) < grid.length(a, detour.points) * GRID_OVER_DETOUR:
        assert (found.status, found.reason) == ('grid', 'mesh detour longer')
    else:
        assert (found.status, found.reason) == ('mesh', 'grid detour')
    assert not crosses(grid, a, found.points)


def test_grid_over_a_detour_counts_as_unconfirmed():
    # A grid way plan() took over a detoured mesh way gets the grid penalty in the start choice, as a grid way
    # the mesh has none for
    from tasks.map.route.select import GRID_PENALTY, plan_seconds
    from tasks.map.route.walk import WalkPath
    points = [(10., 0.)]
    base = plan_seconds(WalkPath(points, 'mesh', 'found'), (0., 0.))
    assert plan_seconds(WalkPath(points, 'mesh', 'grid detour'), (0., 0.)) == base
    assert plan_seconds(WalkPath(points, 'grid', 'mesh detour longer'), (0., 0.)) == base * GRID_PENALTY
    assert plan_seconds(WalkPath(points, 'grid', 'no_route'), (0., 0.)) == base * GRID_PENALTY
