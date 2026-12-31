"""ログアウト, 通信がタイムアウトしました。 over a task that knows no such dialog: 60 s of waiting before 12-31."""
import numpy as np
import pytest

from alasio.base.timer import Timer

from module.base.lang import game_lang, set_game_lang
from module.device.device import StuckAndClickMixin
from module.exception import GameNotRunningError


@pytest.fixture
def device(monkeypatch):
    device = StuckAndClickMixin()
    device.image = np.zeros((720, 1280, 3), np.uint8)
    device.notice_timer = Timer(8).start()
    device.stuck_record_clear()
    monkeypatch.setattr('tasks.base.rescue.is_dialog', lambda image: True)
    before = game_lang()
    set_game_lang('jp')
    yield device
    set_game_lang(before)


def _later(device):
    device.notice_timer.limit = 0


@pytest.mark.parametrize('text, ends', [
    ('ログアウト通信がタイムアウトしました。', True), ('確認アイテムを使いますか？', False), ('', False),
])
def test_only_a_lost_connection_ends_the_task(monkeypatch, device, text, ends):
    monkeypatch.setattr('tasks.base.rescue.read_dialog', lambda image: text)
    device.stuck_record_check()
    _later(device)
    if ends:
        with pytest.raises(GameNotRunningError):
            device.stuck_record_check()
    else:
        assert not device.stuck_record_check()


def test_nothing_is_read_without_a_dialog_nor_on_cn(monkeypatch, device):
    monkeypatch.setattr('tasks.base.rescue.read_dialog', lambda image: pytest.fail('read'))
    _later(device)
    set_game_lang('cn')
    device.stuck_record_check()
    set_game_lang('jp')
    monkeypatch.setattr('tasks.base.rescue.is_dialog', lambda image: False)
    device.stuck_record_check()
