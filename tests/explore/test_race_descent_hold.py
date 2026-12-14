"""The interruption after 2/14 on PL12081 cannot count as a pickup or a safe view."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from assets.base.popup.asset import GET_REWARD
from tasks.explore.minigames import race, race_descent, race_descent_hold as hold, race_river
from tasks.kibo.plate import KiboPlate
from tasks.map.resource.resource import bearing
from tests.explore import test_race_slope

slope_fixture = test_race_slope.slope

SECOND = (292.72, -595.71)
INTERRUPTED = (290.78, -589.47)
COAST = (290.20, -586.67)
CLEAR = (290.21, -586.65)
PLATE = KiboPlate((415, 522), .70)


@pytest.fixture
def descent(slope_fixture, monkeypatch):
    ui, course, fix = slope_fixture
    ui.hp_ratio = lambda: 1.
    ui.is_hp_bar = lambda: True
    ui.is_field_locked_on = lambda: False
    ui.field_kibo_plates = lambda: [PLATE]
    ui.fix = replace(fix, position=INTERRUPTED, camera=10.7)
    ui.minimap = SimpleNamespace(update=lambda *a, **k: ui.fix)
    ui.tick = 0
    ui.now = 9.6
    ui.timer = SimpleNamespace(current_time=lambda: ui.now, reached=lambda: False)
    monkeypatch.setattr(hold, 'game_lang', lambda: 'cn')
    return ui, course, Mock()


@pytest.mark.parametrize('bad', [
    None, 'jp', 'other', 'before', 'late', 'spent', 'long', 'short', 'frozen', 'replay', 'weak', 'camera',
    'plane', 'global', 'gate', 'wall', 'east', 'mesh', 'hole', 'cliff', 'slip', 'drift', 'coast', 'wrong_way',
    'below', 'above', 'no_plate', 'two', 'unknown', 'again', 'close', 'special', 'enemy', 'lock', 'hurt',
    'hp', 'auto', 'combo', 'popup', 'flight', 'control', 'stamina', 'reward', 'no_score', 'advance', 'stale',
    'deadline', 'slow', 'delayed', 'changed',
])
def test_one_interrupted_view_requires_two_new_safe_readings_without_new_input(descent, monkeypatch, bad):
    ui, course, stick = descent
    guide = race_descent.SecondDescent.for_course(course, took_off=False)
    initial = ui.fix
    reason = []
    assert race._third_descent(ui, SECOND, initial, .7, 194.61, course.seeds[2], 6.5, reason.append) is None
    assert reason == ['plate']
    if bad == 'jp':
        monkeypatch.setattr(hold, 'game_lang', lambda: 'jp')
    if bad == 'other':
        course = replace(course, gold=55)
    if bad == 'spent':
        guide.held_third = True
    if bad == 'late':
        ui.now += .85
    if bad == 'no_plate':
        ui.field_kibo_plates = lambda: []
    if bad == 'two':
        ui.field_kibo_plates = lambda: [PLATE, PLATE]
    if bad == 'unknown':
        ui.field_kibo_plates = lambda: [1]
    if bad == 'mesh':
        ui.nav_walk = lambda _: None
    if bad == 'wall':
        ui.nav_flight_clear_of_gates = lambda *a: False
    if bad == 'east':
        ui.nav_gate_at = lambda _, p: math.dist(hold.EAST, p) < .2
    if bad == 'hole':
        mesh = ui.nav_walk(100000).mesh
        original = mesh.candidates
        monkeypatch.setattr(mesh, 'candidates', lambda p: [] if -584.6 <= p[1] <= -584. else original(p))

    def frames(**kw):
        ui.field_kibo_plates = lambda: []
        for i, point in enumerate((COAST, CLEAR), 1):
            assert stick.method_calls == [call.release(), call.fly_vertical_release()]
            if i == 2 and bad == 'short':
                return
            ui.tick = i
            ui.now += {'slow': 2.6, 'delayed': 1.8}.get(bad, .55)
            ui.device.image[120:240, 240:420] = 0 if bad == 'replay' else 80 if bad == 'frozen' else i * 80
            ui.fix = replace(initial, position=point, camera=13.)
            if i == 2:
                if bad in ('weak', 'camera', 'plane', 'global'):
                    ui.fix = replace(ui.fix, **{'weak': {'inlier': .3}, 'camera': {'camera': 25.},
                                                 'plane': {'plane': 101000}, 'global': {'local': False}}[bad])
                if bad in ('slip', 'drift', 'coast', 'cliff'):
                    ui.fix = replace(ui.fix, position={'slip': (290.7, -590.), 'drift': (290.65, -586.2),
                                                       'coast': (290.2, -585.), 'cliff': (289.6, -586.)}[bad])
                if bad == 'gate':
                    ui.nav_gate_at = lambda *a: True
                if bad == 'again':
                    ui.field_kibo_plates = lambda: [PLATE]
                if bad == 'close':
                    monkeypatch.setattr(race_river, '_close_plate', lambda _: True)
                if bad == 'special':
                    ui.field_special_kibo = lambda: 'rare'
                if bad == 'enemy':
                    monkeypatch.setattr(race_river, 'enemy_bars', lambda _: [1])
                if bad == 'lock':
                    ui.is_field_locked_on = lambda: True
                if bad == 'hurt':
                    ui.hp_ratio = lambda: .95
                if bad == 'hp':
                    ui.is_hp_bar = lambda: False
                if bad == 'auto':
                    ui.is_auto_fighting = lambda: True
                if bad == 'combo':
                    ui.is_combo = lambda: True
                if bad == 'popup':
                    ui.appear = lambda *a: True
                if bad == 'reward':
                    ui.appear = lambda a: a == GET_REWARD
                if bad == 'flight':
                    ui.is_flying = lambda: False
                if bad == 'control':
                    ui.is_fly_up_visible = lambda: False
                if bad == 'stamina':
                    ui.flight_stamina = lambda: 0.
                    ui.FLY_STAMINA_LAND_MIN = .12
            yield

    def score(*args):
        if ui.tick == 2:
            if bad == 'stale':
                ui.now += .9
            if bad == 'changed':
                ui.device.image = ui.device.image.copy()
            return {'no_score': None, 'advance': 3}.get(bad, 2)
        return 2

    ui.loop = frames
    monkeypatch.setattr(race, '_score', score)
    previous = {'before': (297., -594.), 'wrong_way': (290., -588.)}.get(bad, SECOND)
    height = {'below': 188., 'above': 205.}.get(bad, 194.61)
    result = guide.wait_third(ui, course, ui.timer, stick, previous, initial, 1.8 if bad == 'long' else .7,
                              height, 9.6, 10.6 if bad == 'deadline' else 24.91)
    assert stick.method_calls == [call.release(), call.fly_vertical_release()]
    if bad:
        assert result is None
        return
    stamp, fix, (height, brake, aim) = result
    assert ui.tick == 2 and stamp == ui.now and fix is ui.fix
    assert height == pytest.approx(197.35, abs=.05) and brake and aim == pytest.approx(bearing(CLEAR, hold.EAST))
    assert guide.wait_third(ui, course, ui.timer, stick, SECOND, initial, .7, 194.61, 9.6, 24.91) is None


@pytest.mark.parametrize('bad', [None, 'repeat', 'changed', 'first', 'enemy'])
def test_flight_loop_restarts_slowly_from_the_last_clear_fix_only(descent, monkeypatch, bad):
    ui, course, stick = descent
    ui.now = 0.
    reads = []
    path = (*test_race_slope.TRACE[:9], (.59, SECOND), (.7, INTERRUPTED))

    def frames(**kw):
        if 'timeout' in kw:
            for i, point in enumerate((COAST, CLEAR), 11):
                assert stick.release.called and stick.fly_vertical_release.called and not stick.steer.called
                ui.tick = i
                ui.device.image[120:240, 240:420] = (i - 10) * 80
                ui.now += .55
                ui.fix = replace(ui.fix, position=point, camera=13.)
                yield
            return
        for i, (dt, point) in enumerate(path):
            ui.tick = i
            ui.now += dt
            ui.fix = replace(ui.fix, position=point)
            stick.reset_mock()
            yield

    def score(*args):
        reads.append(ui.tick)
        return int(ui.tick >= 4) + int(ui.tick >= 9) + int(bad == 'changed' and ui.tick == 12)

    ui.field_kibo_plates = lambda: [PLATE] if (ui.tick == (9 if bad == 'first' else 10)
                                              or (bad == 'repeat' and ui.tick == 12)) else []
    monkeypatch.setattr(race_river, 'enemy_bars', lambda _: [1] if bad == 'enemy' and ui.tick == 10 else [])
    monkeypatch.setattr(race, '_score', score)
    ui.loop = frames
    assert not race._fly_race(ui, course, ui.timer, stick, took_off=False)
    if bad:
        stick.steer.assert_not_called()
        return
    assert reads[-2:] == [11, 12]
    stick.steer.assert_called_once_with(bearing(CLEAR, hold.EAST), run=False)
    stick.fly_down_hold.assert_called_once()
    assert stick.camera == pytest.approx(10.)
