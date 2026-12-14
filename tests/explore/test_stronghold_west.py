"""Approach PL11015 from the verified post-animation hollow, then use the original reward checks."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import stronghold as sh, stronghold_west as west
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED, SKIP


def _session():
    spec = minigame_spec(11015)
    target = spec.object_world_pos(spec.objects_by_spawner(6040909)[0])
    obstacles = sh._other_interactions(spec, target)
    point = sh.approach_point(target, obstacles)
    ui = Mock()
    ui.nav_walk.side_effect = load_walk
    ui.nav_gate_at.return_value = False
    ui.nav_flight_clear_of_gates.return_value = True
    ui.map_mount = True
    ui.nav_flying = ui.nav_riding = False
    ui.is_in_main.return_value = ui._has_nav_context.return_value = True
    ui.is_mounted.return_value = ui.is_flying.return_value = ui.appear.return_value = False
    ui.is_field_combat.return_value = ui.is_auto_fighting.return_value = ui.is_combo.return_value = False
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    return ui, spec, target, obstacles, point


def test_11015_short_xy_distance_is_a_long_directed_route_with_one_jump():
    ui, spec, target, obstacles, point = _session()
    walk = ui.nav_walk(spec.plane)
    assert 7.45 < math.dist(west.HOLLOW, point[:2]) < 7.55
    assert not sh._nest_path(ui, spec, west.HOLLOW, point)
    assert obstacles == [((-274.3, -117.2), 1.3)] and math.dist(point[:2], target[:2]) == pytest.approx(1.)
    for start in ((-283.1, -119.98), (-283.12, -119.99), (-283.14, -119.97)):
        base = west._floor(walk.mesh, start)
        path = walk.mesh.route(start, point[:2], heights=(base, target[2]))
        assert path.status == 'mesh' and 35.7 < walk.length(start, path.points) < 36.
        link, = [q for q in path.points if hasattr(q, 'kind')]
        assert link.kind == 'jump' and link.height == pytest.approx(1.3)
        assert west._route(ui, walk, start, west.NORTH)
        assert not west._route(ui, walk, start, west.BEND)
        assert not west._route(ui, walk, start, point[:2])
    assert west._route(ui, walk, west.NORTH, west.EAST)
    assert west._route(ui, walk, west.EAST, west.BEND)
    assert west._route(ui, walk, west.BEND, west.SHELF)
    assert west._route(ui, walk, west.SHELF, point[:2])
    assert not west._route(ui, walk, west.SHELF, obstacles[0][0])


@pytest.mark.parametrize('bad', [
    None, 'old', 'other', 'jp', 'groups', 'target', 'changed_egg', 'no_nav', 'mounted', 'flying', 'gate', 'wall',
    'missing', 'lower', 'jump', 'overlay', 'bar', 'wild', 'special', 'close', 'stale', 'one', 'global', 'weak',
    'moved', 'replan', 'interrupted', 'second_failed', 'attack', 'no_state', 'reward', 'exception',
])
def test_11015_each_stage_needs_safe_current_clearance_and_the_verified_pair(monkeypatch, bad):
    ui, spec, target, obstacles, point = _session()
    ui.index = ui.leg = 0
    ui.here = west.HOLLOW
    if bad == 'old':
        ui.here = west.SHELF
    if bad == 'other':
        spec = minigame_spec(11018)
    if bad == 'jp':
        monkeypatch.setattr(west, 'game_lang', lambda: 'jp')
    if bad == 'target':
        target = (*target[:2], 145.)
    if bad == 'changed_egg':
        obstacles.clear()
    if bad == 'no_nav':
        ui._has_nav_context.return_value = False
    if bad == 'flying':
        ui.nav_flying = True
    if bad == 'mounted':
        ui.is_mounted.return_value = True
    if bad == 'gate':
        ui.nav_gate_at.side_effect = lambda plane, p: p == west.SHELF
    if bad == 'wall':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'missing':
        ui.nav_walk.side_effect = lambda _: None
    if bad == 'jump':
        walk = ui.nav_walk(100000)
        plan = walk.plan

        def drop(a, b, **kwargs):
            route = plan(a, b, **kwargs)
            route.points[:] = [tuple(q) for q in route.points]
            return route

        monkeypatch.setattr(walk, 'plan', drop)

    def frames(**kw):
        for i in range(1 if bad == 'one' else 2):
            ui.index += 1
            ui.device.image[120:200, 300:420] = 38 if bad == 'stale' else 60 * (ui.index % 2)
            yield

    def fix(*args, **kw):
        p = ui.here
        if ui.leg == 1:
            p = {'moved': (-270., -115.), 'lower': west.HOLLOW}.get(bad, p)
        return SimpleNamespace(position=p, local=bad != 'global', plane=100000,
                               similarity=.61 if bad == 'weak' else .96, inlier=.77)

    def walk(wp):
        assert not ui.map_mount and wp.precise and wp.threshold == .55
        assert wp.position == (west.NORTH, west.EAST, west.BEND, west.SHELF)[ui.leg]
        if bad == 'exception':
            raise RuntimeError('interrupted')
        ui.leg += 1
        ui.here = wp.position
        if bad == 'replan':
            ui.nav_flight_clear_of_gates.return_value = False
        if bad == 'interrupted':
            ui.field_special_kibo.return_value = ('special',)
            assert wp.expected_end[0]()
            return ['interrupted']
        if bad == 'second_failed' and ui.leg == 2:
            return ['timeout']
        return ['arrive']

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = fix
    ui.goto_no_chest_detour.side_effect = walk
    ui.appear.side_effect = lambda _: bad == 'overlay' and ui.leg == 1
    ui.is_field_combat.side_effect = lambda: bad == 'attack' and ui.leg == 2
    ui.field_kibo_plates.side_effect = lambda: [1] if bad == 'wild' and ui.leg == 2 else []
    ui.field_special_kibo.return_value = ('special',) if bad == 'special' else None
    monkeypatch.setattr(west, '_close_plate', lambda _: bad == 'close' and ui.leg == 1)
    monkeypatch.setattr(sh, 'enemy_bars', lambda _: [1] if bad == 'bar' and ui.leg else [])
    monkeypatch.setattr(sh, '_objectives', lambda *a: {'no_state': None, 'reward': (1, 1)}.get(bad, (1, 0)))

    def run():
        return west.west_nest_return(ui, spec, fix(), target, point, obstacles, 2 if bad == 'groups' else 1)

    if bad == 'exception':
        with pytest.raises(RuntimeError, match='interrupted'):
            run()
    else:
        result = run()
        if bad in ('old', 'other', 'jp', 'groups', 'target', 'changed_egg'):
            assert result is None and not ui.leg
        elif bad:
            assert result == (SKIP if bad in ('wild', 'special', 'close', 'interrupted') else FAILED)
        else:
            assert result.position == west.SHELF and ui.leg == 4
            assert ui.nav_height_set.call_args.args[0] == pytest.approx(152.564, abs=.01)
    assert ui.map_mount is True
    ui.device.click.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui._goto_fly.assert_not_called()
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'skip', 'failed', 'empty', 'single', 'mixed', 'no_counter'])
def test_11015_return_is_not_a_reward_and_does_not_change_the_treasure_point(monkeypatch, bad):
    ui, spec, target, obstacles, point = _session()
    start = SimpleNamespace(plane=100000, local=True, position=west.HOLLOW, similarity=.96, inlier=.77)
    end = SimpleNamespace(plane=100000, local=True, position=west.SHELF, similarity=.96, inlier=.77)
    returned = Mock(return_value={'skip': SKIP, 'failed': FAILED}.get(bad, end))
    monkeypatch.setattr(west, 'west_nest_return', returned)
    ui.minimap.update.return_value = start
    ui._mg_move_to.return_value = True
    ui.loop.side_effect = lambda **kw: range(2)
    monkeypatch.setattr(sh, '_combat', lambda _: False)
    monkeypatch.setattr(sh, '_position', lambda *a: point[:2])
    monkeypatch.setattr(sh, '_objectives', lambda *a: (1, int(ui.device.click.called and bad != 'no_counter')))
    rows = iter([None if bad in ('single', 'empty') else (120, 'first'),
                 None if bad == 'empty' else (124 if bad == 'mixed' else 120, 'second')])
    monkeypatch.setattr(sh, '_treasure_row', lambda _: next(rows))
    assert sh._claim(ui, spec, target, 1) == (DONE if bad is None else SKIP if bad == 'skip' else FAILED)
    returned.assert_called_once_with(ui, spec, start, target, point, obstacles, 1)
    if bad in ('failed', 'skip'):
        ui._mg_move_to.assert_not_called()
    else:
        ui._mg_move_to.assert_called_once_with(spec.plane, point, threshold=.65, speed='walk', allow_fly=False,
                                               timeout=12.)
    if bad in (None, 'no_counter'):
        ui.device.click.assert_called_once_with('second')
    else:
        ui.device.click.assert_not_called()
