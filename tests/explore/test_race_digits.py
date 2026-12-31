"""T02: the numbers on the screen of a race without OCR (race_digits, race_look)."""
from unittest.mock import MagicMock

import cv2
import numpy as np
import pytest

from module.base.lang import set_game_lang
from tasks.explore.minigames import race_digits, race_look
from tasks.explore.minigames.race_digits import SeedCount
from tests.jp_util import jp  # noqa: F401

WHITE, GREEN = (245, 245, 245), (90, 215, 165)


def picture(seed=0):
    """Something behind the HUD, darker and lighter"""
    noise = np.random.default_rng(seed).integers(40, 170, (24, 42, 3), np.uint8)
    return cv2.resize(noise, (1280, 720), interpolation=cv2.INTER_CUBIC)


def write(image, text, x, y, colour):
    """White or green digits with a dark line round them"""
    image = image.copy()
    for paint, thick in ((20, 20, 20), 3), (colour, 1):
        cv2.putText(image, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, .5, paint, thick, cv2.LINE_AA)
    return image


def under_marker(image, x, y, number, off=0.):
    """The range under a marker, out of the glyphs the game was seen to draw"""
    strip = cv2.imread(race_digits.DIGITS, cv2.IMREAD_GRAYSCALE).astype(np.float32) - 128.
    row = [race_digits.GLYPHS.index(c) for c in f'{number}m']
    left = race_digits.RANGE_MIDDLE - sum(race_digits.WIDTHS[i] for i in row) / 2 + off
    text = np.zeros((48, 120), np.float32)
    for i in row:
        middle, half = 2 * (left + race_digits.WIDTHS[i] / 2), int(race_digits.WIDTHS[i])
        begin = int(round(middle)) - half
        text[8:40, begin:begin + 2 * half] = strip[:, 24 * i + 12 - half:24 * i + 12 + half]
        left += race_digits.WIDTHS[i]
    image = image.astype(np.float32)
    image[y + 7:y + 31, x - 30:x + 30] += cv2.resize(text, (60, 24), interpolation=cv2.INTER_AREA)[..., None]
    return np.clip(image, 0, 255).astype(np.uint8)


@pytest.fixture
def no_ocr(monkeypatch):
    read = MagicMock(return_value='')
    monkeypatch.setattr(race_digits.OCR_SEED_METRES, 'ocr_single_line', read)
    monkeypatch.setattr(race_digits, '_RANGES', {})
    return read


@pytest.mark.parametrize('off', [-.5, 0., .5])
def test_every_range_is_read_without_ocr(no_ocr, off):
    ground = np.full((720, 1280, 3), 110, np.uint8)
    read = {n: race_digits.read_range(under_marker(ground, 640, 300, n, off), 640, 300) for n in range(100)}
    assert read == {n: n for n in range(100)} and not no_ocr.called


def test_no_range_is_no_number(no_ocr):
    assert race_digits.read_range(picture(), 640, 300) is None and no_ocr.call_count == 1
    # On the edge of the picture there is no room for one
    assert race_digits.read_range(picture(), 10, 300) is None and no_ocr.call_count == 1


def test_a_marker_is_found_with_its_range(no_ocr):
    icon = race_look.get_button(race_look.MG_RACE_SEED).templates[0].image
    image = picture(3)
    # A little of her wing over it
    image[400 - 10:400 + 10, 700 - 12:700 + 12] = icon
    image[400 - 10:400 - 6, 700 - 12:700 - 4] = 250
    marker, = race_look.read_markers(under_marker(image, 700, 400, 37))
    assert abs(marker.x - 700) <= 1 and abs(marker.y - 400) <= 1 and marker.metres == 37
    assert race_look.read_markers(picture(3)) == [] and race_look.read_markers(None) == []


def count_shown(number, seed):
    return write(picture(seed), str(number), 115, 267, WHITE)


def test_the_counter_is_known_again_after_two_readings():
    counter = SeedCount()
    assert counter.read(count_shown(3, 1), 0.) is None
    counter.learn(count_shown(3, 1), 0., 3)
    # At once again, and not for good before OCR has read it once more
    assert counter.read(count_shown(3, 2), .3) == 3 and counter.read(count_shown(3, 2), 1.5) is None
    counter.learn(count_shown(3, 2), 1.5, 3)
    assert all(counter.read(count_shown(3, seed), 9.) == 3 for seed in range(3, 9))
    assert all(counter.read(count_shown(n, 9), 9.) is None for n in (0, 1, 2, 4, 5, 6, 7, 8, 9, 13))
    assert counter.read(None, 9.) is None


def test_the_counter_on_jp(jp):  # noqa: F811
    # 光球の収集数 is a letter longer, and in its letters 3 and 8 are alike by .89 (20042 12-31: 8 was read as 3)
    counter = SeedCount()
    assert counter.AREA == (124, 247, 191, 275) and counter.ALIKE == .93
    set_game_lang('cn')
    assert counter.AREA == (108, 247, 175, 275) and counter.ALIKE == race_digits.KnownNumber.ALIKE


def test_a_number_read_two_ways_is_not_known():
    counter = SeedCount()
    counter.learn(count_shown(3, 1), 0., 3)
    counter.learn(count_shown(3, 2), .5, 8)
    assert counter.read(count_shown(3, 3), .6) is None
    # Or two pictures for one number
    counter = SeedCount()
    counter.learn(count_shown(3, 1), 0., 3)
    counter.learn(count_shown(4, 1), 2., 3)
    assert counter.known == {}


def test_every_speed_is_read_and_a_known_one_without_ocr(monkeypatch):
    # Up to 12-25 the first speed of a session was taken for all later ones
    read = MagicMock()
    monkeypatch.setattr(race_look.OCR_SPEED, 'ocr_single_line', read)
    monkeypatch.setattr(race_look, '_SPEED', race_digits.SpeedShown())

    def shown(speed, seed, now):
        read.return_value = speed
        return race_look.read_speed(write(picture(seed), str(speed), 548, 533, GREEN), now)

    assert [shown(805, 1, 0.), shown(926, 2, .5), shown(1409, 3, 1.)] == [8.05, 9.26, 14.09] and read.call_count == 3
    assert [shown(805, 4, 1.5), shown(926, 5, 2.), shown(1409, 6, 2.5)] == [8.05, 9.26, 14.09]
    assert read.call_count == 6
    assert [shown(805, 7, 9.), shown(926, 8, 9.), shown(1409, 9, 9.)] == [8.05, 9.26, 14.09]
    assert read.call_count == 6
    # Standing, or no number at all: read again every time
    assert [shown(0, 1, 9.), shown(0, 2, 9.)] == [0., 0.] and read.call_count == 8
