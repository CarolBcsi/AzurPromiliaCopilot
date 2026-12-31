from functools import lru_cache
import math
from typing import NamedTuple

import cv2
import numpy as np

from assets.combat.enemy.asset import BATTLE_BANNER, ENEMY_POINTER
from module.base.button import get_button
from module.base.once import once_a_picture

# Bars float over the enemies' heads, never this low on the screen: below is the character and the HUD
ENEMY_BAR_BOTTOM = 540
# HUD areas that are never an enemy bar: objectives and 1P row, side portraits, the skill cluster,
# the HP bar, the top right icons, the dungeon timer, the joystick
ENEMY_BAR_MASKS = [
    (0, 0, 330, 320), (1080, 160, 1280, 320), (800, 340, 1280, 720), (430, 600, 800, 720),
    (1140, 0, 1280, 80), (540, 100, 740, 150), (0, 600, 120, 720),
]
# On the mount there are no buttons of the fight, and she looks down on what attacks: the bars of the fights of 12-30
# 16:15 to 16:43 were at y 440 to 650, at the place of those buttons. Of the lower part only her own HP is none
ENEMY_BAR_MASKS_RIDING = [mask for mask in ENEMY_BAR_MASKS if mask not in (
    (800, 340, 1280, 720), (430, 600, 800, 720))] + [(480, 640, 800, 668), (0, 540, 120, 600)]
# How much darker than the fill the frame of a bar is at least. It lets the ground through: 23 and 31 on bright grass
ENEMY_FRAME = 40
ENEMY_FRAME_RIDING = 20
# A bar reaching out from under the first of them: the HUD over it breaks its red for so many pixels at most
ENEMY_BAR_GAP = 14
# The white line under the bar of an elite, a few px below it and as wide: rows under the bar it is looked for in, the
# share of such a row that is white, and at most of each row between the two. On 14 pictures of 羊面悍狼 the line had .7
# to 1.0 and the rows between none, under the bars of the 咩呜狼 beside it no row had more than .1 (live 12-28)
ELITE_LINE_ROWS = 14
ELITE_LINE_SHARE = .65
ELITE_LINE_BETWEEN = .3
# The least channel of its white, the px its marks break it, and the px it is long at most, else the scene goes on in it
ELITE_WHITE = 170
ELITE_LINE_GAP = 14
ELITE_LINE_MOST = 320
# The bar of an elite in star-link mode: the camera is close behind her there, the red 14 px high and the line 17 px
# below it (12-31, 绒心布里尼 at 3-5 m), and the top or a side of the picture may cut it off. Right of the cards; how
# high the red is and how long at least; rows to look for the line in, and rows of it at most; px between parts of the
# line; its whole length by the rows between the red and the line, for one that is cut off at a side or that goes on
# into a white scene, longer than so many times that
STAR_BAR_LEFT = 180
STAR_BAR_HEIGHT = (3, 24)
STAR_BAR_LEAST = 60
STAR_LINE_ROWS = 30
STAR_LINE_MOST = 9
STAR_LINE_GAP = 40
STAR_LINE_LENGTH = 24
STAR_LINE_LONG = 1.4
# Anything that may be a bar there: px of red in a row at least (35 to 260 on those of 12-28, sparks of a strike up to
# 29), the rows above her own HP, and the ring of the lock
RED_BAR_LEAST = 31
RED_BAR_ROWS = 640
RED_RING = (560, 296, 720, 424)
# An enemy that fights and is out of the picture has a white pointer on an ellipse round the view, turned to where it
# is: centre and half axes. All of 72 films of 12-15 to 12-30 that have one show a fight there. The template is the one
# at the bottom, turned by the place there is one for each POINTER_TURNS of the ellipse
POINTER_CENTRE = (640, 360)
POINTER_AXES = (514., 215.7)
POINTER_TURNS = 60
POINTER_HALF = 18
# Most have a similarity of .80 to .99. In front of something light, or beside another one, it is less, and down to .66
# other things have that too: then the pointer has to be white and what is around it not. On 30776 pictures 212 more
# were found by that, all of them real. What else had .80 were a sparkle and a lamp
POINTER_SIMILARITY = .80
POINTER_WEAK = .66
POINTER_WHITE = 205
# Share of its pixels that are white, and of the px round it that are not: .90 and .86 at least on those
POINTER_INSIDE = .90
POINTER_ROUND = .86
# How far off the ellipse it is at most, as a share of it: .008 on the real ones
POINTER_OFF = .012
# The letters of the banner 「BATTLE」 when a fight begins, half a second of it: B, A, L and E, the two T are under a
# flash. White at first, then black. x and width of each in the template
BANNER_LETTERS = ((8, 46), (52, 55), (242, 34), (278, 40))
BANNER_SIZES = (.96, 1., 1.04, 1.08, 1.12)
# Of the letter least like it. Of the 30776 pictures 29 have .43 to .75, all of them with the banner, and no other .4
BANNER_SIMILARITY = .42


