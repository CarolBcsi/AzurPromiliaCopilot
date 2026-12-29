import math

import pytest

from module.config.config import Config
from tasks.story.game_time import PX_PER_HOUR, TIME_DRAG_LOST, GameTime, TimeDrag
from tasks.story.side_story import SideQuest
from tests.sim import SimDevice


class TimeDialog(SimDevice):
    """
    The timeline of 时间调整: the chosen hour moves with a drag, `sign` +1 when the knob follows the finger,
    -1 when the timeline scrolls under a fixed knob; whole hours from the next one on, 24 at most
    """

    def __init__(self, clock, now=6 + 28 / 60, px_per_hour=51.3, sign=1, lost=0):
        self.lost = lost
        self.now, self.px_per_hour, self.sign = now, px_per_hour, sign
        self.first = math.ceil(now)
        self.chosen = self.first
        super().__init__(clock)

    def on_drag(self, p1, p2):
        way = p2[0] - p1[0]
        way = math.copysign(max(abs(way) - self.lost, 0), way)
        hours = round(self.sign * way / self.px_per_hour)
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


class SideTime(SimTime, SideQuest):
    game_time_set = SideQuest.game_time_set


def sim(clock, **kwargs):
    device = TimeDialog(clock, **kwargs)
    return device, SimTime(Config('template'), device=device)


class TestGameTimeSet:
    def test_knob(self, clock):
        device, main = sim(clock)
        assert main.game_time_set(10)
        assert device.chosen == 10
        assert main.closed == 'TIME_CONFIRM'
        # The first one tells that the knob follows the finger here
        assert len(device.drags) <= 3

    def test_scrolling_timeline(self, clock):
        # The timeline moves under a fixed knob, as on JP and on the cloud game
        device, main = sim(clock, sign=-1, lost=25)
        assert main.game_time_set(10)
        assert device.chosen == 10 and len(device.drags) == 1
        assert main.closed == 'TIME_CONFIRM'

    @pytest.mark.parametrize('sign', [1, -1])
    @pytest.mark.parametrize('lost', [0, 10, 25, 43, 60, 90, 130])
    @pytest.mark.parametrize('hour', [8, 9, 10])
    def test_the_begin_of_a_drag_is_lost(self, clock, sign, lost, hour):
        # An hour is 51 px, less than what the game may drop: the drag was turned round for ever
        device, main = sim(clock, sign=sign, lost=lost)
        assert main.game_time_set(hour)
        assert device.chosen == hour and device.slow
        assert main.closed == 'TIME_CONFIRM'

    @pytest.mark.parametrize('sign', [1, -1])
    @pytest.mark.parametrize('lost', [0, 10, 25, 43, 60, 90, 130])
    @pytest.mark.parametrize('hour', [8, 9, 10])
    def test_side_quest(self, clock, sign, lost, hour):
        device = TimeDialog(clock, sign=sign, lost=lost)
        main = SideTime(Config('template'), device=device)
        assert main.game_time_set(hour)
        assert device.chosen == hour and device.slow

    @pytest.mark.parametrize('px_per_hour', [34, 51.3, 77])
    @pytest.mark.parametrize('lost', [10, 43, 90])
    @pytest.mark.parametrize('hour', [7, 8, 14, 18, 23, 1])
    def test_far_hours(self, clock, px_per_hour, lost, hour):
        # The timeline scrolls under a fixed knob, as seen on the cloud game, maybe not at the pace of the finger
        device = TimeDialog(clock, sign=-1, lost=lost, px_per_hour=px_per_hour)
        main = SideTime(Config('template'), device=device)
        assert main.game_time_set(hour)
        assert device.chosen % 24 == hour

    @pytest.mark.parametrize('side', [False, True])
    def test_the_end_of_the_timeline_teaches_nothing(self, clock, side):
        # JP 12-29: 314 px back moved one hour, the next whole hour is the first one there is. 180 px were taken for
        # lost and four more drags put that right
        device = TimeDialog(clock, sign=-1, lost=25)
        main = (SideTime if side else SimTime)(Config('template'), device=device)
        drag = TimeDrag()
        drag.learn(314, -1, end=True)
        assert drag.way == -1 and drag.lost == TIME_DRAG_LOST and drag.gain == PX_PER_HOUR
        # From the evening back to the first hour, and on from there
        device.chosen = 9
        assert main.game_time_set(7) and device.chosen == 7
        assert main.game_time_set(12) and device.chosen == 12
        assert len(device.drags) <= 3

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
