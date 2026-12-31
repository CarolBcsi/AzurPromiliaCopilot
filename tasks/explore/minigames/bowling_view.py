"""
T19 滚地飞犰: which way the rear view looks, from the barrels on screen, and which way a roll will go, from the line on
the ground while it is charged.

The minimap cone at the transformation is up to 2.7° off: 20202 12-24 14:24:55 read 339.2°, the picture shows 336.5°.

The barrels and the launch are in the game data and the camera hangs at a fixed place behind the launch, so one number
is unknown: the yaw. For every yaw near the expected one the tops of all barrels are looked for where they would be,
each in its size. A single barrel is easily mistaken behind fences and grass, eight of them in their pattern are not.
"""
import math
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from alasio.logger import logger

from module.base.imread import imread

# The rear view at the launch, fitted on three pictures of 20202 (ten barrels each, 2-3 px): focal length in px, metres
# behind the launch, to the right of it and over it, pitch down in degrees
FOCAL = 655.
BACK = 3.6
SIDE = .17
HEIGHT = 1.82
PITCH = 9.85
# Width of a barrel in metres and in the templates in px. They hold half a width above and below the middle of its rim
BARREL = 1.1
TEMPLATE_WIDTH = 47.5
ABOVE = .08
# Degrees looked at on either side of the expected yaw, and the step
REACH = 15.
STEP = .25
# Degrees from the expected yaw a reading may be. The largest difference seen is 3.7. The pattern of the barrels laid
# over itself 6.5 to 9° aside meets up to 62 % of them again (20095, 20202, 20009): with the true yaw outside of what
# is searched such a repeat could look clear
NEAR = 8.
# Mean likeness of the barrels at the best yaw, and how much better than any yaw over APART degrees off. Seen: .57-.67
# by the template of that time of day, .45 by the other one, .33-.42 beside it
LIKE = .42
BETTER = .05
APART = 4.
# Barrels that have to be in the view, and px up and down the whole row may be off
VISIBLE = 6
ROW = 20


@lru_cache(maxsize=1)
def _tops():
    root = Path(__file__).resolve().parents[3] / 'assets' / 'explore'
    # SUN: a glint on the lid. 20202 on JP 12-31: .36 beside .31 by the other two in a whole round, .56 beside .33 by it
    return tuple(imread(str(root / f'MG_BOWLING_TOP_{name}.webp'), cv2.IMREAD_GRAYSCALE)
                 for name in ('DAY', 'NIGHT', 'SUN'))


def project(origin, points, yaw, moved=(0., 0.)):
    """
    Args:
        origin: The launch, (x, z, height)
        points: Barrels, (x, z, height)
        yaw: Bearing of the view, degrees, a number or an array
        moved: Metres east and north of the launch where she stands, numbers or arrays

    Returns:
        np.ndarray: (..., barrels, 3) screen x and y of the rims and the depth in metres, nan where it is under 3 m
    """
    yaw, east, north = np.broadcast_arrays(np.radians(yaw), *moved)
    sin, cos = np.sin(yaw)[..., None], np.cos(yaw)[..., None]
    points = np.asarray(points, float).reshape(-1, 3)
    dx = points[:, 0] - (origin[0] + east[..., None] - BACK * sin + SIDE * cos)
    dz = points[:, 1] - (origin[1] + north[..., None] - BACK * cos - SIDE * sin)
    tilt = math.tan(math.radians(PITCH))
    depth = dx * sin + dz * cos
    depth = np.where(depth < 3., np.nan, depth)
    down = HEIGHT - (points[:, 2] - origin[2])
    return np.stack([640 + FOCAL * (dx * cos - dz * sin) / depth,
                     360 + FOCAL * (down - depth * tilt) / (depth + down * tilt), depth], -1)


