"""Two independently located holes can guide a short walk, never a strike."""
import math
from dataclasses import dataclass

import cv2
import numpy as np

from assets.explore.mole.asset import MG_MOLE_MOUND, MG_MOLE_QUESTION, MG_MOLE_RING, MG_MOLE_SHADED_RING
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.explore.minigames.cage_route import _floor
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.mole_plaza import east_sign_view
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
        if self.source == 'east_exposed':
            # At the angled view the question moves by as little as a pixel.
            # Compare the glyph and body at full resolution, excluding the gap.
            return (np.count_nonzero(diff[:33, 45:] > 28) >= 48
                    and np.count_nonzero(diff[40:, :65] > 28) >= 80)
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


def _gold_question(image, x0, y0, scale, minimum):
    from tasks.explore.minigames.mole_garden import _ink

    glyph = get_button(MG_MOLE_QUESTION).templates[-1].image
    if glyph.shape != (22, 20, 3) or get_button(MG_MOLE_MOUND).templates[-1].image.shape != (41, 46, 3):
        return None
    patch = image[y0:y0+47, x0:x0+49]
    symbol = cv2.resize(_ink(glyph), None, fx=scale, fy=scale)
    _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(_ink(patch), symbol, cv2.TM_CCOEFF_NORMED))
    if score < minimum:
        return None
    h, w = symbol.shape
    red, green, blue = cv2.split(patch[y:y+h, x:x+w].astype(np.int16))
    gold = (red > 170) & (green > 120) & (red - green > 15) & (green - blue > 32) & (red - blue > 63)
    ink = symbol > 65
    if not (ink.any() and not ink.all() and gold[ink].mean() >= .92 and gold[~ink].mean() <= .75):
        return None
    return x0 + x + w // 2, y0 + y + h // 2


def _sunlit_exposure(image, left):
    """12:23: the nearest mound hides its own rim. Use the other rim and the moving gold glyph."""
    from tasks.explore.minigames.mole_garden import _match

    if math.dist(left, (432, 378)) > 4.:
        return None
    question = _gold_question(image, 716, 285, 1.5, .85)
    if not question:
        return None
    qx, qy = question
    centre = qx - 28, qy + 52
    # At 1.45–1.55x the 46 px sunlit stamp matches the ordinary 71 px stamp.
    a = _match(image, centre, -1, 1.45, (0., 0., 1., 1.), None, .76)
    b = _match(image, centre, -1, 1.55, (0., 0., 1., 1.), (0, 1), .84)
    if not a or not b or math.dist(a, b) > 6 or not (25 <= qx - a[0] <= 33 and 48 <= a[1] - qy <= 54):
        return None
    # The exposed body bobs 22 px above the rim. Use both horizontal
    # measurements to locate its base for the independent projection.
    return round((a[0] + qx - 26) / 2), a[1] + 22


def _east_exposure(image, distance):
    """03:14: face the two front holes at 351.5 degrees from the east side of the sign."""
    from tasks.explore.minigames.mole_garden import _match

    # The depth model predicts a multiple of the 71 px front view.
    # A 1.45x match of the 46 px sunlit crop is only 0.94x in those units.
    # Fit the sunlit template at the projected width of the nearest hole.
    templates = get_button(MG_MOLE_MOUND).templates
    width = templates[0].image.shape[1] * 10.4 / (distance + 4.)
    scale = round(width / templates[-1].image.shape[1] * 20.) / 20.
    if not 1.45 <= scale <= 1.55:
        return None
    question = _gold_question(image, 802, 281, scale, .80)
    if not question:
        return None
    qx, qy = question
    centre = qx - 30, qy + 52
    # As the body turns, the right outline shifts left while the two
    # coloured shoulders stay together. The sand itself matches the luma
    # of the mark for a frame before any gold strokes appear.
    edge = _match(image, centre, -1, scale, (.45, 0., 1., 1.), None, .76)
    right = _match(image, centre, -1, scale, (.35, .35, 1., 1.), (0, 1), .84)
    left = _match(image, centre, -1, scale, (.15, .25, .7, 1.), (1, 2), .80)
    if (not edge or not right or not left or math.dist(left, right) > 4.
            or not -2 <= right[0] - edge[0] <= 11 or abs(right[1] - edge[1]) > 3):
        return None
    x, y = round((edge[0] + right[0]) / 2), edge[1]
    if not (26 <= qx - x <= 35 and 47 <= y - qy <= 56):
        return None
    return x, y + 22


def _pale(rgb):
    _, s, v = cv2.split(cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV))
    return ((s < 55) & (v > 170)).astype(np.float32)


def _smooth(mask):
    # Match both crops on the same integral intensity scale. The
    # Gaussian tails are tiny on the otherwise flat, empty grass.
    return cv2.convertScaleAbs(cv2.GaussianBlur(mask, (7, 7), 1.2), alpha=255.)