class EnemyBar(NamedTuple):
    # The red fill, the bar's frame and track are not part of it
    x: int
    y: int
    w: int
    h: int

    @property
    def center(self):
        return self.x + self.w // 2, self.y + self.h // 2


@once_a_picture
def enemy_bars(image, near=False, riding=False):
    """
    HP bars over enemies: a horizontal red fill in a dark frame with the white "Lv.35" above it. Bars float
    over the enemies in the scene, their size changes with the distance; elites and bosses have theirs at
    the top of the screen. Red particles of skills have no text above them.

    Args:
        image (np.ndarray): Screenshot in RGB
        near (bool): Also those of what stands right beside her: thicker, and those that reach out from under the
            minimap and the objectives by 20 px or more, with the part below, their level is there. Live 12-25 10:54, a
            bat 2 m away at the edge of the screen
        riding (bool): On the mount: down to the bottom of the screen, and where the buttons of a fight are on foot

    Returns:
        list[EnemyBar]: Widest first
    """
    # Above the HUD only, uint8 channels with saturating subtraction: a look of the fight by hand has ~50 ms for
    # everything (int16 copies of the whole screen took 46 ms)
    top = image if riding else image[:ENEMY_BAR_BOTTOM]
    r, g, b = top[..., 0], top[..., 1], top[..., 2]
    red = cv2.bitwise_and(
        cv2.bitwise_and(cv2.compare(r, 170, cv2.CMP_GT), cv2.compare(cv2.subtract(r, g), 90, cv2.CMP_GT)),
        cv2.compare(cv2.subtract(r, b), 90, cv2.CMP_GT))
    x1, y1, x2, y2 = ENEMY_BAR_MASKS[0]
    under = red[y1:y2, x1:x2].copy() if near else None
    for x1, y1, x2, y2 in ENEMY_BAR_MASKS_RIDING if riding else ENEMY_BAR_MASKS:
        red[y1:y2, x1:x2] = 0
    red = cv2.morphologyEx(red, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (15, 1)))
    n, _, stats, _ = cv2.connectedComponentsWithStats(red)
    bars = []
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[i])
        if not (2 <= h <= (12 if near else 9) and w >= 20 and w >= 5 * h and area >= 0.6 * w * h):
            continue
        if under is not None and x == under.shape[1] and y + h <= under.shape[0]:
            columns = np.flatnonzero(under[y:y + h].any(axis=0))[::-1]
            for column in columns:
                if x - column > ENEMY_BAR_GAP:
                    break
                x, w = int(column), w + x - int(column)
        if h > 9 and w < 15 * h:
            continue
        # The level text sits over the left part of the bar, higher above a thicker one
        text = image[max(y - max(20, 5 * h if near else 0), 0):max(y - 2, 0), x:x + max(w * 3 // 4, 30)]
        if int((text.min(axis=2) > 200).sum()) < 8:
            continue
        # A dark frame around the fill (40-190 darker), a streak of a red aura fades into more red
        fill = image[y:y + h, x:x + w].max(axis=2).mean()
        edge = min(image[max(y - 2, 0), x:x + w].max(axis=1).mean(),
                   image[min(y + h + 1, image.shape[0] - 1), x:x + w].max(axis=1).mean())
        if edge > fill - (ENEMY_FRAME_RIDING if riding else ENEMY_FRAME):
            continue
        bars.append(EnemyBar(x, y, w, h))
    bars.sort(key=lambda bar: -bar.w)
    return bars


@lru_cache(maxsize=1)
def _pointers():
    """
    Returns:
        list[tuple]: For each turn of the ellipse the box to look in and the pointer as it is turned there
    """
    upright = get_button(ENEMY_POINTER).templates[0].image.min(axis=2)
    middle, half, found = upright.shape[0] // 2, POINTER_HALF, []
    for turn in range(POINTER_TURNS):
        angle = 2 * math.pi * turn / POINTER_TURNS
        cos, sin = math.cos(angle), math.sin(angle)
        turned = cv2.warpAffine(upright, np.array([
            [cos, sin, middle - half * (cos + sin)], [-sin, cos, middle - half * (cos - sin)]], np.float32),
            (2 * half + 1, 2 * half + 1), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
            borderMode=cv2.BORDER_REPLICATE)
        inside = (turned > 190).astype(np.uint8)
        wide, thin = (cv2.dilate(inside, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))) for size in (7, 3))
        around = [angle + side * (math.pi / POINTER_TURNS + .02) for side in (-1, 0, 1)]
        xs = [POINTER_CENTRE[0] + POINTER_AXES[0] * math.sin(a) for a in around]
        ys = [POINTER_CENTRE[1] - POINTER_AXES[1] * math.cos(a) for a in around]
        edge = half + 3
        found.append(((int(min(xs)) - edge, int(min(ys)) - edge, int(max(xs)) + edge + 2, int(max(ys)) + edge + 2),
                      turned, inside > 0, (wide > 0) & (thin == 0)))
    return found


