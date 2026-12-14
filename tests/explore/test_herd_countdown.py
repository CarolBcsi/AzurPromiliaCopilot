"""The PL12054 objective is visible before the pen score or player control."""
import math
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from tasks.explore.minigames import dulu_flank as flank, escort
from tests.explore.test_dulu_arrival import herd as herd

ZERO = (0, 3, 3)
BLANK = (0, 0, 0)
# The 03:13 position itself is too close to the fence. Keep both
# subsequent local fixes on the clear side of the original 1.65 m limit.
CLEAR = (-1.74, -494.84)


def _banner(*, white=True, gradient=True):
    image = np.zeros((720, 1280, 3), np.uint8)
    glyph = np.zeros((720, 1280), np.uint8)
    glyph[332:345, 600:642] = 1
    glyph[342:376, 618:642] = 1
    glyph[372:385, 602:662] = 1
    if white:
        image[cv2.dilate(glyph, np.ones((13, 13), np.uint8)) != 0] = 255
    y, x = np.nonzero(glyph)
    image[y, x] = (104, 141, 236)
    if gradient:
        image[y, x, 1] += (y - 332).astype(np.uint8)
    return image


def test_countdown_needs_the_blue_gradient_white_outline_and_central_position():
    assert flank._start_banner(_banner())
    assert not flank._start_banner(_banner(white=False))
    assert not flank._start_banner(_banner(gradient=False))
    assert not flank._start_banner(np.roll(_banner(), 40, axis=1))
    assert not flank._start_banner(_banner()[:360])
    assert not flank._start_banner(None)


@pytest.fixture
def opening(herd, monkeypatch):
    ui, _, props, _, _ = herd
    ui.minimap.position = flank.FENCE_START
    ui.camera = 27.3
    ui.script = ['one', 'start', 'locked', 'ready', 'ready']
    ui.step = 0
    ui.check = lambda: None
    ui.departure = []
    after = ui.loop.side_effect
    advance = flank._run.side_effect

    def run(*args):
        ui.departure.append(ui.step)
        advance(*args)

    def frames(**kw):
        if flank._run.called:
            yield from after(**kw)
            return
        assert not kw['skip_first']
        for i, stage in enumerate(ui.script, 1):
            ui.step = i
            ui.is_field_locked_on.return_value = stage in ('one', 'locked', 'unknown')
            ui.score = BLANK if stage in ('one', 'blank', 'unknown') else ZERO
            ui.left = ZERO
            ui.minimap.position = flank.FENCE_START if stage == 'one' else CLEAR
            ui.device.image = _banner() if stage in ('one', 'start') else np.zeros((720, 1280, 3), np.uint8)
            ui.device.image[120:240, 280:370] = 45 if i % 2 else 215
            ui.check()
            yield

    ui.loop.side_effect = frames
    flank._run.side_effect = run
    monkeypatch.setattr(escort.OCR_HERD, 'ocr_single_line', Mock(side_effect=lambda _: ui.left))
    monkeypatch.setattr(escort.OCR_HERD_SCORE, 'ocr_single_line', Mock(side_effect=lambda _: ui.score))
    yield ui, props
    ui.device.click.assert_not_called()
    ui.joystick.camera_turn.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.field_attack.assert_not_called()
    ui._mg_sprint_batch.assert_not_called()
    ui._mg_move_to.assert_not_called()


def test_no_input_until_the_banner_and_lock_clear_then_two_new_zero_pairs(opening):
    ui, props = opening
    assert min(math.dist(flank.FENCE_START, p) for p in props) == pytest.approx(1.579, abs=.001)
    assert min(math.dist(CLEAR, p) for p in props) > 1.65
    assert ui.approach()
    assert ui.departure[0] == 5
    assert escort.OCR_HERD.ocr_single_line.call_count == escort.OCR_HERD_SCORE.ocr_single_line.call_count == 5


