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
from tasks.map.resource.const import CAMERA_FOCAL
from tasks.map.resource.resource import angle_diff, bearing

# Question glyph on the yellow ink channel: .88-.95 over a mole at night, .82-.89 in daylight
QUESTION_MIN = .8
# Its strokes are golden: (164-219, 141-169, 69-100) at night, at dusk and in daylight. Dark leaves at PL12056
# 19:15 matched the shape at .8 for 30 s in a row, their strokes were (54, 75, 41).
GOLDEN = dict(red=120, red_blue=50)
# The rim of an empty hole near her has the shape at .76-.79 for minutes, its strokes are (113-141, 113-127, 66-76). The
# large marks of twelve films are 171 and more in red, also those half under a button
GOLDEN_NEAR = 160
# The large ones are of holes beside her or between her and the camera, 2 m away: at 20268 12-28 moles came up seven
# times in one of them within 36 s. Their marks matched at .83-.91 with 2 to 2.35, under .8 with 1.7: nobody saw them
GLYPH_SCALES = (.65, .8, .9, 1., 1.1, 1.25, 1.45, 1.7, 2., 2.35, 2.75, 3.2, 3.75, 4.4)
# From this size on they are matched on a picture of half the size: a frame took 200 ms with them on the whole one,
# 134 ms before there were any
HALVED = 2.
# How far the size of a mark may be from one of them and still match
SIZE_STEP = 1.17
# The camera: metres behind her and over her feet, degrees it looks down, and how far to its right on the screen a mark
# floats from the middle of its hole. There are two of them, and nothing tells which one a round has. With the view 3
# degrees left of the cone of the minimap (CONE_OFFSET of GotoController) and the focal length of the world 118 marks of
# four films (12056 and 20267, 12-19 to 12-27) lie within 5 px in the column and 4 in the row of the first one, half of
# them, and nine of ten within 12 and 14; the films of 12055 12-16 and 20267 12-25 fit the second. Until 12-27 only the
# second was known: 70 px off at a hole 41 degrees to a side, whose mole nobody saw (20267 14:05:21, 14:05:27)
CAMERAS = (3.5, 2.45, 11., .32), (2.6, 1.8, 8., .24)
BEHIND = CAMERAS[0][0]
# Metres a mark floats over its hole
MARK_UP = 1.13
# How far a mark may be from there: degrees the view is off, metres her place and the ground under it and the hole are.
# On the films of 20267 marks far away were up to 40 px to a side and 17 rows off, those beside her 60 px and 45 rows.
# With .35 m of ground all marks of a simulated round were off when she stood .4 m lower than the map has it
VIEW_OFF, PLACE_OFF, GROUND_OFF = 2.5, .4, .5
# Holes the reading looks at
VIEW_METRES = (1.2, 10.)
# and the columns of the screen a mark can show in. Until 12-25 only holes up to 34 degrees off the view were read: of
# 328 frames of 12-16, all 32 further out were live moles, up to 56 degrees
VIEW_X = (30, 1250)
# The character stands here on the screen: a question mark behind it cannot be seen, golden ink on it is hers.
# 05:16 frames 119-128: a mole half hidden by her hair still showed its whole question mark above it.
PLAYER_BOX = (585, 290, 700, 570)
# A mark there has to be this near to the place of a hole, where 1 is the most: the 23 of a hole on eight films were
# within .33, the two others .8 and more
BESIDE_HER = .5
# The size of the glyph by the metres from the plane of the camera: 6.3 to 8.8 / them, more for one that just came up
GLYPH_AT = 7.6
# Sizes tried around that: the 129 readings matched at .74-1.5 times it (12056 07:02 1.70 at 2.7 m, 20505 07:24
# .65 at 4.6 m). A frame read about half as many glyphs.
SIZE_RANGE = (.7, 1.6)


