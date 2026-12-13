"""PL20237's covered first bowl and PL20239's approach to the second."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import fire_facing
from tasks.explore.minigames.cage_route import _clear_flight, _floor
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import OCR_MG_INTERACT, WorldMinigames
from tasks.map.route.navmesh import LinkPoint
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED, SKIP
from tests.explore.test_minigame_fire_altar import _altar


@pytest.fixture
def terrace(monkeypatch):
    target = minigame_spec(20237).to_route_target()
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.nav_walk = lambda pid=target.plane: load_walk(pid)
    ui.nav_gates_closed = lambda _: []
    ui.nav_fly_has_stamina = False
    ui._nav_fly_plane_confirmed = {target.plane}
    ui.minimap = SimpleNamespace(plane=target.plane, position=(227.894, 816.52))
    monkeypatch.setattr(fire_facing, 'game_lang', lambda: 'cn')
    return ui, target


def test_20237_terrace_is_above_the_failed_walk_and_before_the_roof(terrace):
    ui, target = terrace
    walk = ui.nav_walk()
    assert _floor(walk.mesh, (312.8, 595.6)) == pytest.approx(257.41, abs=.05)
    assert ui._nav_target_has_roof(target.plane, target.position, height=target.height)
    assert _floor(walk.mesh, target.position) is None
    pad = fire_facing.fire_route_target(ui, target)
    assert pad.position == (275., 617.) and pad.height == pytest.approx(279.55, abs=.05)
    assert math.dist(target.position, pad.position) == pytest.approx(6.5, abs=.02)
    assert replace(pad, position=target.position, height=target.height) == target
    assert pad.key == target.key and fire_facing.fire_route_target(ui, pad) is pad
    assert _clear_flight(ui, target.plane, walk.mesh, ui.minimap.position, pad.position, pad.height)
    assert ui._should_fly_shortcut(ui.minimap.position, pad.position, [pad.position], walk=walk, height=pad.height)


@pytest.mark.parametrize('bad', [
    'other', 'shifted', 'jp', 'glider', 'unknown', 'disabled', 'gate', 'wall', 'hazard', 'no_mesh',
    'water', 'ambiguous', 'roof', 'missing', 'bad_return', 'link',
])
def test_20237_no_staging_without_safe_floor_and_short_walk(terrace, monkeypatch, bad):
    ui, target = terrace
    if bad == 'other':
        target = minigame_spec(20239).to_route_target()
    elif bad == 'shifted':
        target = replace(target, position=(278.81, 612.45))
    elif bad == 'jp':
        monkeypatch.setattr(fire_facing, 'game_lang', lambda: 'jp')
    elif bad in ('glider', 'unknown'):
        ui.nav_fly_has_stamina = True if bad == 'glider' else None
    elif bad == 'disabled':
        ui._collect_aerial_pass = False
    elif bad == 'gate':
        ui.nav_gate_at = lambda _, p: p == (275., 617.)
    elif bad == 'wall':
        ui.nav_flight_clear_of_gates = lambda plane, a, b: b != target.position
    elif bad == 'hazard':
        monkeypatch.setattr(fire_facing, 'select_targets', lambda *a, **k: [SimpleNamespace(position=(274., 619.))])
    elif bad == 'no_mesh':
        ui.nav_walk = lambda *a: None
    elif bad == 'water':
        monkeypatch.setattr(ui.nav_walk(), 'line', lambda *a: SimpleNamespace(water=True))
    elif bad == 'ambiguous':
        monkeypatch.setattr(fire_facing, '_floor', lambda m, p: None if p == (279., 617.) else _floor(m, p))
    elif bad == 'roof':
        ui._nav_target_has_roof = lambda *a, **kw: True
    elif bad == 'missing':
        monkeypatch.setattr(fire_facing, '_floor', lambda m, p: None if 278.9 < p[0] and p[1] < 613.4 else _floor(m, p))
    elif bad in ('bad_return', 'link'):
        point = LinkPoint(*target.position, 'drop') if bad == 'link' else (278., 613.)
        monkeypatch.setattr(ui.nav_walk().mesh, 'route', lambda *a, **k: SimpleNamespace(status='mesh', points=[point]))
    assert fire_facing.fire_route_target(ui, target) is target


@pytest.mark.parametrize('case', ['original_gate', 'terrace_gate', 'cn', 'jp', 'unknown', 'glider'])
def test_20237_sweep_rechecks_gates_and_preserves_original_identity(terrace, monkeypatch, case):
    from tasks.explore import region_plan
    from tasks.explore.minigames import runner

    ui, target = terrace
    ui.mg_rest_enabled = False
    ui._region_options = lambda: (None, None, False)
    ui.nav_fly_has_stamina = {'glider': True, 'unknown': None}.get(case, False)
    blocked = {'original_gate': target.position, 'terrace_gate': (275., 617.)}.get(case)
    ui.nav_gates_closed = lambda _: [SimpleNamespace(covers=lambda x, z: (x, z) == blocked)] if blocked else []
    ui.bigmap_plane_set = Mock(return_value=True)
    ui.world_teleports = lambda _: []
    ui.world_open_sky_teleports = lambda *a: []
    ui.route_run = Mock()
    choose = Mock(wraps=fire_facing.fire_route_target)
    if blocked:
        choose = Mock(return_value=replace(target, position=(275., 617.), height=279.55))
    monkeypatch.setattr(fire_facing, 'fire_route_target', choose)
    monkeypatch.setattr(runner, 'game_lang', lambda: 'jp' if case == 'jp' else 'cn')
    monkeypatch.setattr(runner, 'minigame_targets', lambda *a, **k: [target])
    build = Mock(return_value=[])
    monkeypatch.setattr(region_plan, 'build_region_plan', build)
    monkeypatch.setattr(region_plan, 'log_region_plan', lambda *a, **k: None)
    monkeypatch.setattr(region_plan, 'group_targets_by_decisions', lambda *a, **k: [])
    ui.sweep_minigame_types([9], planes=[target.plane], record=SimpleNamespace(filter=list, save=Mock()))
    assert choose.call_count == int(case in ('cn', 'terrace_gate'))
    if blocked:
        ui.bigmap_plane_set.assert_not_called()
        build.assert_not_called()
    else:
        routed, = build.call_args.args[1]
        assert routed.position == ((275., 617.) if case == 'cn' else target.position)
        assert routed.key == target.key


@pytest.fixture
def second(monkeypatch):
    spec = minigame_spec(20239)
    node = spec.objects_by_tag('sz')[1]
    ui = _altar(spec, monkeypatch)
    ui.nav_walk = load_walk
    ui.nav_flight_clear_of_gates = lambda *a: True
    ui.nav_height_here = lambda _: 269.12
    ui.minimap.position = (652.74, 1174.4)
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.is_field_combat = ui.is_auto_fighting = ui.is_combo = ui.is_flying = ui.is_mounted = lambda: False
    ui.field_special_kibo = lambda: None
    ui.field_kibo_plates = lambda: []
    ui.clicked = ['调查']
    ui.device.click = ui.clicked.append
    ui.frame = 0
    pulse = Mock()
    monkeypatch.setattr(fire_facing, 'walk_pulse', pulse)
    monkeypatch.setattr(fire_facing, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [])

    def frames(**kw):
        for _ in range(5):
            ui.frame += 1
            ui.device.image[120, 240] = ui.frame
            yield None

    ui.loop = frames
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        plane=spec.plane, local=True, position=ui.minimap.position, similarity=.95, inlier=.73,
        camera=185. if ui.frame == 1 else 176., rotation=266. if pulse.called else 27.)
    return ui, spec, node, pulse


@pytest.mark.parametrize('bad', [
    'other', 'wrong_fire', 'jp', 'far', 'facing', 'frozen', 'moving', 'camera', 'no_heading', 'weak', 'global',
    'wrong_plane', 'combat', 'wild', 'special', 'close', 'popup', 'reset', 'row', 'floor', 'gate', 'lost_after',
    'wild_after', 'drift_after', 'missed', None,
])
def test_20239_only_two_stationary_empty_reads_can_trigger_one_turn(second, monkeypatch, bad):
    ui, spec, node, pulse = second
    update = ui.minimap.update

    def observe(*args, **kwargs):
        fix = update(*args, **kwargs)
        if bad == 'moving':
            fix.position = (652.74, 1174.4 + .25 * (ui.frame % 2))
        if bad == 'camera':
            fix.camera = 151. if ui.frame % 2 else 198.
        if bad == 'no_heading':
            fix.rotation = None
        if bad == 'weak':
            fix.inlier = .3
        if bad == 'global' or (bad == 'lost_after' and pulse.called):
            fix.local = False
        if bad == 'wrong_plane':
            fix.plane = 100000
        if bad == 'drift_after' and pulse.called:
            fix.position = (653.68, 1171.21)
        if bad == 'facing':
            fix.rotation = 265.
        if bad == 'missed':
            fix.rotation = 27.
        return fix

    ui.minimap.update = observe
    if bad == 'other':
        spec = minigame_spec(10270)
    elif bad == 'wrong_fire':
        node = spec.objects_by_tag('sz')[0]
    elif bad == 'jp':
        monkeypatch.setattr(fire_facing, 'game_lang', lambda: 'jp')
    elif bad == 'far':
        ui.minimap.position = (653.68, 1171.21)
    elif bad == 'frozen':
        ui.loop = lambda **kw: range(5)
    elif bad == 'combat':
        ui.is_combo = lambda: ui.frame >= 2
    elif bad in ('wild', 'wild_after'):
        ui.field_kibo_plates = lambda: [object()] if bad == 'wild' or pulse.called else []
    elif bad == 'special':
        ui.field_special_kibo = lambda: 'special'
    elif bad == 'close':
        monkeypatch.setattr(fire_facing, '_close_plate', lambda _: True)
    elif bad in ('popup', 'reset'):
        ui.appear = lambda *a, **kw: bad == 'popup'
    elif bad == 'row':
        monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [object()])
    elif bad == 'floor':
        ui.nav_height_here = lambda _: 260.
    elif bad == 'gate':
        ui.nav_flight_clear_of_gates = lambda *a: False
    status = fire_facing.face_second_fire(ui, spec, node)
    if bad in ('other', 'wrong_fire', 'jp', 'far', 'facing'):
        assert status is None
    elif bad in ('special', 'wild', 'wild_after', 'close'):
        assert status == SKIP
    else:
        assert status == ('turned' if bad is None else FAILED)
    if bad in (None, 'lost_after', 'wild_after', 'drift_after', 'missed'):
        pulse.assert_called_once_with(ui.device, pytest.approx(93.63, abs=.2), 110)
    else:
        pulse.assert_not_called()
    assert ui.clicked == ['调查'] and not ui.moves


@pytest.mark.parametrize('bad', ['wild', 'missing', 'single', 'ambiguous', None])
def test_20239_solver_never_advances_on_turn_alone(second, monkeypatch, bad):
    ui, spec, _, pulse = second
    ui.clicked.clear()
    move = ui._mg_move_to

    def approach(plane, target, **kw):
        move(plane, target, **kw)
        if target == ui.toggles[1]:
            ui.minimap.position = (652.74, 1174.4)
        return True

    ui._mg_move_to = approach
    ui.field_kibo_plates = lambda: [object()] if bad == 'wild' and pulse.called else []
    count = 0

    def rows(_):
        nonlocal count
        action = SimpleNamespace(ocr_text='调查', center=(810, 364), button='调查')
        if len(ui.moves) != 2:
            return [action]
        if not pulse.called or bad == 'missing':
            return []
        count += 1
        if bad == 'single' and count > 1:
            return []
        return [action, action] if bad == 'ambiguous' else [action]

    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', rows)
    result = ui.solve_t09_spirit_steps(spec)
    assert result == (DONE if bad is None else SKIP if bad == 'wild' else FAILED)
    assert ui.moves == ([*ui.toggles, ui.chest] if bad is None else ui.toggles[:2])
    assert ui.clicked == ['调查'] * (3 if bad is None else 1)
    assert ui.chest_count == int(bad is None)
    pulse.assert_called_once()
