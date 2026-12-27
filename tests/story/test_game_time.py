import math

import pytest

from module.config.config import Config
from tasks.story.game_time import GameTime
from tests.sim import SimDevice


class TimeDialog(SimDevice):
    """
    The timeline of 时间调整: the chosen hour moves with a drag, `sign` +1 when the knob follows the finger,
    -1 when the timeline scrolls under a fixed knob; whole hours from the next one on, 24 at most
    """

    def __init__(self, clock, now=6 + 28 / 60, px_per_hour=51.3, sign=1):
        self.now, self.px_per_hour, self.sign = now, px_per_hour, sign
        self.first = math.ceil(now)
        self.chosen = self.first
        super().__init__(clock)

    def on_drag(self, p1, p2):
        hours = round(self.sign * (p2[0] - p1[0]) / self.px_per_hour)
        self.chosen = min(max(self.chosen + hours, self.first), self.first + 23)


class SimTime(GameTime):
    closed = None

    def ui_ensure(self, destination, acquire_lang_checked=True, skip_first_screenshot=True):
        return False

    def game_time_read(self, skip_first_screenshot=True):
        device = self.device
        # The bubble follows the knob, or stays in the middle over a scrolling timeline
        x = 640 + (device.chosen - device.first) * device.px_per_hour if device.sign > 0 else 640
        return device.now, device.chosen % 24, x

    def game_time_close(self, button):
        self.closed = button.name


def sim(clock, **kwargs):
    device = TimeDialog(clock, **kwargs)
    return device, SimTime(Config('template'), device=device)


class TestGameTimeSet:
    def test_knob(self, clock):
        device, main = sim(clock)
        assert main.game_time_set(10)
        assert device.chosen == 10
        assert main.closed == 'TIME_CONFIRM'
        assert len(device.drags) == 1, 'one drag of the measured px per hour'

    def test_scrolling_timeline(self, clock):
        # The timeline moves under a fixed knob: the first drag goes the wrong way, its measure turns the next one
        device, main = sim(clock, sign=-1)
        assert main.game_time_set(10)
        assert device.chosen == 10
        assert main.closed == 'TIME_CONFIRM'

    def test_after_midnight(self, clock):
        # 22:10, a step that goes on from 1 o'clock: three hours on, past midnight
        device, main = sim(clock, now=22 + 10 / 60)
        assert main.game_time_set(1)
        assert device.chosen == 25

    def test_already(self, clock):
        device, main = sim(clock, now=10.5)
        assert not main.game_time_set(10)
        assert main.closed == 'TIME_CANCEL'
        assert not device.drags

    @pytest.mark.parametrize('opens', [True, False])
    def test_a_look_moves_nothing(self, clock, monkeypatch, opens):
        # An account without 时间调整: the menu stays, and so does the round
        device, main = sim(clock, now=23.5)
        opened, home = [], []
        main.device.click = opened.append
        main.appear = lambda button, **kwargs: opens and bool(opened)
        main.ui_page_appear = lambda page, interval=0: not opened
        main.ui_goto_main = lambda: home.append(1)
        assert main.game_time_look() == (23.5 if opens else None)
        assert not device.drags and len(opened) == 1 and home == [1]
        assert main.closed == ('TIME_CANCEL' if opens else None)

    def test_unreachable(self, clock):
        # A drag that moves nothing: given up after TIME_DRAGS, cancelled
        device, main = sim(clock, px_per_hour=1e9)
        assert not main.game_time_set(10)
        assert main.closed == 'TIME_CANCEL'
        assert device.chosen == 7
