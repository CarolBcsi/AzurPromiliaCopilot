"""PL12055: two independently located holes can guide the first step from the sign, never a strike."""
import math
from dataclasses import dataclass

import cv2
import numpy as np

from assets.explore.mole.asset import MG_MOLE_MOUND, MG_MOLE_QUESTION, MG_MOLE_SHADED_RING
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _floor
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff, bearing


@dataclass(frozen=True)
class _Pair:
    point: tuple
    other: tuple
    centres: tuple
    sample: np.ndarray
    source: str = 'shade'

    def follows(self, earlier):
        if (not isinstance(earlier, _Pair) or self.source != earlier.source
                or (earlier.point, earlier.other) != (self.point, self.other)
                or any(math.dist(a, b) > 5. for a, b in zip(self.centres, earlier.centres))):
            return False
        diff = cv2.absdiff(earlier.sample, self.sample).max(axis=2)
        if self.source == 'exposed':
            # Both the question mark and the body must move in their own
            # crops. A moving sleeve elsewhere does not confirm a sighting.
            return (np.count_nonzero(diff[4:23, 30:54] > 28) >= 18
                    and np.count_nonzero(diff[24:54, 9:42] > 28) >= 32)
        return np.count_nonzero(diff > 20) >= 8


def _rim_mask(image):
    # Sun and shadow change the luma of the whole plaza, but the three
    # pale marks along each empty rim keep their relative positions.
    _, saturation, value = cv2.split(cv2.cvtColor(image, cv2.COLOR_RGB2HSV))
    return ((value > 180) & (saturation < 50)).astype(np.uint8)


def _empty_pair(image):
    template = get_button(MG_MOLE_SHADED_RING).templates[0]
    symbol = _rim_mask(template.image)
    if symbol.shape != (42, 89):
        return None
    region = _rim_mask(image[327:424, 283:980])
    scores = cv2.matchTemplate(region, symbol, cv2.TM_CCOEFF_NORMED)
    peaks = (scores >= .71) & (scores == cv2.dilate(scores, np.ones((9, 13), np.uint8)))
    if peaks.sum() != 2 or scores.max() < .78:
        return None
    left, right = sorted((int(x) + 327, int(y) + 348) for y, x in zip(*np.where(peaks)))
    if not (left[0] < 640 < right[0] and 245 <= right[0] - left[0] <= 310 and abs(left[1] - right[1]) <= 5):
        return None
    # The left rim stayed visible while the centre went dark at 07:05:53.
    # The right-hand hole is the only one this view may approach.
    for (x, y), minimum in ((left, .33), (right, .79)):
        tile = image[y-21:y+21, x-44:x+45]
        core = cv2.cvtColor(tile[10:30, 24:63], cv2.COLOR_RGB2GRAY)
        if not (80 <= _rim_mask(tile).sum() <= 165 and 83 <= core.mean() <= 125 and core.std() >= 18.):
            return None
        score = cv2.matchTemplate(core, template.image_luma[10:30, 24:63], cv2.TM_CCOEFF_NORMED)
        if score[0, 0] < minimum:
            return None
    return left, right


def _sunlit_exposure(image, left):
    """12:23: the nearest mound hides its own rim. Use the other rim and the moving gold glyph."""
    from tasks.explore.minigames.mole_garden import _ink, _match

    if math.dist(left, (432, 378)) > 4.:
        return None
    glyph = get_button(MG_MOLE_QUESTION).templates[-1].image
    if glyph.shape != (22, 20, 3) or get_button(MG_MOLE_MOUND).templates[-1].image.shape != (41, 46, 3):
        return None
    patch = image[285:332, 716:765]
    symbol = cv2.resize(_ink(glyph), None, fx=1.5, fy=1.5)
    _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(_ink(patch), symbol, cv2.TM_CCOEFF_NORMED))
    if score < .85:
        return None
    h, w = symbol.shape
    red, green, blue = cv2.split(patch[y:y+h, x:x+w].astype(np.int16))
    gold = (red > 170) & (green > 120) & (red - green > 15) & (green - blue > 32) & (red - blue > 63)
    ink = symbol > 65
    if not (ink.any() and not ink.all() and gold[ink].mean() >= .92 and gold[~ink].mean() <= .75):
        return None
    qx, qy = 716 + x + w // 2, 285 + y + h // 2
    centre = qx - 28, qy + 52
    # At 1.45–1.55x the 46 px sunlit stamp matches the ordinary 71 px stamp.
    a = _match(image, centre, -1, 1.45, (0., 0., 1., 1.), None, .76)
    b = _match(image, centre, -1, 1.55, (0., 0., 1., 1.), (0, 1), .84)
    if not a or not b or math.dist(a, b) > 6 or not (25 <= qx - a[0] <= 33 and 48 <= a[1] - qy <= 54):
        return None
    # The exposed body bobs 22 px above the rim. Use both horizontal
    # measurements to locate its base for the independent projection.
    return round((a[0] + qx - 26) / 2), a[1] + 22