class _Picture:
    """How much the places of the barrels on a picture look like barrels"""

    def __init__(self, gray, first, top):
        """
        Args:
            gray: Part of the picture
            first (int): Its first row on the screen
            top: The template
        """
        self.gray, self.first, self.top = gray, first, top
        self.maps = {}

    def _map(self, step):
        if step not in self.maps:
            face = cv2.resize(self.top, None, fx=step / 20, fy=step / 20, interpolation=cv2.INTER_AREA)
            scores = cv2.matchTemplate(self.gray, face, cv2.TM_CCOEFF_NORMED)
            # Each barrel may be 3 px up or down and 2 px aside by itself
            self.maps[step] = cv2.dilate(scores, np.ones((7, 5), np.uint8)), face.shape[1]
        return self.maps[step]

    def each(self, places):
        """
        Args:
            places: See project, (views, barrels, 3)

        Returns:
            np.ndarray: (views, barrels, px the whole row is up or down), nan for a barrel out of the view
        """
        offsets = np.arange(-ROW, ROW + 1, 4)
        out = np.full((*places.shape[:2], len(offsets)), np.nan, np.float32)
        x, y, depth = np.moveaxis(np.nan_to_num(places, nan=1e6), -1, 0)
        width = BARREL * FOCAL / depth
        inside = (width < x) & (x < 1280 - width) & (depth < 1e5)
        steps = np.maximum(2, np.rint(width / TEMPLATE_WIDTH * 20)).astype(int)
        for step in np.unique(steps[inside]):
            scores, face = self._map(int(step))
            left = np.rint(x - face / 2)
            upper = np.rint(y - ABOVE * width) - self.first
            here = (inside & (steps == step) & (left >= 0) & (left < scores.shape[1])
                    & (upper >= ROW) & (upper < scores.shape[0] - ROW))
            out[here] = scores[upper[here].astype(int)[:, None] + offsets, left[here].astype(int)[:, None]]
        return out

    def mean(self, places, missing=0):
        """
        Mean likeness of the barrels, the worst quarter left out: a post or a bush stands before some.

        Args:
            missing (int): Barrels knocked over: they are among the worst

        Returns:
            tuple[np.ndarray, np.ndarray]: The means (views), 0 with less than VISIBLE in the view, and the best offset
        """
        each = self.each(places)
        count = np.isfinite(each[..., 0]).sum(1)
        without = np.maximum(count // 4, np.minimum(missing, count - 3))
        rank = np.arange(each.shape[1])[None]
        # nan is sorted to the end
        taken = ((rank >= without[:, None]) & (rank < count[:, None]))[..., None]
        means = np.where(taken, np.sort(each, axis=1), 0.).sum(1) / np.maximum(1, count - without)[:, None]
        means = np.where(count[:, None] < VISIBLE, 0., means)
        return means.max(1), means.argmax(1)


def _board(spec):
    """The launch and the barrels, None for a board without enough of them"""
    from tasks.explore.minigames.bowling import _barrels

    starts = spec.objects_by_tag('start')
    barrels = [spec.object_world_pos(o) for o in _barrels(spec)]
    if len(starts) != 1 or len(barrels) < VISIBLE:
        return None
    return spec.object_world_pos(starts[0]), barrels


def _band(image, places):
    """The rows of the picture with the barrels: (gray, first), None without any"""
    if not np.isfinite(places).any():
        return None
    first = max(0, int(np.nanmin(places[..., 1])) - ROW - 10)
    last = min(720, int(np.nanmax(places[..., 1])) + ROW + 60)
    return None if last - first < 100 else (cv2.cvtColor(image[first:last], cv2.COLOR_RGB2GRAY), first)


def barrel_yaw(image, spec, expected):
    """
    Args:
        image (np.ndarray): A still rear view from the launch
        expected (float): Bearing by the minimap and the drags since, degrees

    Returns:
        float | None: Bearing of the view, None if the barrels do not tell it clearly or it is not NEAR the expected one
    """
    board = _board(spec)
    if getattr(image, 'shape', None) != (720, 1280, 3) or board is None:
        return None
    yaws = expected + np.arange(-REACH, REACH + STEP / 2, STEP)
    places = project(*board, yaws)
    band = _band(image, places)
    if band is None:
        return None
    best = None
    for top in _tops():
        scores = _Picture(*band, top).mean(places)[0]
        i = int(scores.argmax())
        beside = scores[abs(yaws - yaws[i]) > APART].max()
        if best is None or scores[i] - beside > best[1] - best[2]:
            # The middle of the peak: the yaws nearly as good as the best
            peak = (abs(yaws - yaws[i]) <= 1.5) & (scores >= scores[i] - .03)
            best = float(yaws[peak].mean()), float(scores[i]), float(beside)
    yaw, like, beside = best
    clear = like >= LIKE and like - beside >= BETTER and abs(yaw - expected) <= NEAR
    logger.info(f'T19: the barrels show a view of {yaw % 360:.1f}° ({like:.2f}, beside it {beside:.2f}), '
                f'expected {expected % 360:.1f}°{"" if clear else ", not clear"}')
    return yaw % 360. if clear else None


# Metres from the expected place that are looked at, the first step and the last one
AROUND = 1.8
FIRST_STEP, LAST_STEP = .3, .1
# Metres from the best place on, others have to be less like the picture. 12036 12-25 11:05, seven pictures: .72 or
# more at the right one and .45 or less at the others, .45 and .34 with the right one out of reach
SAME_PLACE = 1.2
PLACE_LIKE, PLACE_BETTER = .5, .1


def barrel_place(image, spec, yaw, expected, missing=0):
    """
    Where she stands after a push of the stick, from the barrels: the camera goes with her and keeps its direction.

    Args:
        yaw (float): Bearing of the view
        expected: Metres east and north of the launch she may have come to
        missing (int): Barrels down

    Returns:
        tuple[tuple[float, float], np.ndarray] | None: Metres east and north of the launch, and how much each barrel
            looks like one there, nan out of the view. None if the barrels do not tell it
    """
    board = _board(spec)
    if getattr(image, 'shape', None) != (720, 1280, 3) or board is None:
        return None

    def around(x, z, reach, step):
        steps = np.arange(-round(reach / step), round(reach / step) + 1) * step
        east, north = (v.ravel() for v in np.meshgrid(steps, steps))
        near = np.hypot(east, north) <= reach * 1.42
        return x + east[near], z + north[near]

    east, north = around(*expected, AROUND, FIRST_STEP)
    places = project(*board, yaw, (east, north))
    band = _band(image, places)
    if band is None:
        return None
    best = None
    for top in _tops():
        picture = _Picture(*band, top)
        scores = picture.mean(places, missing)[0]
        if best is None or scores.max() > best[1].max():
            best = picture, scores
    picture, scores = best
    i = int(scores.argmax())
    beside = scores[np.hypot(east - east[i], north - north[i]) > SAME_PLACE].max()
    east, north = around(east[i], north[i], 2 * LAST_STEP, LAST_STEP)
    places = project(*board, yaw, (east, north))
    scores, offsets = picture.mean(places, missing)
    i = int(scores.argmax())
    clear = scores[i] >= PLACE_LIKE and scores[i] - beside >= PLACE_BETTER
    logger.info(f'T19: the barrels show her {east[i]:+.1f} m east and {north[i]:+.1f} m north of the launch '
                f'({scores[i]:.2f}, beside it {beside:.2f}){"" if clear else ", not clear"}')
    if not clear:
        return None
    return (float(east[i]), float(north[i])), picture.each(places[i:i + 1])[0, :, offsets[i]]


# The line on the ground (trajectory of PlayableBowlingNode): a blue band 2 m wide from the armadillo the way it will
# roll, there from the first look at the gauge. The camera is this high over the ground: HEIGHT is over the rims
GROUND = 2.75
# Metres along it and beside its middle that are compared, up to the column of the gauge, without the place where her
# back may be, x1, y1, x2
LINE = np.arange(1.3, 5.1, .2)
LINE_BESIDE = np.arange(-.6, .7, .2)
LINE_COLUMNS = 5, 980
LINE_BACK = 530, 505, 735
LINE_ANGLES = np.arange(-120., 121.)
# How much bluer the ground has to become along it, and at most of that 45° and more beside it. Seen on three charges of
# 12-24 and 12-25: 13 to 39, beside it up to .66 of it. 3 to 10 on one that showed no line, and without a charge
BLUER = 12.
LINE_ALONE = .7


def aim_line(before, image):
    """
    Args:
        before (np.ndarray): The same view just before the charge
        image (np.ndarray): While the button is held

    Returns:
        float | None: Degrees from the view to the line on the ground, clockwise, right within 5°. None without one
    """
    if getattr(before, 'shape', None) != (720, 1280, 3) or getattr(image, 'shape', None) != (720, 1280, 3):
        return None
    top = 250
    blue = [cv2.subtract(i[top:, :, 2].astype(np.float32), i[top:, :, 0].astype(np.float32)) for i in (before, image)]
    bluer = np.clip(cv2.GaussianBlur(blue[1] - blue[0], (9, 9), 0), -20., 60.)
    turn = np.radians(LINE_ANGLES)[:, None, None]
    along, beside = LINE[None, :, None], LINE_BESIDE[None, None]
    ahead = along * np.cos(turn) - beside * np.sin(turn) + BACK
    side = along * np.sin(turn) + beside * np.cos(turn) - SIDE
    tilt = math.tan(math.radians(PITCH))
    ahead = np.maximum(ahead, .5)
    x = 640 + FOCAL * side / ahead
    y = 360 + FOCAL * (GROUND - ahead * tilt) / (ahead + GROUND * tilt) - top
    shown = (ahead > BACK - 1.) & (x > LINE_COLUMNS[0]) & (x < LINE_COLUMNS[1]) & (y > 5) & (y < 715 - top)
    shown &= (x < LINE_BACK[0]) | (x > LINE_BACK[2]) | (y < LINE_BACK[1] - top)
    values = cv2.remap(bluer, x.reshape(len(turn), -1).astype(np.float32), y.reshape(len(turn), -1).astype(np.float32),
                       cv2.INTER_LINEAR).reshape(x.shape)
    count = shown.sum((1, 2))
    score = np.where(count >= .3 * values[0].size, (values * shown).sum((1, 2)) / np.maximum(count, 1), -20.)
    i = int(score.argmax())
    best, other = float(score[i]), float(score[abs(LINE_ANGLES - LINE_ANGLES[i]) > 45.].max())
    if best < BLUER or other > LINE_ALONE * best:
        return None
    peak = (score >= .85 * best) & (abs(LINE_ANGLES - LINE_ANGLES[i]) <= 20.)
    return float((LINE_ANGLES[peak] * score[peak]).sum() / score[peak].sum())
