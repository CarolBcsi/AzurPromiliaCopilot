"""Synthetic bright and occluded PL10105 views. No frame or score from a live account."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock, call

import cv2
import numpy as np
import pytest

from tasks.explore.minigames import chick, chick_ascent, chick_bright as bright
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.minimap import MinimapResult
from tests.explore.test_minigame_chick import _transformed

FIX = MinimapResult(plane=100000, position=(161.15, -475.25), camera=229., local=True,
                    similarity=.96, inlier=.72)


def _scene(spread, shift=0, *, covered=False, patch=False):
    a = np.full((720, 1280, 3), (25, 30, 34), np.uint8)
    if spread:
        shape = [(11, 24, 68), (11, 0, 69), (10, 19, 102), (10, 28, 79)]
        x, y = 548+47+shift, 373+31
    else:
        shape = [(14, 32, 56), (14, 0, 48), (14, 41, 68), (14, 58, 80)]
        x, y = 548+56+shift, 373+22
    for height, left, right in shape:
        a[y:y+height, x+left:x+right] = (110, 194, 49)
        a[y:y+height, x+left:x+right:7 if spread else 3] = (110, 159 if spread else 166, 49)
        y += height
    if patch:
        a[448:488, 680:696] = (110, 194, 49)
        a[448, 696:715] = (110, 194, 49)
        a[495:532, 682:695] = 110
    tip = (112, 200, 125)
    hx, hy = (613+shift, 203+5*shift) if spread else (613+shift, 176)
    sx, sy = (794+shift, 407+3*shift) if spread else (796+shift, 391)
    if covered:
        for centre, radius in (((hx, 128), 17), ((sx, 365), 13)):
            cv2.circle(a, centre, radius, (35, 155, 241), -1)
            cv2.circle(a, centre, 9, (244, 250, 255), -1)
        a[hy-13:hy+1, hx-7:hx+7] = tip
        a[sy-7:sy+1, sx-4:sx+4] = tip
    else:
        a[hy-48:hy-41, hx-9:hx+9] = tip
        a[hy-41:hy+2, hx-4:hx+4] = tip
        a[sy-30:sy-24, sx-5:sx+6] = tip
        a[sy-24:sy+2, sx-2:sx+3] = tip
    return a


@pytest.fixture
def watch(monkeypatch):
    watch = SimpleNamespace(now=0.)
    monkeypatch.setattr(bright, 'time', SimpleNamespace(perf_counter=lambda: watch.now))
    monkeypatch.setattr(bright, 'game_lang', lambda: 'cn')
    return watch


def _air():
    return chick_ascent.ledge_view(FIX, FIX, _scene(True), _scene(True, 2))


def test_only_the_lower_right_detached_leaf_can_explain_the_ledge_occlusion(watch):
    a = _scene(True, 2, patch=True)
    assert bright._leaves(a, True)
    a[448:488, 551:586] = a[448:488, 680:715]
    a[448:488, 680:715] = 30
    assert not bright._leaves(a, True)


@pytest.mark.parametrize('bad', [
    None, 'duplicate', 'no_lamp', 'covered', 'fold', 'blur', 'no_texture', 'wrong_position',
    'shift', 'camera', 'no_fix', 'plane', 'weak', 'jp', 'stale_lamps', 'wrong_size',
])
def test_spread_needs_two_complete_clear_views_and_stable_fixes(watch, monkeypatch, bad):
    before, after = _scene(True), _scene(bad != 'fold', 2, covered=bad == 'covered')
    fix = replace(FIX, **{
        'wrong_position': {'position': (161.8, -475.25)}, 'shift': {'position': (161.35, -475.25)},
        'camera': {'camera': 215.}, 'no_fix': {'local': False}, 'plane': {'plane': 101000},
        'weak': {'similarity': .68},
    }.get(bad, {}))
    if bad == 'duplicate':
        after = before.copy()
    if bad == 'no_lamp':
        after[325:438, 740:848] = 30
    if bad == 'blur':
        after[495:532, 585:695] = 190
    if bad == 'no_texture':
        after[373:493, 548:732, 1][after[373:493, 548:732, 1] > 136] = 185
    if bad == 'jp':
        monkeypatch.setattr(bright, 'game_lang', lambda: 'jp')
    if bad == 'stale_lamps':
        after[95:245] = before[95:245]
    if bad == 'wrong_size':
        after = after[:680]
    spread = chick_ascent.ledge_view(FIX, fix, before, after)
    assert isinstance(spread, bright.BrightSpread) == (bad is None)


@pytest.mark.parametrize('bad', [
    None, 'both_covered', 'stale', 'early', 'spread', 'one_ground', 'missing_high', 'missing_low',
    'only_blue', 'only_green', 'covered_one', 'shift', 'camera', 'stale_body', 'changed_height', 'second_body',
])
def test_two_folds_use_both_actual_green_tips_even_when_blue_markers_are_visible(watch, bad):
    spread = _air()
    assert isinstance(spread, bright.BrightSpread)
    watch.now = {'stale': 7.1, 'early': 1.1}.get(bad, 3.4)
    before = _scene(bad == 'spread', covered=bad == 'both_covered')
    after = _scene(False, 2, covered=True)
    fix = replace(FIX, **{
        'shift': {'position': (161.38, -475.25)}, 'camera': {'camera': 231.},
    }.get(bad, {}))
    if bad == 'one_ground':
        after = before.copy()
    if bad == 'missing_high':
        after[160:190, 590:640] = 32
    if bad == 'missing_low':
        after[380:406, 770:820] = 32
    if bad == 'only_blue':
        after[160:185, 590:640] = after[380:405, 770:820] = 30
    if bad in ('only_green', 'covered_one'):
        after[100:158, 580:645] = 30
        if bad == 'only_green':
            after[330:381, 760:835] = 30
    if bad == 'stale_body':
        after[373:493, 548:732] = before[373:493, 548:732]
    if bad == 'changed_height':
        after[160:185, 590:640] = np.roll(after[160:185, 590:640], 7, axis=0)
    if bad == 'second_body':
        after[388:429, 550:586] = (110, 177, 52)
    landed = chick_ascent.landed_on_ledge(spread, FIX, fix, before, after)
    assert bool(landed) == (bad in (None, 'both_covered'))


@pytest.mark.parametrize('bad', [None, 'no_progress', 'one_score', 'transient', 'thirteen', 'late_popup', 'no_tip'])
def test_bright_lift_is_only_a_single_second_attempt_at_the_old_twelve(monkeypatch, clock, watch, bad):
    ui = _transformed()
    spec = minigame_spec(10105)
    collected = 13 if bad == 'thirteen' else 12
    ui.minimap.update.return_value = FIX
    monkeypatch.setattr(chick, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(chick, '_score', lambda *_: ui.score)
    monkeypatch.setattr(chick, 'walk_pulse', Mock())
    old = ui.appear.side_effect
    ui.appear.side_effect = lambda button: (
        bad == 'late_popup' and ui.index == 6 and button == chick.POPUP_CONFIRM) or old(button)

    def frames(**kw):
        for i in range(17):
            ui.index = i
            watch.now += .7
            clock.tick(.7)
            ui.score = collected
            if (i >= 7 and bad is None) or (i == 7 and bad == 'one_score') or (i == 4 and bad == 'transient'):
                ui.score = 13
            a = _scene(i <= 3, 2 if i % 2 else 0, covered=i >= 6)
            if i == 4:
                a[:] = 0
            if bad == 'no_tip' and i >= 5:
                a[380:406, 770:820] = 0
            ui.device.image = a
            yield

    ui.loop.side_effect = frames
    result = chick._pick_up(ui, spec, (161.336, -475.379, 138.116), 19, collected, 135.364,
                            chick.Timer(150).start(), same_column=True, rising=True)
    assert result == (13 if bad is None else None)
    expected = 2 if bad in (None, 'no_progress', 'one_score') else 1
    assert ui.device.click.call_args_list == [call(chick.CHICK_FLIGHT)] * expected
    chick.walk_pulse.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
