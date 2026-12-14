"""Verify the post-west 13/19 ledge independently of the earlier two-light 12/19 route."""
from dataclasses import replace
from unittest.mock import Mock, call

import numpy as np
import pytest

from tasks.explore.minigames import chick, chick_west_return as west
from tasks.explore.minigames.chick_course import BASE, FAR, STACK, WEST
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.minimap import MinimapResult
from tests.explore.test_chick_airborne import _seed
from tests.explore.test_minigame_chick import _transformed

FIX = MinimapResult(plane=100000, position=(161.18, -475.34), camera=221., local=True,
                    similarity=.966, inlier=.73)
REMAINING = (*STACK[1:], *FAR)


def _scene(spread, shift=0):
    a = np.full((720, 1280, 3), 11, np.uint8)
    a[343:446, 761:922] = 31
    a[343:446:2, 761:922] = 41
    for row, values in enumerate(((32, 39, 34), (20, 28, 34), (18, 12, 26))):
        y = 468 + 19 * row
        for col, value in enumerate(values):
            x = 808 + 31 * col
            a[y:y+19, x:x+31] = value
            a[y:y+19, x:x+31:2] += 9
            a[y:y+19, x+1:x+31:2] -= 9
    if spread:
        shape = [(21, 21, 38), (0, 0, 77), (33, 33, 65), (36, 36, 32)]
        y, h = 407, 40
    else:
        shape = [(0, 10, 28), (12, 12, 50), (44, 56, 29), (58, 58, 17)]
        y, h = 397, 50
    for rows, (left, right, width) in zip(np.array_split(np.arange(h), 4), shape):
        for row, offset in zip(rows, np.linspace(left, right, len(rows))):
            x = 599 + round(offset) + shift
            a[y+row, x:x+width] = (120, 156, 62)
            a[y+row, x:x+width:2 if spread else 12] = (120, 180 if spread else 195, 62)
    _seed(a, (632 if spread else 637) + shift, 146 + shift, True)
    return a


