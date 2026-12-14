"""Replay the boosted descent from PL10041's third seed to the lower river."""
import math
from dataclasses import replace
from itertools import product
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from alasio.base.timer import Timer

from tasks.explore.minigames import race, race_river as river, race_river_drop as drop
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.minimap import MinimapResult
from tasks.map.resource.resource import angle_diff
from tasks.map.route.walk import load_walk

THIRD = (-45.55, -425.88)
WATERFALL = (-49.78, -413.34)
APPROACH = (-54.11, -402.71)
WEST = (-56.85, -395.93)
STALLED = (-51.2, -375.6)


@pytest.fixture
def leg(monkeypatch):
    ui = SimpleNamespace(
        nav_fly_has_stamina=False, is_in_main=lambda: True, is_mounted=lambda: True,
        is_flying=lambda: True, is_fly_up_visible=lambda: True, is_fly_up_locked=lambda: False,
        is_field_combat=lambda: False, is_combo=lambda: False, is_auto_fighting=lambda: False,
        field_special_kibo=lambda: None, field_kibo_plates=lambda: [], flight_stamina=lambda: None,
        nav_gate_at=lambda *a: None, nav_flight_clear_of_gates=lambda *a: True,
        appear=lambda *a: False, _mg_is_challenge_hud=lambda: True, FLY_STAMINA_LAND_MIN=.2,
        device=SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8)),
    )
    monkeypatch.setattr(river, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(river, '_close_plate', lambda _: False)
    course = race.Course.from_spec(minigame_spec(10041))
    fix = MinimapResult(plane=100000, position=THIRD, camera=8.5, similarity=.944, inlier=.74, local=True)
    return ui, course, fix


def test_10041_westward_boost_exits_the_river_before_the_fourth_seed(leg):
    ui, course, _ = leg
    mesh = load_walk(100000).mesh
    x, z, y = course.seeds[3]
    drift = (APPROACH[0] - WATERFALL[0]) / (APPROACH[1] - WATERFALL[1])
    missed = APPROACH[0] + (z - APPROACH[1]) * drift
    assert missed == pytest.approx(-57.94, abs=.02)
    assert not river._channel(mesh, (missed, z))
    assert 2.4 < x - missed < 3. and abs(y - 102.946) < .01
    for offset in (0., .3, .6, .9, 1.1):
        assert river._clear(ui, mesh, (x + offset, -398.), (x + offset, z))
    assert math.dist(STALLED, (x, z)) > 18.


@pytest.mark.parametrize('previous,here,dt,height,correct,slow', [
    ((-44.93, -434.99), THIRD, .76, 119.124, True, False),
    (THIRD, WATERFALL, 1.36, 110.28, True, False),
    (WATERFALL, APPROACH, .824, 104.93, False, True),
    (APPROACH, WEST, .503, 102.87, False, True),
    ((-46.1, -434.), (-47.75, -425.1), .78, 119.124, False, False),
    ((-49.5, -419.6), (-52.4, -406.8), .92, 111.0, False, True),
    ((-51.2, -375.5), STALLED, .7, 102.8, False, False),
])
def test_10041_inbound_heading_and_speed_change_only_on_verified_travel(leg, previous, here, dt, height, correct, slow):
    ui, course, fix = leg
    target = course.seeds[3]
    aim = race._intercept(previous, here, target, dt)
    revised, run = drop.river_drop_aim(ui, course, previous, replace(fix, position=here), dt, height, aim, True)
    assert run is not slow
    if correct:
        assert 0. < angle_diff(revised, aim) <= 4.
        projected = here[0] + (target[1] - here[1]) * math.tan(math.radians(revised))
        assert projected == pytest.approx(target[0] + 1.1, abs=.01)
    else:
        assert aim == revised


@pytest.mark.parametrize('bad', [
    'other', 'changed', 'jp', 'missing', 'slow_frame', 'unrelated', 'still', 'plate', 'special', 'enemy',
    'combat', 'mount', 'popup', 'no_clock', 'lock', 'flying', 'up', 'stamina', 'glide', 'height', 'late',
    'camera', 'global', 'plane', 'weak', 'nan', 'closed', 'wall', 'correction_wall',
])
def test_10041_rejects_bad_sightings_and_never_steers_another_course(leg, monkeypatch, bad):
    ui, course, fix = leg
    previous = (-44.93, -434.99)
    height, dt = 119.124, .76
    aim = race._intercept(previous, THIRD, course.seeds[3], dt)
    if bad == 'other':
        course = race.Course.from_spec(minigame_spec(20041))
    if bad == 'changed':
        course = replace(course, boosts=frozenset())
    if bad == 'jp':
        monkeypatch.setattr(drop, 'game_lang', lambda: 'jp')
    if bad == 'missing':
        previous = None
    if bad == 'slow_frame':
        dt = 1.6
    if bad == 'unrelated':
        previous = (-53., -428.)
    if bad == 'still':
        previous = THIRD
    if bad == 'plate':
        ui.field_kibo_plates = lambda: [1]
    if bad == 'special':
        ui.field_special_kibo = lambda: 'special'
    if bad == 'enemy':
        monkeypatch.setattr(river, 'enemy_bars', lambda _: [1])
    if bad == 'combat':
        ui.is_field_combat = lambda: True
    if bad == 'mount':
        ui.is_mounted = lambda: False
    if bad == 'popup':
        ui.appear = lambda *a: True
    if bad == 'no_clock':
        ui._mg_is_challenge_hud = ui.match_white = lambda *a, **k: False
    if bad == 'lock':
        ui.is_fly_up_locked = lambda: True
    if bad == 'flying':
        ui.is_flying = lambda: False
    if bad == 'up':
        ui.is_fly_up_visible = lambda: False
    if bad == 'stamina':
        ui.flight_stamina = lambda: .1
    if bad == 'glide':
        ui.nav_fly_has_stamina = True
    if bad == 'height':
        height = math.nan
    if bad == 'late':
        dt = 2.51
    if bad == 'camera':
        fix = replace(fix, camera=None)
    if bad == 'global':
        fix = replace(fix, local=False)
    if bad == 'plane':
        fix = replace(fix, plane=101000)
    if bad == 'weak':
        fix = replace(fix, similarity=.63)
    if bad == 'nan':
        fix = replace(fix, position=(math.nan, -425.88))
    if bad == 'closed':
        ui.nav_gate_at = lambda *a: True
    if bad == 'wall':
        ui.nav_flight_clear_of_gates = lambda *a: False
    if bad == 'correction_wall':
        ui.nav_flight_clear_of_gates = lambda plane, a, b: b == course.seeds[3][:2]
    result = drop.river_drop_aim(ui, course, previous, fix, dt, height, aim, True)
    if bad in ('other', 'changed', 'jp', 'missing', 'slow_frame', 'unrelated', 'still', 'correction_wall'):
        assert result == (aim, True)
    else:
        assert result is None


def _distance(leg, initial, intervals, lag, bias, speeds, adjusted):
    """Measure closest 3D approach independently of the HUD, including delayed vertical motion."""
    ui, course, fix = leg
    p = initial
    previous = p[0] + .62, p[1] - 9.11
    target = course.seeds[3]
    actual = estimate = course.start[2]
    prior = (356., speeds[0], 0.)
    closest = math.inf
    dt = .76
    for i, duration in enumerate(intervals):
        aim = race._intercept(previous, p, target, dt)
        delta = target[2] - estimate
        rate = 4. if delta > .7 else -6.5 if delta < -.8 else 0.
        dist = math.dist(p, target[:2])
        run = dist >= 5. and dist >= 10. * max(0., abs(delta) - .8) / (4. if delta > 0 else 6.5)
        if adjusted:
            aim, run = drop.river_drop_aim(ui, course, previous, replace(fix, position=p), dt, estimate, aim, run)
        current = aim + bias, speeds[min(i, len(speeds)-1)] if run else 3.5, rate
        previous, estimate = p, estimate + rate * duration
        for j in range(40):
            theta, velocity, climb = prior if (j + .5) * duration / 40 < lag else current
            rad = math.radians(theta)
            p = (p[0] + math.sin(rad) * velocity * duration / 40,
                 p[1] + math.cos(rad) * velocity * duration / 40)
            actual += climb * duration / 40
            closest = min(closest, math.dist((*p, actual), target))
            if p[1] > target[1] + 3.:
                return closest
        prior, dt = current, duration
    return closest


def test_10041_three_measured_launches_retain_the_pickup_under_lag(leg):
    gained = 0
    cases = product(
        (THIRD, (-47.75, -425.1), (-46.96, -430.)),
        ((1.36, .824, .503, .94, .745, .6, .7, .5), (.45,) * 12, (.4, .65, .41, .42, .8, .42, .5, .5, .5, .4, .4, .3)),
        (.08, .24, .4), (-7., -4., 0., 2.), ((10.,), (12.,), (14.5,), (9.7, 13.9, 14.5, 12.)),
    )
    for case in cases:
        old = _distance(leg, *case, False)
        new = _distance(leg, *case, True)
        assert new <= 2.4
        gained += old > 2.4
    assert gained > 0


@pytest.mark.parametrize('bad', ['unconfirmed', 'plate', 'expired', 'lost', None])
def test_10041_flight_loop_never_credits_the_missed_fourth_orb(leg, clock, monkeypatch, bad):
    ui, course, fix = leg
    spots = [course.seeds[0][:2], course.seeds[1][:2], (-44.93, -434.99), THIRD,
             WATERFALL, APPROACH, WEST, (-58.11, -391.08)]
    calls = []

    def frames(**kwargs):
        for ui.step, dt in enumerate((.5, .82, .64, .76, 1.36, .824, .503, .94)):
            clock.tick(2.51 if bad == 'expired' and ui.step == 3 else dt)
            yield None

    def count(_, total):
        calls.append(ui.step)
        assert total == 16
        return min(2 if bad == 'unconfirmed' else 3, (1, 2, 2, 3, 3, 3, 3, 3)[ui.step])

    ui.loop = frames
    ui.device.stuck_record_clear = lambda: None
    ui.minimap = SimpleNamespace(update=lambda *a, **k: replace(
        fix, position=spots[ui.step], local=not (bad == 'lost' and ui.step >= 3)))
    ui.field_kibo_plates = lambda: [1] if bad == 'plate' and ui.step >= 3 else []
    monkeypatch.setattr(race, '_score', count)
    hint = Mock(wraps=drop.river_drop_aim)
    monkeypatch.setattr(drop, 'river_drop_aim', hint)
    stick = Mock()
    assert not race._fly_race(ui, course, Timer(course.limit).start(), stick, took_off=False)
    if bad == 'plate':
        hint.assert_called_once()
        assert ui.step == 3
    elif bad:
        hint.assert_not_called()
    else:
        assert hint.call_count >= 3
        assert hint.call_args_list[0].args[3].position == THIRD
        assert hint.call_args_list[2].args[3].position == APPROACH
        assert 6 in calls and 7 in calls
        assert any(not item.kwargs['run'] for item in stick.steer.call_args_list)
