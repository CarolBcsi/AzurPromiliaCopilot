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
    return tuple(imread(str(root / f'MG_BOWLING_TOP_{name}.webp'), cv2.IMREAD_GRAYSCALE) for name in ('DAY', 'NIGHT'))


def project(origin, points, yaw):
    """
    Args:
        origin: The launch, (x, z, height)
        points: Barrels, (x, z, height)
        yaw (float): Bearing of the view, degrees

    Returns:
        list[tuple[float, float, float]]: Screen x and y of the rims, and the depth in metres
    """
    sin, cos = math.sin(math.radians(yaw)), math.cos(math.radians(yaw))
    x0, z0 = origin[0] - BACK * sin + SIDE * cos, origin[1] - BACK * cos - SIDE * sin
    tilt = math.tan(math.radians(PITCH))
    out = []
    for x, z, height in points:
        dx, dz = x - x0, z - z0
        depth = dx * sin + dz * cos
        if depth < 3.:
            continue
        down = HEIGHT - (height - origin[2])
        out.append((640 + FOCAL * (dx * cos - dz * sin) / depth,
                    360 + FOCAL * (down - depth * tilt) / (depth + down * tilt), depth))
    return out


def _likeness(gray, first, top, places, maps):
    """Mean likeness of the barrels at their places, the worst quarter left out: a post or a bush stands before some."""
    rows = []
    for x, y, depth in places:
        width = BARREL * FOCAL / depth
        if not width < x < 1280 - width:
            continue
        scale = max(2, round(width / TEMPLATE_WIDTH * 20)) / 20
        if scale not in maps:
            face = cv2.resize(top, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            scores = cv2.matchTemplate(gray, face, cv2.TM_CCOEFF_NORMED)
            # Each barrel may be 3 px up or down and 2 px aside by itself
            maps[scale] = cv2.dilate(scores, np.ones((7, 5), np.uint8)), face.shape[1]
        scores, face_width = maps[scale]
        left, upper = round(x - face_width / 2), round(y - ABOVE * width) - first
        if 0 <= left < scores.shape[1] and ROW <= upper < scores.shape[0] - ROW:
            rows.append(scores[upper - ROW:upper + ROW + 1:4, left])
    if len(rows) < VISIBLE:
        return 0.
    rows = np.sort(np.array(rows), axis=0)[len(rows) // 4:]
    return float(rows.mean(0).max())


def barrel_yaw(image, spec, expected):
    """
    Args:
        image (np.ndarray): A still rear view from the launch
        expected (float): Bearing by the minimap and the drags since, degrees

    Returns:
        float | None: Bearing of the view, None if the barrels do not tell it clearly or it is not NEAR the expected one
    """
    from tasks.explore.minigames.bowling import _barrels

    starts = spec.objects_by_tag('start')
    barrels = [spec.object_world_pos(o) for o in _barrels(spec)]
    if getattr(image, 'shape', None) != (720, 1280, 3) or len(starts) != 1 or len(barrels) < VISIBLE:
        return None
    origin = spec.object_world_pos(starts[0])
    yaws = expected + np.arange(-REACH, REACH + STEP / 2, STEP)
    places = [project(origin, barrels, yaw) for yaw in yaws]
    rims = [y for p in places for _, y, _ in p]
    if not rims:
        return None
    first, last = max(0, int(min(rims)) - ROW - 10), min(720, int(max(rims)) + ROW + 60)
    gray = cv2.cvtColor(image[first:last], cv2.COLOR_RGB2GRAY)
    best = None
    for top in _tops():
        maps = {}
        scores = np.array([_likeness(gray, first, top, p, maps) for p in places])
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
