"""T24 阻止捣乱的地息灵: which hole holds a live 地息灵, from the question mark floating over it.

Game data. A real mole (world_item 604076, pre_puzzle_mole) carries pre_puzzle_mole_question and can be hit for
+1 (hitMoleScore) while its rise timeline plays; the blueprint ast_level_puzzle_whack_mole_mole sets canAttack
when the rise starts and clears it when the mole digs back in. The decoy (604078, pre_puzzle_fake) is a sapling of
leaves and a trunk (fbx_world_collection021) with no question effect, a hit costs 2 points (hitFakeScore -2).
So a question mark at the place of a hole is the only thing worth a strike.

PL12055 05:16 (d15): after a 2.2 m step the left near hole showed a mole four times and the right one three times
in 44 seconds; the decoy rose at the far right hole for 4 seconds with no question mark. The older reading started
from golden blobs and a mound template: it found the left mole on 3 of 15 frames and turned them away by one pixel
of a 65 px sideways limit, the shaded right one never. Daylight (PL20505 07:25) turns the grass as golden as the
question, there only the shape of the glyph on the yellow ink channel stands out: .82-.89 on the glyph, at most
.72 on grass, on the decoy and on a mole without its question.
"""
import math
from functools import lru_cache

import cv2
import numpy as np

from assets.explore.mole.asset import MG_MOLE_QUESTION
from module.base.button import get_button
from tasks.map.resource.resource import angle_diff, bearing

# Question glyph on the yellow ink channel: .88-.95 over a mole at night, .82-.89 in daylight
QUESTION_MIN = .8
# Its strokes are golden: (164-219, 141-169, 69-100) at night, at dusk and in daylight. Dark leaves at PL12056
# 19:15 matched the shape at .8 for 30 s in a row, their strokes were (54, 75, 41).
GOLDEN = dict(red=120, red_blue=50)
# Mound centre from the middle of the question mark at the size of the recorded glyph: (-21..-29, +45..+51)
# from 4.5 to 7 m. The glyph matched best at .9-1.0 of its size from 4.5 to 7 m and at .7 from 9 m.
MOUND_FROM_QUESTION = (-24, 48)
GLYPH_SCALES = (.65, .8, .9, 1., 1.1, 1.25, 1.45, 1.7)
# Mound centre below a hole at d metres on level ground: 346 at 7.03 m, 380 at 4.86 m, 390 at 4.52 m.
# A hole h metres above the character's floor shows h * FOCAL / (d + 4) pixels higher.
MOUND_Y = (248., 1160.)
# Screen columns of 9 verified moles from 4.5 to 9.4 m and -29 to +47 deg (12055 05:16, 00:08, 09:14, 20505 07:25)
# fit a focal length of 730 px (rms 33 px); the 940 px used before put a hole 29 deg off the axis 123 px too far
# out (12055 09:14, the left hole) and one at 47 deg 129 px (20505). The height term fits best at 700-940.
FOCAL = 730.
Y_BAND = 25.
# Within NEAR_METRES the question floats higher than its scaled offset says: 12055 10:05:28 at 3.6 m read 28 rows
# below, 20016 07:13 at 1.3 m more
Y_NEAR = 40.
# Sideways error of the projection. Fitting a camera offset per view, the minimap cone was 0-12 deg off (mostly
# within 4) and the columns then fit within 19 px rms. Allow about 8 deg of cone error.
X_FAR, X_NEAR, NEAR_METRES = 90., 120., 5.5
# Holes the reading looks at
VIEW_METRES = (1.2, 10.)
# and the columns of the screen a mark can show in. Until 12-25 only holes up to 34 degrees off the view were read: of
# 328 frames of 12-16, all 32 further out were live moles, up to 56 degrees
VIEW_X = (30, 1250)
# The character stands here on the screen: a question mark behind it cannot be seen, golden ink on it is hers.
# 05:16 frames 119-128: a mole half hidden by her hair still showed its whole question mark above it.
PLAYER_BOX = (585, 290, 700, 570)
# Two holes read the same question mark when their matches are this close
STILL = 15.
# After the run, before the tap. The glyph scale of 46 readings from 1.3 to 9.6 m was about 7.6 / (d + 4).
# Over 20 recordings, 160 px either side of where a hole projects: the 129 readings matched .80-.98, holes without
# a reading half the time below .67. A run may blur the frame, so below .7 the question has gone.
GLYPH_AT = 7.6
# Sizes tried around that: the 129 readings matched at .74-1.5 times it (12056 07:02 1.70 at 2.7 m, 20505 07:24
# .65 at 4.6 m). A frame read about half as many glyphs.
SIZE_RANGE = (.7, 1.55)
RECHECK_MIN = .7
RECHECK_X = 160.


