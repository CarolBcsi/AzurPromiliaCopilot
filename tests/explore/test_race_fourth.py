"""Replay PL10053's third pickup and the road to the fourth orb."""
import math
from dataclasses import replace
from itertools import product
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from alasio.base.timer import Timer

from tasks.explore.minigames import race, race_fourth
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.minimap import MinimapResult
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.walk import load_walk

PICKUP = (227.33, -443.33)
STOPPED = (224.01, -463.38)


def _move(point, direction, length):
    a = math.radians(direction)
    return point[0] + length * math.sin(a), point[1] + length * math.cos(a)


def _flight(monkeypatch):
    ui = SimpleNamespace(nav_flying=True, is_mounted=lambda: True, is_flying=lambda: True,
                         is_fly_up_visible=lambda: True, is_fly_up_locked=lambda: False,
                         nav_flight_clear_of_gates=lambda *a: True)
    course = race.Course.from_spec(minigame_spec(10053))
    fix = MinimapResult(position=PICKUP, plane=100000, local=True, similarity=.95, inlier=.73, camera=216.)
    monkeypatch.setattr(race_fourth, 'game_lang', lambda: 'cn')
    return ui, course, fix


def test_10053_measured_western_stall_and_the_dry_fourth_approach(monkeypatch):
    _, course, _ = _flight(monkeypatch)
    seed = course.seeds[3][:2]
    walk = load_walk(100000)
    assert math.dist(STOPPED, seed) == pytest.approx(10.40, abs=.02)
    assert walk.line(STOPPED, seed).blocked > 5.
    assert any(_floor(walk.mesh, p) is None for p in _samples(PICKUP, seed, .2))
    for pos in (PICKUP, course.seeds[2][:2], (228., -445.), (229., -449.), (231., -454.)):
        lane = race_fourth.EAST
        line = walk.line(pos, lane)
        assert not line.is_blocked and not line.water and not line.steep
        heights = [_floor(walk.mesh, p) for p in (pos, *_samples(pos, lane, .2))]
        assert None not in heights and max(abs(x-y) for x, y in zip(heights, heights[1:])) < .1
        assert race.crossed(pos, lane, seed, radius=1.5, max_span=25.)


@pytest.mark.parametrize('bad', [
    'other', 'changed', 'jp', 'ground', 'down', 'up', 'locked', 'wall', 'mount', 'gap', 'duplicate', 'old',
    'plane', 'global', 'weak', 'camera', 'across', 'already_east', 'low', 'near', 'stalled', None,
])
def test_10053_never_cuts_into_an_invalid_sighting_or_reverses_course(monkeypatch, bad):
    ui, course, fix = _flight(monkeypatch)
    previous = _move(PICKUP, 156., -5.)
    aim = race._intercept(previous, PICKUP, course.seeds[3], .4)
    dt, height = .4, 134.6
    if bad == 'other':
        course = race.Course.from_spec(minigame_spec(10077))
    if bad == 'changed':
        course = replace(course, seeds=course.seeds[::-1])
    if bad == 'jp':
        monkeypatch.setattr(race_fourth, 'game_lang', lambda: 'jp')
    if bad == 'plane':
        fix = replace(fix, plane=101000)
    if bad == 'global':
        fix = replace(fix, local=False)
    if bad == 'weak':
        fix = replace(fix, similarity=.7)
    if bad == 'camera':
        fix = replace(fix, camera=None)
    if bad == 'gap':
        previous = None
    if bad == 'duplicate':
        previous = PICKUP
    if bad == 'old':
        dt = 1.45
    if bad == 'across':
        previous = _move(PICKUP, 205., -5.)
    if bad == 'already_east':
        aim = 155.
    if bad == 'low':
        height = 127.5
    if bad == 'near':
        fix = replace(fix, position=(233., -457.))
    if bad == 'stalled':
        fix = replace(fix, position=STOPPED)
    ui.nav_flying = bad != 'ground'
    ui.is_mounted = lambda: bad != 'mount'
    ui.is_flying = lambda: bad != 'down'
    ui.is_fly_up_visible = lambda: bad != 'up'
    ui.is_fly_up_locked = lambda: bad == 'locked'
    ui.nav_flight_clear_of_gates = lambda *a: bad != 'wall'
    heading = race_fourth.fourth_aim(ui, course, previous, fix, dt, height, aim)
    if bad:
        assert heading == aim
    else:
        assert aim == pytest.approx(160.9, abs=.1)
        assert heading == pytest.approx(156.77, abs=.1)
        assert 0. < aim - heading <= 8.


