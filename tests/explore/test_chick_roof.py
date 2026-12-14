"""Use generated silhouettes to exercise the two lights, roof parallax and unchanged counter."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock, call

import numpy as np
import pytest

from tasks.explore.minigames import chick, chick_roof as roof
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_minigame_chick import _transformed


def _course():
    spec = minigame_spec(20010)
    points = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz')]
    return spec, points[10], points[:6] + points[10:]


def _fix(camera=127., **kw):
    params = dict(position=(671.89, 492.01), camera=camera, local=True, plane=101000, similarity=.98, inlier=.61)
    params.update(kw)
    return SimpleNamespace(**params)


def _light(im, x, y):
    im[y-22:y+23, x-2:x+3] = 82, 212, 100
    im[y-21:y+22, x-5:x-3] = im[y-21:y+22, x+3:x+5] = 240
    im[y-21:y-17, x-8:x+9] = 82, 212, 100


def _frame(folded=False, tick=0, *, horizon=-5, eave=-68):
    image = np.full((720, 1280, 3), 28, np.uint8)
    rng = np.random.default_rng(42)
    for x, y, w, h, dy in ((425, 187, 115, 98, horizon), (730, 495, 95, 100, eave)):
        if folded:
            y += dy
        image[y:y+h, x:x+w] = rng.integers(10, 112, (h, w, 1), dtype=np.uint8)
    if folded:
        _light(image, 642, 230)
    else:
        _light(image, 651, 119)
        _light(image, 650, 315)
    crop = image[385:565, 510:760]
    y, x = np.indices(crop.shape[:2])
    if folded:
        shape = abs((x-126) / 50.) ** 1.3 + abs((y-99) / 43.) ** 1.3 <= 1
        crop[22:62, 3:28] = 190
        crop[15:30, 43:113] = 100, 145, 42
        crop[30:44, 66:156] = 100, 180, 42
        crop[60:78, 43:93] = 100, 145, 42
    else:
        shape = abs((x-123) / 56.) ** 1.13 + abs((y-102) / 45.) ** 1.13 <= 1
        crop[20:30, 75:145] = 100, 145, 42
        crop[30:50, 60:192] = 100, 190, 42
        crop[50:66, 65:110] = 100, 145, 42
    crop[shape & (y < 100)] = (175, 175, 175)
    crop[shape & (y >= 100)] = (205, 205, 205)
    crop[132:155, 32:64] = 32 + 40 * (tick % 2)
    return image


@pytest.mark.parametrize('bad', [
    None, 'wrong_site', 'jp', 'changed', 'target', 'top', 'height', 'remaining', 'count', 'total',
])
def test_roof_is_exactly_the_second_stack_after_four_pickups(monkeypatch, bad):
    spec, target, remaining = _course()
    if bad == 'wrong_site':
        spec = minigame_spec(10105)
    if bad == 'jp':
        monkeypatch.setattr(roof, 'game_lang', lambda: 'jp')
    if bad == 'changed':
        spec = replace(spec, objects=spec.objects[:-1])
    if bad == 'target':
        target = (672.5, 491.563, 212.901)
    if bad == 'top':
        target = remaining[7]
    if bad == 'remaining':
        remaining[0] = target
    if bad == 'count':
        remaining.pop()
    assert roof.roof_stack(spec, target, remaining, 210.429 if bad == 'height' else 209.799,
                           25 if bad == 'total' else 26) is (bad is None)


@pytest.mark.parametrize('bad', [
    None, 'stale', 'no_upper', 'no_lower', 'extra_light', 'no_white', 'flat', 'tilt', 'fog', 'wrong_view',
    'layer', 'moved', 'missing', 'plane', 'global', 'weak', 'camera', 'nan', 'jp', 'shape', 'dtype', 'folded',
])
def test_start_needs_two_fresh_spread_views_of_both_lights(monkeypatch, bad):
    first, second = _fix(), _fix(44.7)
    a, b = _frame(), _frame(bad == 'folded', int(bad != 'stale'))
    if bad == 'no_upper':
        b[82:182, 605:703] = 0
    if bad == 'no_lower':
        a[267:366, 605:703] = 0
    if bad == 'extra_light':
        _light(a, 642, 230)
    if bad == 'no_white':
        b[b.min(axis=2) > 227] = 34
    if bad == 'flat':
        b[385:565, 510:760] = 190
    if bad == 'tilt':
        b[137:300] = np.roll(b[137:300], 10, axis=1)
    if bad == 'fog':
        b[460:604, 730:825] = 100
    if bad == 'wrong_view':
        first.camera = 333.
    if bad == 'layer':
        first.position = (672.389, 491.563)
    if bad == 'moved':
        first.position = (672.05, 492.)
    if bad == 'missing':
        second.position = None
    if bad == 'plane':
        first.plane = 100000
    if bad == 'global':
        first.local = False
    if bad == 'weak':
        second.inlier = .48
    if bad == 'camera':
        first.camera = None
    if bad == 'nan':
        second.camera = float('nan')
    if bad == 'jp':
        monkeypatch.setattr(roof, 'game_lang', lambda: 'jp')
    if bad == 'shape':
        a = a[:-3]
    if bad == 'dtype':
        b = b.astype(float)
    assert (roof.roof_view(first, second, a, b) is not None) is (bad is None)


@pytest.mark.parametrize('bad', [
    None, 'stale', 'missing', 'midair', 'reversed', 'pan', 'low', 'high', 'uniform', 'no_light',
    'two_lights', 'no_feathers', 'no_leaves', 'drift', 'overlay',
])
def test_fold_requires_the_stable_lower_view_and_two_different_depths(bad):
    takeoff = roof.roof_view(_fix(335.7), _fix(), _frame(), _frame(tick=1))
    assert takeoff is not None
    if bad == 'missing':
        takeoff = None
    first, second = _fix(332.7), _fix(127.9)
    a = _frame(True)
    b = _frame(True, int(bad != 'stale'))
    if bad == 'midair':
        a = _frame()
    if bad == 'reversed':
        a = _frame(True, horizon=5, eave=20)
    if bad == 'pan':
        b[160:300] = np.roll(b[160:300], 9, axis=1)
    if bad in ('low', 'high', 'uniform'):
        eave = {'low': -90, 'high': -30, 'uniform': -5}[bad]
        a, b = _frame(True, eave=eave), _frame(True, 1, eave=eave)
    if bad == 'no_light':
        b[187:266, 605:703] = 12
    if bad == 'two_lights':
        _light(a, 651, 119)
    if bad == 'no_feathers':
        a[410:550, 510:541] = 20
    if bad == 'no_leaves':
        a[390:450, 546:715] = 20
    if bad == 'drift':
        first.position = second.position = (672.06, 492.01)
    if bad == 'overlay':
        a = None
    assert roof.landed_on_roof(takeoff, first, second, a, b) is (bad is None)


@pytest.mark.parametrize('bad', [
    None, 'unchanged', 'only_one', 'prior_gain', 'expired', 'partial', 'no_fold', 'no_flight', 'popup', 'lost',
    'not_rising', 'wrong_column', 'changed_score', 'other_count',
])
def test_20010_controller_only_relifts_once_and_never_awards_an_animation(monkeypatch, clock, bad):
    ui = _transformed()
    spec, target, remaining = _course()
    prior = 5 if bad == 'other_count' else 4
    monkeypatch.setattr(chick, 'walk_pulse', Mock())
    monkeypatch.setattr(chick, '_score', lambda *_: ui.score)
    original = ui.appear.side_effect

    def appear(button):
        if ui.idx == 6 and bad == 'popup' and button == chick.POPUP_CONFIRM:
            return True
        if ui.idx >= 6 and bad == 'no_flight' and button == chick.CHICK_FLIGHT:
            return False
        return original(button)

    def frames(**kw):
        for i in range(18):
            clock.tick(8. if i == 6 and bad == 'expired' else .7)
            ui.idx = i
            ui.score = prior
            if (i >= 7 and bad is None) or (i >= 5 and bad == 'prior_gain') or (
                    i == 7 and bad == 'only_one') or (i == 6 and bad == 'changed_score'):
                ui.score = 6
            ui.minimap.update.return_value = _fix(336. if i == 5 else 127.)
            image = _frame(i >= 5 and bad != 'no_fold', i)
            if i == 4 or (i == 2 and bad == 'partial'):
                image[:] = 0
            if i >= 6 and bad == 'lost':
                ui.minimap.update.return_value.local = False
            ui.device.image = image
            yield

    ui.appear.side_effect = appear
    ui.loop.side_effect = frames
    result = chick._pick_up(ui, spec, target, 26, prior, 209.799, chick.Timer(150).start(), remaining=remaining,
                            same_column=bad != 'wrong_column', rising=bad != 'not_rising')
    expected = 2 if bad in (None, 'unchanged', 'only_one') else 1
    assert ui.device.click.call_args_list == [call(chick.CHICK_FLIGHT)] * expected
    assert result == (6 if bad in (None, 'prior_gain') else None)
    chick.walk_pulse.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
