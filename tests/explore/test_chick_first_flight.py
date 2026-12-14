"""Verify the northern start and the first high transfer on PL10105."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import chick, chick_course as course, chick_first_flight as first
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.minimap import MinimapResult
from tasks.map.route.navmesh import LinkPoint
from tasks.map.route.walk import load_walk
from tests.explore.test_minigame_chick import _transformed

START_FIX = MinimapResult(plane=100000, position=first.START, camera=227., local=True,
                          similarity=.94, inlier=.70)
LIFT_FIX = replace(START_FIX, position=(185.59, -476.10), camera=223.7)
HIGH = (181.478, -483.498, 133.911)


def _session(monkeypatch):
    ui = _transformed()
    ui._has_nav_context.return_value = ui.nav_flight_clear_of_gates.return_value = True
    ui.nav_gate_at.return_value = False
    ui.nav_walk.side_effect = load_walk
    ui.is_auto_fighting.return_value = ui.is_combo.return_value = False
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.fix = START_FIX
    ui.minimap.update.side_effect = lambda *a, **k: ui.fix
    spec = minigame_spec(10105)
    layout = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz')]
    monkeypatch.setattr(first, 'game_lang', lambda: 'cn')
    return ui, spec, layout


def _image(i, folded=False):
    a = np.full((720, 1280, 3), 34, np.uint8)
    a[346:385, 508:720] = 60 + (i % 5)*38
    w, h = (94, 76) if folded else (104, 49)
    # A textured, continuous silhouette with distinct upper and lower widths.
    for row in range(h):
        half = round(w * (.5 - .32 * row / (h-1))) if not folded else round(w * (.5 - .35 * row / (h-1)))
        if folded and row >= 2:
            half -= 9
        x = 647 if folded else 650
        y = 397 + row
        a[y, x-half:x+half] = (120, 157, 59)
        a[y, x-half:x+half:2] = (120, 184, 59)
    return a


@pytest.mark.parametrize('bad', [
    None, 'south', 'other', 'same', 'jp', 'roster', 'global', 'weak', 'no_heading', 'wrong_plane',
    'wall', 'gate', 'absent', 'unknown', 'hazard', 'link', 'no_map',
])
def test_north_start_exits_outward_before_turning_towards_the_high_seed(monkeypatch, bad):
    ui, spec, seeds = _session(monkeypatch)
    here = replace(START_FIX, **{
        'south': {'position': (183.5, -468.9)}, 'global': {'local': False}, 'weak': {'inlier': .4},
        'no_heading': {'camera': None}, 'wrong_plane': {'plane': 101000},
    }.get(bad, {}))
    if bad == 'other':
        spec = minigame_spec(10106)
    if bad == 'jp':
        monkeypatch.setattr(first, 'game_lang', lambda: 'jp')
    if bad == 'roster':
        seeds.pop()
    if bad == 'wall':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'gate':
        ui.nav_gate_at.side_effect = lambda _, p: math.dist(p, first.EAST) <= .2
    if bad == 'no_map':
        ui._has_nav_context.return_value = False
    if bad == 'absent':
        ui.nav_walk.side_effect = None
        ui.nav_walk.return_value = None
    if bad == 'unknown':
        monkeypatch.setattr(first, 'select_targets', lambda *args, **kw: [])
    if bad == 'hazard':
        monkeypatch.setattr(first, 'select_targets', lambda *args, **kw: [Mock(position=first.EAST)])
    if bad == 'link':
        mesh = load_walk(100000).mesh
        real = mesh.route

        def altered(a, b, **kw):
            route = real(a, b, **kw)
            route.points[:] = [LinkPoint(*b, 'jump')]
            return route

        monkeypatch.setattr(mesh, 'route', altered)
    flight = first.FirstFlight()
    dest = first.FIRST if bad == 'same' else course.FAR[0]
    plan = flight.opening(ui, spec, here, seeds, dest)
    if bad in ('south', 'other', 'same', 'jp'):
        assert plan is None
    elif bad:
        assert plan is False
    else:
        assert plan == (first.FIRST, [first.EAST])
        assert not course._passage(ui, spec, first.START, first.FIRST[:2])
        assert not first._outward(spec, first.START, first.FIRST[:2])
        assert first._outward(spec, first.START, first.EAST)
        assert course._passage(ui, spec, first.EAST, first.FIRST[:2])
    ui.device.click.assert_not_called()
    ui.nav_height_set.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'one', 'frozen', 'heading', 'weak', 'gate', 'protected', 'combat', 'bar', 'inaccurate',
])
def test_north_step_needs_two_fresh_zeros_before_the_unchanged_450ms_start(monkeypatch, clock, bad):
    ui, spec, seeds = _session(monkeypatch)
    ui.device.image = _image(0)
    pulse = Mock()
    monkeypatch.setattr(chick, 'walk_pulse', pulse)
    monkeypatch.setattr(chick, '_score', lambda *args: 0)
    original = list(seeds)

    def frames(**kw):
        for i in range(1 if bad == 'one' else 2):
            clock.tick(.55)
            if i:
                if bad == 'weak':
                    ui.fix = replace(ui.fix, similarity=.8)
                if bad == 'heading':
                    ui.fix = replace(ui.fix, camera=239.)
                if bad == 'gate':
                    ui.nav_gate_at.return_value = True
                if bad == 'protected':
                    ui.field_kibo_plates.return_value = [1]
                if bad == 'combat':
                    ui.is_field_combat.return_value = True
                if bad == 'bar':
                    monkeypatch.setattr(first, 'enemy_bars', lambda _: [1])
                if bad == 'inaccurate':
                    ui.fix = replace(ui.fix, position=(183.84, -467.52))
            ui.device.image = _image(1 if bad == 'frozen' else i)
            yield

    ui.loop.side_effect = frames
    assert chick._collect(ui, spec, seeds) == chick.FAILED
    if bad:
        pulse.assert_not_called()
    else:
        heading = chick.bearing(first.START, first.EAST) - START_FIX.camera - chick.GotoController.CONE_OFFSET
        pulse.assert_called_once_with(ui.device, pytest.approx(heading), 450)
    assert seeds == original
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'no_launch', 'frozen_pickup', 'frozen_next', 'no_flight', 'late', 'lost', 'other_target',
    'height', 'layout', 'global', 'shift', 'wrong_cone', 'wall', 'stale', 'wild', 'plate', 'enemy',
    'auto', 'combo', 'fight', 'site',
])
def test_first_flight_proof_is_one_use_and_cannot_widen_any_other_transfer(monkeypatch, clock, bad):
    ui, spec, seeds = _session(monkeypatch)
    seeds.remove(first.FIRST)
    flight = first.FirstFlight()
    if bad != 'no_launch':
        flight.launch(LIFT_FIX, _image(0, folded=bad != 'no_flight'))
    clock.tick(5. if bad == 'late' else 1.6)
    a, b = _image(1), _image(2)
    if bad == 'lost':
        b[:] = 0
    flight.pickup(LIFT_FIX, LIFT_FIX, a, a.copy() if bad == 'frozen_pickup' else b)
    clock.tick(1.6 if bad == 'stale' else .5)
    ui.device.image = b.copy() if bad == 'frozen_next' else _image(3)
    other = replace(LIFT_FIX, **{
        'global': {'local': False}, 'shift': {'position': (185.29, -476.1)}, 'wrong_cone': {'camera': 231.},
    }.get(bad, {}))
    if bad == 'site':
        spec = minigame_spec(10101)
    if bad == 'layout':
        seeds.pop()
    if bad == 'wall':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'wild':
        ui.field_special_kibo.return_value = 'rare'
    if bad == 'plate':
        ui.field_kibo_plates.return_value = [1]
    if bad == 'enemy':
        monkeypatch.setattr(first, 'enemy_bars', lambda _: [1])
    if bad == 'auto':
        ui.is_auto_fighting.return_value = True
    if bad == 'combo':
        ui.is_combo.return_value = True
    if bad == 'fight':
        ui.is_field_combat.return_value = True
    answer = flight.transfer(ui, spec, LIFT_FIX, other, course.FAR[0] if bad == 'other_target' else HIGH,
                             seeds, 131.586 if bad == 'height' else first.FIRST[2])
    if bad in ('wild', 'plate', 'enemy', 'auto', 'combo', 'fight', 'wall'):
        assert answer is None and flight.blocked
    else:
        assert answer is (bad is None)
    assert not flight.transfer(ui, spec, LIFT_FIX, other, HIGH, seeds, first.FIRST[2])
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('mode', ['verified', 'never_lifted', 'one_higher', 'protected', 'partial'])
def test_1_to_2_only_extends_first_stride_and_every_pickup_still_needs_two_counts(monkeypatch, clock, mode):
    ui, spec, seeds = _session(monkeypatch)
    flight = first.FirstFlight()
    ui.fix = LIFT_FIX
    pulse = Mock()
    monkeypatch.setattr(chick, 'walk_pulse', pulse)
    monkeypatch.setattr(chick, '_score', lambda *args: ui.score)

    def launch(**kw):
        for i, count in enumerate([0, 0, 1, 1]):
            if mode == 'partial' and i == 3:
                break
            clock.tick(.9)
            ui.device.image = _image(i, folded=not count)
            ui.score = count
            yield

    def transfer(**kw):
        sequence = [(LIFT_FIX.position, 1), ((182.88, -481.52), 1), ((182.88, -481.52), 1),
                    ((181.51, -483.51), 2), ((181.51, -483.51), 2)]
        if mode == 'one_higher':
            sequence.pop()
        for i, (p, count) in enumerate(sequence):
            clock.tick(.6)
            ui.device.image = _image(i)
            ui.fix = replace(LIFT_FIX, position=p)
            if mode == 'protected' and not i:
                ui.field_kibo_plates.return_value = [1]
            ui.score = count
            yield

    budget = chick.Timer(150).start()
    if mode != 'never_lifted':
        ui.loop.side_effect = launch
        initial = chick._pick_up(ui, spec, first.FIRST, 19, 0, spec.pos[2], budget,
                                 remaining=seeds, first_flight=flight)
        ui.device.click.assert_called_once_with(chick.CHICK_FLIGHT)
        if mode == 'partial':
            assert initial is None and not flight.verified
            pulse.assert_not_called()
            return
        assert initial == 1
    seeds.remove(first.FIRST)
    ui.loop.side_effect = transfer
    count = chick._pick_up(ui, spec, HIGH, 19, 1, first.FIRST[2], budget, remaining=seeds,
                           first_flight=flight, previous_fix=LIFT_FIX)
    if mode == 'protected':
        pulse.assert_not_called()
        assert count is None
    else:
        assert count == (None if mode == 'one_higher' else 2)
        assert pulse.call_args_list[0].args[2] == (1150 if mode == 'never_lifted' else 2200)
        assert 0 < pulse.call_args_list[1].args[2] <= 1150
    ui._mg_claim_all_rewards.assert_not_called()


def test_protected_transfer_cannot_defer_and_fall_through_to_another_column(monkeypatch, clock):
    ui, spec, seeds = _session(monkeypatch)
    ui.fix = LIFT_FIX
    ui.device.image = _image(0)
    pulse = Mock()
    monkeypatch.setattr(chick, 'walk_pulse', pulse)
    monkeypatch.setattr(chick, '_score', lambda *args: ui.score)
    retry = Mock(side_effect=AssertionError('a protection stop cannot change columns'))
    monkeypatch.setattr(chick, '_can_change_target', retry)
    iteration = iter([0, 0, 1, 1, 1])

    def frames(**kw):
        for i, count in enumerate(iteration):
            clock.tick(.7)
            ui.score = count
            ui.device.image = _image(i, folded=not count)
            if count and i == 0:
                ui.field_kibo_plates.return_value = [1]
            yield

    ui.loop.side_effect = frames
    assert chick._collect(ui, spec, seeds) == chick.FAILED
    assert len(seeds) == 18
    retry.assert_not_called()
    pulse.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'short', 'single', 'mixed', 'stacked', 'frozen', 'lost', 'yaw', 'wild', 'gate', 'combat', 'bar',
    'no_map', 'stalled', 'wrong_layout', 'no_lift', 'one_count', 'unsafe_return',
])
def test_two_chests_blocking_the_first_column_only_change_the_walk(monkeypatch, clock, bad):
    from tasks.explore.minigames.runner import OCR_MG_INTERACT

    ui, spec, seeds = _session(monkeypatch)
    if bad == 'wrong_layout':
        seeds[-1] = (1., 2., 3.)
    flight = first.FirstFlight()
    pulse = Mock()
    monkeypatch.setattr(chick, 'walk_pulse', pulse)
    monkeypatch.setattr(chick, '_score', lambda *args: ui.score)
    upper = SimpleNamespace(ocr_text='宝箱', center=(809, 340))
    lower = SimpleNamespace(ocr_text='宝箱', center=(809, 390))
    altered = {'single': [upper], 'mixed': [upper, SimpleNamespace(ocr_text='开启', center=(809, 390))],
               'stacked': [upper, upper]}
    reader = Mock(side_effect=[[upper, lower], altered.get(bad, [lower, upper])])
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', reader)
    # 01:32:07–17, followed by the proposed turn and a synthetic return.
    points = [(183.50, -468.85), (183.53, -468.93), (185.52, -472.66), (187.56, -474.69)]
    if bad == 'short':
        points.append((188.1, -477.15))
    if bad == 'stalled':
        points.extend([(187.56, -474.69)] * 2)
    points.extend([first._SOUTH, first._LIFT])

    def frames(**kw):
        assert kw['timeout'] == 16.
        for i, p in enumerate(points):
            for j in range(2):
                clock.tick(.55)
                ui.fix = replace(START_FIX, position=p)
                ui.score = 0
                ui.device.image = _image(2*i+j, folded=True)
                if i == 3 and j:
                    if bad == 'frozen':
                        ui.device.image = _image(2*i, folded=True)
                    if bad == 'lost':
                        ui.fix = replace(ui.fix, similarity=.82)
                    if bad == 'yaw':
                        ui.fix = replace(ui.fix, camera=234.)
                    if bad == 'wild':
                        ui.field_kibo_plates.return_value = [1]
                    if bad == 'combat':
                        ui.is_auto_fighting.return_value = True
                    if bad == 'bar':
                        monkeypatch.setattr(first, 'enemy_bars', lambda _: [1])
                    if bad == 'gate':
                        ui.nav_gate_at.side_effect = lambda _plane, point: point == first._SOUTH
                    if bad == 'no_map':
                        ui._has_nav_context.return_value = False
                if p == first._SOUTH and bad == 'unsafe_return':
                    ui.field_special_kibo.return_value = 'rare'
                if p == first._LIFT and bad == 'no_lift':
                    ui.is_field_combat.return_value = True
                yield
        for j in range(1 if bad == 'one_count' else 2):
            clock.tick(.85)
            ui.score = 1
            ui.device.image = _image(j)
            yield

    ui.loop.side_effect = frames
    result = chick._pick_up(ui, spec, first.FIRST, 19, 0, spec.pos[2], chick.Timer(150).start(),
                            remaining=seeds, first_flight=flight)
    assert result == (1 if bad in (None, 'short') else None)
    if bad in (None, 'short', 'one_count', 'no_lift', 'unsafe_return', 'stalled'):
        turn = chick.bearing(points[3], first._SOUTH) - START_FIX.camera - chick.GotoController.CONE_OFFSET
        assert pulse.call_args_list[3].args[1] == pytest.approx(turn)
        assert pulse.call_count == {'unsafe_return': 4, 'short': 6}.get(bad, 5)
        if bad in (None, 'short', 'one_count'):
            ui.device.click.assert_called_once_with(chick.CHICK_FLIGHT)
        else:
            ui.device.click.assert_not_called()
    else:
        assert pulse.call_count == 3
        ui.device.click.assert_not_called()
    assert len(seeds) == 19
    ui._mg_claim_all_rewards.assert_not_called()
