"""
The question at the door of a lesson, 确定退出副本？ or ダンジョンから退出しますか？. It can come a second time in the
loading after the lesson (12-28), and no other dialog there is confirmed unread. A text that does not match may not
hold the loop until the game is restarted, the next lesson would end the same way.
"""
from types import SimpleNamespace

import pytest
from alasio.testing.screenshot import image

from assets.base.popup.asset import POPUP_CANCEL, POPUP_CONFIRM
from module.base.button import ClickButton, get_button
from module.base.words import variants
from module.config.config import Config
from module.exception import GameNotRunningError, GameStuckError
from tasks.training.training import TrainingFight
from tests.sim import SimDevice

CN, JP = '确定退出副本?', 'ダンジョンから退出しますか?'


DOOR = ClickButton((20, 20, 60, 60), name='DOOR')


class Door(SimDevice):
    """A lesson: the door asks, 確認 leaves. `first` is a dialog that is on before the door is tapped"""
    state = 'hud'
    text = CN
    first = ''
    again = 0

    def screenshot(self):
        # As the device does: nothing clicked for 60 s
        if self.clock.now - self.since > 60:
            raise GameStuckError('Wait too long')
        return super().screenshot()

    @property
    def dialog(self):
        return self.first or (self.text if self.state == 'asks' else '')

    def on_click(self, button):
        self.since = self.clock.now
        name = str(button)
        if self.first:
            if name in ('POPUP_CANCEL', 'POPUP_CONFIRM'):
                self.first = ''
        elif name == 'DOOR':
            self.state = 'asks'
        elif name == 'POPUP_CANCEL':
            self.state = 'hud'
        elif name == 'POPUP_CONFIRM':
            self.state = 'left' if not self.again else 'asks'
            self.again = max(self.again - 1, 0)


class Lesson(TrainingFight):
    def appear(self, button, interval=0, similarity=None):
        name = str(get_button(button))
        on = bool(self.device.dialog) if name in ('POPUP_CONFIRM', 'POPUP_CANCEL') else (
            name == 'DOOR' and self.device.state == 'hud' and not self.device.dialog)
        return on and (not interval or self.interval_is_reached(button, interval=interval))

    def appear_then_click(self, button, interval=5, similarity=None):
        if not self.appear(button, interval=interval):
            return False
        self.device.click(get_button(button))
        if interval:
            self.interval_reset(button, interval=interval)
        return True

    def combat_exit_button(self):
        return DOOR

    def is_combat_executing(self):
        return self.device.state == 'hud' and not self.device.dialog

    def is_combat_ready(self):
        return self.device.state == 'left'

    def dialog_text(self):
        return self.device.dialog


@pytest.fixture
def lesson(clock, monkeypatch):
    monkeypatch.setattr('tasks.combat.combat.save_frame', lambda *args, **kwargs: 'frame.png')
    monkeypatch.setattr('tasks.base.rescue.save_frame', lambda *args, **kwargs: 'frame.png')

    def make(**state):
        device = Door(clock)
        device.since = clock.now
        for key, value in state.items():
            setattr(device, key, value)
        return Lesson(Config('template'), device=device)
    make.clock = clock
    return make


def names(main):
    return [str(button) for button in main.device.clicks]


def test_the_words():
    assert variants(TrainingFight.combat_exit_question) == ('确定退出副本？', 'ダンジョンから退出しますか？')


@pytest.mark.parametrize('text', [
    CN, JP, '确定退出副本？',
    # One letter misread, and the old form of a kanji
    '确定退出副木?', 'ダンジヨンから退出しますか?', 'ダンジョンから退出しますが?'])
def test_question(lesson, text):
    main = lesson(text=text)
    main.combat_leave()
    assert names(main) == ['DOOR', 'POPUP_CONFIRM'] and main.device.state == 'left'


@pytest.mark.parametrize('text', ['', '提示', 'ダンジ', 'something else entirely'])
def test_not_readable(lesson, text):
    """Cancelled once, and confirmed when the door brings it again. The game is restarted after 60 s"""
    main = lesson(text=text or ' ')
    start = lesson.clock.now
    main.combat_leave()
    assert names(main) == ['DOOR', 'POPUP_CANCEL', 'DOOR', 'POPUP_CONFIRM']
    assert main.device.state == 'left' and lesson.clock.now - start < 30