def _sunlit_pair(image, east_distance=None):
    template = get_button(MG_MOLE_SHADED_RING).templates[0].image
    if template.shape != (42, 89, 3):
        return None

    def third(tile, offset):
        mask = _pale(tile)
        _, u = np.where(mask[28:38, 55:84])
        return 75 <= mask.sum() <= 180 and 8 <= len(u) <= 52 and abs(u.mean() + 11 - offset) <= 3.

    def centre_of(x, y):
        return int(x) + 283 - 56 + 44, int(y) + 327 + 21

    def empty(tile):
        # A mound can leave all the beads visible. Check the back lip,
        # inner shadow and front edge of the neighbouring hole as well.
        centre = cv2.cvtColor(tile[:40, 28:58], cv2.COLOR_RGB2GRAY)
        back, mid, front = (centre[i:j].mean() for i, j in ((0, 10), (24, 30), (35, 40)))
        return (150 <= back <= 190 and 74 <= mid <= 110 and back - mid >= 55 and front - mid >= 24
                and 118 <= centre[15:20].mean() <= 155 and centre.std() >= 26)

    # In full sun the upper two beads remain fixed but the lower one
    # falls 16 px right of the left rim's centre, 32 px on the right.
    symbol = _smooth(_pale(template))[:26, 56:]
    scores = cv2.matchTemplate(_smooth(_pale(image[327:424, 283:980])), symbol, cv2.TM_CCOEFF_NORMED)
    maxima = scores == cv2.dilate(scores, np.ones((9, 13), np.uint8))
    peaks = (scores >= .89) & maxima
    if east_distance is not None or peaks.sum() != 2 or scores.max() < .93:
        # A visible mound needs a separate pair of fresh observations.
        # Do not mix this branch with an empty ring seen one frame ago.
        if np.count_nonzero((scores >= .85) & maxima) != 1:
            return None
        left = centre_of(*cv2.minMaxLoc(scores)[3])
        x, y = left
        tile = image[y-21:y+21, x-44:x+45]
        if not third(tile, 16):
            return None
        if east_distance is not None:
            if math.dist(left, (516, 367)) > 4. or scores.max() < .89 or not empty(tile):
                return None
            right = _east_exposure(image, east_distance)
            return ((left, right), 'east_exposed') if right and math.dist(right, (797, 379)) <= 5. else None
        right = _sunlit_exposure(image, left)
        return ((left, right), 'exposed') if right else None
    left, right = sorted(centre_of(x, y) for y, x in zip(*np.where(peaks)))
    if not (left[0] < 640 < right[0] and 270 <= right[0] - left[0] <= 295 and 1 <= right[1] - left[1] <= 5):
        return None
    for (x, y), offset in ((left, 16), (right, 32)):
        tile = image[y-21:y+21, x-44:x+45]
        if not third(tile, offset) or not empty(tile):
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
            or list(holes) != [spec.object_world_pos(o) for o in spec.objects_by_spawner(6040770)]):
        return None
    # 01:52 and 03:14: two views from the east side of the sign, over
    # .6 m from the original stance. At 359° both rims must be empty.
    # At 351.5° require one empty rim and a moving mound at the other.
    east = math.dist(fix.position, (-215.57, -575.68)) > .55
    if east_sign_view(fix, 351.5, 1.5):
        nearest = min(math.dist(fix.position, p[:2]) for p in holes)
        found = _sunlit_pair(image, east_distance=nearest)
        if not found:
            return None
        pair, source = found
    else:
        if east and not east_sign_view(fix, 359., 2.):
            return None
        pair = _empty_pair(image)
        source = 'east' if east else 'shade'
        if east and (not pair or math.dist(pair[0], (390, 375)) > 4.
                     or math.dist(pair[1], (676, 375)) > 4. or abs(pair[0][1] - pair[1][1]) > 2):
            return None
    if not pair:
        found = _sunlit_pair(image)
        if not found:
            return None
        pair, source = found
    left, right = (_projected_hole(fix, holes, centre) for centre in pair)
    if not left or not right or left[0] == right[0] or abs(angle_diff(left[1], right[1])) > 2.:
        return None
    if east and (left[0] != (-217.49, -569.23, 138.841) or right[0] != (-214.27, -569.38, 138.827)
                 or abs(angle_diff(left[1], right[1])) > 1.25):
        return None
    point = right[0]
    distance = math.dist(fix.position, point[:2])
    if any(math.dist(fix.position, h[:2]) <= distance + .15 for h in holes if h != point):
        return None
    return _safe_pair(ui, spec, fix, point, left[0], pair, source)


def _safe_pair(ui, spec, fix, point, other, pair, source):
    if (not ui._has_nav_context() or ui.is_field_locked_on() or ui.is_auto_fighting() or ui.is_combo()
            or not ui.is_hp_bar() or not .98 <= ui.hp_ratio() <= 1.):
        return None
    walk = ui.nav_walk(spec.plane)
    mesh = getattr(walk, 'mesh', None)
    if mesh is None or mesh.vertex_y is None or mesh.tags is None:
        return None
    start = fix.position
    distance = math.dist(start, point[:2])
    metres = min(1.9, distance - 2.1)
    end = tuple(a + (b - a) * metres / distance for a, b in zip(start, point[:2]))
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
    image = ui.device.image
    if source == 'east_exposed':
        sample = image[289:389, 764:844]
    elif source == 'exposed':
        sample = image[281:391:2, 658:778:2]
    else:
        sample = image[120:540:8, 240:1060:8]
    return _Pair(point, other, pair, sample.copy(), source)


