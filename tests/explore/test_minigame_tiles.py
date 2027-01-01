"""Replay T08 entry, counter and portal decisions without touching a device."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from assets.explore.asset import MG_SUBMAP_RESTART
from tasks.explore.minigames.data import minigame_spec, minigame_specs, solve_t08_tile_walk
from tasks.explore.minigames.tiles import (
    OCR_TILE_COUNT,
    OCR_TILE_COUNT_TIGHT,
    TileWalk,
    entry_approach,
    tile_route_target,
)
from tasks.map.route.navmesh import WATER_TAG
from tasks.map.route.walk import load_walk


def test_staging_side_has_solid_ground_at_both_distances():
    for spec in minigame_specs(types=[8]):
        path = solve_t08_tile_walk(spec)
        stage = entry_approach(path, spec.plane)
        target = tile_route_target(spec.to_route_target())
        if spec.id == 10193:
            assert stage is None and target.position == spec.pos[:2]
            continue
        mesh = load_walk(spec.plane).mesh
        for pt in (stage[:2], target.position):
            assert any(mesh.contains(t, pt) for t in mesh.candidates(pt, height=path[0][2]))
        if spec.id == 10172:
            # The old outside point (-536.88, 185.51) is in a hole. Both new positions must
            # be on the same western approach even with a second layer at +199 m.
            assert target.position[0] < stage[0] < path[0][0]
            assert target.position[1] > stage[1] > path[0][1]
        if spec.id == 20208:
            # The west staging point is in water and blocks the first hop; the south side
            # would approach another tile too closely. The northern lane stays on dry land.
            assert target.position[1] > stage[1] > path[0][1]
            for p in (stage[:2], target.position):
                assert any(mesh.tags[t] != WATER_TAG and mesh.contains(t, p)
                           for t in mesh.candidates(p, height=path[0][2]))


def _board(pl):
    spec = minigame_spec(pl)
    ui = SimpleNamespace(loop=lambda **kw: range(4), device=SimpleNamespace(image=None))
    ui.is_in_main = lambda: True
    fix = SimpleNamespace(position=spec.pos[:2], similarity=0.93, inlier=0.83)
    ui.minimap = SimpleNamespace(update=lambda *a, **k: fix, position=fix.position)
    ui.appear_then_click = Mock(return_value=True)
    ui._mg_dismount = Mock()
    ui.joystick = SimpleNamespace(release=Mock())
    ui.is_flying = ui.is_mounted = lambda: False
    return TileWalk(ui, spec), solve_t08_tile_walk(spec)


@pytest.mark.parametrize('pl', [20205, 20208])
def test_double_tile_only_counts_when_complete_and_portal_only_moves(pl):
    walk, path = _board(pl)
    doubles = {walk.spec.object_world_pos(o) for o in walk.spec.objects_by_tag('double')}
    visited = []
    completed = set()
    total = 11 if pl == 20205 else 10
    assert walk.total == total
    for i, tile in enumerate(path, 1):
        if tile not in walk.portals and (tile not in doubles or tile in visited):
            completed.add(tile)
        visited.append(tile)
        if tile in walk.portals:
            visited.append(walk.portals[tile])
            assert math.dist(visited[-1][:2], path[i][:2]) <= 1.8
        walk._count = lambda: (len(completed), total)
        assert walk._progress(visited, path, i == len(path))
    assert len(completed) == total


@pytest.mark.parametrize('bad', ['none', 'old_frame', 'drift', 'global', 'off_axis', 'wrong_count'])
def test_20208_portal_rechecks_the_exit_without_steering_back_across_the_board(monkeypatch, bad):
    walk, path = _board(20208)
    entry, following = path[4:6]
    exit_pos = walk.portals[entry]
    assert math.dist(entry[:2], exit_pos[:2]) == pytest.approx(5.25, abs=.01)
    # The first visit to the double tile after the exit leaves the
    # counter at three. It cannot prove the camera has reached the exit.
    walk._following = following
    landing = tuple(a + .57 * (b - a) for a, b in zip(exit_pos[:2], following[:2]))
    if bad == 'off_axis':
        landing = (exit_pos[0], exit_pos[1] + .86)
    points = [entry[:2], entry[:2], None, landing, landing]
    if bad == 'old_frame':
        points[2:2] = [path[3][:2], path[3][:2]]
    if bad == 'drift':
        points[-1] = (landing[0], landing[1] - .65)
    fixes = iter(SimpleNamespace(position=p, local=bad != 'global', camera=148., similarity=.98, inlier=.73)
                 for p in points)
    walk.ui.loop = lambda **kw: range(len(points))
    walk.ui.minimap.update = lambda *a, **k: next(fixes)
    walk._pulse = Mock()
    monkeypatch.setattr('tasks.explore.minigames.tiles.Timer.reached', lambda self: True)
    accepted = bad in ('none', 'old_frame', 'wrong_count')
    assert walk._step(entry, path[3]) is accepted
    walk._pulse.assert_not_called()
    if accepted:
        walk._count = lambda: (4 if bad == 'wrong_count' else 3, 10)
        walk.ui.minimap.update = lambda *a, **k: SimpleNamespace(
            position=landing, local=True, similarity=.98, inlier=.73)
        assert walk._progress([*path[:5], exit_pos], path, False) is (bad != 'wrong_count')


@pytest.mark.parametrize('pl', [10157, 10172, 10176, 10193, 20082, 20205, 20208])
def test_walk_stops_at_each_cell_and_does_not_walk_across_a_portal(monkeypatch, pl):
    walk, path = _board(pl)
    ui = walk.ui
    ui.loop = lambda **kw: range(12)
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, camera=3., similarity=0.95, inlier=0.78)
    monkeypatch.setattr('tasks.explore.minigames.tiles.Timer.reached', lambda self: True)
    cells = {walk.spec.object_world_pos(o): 2 if o.tag == 'double' else 1
             for o in walk.spec.objects if o.spawner in (6040720, 8001520)}
    visits = []

    def move(_plane, dest, **kw):
        assert not kw['allow_fly']
        ui.minimap.position = dest[:2]
        if dest == path[0]:
            cells[dest] -= 1
            visits.append(dest)
        return True

    def pulse(heading, seconds):
        rad = math.radians(heading)
        x, z = ui.minimap.position
        ui.minimap.position = x + math.sin(rad) * 1.3 * seconds, z + math.cos(rad) * 1.3 * seconds
        nearest = min(cells, key=lambda p: math.dist(ui.minimap.position, p[:2]))
        if math.dist(ui.minimap.position, nearest[:2]) <= 0.65 and (not visits or visits[-1] != nearest):
            assert cells[nearest] > 0
            cells[nearest] -= 1
            visits.append(nearest)
            if nearest in walk.portals:
                exit_tile = walk.portals[nearest]
                ui.minimap.position = exit_tile[:2]
                cells[exit_tile] -= 1
                visits.append(exit_tile)

    ui._mg_move_to = move
    walk._pulse = pulse

    def count():
        return (sum(cells[p] == 0 for p in cells if p not in walk.portals), walk.total) if visits else None

    walk._count = count
    assert walk.walk(path)
    assert all(value == 0 for value in cells.values())
    ui.appear_then_click.assert_not_called()


@pytest.mark.parametrize('drifted', [False, True])
def test_20082_turn_rejects_bad_camera_and_retouch_of_tile_9(monkeypatch, drifted):
    walk, path = _board(20082)
    walk._last_heading = 277.
    # Turn at tile 11. The old controller accepted a lateral slide to tile 9 because both
    # axis endpoints were still within 2.25 m, then steered back after the game reset.
    start = (112.98, 1153.76)
    end = (114.61, 1154.60) if drifted else path[11][:2]

    def fix(pos, camera):
        return SimpleNamespace(position=pos, similarity=0.98, inlier=0.54, camera=camera)

    walk._last_fix = fix(start, 108.)
    frames = iter([fix(start, 60.), fix(start, 108.), fix(start, 109.), fix(end, 108.), fix(end, 108.)])
    walk.ui.loop = lambda **kw: range(5)
    walk.ui.minimap.update = lambda *a, **k: next(frames)
    walk._pulse = Mock()
    monkeypatch.setattr('tasks.explore.minigames.tiles.Timer.reached', lambda self: True)
    assert walk._step(path[11], path[10]) is not drifted
    walk._pulse.assert_called_once()
    heading, seconds = walk._pulse.call_args.args
    assert -93. < heading < -89. and seconds == 0.95


@pytest.mark.parametrize('count, confirmed', [(7, False), (8, True), (9, False)])
def test_20082_coast_onward_from_tile_8_requires_matching_counter(monkeypatch, count, confirmed):
    walk, path = _board(20082)
    walk._following = path[8]
    walk._last_heading = 41.
    # 03:16:21-26. At the end of the second pulse the counter read 8/18, feet
    # 0.90 m along the next path and 0.47 m to its side.
    points = [(117.95, 1154.57), (117.08, 1154.58), (115.48, 1155.32)]
    samples = iter(SimpleNamespace(position=p, similarity=.98, inlier=.54, camera=108.)
                   for p in points for _ in range(2))
    walk.ui.loop = lambda **kw: range(6)
    walk.ui.minimap.update = lambda *a, **k: next(samples)
    walk._pulse = Mock()
    monkeypatch.setattr('tasks.explore.minigames.tiles.Timer.reached', lambda self: True)
    assert walk._step(path[7], path[6])
    assert walk._pulse.call_count == 2
    assert walk._pulse.call_args.args[1] < 0.45
    walk.ui.minimap.update = lambda *a, **k: SimpleNamespace(position=points[-1], similarity=.98, inlier=.54)
    walk._count = lambda: (count, 18)
    assert walk._progress(path[:8], path, False) is confirmed


def test_20082_brakes_before_straight_entry_to_corner(monkeypatch):
    walk, path = _board(20082)
    walk._following = path[9]
    walk._last_heading = 283.
    walk.speed = .95
    fixes = iter(SimpleNamespace(position=p, similarity=.98, inlier=.54, camera=118.)
                 for p in [(116.23, 1154.56), path[8][:2]] for _ in range(2))
    walk.ui.loop = lambda **kw: range(4)
    walk.ui.minimap.update = lambda *a, **k: next(fixes)
    walk._pulse = Mock()
    monkeypatch.setattr('tasks.explore.minigames.tiles.Timer.reached', lambda self: True)
    assert walk._step(path[8], path[7])
    walk._pulse.assert_called_once()
    heading, seconds = walk._pulse.call_args.args
    assert 168. < heading < 175. and .84 < seconds <= .95


@pytest.mark.parametrize('bad', ['none', 'ahead', 'reset', 'lateral', 'unchanged', 'global'])
def test_20082_rejoin_corner_once_before_tile_ten_with_fresh_nine_of_eighteen(monkeypatch, bad):
    walk, path = _board(20082)

    def fix(p):
        return SimpleNamespace(position=p, local=bad != 'global', camera=118., similarity=.99, inlier=.47)

    # 08:41:43 to 08:41:45: 9/18 remained visible throughout the
    # 0.64m coast at the corner. A later correction must stay on 9->10.
    walk.ui.minimap.update = lambda *a, **k: fix((114.56, 1155.40))
    walk._count = lambda: (9, 18)
    assert walk._progress(path[:9], path, False)
    missed = (113.92, 1155.39) if bad != 'lateral' else (114., 1154.7)
    after = missed if bad == 'unchanged' else (114.55, 1154.65)
    frames = iter(fix(p) for p in (missed, after, path[9][:2]) for _ in range(2))
    walk.ui.loop = lambda **kw: range(6)
    walk.ui.minimap.update = lambda *a, **k: next(frames)
    walk._pulse = Mock()
    walk._count = lambda: {'ahead': (10, 18), 'reset': None}.get(bad, (9, 18))
    monkeypatch.setattr('tasks.explore.minigames.tiles.Timer.reached', lambda self: True)
    assert walk._step(path[9], path[8]) is (bad == 'none')
    if bad == 'none':
        assert walk._pulse.call_count == 2
        heading, duration = walk._pulse.call_args_list[0].args
        assert 12. < heading < 18. and duration == .4
    elif bad == 'unchanged':
        walk._pulse.assert_called_once()
    else:
        walk._pulse.assert_not_called()


@pytest.mark.parametrize('pl,number,start,edge,lit', [
    (10176, 1, (-264.36, 391.25), (-265.85, 391.14), 1),
    (20082, 8, (117.21, 1154.57), (116.38, 1155.39), 8),
    (20208, 9, (478.58, 1210.25), (477.76, 1211.03), 5),
])
def test_t08_real_lit_edges_wait_for_the_counter_before_pushing_again(monkeypatch, pl, number, start, edge, lit):
    walk, path = _board(pl)
    ui = walk.ui
    expected = (lit, walk.total)
    walk._expected = expected
    current = path[number - 1]
    samples = iter(SimpleNamespace(position=p, local=True, camera=120., similarity=.98, inlier=.55)
                   for p in (start, start, edge, edge, edge, edge, path[number][:2], path[number][:2]))
    ui.minimap.update = lambda *a, **k: next(samples)
    walk._pulse = Mock()
    walk._count = lambda: expected
    monkeypatch.setattr('tasks.explore.minigames.tiles.Timer.reached', lambda self: True)
    assert walk._step(current, path[number - 2] if number > 1 else None)
    walk._pulse.assert_called_once()
    assert walk._progress(path[:number], path, False)
    assert walk._step(path[number], current)
    assert walk._pulse.call_count == 2


@pytest.mark.parametrize('count', [None, (7, 18), (9, 18), (8, 17)])
def test_20082_no_wider_turn_from_an_unconfirmed_edge(monkeypatch, count):
    walk, path = _board(20082)
    positions = iter([(117.21, 1154.57)] * 2 + [(116.38, 1155.39)] * 2)
    walk.ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=next(positions), local=True, camera=107., similarity=.98, inlier=.52)
    walk._expected = (8, 18)
    walk._count = lambda: count
    walk._pulse = Mock()
    monkeypatch.setattr('tasks.explore.minigames.tiles.Timer.reached', lambda self: True)
    assert not walk._step(path[7], path[6])
    walk._pulse.assert_called_once()


def test_20208_visit_only_checks_the_edge_for_a_real_count_increment():
    walk, path = _board(20208)
    walk.ui.minimap.position = path[0][:2]
    walk._count = lambda: (1, 10)
    expected = []
    walk._step = lambda *args: not expected.append(walk._expected)
    walk._progress = lambda *args: True
    assert walk._walk(path)
    # The first visit to each double and both portals are excluded.
    assert expected == [None if n is None else (n, 10)
                        for n in (None, None, 2, 3, None, None, 4, None, 5, 6, 7, 8, 9, 10)]


@pytest.mark.parametrize('bad', [
    'turned', 'shifted', 'flat', 'wrong_stride', 'wrong_tile', 'far', 'missing', 'small_jump', None,
])
def test_10176_cone_jump_needs_both_verified_motion_and_unchanged_scenery(bad):
    import numpy as np

    from tasks.explore.minigames.tiles import _stride_camera

    _, path = _board(10176)
    tile = path[13]
    rng = np.random.default_rng(42)
    before = rng.integers(10, 220, size=(81, 370), dtype=np.uint8)
    if bad == 'flat':
        before.fill(133)
    after = np.roll(before, 2, axis=1)
    if bad == 'turned':
        after = rng.integers(10, 220, size=(81, 370), dtype=np.uint8)
    if bad == 'shifted':
        after = np.roll(before, 12, axis=1)
    if bad == 'missing':
        after = None
    heading = 184. if bad == 'wrong_stride' else 260.5
    ref = (tile, (-269.95, 393.13), heading, 79., before)
    point = (-272.71, 393.87) if bad == 'far' else (-272.02, 392.56)
    yaw = 71. if bad == 'small_jump' else 19.
    assert _stride_camera(ref, path[12] if bad == 'wrong_tile' else tile, point, yaw, after) == (
        yaw if bad else 79.)


def test_10176_uses_the_verified_heading_to_exit_tile_fourteen(monkeypatch):
    import numpy as np

    from tasks.explore.minigames import tiles

    walk, path = _board(10176)
    ui = walk.ui
    ui.device.image = np.random.default_rng(18).integers(0, 256, size=(720, 1280, 3), dtype=np.uint8)
    monkeypatch.setattr(tiles.Timer, 'reached', lambda self: True)
    walk._pulse = Mock()
    walk._count = lambda: (14, 29)
    walk._expected = (14, 29)

    def fix(x, z, yaw):
        return SimpleNamespace(position=(x, z), camera=yaw, local=True, similarity=.98, inlier=.75)

    # U, PL10176: the last two fixes are both wrong by about 60 degrees.
    # The character had just moved 2.15m on the expected heading (255°).
    start = fix(-269.95, 393.13, 79.)
    edge = fix(-272.02, 392.56, 19.)
    target = fix(-272.96, 392.56, 19.)
    fixes = iter([start, start, edge, edge, edge, edge, target, target])
    ui.minimap.update = lambda *a, **k: next(fixes)
    assert walk._step(path[13], path[12])
    assert walk._progress(path[:14], path, False)
    walk._expected = (15, 29)
    assert walk._step(path[14], path[13])
    assert walk._pulse.call_count == 2
    assert walk._pulse.call_args.args[0] == pytest.approx(193.7, abs=.2)
    # The geometrical correction grants no counter credit.
    assert not walk._progress(path[:15], path, False)


@pytest.mark.parametrize('bad', [
    'one_stride', 'wrong_way', 'corner', 'wrong_tile', 'yaw', 'unrelated', 'sideways', 'shift', 'flat', None,
])
def test_10176_two_stride_recheck_requires_motion_and_the_centre_in_both_views(bad):
    import numpy as np

    from tasks.explore.minigames.tiles import _stride_camera

    _, path = _board(10176)
    rng = np.random.default_rng(26)
    now = rng.integers(10, 225, size=(81, 370), dtype=np.uint8)
    if bad == 'flat':
        now[:, 125:245] = 128
    before = now.copy()
    before[:, :104] = rng.integers(10, 225, size=(81, 104), dtype=np.uint8)
    earlier = np.roll(now, 2, axis=1)
    if bad == 'unrelated':
        earlier = rng.integers(10, 225, size=now.shape, dtype=np.uint8)
    elif bad == 'shift':
        earlier = np.roll(now, 8, axis=1)
    elif bad == 'sideways':
        before[:, 135:235] = rng.integers(10, 225, size=(81, 100), dtype=np.uint8)
    old_pos = (-269.91, 393.22)
    if bad == 'wrong_way':
        old_pos = (-272.6, 393.22)
    if bad == 'corner':
        old_pos = (-271.25, 394.1)
    older = (path[11] if bad == 'wrong_tile' else path[13], old_pos,
             180. if bad == 'corner' else 258., 67. if bad == 'yaw' else 79., earlier)
    last = (path[14], (-271.27, 392.55), 270., 79., before)
    result = _stride_camera(last, path[14], (-272.78, 392.63), 20., now, None if bad == 'one_stride' else older)
    assert result == (79. if bad is None else 20.)


def test_10176_step_sixteen_keeps_the_verified_heading_through_tree_parallax(monkeypatch):
    import numpy as np

    from tasks.explore.minigames import tiles

    walk, path = _board(10176)
    ui = walk.ui
    monkeypatch.setattr(tiles.Timer, 'reached', lambda self: True)
    walk._pulse = Mock()
    rng = np.random.default_rng(12)
    scene = rng.integers(10, 225, size=(720, 1280, 3), dtype=np.uint8)
    ui.device.image = scene
    scene_after = scene.copy()
    scene_after[:, :463] = rng.integers(10, 225, size=(720, 463, 3), dtype=np.uint8)

    def fix(x, z, yaw):
        return SimpleNamespace(position=(x, z), camera=yaw, local=True, similarity=.98, inlier=.75)

    # 17:17:47–17:17:57. The last two cones agreed with each other
    # while the previous two measured strides still supported 79 degrees.
    for n, start, end in [
        (14, fix(-269.91, 393.22, 79.), fix(-271.27, 392.55, 22.)),
        (15, fix(-271.27, 392.55, 22.), fix(-272.78, 392.63, 20.)),
        (16, fix(-272.78, 392.63, 20.), fix(-274.43, 392.25, 20.)),
    ]:
        if n == 16:
            ui.device.image = scene_after
        walk._expected = (n, 29)
        walk._count = lambda k=n: (k, 29)
        fixes = iter([start] * (1 if walk._last_fix else 2) + [end] * 3)
        ui.minimap.update = lambda *a, **k: next(fixes)
        assert walk._step(path[n-1], path[n-2])
        assert walk._progress(path[:n], path, False)
    assert walk._pulse.call_count == 3
    assert walk._pulse.call_args.args[0] == pytest.approx(181., abs=.5)


def _enclosed_board(bad=''):
    import numpy as np

    walk, path = _board(10193)
    ui = walk.ui
    ui._mg_move_to = Mock(return_value=True)
    # 13:40:12, just before the new board emerged. The last approach
    # position is on the side of tile 6. The player stops on the starter.
    before = (-251.21, -321.36)
    here = (-251.83, -320.78)
    if bad == 'wrong_approach':
        before = path[1][:2]
    if bad == 'unknown_approach':
        before = path[0][:2]
    if bad == 'standing_off':
        here = path[5][:2]
    ui.nav_height_here = lambda p: None if bad == 'no_height' else (103.24 if bad == 'lower' else 257.69)
    ui.minimap.update = Mock(side_effect=[
        SimpleNamespace(plane=100000 if bad != 'plane' else 101000, camera=c,
                        position=p, local=bad != 'global', similarity=.97, inlier=.69)
        for p, c in [(before, 78.), (here, 78.), (here, 95. if bad == 'turn' else 78.)]
    ])
    ui.device.image = np.full((720, 1280, 3), 38, np.uint8)
    # Relative intensity only, no fixed shade, and no real player images.
    ui.device.image[584:642, 588:652] = 92
    if bad != 'missing_light':
        ui.device.image[552:610, 795:862] = 99
    if bad == 'ambiguous':
        ui.device.image[610:662, 375:439] = 96
    ui.loop = lambda **kw: range(2)
    walk._count = Mock(side_effect=[(2, 28), (3, 28) if bad == 'count_changed' else (2, 28)])
    return walk, path


@pytest.mark.parametrize('bad', [
    'unknown_approach', 'wrong_approach', 'standing_off', 'turn', 'count_changed', 'missing_light',
    'ambiguous', 'lower', 'no_height', 'plane', 'global', 'no_route', 'duplicate', 'diagonal',
])
def test_10193_two_lit_tiles_cannot_identify_the_approach_alone(monkeypatch, bad):
    from tasks.explore.minigames import data

    walk, path = _enclosed_board(bad)
    if bad in ('no_route', 'duplicate', 'diagonal'):
        invalid = {'no_route': None, 'duplicate': [0] * 27, 'diagonal': [0, 2, 1, *range(3, 27)]}
        monkeypatch.setattr(data, 'solve_tile_hamiltonian_path', lambda *a, **k: invalid[bad])
    assert walk._entered_pair(path) is None
    assert walk._last_fix is None
    walk.ui._mg_move_to.assert_not_called()
    walk.ui.appear_then_click.assert_not_called()


@pytest.mark.parametrize('bad', ['', 'rival', 'one', 'too_far', 'wrong_count'])
def test_10193_daylight_needs_two_blue_lit_pads_and_two_duller_neighbours(bad):
    import numpy as np

    walk, path = _enclosed_board()
    here = (-251.82, -321.22) if bad != 'too_far' else (-251.76, -321.34)
    walk.ui.minimap.update = Mock(side_effect=[
        SimpleNamespace(plane=100000, camera=85.6, position=p, local=True, similarity=.97, inlier=.69)
        for p in [(-251.22, -321.37), here, here]
    ])
    # 15:18:55: both lit and unlit stones are about as bright as the grass.
    frame = np.full((720, 1280, 3), (184, 187, 200), dtype=np.uint8)
    frame[582:635, 535:594] = (178, 191, 216)
    if bad != 'one':
        frame[545:599, 731:793] = (173, 188, 218)
    if bad == 'rival':
        frame[505:562, 430:495] = (173, 188, 218)
    walk.ui.device.image = frame
    walk._count = Mock(side_effect=[(2, 28), (1, 28) if bad == 'wrong_count' else (2, 28)])
    result = walk._entered_pair(path)
    if bad:
        assert result is None
    else:
        assert result[:2] == [path[5], path[0]]
        assert len(result) == len(set(result)) == 28 and set(result) == set(path)
    walk.ui.appear_then_click.assert_not_called()
    walk.ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('shift, second_shift, valid', [(0, 0, True), (-5, -5, True), (0, -4, False),
                                                         (0, None, False), (None, 0, False)])
def test_20208_bright_grass_counter_requires_two_registered_anchors(monkeypatch, shift, second_shift, valid):
    import numpy as np

    from module.base.button import get_button
    from tasks.explore.minigames import tiles

    walk, _ = _board(20208)
    frame = np.full((720, 1280, 3), 191, dtype=np.uint8)
    for asset, offset in ((tiles.MG_SUBMAP_CHALLENGE_CHECK, shift), (MG_SUBMAP_RESTART, second_shift)):
        if offset is not None:
            template = get_button(asset).templates[0]
            x, y, right, bottom = template.area
            frame[y:bottom, x + offset:right + offset] = template.image
    walk.ui.appear = lambda *a, **k: False
    walk.ui.device.image = frame
    monkeypatch.setattr(OCR_TILE_COUNT, 'ocr_single_line', lambda _: (1, 9, 10))
    assert walk._count() == ((1, 10) if valid else None)
    monkeypatch.setattr(OCR_TILE_COUNT, 'ocr_single_line', lambda _: (1, 27, 28))
    monkeypatch.setattr(OCR_TILE_COUNT_TIGHT, 'ocr_single_line', lambda _: (1, 27, 28))
    assert walk._count() is None
    assert not tiles._tile_hud_on_bright_ground(frame[:500])
    walk.ui.appear_then_click.assert_not_called()


def test_10193_solves_only_the_unlit_remainder_from_the_actual_starter():
    walk, path = _enclosed_board()
    walk._count = Mock(side_effect=[None, (2, 28), (2, 28)])
    original = path.copy()
    moves = []
    checks = []

    def step(tile, previous):
        assert tile not in (original[5], original[0])
        assert 1.2 <= math.dist(previous[:2], tile[:2]) <= 1.8
        assert walk._expected == (len(moves) + 3, 28)
        moves.append(tile)
        return True

    def progress(visited, route, final):
        assert route[:2] == [original[5], original[0]]
        assert visited == [original[5], original[0], *moves]
        checks.append((len(visited), final))
        return True

    walk._step, walk._progress = step, progress
    assert walk.walk(path)
    assert original == path
    assert len(moves) == len(set(moves)) == 26
    assert set(moves) | {path[5], path[0]} == set(path)
    assert checks == [(n, n == 28) for n in range(3, 29)]
    walk.ui._mg_move_to.assert_called_once()
    walk.ui.appear_then_click.assert_not_called()


def test_20208_starter_lit_before_approach_must_reenter_after_reset():
    walk, path = _board(20208)
    ui = walk.ui
    ui.minimap.position = (475.27, 1215.90)
    approaches = []

    def move(_plane, stage, **kw):
        approaches.append(stage)
        ui.minimap.position = stage[:2]
        return True

    ui._mg_move_to = move
    walk._count = lambda: (1, 10) if len(approaches) < 2 else None
    steps = []

    def step(tile, previous):
        assert tile == path[0] and previous is None
        ui.minimap.position = tile[:2]
        steps.append(tile)
        return True

    walk._step = step

    def progress(*args):
        walk._hud = False
        walk._count = lambda: None
        return False

    walk._progress = progress
    assert not walk.walk(path)
    assert steps == [path[0], path[0]]
    assert approaches == [entry_approach(path, walk.spec.plane)] * 2
    ui.appear_then_click.assert_not_called()


def test_counter_ignores_lag_and_does_not_confuse_ocr_failure_with_a_hidden_hud():
    walk, path = _board(10172)
    counts = iter([(1, 14), (1, 14), (2, 14), (2, 14)])
    walk._count = lambda: next(counts)
    assert walk._progress(path[:2], path, False)
    walk._count = lambda: None
    walk._hud = True
    assert not walk._progress(path, path, True)


@pytest.mark.parametrize('number, hud, done', [(12, False, True), (12, True, False), (11, False, False)])
def test_20205_a_slide_past_the_last_tile_counts_once_the_goal_is_gone(number, hud, done):
    walk, path = _board(20205)
    assert len(path) == 12
    walk.ui.minimap.position = path[0][:2]
    walk.ui._mg_move_to = lambda *args, **kw: True
    walk._count = lambda: None
    steps = []
    walk._step = lambda *args: steps.append(args) or len(steps) != number
    progress = walk._progress

    def count():
        walk._hud = hud
        return None

    def check(visited, path, final):
        walk._count = count
        return progress(visited, path, final) if len(steps) == number else True

    walk._progress = check
    assert walk._walk(path) is done


def test_10172_restarts_a_confirmed_dirty_start_only_once():
    walk, path = _board(10172)
    walk._walk = Mock(return_value=False)
    counts = iter([(2, 14), (2, 14), (1, 14), (1, 14)])
    walk._hud = True
    walk._count = lambda: next(counts)
    assert not walk.walk(path)
    assert walk._walk.call_count == 2
    walk.ui.appear_then_click.assert_called_once_with(MG_SUBMAP_RESTART)


@pytest.mark.parametrize('count, centred', [(1, True), (2, False)])
def test_10172_hop_stops_on_lit_edge_then_centres_without_a_second_jump(monkeypatch, count, centred):
    # 00:32:49-57: west staging point, two attempts at the rim, short hop to the starter edge.
    walk, path = _board(10172)
    points = [(-538.09, 189.79), (-536.74, 189.21), (-536.74, 189.24), (-536.12, 189.20), path[0][:2]]
    samples = iter(SimpleNamespace(position=p, similarity=0.97, inlier=0.7, camera=235.)
                   for p in points for _ in range(2))
    walk.ui.loop = lambda **kw: range(10)
    walk.ui.minimap.update = lambda *a, **k: next(samples)
    walk._count = lambda: (1, 14) if walk._pulse.call_count <= 2 else (count, 14)
    walk._pulse = Mock()
    monkeypatch.setattr('tasks.explore.minigames.tiles.Timer.reached', lambda self: True)
    assert walk._step(path[0], None) is centred
    assert sum(c.kwargs.get('hop', False) for c in walk._pulse.call_args_list) == 1
    assert walk._pulse.call_count == 3 + int(centred)
    if centred:
        assert 0.25 < walk._pulse.call_args.args[1] < 0.55


def test_20208_waits_for_the_hud_after_a_hop_that_set_the_round_back(monkeypatch):
    # JP 12-31 13:30: she had lit the starter before, hopped onto it again and the HUD was gone for some seconds
    walk, path = _board(20208)
    points = [(475.28, 1210.07), (474.64, 1210.91), (474.64, 1210.91), (477.04, 1211.74), path[0][:2]]
    samples = iter(SimpleNamespace(position=p, similarity=0.97, inlier=0.7, camera=135.)
                   for p in points for _ in range(2))
    walk.ui.loop = lambda **kw: range(10)
    walk.ui.minimap.update = lambda *a, **k: next(samples)
    looks = []

    def count():
        walk._hud = False
        if not any(c.kwargs.get('hop') for c in walk._pulse.call_args_list):
            return 1, 10
        looks.append(1)
        return (1, 10) if len(looks) > 3 else None

    walk._count = count
    walk._pulse = Mock()
    monkeypatch.setattr('tasks.explore.minigames.tiles.Timer.reached', lambda self: True)
    assert walk._step(path[0], None) and len(looks) == 4


@pytest.mark.parametrize('count, hop', [(None, False), ((1, 10), True), ((1, 12), False), ((2, 10), False)])
def test_20208_sideways_slide_at_bank_requires_verified_starter(monkeypatch, count, hop):
    walk, path = _board(20208)
    # 00:52:47-53: moved sideways in the water, but made no progress towards the board.
    points = [(473.58, 1210.91), (474.56, 1210.89), (474.59, 1211.70), (475.48, 1211.54), path[0][:2]]
    samples = iter(SimpleNamespace(position=p, similarity=0.98, inlier=0.65, camera=86.)
                   for p in points for _ in range(2))
    walk.ui.loop = lambda **kw: range(10)
    walk.ui.minimap.update = lambda *a, **k: next(samples)
    walk._count = lambda: count
    walk._pulse = Mock()
    monkeypatch.setattr('tasks.explore.minigames.tiles.Timer.reached', lambda self: True)
    assert walk._step(path[0], None) is hop
    jumps = [c.args[1] for c in walk._pulse.call_args_list if c.kwargs.get('hop')]
    if hop:
        assert len(jumps) == 1 and 0.39 <= jumps[0] <= 0.42
    else:
        assert not jumps


@pytest.mark.parametrize('digits,expected', [
    ('7110', (7, 10)), ('7／10', (7, 10)), ('7/10', (7, 10)), ('7 1 10', (7, 10)),
    ('7111', None), ('7/18', None), ('11110', None), ('7710', None), ('01710', None), ('Lv7110', None),
])
def test_20208_bright_grass_repairs_only_a_full_counter_with_matching_board_size(monkeypatch, digits, expected):
    walk, _ = _board(20208)
    walk.ui.appear = lambda *a, **k: True
    for counter in (OCR_TILE_COUNT, OCR_TILE_COUNT_TIGHT):
        parsed = counter.format_result(digits)
        monkeypatch.setattr(counter, 'ocr_single_line', lambda _, value=parsed: value)
    assert walk._count() == expected


def test_20208_two_confirmed_sevens_move_on_but_one_seven_does_not(monkeypatch):
    walk, path = _board(20208)
    walk.ui.appear = lambda *a, **k: True
    walk.ui.loop = lambda **kw: range(2)
    for first, result in [('6110', False), ('7110', True)]:
        values = iter([first, '7110'])
        monkeypatch.setattr(OCR_TILE_COUNT, 'ocr_single_line', lambda _: OCR_TILE_COUNT.format_result(next(values)))
        assert walk._progress(path[:5] + [walk.portals[path[4]]] + path[5:11], path, False) is result


def test_20208_tight_counter_recovers_missed_slash_only_with_expected_total(monkeypatch):
    walk, _ = _board(20208)
    walk.ui.appear = lambda *a, **kw: True
    monkeypatch.setattr(OCR_TILE_COUNT, 'ocr_single_line', lambda _: (0, 0, 0))
    monkeypatch.setattr(OCR_TILE_COUNT_TIGHT, 'ocr_single_line', lambda _: (1, 9, 10))
    assert walk._count() == (1, 10)
    monkeypatch.setattr(OCR_TILE_COUNT_TIGHT, 'ocr_single_line', lambda _: (1, 11, 12))
    assert walk._count() is None


@pytest.mark.parametrize('count', [None, (1, 14), (2, 11), (14, 14)])
def test_no_restart_without_verified_partial_board(count):
    walk, path = _board(10172)
    walk._count = lambda: count
    assert not walk._restart_entry()
    walk.ui.appear_then_click.assert_not_called()


def test_restart_is_not_a_success_and_cannot_dismiss_an_unrelated_overlay():
    walk, path = _board(10172)
    walk._walk = Mock(return_value=False)
    walk.ui.is_in_main = lambda: not walk.ui.appear_then_click.called
    walk._count = lambda: (2, 14)
    assert not walk.walk(path)
    walk._walk.assert_called_once()
    assert walk.ui.appear_then_click.call_count == 1


def test_pl10172_dry_starter_accepts_sideways_slide_before_hud(monkeypatch):
    walk, path = _board(10172)
    points = [(-538.03, 189.87), (-536.75, 189.26), (-536.70, 189.78), path[0][:2]]
    samples = iter(SimpleNamespace(position=p, similarity=.97, inlier=.7, camera=235.)
                   for p in points for _ in range(2))
    walk.ui.loop = lambda **kw: range(8)
    walk.ui.minimap.update = lambda *a, **k: next(samples)
    walk._count = lambda: None
    walk._pulse = Mock()
    monkeypatch.setattr('tasks.explore.minigames.tiles.Timer.reached', lambda self: True)
    assert walk._step(path[0], None)
    assert [c.kwargs.get('hop', False) for c in walk._pulse.call_args_list] == [False, False, True]


def test_pl10172_opens_visible_chest_before_walking_inside_its_indicator():
    from tasks.explore.minigames.tiles import claim_tile_chest

    walk, _ = _board(10172)
    ui = walk.ui
    ui.chest_count = 0
    ui.is_field_combat = ui._mg_is_challenge_hud = lambda: False
    ui.minimap.update = lambda *a, **k: SimpleNamespace(position=(-533.05, 191.21), similarity=.96, inlier=.75)
    ui.interact_until_gone = Mock(return_value=True)
    ui._mg_move_to = Mock()
    assert claim_tile_chest(ui, walk.spec)
    assert ui.chest_count == 1
    ui._mg_move_to.assert_not_called()


def test_tile_claim_cannot_use_an_unrelated_prompt_or_active_board(monkeypatch):
    from tasks.explore.minigames.tiles import claim_tile_chest

    walk, _ = _board(10172)
    ui = walk.ui
    ui.is_field_combat = lambda: False
    ui._mg_is_challenge_hud = lambda: True
    ui.interact_until_gone = Mock()
    assert not claim_tile_chest(ui, walk.spec, resume=True)
    ui._mg_is_challenge_hud = lambda: False
    ui.minimap.update = lambda *a, **k: SimpleNamespace(position=(-539., 190.3), similarity=.96, inlier=.75)
    monkeypatch.setattr('tasks.chest.indicator.chest_indicators', lambda ui: [SimpleNamespace(distance=11)])
    assert not claim_tile_chest(ui, walk.spec, resume=True)
    ui.interact_until_gone.assert_not_called()