def mark_at(dist, angle, rise=0., camera=CAMERAS[0]):
    """
    Where the question mark over a hole is on the screen. Until 12-26 row and size went by the metres from her, not from
    the camera behind her: of the marks to a side of her many fitted no hole or a wrong one (20267 15:26:58, that strike
    cost 2 points)

    Args:
        dist: Metres from her to the hole
        angle: Degrees it is to the right of the view
        rise: Metres the hole lies over her feet
        camera: One of CAMERAS

    Returns:
        tuple: Column, row, and metres before the plane of the camera: nothing is on the screen under 1
    """
    behind, high, down, right = camera
    turn, down = math.radians(angle), math.radians(down)
    ahead, below = dist * math.cos(turn) + behind, high - rise - MARK_UP
    depth = max(ahead * math.cos(down) + below * math.sin(down), .1)
    return (640 + CAMERA_FOCAL * (dist * math.sin(turn) + right) / depth,
            360 + CAMERA_FOCAL * (below * math.cos(down) - ahead * math.sin(down)) / depth, depth)


def on_screen(dist, angle, camera=CAMERAS[0]):
    """If the mark of a hole stands before the camera and between the sides of the screen"""
    x, _, depth = mark_at(dist, angle, camera=camera)
    return depth > 1. and VIEW_X[0] <= x <= VIEW_X[1]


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


