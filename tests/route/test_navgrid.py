"""
Walk grids from the navigation mesh (dev_tools/route_extract.py): the mesh on a raster with two layers, and the
cliffs between ground at different heights, on a small synthetic mesh.
"""
import numpy as np

from dev_tools.route_extract import cliff_cells, cliff_edges, nav_raster


def quad(x0, x1, z0, z1, y, base):
    """Vertices and the two triangles of an axis-aligned square at height y"""
    vertices = [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)]
    return vertices, [(base, base + 1, base + 2), (base, base + 2, base + 3)]


def mesh():
    """Ground at 0 m (x 0..10, z 0..10) and a terrace at 5 m next to it (x 10..20); a river (water, z 14..30)
    with a bridge at 3 m over it (z 20..24, a road)"""
    vertices, triangles, tags = [], [], []
    for x0, x1, z0, z1, y, tag in ((0, 10, 0, 10, 0., 0), (10, 20, 0, 10, 5., 0), (0, 20, 14, 30, 0., 1),
                                   (0, 20, 20, 24, 3., 4)):
        v, t = quad(x0, x1, z0, z1, y, len(vertices))
        vertices += v
        triangles += t
        tags += [tag, tag]
    return {'vertices': np.array(vertices, np.float32), 'triangles': np.array(triangles, np.uint32),
            'tags': np.array(tags, np.uint8)}


def test_layers_and_cliffs():
    m = mesh()
    # 0.5 m pixels, north-west corner (0, 30): x 0..20, z 30..0
    top, bottom, high, low = nav_raster(m, (0., 30.), 40, 60, res=0.5)

    def px(x, z):
        return int((30 - z) / 0.5), int(x / 0.5)

    # The bridge on top of the river, the river below it; no ground between the terrace and the river
    assert m['tags'][top[px(5, 22)]] == 4 and m['tags'][bottom[px(5, 22)]] == 1
    assert high[px(5, 22)] == 3 and low[px(5, 22)] == 0
    assert top[px(5, 12)] == -1 and np.isnan(high[px(5, 12)])
    water = np.where(top >= 0, m['tags'][np.maximum(top, 0)], 255) == 1
    edge = cliff_edges(high, low, water)
    # The 5 m step between the ground and the terrace is a cliff all along, the inside of each is not
    rows = range(px(5, 9)[0], px(5, 1)[0])
    assert all(edge[row, px(9.5, 5)[1]:px(10.5, 5)[1] + 1].any() for row in rows)
    assert not edge[px(5, 5)] and not edge[px(15, 5)]
    # Along the bridge and across its ends: one of the two layers always joins, no cliff; the river's shore neither
    assert not edge[px(5, 22)[0], :].any()
    assert not edge[px(5, 20.1)] and not edge[px(5, 19.9)]


def test_cliff_cells():
    m = mesh()
    top, bottom, high, low = nav_raster(m, (0., 30.), 40, 60, res=0.5)
    water = np.where(top >= 0, m['tags'][np.maximum(top, 0)], 255) == 1
    # The 5 m step at x = 10: the triangles of both sides overlap in a pixel there, two layers, which joins them for
    # the pairs of pixels (it is a cliff edge of the grid, not a cliff cell)
    assert not cliff_cells(high, low, water, 4).any()
    # Where no layer overlaps, the two pixels of the step in two cells (4 pixels a cell): the cell of the higher one,
    # the lower or both
    heights = np.zeros((8, 40), np.float32)
    heights[:, 20:] = 5.
    for side, blocked in (('high', {5}), ('low', {4}), ('both', {4, 5})):
        cells = cliff_cells(heights, heights, np.zeros(heights.shape, bool), 4, side=side)
        assert all(set(np.nonzero(row)[0].tolist()) == blocked for row in cells), side
    # A step lower than a jump is no cliff cell
    heights[:, 20:] = 1.2
    assert not cliff_cells(heights, heights, np.zeros(heights.shape, bool), 4).any()
    # Nor is a step into water
    heights[:, 20:] = 5.
    wet = np.zeros(heights.shape, bool)
    wet[:, 20:] = True
    assert not cliff_cells(heights, heights, wet, 4).any()