def _is_pointer(white, x, y, inside, around):
    """
    Returns:
        bool: If the shape is white at x, y or a px beside it, and what is round it is not
    """
    half = POINTER_HALF
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            part = white[y + dy - half:y + dy + half + 1, x + dx - half:x + dx + half + 1] >= POINTER_WHITE
            if part[inside].mean() >= POINTER_INSIDE and part[around].mean() <= 1 - POINTER_ROUND:
                return True
    return False


@once_a_picture
def enemy_pointers(image):
    """
    Where an enemy that fights her is out of the picture. 2 to 17 ms, the more of the ellipse is white the longer

    Args:
        image (np.ndarray): Screenshot in RGB

    Returns:
        list[tuple[int, int]]: Of each pointer on the screen, its middle. One may be there twice, next to itself
    """
    red, green, blue = cv2.split(image)
    white, found = cv2.min(cv2.min(red, green), blue), []
    # What is taken below has 3x3 white px or is white nearly all over. Most of the ellipse is neither, not looked at
    bright = cv2.compare(white, POINTER_WHITE, cv2.CMP_GE)
    spots = cv2.erode(bright, np.ones((3, 3), np.uint8))
    for (x1, y1, x2, y2), turned, inside, around in _pointers():
        if not cv2.hasNonZero(spots[y1:y2, x1:x2]) and (
                cv2.countNonZero(bright[y1:y2, x1:x2]) < POINTER_INSIDE * inside.sum()):
            continue
        _, similarity, _, (x, y) = cv2.minMaxLoc(
            cv2.matchTemplate(white[y1:y2, x1:x2], turned, cv2.TM_CCOEFF_NORMED))
        if similarity < POINTER_WEAK:
            continue
        x, y = x + x1 + POINTER_HALF, y + y1 + POINTER_HALF
        off = math.hypot((x - POINTER_CENTRE[0]) / POINTER_AXES[0], (y - POINTER_CENTRE[1]) / POINTER_AXES[1]) - 1
        if abs(off) <= POINTER_OFF and (_is_pointer(white, x, y, inside, around) or similarity >= POINTER_SIMILARITY
                                        and white[y - 1:y + 2, x - 1:x + 2].min() >= POINTER_WHITE):
            found.append((x, y))
    return found


