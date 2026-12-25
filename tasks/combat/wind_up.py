"""
The wind-up of an enemy's attack: two thin circles round it shrink onto it in ~0.4 s, then a cross flashes over it, a
thin upright and a thin level line through the whole view, and it strikes ~0.3 s later. Red is an attack to dodge
(完美闪避), gold one to parry (精准防御). Seen in 入门训练, 日渡尘影, 危机讨伐 and at bosses and wild kibo of the field.

Read by its shape, not by the amount of its colour: a thin line stands out from both of its sides. The glow inside a
cross, orange fur, fire and pale gold on light grass do not. The check by colour before it knew the orange ring of one
lesson: in the films of 日渡尘影 (12-18) it took fur and fire for 48 wind-ups and saw none of the two real ones.

Gold is for the lessons so far: big yellow words (Good!) and beige pages of the menus fit as well, leave them out before
a fight parries by it.
"""
import functools
import time
from typing import NamedTuple

import cv2
import numpy as np

from alasio.logger import logger

# The view between the clock, the page buttons on the left, her HP bar and the edge on the right. The buttons of a fight
# are in it: a ring of an enemy on the right lies half behind them
WIND_UP_AREA = (60, 64, 1190, 640)
# A line stands out from what is this far beside it by so much
LINE_SIDE = 9
LINE_CONTRAST = 25
# Pixels of the colour of a wind-up / of thin lines in it below which there is none, most looks end here (rings and
# crosses have 1151 thin ones and more)
COLOUR_PIXELS = 300
LINE_PIXELS = 600
# Both lines of a cross and the longer one are at least this long. The view can lean: a line falls up to 8 % of its
# length. Crosses 146 and 191 to 572 and 1092, the shorter line of anything else that is no ring up to 104
CROSS_LINE = 125
CROSS_LONG = 180
LEANS = np.arange(-8, 9) / 100
# How much of a circle there is: the share of its directions that have a line, less the share just inside and outside
# of it, times the share of all thin lines that are on it and on the second circle of a wind-up. Half a ring is behind
# the ground at times, and then there is little else. Rings 0.227 to 0.84, faint and large ones below it; fur, fire,
# skills and marks up to 0.216
RING_SCORE = 0.222
# A circle from this score on goes to the log: the films had none between 0.216 and 0.227, live fights tell more
RING_SCORE_LOG = 0.19
# The line for a lesson that waits for the wind-up and does nothing else, a move too many costs nothing there. In its
# films real rings went down to 0.157, half behind the ground or on yellow grass, anything else up to 0.141 (live 12-25)
RING_SCORE_LESSON = 0.15
# Radii looked for, in steps of 8 px, and the size the search is done at (rows, columns of the view / 8, and a circle)
RING_RADII = (11, 12, 13, 14, 15, 16, 18, 20, 22, 24, 27, 30, 33, 36, 40, 44)
RING_SEARCH = (128, 192)
# The smallest ring: the signs of a boss's skills (陨冰领域) and the catch rate are smaller circles
RING_LEAST = 84
# Up to this radius it is time to dodge, a larger one shrinks to it at about this speed (296 to 104 px in 0.24 s)
RING_SMALL = 176
RING_SPEED = 800
# A ring shrinks (324 to 160 px in 0.17 s). A circle with the same radius (+- RING_SAME px) for this many seconds is a
# sign or the edge of a place, until it was away for as long. The fastest enemy seen strikes again after 2.06 s: two of
# its attacks caught at the same radius are two
RING_STAYS = 2.
RING_SAME = 8
# Circles with a place of their own on the screen (x, y, up to this radius): the golden ring of 星结合击 round its words
# KINS ATTACK, and the emblem over the name of a boss's skill while it zooms in (陨冰领域, score 0.239, live 12-25). The
# nearest real ring of the films is 34 px from the emblem
PLACED_RINGS = ((880, 384, 352), (640, 172, 120))
# One wind-up, one dodge or parry: it shows for ~0.6 s from the large ring to the end of its cross. An enemy of 触发连续
# 完美招架 strikes twice in a row, 2.06 s apart (live 12-18)
WIND_UP_REST = 1.
_ANGLES = np.linspace(0, 2 * np.pi, 90, endpoint=False)


