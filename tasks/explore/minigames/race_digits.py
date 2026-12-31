"""
T02: the numbers on the screen of a race by the strokes of their digits, the range under a seed's marker and the seed
counter. OCR took .1 to .2 s for each of them, more than half of a look near a seed, and one range in ten
could not be read.

What stands out of its surroundings is compared: gray minus the mean of 5x5 px. That takes away what is behind a number,
white digits with a dark line round them stay.
"""
from __future__ import annotations

import os
import re
from functools import cache

import cv2
import numpy as np
from alasio.base.image.imfile import crop

from module.base.imread import imread
from module.base.lang import game_lang
from tasks.explore.minigames.goal_line import goal_shift
from tasks.explore.minigames.race_ascent import OCR_SEED_METRES

DIGITS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../../assets/explore/race/digits/range.webp')
# The glyphs side by side in it, each the mean of its strokes on 721 markers of 24 rounds (12-24 and 12-25), at twice
# the size, and how wide each of them is on the screen, px
GLYPHS = '0123456789m'
WIDTHS = 9.51, 6.89, 8.63, 8.91, 9.35, 9.09, 9.25, 8.26, 9.37, 9.66, 9.91
SCALE = 2
GLYPH_WIDTH, GLYPH_HEIGHT = 24, 32
# Where the text is round the centre of a marker, px: its middle is half a px left of it
RANGE_ROWS = 7, 31
RANGE_SIDE = 30
RANGE_MIDDLE = 29.5
# The rows a glyph can begin at in it, twice the size
RANGE_TOPS = 7, 10
# How far off its place a number, and a digit in it, is looked for, px at twice the size
RANGE_OFF = 2
# Learned on one half of the rounds and read on the other half all 721 were right, at .72 to 1.3, the next number .01 or
# more behind. Without a number there it is under .3, with another text over it .65
RANGE_FITS = .7


def strokes(image):
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY).astype(np.float32)
    return np.clip(gray - cv2.blur(gray, (5, 5)), -40., 80.)


@cache
def _glyphs():
    """
    Returns:
        tuple: The glyphs, and for every number and every place of it which glyph is where: arrays of numbers x places x
            digits, with how much each digit counts
    """
    strip = imread(DIGITS, cv2.IMREAD_GRAYSCALE).astype(np.float32)
    glyphs = [strip[:, i * GLYPH_WIDTH:(i + 1) * GLYPH_WIDTH] for i in range(len(GLYPHS))]
    which, where = [], []
    for number in range(100):
        digits = [int(c) for c in str(number)]
        row = [*digits, len(GLYPHS) - 1]
        left = RANGE_MIDDLE - sum(WIDTHS[i] for i in row) / 2
        places = []
        for i in row:
            places.append(SCALE * (left + WIDTHS[i] / 2) - GLYPH_WIDTH / 2)
            left += WIDTHS[i]
        # A number of one digit has that twice
        row, places = [row[0], *row[-2:]], [places[0], *places[-2:]]
        which.append(row)
        where.append([[int(round(x + off)) for x in places] for off in range(-RANGE_OFF, RANGE_OFF + 1)])
    return glyphs, np.array(which)[:, None], np.array(where)


def range_of(part, tops=RANGE_TOPS):
    """
    Args:
        part (np.ndarray): Strokes of the text under a marker, twice the size
        tops: The rows a glyph can begin at in it

    Returns:
        tuple[int, float]: The number that fits best, and how well
    """
    glyphs, which, where = _glyphs()
    part = part[tops[0]:tops[1] - 1 + GLYPH_HEIGHT]
    fits = np.stack([cv2.matchTemplate(part, glyph, cv2.TM_CCOEFF_NORMED).max(axis=0) for glyph in glyphs])
    fits = cv2.dilate(fits, np.ones((1, 3), np.uint8))
    first, second, metre = np.moveaxis(fits[which, where], 2, 0)
    # The digit that fits worse counts most
    fit = (.75 * np.minimum(first, second) + .25 * np.maximum(first, second) + .3 * metre).max(axis=1)
    number = int(fit.argmax())
    return number, float(fit[number])


def drawn_range(image, x, y, tops=RANGE_TOPS):
    """
    Args:
        image: Screenshot
        x, y: Centre of a marker
        tops: See range_of

    Returns:
        tuple[int, float]: The range printed under it as far as its strokes tell, and how well it fits. None at the edge
            of the picture
    """
    top, bottom = y + RANGE_ROWS[0], y + RANGE_ROWS[1]
    left, right = x - RANGE_SIDE, x + RANGE_SIDE
    if top < 2 or left < 2 or bottom > image.shape[0] - 2 or right > image.shape[1] - 2:
        return None
    part = strokes(image[top - 2:bottom + 2, left - 2:right + 2])[2:-2, 2:-2]
    return range_of(cv2.resize(part, None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_CUBIC), tops)


