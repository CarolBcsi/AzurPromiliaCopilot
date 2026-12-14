"""T29 fenced shelves: overhangs and holes of the mesh are not a step off the shelf."""
import pytest

from tasks.explore.minigames import stronghold_edge as edge
from tasks.map.route.walk import load_walk


@pytest.mark.parametrize('pid,point,on', [
    # PL11021 00:59: the 159.36 m shelf overhangs a 139.33 m floor, 4.4 m from the ridge spawn.
    (11021, (-490.83, 133.47), True),
    # PL11021 20:21: fighting beside the nest, where the mesh has only the 139.42 m floor.
    (11021, (-485.82, 137.16), True),
    # PL11021 15:25:38: a real step off the shelf, only 156.67 m there and around.
    (11021, (-480.23, 124.92), False),
    # PL20093 02:59: a fight on the plateau grass over a hole of the mesh.
    (20093, (884.96, 1126.32), True),
    (20093, (884.96, 1117.9), True),
    # PL20094 00:41: 6.26 m from the upper spawn on the 268.35 m shelf.
    (20094, (679.38, 1316.45), True),
])
def test_shelf_fixes_from_the_live_fights(pid, point, on):
    mesh = load_walk(edge._plane(pid)).mesh
    assert edge._upper(mesh, point, pid) is on


def test_the_floor_under_the_shelf_is_still_off_it():
    mesh = load_walk(100000).mesh
    # 20 m below the 11021 shelf, south of the overhang: no shelf layer at the point nor around it.
    for point in ((-480.23, 124.92), (-482.41, 126.52)):
        assert edge._shelf(mesh, point, 11021) is None
