"""PL20009 exit at 07:28. Only a verified round owns the abandon dialog."""
from types import SimpleNamespace
from unittest.mock import Mock, call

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
