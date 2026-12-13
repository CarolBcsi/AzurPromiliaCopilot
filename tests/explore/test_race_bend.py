"""PL20039 water bend. The synthetic mount and controller use independent heading and pickup checks."""
import math
from dataclasses import replace
from itertools import product
from unittest.mock import Mock

import pytest

from tasks.explore.minigames import race, race_bend
from tasks.explore.minigames.cage_route import _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.minimap import MinimapResult
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.navmesh import WATER_TAG
from tasks.map.route.walk import load_walk

PREVIOUS = (640.28, 549.43)
HERE = (636.4, 545.12)


def _session(monkeypatch):
    ui = Mock()
    ui.nav_flying = True
    ui.is_flying.return_value = ui.is_fly_up_visible.return_value = True
    ui.is_fly_up_locked.return_value = False
    ui.nav_flight_clear_of_gates.return_value = True
    monkeypatch.setattr(race_bend, 'game_lang', lambda: 'cn')
    course = race.Course.from_spec(minigame_spec(20039))
    fix = MinimapResult(position=HERE, plane=101000, local=True, camera=345.7, similarity=.952, inlier=.568)
    return ui, course, PREVIOUS, fix, .7, None


def _move(point, direction, length):
    rad = math.radians(direction)
    return point[0] + length * math.sin(rad), point[1] + length * math.cos(rad)


def test_20039_steering_still_intersects_the_second_seed(monkeypatch):
    args = _session(monkeypatch)
    ui, course, *_ = args
    second, third = course.seeds[1:3]
    corrected = race_bend.water_bend_aim(*args)
    assert corrected == pytest.approx(204.43835, abs=.01)
    error = math.radians(angle_diff(corrected, bearing(HERE, second)))
    assert math.dist(HERE, second[:2]) * math.sin(error) == pytest.approx(1.8)
    assert abs(angle_diff(corrected, bearing(PREVIOUS, HERE))) < 18.
    assert math.dist(_move(HERE, corrected, 14.), third[:2]) < 13.
    assert ui.nav_flight_clear_of_gates.call_count == 2
    ui.joystick.steer.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


def test_20039_installed_water_surface_covers_the_turn_and_exit():
    mesh = load_walk(101000).mesh
    second, third = race.Course.from_spec(minigame_spec(20039)).seeds[1:3]

    def water(p):
        hits = [t for t in mesh.candidates(p) if mesh.contains(t, p)]
        return hits and all(mesh.tags[t] == WATER_TAG and abs(mesh.height(t, p) - 202.16) < .1 for t in hits)

    assert not water((635.46, 521.86))  # The observed stall.
    assert not water(_move(HERE, bearing(HERE, second), 14.))
    for angle, heading in product(range(0, 360, 45), (200.44, 204.44, 208.44)):
        start = _move(HERE, angle, .65)
        end = _move(start, heading, 14.)
        for a, b in ((start, end), (end, third[:2])):
            assert water(a) and all(water(p) for p in _samples(a, b, .4))


@pytest.mark.parametrize('bad', [
    'other', 'boost', 'jp', 'previous', 'slow', 'fast', 'interval', 'global', 'plane', 'camera', 'low_inlier',
    'too_far', 'too_close', 'drift', 'bank', 'gate', 'nav', 'flying', 'up', 'locked',
])
def test_unmeasured_or_invalid_cases_keep_the_existing_aim(monkeypatch, bad):
    ui, course, previous, fix, interval, _ = _session(monkeypatch)
    if bad == 'other':
        course = race.Course.from_spec(minigame_spec(10039))
    if bad == 'boost':
        course = replace(course, boosts=frozenset())
    if bad == 'jp':
        monkeypatch.setattr(race_bend, 'game_lang', lambda: 'jp')
    if bad == 'previous':
        previous = None
    if bad == 'interval':
        interval = 1.4
    if bad == 'slow':
        previous = _move(HERE, 42., 1.)
    if bad == 'fast':
        previous = _move(HERE, 42., 12.)
    if bad == 'drift':
        previous = _move(HERE, 67., 6.)
    if bad == 'too_far':
        fix = replace(fix, position=(636.4, 545.73))
    if bad == 'too_close':
        fix = replace(fix, position=(636.5, 544.7))
    if bad == 'bank':
        fix = replace(fix, position=(635.46, 521.86))
    if bad == 'camera':
        fix = replace(fix, camera=None)
    if bad == 'low_inlier':
        fix = replace(fix, inlier=.35)
    if bad == 'gate':
        ui.nav_flight_clear_of_gates.side_effect = [True, False]
    fix = replace(fix, local=bad != 'global', plane=100000 if bad == 'plane' else 101000)
    ui.nav_flying = bad != 'nav'
    ui.is_flying.return_value = bad != 'flying'
    ui.is_fly_up_visible.return_value = bad != 'up'
    ui.is_fly_up_locked.return_value = bad == 'locked'
    assert race_bend.water_bend_aim(ui, course, previous, fix, interval, 159.5) == 159.5


def _trace(second, third, aim, delay, rate, speed, bias):
    """One .9s steering interval with turn inertia. Independently sample both contact circles at 40Hz."""
    here = HERE
    heading = bearing(PREVIOUS, here)
    second_hit = False
    bank = False
    for i in range(1, 241):
        now = i / 40.
        if now <= delay:
            target = heading
        elif now <= delay + .9:
            target = aim + bias
        elif i == int(40 * (delay + .9)) + 1 or i % 24 == 0:
            target = bearing(here, third)
        heading += max(-rate / 40, min(rate / 40, angle_diff(target, heading)))
        here = _move(here, heading, speed / 40)
        second_hit |= math.dist(here, second[:2]) <= 2.4
        # Local risk region around the observed departure from the water.
        bank |= here[1] < 527 and here[0] > 631
        if math.dist(here, third[:2]) <= 1.9:
            break
    return second_hit, math.dist(here, third[:2]) <= 2.4, bank


def test_20039_measured_turn_reduces_bank_excursions_without_skipping_seed_two(monkeypatch):
    args = _session(monkeypatch)
    second, third = args[1].seeds[1:3]
    correction = race_bend.water_bend_aim(*args)
    trials = list(product((.1, .3), (80., 120.), (10., 12., 14.), (-8., 0.)))
    old = [_trace(second, third, bearing(HERE, second), *case) for case in trials]
    new = [_trace(second, third, correction, *case) for case in trials]
    assert all(two and not bank for two, _, bank in new)
    assert sum(bank for _, _, bank in old) >= 16
    assert sum(three for _, three, _ in new) >= 20
