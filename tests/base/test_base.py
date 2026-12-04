import numpy as np
from alasio.testing.screenshot_device import ScreenshotDevice

from module.base.base import ModuleBase
from module.base.button import ClickButton
from module.config.config import Config
from module.device.control import Control, random_rectangle_vector

ROW = ClickButton((1130, 160, 1230, 204), name='ROW_CLAIMABLE')


def module():
    return ModuleBase(Config('template'), device=ScreenshotDevice(np.zeros((720, 1280, 3), dtype=np.uint8)))


class TestClickInterval:
    def test_click_interval(self, clock):
        main = module()
        assert main.click_interval(ROW, interval=2)
        # Not again within 2 s
        assert not main.click_interval(ROW, interval=2)
        clock.tick(1)
        assert not main.click_interval(ROW, interval=2)
        clock.tick(1.1)
        assert main.click_interval(ROW, interval=2)
        assert main.device.clicks == [ROW, ROW]

    def test_shares_the_timer_of_appear(self, clock):
        # interval_reset() after a manual click, interval_clear() to click at once again
        main = module()
        main.interval_reset(ROW, interval=3)
        assert not main.interval_is_reached(ROW, interval=3)
        assert not main.click_interval(ROW, interval=3)
        main.interval_clear(ROW, interval=3)
        assert main.click_interval(ROW, interval=3)
        assert main.device.clicks == [ROW]


class TestControl:
    def control(self, calls):
        control = Control.__new__(Control)
        control.handle_control_check = lambda button: calls.append(('check', str(button)))
        control.click = lambda button, control_check=True: calls.append(('click', str(button), control_check))
        control.adb_shell = lambda cmd, timeout=20: calls.append(cmd) or 'mInputShown=true'
        return control

    def test_multi_click(self, clock):
        calls = []
        start = clock.now
        self.control(calls).multi_click(ROW, 3, interval=0.2)
        # One entry in the click record for the series
        assert calls == [('check', 'ROW_CLAIMABLE')] + [('click', 'ROW_CLAIMABLE', False)] * 3
        assert clock.now - start >= 0.6

    def test_input_text(self):
        calls = []
        control = self.control(calls)
        control.input_text('120')
        assert calls[0] == ('check', 'INPUT_TEXT')
        # From the end of what the box holds, delete it all, type, ENTER
        assert calls[1][:3] == ['input', 'keyevent', '123'] and set(calls[1][3:]) == {'67'}
        assert calls[2:] == [['input', 'text', '120'], ['input', 'keyevent', '66']]
        assert control.is_ime_shown()

    def test_input_number(self):
        # a number field: its box opens with the number selected, the digits replace it; deleting it would leave
        # the field's least, 1, in front of them (live 2026-12-04: 1 + 43 clamped to 100)
        calls = []
        control = self.control(calls)
        control.input_text('43', clear=False)
        assert calls == [('check', 'INPUT_TEXT'), ['input', 'text', '43'], ['input', 'keyevent', '66']]


def test_random_rectangle_vector():
    box = (100, 200, 500, 600)
    for _ in range(50):
        (x1, y1), (x2, y2) = random_rectangle_vector((0, -300), box)
        assert 110 <= x1 <= 490 and x1 == x2
        assert y1 - y2 == 300 and 210 <= y2 and y1 <= 590
    # Longer than the box: cut to it
    (x1, y1), (x2, y2) = random_rectangle_vector((0, 1000), box)
    assert (y1, y2) == (210, 590)
    (x1, y1), (x2, y2) = random_rectangle_vector((-250, 0), box)
    assert x1 - x2 == 250 and y1 == y2