class WindUp(NamedTuple):
    """
    stage: 'cross' (the attack comes in ~0.3 s), 'ring' (its ring is small, the cross ~0.2 s away), 'far' (a large
        ring), '' for none
    radius: Of the ring in pixels, 0 without one
    score: Of the ring, see RING_SCORE, 0 without one
    """
    stage: str = ''
    radius: int = 0
    score: float = 0.

    @property
    def lead_ms(self):
        """
        Returns:
            int: Milliseconds until the ring is small, 0 for now
        """
        return max(0, round((self.radius - RING_SMALL) / RING_SPEED * 1000)) if self.stage == 'far' else 0

    def wait_ms(self, taken=None, after=0):
        """
        Args:
            taken (float): time.time() of the frame, None if the device does not know it
            after (int): Milliseconds from the small ring (or the cross) to the moment of the move

        Returns:
            int: Milliseconds from now to that moment, 0 if it is over. A frame is 0.2 s old on a busy computer by the
                time its ring is found, the attack lands 0.25 s after a small ring: waiting on top of it was a hit taken
                (live 12-25)
        """
        old = max(0., time.time() - taken) * 1000 if taken else 0.
        return max(0, round(self.lead_ms + after - old))


NO_WIND_UP = WindUp()


class Ring(NamedTuple):
    """
    The ring seen last

    radius: In pixels
    since: Time of the first look with a ring of this radius
    last: Time of the last one
    """
    radius: int = 0
    since: float = 0.
    last: float = 0.

    @property
    def stays(self):
        """
        Returns:
            bool: If it does not shrink, no wind-up then
        """
        return self.last - self.since >= RING_STAYS


def shrinking(found, ring, now):
    """
    Args:
        found (WindUp): On this look
        ring (Ring): Seen last
        now (float):

    Returns:
        tuple[WindUp, Ring]: The wind-up, none for a circle that stays on the screen, and the ring for the next look
    """
    if not found.radius:
        return found, ring
    same = abs(found.radius - ring.radius) <= RING_SAME and now - ring.last < RING_STAYS
    after = Ring(found.radius, ring.since if same else now, now)
    if not after.stays:
        return found, after
    if not (same and ring.stays):
        logger.info(f'A circle {found.radius} ({found.score:.3f}) stays, no wind-up')
    return NO_WIND_UP, after


def _thin(value):
    """
    Returns:
        tuple[np.ndarray, np.ndarray]: Masks of what is brighter than both of its sides: left and right (upright
            lines), above and below (level ones)
    """
    side = LINE_SIDE
    around = cv2.blur(value, (5, 5))
    upright, level = np.zeros_like(value), np.zeros_like(value)
    upright[:, side:-side] = cv2.subtract(
        value[:, side:-side], cv2.max(around[:, :-2 * side], around[:, 2 * side:]))
    level[side:-side] = cv2.subtract(value[side:-side], cv2.max(around[:-2 * side], around[2 * side:]))
    return cv2.inRange(upright, LINE_CONTRAST + 1, 255), cv2.inRange(level, LINE_CONTRAST + 1, 255)


def wind_up_lines(image, color):
    """
    Returns:
        tuple[np.ndarray, np.ndarray] | None: Masks of the upright and the level thin lines in the colour of a wind-up
    """
    x1, y1, x2, y2 = WIND_UP_AREA
    r, g, b = cv2.split(image[y1:y2, x1:x2])
    if color == 'gold':
        # Its line is nearly white in the yellow glow of the cross, the blue tells them apart
        value = cv2.addWeighted(g, 0.5, b, 0.5, 0)
        mask = cv2.bitwise_and(cv2.inRange(r, 200, 255), cv2.inRange(g, 160, 255))
        mask = cv2.bitwise_and(mask, cv2.inRange(cv2.subtract(r, b), 10, 255))
    else:
        value = cv2.subtract(r, g)
        mask = cv2.bitwise_and(cv2.inRange(r, 190, 255), cv2.inRange(value, 70, 255))
    if cv2.countNonZero(mask) < COLOUR_PIXELS:
        return None
    upright, level = _thin(value)
    return cv2.bitwise_and(upright, mask), cv2.bitwise_and(level, mask)


@functools.lru_cache(None)
def _ring_spectrum(radius):
    """
    Returns:
        np.ndarray: Spectrum of a circle of that radius, its parts add up to 1
    """
    size = 2 * radius + 3
    y, x = np.mgrid[:size, :size] - (radius + 1)
    circle = np.zeros(RING_SEARCH, np.float32)
    circle[:size, :size] = np.abs(np.hypot(x, y) - radius) <= 0.75
    circle = np.roll(circle, (-(radius + 1), -(radius + 1)), (0, 1))
    return cv2.dft(circle / (2 * np.pi * radius))


@functools.lru_cache(None)
def _ring_offsets(radius, width):
    """
    Returns:
        np.ndarray: Steps from a centre to its circle in a flat picture of that width, one a direction
    """
    return np.rint(radius * np.sin(_ANGLES)).astype(int) * width + np.rint(radius * np.cos(_ANGLES)).astype(int)


