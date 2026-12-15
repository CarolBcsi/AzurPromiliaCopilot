"""PL20011 12-15 11:16: the chick started 0.83 m from Guagua, on the line to its first seed."""
import math
from types import SimpleNamespace

import pytest

from tasks.explore.minigames import chick_start
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.walk import load_walk

START = (80.58, 710.94)
FIRST = (85.68, 713.35, 252.36)


@pytest.fixture
def ui():
    return SimpleNamespace(_has_nav_context=lambda: True, nav_walk=load_walk)


def test_walks_round_guagua_on_the_ground(ui):
    spec = minigame_spec(20011)
    pair = [spec.object_world_pos(o)[:2] for o in spec.objects_by_tag('npc', 'qb')]
    via = chick_start.around_pair(ui, spec, START, FIRST, spec.pos[2])
    assert via
    route = [START, *via, FIRST[:2]]
    # The first stride leaves Guagua (66° and 0.83 m) behind, never towards her
    assert math.dist(via[0], pair[0]) > math.dist(START, pair[0])
    for a, b in zip(route[1:], route[2:]):
        for t in (0., .25, .5, .75, 1.):
            p = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            assert min(math.dist(p, o) for o in pair) >= .95


def test_open_start_keeps_the_direct_walk(ui):
    spec = minigame_spec(20011)
    # 4 m north-east of the pair, the way to the same seed is open
    assert chick_start.around_pair(ui, spec, (84.3, 711.6), FIRST, spec.pos[2]) is None


def test_no_navigation_no_detour(ui):
    spec = minigame_spec(20011)
    ui._has_nav_context = lambda: False
    assert chick_start.around_pair(ui, spec, START, FIRST, spec.pos[2]) is None


def test_course_camera_keeps_the_steady_view_through_icon_reads():
    # PL10104 11:21:16-20 and 11:21:37-41: per-frame cone reads, the view never turned
    reads = [218.5, 217.4, 221.6, 214.7, 74.9, 87.9, 101.2, 220.0, 220.3, 219.0, 81.7, 84.0, 86.5, 87.0, 218.2]
    course = chick_start.CourseCamera(10104)
    steered = []
    for camera in reads:
        course.observe(camera)
        steered.append(course.resolve(camera))
    assert course.locked is not None
    assert all(abs((s - 218.) % 360. - 0.) < 12. or abs((s - 218.) % 360. - 360.) < 12. for s in steered)


def test_course_camera_needs_steady_reads_before_it_overrides():
    course = chick_start.CourseCamera(10104)
    for camera in (218., 80., 219., 82.):
        course.observe(camera)
        assert course.resolve(camera) == camera
    assert course.locked is None


def test_course_camera_follows_a_gradual_turn_but_not_a_jump():
    from tasks.explore.minigames.chick_start import CourseCamera

    # 20011 06:53:30-35: the camera swung 56 -> 46 -> 32 -> 22 as the chick turned
    camera = CourseCamera(20011)
    for read in (56., 56.5, 55.5, 56.):
        camera.observe(read)
    assert [round(camera.resolve(c)) for c in (46., 32., 22.)] == [46, 32, 22]
    # 10104 11:21: a jump away from the last accepted read stays on the lock
    camera = CourseCamera(10104)
    for read in (219., 220., 219.5, 220.):
        camera.observe(read)
    assert round(camera.resolve(218.)) == 218
    assert [round(camera.resolve(c)) for c in (74., 80., 101.)] == [round(camera.locked)] * 3