def test_global_search_during_the_animation_cannot_replace_either_local_read(opening):
    ui, _ = opening
    update = ui.minimap.update.side_effect

    def locate(*args, **kw):
        fix = update(*args, **kw)
        if ui.step <= 2:
            fix.local = False
            fix.position = fix.camera = None
        return fix

    ui.minimap.update.side_effect = locate
    ui.script = ['one', 'locked', 'ready', 'ready']
    assert ui.approach()
    assert ui.departure[0] == 4
    assert escort.OCR_HERD_SCORE.ocr_single_line.call_count == 2


@pytest.mark.parametrize('script', [
    ['one', 'one', 'one'],
    ['one', 'locked', 'locked'],
    ['one', 'blank', 'blank'],
    ['one', 'start', 'ready'],
    ['one', 'ready', 'locked', 'ready'],
    ['one', 'ready', 'blank', 'ready'],
    ['unknown', 'ready', 'ready'],
])
def test_pending_or_unrecognised_views_never_make_a_pair(opening, script):
    ui, _ = opening
    ui.script = script
    assert ui.approach() is False
    flank._run.assert_not_called()


@pytest.mark.parametrize('bad', [
    'outside', 'fence', 'drift', 'camera', 'stale', 'left', 'score', 'total', 'hud', 'popup', 'reward',
    'hp', 'gate', 'combat', 'wild', 'rare', 'close', 'enemy', 'clock', 'new_image', 'lock_again', 'global',
    'same_as_locked',
])
def test_countdown_cannot_bypass_safety_or_reuse_a_fix(opening, monkeypatch, bad):
    ui, _ = opening
    if bad == 'outside':
        ui.minimap.position = flank.BLOCKED
    if bad == 'close':
        monkeypatch.setattr(flank, '_close_plate', lambda _: ui.step == 3)
    if bad == 'enemy':
        monkeypatch.setattr(flank, 'enemy_bars', lambda _: [1] if ui.step == 3 else [])
    if bad == 'hud':
        monkeypatch.setattr(flank.dulu, 'escort_hud', lambda _: ui.step != 3)
    if bad == 'global':
        update = ui.minimap.update.side_effect

        def locate(*args, **kw):
            fix = update(*args, **kw)
            fix.local = ui.step != 5
            return fix

        ui.minimap.update.side_effect = locate
    if bad in ('lock_again', 'new_image'):
        def changed(_):
            if ui.step == 5:
                if bad == 'lock_again':
                    ui.is_field_locked_on.return_value = True
                else:
                    ui.device.image = ui.device.image.copy()
            return ui.score

        escort.OCR_HERD_SCORE.ocr_single_line.side_effect = changed

    def change():
        if ui.step == 3:
            if bad == 'popup':
                ui.appear.side_effect = lambda button: button == POPUP_CONFIRM
            if bad == 'reward':
                ui.appear.side_effect = lambda button: button == GET_REWARD
            if bad == 'hp':
                ui.hp_ratio.return_value = .99
            if bad == 'combat':
                ui.is_field_combat.return_value = True
            if bad == 'gate':
                ui.nav_gate_at.return_value = True
            if bad == 'wild':
                ui.field_kibo_plates.return_value = [1]
            if bad == 'rare':
                ui.field_special_kibo.return_value = 'rare'
            if bad == 'clock':
                ui.budget.reached.return_value = True
        if ui.step == 4:
            if bad == 'same_as_locked':
                ui.device.image[120:240, 280:370] = 45
            if bad == 'fence':
                ui.minimap.position = flank.FENCE_START
            if bad == 'drift':
                ui.minimap.position = flank.BLOCKED
            if bad == 'camera':
                ui.camera = 38.
            if bad == 'left':
                ui.left = BLANK
            if bad == 'score':
                ui.score = (1, 2, 3)
            if bad == 'total':
                ui.left = (0, 5, 5)
        if bad == 'stale' and ui.step == 5:
            ui.device.image[120:240, 280:370] = 215

    ui.check = change
    assert ui.approach() is False
    flank._run.assert_not_called()
