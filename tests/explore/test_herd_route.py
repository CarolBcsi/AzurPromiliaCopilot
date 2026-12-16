"""Approaches to Guagua in PL20002 and the first animal in PL20004."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import dulu, escort, herd_route
from tasks.explore.minigames.cage_route import _clear_flight, _clear_pad, _floor
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.route.navmesh import LinkPoint
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED, SKIP


@pytest.fixture
def field(monkeypatch):
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.nav_walk = lambda pid=101000: load_walk(pid)
    ui.nav_gates_closed = lambda _: []
    ui.nav_fly_has_stamina = False
    ui._nav_fly_plane_confirmed = {101000}
    ui.minimap = SimpleNamespace(plane=101000, position=(658., 576.53))
    monkeypatch.setattr(herd_route, 'game_lang', lambda: 'cn')
    return ui, minigame_spec(20002)


def test_20002_measured_talk_position_is_clear_on_the_approach_from_gondolo(field):
    ui, spec = field
    target = spec.to_route_target()
    walk = ui.nav_walk()
    npc = spec.object_world_pos(spec.objects_by_tag('npc')[0])
    assert not _clear_pad(walk, target.position, target.height)
    assert not _clear_pad(walk, npc[:2], npc[2])
    assert walk.line((378.30, 398.38), npc[:2]).is_blocked
    assert _floor(walk.mesh, (379.98, 400.83)) is None
    pad = herd_route.herd_route_target(ui, target)
    assert pad.position == (393.2, 409.1)
    assert pad.height == pytest.approx(206.15, abs=.02)
    assert math.dist(pad.position, npc[:2]) == pytest.approx(2.09, abs=.02)
    assert _clear_pad(walk, pad.position, pad.height)
    assert _clear_flight(ui, spec.plane, walk.mesh, ui.minimap.position, pad.position, pad.height)
    assert pad.key == target.key and replace(pad, position=target.position, height=target.height) == target
    assert herd_route.herd_route_target(ui, pad) is pad


@pytest.mark.parametrize('bad', [
    'other', 'jp', 'glider', 'unknown', 'ground', 'no_mount', 'forbid', 'ambiguous', 'moved', 'gate_origin',
    'gate_pad', 'gate_npc', 'wall', 'hazard', 'roof', 'missing', 'unclear', 'outer_edge', 'layer', 'detour', 'drop',
])
def test_20002_keeps_original_if_either_site_or_the_walk_is_unsafe(field, monkeypatch, bad):
    ui, spec = field
    pad = (393.2, 409.1)
    npc = spec.object_world_pos(spec.objects_by_tag('npc')[0])[:2]
    target = spec.to_route_target()
    if bad == 'other':
        target = minigame_spec(20003).to_route_target()
    elif bad == 'jp':
        monkeypatch.setattr(herd_route, 'game_lang', lambda: 'jp')
    elif bad in ('glider', 'unknown'):
        ui.nav_fly_has_stamina = True if bad == 'glider' else None
    elif bad == 'ground':
        ui._collect_aerial_pass = False
    elif bad == 'no_mount':
        ui.map_mount = False
    elif bad == 'forbid':
        monkeypatch.setattr(herd_route, 'minigame_spec', lambda _: replace(spec, forbid_fly=True))
    elif bad == 'ambiguous':
        other = spec.objects_by_tag('npc')[0]
        monkeypatch.setattr(herd_route, 'minigame_spec', lambda _: replace(spec, objects=(*spec.objects, other)))
    elif bad == 'moved':
        target = replace(target, position=(393., 407.))
    elif bad.startswith('gate_'):
        blocked = {'gate_origin': target.position, 'gate_pad': pad, 'gate_npc': npc}[bad]
        ui.nav_gate_at = lambda _, p: p == blocked
    elif bad == 'wall':
        ui.nav_flight_clear_of_gates = lambda plane, a, b: b != npc
    elif bad == 'hazard':
        monkeypatch.setattr(herd_route, 'select_targets', lambda *a, **k: [SimpleNamespace(position=(395., 411.))])
    elif bad == 'roof':
        ui._nav_target_has_roof = lambda *a, **kw: True
    elif bad == 'missing':
        ui.nav_walk = lambda _: None
    elif bad == 'unclear':
        monkeypatch.setattr(herd_route, '_clear_pad', lambda *a: False)
    elif bad == 'outer_edge':
        monkeypatch.setattr(herd_route, '_floor', lambda m, p: None if math.dist(pad, p) > 2.5 else _floor(m, p))
    elif bad == 'layer':
        monkeypatch.setattr(herd_route, '_floor', lambda m, p: 214.6 if p == pad else _floor(m, p))
    elif bad in ('detour', 'drop'):
        points = [(389., 400.), npc] if bad == 'detour' else [LinkPoint(*npc, 'drop')]
        monkeypatch.setattr(ui.nav_walk().mesh, 'route', lambda a, b, **kw: SimpleNamespace(
            status='mesh', points=points if b == npc else [b]))
    assert herd_route.herd_route_target(ui, target) is target


@pytest.mark.parametrize('case', ['cn', 'jp', 'glider', 'unknown', 'no_flight', 'original_gate', 'pad_gate'])
def test_20002_sweep_only_selects_a_verified_cn_flight_and_checks_both_gates(field, monkeypatch, case):
    from tasks.explore import region_plan
    from tasks.explore.minigames import runner

    ui, spec = field
    target = spec.to_route_target()
    pad = herd_route.herd_route_target(ui, target)
    assert pad != target
    ui.mg_rest_enabled = False
    ui._region_options = lambda: (None, None, False)
    ui.nav_fly_has_stamina = {'glider': True, 'unknown': None}.get(case, False)
    ui.nav_fly_plane_allowed = lambda plane: case != 'no_flight'
    blocked = {'original_gate': target.position, 'pad_gate': pad.position}.get(case)
    ui.nav_gates_closed = lambda _: [SimpleNamespace(covers=lambda x, z: (x, z) == blocked)]
    ui.bigmap_plane_set = Mock(return_value=True)
    ui.world_teleports = lambda _: []
    ui.world_open_sky_teleports = lambda *a: []
    ui.route_run = Mock()
    choose = Mock(return_value=pad)
    monkeypatch.setattr(herd_route, 'herd_route_target', choose)
    monkeypatch.setattr(runner, 'game_lang', lambda: 'jp' if case == 'jp' else 'cn')
    monkeypatch.setattr(runner, 'minigame_targets', lambda *a, **k: [target])
    build = Mock(return_value=[])
    monkeypatch.setattr(region_plan, 'build_region_plan', build)
    monkeypatch.setattr(region_plan, 'log_region_plan', lambda *a, **k: None)
    monkeypatch.setattr(region_plan, 'group_targets_by_decisions', lambda *a, **k: [])
    ui.sweep_minigame_types([26], planes=[spec.plane], record=SimpleNamespace(filter=list, save=Mock()))
    if case in ('cn', 'pad_gate'):
        choose.assert_called_once_with(ui, target)
    else:
        choose.assert_not_called()
    if blocked:
        ui.bigmap_plane_set.assert_not_called()
        build.assert_not_called()
    else:
        assert build.call_args.args[1] == [pad if case == 'cn' else target]


@pytest.fixture
def meadow(field, monkeypatch):
    ui, _ = field
    spec = minigame_spec(20004)
    pen = spec.object_world_pos(spec.objects_by_tag('trigger')[0])
    animals = [spec.object_world_pos(o) for o in spec.objects_by_tag('qibo') if o.spawner == 112]
    ordered = escort._herd_order(animals, pen, [])
    ui.minimap.position = (408.9, 1120.5)
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        plane=spec.plane, position=ui.minimap.position, local=True, similarity=.98, inlier=.65)
    ui.loop = lambda **kw: range(2)
    ui.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))
    ui.appear = ui.is_combo = ui.is_field_combat = ui.is_auto_fighting = lambda *a: False
    ui.is_in_main = lambda: True
    ui.is_mounted = ui.is_flying = lambda: False
    ui.field_special_kibo = lambda: None
    ui.field_kibo_plates = lambda: []
    monkeypatch.setattr(dulu, 'escort_hud', lambda _: True)
    return ui, spec, ordered, pen


def test_20004_starts_on_dry_lane_with_clear_turn_and_lineup(meadow):
    ui, spec, ordered, pen = meadow
    mesh = ui.nav_walk().mesh
    assert ordered[0][:2] == (409.83, 1112.11)
    assert _floor(mesh, (407.61, 1102.36)) is None
    before = list(ordered)
    animal, side, rear = herd_route.first_herd_approach(ui, spec, ordered, pen)
    assert ordered == before and animal == ordered[1]
    assert animal[:2] == (399.78, 1132.6)
    assert side == pytest.approx((407., 1138., 241.27), abs=.02)
    assert rear == pytest.approx((396.25, 1139., 241.24), abs=.02)
    assert math.dist(rear[:2], animal[:2]) > 7.
    assert dulu._lineup(rear, animal, pen) == pytest.approx((392.21, 1137.47), abs=.02)


@pytest.mark.parametrize('bad', [
    'jp', 'other', 'missing', 'wrong_pen', 'single', 'global', 'weak', 'wrong_plane', 'away', 'moving', 'hud',
    'overlay', 'air', 'combat', 'wild', 'special', 'blocked', 'water', 'detour', 'link',
])
def test_20004_alternate_route_needs_clear_legs_and_a_local_start(meadow, monkeypatch, bad):
    ui, spec, ordered, pen = meadow
    if bad == 'jp':
        monkeypatch.setattr(herd_route, 'game_lang', lambda: 'jp')
    elif bad == 'other':
        spec = minigame_spec(12040)
    elif bad == 'missing':
        ordered.pop()
    elif bad == 'wrong_pen':
        pen = spec.pos
    elif bad == 'single':
        ui.loop = lambda **kw: range(1)
    elif bad in ('global', 'weak', 'wrong_plane', 'away', 'moving'):
        positions = iter([(408.9, 1120.5), (409.4, 1120.5)])
        ui.minimap.update = lambda *a, **k: SimpleNamespace(
            position=next(positions) if bad == 'moving' else (spec.pos[:2] if bad == 'away' else ui.minimap.position),
            plane=100000 if bad == 'wrong_plane' else spec.plane, local=bad != 'global',
            similarity=.98, inlier=.31 if bad == 'weak' else .65)
    elif bad == 'hud':
        monkeypatch.setattr(dulu, 'escort_hud', lambda _: False)
    elif bad == 'overlay':
        ui.appear = lambda *a: True
    elif bad == 'air':
        ui.is_flying = lambda: True
    elif bad == 'combat':
        ui.is_combo = lambda: True
    elif bad == 'wild':
        ui.field_kibo_plates = lambda: [object()]
    elif bad == 'special':
        ui.field_special_kibo = lambda: 'shiny'
    elif bad == 'blocked':
        ui.nav_flight_clear_of_gates = lambda plane, a, b: b != (396.25, 1139.)
    elif bad == 'water':
        monkeypatch.setattr(herd_route, '_floor', lambda m, p: None if p == (407., 1138.) else _floor(m, p))
    elif bad in ('detour', 'link'):
        via = ordered[0][:2] if bad == 'detour' else LinkPoint(405., 1131., 'drop')
        monkeypatch.setattr(ui.nav_walk(), 'plan', lambda a, b, **k: SimpleNamespace(status='mesh', points=[via, b]))
    assert herd_route.first_herd_approach(ui, spec, ordered, pen) is None


@pytest.mark.parametrize('case', ['drive', 'jp', 'no_route', 'special', 'plate', 'close', 'battle', 'left'])
def test_20004_solver_rechecks_before_sprinting_and_only_changes_the_first_drive(meadow, monkeypatch, case):
    from tasks.explore.minigames import camps
    from tests.explore.test_minigame_escort import _mock_drive, _ui

    field, spec, ordered, pen = meadow
    ui = _ui(spec)
    batches, drives = [], []
    plate_nearby = False
    monkeypatch.setattr(camps, '_close_plate', lambda _: plate_nearby)
    ui.device.image = field.device.image
    ui.nav_walk = field.nav_walk
    ui.nav_flight_clear_of_gates = lambda *a: True
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        plane=spec.plane, position=ui.minimap.position if batches else field.minimap.position,
        local=True, similarity=.98, inlier=.65)
    ui.is_combo = lambda: False
    ui.field_kibo_plates = lambda: []
    counts = iter([count for count in range(6) for _ in range(2)])
    monkeypatch.setattr(escort, '_herd_count', lambda *a: next(counts))
    monkeypatch.setattr(escort, 'game_lang', lambda: 'jp' if case == 'jp' else 'cn')
    approach = herd_route.first_herd_approach

    def choose(*args):
        nonlocal plate_nearby
        assert case != 'jp'
        route = approach(*args)
        assert route and route[0] == ordered[1]
        if case == 'special':
            ui.field_special_kibo = lambda: 'shiny'
        elif case == 'plate':
            ui.field_kibo_plates = lambda: [object()]
        elif case == 'close':
            plate_nearby = True
        elif case == 'battle':
            ui.is_field_combat = lambda: True
        elif case == 'left':
            ui.is_in_main = lambda: False
        return None if case == 'no_route' else route

    def sprint(plane, batch, **kwargs):
        assert plane == spec.plane and not ui.map_mount
        batches.append(batch)
        ui.minimap.position = batch[-1][0][:2]
        return True

    def drive(ui, animal, target, **kwargs):
        assert target == pen and kwargs.get('reference') is None
        drives.append(animal)
        return _mock_drive(ui, animal, target, **kwargs)

    monkeypatch.setattr(herd_route, 'first_herd_approach', choose)
    monkeypatch.setattr(escort, 'drive_dulu', drive)
    ui._mg_sprint_batch = sprint
    result = ui.solve_t26_dulu_herding(spec)
    assert not ui.fights and ui.map_mount
    if case in ('special', 'plate', 'close', 'battle', 'left'):
        assert result == (FAILED if case in ('battle', 'left') else SKIP)
        assert not drives and not batches and not ui.chest_count
        return
    assert result == DONE and ui.chest_count == 3
    assert len(batches) == 5
    assert drives == ([ordered[1], ordered[0], *ordered[2:]] if case == 'drive' else ordered)
    if case == 'drive':
        assert [(p[:2], radius) for p, radius in batches[0]] == [((407., 1138.), 2.), ((396.25, 1139.), 1.5)]
    for batch, animal in list(zip(batches, drives))[int(case == 'drive'):]:
        assert math.dist(batch[-1][0][:2], animal[:2]) == pytest.approx(10.)


@pytest.mark.parametrize('start', [(409.0, 1120.7), (408.1, 1123.1), (409.7, 1122.2), (409.1, 1122.2)])
def test_20004_recorded_arrivals_after_the_dialogue_take_the_northern_route(meadow, start):
    # Guagua's dialogue ends anywhere from 0.2 to 2.7 m from (408.9, 1120.5). Runs 8, 9 and 12
    # (1.6-2.7 m off) fell back to the nearest animal first and lost it at its rear (0/5);
    # runs 10 and 11 took the northern animal first (4/5 at 239 s).
    ui, spec, ordered, pen = meadow
    ui.minimap.position = start
    animal, _, _ = herd_route.first_herd_approach(ui, spec, ordered, pen)
    assert animal[:2] == (399.78, 1132.6)
