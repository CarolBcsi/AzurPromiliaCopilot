"""
The game drawn for a gamepad (#65, JP 12-30): the keys are drawn here as the client has them, white discs with a
coloured letter, on frames of the touch layout.
"""
import cv2
import numpy as np
import pytest
from alasio.base.image.imfile import image_load
from alasio.ext import env

from dev_tools.background_check import SCENES, scene_of_size
from module.device.device import Device
from module.device.gamepad import (
    GAMEPAD_CORNER, LETTER_B, PAGE_KEYS, PAGE_WAIT, TAP_INTERVAL, WORLD_KEYS, GamepadMixin, is_page_pad, is_world_pad)


def frame(name):
    return image_load(f'{env.PROJECT_ROOT}/collection/{name}.webp')


def draw_key(image, key, letter=None):
    (x, y), color = key
    cv2.circle(image, (x, y), 9, (247, 247, 247), -1, cv2.LINE_AA)
    if letter is None:
        area = image[y - 6:y + 7, x - 6:x + 7]
        area[LETTER_B > 0] = color
    else:
        cv2.putText(image, letter, (x - 4, y + 5), cv2.FONT_HERSHEY_SIMPLEX, .4, color, 1, cv2.LINE_AA)


def world_pad(image):
    image = image.copy()
    for key, letter in zip(WORLD_KEYS, 'YXBA'):
        draw_key(image, key, letter)
    return image


def page_pad(image, place=0):
    image = image.copy()
    draw_key(image, PAGE_KEYS[place])
    return image


def scenes():
    noise = np.random.default_rng(65).integers(0, 255, (720, 1280, 3), dtype=np.uint8)
    return [np.full((720, 1280, 3), v, dtype=np.uint8) for v in (0, 128, 255)] + [
        noise, frame('story/dialogue'), *(scene_of_size(name, 1280, 720) for name in SCENES)]


class TestSign:
    def test_any_background(self):
        for image in scenes():
            assert not is_world_pad(image) and not is_page_pad(image)
            assert is_world_pad(world_pad(image)) and not is_page_pad(world_pad(image))
            for place in range(len(PAGE_KEYS)):
                assert is_page_pad(page_pad(image, place)) and not is_world_pad(page_pad(image, place))

    def test_compressed(self):
        for image in (world_pad(scenes()[3]), world_pad(scenes()[4])):
            data = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, 85])[1]
            assert is_world_pad(cv2.imdecode(data, cv2.IMREAD_COLOR))

    def test_other_key(self):
        # One key missing is no pad, and the X of a purchase at the place of the B is not the way back
        image = frame('story/dialogue').copy()
        for key in WORLD_KEYS[:3]:
            draw_key(image, key, 'X')
        draw_key(image, (PAGE_KEYS[0][0], WORLD_KEYS[1][1]))
        assert not is_world_pad(image) and not is_page_pad(image)

    @pytest.mark.parametrize('name', [
        # A red mark on white at the place of the key
        'home/forge_panel', 'kibo/box_factor_new', 'kibo/box_locks', 'kibo/release_empty_slots',
        'event/sim/jp_sim_quests_60002'])
    def test_touch_pages(self, name):
        assert not is_world_pad(frame(name)) and not is_page_pad(frame(name))


class Base:
    def __init__(self):
        self.clicks = []
        self.touch_contacts = {}

    def click(self, button, control_check=True):
        assert not control_check
        self.clicks.append(button)


class Pad(GamepadMixin, Base):
    pass


class TestTap:
    def look(self, clock, device, image, seconds, step=.3):
        for _ in range(round(seconds / step)):
            clock.tick(step)
            device.handle_gamepad(image)
        return len(device.clicks)

    def test_world(self, clock):
        device = Pad()
        touch, pad = np.zeros((720, 1280, 3), dtype=np.uint8), world_pad(np.zeros((720, 1280, 3), dtype=np.uint8))
        assert self.look(clock, device, touch, 5) == 0
        # One look may be a flicker, then a tap in the corner, and the layout has its time to change
        assert not device.handle_gamepad(pad)
        assert self.look(clock, device, pad, 1.2) == 1 and device.clicks == [GAMEPAD_CORNER]
        assert self.look(clock, device, pad, TAP_INTERVAL + .6) == 2
        assert self.look(clock, device, touch, 5) == 2

    def test_finger_down(self, clock):
        # The stick is held: nothing is tapped beside it
        device = Pad()
        pad = world_pad(np.zeros((720, 1280, 3), dtype=np.uint8))
        device.touch_contacts = {1: (200, 560)}
        assert self.look(clock, device, pad, 6) == 0
        device.touch_contacts = {}
        assert self.look(clock, device, pad, .6) == 1

    def test_page(self, clock):
        # The taps of the task come first, they end it as well
        device = Pad()
        pad = page_pad(np.zeros((720, 1280, 3), dtype=np.uint8))
        assert self.look(clock, device, pad, PAGE_WAIT - .3) == 0
        assert self.look(clock, device, pad, .9) == 1

    def test_every_screenshot(self):
        assert issubclass(Device, GamepadMixin)
