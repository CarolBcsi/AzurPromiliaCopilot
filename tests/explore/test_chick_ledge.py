"""Reproduce the PL10105 rock ledge at 12/19 without inferring any score from the animation."""
from types import SimpleNamespace
from unittest.mock import Mock, call

import numpy as np
import pytest

from tasks.explore.minigames import chick, chick_airborne
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_minigame_chick import _transformed


@pytest.mark.parametrize('bad', [
    None, 'no_progress', 'one_score', 'first_score', 'already_grounded', 'partial', 'spinning',
    'shift', 'camera', 'dropped', 'same_frame', 'popup', 'unknown', 'one_ground', 'expired',
    'different_course', 'jp', 'not_rising', 'other_column', 'missing_gear', 'score_changed', 'slower',
    'transient_score',
])
def test_10105_single_lift_only_after_confirmed_landing(monkeypatch, clock, bad):
    ui = _transformed()
    spec = minigame_spec(10106 if bad == 'different_course' else 10105)
    target = (161.336, -475.379, 138.116 if bad != 'other_column' else 140.286)
    monkeypatch.setattr(chick, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(chick, '_score', lambda *_: ui.score)
    monkeypatch.setattr(chick, 'walk_pulse', Mock())
    monkeypatch.setattr(chick_airborne, 'air_state',
                        lambda image, **kw: {1: 'airborne', 2: 'grounded'}.get(image[0, 0, 0]))
    monkeypatch.setattr(chick_airborne, 'same_height', lambda *_: bad != 'dropped')
    original = ui.appear.side_effect

    def appear(button):
        if button == chick.POPUP_CONFIRM and bad == 'popup' and ui.index == 6:
            return True
        if button == chick.CHICK_FLIGHT and bad == 'missing_gear' and ui.index >= 6:
            return False
        return original(button)

    def frames(**kw):
        state = [1] * 4 + [0, 2, 2] + [1] * 9
        if bad == 'already_grounded':
            state[:4] = [2] * 4
        if bad == 'partial':
            state[2] = 0
        if bad == 'spinning':
            state[5:7] = [1, 1]
        if bad == 'one_ground':
            state[6] = 0
        if bad == 'unknown':
            state[5:7] = [0, 0]
        if bad == 'transient_score':
            state[7:10] = [2, 2, 2]
        for i, leaf in enumerate(state):
            ui.index = i
            clock.tick({'expired': 7., 'slower': 4.3}.get(bad, .7) if i == 6 else .7)
            ui.score = 12
            if (i >= 7 and bad is None) or (i >= 5 and bad == 'first_score'):
                ui.score = 14
            if bad == 'one_score' and i == 7 or bad in ('score_changed', 'transient_score') and i == 6:
                ui.score = 13
            ui.minimap.update.return_value = SimpleNamespace(
                position=(161.55 if i >= 5 and bad == 'shift' else 161.12, -475.36),
                camera=223. if i >= 5 and bad == 'camera' else 219.,
                plane=spec.plane, local=True, similarity=.98, inlier=.8,
            )
            frame = np.zeros((720, 1280, 3), dtype=np.uint8)
            frame[0, 0] = leaf
            frame[409:427, 610:636] = 20 * (i % 8) if bad != 'same_frame' else 0
            ui.device.image = frame
            yield

    ui.appear.side_effect = appear
    ui.loop.side_effect = frames
    result = chick._pick_up(ui, spec, target, 19, 12, 135.364, chick.Timer(150).start(),
                            same_column=True, rising=bad != 'not_rising')
    expected = 2 if bad in (None, 'no_progress', 'one_score', 'slower') else 1
    assert ui.device.click.call_args_list == [call(chick.CHICK_FLIGHT)] * expected
    assert result == (14 if bad in (None, 'first_score') else None)
    chick.walk_pulse.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'unchanged', 'late_score', 'one_score', 'lost', 'unknown', 'popup', 'moved', 'no_turn', 'one_fold',
])
def test_10105_turn_with_two_shaded_fold_views_does_not_award_a_seed(monkeypatch, clock, bad):
    from tests.explore.test_chick_airborne import _shade

    ui = _transformed()
    spec = minigame_spec(10105)
    monkeypatch.setattr(chick, '_score', lambda *_: ui.score)
    monkeypatch.setattr(chick, 'walk_pulse', Mock())
    original = ui.appear.side_effect

    def frames(**kwargs):
        for i, leaf in enumerate(('spread', 'spread', 'turn', 'spread', 'turn', 'fold', 'fold', 'spread', 'spread')):
            clock.tick((.6, 1.1, .4, .65, .9, 2.4, .56, .8, .4)[i])
            ui.index = i
            ui.score = 12
            if (i >= 7 and bad is None) or (i == 7 and bad == 'one_score') or (i == 4 and bad == 'late_score'):
                ui.score = 13
            if bad == 'unknown' and i == 2:
                ui.score = None
            ui.minimap.update.return_value = SimpleNamespace(
                plane=spec.plane, position=(161.6 if i == 2 and bad == 'moved' else 161.2, -475.31),
                camera=219., similarity=.97, inlier=.73, local=not (bad == 'lost' and i == 2))
            image = _shade('turn' if bad == 'one_fold' and i == 6 else leaf)
            image[407:417, 563:584] = i * 19
            if bad == 'no_turn' and i == 2:
                image[373:493, 548:732] = 12
            ui.device.image = image
            yield

    ui.loop.side_effect = frames
    ui.appear.side_effect = lambda b: (b == chick.POPUP_CONFIRM and bad == 'popup' and ui.index == 2) or original(b)
    result = chick._pick_up(ui, spec, (161.336, -475.379, 138.116), 19, 12, 135.364, chick.Timer(150).start(),
                            same_column=True, rising=True)
    assert result == (13 if bad is None else None)
    clicks = 0 if bad == 'popup' else 2 if bad in (None, 'unchanged', 'one_score') else 1
    assert ui.device.click.call_args_list == [call(chick.CHICK_FLIGHT)] * clicks
    chick.walk_pulse.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
