"""Reproduce the T08 reset after an unfinished board, including delayed frames."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from assets.base.popup.asset import POPUP_CANCEL, POPUP_CONFIRM
from assets.explore.asset import MG_BOWLING_LEAVE, MG_SUBMAP_RESTART, MG_TILE_RESET_BODY, MG_TILE_RESET_CHECK
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import OCR_MG_DIALOG
from tasks.explore.minigames.tiles import TileWalk

_RESET = (MG_TILE_RESET_CHECK, MG_TILE_RESET_BODY, MG_BOWLING_LEAVE, POPUP_CANCEL)
_TEXT = ('放弃挑战', '是否要放弃当前挑战', '取消', '放弃挑战', 'X')


def _board(monkeypatch, frames, texts=_TEXT):
    ui = Mock()
    board = TileWalk(ui, minigame_spec(20082))
    ui.device.image = 8
    ui.is_in_main.side_effect = lambda: isinstance(ui.device.image, int)
    ui.appear.side_effect = lambda button: button in ui.device.image
    ui.appear_then_click.return_value = True
    ui.minimap.update.return_value = SimpleNamespace(
        position=(116.38, 1155.39), local=True, similarity=.98, inlier=.56)
    monkeypatch.setattr(OCR_MG_DIALOG, 'detect_and_ocr', lambda image: [SimpleNamespace(ocr_text=t) for t in texts])
    stream = iter([8, *frames])

    def loop(**kwargs):
        for frame in stream:
            ui.device.image = frame
            yield

    def count():
        board._hud = bool(ui.device.image)
        return (ui.device.image, 18) if board._hud else None

    ui.loop = loop
    board._count = count
    return board


@pytest.mark.parametrize('after,reset', [([0, 0], True), ([1, 1], True), ([8, 8], False), ([1], False)])
def test_t08_abandon_only_the_current_partial_board_and_wait_for_reset(monkeypatch, after, reset):
    board = _board(monkeypatch, [8, _RESET, (), _RESET, _RESET, _RESET, *after])
    assert board._restart_entry() is reset
    board.ui.appear_then_click.assert_called_once_with(MG_SUBMAP_RESTART, similarity=.78)
    board.ui.device.click.assert_called_once_with(MG_BOWLING_LEAVE)


@pytest.mark.parametrize('frames', [
    [_RESET], [_RESET, (), _RESET], [_RESET, _RESET[:-1]], [_RESET, _RESET[1:]],
    [_RESET, _RESET + (POPUP_CONFIRM,)], [9, _RESET, _RESET], [18, _RESET, _RESET],
])
def test_t08_incomplete_or_stale_dialog_never_confirms(monkeypatch, frames):
    board = _board(monkeypatch, frames)
    assert not board._restart_entry()
    board.ui.device.click.assert_not_called()


@pytest.mark.parametrize('texts', [
    (), _TEXT[:3], _TEXT + ('购买',), _TEXT + ('ログアウト',), _TEXT + ('未知',),
    ('重新挑战', '是否重新开始当前挑战', '取消', '放弃挑战'),
    ('退出游戏', '是否确认返回登录界面', '取消', '确认'),
])
def test_t08_unknown_words_veto_even_when_the_templates_match(monkeypatch, texts):
    board = _board(monkeypatch, [_RESET, _RESET], texts)
    assert not board._restart_entry()
    board.ui.device.click.assert_not_called()
