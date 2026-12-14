"""Observed PL12081 fifth-orb approach. A slower stick radius never means a pickup."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import race, race_descent_turn as turn, race_river
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.minimap import MinimapResult
from tasks.map.route.walk import load_walk

PREVIOUS = (286.65, -549.94)
FIX = MinimapResult(plane=100000, position=(282.43, -546.84), local=True, camera=11.4,
                    similarity=.89, inlier=.84)


@pytest.fixture
def slope(monkeypatch):
    ui = SimpleNamespace(
        nav_fly_has_stamina=False, nav_flying=True, is_in_main=lambda: True, is_mounted=lambda: True,
        is_flying=lambda: True, is_fly_up_visible=lambda: True, is_fly_up_locked=lambda: False,
        is_field_combat=lambda: False, is_combo=lambda: False, is_auto_fighting=lambda: False,
        is_field_locked_on=lambda: False, is_hp_bar=lambda: True, hp_ratio=lambda: 1.,
        field_special_kibo=lambda: None, field_kibo_plates=lambda: [], flight_stamina=lambda: None,
        _has_nav_context=lambda: True, nav_walk=load_walk, nav_gate_at=lambda *a: None,
        nav_flight_clear_of_gates=lambda *a: True, appear=lambda *a: False, _mg_is_challenge_hud=lambda: True,
        FLY_STAMINA_LAND_MIN=.2, match_white=lambda *a, **k: False, minimap=Mock(), device=SimpleNamespace(
            image=np.zeros((720, 1280, 3), np.uint8), click=Mock(), stuck_record_clear=Mock()))
    monkeypatch.setattr(turn, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(race_river, '_close_plate', lambda _: False)
    monkeypatch.setattr(race_river, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(turn, '_cones', lambda *_: (9.66, None))
    return ui, race.Course.from_spec(minigame_spec(12081))


@pytest.mark.parametrize('bad', [
    None, 'wrong_course', 'jp', 'changed', 'no_previous', 'missing', 'score', 'later', 'weak', 'yaw', 'angle',
    'no_inner', 'conflict', 'height', 'slow', 'fast', 'near', 'wrong_side', 'stale', 'early', 'correction',
    'moving_up', 'waiting_for_hud', 'ordinary',
])
def test_slow_only_the_fast_first_approach_on_the_rising_dry_strip(monkeypatch, slope, bad):
    ui, course = slope
    fix = FIX
    previous = PREVIOUS
    if bad == 'wrong_course':
        course = race.Course.from_spec(minigame_spec(10077))
    if bad == 'changed':
        course = replace(course, start=(288., -620., 201.))
    if bad == 'jp':
        monkeypatch.setattr(turn, 'game_lang', lambda: 'jp')
    if bad == 'weak':
        fix = replace(fix, similarity=.80)
    if bad == 'yaw':
        fix = replace(fix, camera=24.)
    if bad == 'no_inner':
        monkeypatch.setattr(turn, '_cones', lambda *_: (None, None))
    if bad == 'conflict':
        monkeypatch.setattr(turn, '_cones', lambda *_: (25., None))
    if bad == 'no_previous':
        previous = None
    if bad == 'near':
        fix = replace(fix, position=(276.82, -543.69))
    if bad == 'wrong_side':
        fix = replace(fix, position=(271.9, -544.63))
    if bad == 'angle':
        previous = (282.9, -553.3)
    if bad == 'early':
        fix = replace(fix, position=PREVIOUS)
        previous = (288.53, -552.73)
    if bad == 'correction':
        previous = (269.35, -541.57)
    height = 192.9 if bad == 'height' else 195.11
    dt = {'slow': .98, 'fast': .34, 'stale': 1.15}.get(bad, .63)
    score = {'missing': None, 'score': 3, 'waiting_for_hud': 5}.get(bad, 4)
    run = bad != 'ordinary'
    answer = turn.brake_fifth(ui, course, previous, fix, dt, height, score, run,
                             retried=bad == 'later', vertical=bad == 'moving_up')
    assert answer is (bad not in (None, 'ordinary'))
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('retried', [True, False])
@pytest.mark.parametrize('bad', [
    'plate', 'close', 'shiny', 'bar', 'combat', 'mount', 'popup', 'flight', 'lock', 'wall', 'gate', 'hp',
    'no_context', 'glide', 'stamina', 'global', 'camera', 'no_hud', 'changed_frame', 'other_plane', 'reward',
])
def test_fifth_contact_checks_both_attempts_before_horizontal_input(monkeypatch, slope, bad, retried):
    ui, course = slope
    fix = FIX
    if bad == 'plate':
        ui.field_kibo_plates = lambda: [1]
    if bad == 'close':
        monkeypatch.setattr(race_river, '_close_plate', lambda _: True)
    if bad == 'shiny':
        ui.field_special_kibo = lambda: 'rare'
    if bad == 'bar':
        monkeypatch.setattr(race_river, 'enemy_bars', lambda _: [1])
    if bad == 'combat':
        ui.is_field_combat = lambda: True
    if bad == 'mount':
        ui.is_mounted = lambda: False
    if bad == 'popup':
        ui.appear = lambda *a: True
    if bad == 'flight':
        ui.is_flying = lambda: False
    if bad == 'lock':
        ui.is_field_locked_on = lambda: True
    if bad == 'gate':
        ui.nav_gate_at = lambda *a: True
    if bad == 'wall':
        ui.nav_flight_clear_of_gates = lambda *a: False
    if bad == 'hp':
        ui.hp_ratio = lambda: .3
    if bad == 'no_context':
        ui._has_nav_context = lambda: False
    if bad == 'glide':
        ui.nav_fly_has_stamina = True
    if bad == 'stamina':
        ui.flight_stamina = lambda: .1
    if bad == 'global':
        fix = replace(fix, local=False)
    if bad == 'camera':
        fix = replace(fix, camera=None)
    if bad == 'no_hud':
        ui._mg_is_challenge_hud = lambda: False
    if bad == 'other_plane':
        fix = replace(fix, plane=101000)
    if bad == 'reward':
        ui.appear = lambda b: b == turn.GET_REWARD
    if bad == 'changed_frame':
        ui.nav_gate_at = lambda *args: setattr(ui.device, 'image', ui.device.image.copy())
    assert turn.brake_fifth(ui, course, PREVIOUS, fix, .63, 195.11, 4, True, retried=retried) is None
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', ['height', 'water', 'slope', 'shore_gate', 'hazard', 'missing_patrol'])
def test_all_sampled_lanes_and_the_two_west_patrols_must_agree(monkeypatch, slope, bad):
    ui, course = slope
    actual = turn._floor
    if bad == 'height':
        monkeypatch.setattr(turn, '_floor', lambda *args: 198.2)
    if bad in ('water', 'slope'):
        monkeypatch.setattr(turn, '_floor', lambda mesh, p: (
            (None if bad == 'water' else 194.4) if 283. <= p[0] <= 284. else actual(mesh, p)))
    if bad == 'shore_gate':
        ui.nav_gate_at = lambda _, p: 279. <= p[0] <= 280.
    if bad == 'hazard':
        monkeypatch.setattr(turn, 'select_targets', lambda *a, **k: [Mock(position=(276., -544.))])
    if bad == 'missing_patrol':
        monkeypatch.setattr(turn, 'select_targets', lambda *a, **k: [])
    assert turn.brake_fifth(ui, course, PREVIOUS, FIX, .63, 195.11, 4, True) is None
