"""Exercise measured turns during ordinary retries without granting a pickup."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import race, race_river, race_river_fifth, race_turn
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.minimap import MinimapResult
from tasks.map.route.walk import load_walk

POSES = {
    # 18:24:11.675 -> 18:24:12.091 and 18:05:16.767 -> 18:05:17.174.
    10077: ((203.71, -267.64), (201.63, -270.48), 163.7, 166.6, .416, 227.92),
    10041: ((-65.80, -385.45), (-61.78, -385.50), 6.9, 6.7, .407, 101.27),
}


@pytest.fixture(params=POSES)
def retry(request, monkeypatch):
    pid = request.param
    course = race.Course.from_spec(minigame_spec(pid))
    a, b, ca, cb, dt, height = POSES[pid]
    first = MinimapResult(plane=100000, position=a, camera=ca, similarity=.955, inlier=.74, local=True)
    last = replace(first, position=b, camera=cb)
    ui = SimpleNamespace(
        nav_fly_has_stamina=False, nav_flying=True, is_in_main=lambda: True, is_mounted=lambda: True,
        is_flying=lambda: True, is_fly_up_visible=lambda: True, is_fly_up_locked=lambda: False,
        is_field_combat=lambda: False, is_combo=lambda: False, is_auto_fighting=lambda: False,
        is_hp_bar=lambda: True, hp_ratio=lambda: 1., field_special_kibo=lambda: None,
        field_kibo_plates=lambda: [], flight_stamina=lambda: None, _has_nav_context=lambda: True,
        nav_walk=load_walk, nav_gate_at=lambda *a: None, nav_flight_clear_of_gates=lambda *a: True,
        appear=lambda *a: False, _mg_is_challenge_hud=lambda: True, FLY_STAMINA_LAND_MIN=.2,
        device=SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8), click=Mock(), stuck_record_clear=Mock()),
    )
    monkeypatch.setattr(race_turn, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(race_river, '_close_plate', lambda _: False)
    monkeypatch.setattr(race_river, 'enemy_bars', lambda _: [])
    return ui, course, first, last, dt, height


@pytest.mark.parametrize('bad', [
    None, 'single', 'repeat', 'score', 'earlier_score', 'gap', 'stale', 'earlier_weak', 'heading', 'camera',
    'weak', 'plane', 'global', 'height', 'slow', 'fast', 'previous', 'direct', 'crossed',
])
def test_only_two_fresh_unchanged_scores_and_reliable_poses_allow_braking(retry, bad):
    ui, course, a, b, dt, height = retry
    turn = race_turn.RetryTurn.for_course(course, 4)
    if bad == 'direct':
        x, z = b.position
        tx, tz = course.seeds[4][:2]
        a = replace(a, position=(x + (x-tx)*.2, z + (z-tz)*.2))
    if bad == 'crossed':
        tx, tz = course.seeds[4][:2]
        a = replace(a, position=(2*tx-b.position[0], 2*tz-b.position[1]))
        dt = 1.
    if bad == 'earlier_weak':
        a = replace(a, similarity=.85)
    if bad != 'single':
        assert turn.observe(ui, a, None, 1., .42, height, 3 if bad == 'earlier_score' else 4, True)
    if bad != 'repeat':
        ui.device.image[160:230, 300:410] = 90
    if bad == 'heading':
        b = replace(b, camera=(b.camera + 45.) % 360.)
    if bad == 'camera':
        b = replace(b, camera=a.camera + 7.)
    if bad == 'weak':
        b = replace(b, inlier=.49)
    if bad == 'plane':
        b = replace(b, plane=101000)
    if bad == 'global':
        b = replace(b, local=False)
    if bad == 'height':
        height += 3.
    if bad == 'slow':
        dt = 1.
    if bad == 'fast':
        dt = .205
    prior = b.position if bad == 'previous' else a.position
    stamp = 1. + dt + (1. if bad == 'gap' else 0.)
    if bad == 'stale':
        dt, stamp = 1.4, 2.4
    result = turn.observe(ui, b, prior, stamp, dt, height, None if bad == 'score' else 4, True)
    assert result is (bad is not None)
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('danger', [
    'plate', 'close', 'shiny', 'enemy', 'combat', 'mount', 'popup', 'flight', 'lock', 'wall', 'gate', 'hp',
    'no_context', 'glide', 'stamina',
])
def test_fifth_retry_stops_on_a_safety_interruption(retry, monkeypatch, danger):
    ui, course, a, b, dt, height = retry
    turn = race_turn.RetryTurn.for_course(course, 4)
    assert turn.observe(ui, a, None, 1., .42, height, 4, True)
    ui.device.image[160:230, 300:410] = 90
    if danger == 'plate':
        ui.field_kibo_plates = lambda: [1]
    elif danger == 'close':
        monkeypatch.setattr(race_river, '_close_plate', lambda _: True)
    elif danger == 'shiny':
        ui.field_special_kibo = lambda: 'rare'
    elif danger == 'enemy':
        monkeypatch.setattr(race_river, 'enemy_bars', lambda _: [1])
    elif danger == 'combat':
        ui.is_field_combat = lambda: True
    elif danger == 'mount':
        ui.is_mounted = lambda: False
    elif danger == 'popup':
        ui.appear = lambda *a: True
    elif danger == 'flight':
        ui.is_flying = lambda: False
    elif danger == 'lock':
        ui.is_fly_up_locked = lambda: True
    elif danger == 'gate':
        ui.nav_gate_at = lambda *a: True
    elif danger == 'wall':
        ui.nav_flight_clear_of_gates = lambda *a: False
    elif danger == 'no_context':
        ui._has_nav_context = lambda: False
    elif danger == 'glide':
        ui.nav_fly_has_stamina = True
    elif danger == 'stamina':
        ui.flight_stamina = lambda: .1
    else:
        ui.hp_ratio = lambda: .25
    assert turn.observe(ui, b, a.position, 1. + dt, dt, height, 4, True) is None
    ui.device.click.assert_not_called()


def test_course_identity_and_river_restriction(retry, monkeypatch):
    ui, course, a, b, dt, height = retry
    assert race_turn.RetryTurn.for_course(replace(course, gold=55), 4) is None
    assert race_turn.RetryTurn.for_course(race.Course.from_spec(minigame_spec(12081)), 4) is None
    turn = race_turn.RetryTurn.for_course(course, 4)
    monkeypatch.setattr(race_turn, '_clear', lambda *args: False)
    assert turn.observe(ui, a, None, 1., dt, height, 4, True)
    ui.device.image[160:230, 300:410] = 90
    assert turn.observe(ui, b, a.position, 1. + dt, dt, height, 4, True) is (course.kind == 2)
    monkeypatch.setattr(race_turn, 'game_lang', lambda: 'jp')
    assert race_turn.RetryTurn.for_course(course, 4) is None


@pytest.mark.parametrize('case', ['ordinary', 'jp', 'special', 'stale', 'changed', 'deadline', 'first_pass'])
def test_flight_loop_only_changes_speed_after_the_existing_retry(retry, case, monkeypatch):
    ui, course, a, b, dt, _ = retry
    stick = Mock()
    clock = SimpleNamespace(now=0.)
    timer = SimpleNamespace(current_time=lambda: clock.now, reached=lambda: False)
    if case == 'jp':
        monkeypatch.setattr(race_turn, 'game_lang', lambda: 'jp')
    special = Mock(return_value=False if case == 'special' else None)
    monkeypatch.setattr(race_river_fifth, 'retry_fifth', special)
    early = [(.42, n, seed[:2]) for n, seed in enumerate(course.seeds[:3], 1)]
    if course.kind == 2:
        early += [(1.2, 3, (-52.55, -404.88)), (1.2, 3, (-54., -399.)), (.42, 4, course.seeds[3][:2])]
        step = .31
    else:
        early[1] = (.332, 2, course.seeds[1][:2])
        early[2] = (.8, 3, course.seeds[2][:2])
        early += [(1.07, 4, course.seeds[3][:2])]
        step = 1.315
    if case != 'first_pass':
        early += [(step, 4, course.seeds[4][:2]), (.68, 4, a.position)]
    trace = early + [(.71, 4, a.position), (dt, 4, b.position)]
    speeds = []

    def frames(**kw):
        for i, (span, value, point) in enumerate(trace):
            ui.value = value
            ui.device.image[160:230, 300:410] = (i % 3) * 70
            clock.now += span
            ui.minimap = SimpleNamespace(update=lambda *args, **kwargs: replace(
                b if i == len(trace)-1 else a, position=point))
            if i == len(trace)-1:
                if case == 'stale':
                    ui.field_kibo_plates = lambda: [1]
                if case == 'changed':
                    ui.nav_gate_at = lambda *args: setattr(ui.device, 'image', ui.device.image.copy())
                if case == 'deadline':
                    ui.nav_gate_at = lambda *args: setattr(clock, 'now', 21.)
            stick.reset_mock()
            yield
            speeds.append(stick.steer.call_args)

    ui.loop = frames
    monkeypatch.setattr(race, '_score', lambda ui, total: ui.value)
    assert not race._fly_race(ui, course, timer, stick, took_off=False)
    assert special.called is (course.kind == 2 and case != 'first_pass')
    if case in ('stale', 'changed', 'deadline') or (case == 'special' and course.kind == 2):
        assert len(speeds) < len(trace)
        stick.steer.assert_not_called()
    else:
        assert len(speeds) == len(trace)
        assert speeds[-1].args == (race._intercept(a.position, b.position, course.seeds[4], dt),)
        assert speeds[-1].kwargs['run'] is (case in ('jp', 'first_pass'))
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'wrong_index', 'other_plane', 'other_layout', 'jp', 'changed_score', 'low_quality',
    'heading', 'camera_gap', 'stale', 'same', 'plate', 'rare', 'enemy', 'gate', 'stamina',
])
def test_10107_after_the_stalled_climb_only_the_supported_arc_can_slow(monkeypatch, bad):
    course = race.Course.from_spec(minigame_spec(20042 if bad == 'other_layout' else 10107))
    monkeypatch.setattr(race_turn, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    turn = race_turn.RetryTurn.for_course(course, 4 if bad == 'wrong_index' else 1)
    if bad in ('wrong_index', 'other_layout', 'jp'):
        assert turn is None
        return
    assert turn.index == 1 and turn.seed == course.seeds[1]
    ui = SimpleNamespace(
        nav_fly_has_stamina=False, is_in_main=lambda: True, is_mounted=lambda: True, is_flying=lambda: True,
        is_fly_up_visible=lambda: True, is_fly_up_locked=lambda: False, is_combo=lambda: False,
        is_field_combat=lambda: False, is_auto_fighting=lambda: False, is_hp_bar=lambda: True, hp_ratio=lambda: 1.,
        field_special_kibo=lambda: 'rare' if bad == 'rare' else None,
        field_kibo_plates=lambda: [object()] if bad == 'plate' else [],
        flight_stamina=lambda: .05 if bad == 'stamina' else None, FLY_STAMINA_LAND_MIN=.2,
        _has_nav_context=lambda: True, nav_gate_at=lambda *a: bad == 'gate', nav_flight_clear_of_gates=lambda *a: True,
        appear=lambda *a: False, _mg_is_challenge_hud=lambda: True,
        device=SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8)),
    )
    monkeypatch.setattr(race_river, 'enemy_bars', lambda _: [1] if bad == 'enemy' else [])
    first = MinimapResult(plane=100000, position=(-98.53, 634.8), local=True, camera=116.4,
                          similarity=.945, inlier=.785)
    last = replace(first, position=(-94.48, 634.87), camera=117.3)
    if bad == 'other_plane':
        last = replace(last, plane=101000)
    if bad == 'low_quality':
        last = replace(last, inlier=.57)
    if bad == 'heading':
        last = replace(last, camera=148.)
    if bad == 'camera_gap':
        last = replace(last, camera=124.)
    assert turn.observe(ui, first, None, 15.601, .471, 171.65, 1, False) is False
    if bad != 'same':
        ui.device.image[160:230, 300:410] = 90
    result = turn.observe(ui, last, first.position, 16.22 if bad != 'stale' else 16.93,
                          .619, 171.65, 2 if bad == 'changed_score' else 1, True)
    if bad in ('plate', 'rare', 'enemy', 'gate', 'stamina'):
        assert result is None
    else:
        assert result is (bad is not None)


@pytest.mark.parametrize('case', ['retry', 'first_pass', 'missed', 'expired', 'changed'])
def test_10107_loop_keeps_its_height_heading_score_and_retry_budget(monkeypatch, case):
    course = race.Course.from_spec(minigame_spec(10107))
    first, second = course.seeds[:2]
    start, finish = (-98.53, 634.8), (-94.48, 634.87)
    clock = SimpleNamespace(now=0.)
    timer = SimpleNamespace(current_time=lambda: clock.now, reached=lambda: False)
    ui = SimpleNamespace(
        nav_fly_has_stamina=False, is_in_main=lambda: True, is_flying=lambda: True, is_fly_up_locked=lambda: False,
        is_field_combat=lambda: False, flight_stamina=lambda: None, is_hp_bar=lambda: True, hp_ratio=lambda: 1.,
        _has_nav_context=lambda: True, nav_gate_at=lambda *a: None, nav_flight_clear_of_gates=lambda *a: True,
        appear=lambda *a: False, _mg_is_challenge_hud=lambda: True,
        device=SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8), click=Mock(), stuck_record_clear=Mock()),
    )
    trace = [(.4, 0, course.start[:2]), (1., 0, (-132., 659.)), (1., 0, (-127., 655.)),
             (1., 0, (-120., 653.)), (1.1, 1, first[:2]), (1.12, 1, (-107., 642.)), (1.12, 1, (-102., 636.))]
    if case != 'first_pass':
        trace.extend([(1.17, 1, second[:2]), (.7, 1, start), (.7, 1, start)])
    trace.extend([(.471, 1, start), (.619, 1, finish)])
    stick = Mock()
    events = []

    def frames(**kw):
        for i, (span, count, point) in enumerate(trace):
            ui.value = count
            ui.device.image[160:230, 300:410] = (i % 3) * 70
            clock.now += span
            fix = MinimapResult(plane=100000, position=point, local=True, similarity=.945, inlier=.785, camera=117.)
            ui.minimap = SimpleNamespace(update=lambda *args, **kwargs: fix)
            stick.reset_mock()
            yield
            events.append(stick.steer.call_args)

    def checked(ui):
        if case == 'expired':
            clock.now += 16.
        if case == 'changed':
            ui.device.image = ui.device.image.copy()
        return case != 'missed'

    ui.loop = frames
    guard = Mock(side_effect=checked)
    monkeypatch.setattr(race_turn, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(race_turn, '_flying', guard)
    monkeypatch.setattr(race, '_score', lambda ui, total: ui.value)
    assert not race._fly_race(ui, course, timer, stick, took_off=False)
    if case in ('retry', 'first_pass'):
        assert len(events) == len(trace)
        assert events[-1].args == (pytest.approx(race._intercept(start, finish, second, .619)),)
        assert events[-1].kwargs['run'] is (case == 'first_pass')
    else:
        stick.steer.assert_not_called()
    assert guard.call_count == int(case != 'first_pass')
    ui.device.click.assert_not_called()