@pytest.mark.parametrize('bad', [
    None, 'jp', 'other', 'changed', 'early', 'late', 'total', 'via', 'missing', 'west', 'height', 'column',
    'target', 'not_rising',
])
def test_10105_requires_the_exact_six_remaining_seeds_and_prior_base(monkeypatch, bad):
    spec = minigame_spec(10106 if bad == 'other' else 10105)
    monkeypatch.setattr(west, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    if bad == 'changed':
        spec = replace(spec, objects=spec.objects[:-1])
    remaining = list(REMAINING)
    if bad == 'west':
        remaining[-1] = WEST
    if bad == 'missing':
        remaining.pop()
    answer = west.west_stack(spec, STACK[2 if bad == 'target' else 1], remaining,
                             134.274 if bad == 'height' else BASE[2], 18 if bad == 'total' else 19,
                             {'early': 12, 'late': 14}.get(bad, 13), bad != 'not_rising', bad != 'column',
                             [(161., -475.)] if bad == 'via' else ())
    assert answer is (bad is None)


@pytest.mark.parametrize('spread', [True, False])
@pytest.mark.parametrize('bad', [
    None, 'side_light', 'blackout', 'no_tip', 'no_green', 'ledge', 'no_rock', 'other_rock',
    'blur', 'no_texture', 'wrong_state', 'one_body', 'crop', 'grayscale',
])
def test_10105_lone_upper_light_and_real_rock_are_both_required(spread, bad):
    image = _scene(not spread if bad == 'wrong_state' else spread)
    if bad == 'side_light':
        _seed(image, 843, 389, False)
    if bad == 'blackout':
        image[343:446, 761:922] = 0
    if bad == 'no_tip':
        image[97:208, 583:687] = 12
    if bad == 'no_green':
        image[97:208, 583:687, 0] = image[97:208, 583:687, 1]
    if bad == 'ledge':
        image[482:532, 530:728] = 98
    if bad == 'no_rock':
        image[468:524, 808:902] = 22
    if bad == 'other_rock':
        image[468:524, 808:902] = image[468:524, 808:902][::-1].copy()
    if bad == 'blur':
        image[405:426, 530:728] = 91
    if bad == 'no_texture':
        patch = image[373:493, 548:732, 1]
        patch[patch > 136] = 164
    if bad == 'one_body':
        image[380:428, 549:583] = (120, 156, 62)
    if bad == 'crop':
        image = image[:680]
    if bad == 'grayscale':
        image = image[:, :, 0]
    assert bool(west._view(image, spread)) == (bad is None)


@pytest.mark.parametrize('bad', [
    None, 'one', 'stale', 'gap', 'rotation', 'camera', 'shift', 'plane', 'global', 'weak', 'fixed_body',
    'fixed_light', 'too_early', 'too_late', 'mixed', 'changed_camera', 'frozen', 'stale_fold',
])
def test_10105_spread_and_fold_are_distinct_pairs(clock, bad):
    before, after = _scene(True), _scene(True, 3)
    if bad == 'fixed_body':
        after[373:493, 548:732] = before[373:493, 548:732]
    if bad == 'fixed_light':
        after[97:208, 583:687] = before[97:208, 583:687]
    fix = replace(FIX, **{
        'rotation': {'camera': 225.}, 'camera': {'camera': None}, 'shift': {'position': (161.44, -475.34)},
        'plane': {'plane': 101000}, 'global': {'local': False}, 'weak': {'inlier': .5},
    }.get(bad, {}))
    clock.tick(3.)
    history = [(FIX, before, clock.now - (1.7 if bad == 'gap' else .45)), (fix, after, clock.now)]
    if bad == 'stale':
        clock.tick(.8)
    spread = west.west_spread(history[1:] if bad == 'one' else history)
    if bad in ('one', 'stale', 'gap', 'rotation', 'camera', 'shift', 'plane', 'global', 'weak',
               'fixed_body', 'fixed_light'):
        assert spread is None
        return
    assert spread is not None
    clock.tick({'too_early': 1.8, 'too_late': 7.}.get(bad, 3.4))
    before, after = _scene(False), _scene(bad == 'mixed', 2)
    if bad == 'frozen':
        after = before.copy()
    if bad == 'stale_fold':
        after[97:208, 583:687] = before[97:208, 583:687]
    ground = replace(FIX, camera=214. if bad == 'changed_camera' else 219.7)
    assert west.west_landed(spread, ground, ground, before, after) is (bad is None)


@pytest.mark.parametrize('bad', [
    None, 'no_progress', 'one_higher', 'higher_before', 'unknown', 'one_ground', 'no_wings', 'west_light', 'stale',
    'rare', 'wild', 'large', 'bars', 'auto', 'combat', 'combo', 'popup', 'changed', 'deadline',
    'no_hud', 'lost', 'no_gear', 'no_rotation', 'unexpected_column', '12_route',
])
def test_10105_real_pickup_loop_needs_continuous_west_return_evidence(clock, monkeypatch, bad):
    ui = _transformed()
    spec = minigame_spec(10105)
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.is_auto_fighting.return_value = ui.is_combo.return_value = ui.is_field_combat.return_value = False
    ui.index = 0
    ui.score = 13
    ui.fresh = False
    original = ui.appear.side_effect

    def appear(button):
        if ui.index == 7 and ui.fresh:
            if button == chick.POPUP_CONFIRM and bad == 'popup':
                return True
            if button == chick.CHICK_FLIGHT and bad == 'no_gear':
                return False
        return not (bad == 'no_hud' and ui.index == 5) and original(button)

    def enemies(image):
        ui.fresh = True
        if bad == 'changed':
            ui.device.image = image.copy()
        if bad == 'deadline':
            clock.tick(36.)
        return [object()] if bad == 'bars' else []

    def frames(**kw):
        for i, dt in enumerate((.6, .6, .6, .6, .6, 1.1, 2.1, .4, .9, .45)):
            ui.index = i
            clock.tick(7.5 if i == 6 and bad == 'stale' else dt)
            ui.score = 12 if bad == '12_route' else 13
            if (i == 5 and bad == 'higher_before') or (i == 8 and bad == 'one_higher') or (i >= 8 and not bad):
                ui.score = 15
            if bad == 'unknown' and i == 5:
                ui.score = None
            fix = replace(FIX, camera=222. if i < 5 else 219.7, local=not (bad == 'lost' and i == 5))
            if bad == 'no_rotation' and i == 7:
                fix = replace(fix, camera=None)
            ui.minimap.update.return_value = fix
            image = _scene(i < 5 or i > 7, 3 if i % 2 == 0 else 0)
            if (i == 5 or (i == 6 and bad == 'one_ground') or (i == 3 and bad == 'no_wings')):
                image[373:493, 548:732] = 10
            if bad == 'west_light' and i == 7:
                _seed(image, 843, 389, False)
            if i == 7:
                ui.field_special_kibo.return_value = 'rare' if bad == 'rare' else None
                ui.field_kibo_plates.return_value = [object()] if bad == 'wild' else []
                ui.is_auto_fighting.return_value = bad == 'auto'
                ui.is_combo.return_value = bad == 'combo'
                ui.is_field_combat.return_value = bad == 'combat'
            ui.device.image = image
            yield

    ui.loop.side_effect = frames
    ui.appear.side_effect = appear
    monkeypatch.setattr(chick, '_score', lambda *_: ui.score)
    monkeypatch.setattr(chick, 'walk_pulse', Mock())
    monkeypatch.setattr('tasks.explore.minigames.camps._close_plate', lambda _: bad == 'large')
    monkeypatch.setattr('tasks.combat.enemy.enemy_bars', enemies)
    watch = Mock(wraps=west.west_spread)
    monkeypatch.setattr(west, 'west_spread', watch)
    rest = (*REMAINING, WEST) if bad == '12_route' else REMAINING
    target = STACK[2] if bad == 'unexpected_column' else STACK[1]
    score = chick._pick_up(ui, spec, target, 19, 12 if bad == '12_route' else 13, BASE[2],
                           chick.Timer(36.).start(), remaining=rest, same_column=True, rising=True)
    if bad == '12_route':
        watch.assert_not_called()
    expected = 2 if bad in (None, 'no_progress', 'one_higher') else 1
    assert ui.device.click.call_args_list == [call(chick.CHICK_FLIGHT)] * expected
    assert score == (None if bad else 15)
    chick.walk_pulse.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
