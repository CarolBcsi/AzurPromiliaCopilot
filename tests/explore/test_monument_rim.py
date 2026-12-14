"""Both orange edges, the real prompt, and the change to blue are independent requirements."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import monument, monument_rim as rim
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import OCR_MG_INTERACT
from tasks.map.route.walk import load_walk


def _left(state):
    a = np.zeros((720, 1280, 3), np.uint8)
    if state in ('up', 'flash'):
        a[402:405, 523:601] = 241
        a[446:448, 451:508] = 240
        a[545:605, 402:405] = 243
        for i in range(110):
            x = 482 - round(i * 29/109)
            a[467+i, x:x+27] = (254, 214, 152)
        for i in range(128):
            y = 580 - round(i * 7/127)
            a[y:y+15, 484+i] = (253, 213, 152)
        a[401:560, 613:820] = (104, 127, 182)
    if state in ('down', 'flash'):
        a[470:570, 463:509] = (76, 166, 253)
        a[572:593, 485:610] = (75, 166, 252)
    return a


@pytest.mark.parametrize('bad', [None, 'flat', 'missing', 'lower', 'flash', 'blank', 'white', 'up', 'shift'])
def test_011717_both_visible_rails_must_have_the_measured_slopes_and_outline(bad):
    a = _left('up')
    b = _left('down')
    if bad == 'flat':
        a[572:600, 484:612] = 0
        a[574:589, 484:612] = (253, 213, 152)
    if bad == 'missing':
        a[466:571, 450:525] = 0
    if bad == 'lower':
        b[572:595] = 0
    if bad == 'flash':
        b = _left('flash')
    if bad == 'blank':
        b[:] = 0
    if bad == 'white':
        a[396:414, 520:606] = 0
    if bad == 'up':
        b = a
    if bad == 'shift':
        a = np.roll(a, 22, axis=1)
    assert rim._left_rim(a, False) is (bad not in ('flat', 'missing', 'white', 'shift'))
    assert rim._left_rim(b, True) is (bad not in ('lower', 'flash', 'blank', 'up'))
    assert not rim._left_rim(a, True)


@pytest.mark.parametrize('bad', [
    None, 'wrong', 'one', 'frozen', 'after', 'inactive', 'layer', 'moved', 'gate', 'lost', 'special',
    'plate', 'held', 'locked', 'hp', 'wrong_progress', 'single_blue', 'frozen_blue', 'repeated_orange',
])
def test_011724_first_switch_after_a_stalled_walk_requires_two_new_views_in_each_state(monkeypatch, bad):
    ui = Mock()
    board = monument.MonumentSquare(ui, minigame_spec(20388))
    board._walk = Mock(return_value=False)
    board._inspect_object = Mock(return_value=False)
    board._active = Mock(return_value=bad != 'inactive')
    ui.device.image = _left('up')
    ui.minimap.position = (896.32, -19.66)
    ui.is_in_main.return_value = ui._has_nav_context.return_value = ui.is_hp_bar.return_value = True
    ui.is_auto_fighting.return_value = ui.is_combo.return_value = ui.is_field_combat.return_value = False
    ui.is_flying.return_value = ui.is_mounted.return_value = ui.appear.return_value = False
    ui.is_world_dead.return_value = False
    ui.joystick.is_down = bad == 'held'
    ui.is_field_locked_on.return_value = bad == 'locked'
    ui.hp_ratio.return_value = .7 if bad == 'hp' else 1.
    ui.field_special_kibo.return_value = 'rare' if bad == 'special' else None
    ui.field_kibo_plates.return_value = [object()] if bad == 'plate' else []
    ui.nav_height_here.return_value = 233.98 if bad == 'layer' else 245.31
    ui.nav_gate_at.return_value = False
    ui.nav_flight_clear_of_gates.return_value = bad != 'gate'
    ui.nav_walk.side_effect = load_walk
    monkeypatch.setattr(monument, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(rim, 'game_lang', lambda: 'cn')
    row = SimpleNamespace(ocr_text='按压', score=.99, center=(808, 364), button='press')
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [row, row] if bad == 'wrong' else [row])
    monkeypatch.setattr(monument.OCR_MONUMENT_PROGRESS, 'ocr_single_line',
                        lambda _: '1/2' if bad == 'wrong_progress' else '0/2')

    def frames(**kw):
        for i, state in enumerate(['up', 'up', 'flash', 'down', 'down']):
            if (i == 1 and bad == 'one') or (i == 4 and bad == 'single_blue'):
                break
            ui.device.image = _left('up' if bad == 'repeated_orange' else state)
            if bad != 'frozen' and not (bad == 'frozen_blue' and i >= 3):
                ui.device.image[156:260, 341:404] = i * 44
            ui.minimap.update.return_value = SimpleNamespace(
                position=(896.7, -19.67) if bad == 'moved' else ui.minimap.position,
                local=bad != 'lost', plane=101000, camera=350.4, similarity=.97, inlier=.65)
            if i == 3 and bad == 'after':
                ui.field_special_kibo.return_value = 'rare'
            yield

    ui.loop.side_effect = frames
    assert board._toggle(rim.SWITCH) is (bad is None)
    assert (rim.SWITCH in board.raised) is (bad is not None)
    if bad in (None, 'after', 'single_blue', 'frozen_blue', 'repeated_orange'):
        ui.device.click.assert_called_once_with('press')
    else:
        ui.device.click.assert_not_called()
    ui.field_fight.assert_not_called()


def _image(state):
    a = np.zeros((720, 1280, 3), np.uint8)
    if state in ('up', 'flash'):
        a[478:568, 479:511] = (240, 168, 60)
        a[575:589, 486:604] = (240, 168, 60)
        a[564:576, 667:810] = (240, 168, 60)
        # A blue patch is already visible on the floor before pressing.
        a[401:551, 580:782] = (60, 156, 243)
        if state == 'flash':
            a[414:462, 410:564] = (60, 156, 243)
    if state == 'down':
        a[470:504, 476:538] = (60, 156, 243)
        a[548:581, 692:797] = (60, 156, 243)
    return a


@pytest.mark.parametrize('bad', [
    None, 'empty', 'single', 'flat', 'missing', 'flash', 'solid', 'down', 'blue_one_side', 'streak', 'shape',
])
def test_surface_needs_both_front_bands_and_the_left_strip(bad):
    a = _image(bad if bad in ('empty', 'flash', 'down') else 'up')
    if bad == 'shape':
        a = a[:620]
    if bad == 'missing':
        a[450:570, :545] = 0
    if bad == 'single':
        a[558:, 651:] = 0
    if bad == 'solid':
        a[548:600] = (240, 168, 60)
    if bad == 'flat':
        a[540:, 651:] = 0
        a[575:589, 667:810] = (240, 168, 60)
    if bad == 'streak':
        a[570:, 480:620] = 0
        a[565:599, 510:553] = (240, 168, 60)
    if bad == 'blue_one_side':
        a = _image('down')
        a[:, :560] = 0
    expected = True if bad is None else False if bad == 'down' else None
    assert rim._surface(a) is expected
    if bad is None:
        assert monument.pillar_up(a) is False


@pytest.mark.parametrize('bad', [
    None, 'other', 'jp', 'partial', 'no_nav', 'popup', 'combat', 'wild', 'height', 'camera', 'no_prompt',
    'double_prompt', 'weak', 'score', 'moved', 'only_one', 'wrong_plane', 'not_lowered', 'freeze',
    'flash', 'moved_after', 'frozen_after', 'lowered_once', 'already_lowered',
])
def test_only_one_isolated_press_and_no_credit_for_the_effect(monkeypatch, bad):
    ui = Mock()
    board = monument.MonumentSquare(ui, minigame_spec(20385 if bad == 'other' else 20388))
    board.solved = int(bad == 'partial')
    board._active = lambda: True
    ui._has_nav_context.return_value = bad != 'no_nav'
    ui.is_in_main.return_value = True
    ui.is_combo.return_value = ui.is_auto_fighting.return_value = ui.is_mounted.return_value = False
    ui.is_flying.return_value = ui.nav_gate_at.return_value = False
    ui.is_field_combat.return_value = bad == 'combat'
    ui.appear.return_value = bad == 'popup'
    ui.nav_height_here.return_value = 240. if bad == 'height' else 245.22
    monkeypatch.setattr(rim, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(rim, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(rim, '_protected', lambda _: bad == 'wild')
    monkeypatch.setattr(rim, '_close_plate', lambda _: False)
    row = SimpleNamespace(ocr_text='按压', center=(809, 364), score=.7 if bad == 'weak' else .99, button='press')
    rows = [] if bad == 'no_prompt' else [row, row] if bad == 'double_prompt' else [row]
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', lambda _: rows)
    monkeypatch.setattr(monument.OCR_MONUMENT_PROGRESS, 'ocr_single_line', lambda _: '1/2' if bad == 'score' else '0/2')

    def frames(**kw):
        for i, scene in enumerate(['up', 'up', 'flash', 'down', 'down']):
            if bad == 'only_one' and i > 0 or bad == 'lowered_once' and i == 4:
                break
            image = _image('down' if bad == 'already_lowered' else
                           'up' if bad == 'not_lowered' else 'flash' if bad == 'flash' else scene)
            if bad != 'freeze' and (bad != 'frozen_after' or i < 3):
                image[156:260, 341:404] = i * 44
            ui.device.image = image
            moved = bad == 'moved' and i == 1 or bad == 'moved_after' and i >= 3
            ui.minimap.update.return_value = SimpleNamespace(
                position=(895.77, -19.53 if moved else -18.8), plane=100000 if bad == 'wrong_plane' else 101000,
                similarity=.97, inlier=.73, local=True, camera=320. if bad == 'camera' else 349.)
            yield

    ui.loop.side_effect = frames
    assert rim.press_first(board, rim.SWITCH) is (bad is None)
    if bad in (None, 'not_lowered', 'moved_after', 'frozen_after', 'lowered_once'):
        ui.device.click.assert_called_once_with('press')
    else:
        ui.device.click.assert_not_called()
    if bad != 'other':
        assert (rim.SWITCH in board.raised) == (bad is not None)
    ui._mg_claim_all_rewards.assert_not_called()