def read_range(image, x, y):
    """
    Args:
        image: Screenshot
        x, y: Centre of a marker

    Returns:
        int | None: The range printed under it, metres
    """
    drawn = drawn_range(image, x, y)
    if drawn is None:
        return None
    number, fit = drawn
    return number if fit >= RANGE_FITS else _ocr_range(image[y + 11:y + 28, x - 20:x + 20])


_RANGES = {}


def _ocr_range(label):
    """By OCR, only for text pixels not seen recently: another font, or three digits"""
    key = (cv2.cvtColor(label, cv2.COLOR_RGB2GRAY) > 200).tobytes()
    if key in _RANGES:
        return _RANGES[key]
    canvas = np.zeros((100, 240, 3), dtype=np.uint8)
    canvas[8:93, 20:220] = cv2.resize(label, (200, 85), interpolation=cv2.INTER_CUBIC)
    text = OCR_SEED_METRES.ocr_single_line(canvas).replace(' ', '')
    match = re.fullmatch(r'(\d{1,3})m', text)
    metres = int(match[1]) if match else None
    if len(_RANGES) >= 64:
        _RANGES.clear()
    _RANGES[key] = metres
    return metres


class KnownNumber:
    """
    A number at a fixed place, without OCR as long as it is one that was read before: the strokes of a digit are always
    the same there, whatever is behind it.
    """
    AREA = None
    # The rows of the digits in it, and from where to where each of them is, px
    ROWS = None
    CELLS = ()
    # Strokes stand out by so much
    LIGHT = 25.
    # The digit that is least like the known one has to be so much like it
    ALIKE = .8
    # A number counts once OCR has read it twice, at least so many seconds apart
    AGAIN = 1.

    def __init__(self):
        # Number: (strokes, when it was read first, if it was read again)
        self.known = {}

    def cells(self, number):
        return self.CELLS

    def _strokes(self, image):
        if getattr(image, 'shape', None) != (720, 1280, 3):
            return None
        return strokes(crop(image, self.AREA, copy=False))[slice(*self.ROWS)]

    def _alike(self, number, one, other):
        worst, digits = 1., 0
        for begin, end in self.cells(number):
            a, b = one[:, begin:end], other[:, begin:end]
            part = cv2.dilate(((a > self.LIGHT) | (b > self.LIGHT)).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
            if part.sum() < 20:
                continue
            a, b = a[part] - a[part].mean(), b[part] - b[part].mean()
            worst = min(worst, float((a * b).sum()) / max(float(np.linalg.norm(a) * np.linalg.norm(b)), 1e-3))
            digits += 1
        return worst if digits else 0.

    def read(self, image, now):
        """
        Returns:
            int | None: The number, None if it has to be read by OCR
        """
        seen = self._strokes(image)
        if seen is None:
            return None
        numbers = [n for n, (known, _, _) in self.known.items() if self._alike(n, known, seen) >= self.ALIKE]
        if len(numbers) != 1:
            return None
        _, first, again = self.known[numbers[0]]
        return numbers[0] if again or now - first < self.AGAIN else None

    def learn(self, image, now, number):
        """What OCR has read"""
        seen = self._strokes(image)
        if seen is None:
            return
        known = self.known.get(number)
        if known is None:
            self.known[number] = seen, now, False
        elif self._alike(number, known[0], seen) < self.ALIKE:
            # One of the two was wrong
            del self.known[number]
        elif now - known[1] >= self.AGAIN:
            self.known[number] = seen, known[1], True


class SeedCount(KnownNumber):
    """
    How many seeds are taken. Of 150 pictures of 12-24 and 12-25 two with the same number are alike by .85 and more in
    95 of 100 pairs, two with different ones by .74 at most.
    """
    ROWS = 4, 23
    CELLS = (7, 19), (15, 29)

    @property
    def ALIKE(self):
        # In the letters of JP 3 and 8 are alike by up to .89, 5 and 6 by .83: 8 was read as the known 3 (20042, 12-31)
        return .93 if game_lang() == 'jp' else KnownNumber.ALIKE

    @property
    def AREA(self):
        # Without the shift on JP the first cell has the end of the words in it and the second one half of the digit: 6
        # of 13 was taken for 5, and she flew back to a seed she had until the time was over (20042, 12-31)
        shift = goal_shift('qq_speed_circle_num')
        return 108 + shift, 247, 175 + shift, 275


class SpeedShown(KnownNumber):
    """
    The speed on the HUD, cm/s, in green. She flies at 805, 845, 885 or 926, half as much more after a ring, and at
    anything while she starts or stops. Different ones are alike by .76 at most.
    """
    AREA = 538, 514, 600, 540
    ROWS = 4, 22
    CELLS = (10, 21), (20, 31), (30, 41), (39, 51)
    LIGHT = 15.

    def cells(self, number):
        # Behind the last digit is only what is behind the HUD
        return self.CELLS[:len(str(number))]
