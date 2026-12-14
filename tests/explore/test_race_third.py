"""Replay PL10053's uncounted 18:07:54 pass on the west side of orb three."""
import math
from dataclasses import replace
from itertools import product
from types import SimpleNamespace

import pytest
from alasio.base.timer import Timer

from tasks.explore.minigames import race, race_third
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.minimap import MinimapResult
from tasks.map.resource.resource import angle_diff
from tests.explore.test_minigame_race import _ui

WEST = (215.69, -432.69)
TURN = (216.75, -436.32)
LATE = (220.59, -441.75)
MISSED = (227.43, -445.96)


@pytest.fixture
def flight(monkeypatch):
    ui = SimpleNamespace(
        nav_flying=True, is_mounted=lambda: True, is_flying=lambda: True, is_fly_up_visible=lambda: True,
        is_fly_up_locked=lambda: False, nav_flight_clear_of_gates=lambda *a: True, is_in_main=lambda: True,
        is_field_combat=lambda: False, appear=lambda *a: False, _mg_is_challenge_hud=lambda: True,
        match_white=lambda *a, **k: False,
    )
    course = race.Course.from_spec(minigame_spec(10053))
    fix = MinimapResult(position=TURN, plane=100000, local=True, similarity=.892, inlier=.68, camera=217.1)
    monkeypatch.setattr(race_third, 'game_lang', lambda: 'cn')
    return ui, course, fix


@pytest.mark.parametrize('previous,here,dt,slow', [
    ((217.59, -427.17), WEST, .56, False),
    (WEST, TURN, .496, True),
    (TURN, LATE, .517, True),
    (LATE, MISSED, .723, False),
    ((235.12, -444.63), (232.39, -443.89), .354, False),
])
def test_observed_leg_keeps_the_intercept_and_only_slows_before_the_overshoot(flight, previous, here, dt, slow):
    ui, course, fix = flight
    seed = course.seeds[2]
    assert math.dist(seed[:2], MISSED) == pytest.approx(2.34, abs=.01)
    aim = race._intercept(previous, here, seed, dt)
    fix = replace(fix, position=here)
    assert race_third.third_aim(ui, course, previous, fix, dt, 134.26, aim, True) == (aim, not slow)


@pytest.mark.parametrize('bad', [
    'other', 'changed', 'jp', 'plane', 'global', 'weak', 'inlier', 'unknown', 'camera', 'inverted',
    'missing', 'gap', 'duplicate', 'fast', 'backward', 'straight', 'height', 'bearing', 'paused',
    'ground', 'locked', 'hidden', 'unmounted', 'flying', 'gates', 'hud', 'main', 'combat', 'popup',
])
def test_uncertain_or_unrelated_frames_keep_both_original_commands(flight, monkeypatch, bad):
    ui, course, fix = flight
    previous, dt, height, run = WEST, .496, 134.26, bad != 'paused'
    aim = race._intercept(previous, TURN, course.seeds[2], dt)
    if bad == 'other':
        course = race.Course.from_spec(minigame_spec(10077))
    if bad == 'changed':
        course = replace(course, seeds=course.seeds[::-1])
    if bad == 'jp':
        monkeypatch.setattr(race_third, 'game_lang', lambda: 'jp')
    fix = replace(fix, **{
        'plane': {'plane': 101000}, 'global': {'local': False}, 'weak': {'similarity': .7},
        'inlier': {'inlier': .48}, 'unknown': {'position': None}, 'camera': {'camera': None},
        'inverted': {'camera': 56.},
    }.get(bad, {}))
    if bad == 'missing':
        previous = None
    if bad == 'gap':
        dt = 1.2
    if bad == 'duplicate':
        previous = TURN
    if bad == 'fast':
        dt = .225
    if bad == 'backward':
        previous = LATE
    if bad == 'straight':
        previous = (213.3, -434.1)
    if bad == 'height':
        height = 137.5
    if bad == 'bearing':
        aim += 45.
    ui.nav_flying = bad != 'ground'
    ui.is_fly_up_locked = lambda: bad == 'locked'
    ui.is_fly_up_visible = lambda: bad != 'hidden'
    ui.is_mounted = lambda: bad != 'unmounted'
    ui.is_flying = lambda: bad != 'flying'
    ui.nav_flight_clear_of_gates = lambda *a: bad != 'gates'
    ui._mg_is_challenge_hud = lambda: bad != 'hud'
    ui.is_in_main = lambda: bad != 'main'
    ui.is_field_combat = lambda: bad == 'combat'
    ui.appear = lambda *a: bad == 'popup'
    assert race_third.third_aim(ui, course, previous, fix, dt, height, aim, run) == (aim, run)


