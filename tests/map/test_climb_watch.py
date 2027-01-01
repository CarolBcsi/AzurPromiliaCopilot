"""A climb in the air, watched by its pictures."""
import base64
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import cv2
import numpy as np
import pytest

import tasks.map.control.control as control
from module.device import cloud_web
from tasks.map.control.climb_watch import (
    BUTTON_INSIDE, BUTTON_OUTSIDE, SPEED_COLOUR, ClimbWatch, is_fly_up_lit, is_picture_fresh, is_scene_resting,
    is_speed_shown)
from tests.device.test_cloud_frame import device  # noqa: F401
from tests.map.test_flight_nav import _DummyNav

TILES = np.random.default_rng(7).integers(60, 190, (72, 128), np.uint8).repeat(10, 0).repeat(10, 1)


def _scenery(seed=1, shade=0, lit=True, speed=True):
    """A scene with texture, the mount in the middle another one each time"""
    image = np.roll(TILES, shade, 0).copy()
    image[:, 440:840] = np.random.default_rng(seed).integers(0, 255, (720, 400), np.uint8)
    image = np.dstack([image] * 3)
    button = np.array([12, 33, 48] if lit else [4, 4, 4])
    image[BUTTON_INSIDE] = (image[BUTTON_OUTSIDE] * .62 + button).astype(np.uint8)
    # One digit, or three
    image[515:540, 510:616] = 40
    for x in (548, 560, 570)[:3 if speed else 1]:
        image[520:533, x:x + 3] = SPEED_COLOUR
    return image


@pytest.mark.parametrize('ground', [(0, 0, 0), (150, 190, 235), (70, 130, 60), (210, 120, 70), (255, 255, 255)])
def test_the_button_is_read_on_every_ground(ground):
    """Night, sky, grass, red roofs, snow: what shines through is taken off"""
    for colour, lit in ((12, 33, 48), True), ((4, 4, 4), False), ((8, 18, 29), None):
        image = np.full((720, 1280, 3), ground, np.uint8)
        image[BUTTON_INSIDE] = np.minimum(np.array(ground) * .62 + colour, 255).astype(np.uint8)
        assert is_fly_up_lit(image) is lit


def test_scene_rests_only_while_nothing_but_the_mount_moves():
    assert is_scene_resting(_scenery(1), _scenery(2)) and is_picture_fresh(_scenery(1), _scenery(2))
    assert not is_picture_fresh(_scenery(1), _scenery(1))
    # A few pixels up are a climb
    assert not is_scene_resting(_scenery(1), _scenery(2, shade=4))
    # The mount beats its wings before half of the scene
    after = _scenery(2)
    after[360:, 100:290] = _scenery(3, shade=40)[360:, 100:290]
    assert is_scene_resting(_scenery(1), after)
    # Nothing to tell it by
    sky = np.full((720, 1280, 3), 180, np.uint8)
    assert not is_scene_resting(sky, sky.copy())


def _looks(watch, pictures, late=0., step=.5, now=100.):
    told = []
    for picture in pictures:
        now += step
        told.append(watch.look(picture, now, late))
    return told


def test_a_picture_that_stands_still_is_no_rock():
    """JP 01-01 15:48:36: the same picture for 5.5 s, the game stood still with it. Those seconds are climbed after."""
    frame = _scenery(1)
    watch = ClimbWatch(frame, 100.)
    assert not any(_looks(watch, [frame.copy() for _ in range(11)])) and watch.lost == pytest.approx(5.5)
    # On the cloud only the stream stands still, she climbs on, whether the picture is told late or not
    for late in 0., 1., 9.:
        watch = ClimbWatch(frame, 100., streamed=True)
        assert not any(_looks(watch, [frame.copy() for _ in range(11)], late)) and not watch.lost


def test_a_dark_button_is_pressed_again_and_no_rock():
    watch = ClimbWatch(_scenery(0, lit=False), 100.)
    told = _looks(watch, [_scenery(k, lit=False) for k in range(1, 9)])
    assert told == ['', 'dark'] * 4 and watch.lost == pytest.approx(4.)
    # Pictures from before the press do not press it again
    watch = ClimbWatch(_scenery(0, lit=False), 100.)
    assert not any(_looks(watch, [_scenery(k, lit=False) for k in range(1, 5)], late=2.))


def test_something_above_holds_her():
    watch = ClimbWatch(_scenery(0), 100.)
    # A picture that came twice in between tells nothing for or against it
    pictures = [_scenery(k) for k in (1, 2, 2, 3, 4)]
    assert _looks(watch, pictures) == ['', '', '', '', 'held']
    watch = ClimbWatch(_scenery(0), 100., aside=False)
    assert not any(_looks(watch, pictures))


def test_as_high_as_she_may_fly_is_no_rock():
    """JP 01-01: 100 m above the node she rose no further, a 0 for her speed"""
    pictures = [_scenery(k, speed=False) for k in range(9)]
    assert is_speed_shown(_scenery()) is True and is_speed_shown(pictures[0]) is False
    assert is_speed_shown(np.zeros((720, 1280, 3), np.uint8)) is None
    assert not any(_looks(ClimbWatch(_scenery(99), 100.), pictures))


