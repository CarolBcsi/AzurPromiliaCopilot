"""PL10101: a bright outer map feature can reverse successive stick commands."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import chick, chick_camera as camera
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController
from tasks.map.minimap.minimap import MinimapTracker
from tasks.map.resource.resource import angle_diff, bearing
from tests.explore.test_minigame_chick import _transformed

FIRST = (-362.58, -348.60)
LOW = (-368.548, -357.542, 105.774)


def _view(stamp, tick, *, raw=356., inner=197., outer=352., position=FIRST):
    return camera._View(stamp, position, raw, inner, outer, np.full((32, 32, 3), tick, np.uint8))


def _reference(plan):
    first = _view(0., 10, raw=192., inner=195., outer=None)
    second = _view(.65, 110, raw=193., inner=195., outer=None)
    assert plan.resolve(first, second, second.camera) == 193.


@pytest.mark.parametrize('bad', [
    None, 'inconsistent', 'frozen', 'stale', 'moved', 'other', 'ordinary', 'wrong_turn', 'unrelated',
])
def test_11027_infer_the_first_transfer_from_two_inner_cones_and_a_completed_stride(bad):
    p = camera.RidgeCamera()
    aim = (-83.733, -469.287)
    if bad == 'other':
        aim = (-82.06, -460.46)
    p.pulse = (0., (-89.72, -464.88), aim, -219. if bad != 'wrong_turn' else -137., 1.15)
    a = _view(2.19, 10, raw=312.3, inner=350.7, position=(-83.98, -469.11))
    b = _view(2.61, 110, raw=312.6, inner=351.2, position=(-83.98, -469.10))
    if bad == 'inconsistent':
        a.inner = 335.
    if bad == 'frozen':
        b.scene[:] = 10
    if bad == 'stale':
        a.stamp += 5.
        b.stamp += 5.
    if bad == 'moved':
        b.position = (-83.90, -469.49)
    if bad == 'ordinary':
        b.camera = 352.
    if bad == 'unrelated':
        b.inner = 288.
    expected = b.camera if bad in ('other', 'ordinary', 'unrelated') else b.inner if bad is None else None
    assert p.resolve(a, b, b.camera) == expected


def test_ridge_cones_are_limited_to_the_measured_board(monkeypatch):
    ui = SimpleNamespace(minimap=MinimapTracker())
    spec = minigame_spec(11027)
    assert isinstance(camera.market_camera(ui, spec, 18), camera.RidgeCamera)
    assert camera.market_camera(ui, spec, 19) is None
    assert camera.market_camera(ui, replace(spec, type=12), 18) is None
    monkeypatch.setattr(camera, 'game_lang', lambda: 'jp')
    assert camera.market_camera(ui, spec, 18) is None


@pytest.mark.parametrize('bad', [
    None, 'lang', 'other', 'stale', 'total', 'area', 'global', 'weak', 'inlier', 'missing', 'plane',
    'border', 'drift', 'fit', 'flat', 'contrast', 'invalid', 'small',
])
def test_local_band_check_runs_on_the_same_patch_and_keeps_tracker_state(monkeypatch, bad):
    spec = minigame_spec(10101)
    tracker = MinimapTracker()
    tracker.plane = 100000
    tracker.map = SimpleNamespace(screen_to_bearing=lambda a: a)
    tracker.position = FIRST
    tracker.observer = Mock(side_effect=AssertionError('No second minimap update'))
    radius, angle = tracker._polar
    patch = np.full((*radius.shape, 3), 54, np.uint8)
    crop = patch.copy()
    inside = (radius >= 14) & (radius <= 30) & (np.abs((angle - 197. + 180.) % 360. - 180.) < 45.)
    outside = (radius > 30) & (radius <= 56) & (np.abs((angle - 356. + 180.) % 360. - 180.) < 45.)
    if bad != 'flat':
        crop[inside] += 5 if bad == 'contrast' else 26
    crop[outside] += 68
    matched = SimpleNamespace(crop=crop, patch=patch, border=bad == 'border', similarity=.8 if bad == 'fit' else .95,
                              position=(-362., -348.) if bad == 'drift' else FIRST, inlier=.7)
    tracker._locate = Mock(return_value=matched)
    image = np.zeros((720, 1280, 3), np.uint8)
    tracker.get_minimap(image)[:] = crop
    ui = SimpleNamespace(minimap=tracker, device=SimpleNamespace(image=image if bad != 'small' else image[:600]))
    if bad == 'lang':
        monkeypatch.setattr(camera, 'game_lang', lambda: 'jp')
    if bad == 'other':
        spec = minigame_spec(10104)
    if bad == 'stale':
        spec = replace(spec, objects=spec.objects[:-1])
    plan = camera.market_camera(ui, spec, 17 if bad == 'total' else 18)
    if bad in ('lang', 'other', 'stale', 'total'):
        assert plan is None
        return
    fix = SimpleNamespace(local=bad != 'global', position=FIRST, plane=100000,
                          similarity=.81 if bad == 'weak' else .95, inlier=.46 if bad == 'inlier' else .72,
                          camera=tracker.update_camera(matched))
    if bad == 'area':
        fix.position = (5., 8.)
    if bad == 'plane':
        fix.plane = 101000
    if bad == 'missing':
        fix.camera = None
    if bad == 'invalid':
        fix.position = (math.nan, -348.)
    sample = plan.observe(ui, fix)
    if bad is None:
        assert abs(angle_diff(fix.camera, 356.)) < 5.
        assert abs(angle_diff(sample.inner, 197.)) < 5.
        assert abs(angle_diff(sample.outer, 356.)) < 5.
        assert tracker._locate.call_args.args[2:] == (FIRST, 0.)
    else:
        assert sample is None
    assert tracker.CONE_RADIUS == (14, 56) and tracker.CONE_CONTRAST == 4.
    assert tracker.position == FIRST
    tracker.observer.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'no_prior', 'single', 'frozen', 'stale_pair', 'old_reference', 'inconsistent', 'moved',
    'bad_cone', 'outer_missing', 'outer_mismatch', 'no_difference', 'nan',
])
def test_two_fresh_inner_readings_need_a_recent_independent_heading(bad):
    plan = camera.MarketCamera()
    if bad != 'no_prior':
        _reference(plan)
    a, b = _view(2., 10), _view(2.6, 125)
    if bad == 'single':
        a = None
    if bad == 'frozen':
        b.scene[:] = 14
    if bad == 'stale_pair':
        b.stamp = 4.1
    if bad == 'old_reference':
        a.stamp, b.stamp = 9., 9.6
    if bad == 'inconsistent':
        a.inner = 172.
    if bad == 'moved':
        a.position = (-364., -349.)
    if bad == 'bad_cone':
        a.camera = 321.
    if bad == 'outer_missing':
        b.outer = None
    if bad == 'outer_mismatch':
        b.outer = 309.
    if bad == 'no_difference':
        b.camera = 198.
    if bad == 'nan':
        b.camera = math.nan
    result = plan.resolve(a, b, b.camera)
    if bad is None:
        assert result == 197.
    elif bad == 'no_difference':
        assert result == b.camera
    else:
        assert result is None


@pytest.mark.parametrize('case', ['clean', 'collision', 'late', 'short', 'teleport', 'backwards', 'turn'])
def test_only_a_clean_measured_stride_can_back_a_conflicting_cone(case):
    plan = camera.MarketCamera()
    a, b = _view(2., 10), _view(2.6, 130)
    start = (-363.22, -350.55)
    aim = (-362.349, -348.236)
    stick = -166.
    if case == 'collision':
        aim = (-368., -349.8)
    if case == 'late':
        b.stamp, a.stamp = 8., 7.5
    if case == 'short':
        start = (-362.64, -349.)
    if case == 'teleport':
        start = (-369., -362.)
    if case == 'backwards':
        aim = (-364., -357.)
    if case == 'turn':
        stick += 63.
    plan.pulse = (.5, start, aim, stick, .42)
    result = plan.resolve(a, b, b.camera)
    if case == 'clean':
        assert result == 197. and plan.pulse is None
    else:
        assert result is None


@pytest.mark.parametrize('case', ['ok', 'one', 'frozen', 'popup', 'no_hud', 'wrong_score', 'no_heading', 'expired'])
def test_first_return_command_uses_the_inner_angle_without_awarding_a_seed(monkeypatch, clock, case):
    spec = minigame_spec(10101)
    ui = _transformed()
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.minimap.update.return_value = SimpleNamespace(
        position=FIRST, plane=100000, local=True, camera=356., similarity=.95, inlier=.7)
    plan = camera.MarketCamera()
    if case != 'no_heading':
        _reference(plan)
    now = SimpleNamespace(t=2.)
    monkeypatch.setattr(camera, 'time', SimpleNamespace(monotonic=lambda: now.t))
    monkeypatch.setattr(camera, '_cones', lambda *_: (197., 352.))
    monkeypatch.setattr(chick, 'walk_pulse', Mock())
    if case in ('popup', 'no_hud'):
        ui.appear.side_effect = lambda _: case == 'popup'
    monkeypatch.setattr(chick, '_score', lambda *_: 0 if case == 'wrong_score' else 1)

    def frames(**kw):
        for tick in (10, 120):
            now.t += .5
            clock.tick(.5)
            ui.device.image[120:280, 400:480] = tick if case != 'frozen' else 10
            yield None
            if case == 'one':
                break

    ui.loop.side_effect = frames
    via = chick._bypass_pair(spec, FIRST, LOW)
    budget = SimpleNamespace(reached=lambda: case == 'expired')
    assert chick._pick_up(ui, spec, LOW, 18, 1, 106.098, budget, via=via, camera_check=plan) is None
    if case == 'ok':
        chick.walk_pulse.assert_called_once()
        _, angle, ms = chick.walk_pulse.call_args.args
        assert angle == pytest.approx(bearing(FIRST, via[0]) - 197. - GotoController.CONE_OFFSET)
        # 09:11:01 the old -188 degree command moved 6.4 m due north.
        assert abs(angle_diff(angle, -188.)) > 145. and 100 <= ms <= 1150
    else:
        chick.walk_pulse.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'inconsistent', 'angle', 'age', 'turn', 'marker', 'weak', 'hop', 'short',
    'movement', 'distance', 'score', 'inactive', 'other', 'waypoint', 'one', 'ordinary',
])
def test_sixth_seed_preserves_only_a_recent_measured_flight_to_the_corner(monkeypatch, clock, bad):
    ui = _transformed()
    spec = minigame_spec(10101)
    plan = camera.MarketCamera()
    # 10:03:08.913, immediately after verifying the inner cone at 214.3 degrees.
    plan.reference = (8.90, 214.3)
    plan.pulse = (8.913, (-372.38, -347.76), (-373.798, -342.842), 133., 1.93)
    if bad == 'inconsistent':
        # A shorter valid approach amplifies a .24 m disagreement into
        # two different headings, even with both fixes in the pickup area.
        plan.pulse = (8.913, (-373.58, -345.50), plan.pulse[2], 133., 1.05)
    if bad == 'turn':
        plan.pulse = (*plan.pulse[:3], 90., 1.93)
    if bad == 'short':
        plan.pulse = (*plan.pulse[:4], .3)
    now = SimpleNamespace(t=16.2 if bad == 'age' else 14.041)
    monkeypatch.setattr(camera, 'time', SimpleNamespace(monotonic=lambda: now.t))
    monkeypatch.setattr(plan, 'observe', lambda *args: None)
    monkeypatch.setattr(chick, 'walk_pulse', Mock())
    monkeypatch.setattr(chick, '_score', lambda *_: 5 if bad == 'score' else 6)
    if bad == 'inactive':
        ui.appear.side_effect = lambda button: False

    def frames(**kw):
        for i in range(1 if bad == 'one' else 2):
            position = (-374.43, -342.88)
            if i and bad == 'movement':
                position = (-374.07, -342.88)
            if bad == 'distance':
                position = (-375.1, -342.8)
            if bad == 'hop':
                position = (-373.4, -344.02)
            if bad == 'inconsistent':
                position = (-374.43 + .24 * i, -342.88)
            angle = 214. if bad == 'ordinary' else 8. if i and bad == 'angle' else 0.
            ui.minimap.update.return_value = SimpleNamespace(
                plane=100000, position=position, local=True, camera=angle,
                inlier=.5 if bad == 'marker' else .74, similarity=.8 if bad == 'weak' else .95)
            yield

    ui.loop.side_effect = frames
    log = (-368.512, -337.316, 112.35)
    target = (-355.364, -357.99, 107.245) if bad == 'other' else log
    via = [(-366.17, -355.84)] if bad == 'waypoint' else []
    assert chick._pick_up(ui, spec, target, 18, 6, 112.35, chick.Timer(150).start(),
                          via=via, airborne=True, camera_check=plan) is None
    if bad in ('other', 'waypoint'):
        assert chick.walk_pulse.call_args.args[1] == pytest.approx(
            bearing((-374.43, -342.88), via[0] if via else target) - GotoController.CONE_OFFSET)
    elif bad in (None, 'ordinary'):
        camera_used = 214.3 if bad is None else 214.
        chick.walk_pulse.assert_called_once_with(
            ui.device, pytest.approx(bearing((-374.43, -342.88), log) - camera_used - GotoController.CONE_OFFSET), 2200)
    else:
        chick.walk_pulse.assert_not_called()
    ui.device.click.assert_not_called()
