"""
The levels under the own cards on the duel prep page, by their digits. They are 7 px high and white on a card of any
colour: OCR gave 62 as 6 and 72 as 7, or nothing.

The strip has "Lv." and the digits with four columns to each px of the screen, as a card stands between two px and no
two cards alike. Every level is put together from it at the place of the card and compared, and the colour of the card
under it, a plane, is taken out of both.

自动放生 leaves alone what is in the deck from the lowest level read on (DuelDeck), a level read too high would take
that away: close to another level, or in another font (JP), is not read.
"""
import os
from functools import lru_cache

import cv2
import numpy as np

from module.base.imread import imread

# The mean of the texts of those cards, by least squares
DIGITS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../assets/kiboduel/level/digits.webp')
# Columns per px, of "Lv." and of a digit in the strip. How far it is from each digit to the next
FINE = 4
LV_WIDTH = 42
DIGIT_WIDTH = 20
ADVANCE = 19, 13, 19, 19, 19, 19, 19, 18, 20, 19
LEVELS = range(1, 101)
# The middle of the 8 texts, px, and the area compared: between the two ornaments 13 px beside it
MIDDLES = 385.25, 492.2, 599.15, 705.35, 811.8, 918.75, 1025.2, 1132.4
TOP, BOTTOM = 590, 602
SIDE = 10
# How far off it is looked for, columns
OFF = 1
# The share of the picture the level explains, and how far the next one has to be behind. 84 own cards of 10 sessions,
# in six conditions, read by digits learned on the other sessions: none was read too high (50 as 58 in a blurred one
# is .003 ahead), 69 was read as 59. With all of them learned none of 92 is wrong, one in eight is not read
FITS = .9
AHEAD = .005


def _background():
    """
    Returns:
        np.ndarray: Base of what a card without a text may look like: a plane with a bend across
    """
    y, x = np.mgrid[:BOTTOM - TOP, :2 * SIDE + 1]
    x, y = (x.ravel() - SIDE) / SIDE, y.ravel() / (BOTTOM - TOP)
    return np.linalg.qr(np.stack([np.ones_like(x), x, y, x * x], 1))[0]


def _text(strip, level, left):
    """
    Args:
        strip (np.ndarray):
        level (int):
        left (int): Where "Lv." begins, columns from the left edge of the area

    Returns:
        np.ndarray: The area with that text, 1 for each px
    """
    fine = np.zeros((strip.shape[0], (2 * SIDE + 1) * FINE), np.float32)
    parts = [(0, LV_WIDTH)]
    parts += [(LV_WIDTH + int(digit) * DIGIT_WIDTH, ADVANCE[int(digit)]) for digit in str(level)]
    for start, width in parts:
        room = min(width, fine.shape[1] - left)
        fine[:, max(left, 0):left + room] = strip[:, start + max(-left, 0):start + room]
        left += width
    return fine.reshape(strip.shape[0], -1, FINE).mean(axis=2)


@lru_cache(maxsize=1)
def _texts():
    """
    Returns:
        tuple[np.ndarray, np.ndarray]: The background, and every text on every card: cards x levels x places x px
    """
    strip = imread(DIGITS, cv2.IMREAD_GRAYSCALE).astype(np.float32)
    base = _background()
    texts = []
    for middle in MIDDLES:
        at = (middle - round(middle) + SIDE + .5) * FINE
        for level in LEVELS:
            width = LV_WIDTH + sum(ADVANCE[int(digit)] for digit in str(level))
            left = round(at - width / 2)
            texts += [_text(strip, level, left + off).ravel() for off in range(-OFF, OFF + 1)]
    texts = np.array(texts)
    texts -= texts @ base @ base.T
    texts /= np.linalg.norm(texts, axis=1, keepdims=True)
    return base, texts.reshape(len(MIDDLES), len(LEVELS), 2 * OFF + 1, -1)


def level_fits(image, index):
    """
    Args:
        image (np.ndarray): The prep page
        index (int): The own card, from the left

    Returns:
        np.ndarray: How well each of LEVELS fits what is under it, 1 at best
    """
    base, texts = _texts()
    x = round(MIDDLES[index])
    part = image[TOP:BOTTOM, x - SIDE:x + SIDE + 1].min(axis=2).astype(np.float32).ravel()
    part -= base @ (base.T @ part)
    return (texts[index] @ part).max(axis=1) / max(float(np.linalg.norm(part)), 1.)


def prep_level(image, index):
    """
    Returns:
        int: The level under the own card, 0 if it is not told
    """
    fits = level_fits(image, index)
    second, first = np.argsort(fits)[-2:]
    return LEVELS[first] if fits[first] >= FITS and fits[first] - fits[second] >= AHEAD else 0
