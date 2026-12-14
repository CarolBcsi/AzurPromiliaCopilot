"""PL20403 wave four: the unmarked animals on opposite sides of the distant question mark."""
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from tasks.explore.minigames import cloud_front as front, cloud_pair, count_cloud
from tasks.explore.minigames.cloud_curls import CurlHistory

LEFT = (
    front.Profile(568, 419, 60, 46, 1156, .803, 695, 317),
    front.Profile(514, 424, 63, 49, 1470, .832, 668, 317),
)
RIGHT = (
    front.Profile(643, 439, 64, 47, 1332, .757, 376, 320),
    front.Profile(614, 434, 50, 54, 1236, .831, 344, 312),
)
CROSSING = (
    front.Profile(328, 418, 66, 53, 1377, .783, 542, 314),
    front.Profile(273, 425, 61, 56, 1382, .812, 516, 323),
)


def _scene(x=568, *, marked=False, extra=False, question=True, crowded=False):
    a = np.full((720, 1280, 3), (64, 58, 39), np.uint8)
    if question:
        cv2.ellipse(a, (x + 127, 317), (6, 8), 0, -180, 90, (242, 109, 41), 3)
        if extra:
            cv2.ellipse(a, (x + 176, 317), (6, 8), 0, -180, 90, (242, 109, 41), 3)
    cv2.ellipse(a, (x, 421), (28, 22), 0, 0, 360, (221, 202, 189), -1)
    cv2.circle(a, (x + 9, 420), 12, (64, 59, 52), -1)
    if marked:
        cv2.circle(a, (x - 3, 380), 8, (247, 179, 100), -1)
    if crowded:
        cv2.circle(a, (x - 65, 414), 17, (221, 202, 189), -1)
    return a


@pytest.mark.parametrize('bad', [
    'no_horn', 'no_question', 'another_question', 'marked', 'neighbour', 'wrong_size', 'blank', None,
])
def test_unmarked_fleece_requires_a_single_relative_marker_and_curl(monkeypatch, bad):
    a = _scene(marked=bad == 'marked', extra=bad == 'another_question', question=bad != 'no_question',
               crowded=bad == 'neighbour')
    if bad == 'wrong_size':
        a = a[:360, :640]
    if bad == 'blank':
        a[:] = 155
    monkeypatch.setattr(front, '_horn', lambda *args: .83 if bad != 'no_horn' else 0.)
    candidate = front._profile(a)
    if bad:
        assert candidate is None
    else:
        assert candidate and candidate.left and abs(candidate.x - 568) < 6
        assert candidate.mark_x == pytest.approx(695., abs=3.)


def test_flat_fleece_is_not_a_curl():
    a = np.full((720, 1280, 3), 195, np.uint8)
    assert not front._horn(a, 568, 419, 60, 46)


@pytest.mark.parametrize('x', [480, 548, 615])
def test_question_joined_to_its_dot_only_counts_near_the_left_turn(monkeypatch, x):
    a = _scene(x, question=False)
    orange = (242, 109, 41)
    cv2.ellipse(a, (x + 135, 305), (7, 7), 0, -180, 90, orange, 3)
    cv2.line(a, (x + 135, 312), (x + 135, 330), orange, 3)
    cv2.circle(a, (x + 135, 330), 3, orange, -1)
    monkeypatch.setattr(front, '_horn', lambda *args: .81)
    assert bool(front._profile(a)) == (x == 548)


@pytest.mark.parametrize('bad', [None, 'stale', 'weak', 'occupied', 'marked', 'decoy'])
def test_bearing_change_relative_to_the_rail_stops_the_lead(monkeypatch, bad):
    old = front.Profile(580, 418, 51, 51, 1245, .813, 703, 317)
    current = front.Profile(548, 429, 58, 54, 1095, .771, 683, 315)
    if bad == 'weak':
        old = old._replace(score=.78)
    if bad == 'decoy':
        monkeypatch.setattr(count_cloud, '_crowded', lambda *args: True)
    if bad == 'marked':
        monkeypatch.setattr(cloud_pair, '_available', lambda *args: False)
    monkeypatch.setattr(front, '_profile', Mock(side_effect=[old, current]))
    row = front.FrontRow()
    assert row.observe(_scene(580), 1., None, False) is None
    occupied = (325, 360) if bad == 'occupied' else None
    point = row.observe(_scene(548), 2.2 if bad == 'stale' else 1.698, occupied, False)
    assert point == (occupied if bad else (548, 429))


