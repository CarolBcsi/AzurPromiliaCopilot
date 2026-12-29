"""
The picture of the cloud game runs seconds behind: reconnect where that is possible, wait for the new picture, and start
the game again only if nothing helps
"""
import collections
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

from assets.kibo.catch.asset import STARLINK_EXIT
from module.device import cloud_web
from module.device.cloud_web import LAG_FRESH_WAIT, LAG_GIVE_UP, LAG_RECOVERY, CloudWebDevice
from module.exception import GameNotRunningError
from tasks.base.ui import PICTURE_LATE_SECONDS
from tasks.kibo.catch import AimStopped, KiboCatchUI

LOOK = 0.3
IMAGE = np.zeros((720, 1280, 3), np.uint8)


class Stream(CloudWebDevice):
    """`late(seconds)`: how far the picture is behind then, None if the browser does not tell"""

    def __init__(self, late, answer='reconnected'):
        self.now = 0.
        self.late = late
        self.answer = answer
        self.reconnects = []
        self.taken = 0.
        self._frame_times = collections.deque(maxlen=4)
        self._screenshot_interval = MagicMock()
        self._screen_size_checked = self._screen_black_checked = True

    def screenshot_method(self):
        self.now += LOOK
        image = IMAGE.copy()
        self._frame_times.append((image, 1000. + self.now, self.late(self.now)))
        return image

    def recover_input_stream(self, *, only_idle=False):
        assert only_idle
        answer = self.answer(self.now) if callable(self.answer) else self.answer
        if answer == 'reconnected':
            self.reconnects.append(self.now)
            self.now += 3.
        return answer

    def stuck_record_check(self):
        pass

    def _on_new_screenshot(self):
        pass

    def screenshot_deque_append(self, image):
        pass

    def backend_send_preview(self):
        pass

    def look(self, until):
        """Screenshots until that second. The longest time between two of them"""
        longest = 0.
        while self.now < until:
            start = self.now
            self.screenshot()
            longest = max(longest, self.now - start)
        return longest


@pytest.fixture
def stream(monkeypatch):
    def make(*args, **kwargs):
        device = Stream(*args, **kwargs)
        monkeypatch.setattr(cloud_web, 'time', SimpleNamespace(
            monotonic=lambda: device.now, time=lambda: 1000. + device.now, sleep=lambda s: None))
        return device
    return make


class TestBusy:
    def test_the_look_goes_on(self, stream):
        """A finger is down: no wait and no restart, the pictures are used as they come"""
        device = stream(lambda now: 7., answer='busy')
        assert device.look(until=60.) == pytest.approx(LOOK)
        assert device.image_late == 7. and not device.reconnects

    def test_reconnect_once_the_finger_is_up(self, stream):
        device = stream(lambda now: 7. if not device.reconnects else .1,
                        answer=lambda now: 'busy' if now < 20 else 'reconnected')
        device.look(until=60.)
        assert device.reconnects == [pytest.approx(20., abs=LOOK + .01)] and device.image_late == .1

    def test_given_up_in_the_end(self, stream):
        device = stream(lambda now: 7., answer='busy')
        with pytest.raises(GameNotRunningError, match='busy'):
            device.look(until=600.)
        assert LAG_GIVE_UP <= device.now <= LAG_GIVE_UP + 3 * LOOK

    def test_told_once(self, stream, monkeypatch):
        told = []
        monkeypatch.setattr(cloud_web.logger, 'warning', told.append)
        stream(lambda now: 7., answer='busy').look(until=60.)
        assert len(told) == 1


class TestCooldown:
    def test_the_look_goes_on_until_the_next_reconnect(self, stream):
        # In time after the first one, late again 5 s later
        device = stream(lambda now: 7. if not device.reconnects or len(device.reconnects) == 1
                        and now > device.reconnects[0] + 8 else .1)
        device.look(until=2.)
        assert len(device.reconnects) == 1
        assert device.look(until=80.) == pytest.approx(LOOK)
        assert len(device.reconnects) == 1 and device.image_late == 7.
        device.look(until=120.)
        first, second = device.reconnects
        assert second - first >= LAG_RECOVERY[2] and device.image_late == .1

    def test_the_next_reconnect_comes_before_the_end(self):
        assert LAG_RECOVERY[2] + LAG_FRESH_WAIT < LAG_GIVE_UP


class TestReconnected:
    @pytest.mark.parametrize('seconds', [4., 9.])
    def test_slow_to_catch_up(self, stream, seconds):
        """More than eight looks"""
        device = stream(lambda now: 7. if not device.reconnects or now < device.reconnects[0] + 3 + seconds else .2)
        device.look(until=3.)
        assert device.image_late == .2 and len(device.reconnects) == 1

    @pytest.mark.parametrize('late', [3., None])
    def test_better_but_not_in_time(self, stream, late):
        """No reason for a reconnect, so none for a restart. Nor is a browser that does not tell any more"""
        device = stream(lambda now: 7. if not device.reconnects else late)
        device.look(until=30.)
        assert device.image_late == (late or 0.) and len(device.reconnects) == 1

    def test_no_help(self, stream):
        device = stream(lambda now: 7.)
        with pytest.raises(GameNotRunningError, match='7.0s'):
            device.look(until=600.)
        assert device.now - device.reconnects[0] - 3 == pytest.approx(LAG_FRESH_WAIT, abs=2 * LOOK)

    def test_a_frame_of_the_old_connection_is_not_fresh(self, stream):
        device = stream(lambda now: 7. if not device.reconnects else .1)
        frames, method = [], device.screenshot_method

        def queued():
            image = method()
            if device.reconnects and len(frames) < 3:
                frames.append(image)
                device._frame_times[-1] = image, 1000. + device.reconnects[0], .1
            return image
        device.screenshot_method = queued
        device.look(until=3.)
        assert len(frames) == 3 and device.image is not frames[-1]

    @pytest.mark.parametrize('answer', ['no video', 'disconnected', 'no_wlcg'])
    def test_no_connection(self, stream, answer):
        with pytest.raises(GameNotRunningError, match=answer):
            stream(lambda now: 7., answer=answer).look(until=5.)