def _rim_centre(image, template, projection, nearest):
    """Locate two pale beads at the scale of a particular hole, independently of the ground colour."""
    x, y, distance = projection
    scale = (7.66 + 4.) / (distance + 4.)
    symbol = cv2.resize(_smooth(_pale(template.image))[:18, 48:], None, fx=scale, fy=scale)
    region = _smooth(_pale(image[y-48:y+48, x-40:x+100]))
    scores = cv2.matchTemplate(region, symbol, cv2.TM_CCOEFF_NORMED)
    peaks = (scores >= .86) & (scores == cv2.dilate(scores, np.ones((9, 13), np.uint8)))
    if peaks.sum() != 1 or scores.max() < .90:
        return None
    u, v = cv2.minMaxLoc(scores)[3]
    dx, dy = round(u - 40 - 8 * scale), round(v - 48 + 13 * scale)
    if abs(dx) > 24 or abs(dy) > 13:
        return None
    cx, cy = x + dx, y + dy
    if nearest:
        # At 4.66 m on PL12055 the avatar hid the left half, while
        # the right lip, shadow and front edge remained visible.
        tile = cv2.resize(template.image_luma, None, fx=scale, fy=scale)
        h, w = tile.shape
        cut = round(.46 * w)
        x0, y0 = cx - w // 2, cy - h // 2
        gray = cv2.cvtColor(image[y0-3:y0+h+3, x0+cut-3:x0+w+3], cv2.COLOR_RGB2GRAY)
        if cv2.matchTemplate(gray, tile[:, cut:], cv2.TM_CCOEFF_NORMED).max() < .86:
            return None
    return cx, cy


def following_rings(ui, spec, fix, holes, start, point):
    """After a measured step, verify the obscured front lip against a separate, farther ring."""
    from tasks.explore.minigames.mole import _project_x

    image = ui.device.image
    if (game_lang() != 'cn' or getattr(ui, '_mole_sign_read', None) != spec.id
            or spec != minigame_spec(spec.id) or spec.type != 24
            or getattr(image, 'shape', None) != (720, 1280, 3) or not getattr(fix, 'local', False)
            or getattr(fix, 'plane', None) != spec.plane or fix.position is None or fix.camera is None
            or not (fix.similarity >= .68 and fix.inlier >= .42 and math.isfinite(fix.camera))
            or point not in holes
            or list(holes) != [spec.object_world_pos(o) for o in spec.objects_by_spawner(6040770)]):
        return None
    signs = spec.objects_by_spawner(6040761)
    gap = math.dist(fix.position, point[:2])
    advance = math.dist(start, point[:2]) - gap
    if (len(signs) != 1 or not math.dist(start, spec.object_world_pos(signs[0])[:2]) <= 2.
            or not 2.65 <= gap <= 6.7 or not 1.1 <= advance <= 4.5 or math.dist(start, fix.position) > advance + .3
            or any(math.dist(fix.position, h[:2]) < gap + .45 for h in holes if h != point)):
        return None
    template = get_button(MG_MOLE_RING).templates[0]
    if template.image_luma.shape != (26, 80):
        return None
    # The separation of the two rims after stepping corresponds to a
    # 640 px focal length. Both must fit the same camera and ground layer.
    projections = {}
    for hole in holes:
        distance = math.dist(fix.position, hole[:2])
        angle = angle_diff(bearing(fix.position, hole), fix.camera)
        if abs(angle) < 38.:
            x = round(_project_x(distance, angle, 640.))
            y = round(263. + 1160. / (distance + 4.))
            projections[hole] = (x, y, distance)

    def locate(hole):
        if hole not in projections or abs(hole[2] - point[2]) > .3:
            return None
        x, y, distance = projections[hole]
        if not (280 <= x <= 925 and distance <= 8. and abs(angle_diff(bearing(fix.position, hole), fix.camera)) < 30.):
            return None
        centre = _rim_centre(image, template, projections[hole], hole == point)
        if centre is None:
            return None
        for candidate, (u, v, _) in projections.items():
            if candidate != hole and abs(u - centre[0]) < 65 and abs(v - centre[1]) < 32:
                return None
        return centre

    front = locate(point)
    if not front:
        return None
    x, y, _ = projections[point]
    matches = []
    for other, (u, v, _) in projections.items():
        if abs(u - x) < 150:
            continue
        centre = locate(other)
        if (centre and abs(front[0] - centre[0] - (x - u)) <= 12
                and abs(front[1] - centre[1] - (y - v)) <= 6):
            matches.append((other, centre))
    if len(matches) != 1:
        return None
    other, centre = matches[0]
    return _safe_pair(ui, spec, fix, point, other, (front, centre), 'follow')