def project_x(dist, angle, focal=FOCAL):
    """Screen column of a point `dist` metres away, `angle` degrees right of the camera."""
    a = math.radians(angle)
    return 640 + focal * dist * math.sin(a) / (dist * math.cos(a) + 4)


def on_screen(dist, angle):
    """If a point stands before the camera and between the sides of the screen"""
    return dist * math.cos(math.radians(angle)) + 4. > 1. and VIEW_X[0] <= project_x(dist, angle) <= VIEW_X[1]


def mound_y(dist, rise=0.):
    """Screen row of a mound `dist` metres away, its hole `rise` metres above the character's floor."""
    return MOUND_Y[0] + (MOUND_Y[1] - FOCAL * rise) / (dist + 4.)


def ink(rgb):
    """Yellow against everything else: the golden question on dark ground, its outline on golden grass."""
    r, g, b = cv2.split(rgb.astype(np.int16))
    return np.clip(.6 * (r + g - 2 * b) - 20, 0, 160).astype(np.uint8)


@lru_cache(maxsize=1)
def _glyphs():
    out = []
    for template in get_button(MG_MOLE_QUESTION).templates[:2]:
        size = 31. / template.image.shape[0]
        for scale in GLYPH_SCALES:
            size_ = scale * size
            glyph = cv2.resize(ink(template.image), None, fx=size_, fy=size_, interpolation=cv2.INTER_AREA)
            out.append((scale, glyph, glyph > 60))
    return tuple(out)


def behind_player(x, y):
    left, top, right, bottom = PLAYER_BOX
    return left <= x <= right and top <= y <= bottom


def _sizes(dist):
    """Glyph sizes to try for a hole `dist` metres away, None for all of them."""
    glyphs = _glyphs()
    if dist is None:
        return glyphs
    expected = GLYPH_AT / (dist + 4.)
    lo, hi = SIZE_RANGE[0] * expected, SIZE_RANGE[1] * expected
    chosen = tuple(g for g in glyphs if lo <= g[0] <= hi)
    if chosen:
        return chosen
    nearest = min(GLYPH_SCALES, key=lambda scale: abs(scale - expected))
    return tuple(g for g in glyphs if g[0] == nearest)


