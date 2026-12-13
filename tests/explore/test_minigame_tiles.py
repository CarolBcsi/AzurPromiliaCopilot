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


def test_10172_restarts_a_confirmed_dirty_start_only_once():
    walk, path = _board(10172)
    walk._walk = Mock(return_value=False)
    counts = iter([(2, 14), (2, 14), (1, 14), (1, 14)])
    walk._hud = True
    walk._count = lambda: next(counts)
    assert not walk.walk(path)
    assert walk._walk.call_count == 2
    walk.ui.appear_then_click.assert_called_once_with(MG_SUBMAP_RESTART, similarity=0.78)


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