class _Sky:
    """A game: she rises with the button lit, unless a rock is above her"""

    def __init__(self, monkeypatch, rocks=0, missed=0, stalls=(0, 0), moves=10.):
        self.now, self.rocks, self.missed, self.stalls, self.moves = 100., rocks, missed, stalls, moves
        self.height = self.x = 0.
        self.pressed = self.presses = self.lifted = 0
        self.asides, self.cameras = [], []
        self.nav = nav = _DummyNav()
        nav._flying, nav.nav_fly_has_stamina, nav.map_camera = True, False, None
        nav.device.screenshot = self.screenshot
        nav.minimap = SimpleNamespace(
            plane=None, position=(0., 0.), result=SimpleNamespace(camera=None),
            update=lambda *args, **kwargs: SimpleNamespace(position=(self.x, 0.)))
        nav.joystick = SimpleNamespace(
            camera=77., fly_up_hold=self.press, fly_vertical_release=self.lift, hold=self.hold)
        for clock in 'time', 'perf_counter':
            monkeypatch.setattr(control.time, clock, lambda: self.now)
        self.screenshot()

    def press(self, on):
        self.presses += 1
        self.pressed = self.presses > self.missed

    def lift(self):
        self.pressed = False
        self.lifted = self.now

    def hold(self, side, seconds, run=False):
        # JP 01-01 17:04:17: put down as the other finger came up, the stick was missed
        assert self.now - self.lifted >= .3
        self.now += seconds
        self.asides.append(side)
        self.cameras.append(self.nav.joystick.camera)
        self.x += self.moves
        self.nav.minimap.position = (self.x - self.moves, 0.)

    def screenshot(self):
        self.now += .25
        if self.stalls[0] <= self.now - 100. < self.stalls[1]:
            self.nav.device.image = self.nav.device.image.copy()
            return
        if self.pressed and len(self.asides) >= self.rocks:
            self.height += 1.
        self.nav.device.image = _scenery(round(self.now * 4), int(self.height) * 3, lit=self.pressed)


class _CloudSky(_Sky):
    """The same over a stream that brings nothing new for some seconds while she climbs on"""

    def __init__(self, monkeypatch, cloud, stalls):
        self.frame, self.pngs = None, 0
        cloud._cdp.evaluate_blob.side_effect = self.raw
        cloud._eval = self.png
        cloud._screenshot_interval, cloud._lag_since, cloud.is_cloud_web = MagicMock(), None, True
        cloud._screen_size_checked = cloud._screen_black_checked = True
        for name in 'stuck_record_check', '_on_new_screenshot', 'backend_send_preview':
            monkeypatch.setattr(cloud, name, lambda: None, raising=False)
        monkeypatch.setattr(cloud, 'screenshot_deque_append', lambda image: None, raising=False)
        self.taken = cloud.screenshot
        super().__init__(monkeypatch, stalls=stalls)
        self.nav.device = cloud
        monkeypatch.setattr(cloud, 'screenshot', self.screenshot, raising=False)

    def screenshot(self):
        self.now += .25
        self.height += self.pressed
        if self.frame is None or not self.stalls[0] <= self.now - 100. < self.stalls[1]:
            self.frame = self.now, _scenery(round(self.now * 4), int(self.height) * 3, lit=self.pressed)
        self.taken()

    def raw(self, *args, **kwargs):
        at, image = self.frame
        if self.now - at > cloud_web.RAW_FRAME_AGE:
            return 'no new frame'
        meta = {'format': 'I420', 'w': 1280, 'h': 720, 'bytes': 1280 * 1080, 'primaries': 'bt709', 'full': False,
                'matrix': 'smpte170m', 'layout': [[0, 1280], [1280 * 720, 640], [1280 * 900, 640]],
                'at': at * 1000, 'age': (self.now - at) * 1000}
        return json.dumps(meta).encode() + b'\n' + cv2.cvtColor(image, cv2.COLOR_RGB2YUV_I420).tobytes()

    def png(self, *args, **kwargs):
        self.pngs += 1
        image = cv2.imencode('.png', self.frame[1][..., ::-1], [cv2.IMWRITE_PNG_COMPRESSION, 0])[1]
        return {'w': 1280, 'h': 720, 'b64': base64.b64encode(image.tobytes()).decode()}


@pytest.mark.parametrize('seconds', [0., 3., 9.])
def test_a_stream_that_stands_still_makes_no_climb_longer(monkeypatch, device, seconds):  # noqa: F811
    """After a second without a new frame the cloud gives a PNG of the page: the old picture, with the time of now"""
    sky = _CloudSky(monkeypatch, device, stalls=(4., 4. + seconds))
    sky.nav._fly_climb_free(17.8)
    assert not sky.asides and 68 <= sky.height <= 74
    # Each of them told as new: nothing but the picture itself says that it is not
    assert sky.pngs == max(seconds - 1., 0.) * 4 and not device.image_late


@pytest.mark.parametrize('game, asides', [
    ({}, []), ({'stalls': (2., 7.5)}, []), ({'missed': 3}, []), ({'rocks': 1}, [180.]), ({'rocks': 2}, [180., 180.])])
def test_a_long_climb_is_climbed_whatever_comes_between(monkeypatch, game, asides):
    """17.8 s at four pictures a second"""
    sky = _Sky(monkeypatch, **game)
    sky.nav._fly_climb_free(17.8)
    assert sky.asides == asides and 62 <= sky.height <= 80
    # The sides are of the view: nothing knew the camera here, and the stick had one of before
    assert set(sky.cameras) <= {0.}


def test_a_rock_on_all_sides_ends_the_steps_not_the_climb(monkeypatch):
    sky = _Sky(monkeypatch, rocks=9)
    sky.nav._fly_climb_free(17.8)
    assert sky.asides == [180., 180., 90.] and 26. <= sky.now - 100. <= 36.
    # A side that does not move her is followed by the next at once
    sky = _Sky(monkeypatch, rocks=9, moves=0.)
    sky.nav._fly_climb_free(17.8)
    assert sky.asides == [180., 180., 90.] and sky.now - 100. <= 30.
