"""Verify the second 1/8 over the rising ground beyond PL12061's first orb."""
import math
from types import SimpleNamespace

import numpy as np
import pytest

from tasks.explore.minigames import race, race_ascent as ascent
from tasks.map.route.walk import load_walk
from tests.explore.test_race_ascent import _session

# Watch 16–26. The horizontal stick was released before the first
# reading of 1/8. No additional ascent was requested after the launch.
_TRACE = (
    (.45, (-404.25, 352.27), 324.6),
    (.77, (-404.26, 352.26), 324.7),
    (1.81, (-404.26, 352.23), 326.5),
    (.66, (-404.28, 352.27), 327.8),
    (.53, (-405.07, 354.11), 326.),
    (.58, (-407.74, 357.69), 329.2),
    (.59, (-409.97, 361.28), 329.7),
    (.60, (-412.7, 365.39), 335.2),
    (.72, (-416.17, 370.20), 333.9),
    (.617, (-419.08, 373.69), 334.),
    (.513, (-421.91, 376.54), 334.),
)


def _fix(p, angle=334.):
    return SimpleNamespace(position=p, plane=100000, camera=angle, local=True, similarity=.956, inlier=.75)


def test_12061_first_orb_and_slope_keep_distinct_permissions(monkeypatch):
    ui, course, _, _ = _session(monkeypatch, 'unchanged')
    a, b = [item[1] for item in _TRACE[-2:]]
    mesh = load_walk(100000).mesh
    seed = course.seeds[0]
    assert math.dist(a, seed[:2]) == pytest.approx(1.14, abs=.02)
    assert math.dist(b, seed[:2]) == pytest.approx(5.15, abs=.02)
    assert ascent._floor(mesh, a) == pytest.approx(105.69, abs=.01)
    assert ascent._floor(mesh, b) == pytest.approx(107.02, abs=.01)
    assert ascent._corridor(ui, mesh, a, seed)
    assert not ascent._corridor(ui, mesh, b, seed)
    assert ascent._coast_read(ui, mesh, course, a, _fix(b), .513)
    assert not ascent._coast_read(ui, mesh, course, b, _fix(a), .513)


@pytest.mark.parametrize('bad', [
    None, 'wrong_plane', 'global', 'weak', 'missing', 'turn', 'earlier', 'frozen', 'zero', 'none',
    'two', 'one_read', 'one_distant', 'far', 'outlier', 'stale', 'late', 'expired', 'changed',
    'wild', 'special', 'locked', 'lost_hud', 'overlay', 'combat', 'no_flight', 'late_plate',
    'gate', 'wall', 'slope', 'missing_floor', 'too_high',
])
def test_12061_no_second_input_and_no_promotion_from_the_first_read(monkeypatch, bad):
    ui, course, timer, stick = _session(monkeypatch, 'unchanged')
    ui.elapsed = 0.
    calls = []

    def frames(**kw):
        assert kw['skip_first'] and kw['timeout'] == 16.
        for i, (dt, p, yaw) in enumerate(_TRACE):
            ui.step = i
            ui.elapsed += dt
            image = np.zeros((720, 1280, 3), np.uint8)
            image[165:300, 382:520] = 18 * (i if i != 10 or bad != 'frozen' else 9)
            ui.device.image = image
            fix = _fix(p, yaw)
            if i == 9 and bad == 'one_distant':
                fix.position = (-419.5, 374.22)
            if i == 10:
                before = list(stick.mock_calls)
                if bad == 'wrong_plane':
                    fix.plane = 101000
                if bad == 'global':
                    fix.local = False
                if bad == 'weak':
                    fix.similarity = .8
                if bad == 'missing':
                    fix.position = None
                if bad == 'turn':
                    fix.camera = 309.
                if bad == 'far':
                    fix.position = (-422.8, 377.1)
                if bad == 'outlier':
                    fix.position = (-419., 378.4)
                if bad == 'stale':
                    ui.elapsed += .6
                if bad == 'late':
                    ui.elapsed += 2.5
                if bad == 'wild':
                    ui.field_kibo_plates.return_value = [1]
                if bad == 'special':
                    ui.field_special_kibo.return_value = ('special',)
                if bad == 'locked':
                    ui.is_fly_up_locked.return_value = True
                if bad == 'lost_hud':
                    ui._mg_is_challenge_hud.return_value = ui.match_white.return_value = False
                if bad == 'overlay':
                    ui.appear.return_value = True
                if bad == 'combat':
                    ui.is_field_combat.return_value = True
                if bad == 'no_flight':
                    ui.is_flying.return_value = False
                if bad == 'gate':
                    ui.nav_gate_at.side_effect = lambda plane, q: 375.1 <= q[1] <= 375.6
                if bad == 'wall':
                    ui.nav_flight_clear_of_gates.return_value = False
                if bad in ('slope', 'missing_floor', 'too_high'):
                    real = ascent._floor
                    value = {'slope': 105.3, 'missing_floor': None, 'too_high': 108.}[bad]
                    monkeypatch.setattr(ascent, '_floor',
                                        lambda mesh, q: value if 375.1 <= q[1] <= 375.6 else real(mesh, q))
                calls.extend(before)
            ui.minimap.update.return_value = fix
            yield

    def score(_, total):
        assert total == 8
        if ui.step == 10:
            if bad == 'expired':
                ui.elapsed += 10.
            if bad == 'changed':
                ui.device.image = ui.device.image.copy()
            if bad == 'late_plate':
                ui.field_kibo_plates.return_value = [1]
            return {'zero': 0, 'none': None, 'two': 2}.get(bad, 1)
        if bad == 'earlier' and ui.step == 4:
            return 1
        return int(ui.step == 9 and bad != 'one_read')

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = None
    monkeypatch.setattr(race, '_score', score)
    monkeypatch.setattr(ascent, '_range_marker', lambda _: (652, 132, 26) if ui.step < 2 else None)
    assert ascent.first_ascent(ui, course, timer, stick) is (bad is None)
    assert stick.tap.call_count == 1
    if calls:
        assert all(c[0] in ('release', 'fly_vertical_release') for c in stick.mock_calls[len(calls):])
    ui._mg_claim_all_rewards.assert_not_called()