def _move(point, direction, length):
    a = math.radians(direction)
    return point[0] + length * math.sin(a), point[1] + length * math.cos(a)


def _horizontal_pass(flight, initial, params, adjust):
    """Compare horizontal clearance only. A shorter miss cannot prove an actual pickup."""
    ui, course, fix = flight
    target = course.seeds[2]
    dt, delay, turn_rate, speed, bias, slow = params
    here, heading, velocity = initial
    previous = _move(here, heading, -velocity * dt)
    command, running = heading, True
    for _ in range(10):
        aim = race._intercept(previous, here, target, dt)
        run = math.dist(here, target[:2]) >= 5.
        if adjust:
            fix = replace(fix, position=here)
            revised, run = race_third.third_aim(ui, course, previous, fix, dt, 134.26, aim, run)
            assert revised == aim
        previous = here
        for n in range(20):
            if n * dt/20 >= delay:
                command, running = aim + bias, run
            limit = turn_rate * dt / 20
            heading += max(-limit, min(limit, angle_diff(command, heading)))
            here = _move(here, heading, speed * (1. if running else slow) * dt / 20)
            if math.dist(here, target[:2]) <= 2.4:
                return True
            if here[1] < -451. or here[0] > 235.:
                return False
    return False


@pytest.mark.parametrize('initial', [(TURN, 163.7, 7.7), (LATE, 144.7, 12.6)])
def test_delayed_turns_retain_existing_horizontal_contacts(flight, initial, monkeypatch):
    monkeypatch.setattr(race_third, 'logger', SimpleNamespace(info=lambda *a: None))
    cases = list(product((.38, .5, .65), (.12, .2, .3), (90., 120., 165.), (10., 12., 14.),
                         (-4., 0., 4.), (.45, .65, .85)))
    old = [_horizontal_pass(flight, initial, case, False) for case in cases]
    new = [_horizontal_pass(flight, initial, case, True) for case in cases]
    assert all(not before or after for before, after in zip(old, new))
    assert sum(new) > sum(old) + 30


@pytest.mark.parametrize('bad', [None, 'unconfirmed', 'popup', 'locked', 'lost'])
def test_flight_loop_only_slows_after_two_pickups_and_never_awards_the_miss(flight, clock, monkeypatch, bad):
    _, course, fix = flight
    ui = _ui()
    ui.nav_fly_has_stamina = False
    ui.is_mounted.side_effect = lambda: True
    ui.is_fly_up_visible.return_value = True
    ui.is_fly_up_locked.side_effect = lambda: bad == 'locked' and ui.step == 3
    ui.appear.side_effect = lambda _: bad == 'popup' and ui.step == 3
    positions = [course.seeds[0][:2], course.seeds[1][:2], WEST, TURN, LATE, MISSED]
    ui.minimap.update.side_effect = lambda *a, **k: replace(
        fix, position=positions[ui.step], local=not (bad == 'lost' and ui.step >= 3))
    stick = ui.joystick.__enter__.return_value
    steered = {}
    stick.steer.side_effect = lambda aim, run: steered.update({ui.step: (aim, run)})

    def frames(**kw):
        for ui.step, dt in enumerate((.4, .55, .75, .496, .517, .723)):
            clock.tick(dt)
            yield

    ui.loop.side_effect = frames
    monkeypatch.setattr(race, '_score', lambda *a: 1 if not ui.step or bad == 'unconfirmed' else 2)
    assert not race._race(ui, course, Timer(course.limit).start())
    if bad == 'unconfirmed':
        # A 1/13 HUD keeps the original retry on orb two.
        assert 3 not in steered
        assert steered[4] == (race._intercept(None, LATE, course.seeds[1], .517), True)
    elif bad:
        assert 3 not in steered and 4 not in steered
    else:
        for i, dt in ((3, .496), (4, .517)):
            expected = race._intercept(positions[i-1], positions[i], course.seeds[2], dt)
            assert steered[i][0] == pytest.approx(expected)
            assert not steered[i][1]
        assert steered[5][0] == pytest.approx(race._intercept(LATE, MISSED, course.seeds[2], .723))
    ui.joystick.__exit__.assert_called_once()
    ui._mg_claim_all_rewards.assert_not_called()
    ui.device.click.assert_not_called()