def _half(channel):
    return cv2.resize(channel, (channel.shape[1] // 2, channel.shape[0] // 2), interpolation=cv2.INTER_AREA)


def readable(size):
    """If one of GLYPH_SCALES matches a mark of a size"""
    return any(1. / SIZE_STEP < scale / size < SIZE_STEP for scale in GLYPH_SCALES)


def _question_near(image, x0, y0, wide, high, size=None):
    """
    The question mark nearest in shape within `wide` px of a column and `high` of a row.

    Args:
        size: The size expected there, to try only those near to it; None for all

    Returns:
        tuple: (score, x, y, scale, golden) of its centre, or None outside the screen
    """
    sizes = _sizes(size)
    left, right, top, bottom = x0 - wide, x0 + wide, y0 - high, y0 + high
    pad = 30
    x1, y1 = max(0, int(left) - pad), max(0, int(top) - pad)
    x2, y2 = min(1280, int(right) + pad), min(720, int(bottom) + pad)
    if x2 - x1 < 2 * pad or y2 - y1 < 2 * pad:
        return None
    channel = ink(image[y1:y2, x1:x2])
    halved = None
    best = None
    for scale, glyph, strokes in sizes:
        h, w = glyph.shape
        if channel.shape[0] < h or channel.shape[1] < w:
            continue
        # Only centres inside the window around this hole
        u1, v1 = max(0, int(left) - x1 - w // 2), max(0, int(top) - y1 - h // 2)
        u2, v2 = int(right) - x1 - w // 2 + 1, int(bottom) - y1 - h // 2 + 1
        by = 1
        if scale >= HALVED:
            by = 2
            if halved is None:
                halved = _half(channel)
            scores = cv2.matchTemplate(halved, _half(glyph), cv2.TM_CCOEFF_NORMED)
        else:
            scores = cv2.matchTemplate(channel, glyph, cv2.TM_CCOEFF_NORMED)
        u1, v1 = -(-u1 // by), -(-v1 // by)
        scores = scores[v1:-(-v2 // by), u1:-(-u2 // by)]
        if scores.size == 0:
            continue
        _, score, _, (u, v) = cv2.minMaxLoc(scores)
        if best is None or score > best[0]:
            # An odd size may lie a pixel over the edge
            left_, top_ = min(x1 + (u1 + u) * by, 1280 - w), min(y1 + (v1 + v) * by, 720 - h)
            r, g, b = image[top_:top_ + h, left_:left_ + w][strokes].mean(axis=0)
            golden = r >= (GOLDEN['red'] if by == 1 else GOLDEN_NEAR) and r - b >= GOLDEN['red_blue'] and r >= g
            best = (float(score), left_ + w / 2., top_ + h / 2., scale, golden)
    return best


def visible_moles(image, here, camera, holes, floor=None):
    """
    Args:
        image: RGB screenshot
        here: (x, z) of the character
        camera: Bearing of the view, not of the cone of the minimap
        holes: (x, z, y) of the catalogue holes
        floor: Ground height under the character, None for the level of the holes

    Returns:
        list[tuple]: (metres, hole, (x, y) of its question mark) of each question mark that one hole explains better
            than any other, nearest first
    """
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return []
    places = [p for p in (_Place.of(here, camera, hole, floor) for hole in holes) if p is not None]
    out = []
    for place in places:
        if not VIEW_METRES[0] <= place.dist <= VIEW_METRES[1]:
            continue
        for spot in place.spots:
            if not VIEW_X[0] <= spot.x <= VIEW_X[1]:
                continue
            question = _question_near(image, spot.x, spot.y, spot.wide, spot.high, spot.size)
            if question is None or question[0] < QUESTION_MIN or not question[4]:
                continue
            _, x, y, scale, _ = question
            if _whose(places, x, y, scale) is place:
                out.append((place.dist, place.hole, (x, y)))
                break
    return sorted(out)


def _whose(places, x, y, scale):
    """
    The one hole that explains a question mark twice as well as all others, also those beside the screen

    Returns:
        _Place | None:
    """
    far = sorted(((place.far(x, y, scale), n) for n, place in enumerate(places)))
    most = BESIDE_HER if behind_player(x, y) else 1.
    if not far or far[0][0] > most or len(far) > 1 and far[1][0] < far[0][0] * 2.:
        return None
    return places[far[0][1]]


def holes_of(marks, here, camera, holes, floor=None):
    """visible_moles() for question marks (x, y, size) known otherwise"""
    places = [p for p in (_Place.of(here, camera, hole, floor) for hole in holes) if p is not None]
    found = ((_whose(places, *mark), mark) for mark in marks)
    return sorted((place.dist, place.hole, mark[:2]) for place, mark in found if place is not None
                  and VIEW_METRES[0] <= place.dist <= VIEW_METRES[1])


@dataclass(frozen=True)
class _Spot:
    """Where a question mark would be on the screen, and how big, with one of CAMERAS"""
    x: float
    y: float
    size: float

    @property
    def wide(self):
        aside = (self.x - 640.) / CAMERA_FOCAL
        return CAMERA_FOCAL * (math.radians(VIEW_OFF) * (1. + aside * aside) + PLACE_OFF * self.size / GLYPH_AT)

    @property
    def high(self):
        return 8. + CAMERA_FOCAL * GROUND_OFF * self.size / GLYPH_AT

    def far(self, x, y, scale):
        if not SIZE_RANGE[0] * .95 <= scale / self.size <= SIZE_RANGE[1] * 1.05:
            return math.inf
        return ((x - self.x) / self.wide) ** 2 + ((y - self.y) / self.high) ** 2


@dataclass(frozen=True)
class _Place:
    """A hole, and where the question mark over it would be with each of CAMERAS"""
    hole: tuple
    dist: float
    spots: tuple

    @classmethod
    def of(cls, here, camera, hole, floor):
        """
        Returns:
            _Place | None: None behind the camera
        """
        dist, angle = math.dist(here, hole[:2]), angle_diff(bearing(here, hole), camera)
        marks = [mark_at(dist, angle, 0. if floor is None else hole[2] - floor, c) for c in CAMERAS]
        spots = tuple(_Spot(x, y, GLYPH_AT / depth) for x, y, depth in marks if depth >= 1.)
        return cls(hole, dist, spots) if spots else None

    def far(self, x, y, scale):
        """How far a question mark is from where one of this hole would be: 1 is the most, inf one of another size"""
        return min(spot.far(x, y, scale) for spot in self.spots)


def screen_angle(x, dist):
    """
    Degrees right of the view of a hole `dist` metres away with its question mark at column `x`, the inverse of
    mark_at(): it tells the view better than the cone of the minimap, that is 0 to 12 degrees off.
    """
    behind, high, down, right = CAMERAS[0]
    down = math.radians(down)
    k = (x - 640.) / CAMERA_FOCAL
    # d sin a + right = k ((d cos a + behind) cos down + below sin down)
    aside, off = k * math.cos(down), k * (behind * math.cos(down) + (high - MARK_UP) * math.sin(down)) - right
    return math.degrees(math.asin(max(-1., min(1., off / (dist * math.hypot(1., aside))))) + math.atan(aside))