class TestLastStep:
    """结束教程 asks the same in the fight"""
    LAST = SimpleNamespace(words='进入指定位置,完成教程')

    @pytest.mark.parametrize('text', [CN, JP])
    def test_question(self, lesson, text):
        main = lesson(first=text)
        main.objective = self.LAST
        for _ in main.loop(timeout=20):
            if not main.handle_combat_popup():
                break
        assert names(main) == ['POPUP_CONFIRM']

    def test_another_dialog(self, lesson):
        main = lesson(first='是否购买该礼包?')
        main.objective = self.LAST
        for _ in main.loop(timeout=20):
            # Nothing else gets the tap while it is on
            on = bool(main.device.dialog)
            assert main.handle_combat_popup() == on
            if not on:
                break
        assert names(main) == ['POPUP_CANCEL']

    @pytest.mark.parametrize('objective', [None, SimpleNamespace(words='击败当前敌人')])
    def test_before_it(self, lesson, objective):
        main = lesson(first=CN)
        main.objective = objective
        assert not main.handle_combat_popup() and names(main) == []


def test_the_same_picture_is_no_second_look(lesson):
    # The cloud game gives the last picture again until there is a new one
    main = lesson(first=CN)
    main.device.frame_time = 5.
    main.device.screenshot()
    assert not main.handle_combat_exit() and names(main) == []
    screenshot = main.device.screenshot

    def newer():
        main.device.frame_time += 0.1
        return screenshot()
    main.device.screenshot = newer
    assert main.handle_combat_exit() and names(main) == ['POPUP_CONFIRM']


def test_reads_differently_each_time(lesson, monkeypatch):
    main = lesson()
    texts = iter(f'{chr(0x4e00 + i) * 6}' for i in range(999))
    monkeypatch.setattr(main, 'dialog_text', lambda: next(texts))
    main.combat_leave()
    assert names(main) == ['DOOR', 'POPUP_CANCEL', 'DOOR', 'POPUP_CANCEL', 'DOOR', 'POPUP_CONFIRM']


def test_two_other_dialogs(lesson):
    # The second one came as the first was cancelled: it is not the door's
    main = lesson(first='是否确认关闭拍照界面?')
    click = main.device.on_click

    def on_click(button):
        first = main.device.first
        click(button)
        if first.startswith('是否确认'):
            main.device.first = '需要更新游戏资源'
    main.device.on_click = on_click
    main.combat_leave()
    assert names(main) == ['POPUP_CANCEL', 'POPUP_CANCEL', 'DOOR', 'POPUP_CONFIRM']


@pytest.mark.parametrize('text', [CN, JP])
def test_another_dialog(lesson, text):
    # Not the question: never confirmed
    main = lesson(text=text, first='是否确认关闭拍照界面?')
    main.combat_leave()
    assert names(main) == ['POPUP_CANCEL', 'DOOR', 'POPUP_CONFIRM']


@pytest.mark.parametrize('text, clicks', [
    (CN, ['POPUP_CONFIRM']), (JP, ['POPUP_CONFIRM']),
    ('something else', ['POPUP_CANCEL', 'DOOR', 'POPUP_CONFIRM'])])
def test_again_after_the_lesson(lesson, text, clicks):
    main = lesson(text=text, state='asks')
    main.combat_result = 'stalled'
    start = lesson.clock.now
    main.combat_defeat_exit()
    assert names(main) == clicks and lesson.clock.now - start < 30


def test_the_connection_is_gone(lesson):
    # It ends the game, a restart is right
    main = lesson(first='网络连接已断开，请重新登录')
    with pytest.raises(GameNotRunningError):
        main.combat_leave()
    assert names(main) == []


@image('combat/leave_confirm.webp')
def test_real_picture(main: TrainingFight):
    assert main.appear(POPUP_CONFIRM) and main.appear(POPUP_CANCEL)
    assert main.is_exit_question()