def _simulate(ui, course, fix, params, adjust):
    """Sample a single descending leg with delayed heading changes and separate 3D pickup checks."""
    dt, delay, speed, bias, heading = params
    here = PICKUP
    previous = _move(here, heading, -speed * dt)
    target = course.seeds[3]
    height, lane, contact = 134.6, None, False
    for _ in range(10):
        aim = race._intercept(previous, here, target, dt)
        if adjust:
            fix = replace(fix, position=here)
            revised = race_fourth.fourth_aim(ui, course, previous, fix, dt, height, aim)
            assert 0. <= aim - revised <= 8.
            if revised != aim:
                error = math.radians(angle_diff(revised, bearing(here, target)))
                assert abs(math.sin(error) * math.dist(here, target[:2])) <= 1.8
            aim = revised
        previous = here
        rate = -6.5 if height > target[2] + .8 else 4. if height < target[2] - .7 else 0.
        for i in range(1, 21):
            here = _move(here, heading if i * dt/20 < delay else aim + bias, speed * dt/20)
            height += rate * dt / 20
            if lane is None and here[1] <= race_fourth.LANE_Z:
                lane = here[0]
            contact |= math.dist((*here, height), target) <= 2.4
            if here[1] < -464.7:
                return contact, lane is not None and 233.3 <= lane <= 236.4
        heading = aim + bias
    return contact, False


def test_10053_steers_clear_of_the_western_break_without_skipping_the_orb(monkeypatch):
    args = _flight(monkeypatch)
    scenarios = list(product((.35, .4, .55), (.1, .2), (9., 12., 14.), (-6., -3., 0., 3., 6.), (146., 156., 166.)))
    old = [_simulate(*args, case, False) for case in scenarios]
    new = [_simulate(*args, case, True) for case in scenarios]
    assert all(contact for contact, _ in old) and all(contact for contact, _ in new)
    assert sum(ok for _, ok in new) >= sum(ok for _, ok in old) + 60


@pytest.mark.parametrize('bad', [None, 'unconfirmed', 'locked', 'popup', 'lost'])
def test_10053_runner_only_corrects_the_fourth_approach_after_the_third_count(monkeypatch, clock, bad):
    _, course, fix = _flight(monkeypatch)
    ui = MagicMock()
    ui.is_in_main.return_value = ui.is_mounted.return_value = True
    ui.is_flying.return_value = ui.is_fly_up_visible.return_value = True
    ui.nav_fly_has_stamina = False
    ui._mg_is_challenge_hud.return_value = True
    ui.is_field_combat.return_value = False
    ui.flight_stamina.return_value = None
    ui.is_fly_up_locked.side_effect = lambda: bad == 'locked' and ui.step == 3
    ui.appear.side_effect = lambda _: ui.step == 4 or (bad == 'popup' and ui.step == 3)
    positions = [course.seeds[0][:2], course.seeds[1][:2], _move(PICKUP, 156., -5.), PICKUP]
    ui.minimap.update.side_effect = lambda *a, **k: replace(
        fix, position=positions[ui.step], local=not (bad == 'lost' and ui.step == 3))

    def frames(**kw):
        for ui.step, dt in enumerate((.35, .65, .35, .4, .4)):
            clock.tick(dt)
            yield None

    ui.loop.side_effect = frames
    monkeypatch.setattr(race, '_score', lambda *a: (1, 2, 2, 2 if bad == 'unconfirmed' else 3)[ui.step])
    helper = Mock(wraps=race_fourth.fourth_aim)
    monkeypatch.setattr(race_fourth, 'fourth_aim', helper)
    assert not race._race(ui, course, Timer(course.limit).start())
    stick = ui.joystick.__enter__.return_value
    if bad is None:
        helper.assert_called_once()
        assert stick.steer.call_args.args[0] == pytest.approx(156.77, abs=.1)
    else:
        helper.assert_not_called()
    ui.joystick.__exit__.assert_called_once()
    ui._mg_claim_all_rewards.assert_not_called()