@pytest.mark.parametrize('bad', [
    'opposite', 'old', 'too_fast', 'standing', 'up', 'off_axis', 'jump', 'no_turn', 'large', 'small',
    'weak', 'both_weak', 'decoy', 'future_star', 'old_star', 'primary', 'occupied', 'paused', None,
])
def test_only_fresh_motion_with_an_independent_rail_can_authorise_one_tap(monkeypatch, bad):
    old, current = LEFT
    dt = .637
    if bad == 'opposite':
        current = RIGHT[1]
    if bad == 'old':
        dt = 1.16
    if bad == 'too_fast':
        dt = .25
    if bad == 'standing':
        current = current._replace(x=old.x)
    if bad == 'up':
        current = current._replace(y=old.y - 20)
    if bad == 'off_axis':
        current = current._replace(mark_y=old.mark_y + 20)
    if bad == 'jump':
        current = current._replace(x=old.x - 137)
    if bad == 'no_turn':
        current = current._replace(mark_x=old.mark_x)
    if bad == 'large':
        current = current._replace(width=79)
    if bad == 'small':
        current = current._replace(area=422)
    if bad == 'weak':
        current = current._replace(score=.73)
    if bad == 'both_weak':
        old, current = old._replace(score=.79), current._replace(score=.79)
    if bad == 'decoy':
        monkeypatch.setattr(count_cloud, '_crowded', lambda *args: True)
    if bad == 'future_star':
        monkeypatch.setattr(cloud_pair, '_available', lambda *args: False)
    if bad == 'old_star':
        old = None
    monkeypatch.setattr(front, '_profile', Mock(side_effect=[old, current, current, LEFT[0], LEFT[1]]))
    track = front.FrontRow()
    a = _scene()
    prior = (570, 418) if bad == 'primary' else None
    assert track.observe(a, 1., prior, False) == prior
    occupied = (913, 329) if bad == 'occupied' else None
    point = track.observe(a, 1. + dt, occupied, bad == 'paused')
    if bad:
        assert point == occupied
    else:
        assert point == (483, 425)
        assert not track.observe(a, 2., None, False)
        assert not track.observe(a, 2.45, None, False)
        assert not track.observe(a, 3.087, None, False)


@pytest.mark.parametrize('bad', ['jp', 'other_wave', 'not_dense', 'not_distant', 'tolerance', 'occupied', None])
def test_only_20403_last_rail_uses_the_observed_windows(monkeypatch, bad):
    history = CurlHistory()
    tracker = SimpleNamespace(dense=bad != 'not_dense', distant=bad != 'not_distant', tracks=[])
    monkeypatch.setattr(cloud_pair, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(front, '_profile', Mock(side_effect=[*LEFT, *CROSSING, *RIGHT]))
    wave = 3 if bad == 'other_wave' else 4
    tolerance = 30 if bad == 'tolerance' else 32
    output = []
    for i, t in enumerate((0., .637, 4.243, 4.855, 8.673, 9.412)):
        a = _scene()
        a[165:210, 400:480] = i * 50
        tap = (333, 352) if i == 4 or (bad == 'occupied' and i % 2) else None
        p = history.observe(tracker, a, [], t, tolerance, wave, tap, False)
        if tap:
            assert p == tap
        elif p:
            output.append(p)
    assert output == ([] if bad else [(483, 425), (242, 427), (598, 433)])


@pytest.mark.parametrize('bad', ['return', 'overshoot', 'small', 'tall', 'other_lane'])
def test_fence_crossing_does_not_follow_the_reversal_or_a_different_animal(bad):
    a, b = CROSSING
    if bad == 'return':
        b = b._replace(x=334)
    if bad == 'overshoot':
        b = b._replace(x=242)
    if bad == 'small':
        b = b._replace(width=52)
    if bad == 'tall':
        b = b._replace(height=62)
    if bad == 'other_lane':
        a = a._replace(x=435)
        b = b._replace(x=387)
    assert front._lead(_scene(), a, b, .612) is None
