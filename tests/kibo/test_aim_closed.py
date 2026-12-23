"""
Knocked out of star-link mode while aiming: under the throw button lies the attack button of the world HUD. The frames
are of 12-23 12:47, when she attacked the kibo that way.
"""
from pathlib import Path

import cv2
import numpy as np
import pytest
from alasio.testing.screenshot import image

import tasks.kibo.catch as catch
from module.config.config import Config
from tasks.kibo.catch import THROW_PRESS, KiboCatchUI
from tasks.kibo.special_catch import SpecialKiboCatch

FRAMES = Path(__file__).parents[2] / 'collection' / 'kibo'
# The layout of the client on a 1280x720 screen: areas that take a touch, see THROW_PRESS
THROW_AREA = (1011, 481, 1105, 575)
ATTACK_AREA = (972, 474, 1082, 582)
COUNTER_AREA = (1101, 443, 1236, 611)


def frame(name):
    return cv2.cvtColor(cv2.imread(str(FRAMES / f'{name}.webp')), cv2.COLOR_BGR2RGB)


@pytest.fixture(scope='module')
def before():
    # In star-link mode, the rate of a kibo shows
    return frame('hit_before')


@pytest.fixture(scope='module')
def after():
    # Hit, back on the world HUD, two seconds after the cards were read
    return frame('hit_after')


class Screen:
    """Shows the frames one after another, the last one for ever, and keeps what the finger does"""

    def __init__(self, frames):
        self.frames = list(frames)
        self.image = self.frames[0]
        self.log = []

    def screenshot(self):
        self.image = self.frames.pop(0) if len(self.frames) > 1 else self.frames[0]
        self.log.append('frame')
        return self.image

    def touch_send(self, builder):
        for command in builder.commands:
            name, *rest = command.split()
            if name in 'dmu':
                self.log.append((name, *map(int, rest[1:3])))
        builder.clear()

    def stuck_record_add(self, button):
        pass

    def stuck_record_clear(self):
        pass

    @property
    def touches(self):
        return [entry for entry in self.log if entry != 'frame']


def player(cls, frames):
    main = cls(Config('template'), device=Screen(frames))
    if cls is SpecialKiboCatch:
        main._special_only = True
        # Its sign is read by OCR, no part of this test
        main.special_target = lambda near=None: None
    return main


@pytest.mark.parametrize('cls', [KiboCatchUI, SpecialKiboCatch])
class TestClosed:
    def test_no_press(self, cls, before, after):
        # The cards were read on the frame before, the one right before the press shows the world HUD
        main = player(cls, [after])
        main.device.image = before
        assert not main.starlink_aim()
        assert main.device.log == ['frame']

    def test_no_press_on_any_other_screen(self, cls):
        main = player(cls, [np.zeros((720, 1280, 3), np.uint8)])
        assert not main.starlink_aim()
        assert not main.device.touches

    def test_finger_up_at_once(self, cls, before, after):
        # Hit after the press: up at the first frame without the mode, no move after it
        main = player(cls, [before, after])
        assert not main.starlink_aim()
        log = main.device.log
        assert log[:2] == ['frame', ('d', *THROW_PRESS)]
        assert log[log.index('frame', 1) + 1:] == [('u',)]

    def test_hit_during_the_sweep(self, cls, before, after):
        plain = before.copy()
        # No rate: nothing is locked
        plain[290:400, 560:900] = 0
        main = player(cls, [plain] * 4 + [after])
        assert not main.starlink_aim()
        assert main.device.touches.count(('u',)) == 1
        assert main.device.log[-2:] == ['frame', ('u',)]

    def test_not_down_for_long(self, cls, before, monkeypatch):
        # Star-link mode stays and nothing is locked: up after the limit, where no kibo is under the crosshair
        monkeypatch.setattr(catch, 'AIM_DOWN_SECONDS', 0)
        plain = before.copy()
        plain[290:400, 560:900] = 0
        main = player(cls, [plain])
        assert not main.starlink_aim()
        assert main.device.touches[-1] == ('u',)
        assert main.device.log.count('frame') <= 4


class TestPress:
    def test_only_the_throw_button_is_there(self):
        def inside(area, margin=0):
            x, y = THROW_PRESS
            return area[0] - margin <= x <= area[2] + margin and area[1] - margin <= y <= area[3] + margin

        assert inside(THROW_AREA, -10)
        assert not inside(ATTACK_AREA, 2)
        assert not inside(COUNTER_AREA, 10)

    @image('kibo/starlink_mounted.webp')
    def test_not_on_a_mount(self, main: KiboCatchUI):
        # The throw button of the mount HUD lies over the attack button as a whole
        main.device.screenshot = lambda: None
        assert main.is_starlink_open()
        assert main.aim_hold() is None
