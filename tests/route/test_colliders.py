"""
The scene colliders (dev_tools/colliders.py) on a synthetic scene: what is in the body over the mesh's ground (a
crate, a trunk, the inside of a rock), what is the ground itself (the shell of a ramp the mesh lies under, a rock top),
and the tops over a pixel with the undersides overhead.
"""
import numpy as np

from dev_tools.colliders import Colliders

CUBE = np.array([[x, y, z] for x in (-.5, .5) for y in (-.5, .5) for z in (-.5, .5)], np.float32)
# The 12 triangles of the cube, wound to face out (cross(b - a, c - a))
CUBE_TRIANGLES = np.array([
    [0, 1, 3], [0, 3, 2],  # x = -0.5
    [4, 6, 7], [4, 7, 5],  # x = +0.5
    [0, 4, 5], [0, 5, 1],  # y = -0.5
    [2, 3, 7], [2, 7, 6],  # y = +0.5
    [0, 2, 6], [0, 6, 4],  # z = -0.5
    [1, 5, 7], [1, 7, 3],  # z = +0.5
], np.int32)
# One up-facing square at y = 0 (a shell: no underside)
SHELL = np.array([[-.5, 0, -.5], [.5, 0, -.5], [.5, 0, .5], [-.5, 0, .5]], np.float32)
SHELL_TRIANGLES = np.array([[0, 3, 2], [0, 2, 1]], np.int32)


def scene(items, layer=None):
    """
    Args:
        items: (kind, matrix 3 x 4, mesh or -1, radius, height, direction)
        layer: the physics layer of each, 0 by default

    Returns:
        Colliders
    """
    n = len(items)
    arrays = {
        'kind': np.array([i[0] for i in items], np.uint8),
        'matrix': np.array([i[1] for i in items], np.float32).reshape(n, 3, 4),
        'mesh': np.array([i[2] for i in items], np.int32),
        'center': np.zeros((n, 3), np.float32), 'size': np.ones((n, 3), np.float32),
        'radius': np.array([i[3] for i in items], np.float32),
        'height': np.array([i[4] for i in items], np.float32),
        'direction': np.array([i[5] for i in items], np.uint8),
        'layer': np.array(layer or [0] * n, np.uint8),
        'mesh_vertex_starts': np.array([0, 8, 12], np.int32),
        'mesh_vertices': np.concatenate([CUBE, SHELL]),
        'mesh_triangle_starts': np.array([0, 12, 14], np.int32),
        'mesh_triangles': np.concatenate([CUBE_TRIANGLES, SHELL_TRIANGLES]),
    }
    return Colliders(arrays)


def place(x, y, z, sx=1., sy=1., sz=1.):
    return [[sx, 0, 0, x], [0, sy, 0, y], [0, 0, sz, z]]


def test_marks_and_ground():
    colliders = scene([
        (2, place(2, 0.55, 2, 2, 1.1, 2), 0, 0, 0, 0),     # a crate 1.1 m high standing on the ground
        (2, place(8, 1.1, 2, 3, 1, 3), 1, 0, 0, 0),        # the shell of a ramp 1.1 m over the mesh
        (2, place(14, 2, 2, 3, 6, 3), 0, 0, 0, 0),         # a rock from -1 to 5 m round the mesh's ground
        (2, place(2, -0.7, 8, 3, 2.6, 3), 0, 0, 0, 0),     # a rock from -2 m, its top 0.6 m over the mesh: stood on
        (3, place(8, 3, 8), -1, 0.4, 6, 1),                # a trunk: an upright capsule 6 m tall
        (2, place(14, 8.5, 8, 3, 1, 3), 0, 0, 0, 0),       # a crown 8-9 m up
    ])
    # The mesh's ground at 0 m everywhere, 0.5 m pixels, north-west corner (0, 12): x 0..16, z 12..0
    top = np.zeros((24, 32), np.float32)
    marks, which = colliders.marks((0., 12.), 0.5, top, np.full(top.shape, np.nan, np.float32))

    def at(x, z):
        j, i = int((12 - z) / 0.5), int(x / 0.5)
        return bool(marks[j, i]), int(which[j, i])

    assert at(2.2, 2.2) == (True, 0)
    assert at(8.2, 2.2) == (False, -1)
    assert at(14.2, 2.2) == (True, 2)
    assert at(2.2, 8.2) == (False, -1)
    assert at(8.2, 8.2) == (True, 4) and not at(8.9, 8.2)[0]
    assert at(14.2, 8.2) == (False, -1)
    # Off every collider: nothing
    assert at(5.2, 5.2) == (False, -1)
    assert int(marks.sum()) == 4 * 4 + 6 * 6 + 4


def test_ik_layer_left_out():
    # The crate again, on layer 24 (the IK colliders of steps): not in the way
    items = [(2, place(2, 0.55, 2, 2, 1.1, 2), 0, 0, 0, 0)]
    colliders = scene(items)
    top = np.zeros((24, 32), np.float32)
    assert colliders.marks((0., 12.), 0.5, top, np.full(top.shape, np.nan, np.float32))[0].sum() == 16
    colliders = scene(items, layer=[24])
    assert not colliders.marks((0., 12.), 0.5, top, np.full(top.shape, np.nan, np.float32))[0].any()


def test_tops():
    colliders = scene([
        (2, place(2, 0.55, 2, 2, 1.1, 2), 0, 0, 0, 0),
        (2, place(14, 8.5, 8, 3, 1, 3), 0, 0, 0, 0),
    ])
    mask = np.zeros((24, 32), bool)
    mask[int((12 - 2.2) / 0.5), int(2.2 / 0.5)] = True
    mask[int((12 - 8.2) / 0.5), int(14.2 / 0.5)] = True
    tops = colliders.tops((0., 12.), 0.5, mask)
    crate = tops[int((12 - 2.2) / 0.5) * 32 + int(2.2 / 0.5)]
    crown = tops[int((12 - 8.2) / 0.5) * 32 + int(14.2 / 0.5)]
    assert [tuple(round(v, 3) if isinstance(v, float) else v for v in t) for t in crate] == [(1.1, 0.0, True)]
    assert [tuple(round(v, 3) if isinstance(v, float) else v for v in t) for t in crown] == [(9.0, 8.0, True)]
