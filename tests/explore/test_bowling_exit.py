"""PL20009 exit at 07:28. Only a verified round owns the abandon dialog."""
from types import SimpleNamespace
from unittest.mock import Mock, call

import numpy as np
import pytest

from assets.base.popup.asset import POPUP_CANCEL, POPUP_CONFIRM
from assets.explore.asset import (
    MG_BOWLING_LEAVE,
    MG_BOWLING_LEAVE_CHECK,
    MG_BOWLING_ROLL,
    MG_CHALLENGE_CHECK,
    MG_EXIT,
)
from tasks.explore.minigames import bowling, bowling_exit, runner
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import FAILED
from tests.explore.test_minigame_bowling import _camera_frame

PROMPT = ('重新挑战', '是否重新开始当前挑战', '取消', '放弃挑战', 'X')


def _session(monkeypatch, states):
    ui = SimpleNamespace(
        phase='normal', tick=0, now=0., _mg_exit_unresolved=False, _mg_dismount=Mock(), _mg_dismiss_intro=Mock(),
        _mg_settle=Mock(), _mg_claim_all_rewards=Mock(), joystick=Mock(), device=Mock(),
    )
    ui.device.image = _camera_frame()
    ui.is_in_main = lambda: ui.phase == 'main'
    ui._mg_is_challenge_hud = lambda: ui.phase == 'normal'
    ui.opening = ['normal', 'normal']
    ui.aim = ['tree', 'tree']
    ui.match_white = Mock(side_effect=lambda button, threshold, similarity: (
        button == MG_EXIT and threshold == 215 and .97 <= similarity <= .986 and ui.phase != 'missing_exit'))

    def appear(button, similarity=None):
        if ui.phase in ('dialog', 'wrong', 'extra', 'partial', 'generic'):
            if button == POPUP_CONFIRM:
                return ui.phase == 'generic'
            if button == MG_BOWLING_LEAVE_CHECK:
                return ui.phase != 'partial'
            return button in (MG_BOWLING_LEAVE, POPUP_CANCEL)
        if ui.phase in ('main', 'unknown'):
            return False
        if button == MG_BOWLING_ROLL:
            return ui.phase != 'missing_roll'
        if button == MG_CHALLENGE_CHECK:
            return ui.phase != 'missing_heading' and similarity is not None and .8 <= similarity <= .811
        return button == MG_EXIT and ui.phase == 'normal'

    def loop(skip_first, timeout):
        assert not skip_first
        sequence = {(14., 2): ui.opening, (35., 2): ui.aim, (12., 2): states}[timeout]
        for phase in sequence:
            ui.now += .6
            if phase != 'frozen':
                ui.tick += 1
                ui.phase = phase
                ui.device.image = _camera_frame(overhead=phase == 'overhead')
                ui.device.image[240:300, 520:555] = ui.tick * 40 % 256
            yield None

    def text(_):
        labels = {'wrong': (*PROMPT, '返回登录界面'), 'extra': (*PROMPT, '未知')}.get(ui.phase, PROMPT)
        return [SimpleNamespace(ocr_text=t) for t in labels]

    ui.loop = loop
    ui.appear = appear
    monkeypatch.setattr(bowling, '_enter', Mock(return_value=True))
    monkeypatch.setattr(bowling, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(bowling_exit, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(bowling_exit, 'time', SimpleNamespace(monotonic=lambda: ui.now))
    monkeypatch.setattr(bowling, 'read_rolls', lambda *a: {
        'score': (1, 2), 'unreadable': None, 'finished': (0, 0),
    }.get(ui.phase, (0, 3)))
    monkeypatch.setattr(runner.OCR_MG_DIALOG, 'detect_and_ocr', text)
    return ui, minigame_spec(20009)


@pytest.mark.parametrize('phases,clicks', [
    (['tree', 'tree', 'partial', 'dialog', 'dialog', 'main'], [MG_EXIT, MG_BOWLING_LEAVE]),
    (['dialog', 'dialog', 'main'], [MG_BOWLING_LEAVE]),
    (['dialog', 'frozen', 'dialog', 'dialog', 'main'], [MG_BOWLING_LEAVE]),
    (['normal', 'normal', 'dialog', 'dialog', 'main'], [MG_EXIT, MG_BOWLING_LEAVE]),
    (['main'], []),
])
def test_20009_play_bowling_uses_its_own_exit_once_without_claiming(monkeypatch, phases, clicks):
    ui, spec = _session(monkeypatch, phases)
    assert bowling.play_bowling(ui, spec) == FAILED
    assert ui.device.click.call_args_list == [call(b) for b in clicks]
    assert not ui._mg_exit_unresolved
    ui.device.key_back.assert_not_called()
    ui.device.touch.down.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
    assert not bowling._leave_bowling(ui, spec)
    assert ui.device.click.call_count == len(clicks)


@pytest.mark.parametrize('phases', [
    ['tree'], ['tree', 'frozen'], ['tree', 'missing_roll'], ['tree', 'missing_exit'],
    ['tree', 'missing_heading'], ['tree', 'overhead'], ['tree', 'score'], ['unreadable', 'unreadable'],
    ['finished', 'finished'], ['unknown', 'dialog', 'dialog'], ['generic', 'dialog', 'dialog'],
    ['partial', 'dialog', 'dialog'], ['dialog'], ['dialog', 'frozen'], ['dialog', 'wrong'],
    ['dialog', 'extra'], ['dialog', 'generic'], ['dialog', 'partial', 'dialog'],
])
def test_uncertain_or_incomplete_views_never_get_an_exit_click(monkeypatch, phases):
    ui, spec = _session(monkeypatch, phases)
    assert bowling.play_bowling(ui, spec) == FAILED
    assert ui._mg_exit_unresolved
    ui.device.click.assert_not_called()
    ui.device.key_back.assert_not_called()


@pytest.mark.parametrize('bad', ['none', 'expired', 'changed_device', 'cleared', 'other', 'stale', 'jp'])
def test_abandon_dialog_requires_matching_one_use_round(monkeypatch, bad):
    ui, spec = _session(monkeypatch, ['dialog', 'dialog'])
    if bad == 'stale':
        ui.phase = 'dialog'
        assert not bowling_exit.mark_20009_round(ui, spec)
    elif bad != 'none':
        assert bowling_exit.mark_20009_round(ui, spec)
    if bad == 'cleared':
        bowling_exit.clear_20009_round(ui)
    if bad == 'expired':
        ui.now = 151.
    if bad == 'changed_device':
        ui.device = Mock()
    if bad == 'other':
        spec = minigame_spec(20203)
    if bad == 'jp':
        monkeypatch.setattr(bowling_exit, 'game_lang', lambda: 'jp')
    assert not bowling_exit.leave_20009(ui, spec)
    ui.device.click.assert_not_called()
    assert ui.tick == 0


def test_prior_mark_does_not_authorise_a_failed_opening(monkeypatch):
    ui, spec = _session(monkeypatch, ['dialog', 'dialog', 'main'])
    assert bowling_exit.mark_20009_round(ui, spec)
    ui.opening = ['normal', 'dialog', 'dialog']
    assert bowling.play_bowling(ui, spec) == FAILED
    assert ui._mg_exit_unresolved
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('tail,confirm', [
    (['dialog', 'dialog', 'dialog', 'dialog'], True), (['partial', 'dialog'], False),
    (['dialog', 'wrong'], False), (['dialog', 'generic'], False), (['unknown', 'unknown'], False),
])
def test_no_second_attempt_when_the_world_never_returns(monkeypatch, tail, confirm):
    ui, spec = _session(monkeypatch, ['tree', 'tree', *tail])
    assert bowling.play_bowling(ui, spec) == FAILED
    assert ui.device.click.call_args_list == [call(MG_EXIT)] + [call(MG_BOWLING_LEAVE)] * int(confirm)
    assert ui._mg_exit_unresolved
    ui.device.key_back.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


def _opening(ui, bad=None):
    """3/3 with a bright patch above the slash, as at 10:18:26."""
    image = ui.device.image
    gray = image[155:167, 125:185]
    digit = np.array([
        [0, 1, 1, 1, 1, 1, 1, 0],
        [0, 0, 0, 0, 0, 1, 1, 0],
        [0, 0, 0, 0, 1, 1, 0, 0],
        [0, 0, 0, 1, 1, 0, 0, 0],
        [0, 0, 1, 1, 0, 0, 0, 0],
        [0, 0, 1, 1, 1, 1, 0, 0],
        [0, 0, 0, 0, 0, 1, 1, 0],
        [0, 0, 0, 0, 0, 0, 1, 0],
        [0, 0, 0, 0, 0, 0, 1, 0],
        [1, 1, 0, 0, 0, 1, 1, 0],
        [0, 1, 1, 0, 1, 1, 1, 0],
        [0, 0, 1, 1, 1, 1, 0, 0],
    ], np.uint8)
    for x in (9, 35):
        gray[:, x:x+8] = digit[:, :, None] * 235
    for y, x in enumerate((4, 4, 3, 3, 3, 2, 2, 2, 1, 1, 1, 0)):
        gray[y, 23+x] = 241
    gray[0:2, 23:25] = 194
    if bad == 'blank':
        gray[:] = 0
    if bad == 'no_first':
        gray[:, :18] = 0
    if bad == 'no_last':
        gray[:, 34:] = 0
    if bad == 'two':
        gray[7:9, 9] = 248
    if bad == 'occlusion':
        gray[7:10] = 0
    if bad == 'vertical':
        gray[:, 23:28] = 0
        gray[:, 25] = 236
    if bad == 'reverse':
        gray[:, 23:28] = gray[::-1, 23:28].copy()
    if bad == 'seven':
        gray[:3, 23:28] = 255
    if bad == 'solid':
        gray[:] = 223
    return image


def _readers(monkeypatch, ui, bad):
    barrel = (1, 5, 6) if bad == 'knocked' else (0, 10, 10) if bad == 'other' else (0, 6, 6)
    monkeypatch.setattr(bowling.OCR_BARRELS, 'ocr_single_line', Mock(return_value=barrel))

    def rolls(image, direct_ocr=False):
        if direct_ocr:
            assert image.shape == (26, 60, 3) and np.array_equal(image[:, :, 0], image[:, :, 2])
            if bad == 'changed':
                ui.device.image = ui.device.image.copy()
            return {'unclear': '373', 'lower': '2/3', 'different': '3/4'}.get(bad, '313')
        return {'unknown': '3?3', 'late': '273', 'empty': ''}.get(bad, '373')

    monkeypatch.setattr(bowling.OCR_ROLLS, 'ocr_single_line', rolls)


@pytest.mark.parametrize('bad', [
    'other', 'knocked', 'unclear', 'lower', 'different', 'unknown', 'late', 'empty', 'changed',
    'no_first', 'no_last', 'blank', 'two', 'occlusion', 'vertical', 'reverse', 'seven', 'solid',
    'missing_exit', 'missing_roll', 'missing_heading', 'dialog', 'main', 'generic', 'jp', 'expired',
    'new_device', 'unowned', None,
])
def test_20009_recheck_requires_current_round_exact_ink_and_independent_ocr(monkeypatch, bad):
    ui, spec = _session(monkeypatch, [])
    if bad != 'unowned':
        assert bowling_exit.mark_20009_round(ui, spec)
    if bad in ('missing_exit', 'missing_roll', 'missing_heading', 'dialog', 'main', 'generic'):
        ui.phase = bad
    if bad == 'jp':
        monkeypatch.setattr(bowling_exit, 'game_lang', lambda: 'jp')
    if bad == 'expired':
        ui.now = 151.
    if bad == 'new_device':
        ui.device = Mock()
        ui.device.image = _camera_frame()
    image = _opening(ui, bad)
    old = image.copy()
    _readers(monkeypatch, ui, bad)
    assert bowling_exit.checked_opening(ui) == ((0, 3) if bad is None else None)
    assert np.array_equal(image, old)
    ui.device.click.assert_not_called()
    ui.device.touch.down.assert_not_called()


@pytest.mark.parametrize('bad', ['partial', 'wrong', 'extra', 'frozen', 'lost', 'unknown', 'generic', None])
def test_20009_exit_tolerates_313_then_373_only_on_a_fully_verified_hud(monkeypatch, bad):
    ui, spec = _session(monkeypatch, [])
    assert bowling_exit.mark_20009_round(ui, spec)
    _readers(monkeypatch, ui, None)
    monkeypatch.setattr(bowling, 'read_rolls', Mock(side_effect=[(0, 3), None]))

    def frames(**kw):
        for i, phase in enumerate(['normal', 'normal', bad or 'dialog', 'dialog']):
            ui.phase = phase
            ui.device.image = _camera_frame()
            _opening(ui, 'occlusion' if bad == 'lost' and i == 1 else None)
            ui.device.image[270:300, 530:580] = 0 if bad == 'frozen' else i * 55
            yield
        if bad is None:
            ui.phase = 'main'
            yield

    ui.loop = frames
    result = bowling_exit.leave_20009(ui, spec)
    assert result is (bad is None)
    if bad in ('lost', 'frozen'):
        ui.device.click.assert_not_called()
    else:
        assert ui.device.click.call_args_list == [call(MG_EXIT)] + [call(MG_BOWLING_LEAVE)] * int(bad is None)
    ui.device.key_back.assert_not_called()
    ui.device.touch.down.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('board,remaining,expected', [(20009, 3, 1), (20009, 2, 0), (20203, 3, 0)])
def test_20009_373_can_only_resume_the_existing_opening_scan(monkeypatch, board, remaining, expected):
    ui, spec = _session(monkeypatch, [])
    assert bowling_exit.mark_20009_round(ui, spec)
    _readers(monkeypatch, ui, None)
    monkeypatch.setattr(bowling, 'read_rolls', lambda *args: None)
    monkeypatch.setattr(bowling, '_visible_lane', lambda *args: None)

    def frames(**kw):
        for i in range(2):
            ui.device.image = _camera_frame()
            _opening(ui)
            ui.device.image[270:300, 530:580] = 55 * i
            yield

    ui.loop = frames
    assert bowling.aim_roll(ui, 6, remaining, 0, board=board) is None
    assert ui.joystick.camera_turn.call_count == expected
    ui.device.touch.down.assert_not_called()
    ui.device.click.assert_not_called()