@lru_cache(maxsize=1)
def _banner_letters():
    button = get_button(BATTLE_BANNER)
    x1, y1, _, y2 = button.area
    banner, middle, found = button.templates[0].image.min(axis=2), 641, []
    for size in BANNER_SIZES:
        letters = []
        for x, width in BANNER_LETTERS:
            letter = cv2.resize(banner[:, x:x + width], None, fx=size, fy=size, interpolation=cv2.INTER_AREA)
            left = middle + (x1 + x + width / 2 - middle) * size - letter.shape[1] / 2
            letters.append((int(round(left)) - 5, letter))
        found.append(letters)
    return found


def is_battle_banner(image):
    """
    Args:
        image (np.ndarray): Screenshot in RGB

    Returns:
        bool: If the banner of a fight that begins is on the screen. It is readable for half a second
    """
    row = image[320:406].min(axis=2)
    for letters in _banner_letters():
        for sign in (1, -1):
            heights = []
            for x, letter in letters:
                like = sign * cv2.matchTemplate(row[:, x:x + letter.shape[1] + 11], letter, cv2.TM_CCOEFF_NORMED)
                _, similarity, _, (_, y) = cv2.minMaxLoc(like)
                if similarity < BANNER_SIMILARITY:
                    break
                heights.append(y)
            if len(heights) == len(letters) and max(heights) - min(heights) <= 3:
                return True
    return False


def fight_sign(image, riding=False):
    """
    What shows a fight that has no COMBO and no auto battle: she stands still or rides in it, and strikes nobody.

    Args:
        image (np.ndarray): Screenshot in RGB
        riding (bool): On the mount

    Returns:
        str: For the log, '' if nothing does
    """
    if enemy_bars(image, near=True, riding=riding):
        return 'an HP bar'
    if enemy_pointers(image):
        return 'an enemy out of the picture'
    return 'the banner of a fight' if is_battle_banner(image) else ''


def elite_bars(image, star=False):
    """
    Args:
        image (np.ndarray): Screenshot in RGB
        star (bool): In star-link mode: also large ones, and those that are cut off by the edge of the picture

    Returns:
        list[EnemyBar]: Of enemy_bars(), near ones too, those over an elite, as wide as the line under them: the red
            gets shorter with its HP. Widest first, that is the nearest
    """
    bars = {_elite_bar(image, bar) for bar in enemy_bars(image, near=True)} - {None}
    if star:
        bars |= {large for large in _star_bars(image) if not any(
            abs(large.y - bar.y) <= large.h + bar.h and large.x < bar.x + bar.w and bar.x < large.x + large.w
            for bar in bars)}
    return sorted(bars, key=lambda bar: -bar.w)


def red_bars(image):
    """
    Whatever may be the HP bar of something in star-link mode, of any size, half covered too: to tell that nothing else
    is there, not to find one. 12-28: bars 2 px and 11 px high beside a lock, unknown to enemy_bars().

    Args:
        image (np.ndarray): Screenshot in RGB

    Returns:
        list[EnemyBar]: The red alone. Not of the ring of the lock, which is red at a low rate
    """
    r, g, b = cv2.split(image)
    red = cv2.bitwise_and(
        cv2.bitwise_and(cv2.compare(r, 150, cv2.CMP_GT), cv2.compare(cv2.subtract(r, g), 80, cv2.CMP_GT)),
        cv2.compare(cv2.subtract(r, b), 80, cv2.CMP_GT))
    red[:, :STAR_BAR_LEFT] = red[RED_BAR_ROWS:] = 0
    x1, y1, x2, y2 = RED_RING
    red[y1:y2, x1:x2] = 0
    red = cv2.morphologyEx(red, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (RED_BAR_LEAST, 1)))
    _, _, stats, _ = cv2.connectedComponentsWithStats(red)
    return [EnemyBar(x, y, w, h) for x, y, w, h, area in stats[1:].tolist()
            if 2 <= h <= STAR_BAR_HEIGHT[1] and w >= 5 * h and area >= .6 * w * h]