def _sunlit_pair(image):
    template = get_button(MG_MOLE_SHADED_RING).templates[0].image
    if template.shape != (42, 89, 3):
        return None

    def pale(rgb):
        _, s, v = cv2.split(cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV))
        return ((s < 55) & (v > 170)).astype(np.float32)

    def smooth(mask):
        # Match both crops on the same integral intensity scale. The
        # Gaussian tails are tiny on the otherwise flat, empty grass.
        return cv2.convertScaleAbs(cv2.GaussianBlur(mask, (7, 7), 1.2), alpha=255.)

    def third(tile, offset):
        mask = pale(tile)
        _, u = np.where(mask[28:38, 55:84])
        return 75 <= mask.sum() <= 180 and 8 <= len(u) <= 52 and abs(u.mean() + 11 - offset) <= 3.

    def centre_of(x, y):
        return int(x) + 283 - 56 + 44, int(y) + 327 + 21

    # In full sun the upper two beads remain fixed but the lower one
    # falls 16 px right of the left rim's centre, 32 px on the right.
    symbol = smooth(pale(template))[:26, 56:]
    scores = cv2.matchTemplate(smooth(pale(image[327:424, 283:980])), symbol, cv2.TM_CCOEFF_NORMED)
    maxima = scores == cv2.dilate(scores, np.ones((9, 13), np.uint8))
    peaks = (scores >= .89) & maxima
    if peaks.sum() != 2 or scores.max() < .93:
        # A visible mound needs a separate pair of fresh observations.
        # Do not mix this branch with an empty ring seen one frame ago.
        if np.count_nonzero((scores >= .85) & maxima) != 1:
            return None
        left = centre_of(*cv2.minMaxLoc(scores)[3])
        x, y = left
        if not third(image[y-21:y+21, x-44:x+45], 16):
            return None
        right = _sunlit_exposure(image, left)
        return ((left, right), 'exposed') if right else None
    left, right = sorted(centre_of(x, y) for y, x in zip(*np.where(peaks)))
    if not (left[0] < 640 < right[0] and 270 <= right[0] - left[0] <= 295 and 1 <= right[1] - left[1] <= 5):
        return None
    for (x, y), offset in ((left, 16), (right, 32)):
        tile = image[y-21:y+21, x-44:x+45]
        if not third(tile, offset):
            return None
        # The top lip, shadow and front edge must all be visible. The
        # mound darkens the lip even if it leaves the beads untouched.
        centre = cv2.cvtColor(tile[:40, 28:58], cv2.COLOR_RGB2GRAY)
        back, mid, front = (centre[i:j].mean() for i, j in ((0, 10), (24, 30), (35, 40)))
        if not (150 <= back <= 190 and 74 <= mid <= 110 and back - mid >= 55 and front - mid >= 24
                and 118 <= centre[15:20].mean() <= 155 and centre.std() >= 26):
            return None
    return (left, right), 'sunlit'


def _projected_hole(fix, holes, centre):
    """Invert the front-ring projection using the same focal length and 4 m camera setback."""
    x, y = centre
    ray = math.atan2(x - 640., 940.)
    fits = []
    for point in holes:
        distance = math.dist(fix.position, point[:2])
        if not 5.5 <= distance <= 8. or abs(263. + 1160. / (distance + 4.) - y) > 8.:
            continue
        angle = math.degrees(ray + math.asin(4. * math.sin(ray) / distance))
        camera = bearing(fix.position, point) - angle
        if abs(angle) < 30. and abs(angle_diff(camera, fix.camera)) <= 6.:
            fits.append((point, camera))
    return fits[0] if len(fits) == 1 else None


def paired_rings(ui, spec, fix, holes):
    """Called after the ordinary HUD, zero score and field protections, on the initial view only."""
    image = ui.device.image
    if (spec.id != 12055 or spec.plane != 100000 or game_lang() != 'cn'
            or getattr(ui, '_mole_sign_read', None) != spec.id or spec != minigame_spec(12055)
            or getattr(image, 'shape', None) != (720, 1280, 3) or not getattr(fix, 'local', False)
            or fix.plane != spec.plane or fix.position is None or fix.camera is None
            or not (fix.similarity >= .68 and fix.inlier >= .42 and math.isfinite(fix.camera))
            or not math.dist(fix.position, (-215.57, -575.68)) <= .55
            or list(holes) != [spec.object_world_pos(o) for o in spec.objects_by_spawner(6040770)]):
        return None
    pair = _empty_pair(image)
    source = 'shade'
    if not pair:
        found = _sunlit_pair(image)
        if not found:
            return None
        pair, source = found
    left, right = (_projected_hole(fix, holes, centre) for centre in pair)
    if not left or not right or left[0] == right[0] or abs(angle_diff(left[1], right[1])) > 2.:
        return None
    point = right[0]
    distance = math.dist(fix.position, point[:2])
    if (any(math.dist(fix.position, h[:2]) <= distance + .15 for h in holes if h != point)
            or not ui._has_nav_context() or ui.is_field_locked_on() or ui.is_auto_fighting() or ui.is_combo()
            or not ui.is_hp_bar() or not .98 <= ui.hp_ratio() <= 1.):
        return None
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.vertex_y is None or mesh.tags is None:
        return None
    start = fix.position
    end = tuple(a + (b - a) * 1.9 / distance for a, b in zip(start, point[:2]))
    line = walk.line(start, end)
    if (line.water or line.steep or line.is_blocked or ui.nav_gate_at(spec.plane, start)
            or ui.nav_gate_at(spec.plane, end) or not ui.nav_flight_clear_of_gates(spec.plane, start, end)):
        return None
    floor = _floor(mesh, start)
    last = _floor(mesh, end)
    if floor is None or last is None or not max(abs(floor - point[2]), abs(last - point[2])) <= .8:
        return None
    # The caller also checks the entire walking strip with _level_walk,
    # including both sides and an extra half metre of coast.
    sample = image[281:391:2, 658:778:2] if source == 'exposed' else image[120:540:8, 240:1060:8]
    return _Pair(point, left[0], pair, sample.copy(), source)
