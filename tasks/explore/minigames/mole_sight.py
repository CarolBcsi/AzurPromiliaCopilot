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
from dataclasses import dataclass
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
# Mound centre below a hole on level ground, by the metres it lies ahead of the camera: 346 at 7.03 m, 380 at 4.86 m,
# 390 at 4.52 m. A hole h metres above the character's floor shows h * FOCAL / depth pixels higher.
MOUND_Y = (248., 1160.)
# Screen columns of 9 verified moles from 4.5 to 9.4 m and -29 to +47 deg (12055 05:16, 00:08, 09:14, 20505 07:25)
# fit a focal length of 730 px (rms 33 px); the 940 px used before put a hole 29 deg off the axis 123 px too far
# out (12055 09:14, the left hole) and one at 47 deg 129 px (20505). The height term fits best at 700-940.
FOCAL = 730.
# Metres the camera hangs behind her
BEHIND = 4.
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
# The glyph scale of 46 readings from 1.3 to 9.6 m was about 7.6 / (d + 4), and of those to a side of her 7.6 / depth
GLYPH_AT = 7.6
# Sizes tried around that: the 129 readings matched at .74-1.5 times it (12056 07:02 1.70 at 2.7 m, 20505 07:24
# .65 at 4.6 m). A frame read about half as many glyphs.
SIZE_RANGE = (.7, 1.55)


def depth(dist, angle=0.):
    """
    Metres before the camera, that hangs 4 m behind her, of a point `dist` metres from her, `angle` degrees right of the
    view. Row and size of a mark go by it: until 12-26 they went by the metres from her, and of the marks to a side of
    her many fitted no hole or a wrong one (20267 15:26:58, that strike cost 2 points)
    """
    return dist * math.cos(math.radians(angle)) + BEHIND


def project_x(dist, angle, focal=FOCAL):
    """Screen column of a point `dist` metres away, `angle` degrees right of the camera."""
    return 640 + focal * dist * math.sin(math.radians(angle)) / depth(dist, angle)


def on_screen(dist, angle):
    """If a point stands before the camera and between the sides of the screen"""
    return depth(dist, angle) > 1. and VIEW_X[0] <= project_x(dist, angle) <= VIEW_X[1]


def mound_y(dist, rise=0., angle=0.):
    """Screen row of a mound `dist` metres away, its hole `rise` metres above the character's floor."""
    return MOUND_Y[0] + (MOUND_Y[1] - FOCAL * rise) / depth(dist, angle)


def glyph_size(dist, angle=0.):
    """Size of the question mark over a hole, the recorded one is 1"""
    return GLYPH_AT / depth(dist, angle)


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


def _sizes(size):
    """Glyph sizes to try where a mark of a size is expected, None for all of them."""
    glyphs = _glyphs()
    if size is None:
        return glyphs
    chosen = tuple(g for g in glyphs if SIZE_RANGE[0] * size <= g[0] <= SIZE_RANGE[1] * size)
    if chosen:
        return chosen
    nearest = min(GLYPH_SCALES, key=lambda scale: abs(scale - size))
    return tuple(g for g in glyphs if g[0] == nearest)


def _question_near(image, x0, y0, limit, size=None):
    """
    The question mark that would float over a mound at (x0, y0).

    Args:
        size: The size expected there, to try only those near to it; None for all

    Returns:
        tuple: (score, x, y, scale, golden) of its centre, or None outside the screen
    """
    sizes = _sizes(size)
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
    places = [p for p in (_Place.of(here, camera, hole, floor) for hole in holes) if p is not None]
    out = []
    for place in places:
        if not (VIEW_METRES[0] <= place.dist <= VIEW_METRES[1] and VIEW_X[0] <= place.x <= VIEW_X[1]):
            continue
        question = _question_near(image, place.x, place.y, place.limit, place.size)
        if question is None or question[0] < QUESTION_MIN or not question[4]:
            continue
        _, x, y, scale, _ = question
        far = place.far(x, y, scale)
        if far > 1. or behind_player(x, y):
            continue
        # Read for another hole too, also for one beside the screen: only if this one explains it twice as well
        if all(far * 2. <= other.far(x, y, scale) for other in places if other is not place):
            out.append((place.dist, place.hole, (x, y), x + MOUND_FROM_QUESTION[0] * scale))
    return sorted(out)


@dataclass(frozen=True)
class _Place:
    """Where the mound of a hole stands on the screen, and what a question mark over it looks like there"""
    hole: tuple
    dist: float
    x: float
    y: float
    size: float

    @classmethod
    def of(cls, here, camera, hole, floor):
        """
        Returns:
            _Place | None: None behind the camera
        """
        dist, angle = math.dist(here, hole[:2]), angle_diff(bearing(here, hole), camera)
        if depth(dist, angle) < 1.:
            return None
        return cls(hole, dist, project_x(dist, angle), mound_y(dist, 0. if floor is None else hole[2] - floor, angle),
                   glyph_size(dist, angle))

    @property
    def limit(self):
        return X_NEAR if self.dist <= NEAR_METRES else X_FAR

    def far(self, x, y, scale):
        """How far a question mark is from where one of this hole would be: 1 is the most, inf one of another size"""
        if not SIZE_RANGE[0] * .95 <= scale / self.size <= SIZE_RANGE[1] * 1.05:
            return math.inf
        dx, dy = x + MOUND_FROM_QUESTION[0] * scale - self.x, y + MOUND_FROM_QUESTION[1] * scale - self.y
        return (dx / self.limit) ** 2 + (dy / (Y_NEAR if self.dist <= NEAR_METRES else Y_BAND)) ** 2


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