def wind_up_ring(lines):
    """
    Args:
        lines (np.ndarray): Mask of the thin lines

    Returns:
        tuple[float, int]: How much of a circle there is, see RING_SCORE, and its radius in pixels
    """
    height, width = (size // 8 * 8 for size in lines.shape)
    # One pixel of a line is enough for its cell, 255 / 64 of the mean is not 0
    fine, coarse = (cv2.resize(lines[:height, :width], (width // by, height // by), interpolation=cv2.INTER_AREA)
                    for by in (4, 8))
    search = np.zeros(RING_SEARCH, np.float32)
    search[:height // 8, :width // 8] = coarse > 0
    spectrum = cv2.dft(search)
    found = []
    for radius in RING_RADII:
        votes = cv2.idft(cv2.mulSpectrums(spectrum, _ring_spectrum(radius), 0), flags=cv2.DFT_SCALE)
        _, most, _, (x, y) = cv2.minMaxLoc(votes[:height // 8, :width // 8])
        found.append((most, radius * 2, x * 2, y * 2))
    # The lines / 4 with an empty edge as wide as the largest circle: no direction leaves the picture
    edge = 2 * RING_RADII[-1] + 16
    fine = cv2.copyMakeBorder(fine, edge, edge, edge, edge, cv2.BORDER_CONSTANT) > 0
    wide = fine.shape[1]
    fine = fine.ravel()

    def share_at(centres, size):
        return np.count_nonzero(fine[centres[:, None] + _ring_offsets(size, wide)], axis=1) / len(_ANGLES)

    best = (0., 0)
    move = np.arange(-2, 3)
    around = (move[:, None] * wide + move).ravel()
    columns, rows = cv2.findNonZero(lines).reshape(-1, 2).T
    for _, about, x, y in sorted(found, reverse=True)[:4]:
        centres = (y + edge) * wide + x + edge + around
        shares = [(share.max(), size, share.argmax()) for size in range(about - 3, about + 4)
                  for share in [share_at(centres, size)]]
        share, size, at = max(shares)
        beside = np.mean([share_at(centres[at:at + 1], size + by)[0] for by in (-9, -6, 6, 9)])
        radius = size * 4
        x, y = (x + at % 5 - 2) * 4 + 2, (y + at // 5 - 2) * 4 + 2
        placed = any(radius <= most and np.hypot(x + WIND_UP_AREA[0] - at_x, y + WIND_UP_AREA[1] - at_y) < 20
                     for at_x, at_y, most in PLACED_RINGS)
        if radius < RING_LEAST or placed:
            continue
        away = np.hypot(columns - x, rows - y)
        on = np.abs(away - radius) <= 8
        others = np.bincount((away[~on] / 4).astype(int), minlength=4)
        second = np.convolve(others, np.ones(4, int)).max()
        score = float(share - beside) * (np.count_nonzero(on) + second) / len(away)
        best = max(best, (score, radius))
    return best


def _longest(mask, upright):
    """
    Args:
        mask (np.ndarray): Thin lines, upright or level ones
        upright (bool):

    Returns:
        int: Pixels of the longest straight one, which may lean
    """
    if cv2.countNonZero(mask) < CROSS_LINE:
        return 0
    across, along = cv2.findNonZero(mask).reshape(-1, 2).T.astype(np.float32)
    if not upright:
        along, across = across, along
    return max(int(np.bincount(np.rint(across - lean * along).astype(int) + 100).max()) for lean in LEANS)


def wind_up(image, color='red', least=RING_SCORE):
    """
    ~15 ms of a big core for a look with much red in it, 1 ms for most

    Args:
        image (np.ndarray): Screenshot, RGB
        color (str): 'red' for an attack to dodge, 'gold' for one to parry
        least (float): Score of a ring

    Returns:
        WindUp:
    """
    lines = wind_up_lines(image, color)
    if lines is None:
        return NO_WIND_UP
    upright, level = lines
    across = _longest(level, upright=False)
    if across >= CROSS_LINE:
        high = _longest(upright, upright=True)
        if high >= CROSS_LINE and max(across, high) >= CROSS_LONG:
            return WindUp('cross')
    both = cv2.bitwise_or(upright, level)
    if cv2.countNonZero(both) < LINE_PIXELS:
        return NO_WIND_UP
    score, radius = wind_up_ring(both)
    if score < least:
        if score >= RING_SCORE_LOG:
            logger.debug(f'No wind-up {color}, a circle {radius} of score {score:.3f}')
        return NO_WIND_UP
    return WindUp('ring' if radius <= RING_SMALL else 'far', radius, score)