class TestSpike:
    @pytest.mark.parametrize('late', [9.9, 6.])
    def test_passes_by_itself(self, stream, late):
        # Shorter than LAG_RECOVERY asks for, and what is under it for any time (2.8 s for 25 s, live 12-26)
        device = stream(lambda now: late if 5. < now < 5. + LAG_RECOVERY[1] or 20 < now < 20.5 else 2.8, answer='error')
        assert device.look(until=60.) == pytest.approx(LOOK) and not device.reconnects

    @pytest.mark.parametrize('seconds', [5., 25.])
    @pytest.mark.parametrize('answer', ['busy', 'cooldown'])
    def test_with_no_reconnect_possible(self, stream, seconds, answer):
        device = stream(lambda now: 9.9 if 5. < now < 5. + seconds else .1, answer=answer)
        if answer == 'cooldown':
            device._lag_retry_at = 90.
        assert device.look(until=60.) == pytest.approx(LOOK)
        assert device.image_late == .1 and not device.reconnects


class TestAim:
    """The card flies where the finger goes up: never by a picture that is seconds old"""

    class Catch(KiboCatchUI):
        def __init__(self, late):
            self.device = SimpleNamespace(screenshot=lambda: None, image_late=late)
            self.looks, self.x = [], []

        def starlink_look(self):
            self.looks.append('look')

        def aim_x(self, hold, look=True, last=False):
            self.x.append(look)

        def aim_check(self):
            self.looks.append('check')

    def test_late(self):
        main, hold = self.Catch(PICTURE_LATE_SECONDS), MagicMock()
        with pytest.raises(AimStopped) as stopped:
            main.aim_screenshot()
        assert not main.looks
        # The red X first, and no restart: the finger is up, the connection can be made anew
        main.aim_stop(hold, stopped.value)
        assert main.x == [True] and not hold.method_calls

    def test_in_time(self):
        main = self.Catch(2.8)
        main.aim_screenshot()
        assert main.looks == ['look', 'check']

    def test_the_game_is_gone(self):
        main, hold = self.Catch(0.), MagicMock()
        main.device.screenshot = MagicMock(side_effect=GameNotRunningError('gone'))
        with pytest.raises(AimStopped) as stopped:
            main.aim_screenshot()
        with pytest.raises(GameNotRunningError, match='gone'):
            main.aim_stop(hold, stopped.value)
        # No picture to look at any more
        assert main.x == [False] and not hold.method_calls


class TestExit:
    """STARLINK_EXIT_INTERVAL: the red X is not tapped twice while star-link mode closes, a tap that was lost is"""

    @pytest.fixture
    def main(self, clock, monkeypatch):
        device = CloudWebDevice.__new__(CloudWebDevice)
        device.click_record = collections.deque(maxlen=30)
        device.touch = MagicMock()
        device.taps = []
        device.touch.send = lambda: device.taps.append(clock.now)
        device._image_time = 0.
        monkeypatch.setattr(cloud_web, 'time', SimpleNamespace(
            monotonic=clock.perf_counter, time=clock.perf_counter, sleep=clock.sleep))
        monkeypatch.setattr(device, 'handle_control_check',
                            lambda button: device.click_record.append(str(button)), raising=False)
        main = KiboCatchUI.__new__(KiboCatchUI)
        main.device, main.interval_timer = device, {}
        monkeypatch.setattr(main, 'is_in_starlink', lambda: True, raising=False)
        return main

    @pytest.mark.parametrize('look', [.3, .7, 1.4])
    @pytest.mark.parametrize('interval', [1.5, 4])
    def test_a_lost_tap_is_repeated(self, main, clock, look, interval):
        while clock.now < 1020:
            clock.tick(look)
            main.handle_starlink_exit(interval=interval)
        apart = np.diff(main.device.taps)
        # Live: 189 of 1,209 taps were repeated after 1.5 to 3 s
        assert len(apart) >= 3 and apart.min() >= 3 and apart.max() <= 4 + 2 * look

    def test_the_other_caller_does_not_put_it_off(self, main, clock):
        """The page graph taps it every 4 s with a timer of its own"""
        due = clock.now
        while clock.now < 1020:
            clock.tick(.3)
            main.handle_starlink_exit(interval=1.5)
            if clock.now >= due:
                main.device.click(STARLINK_EXIT)
                due = clock.now + 4
        apart = np.diff(main.device.taps)
        assert apart.min() >= 3 and apart.max() <= 5