def _star_bars(image):
    """
    Returns:
        set[EnemyBar]: Large bars of elites, as wide as their line: may reach out of the picture at the right
    """
    r, g, b = cv2.split(image)
    red = cv2.bitwise_and(
        cv2.bitwise_and(cv2.compare(r, 170, cv2.CMP_GT), cv2.compare(cv2.subtract(r, g), 90, cv2.CMP_GT)),
        cv2.compare(cv2.subtract(r, b), 90, cv2.CMP_GT))
    red[:, :STAR_BAR_LEFT] = 0
    red = cv2.morphologyEx(red, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (STAR_BAR_LEAST, 1)))
    n, _, stats, _ = cv2.connectedComponentsWithStats(red)
    found = set()
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[i])
        if not (STAR_BAR_HEIGHT[0] <= h <= STAR_BAR_HEIGHT[1] and w >= 4 * h and area >= .6 * w * h):
            continue
        below = image[y + h:y + h + STAR_LINE_ROWS].min(axis=2) > ELITE_WHITE
        share = below[:, x:x + w].mean(axis=1)
        line = np.flatnonzero(share >= ELITE_LINE_SHARE)
        # Dark between the red and the line, and under it again: a bright scene is no line
        if not len(line) or line[0] < 3 or share[1:line[0] - 1].max() > ELITE_LINE_BETWEEN:
            continue
        under = share[line[0]:line[0] + STAR_LINE_MOST]
        if len(under) < STAR_LINE_MOST or under.min() > ELITE_LINE_BETWEEN:
            continue
        columns = np.flatnonzero(below[line[0]])
        columns = columns[columns >= STAR_BAR_LEFT]
        parts = np.split(columns, np.flatnonzero(np.diff(columns) > STAR_LINE_GAP) + 1)
        part = max(parts, key=lambda part: np.count_nonzero((part >= x) & (part < x + w)))
        left, right, whole = int(part[0]), int(part[-1]) + 1, STAR_LINE_LENGTH * int(line[0])
        if right - left > STAR_LINE_LONG * whole and x > STAR_BAR_LEFT + 3:
            # A white sky goes on from the line: the red begins where the bar does
            left, right = x, min(x + whole, image.shape[1])
        if right >= image.shape[1] - 3:
            right = max(right, left + whole)
        elif left <= STAR_BAR_LEFT + 3:
            left = min(left, right - whole)
        found.add(EnemyBar(left, y, right - left, h))
    return found


def _elite_bar(image, bar):
    y = bar.y + bar.h + 1
    white = image[y:y + ELITE_LINE_ROWS].min(axis=2) > ELITE_WHITE
    share = white[:, bar.x:bar.x + bar.w].mean(axis=1)
    line = np.flatnonzero(share >= ELITE_LINE_SHARE)
    # Bright scene right under the bar is no line
    if not len(line) or line[0] < 3 or share[:line[0] - 1].max() > ELITE_LINE_BETWEEN:
        return None
    columns = np.flatnonzero(white[line[0]])
    parts = np.split(columns, np.flatnonzero(np.diff(columns) > ELITE_LINE_GAP) + 1)
    part = max(parts, key=lambda part: np.count_nonzero((part >= bar.x) & (part < bar.x + bar.w)))
    if len(part) > ELITE_LINE_MOST:
        return bar
    return EnemyBar(int(part[0]), bar.y, int(part[-1] - part[0]) + 1, bar.h)