def _question_near(image, x0, y0, limit, dist=None):
    """
    The question mark that would float over a mound at (x0, y0).

    Args:
        dist: Metres to the hole, to try only the glyph sizes it can show at; None for all

    Returns:
        tuple: (score, x, y, scale, golden) of its centre, or None outside the screen
    """
    sizes = _sizes(dist)
    small, large = min(g[0] for g in sizes), max(g[0] for g in sizes)
    dx, dy = MOUND_FROM_QUESTION
    # Wide enough for the glyph at any of the sizes tried
    left, right = x0 - large * dx - limit, x0 - small * dx + limit
    top, bottom = y0 - large * dy - Y_NEAR, y0 - small * dy + Y_NEAR
    pad = 30
    x1, y1 = max(0, int(left) - pad), max(0, int(top) - pad)
    x2, y2 = min(1280, int(right) + pad), min(720, int(bottom) + pad)
    if x2 - x1 < 2 * pad or y2 - y1 < 2 * pad:
        return None
    channel = ink(image[y1:y2, x1:x2])
    best = None
    for scale, glyph, strokes in sizes:
        h, w = glyph.shape
        if channel.shape[0] < h or channel.shape[1] < w:
            continue
        scores = cv2.matchTemplate(channel, glyph, cv2.TM_CCOEFF_NORMED)
        # Only centres inside the window around this hole
        u1, v1 = max(0, int(left) - x1 - w // 2), max(0, int(top) - y1 - h // 2)
        scores = scores[v1:int(bottom) - y1 - h // 2 + 1, u1:int(right) - x1 - w // 2 + 1]
        if scores.size == 0:
            continue
        _, score, _, (u, v) = cv2.minMaxLoc(scores)
        if best is None or score > best[0]:
            left_, top_ = x1 + u1 + u, y1 + v1 + v
            r, g, b = image[top_:top_ + h, left_:left_ + w][strokes].mean(axis=0)
            golden = r >= GOLDEN['red'] and r - b >= GOLDEN['red_blue'] and r >= g
            best = (float(score), left_ + w / 2., top_ + h / 2., scale, golden)
    return best


def visible_moles(image, here, camera, holes, floor=None):
    """
    Args:
        image: RGB screenshot
        here: (x, z) of the character
        camera: Camera bearing, degrees
        holes: (x, z, y) of the catalogue holes
        floor: Ground height under the character, None for the level of the holes

    Returns:
        list[tuple]: (metres, hole, (x, y) of its question mark, column of the mole under it) of each question
            mark that one hole explains better than any other, nearest first
    """
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return []
    found = []
    for hole in holes:
        dist = math.dist(here, hole[:2])
        angle = angle_diff(bearing(here, hole), camera)
        if not (VIEW_METRES[0] <= dist <= VIEW_METRES[1] and on_screen(dist, angle)):
            continue
        x0 = project_x(dist, angle)
        y0 = mound_y(dist, 0. if floor is None else hole[2] - floor)
        limit = X_NEAR if dist <= NEAR_METRES else X_FAR
        question = _question_near(image, x0, y0, limit, dist)
        if question is None or question[0] < QUESTION_MIN or not question[4]:
            continue
        _, qx, qy, scale, _ = question
        mx, my = qx + MOUND_FROM_QUESTION[0] * scale, qy + MOUND_FROM_QUESTION[1] * scale
        band = Y_NEAR if dist <= NEAR_METRES else Y_BAND
        residual = ((mx - x0) / limit) ** 2 + ((my - y0) / band) ** 2
        if residual > 1. or behind_player(qx, qy):
            continue
        found.append((residual, dist, hole, (qx, qy), mx))
    out = []
    for residual, dist, hole, question, mx in found:
        # The same question read for another hole: keep it only if this hole explains it twice as well
        rivals = [r for r, _, other, q, _ in found if other != hole and math.dist(q, question) <= STILL]
        if all(residual * 2. <= r for r in rivals):
            out.append((dist, hole, question, mx))
    return sorted(out)


def question_left(image, here, camera, hole, floor=None):
    """
    Whether the hole a run went for still shows its question mark, read on the frame after the run.

    Args:
        image: RGB screenshot
        here: (x, z) of the character
        camera: Camera bearing, degrees
        hole: (x, z, y) of the hole
        floor: Ground height under the character, None for the level of the hole

    Returns:
        bool | None: True on a question mark there, False on none where one would show clear of the character,
            None when it cannot tell: no frame, the hole off the view, or its question behind the character
    """
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return None
    dist = max(math.dist(here, hole[:2]), .5)
    angle = angle_diff(bearing(here, hole), camera)
    if dist > VIEW_METRES[1] or abs(angle) > 60.:
        return None
    x0 = project_x(dist, angle)
    y0 = mound_y(dist, 0. if floor is None else hole[2] - floor)
    question = _question_near(image, x0, y0, RECHECK_X, dist)
    if question is not None and question[0] >= RECHECK_MIN:
        return True
    scale = GLYPH_AT / (dist + 4.)
    qx, qy = x0 - MOUND_FROM_QUESTION[0] * scale, y0 - MOUND_FROM_QUESTION[1] * scale
    if not (0 <= qx < 1280 and 0 <= qy < 720):
        return None
    left, top, right, bottom = PLAYER_BOX
    reach = 40. * scale + 20.
    if left - reach <= qx <= right + reach and top - reach <= qy <= bottom + reach:
        return None
    return False


def screen_angle(x, dist):
    """
    Degrees right of the camera of a point `dist` metres away at screen column `x`, the inverse of `project_x`.

    It does not depend on the minimap cone, which was 0-12 deg off from one view to the next.
    """
    k = (x - 640.) / FOCAL
    # k = d sin a / (d cos a + 4)  =>  d sin a - k d cos a = 4 k
    r = dist * math.hypot(1., k)
    ratio = max(-1., min(1., 4. * k / r))
    return math.degrees(math.asin(ratio) + math.atan(k))
