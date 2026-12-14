"""Reconcile the isolated second ground seed on 11027 using the recorded path and score changes."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.explore.minigames import chick, chick_ridge
from tasks.explore.minigames.data import minigame_spec

ORIGIN = (-81.18, -469.07)
STOP = (-78.41, -466.81)


def _fix(position, camera=304.8):
    return SimpleNamespace(position=position, plane=100000, local=True, camera=camera, similarity=.97, inlier=.63)


@pytest.fixture
def ridge(monkeypatch):
    monkeypatch.setattr(chick_ridge, 'game_lang', lambda: 'cn')
    spec = minigame_spec(11027)
    points = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz') if o.spawner == 6021410]
    return spec, points, [p for i, p in enumerate(points) if i != 10]


@pytest.mark.parametrize('origin, end, duration, ordinary', [
    ((-84.71, -468.39), (-79.11, -465.72), 1.11, True),  # 10:06
    (ORIGIN, STOP, .91, False),  # 12:38
])
def test_both_approaches_isolate_the_same_column(ridge, origin, end, duration, ordinary):
    spec, points, pending = ridge
    target = points[17]
    assert chick._crossed_seed(origin, end, target, duration) is ordinary
    assert (math.dist(end, target[:2]) <= 2.) is ordinary
    assert chick_ridge.second_seed(spec, target, pending, origin, duration, _fix(end), _fix(end))


def test_another_column_along_the_segment_invalidates_the_pickup_even_if_both_ends_clear(ridge):
    _, _, pending = ridge
    start, stop = (-84.71, -468.39), (-79.11, -465.72)
    other = (-82.5, -465.8, 134.)
    assert min(math.dist(other[:2], p) for p in (start, stop)) > 3.2
    assert not chick_ridge._isolated_stride(start, stop, 1.11, [*pending, other])


@pytest.mark.parametrize('bad', [
    'other', 'stale', 'jp', 'target', 'duplicate', 'missing', 'wrong_first', 'missing_origin', 'unrelated',
    'duration', 'speed', 'stationary', 'bad_fix', 'global', 'weak', 'camera', 'no_heading', 'different_plane',
    'still_coasting', 'out_of_range', 'endpoint_only', 'nan',
])
def test_second_seed_cannot_guess_from_distance_alone(ridge, monkeypatch, bad):
    spec, points, pending = ridge
    first, second = _fix((-78.39, -466.83)), _fix(STOP)
    target, origin, duration = points[17], ORIGIN, .91
    if bad == 'other':
        spec = minigame_spec(10101)
    if bad == 'stale':
        spec = replace(spec, objects=spec.objects[:-1])
    if bad == 'jp':
        monkeypatch.setattr(chick_ridge, 'game_lang', lambda: 'jp')
    if bad == 'target':
        target = points[4]
    if bad == 'duplicate':
        pending[0] = pending[1]
    if bad == 'missing':
        pending.pop(0)
    if bad == 'wrong_first':
        pending[0] = points[10]
    if bad == 'missing_origin':
        origin = None
    if bad == 'unrelated':
        origin = (-76., -464.)
    if bad == 'duration':
        duration = 0.
    if bad == 'speed':
        duration = .51
    if bad == 'stationary':
        origin = STOP
    if bad == 'bad_fix':
        second.position = None
    if bad == 'global':
        first.local = False
    if bad == 'weak':
        second.inlier = .55
    if bad == 'camera':
        first.camera += 20.
    if bad == 'no_heading':
        second.camera = None
    if bad == 'different_plane':
        first.plane = 101000
    if bad == 'still_coasting':
        first.position = (-79.18, -467.58)
    if bad == 'out_of_range':
        first.position = second.position = (-78.1, -466.8)
    if bad == 'endpoint_only':
        first.position = second.position = (-80.61, -466.32)
    if bad == 'nan':
        first.position = (math.nan, -466.81)
    assert not chick_ridge.second_seed(spec, target, pending, origin, duration, first, second)


@pytest.mark.parametrize('bad', [None, 'one_read', 'one_stable', 'popup', 'no_hud', 'wrong_height', 'changed_score'])
def test_123806_two_fresh_stable_scores_are_required(ridge, monkeypatch, bad):
    spec, points, pending = ridge
    readings = [
        (1, _fix((-83.98, -469.11), 312.3)), (1, _fix((-83.98, -469.1), 312.6)),
        (1, _fix((-81.2, -469.07), 309.4)), (1, _fix(ORIGIN, 309.6)),
        (2, _fix((-79.18, -467.58))), (2, _fix((-78.39, -466.83))), (2, _fix(STOP)),
    ]
    if bad == 'one_read':
        readings = readings[:5]
    if bad == 'one_stable':
        readings = readings[:6]
    if bad == 'changed_score':
        readings[-1] = (3, _fix(STOP))
    ui = Mock()

    def frames(**kw):
        for ui.index, (ui.score, ui.fix) in enumerate(readings):
            yield None

    ui.loop = frames
    ui.appear.side_effect = lambda _: bad == 'popup' and ui.index == 6
    ui.minimap.update.side_effect = lambda *a, **k: ui.fix
    pulse = Mock()
    monkeypatch.setattr(chick, 'walk_pulse', pulse)
    monkeypatch.setattr(chick, '_active', lambda _: bad != 'no_hud' or ui.index < 6)
    monkeypatch.setattr(chick, '_score', lambda *a: ui.score)
    budget = SimpleNamespace(reached=lambda: False)
    monkeypatch.setattr(chick, 'Timer', lambda _: SimpleNamespace(start=lambda: SimpleNamespace(reached=lambda: True)))
    count = chick._pick_up(ui, spec, points[17], 18, 1, 120. if bad == 'wrong_height' else points[10][2],
                           budget, remaining=pending)
    assert count == (2 if bad is None else None)
    assert pulse.call_count == 2
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
