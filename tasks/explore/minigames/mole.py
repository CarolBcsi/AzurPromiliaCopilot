"""T24 阻止捣乱的地息灵. Only an exposed mole at a known hole can be a target."""
import math
import re
import time

import cv2
import numpy as np
from alasio.base.exception import GameStuckError
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from assets.explore.asset import (
    MG_CHALLENGE_CHECK,
    MG_CLOUD_RESULT_EXIT,
    MG_EXIT,
    MG_LINK_RESULT_HEADER,
    MG_SUBMAP_CHALLENGE_CHECK,
)
from assets.explore.mole.asset import (
    MG_MOLE_GOAL,
    MG_MOLE_MEADOW_MOUND,
    MG_MOLE_MOUND,
    MG_MOLE_QUESTION,
    MG_MOLE_RING,
    MG_MOLE_SHADED_RING,
    MG_MOLE_TIMER,
    MG_MOLE_UNLOCKED,
)
from module.base.button import ClickButton, get_button
from module.base.lang import game_lang
from module.ocr.ocr import DigitCounter, Ocr
from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames.camps import _close_plate
from tasks.explore.minigames.cloud_readings import StableDigits
from tasks.map.control.joystick import walk_pulse
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.world.world import FAILED, SKIP


class MoleCounter(DigitCounter):
    def format_result(self, result):
        # MG_MOLE_TIMER already matched the slash. PL12055 and PL12056
        # read the two panel edges as "11" in 001110 and 001115.
        if game_lang() == 'cn':
            # PL20016: the translucent slash in 00/08 read as 1 in
            # the evening and 11 in daylight. Keep both digits on each side.
            match = re.fullmatch(r'([0-9]{2})(?:11(08|10|15)|1(08|10))', result.replace(' ', ''))
            if match:
                current, total = int(match[1]), int(match[2] or match[3])
                if current <= total:
                    return current, total - current, total
        return super().format_result(result)


# The left objective is translucent. PL12055 had a villager behind it, making
# 0/10 read as 0110 or 0/-10. The opaque centre counter showed 00/10 throughout.
OCR_MOLE_GOAL = MoleCounter((566, 111, 710, 152), name='OCR_MOLE_GOAL')
OCR_MOLE_CLOCK = Ocr((564, 36, 717, 75), name='OCR_MOLE_CLOCK')
_Y, _X = np.ogrid[-30:30, -30:30]
_R2 = _X * _X + _Y * _Y
_RIM = (26**2 <= _R2) & (_R2 <= 28**2)
_FILL = (20**2 <= _R2) & (_R2 <= 23**2)


class _MoleScore(StableDigits):
    """Compare both opaque panels. Only reuse a twice-read, unchanged score between strikes."""

    def _marks(self, image):
        if getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8:
            return None
        # Ignore the separator, which shows the moving world through its background.
        digits = np.hstack((image[111:152, 566:625], image[111:152, 652:711])).min(axis=2)
        strokes = cv2.inRange(digits, 0, 150)
        for side in (slice(None, 59), slice(59, None)):
            if digits[:, side].std() < 45. or not 320 <= cv2.countNonZero(strokes[:, side]) <= 1000:
                return None
        return digits, strokes

    def current(self, image, now, score, goal, attempted):
        if attempted or game_lang() != 'cn':
            self.clear()
            return OCR_MOLE_GOAL.ocr_single_line(image)
        result = self.read(image, now, lambda: OCR_MOLE_GOAL.ocr_single_line(image))
        if result != (score, goal - score, goal):
            # Invalid reads and a potential point always need a fresh confirmation.
            self.clear()
        return result


def _sunlit_targets(gray):
    """PL12055 09:43: sand and the question mark merge into one large gold region.

    Start at the exposed mound and confirm its question mark at the same scale.
    The space between them and the direction of the offset are part of the match.
    """
    question = get_button(MG_MOLE_QUESTION).templates[-1].image_luma
    mound = get_button(MG_MOLE_MOUND).templates[-1].image_luma
    candidates = []
    for scale in (.8, 1., 1.2, 1.45, 1.7):
        body = cv2.resize(mound, None, fx=scale, fy=scale)
        symbol = cv2.resize(question, None, fx=scale, fy=scale)
        h, w = body.shape
        scores = cv2.matchTemplate(gray[266:533, 236:1060], body, cv2.TM_CCOEFF_NORMED)
        peaks = (scores >= .79) & (scores == cv2.dilate(scores, np.ones((25, 25), np.uint8)))
        for y, x in zip(*np.where(peaks)):
            cx, cy = int(x + 236 + w // 2), int(y + 266 + h // 2)
            roi = gray[cy-round(scale*50):cy-round(scale*14), cx+round(scale):cx+round(scale*41)]
            confidence = float(cv2.matchTemplate(roi, symbol, cv2.TM_CCOEFF_NORMED).max())
            if confidence >= .68:
                candidates.append((float(scores[y, x]) + confidence, cx, cy, scale))
    out = []
    for _, x, y, scale in sorted(candidates, reverse=True):
        if not any(math.dist((x, y), v[:2]) < 22 for v in out):
            out.append((x, y, scale))
    return out


def mole_targets(image):
    """Localise the moving gold question mark, then verify the earth mound directly below.

    PL12055 has both a live target and a sprouting leafy decoy in the same frame.
    The question mark and the mound scale together with distance from the camera.
    """
    if getattr(image, 'shape', ()) != (720, 1280, 3):
        return []
    red, green, blue = cv2.split(image[200:470, 235:1020].astype(np.int16))
    gold = ((red > 170) & (green > 120) & (red - green > 15) & (green - blue > 32) & (red - blue > 63))
    mask = cv2.morphologyEx(gold.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    if len(stats) > 1 and stats[1:, cv2.CC_STAT_AREA].max() > 5000:
        bright = _sunlit_targets(gray)
        if bright:
            return bright
    out = []
    for x, y, w, h, area in stats[1:].tolist():
        if not (10 <= w <= 62 and 8 <= h <= 60 and abs(w - h) <= w * .42 and area >= .12 * w * h):
            continue
        cx, cy = x + 235 + w // 2, y + 200 + h // 2
        # On the far edge of the plaza the glow shrinks to the 13x10 px
        # head of the question mark. The dot no longer joins it in the mask.
        scales = [(w + h) / 50.]
        if w <= 21 and h <= 20:
            scales.extend((w / 20., w / 17., w / 23.))
        best = None
        for scale in scales:
            crop = gray[cy - round(scale * 24):cy + round(scale * 98),
                        cx - round(scale * 72):cx + round(scale * 34)]
            sample = cv2.resize(crop, (106, 122), interpolation=cv2.INTER_LINEAR)
            question = max(cv2.matchTemplate(sample[:50, 46:], t.image_luma, cv2.TM_CCOEFF_NORMED).max()
                           for t in get_button(MG_MOLE_QUESTION).templates[:-1])
            if question < .68:
                continue
            for template in get_button(MG_MOLE_MOUND).templates[:-1]:
                match = cv2.matchTemplate(sample[26:], template.image_luma, cv2.TM_CCOEFF_NORMED)
                _, similarity, _, (mx, my) = cv2.minMaxLoc(match)
                if similarity >= .75 and (best is None or question + similarity > best[0]):
                    best = (question + similarity, round(cx + (mx - 37) * scale),
                            round(cy + (my + 33) * scale), scale)
        if best:
            out.append(best[1:])
    return out


def _project_x(dist, angle, focal=940.):
    a = math.radians(angle)
    return 640 + focal * dist * math.sin(a) / (dist * math.cos(a) + 4)


def _meadow_target(image):
    """PL12056: the lit mound and grass merge in the gold mask at the closest hole."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return None
    mound = get_button(MG_MOLE_MEADOW_MOUND).match(image)
    if not mound:
        return None
    left, top, right, bottom = mound.area
    x, y = (left + right) // 2, (top + bottom) // 2
    # The question bobbed 26–43px above and 39–46px right of the mound.
    # Require both its shape and the gold ink, independently of the body.
    patch = image[y-68:y-1, x+8:x+80]
    gray = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)
    symbol = get_button(MG_MOLE_QUESTION).templates[1].image_luma
    for scale in (1.1, 1.2, 1.4, 1.5):
        tile = cv2.resize(symbol, None, fx=scale, fy=scale)
        _, score, _, (u, v) = cv2.minMaxLoc(cv2.matchTemplate(gray, tile, cv2.TM_CCOEFF_NORMED))
        h, w = tile.shape
        if score < .74 or not (32 <= u + w // 2 + 8 <= 53 and 21 <= 68 - v - h // 2 <= 48):
            continue
        r, g, b = cv2.split(patch[v:v+h, u:u+w].astype(np.int16))
        gold = (r > 170) & (g > 120) & (r - g > 15) & (g - b > 32) & (r - b > 63)
        if .16 <= gold.mean() <= .42:
            # The close view was measured at 2.49m. The symbol bobs and
            # changes size in place, so use the fixed body scale for depth.
            return x, y, 1.6
    return None


def _side_projection(x, dist, angle, focal, rx, projection, spec):
    """Check a distant approach, never identify a target within striking range."""
    if not 5.5 <= dist <= 8. or abs(angle) >= 30.:
        return False
    predicted = _project_x(dist, angle, focal)
    if abs(x - predicted) < 45.:
        return True
    # 09:43 PL12055: a 0.5° change in cone reading moved the one-ring
    # residual from 38 to 45.4px. Across six views the separation between
    # the exposed mound and a different front ring fit a 632–637px focal
    # length with an apparent optical centre 9–19px right of screen centre.
    if (getattr(spec, 'id', None) != 12055 or game_lang() != 'cn'
            or not x < 640. < rx or abs(predicted - x) > 50.):
        return False
    ring_slope = (projection - 640.) / 940.
    mound_slope = (predicted - 640.) / focal
    if ring_slope - mound_slope < .25:
        return False
    fitted = (rx - x) / (ring_slope - mound_slope)
    centre = rx - fitted * ring_slope
    return abs(fitted - 640.) <= 15. and 640. <= centre <= 660.


def _visible_hole(image, fix, holes, spec=None):
    """Match the target's screen centre against its world bearing, size and ground layer."""
    matches = []
    targets = mole_targets(image)
    meadow = None
    if not targets and getattr(spec, 'id', None) == 12056 and game_lang() == 'cn':
        meadow = _meadow_target(image)
        if meadow:
            targets = [meadow]
    if not targets and getattr(spec, 'id', None) in (20015, 20016) and game_lang() == 'cn':
        from tasks.explore.minigames.mole_garden import garden_target

        return garden_target(image, fix, holes, spec)
    for x, y, scale in targets:
        in_range = []
        distant = False
        for hole in holes:
            dist = math.dist(fix.position, hole[:2])
            angle = angle_diff(bearing(fix.position, hole), fix.camera)
            # PL12055 at 6.3 m and 6.9 m: x=704 and x=415, size 25 px, y=350.
            if not (0.8 <= dist <= 16. and abs(angle) < 38.):
                continue
            if meadow and (not 1.65 <= dist <= 3.35 or abs(y - (225. + 1160. / (dist + 4.))) > 24.):
                continue
            projection = _project_x(dist, angle)
            if abs(x - projection) > 65 or abs(scale - 10.4 / (dist + 4)) > .38:
                continue
            # PL12055 05:09, frame 50: a 9.4m mole at (657,317) overlaps
            # the bearing of a 6.3m hole. The near bodies are down at y=348–355.
            if dist > 8.:
                distant |= y <= 340 and scale <= .90
            elif 280 <= y <= 550:
                in_range.append((dist, hole))
        if not distant:
            matches.extend(in_range)
        if not in_range and not distant and 345 <= y <= 389 and .95 <= scale <= 1.15:
            # PL12055 09:43: the sand-side mound appeared at (538,354)
            # instead of x=469. Use a second visible ring to measure the
            # horizontal scale of this view, for a distant approach only.
            ring = _front_ring_match(image, fix, holes)
            if ring is None:
                continue
            ref, rx, ry = ring
            bearing_ref = angle_diff(bearing(fix.position, ref), fix.camera)
            projection = _project_x(math.dist(fix.position, ref[:2]), bearing_ref)
            if abs(projection - 640.) < 80. or abs(rx - x) < 120.:
                continue
            focal = 940. * (rx - 640.) / (projection - 640.)
            if not 600. <= focal <= 900. or not 8 <= ry - y <= 45:
                continue
            for hole in holes:
                dist = math.dist(fix.position, hole[:2])
                angle = angle_diff(bearing(fix.position, hole), fix.camera)
                if (abs(scale - 10.4 / (dist + 4)) < .16
                        and _side_projection(x, dist, angle, focal, rx, projection, spec)):
                    matches.append((dist, hole))
    return matches[0] if len(matches) == 1 else None


def _view_hole(fix, holes):
    """Look towards the most nearby holes at once. This never selects a strike target."""
    nearby = []
    for point in holes:
        distance = math.dist(fix.position, point[:2])
        if .8 <= distance <= 8.:
            nearby.append((bearing(fix.position, point), distance, point))
    if not nearby:
        return None

    def rank(candidate):
        direction, distance, _ = candidate
        covered = sum(abs(angle_diff(direction, other[0])) <= 32 for other in nearby)
        return -covered, distance

    return min(nearby, key=rank)[2]


def _front_ring_match(image, fix, holes, spec=None):
    """A glowing empty hole can guide a short walk, never an attack."""
    if not getattr(fix, 'local', False) or len(holes) < 3:
        return None
    near = min(math.dist(fix.position, point[:2]) for point in holes)
    # PL12055 had a 5.64 m gap in the sun, leaving 3.74 m after the measured step.
    if not 5.5 <= near <= 8.:
        return None
    ring = get_button(MG_MOLE_RING).match(image)
    if not ring and getattr(spec, 'id', None) == 12055 and game_lang() == 'cn':
        ring = get_button(MG_MOLE_SHADED_RING).match(image)
    if not ring:
        return None
    left, top, right, bottom = ring.area
    x, y = (left + right) / 2., (top + bottom) / 2.
    if not 335 <= y <= 405:
        return None
    candidates = []
    for point in holes:
        dist = math.dist(fix.position, point[:2])
        angle = angle_diff(bearing(fix.position, point), fix.camera)
        if dist > 8. or abs(angle) >= 30.:
            continue
        projection = _project_x(dist, angle)
        if abs(x - projection) <= 65:
            candidates.append(point)
    return (candidates[0], x, y) if len(candidates) == 1 else None


def _front_ring(image, fix, holes, spec=None):
    match = _front_ring_match(image, fix, holes, spec)
    return match[0] if match else None


def _follow_ring(image, fix, holes, start, point, spec=None):
    """Reacquire the same enlarged, empty ring after a measured forward step."""
    if not getattr(fix, 'local', False) or getattr(image, 'shape', None) != (720, 1280, 3):
        return False
    dist = math.dist(fix.position, point[:2])
    advance = math.dist(start, point[:2]) - dist
    angle = angle_diff(bearing(fix.position, point), fix.camera)
    if not (2.65 <= dist <= 6.7 and 1.1 <= advance <= 4.5 and abs(angle) < 30.):
        return False
    if any(math.dist(fix.position, other[:2]) < dist + .45 for other in holes if other != point):
        return False
    # PL12055 projected the front rim at y=384 from 5.63m and y=363
    # from 7.66m. Search only around the new bearing and ground depth.
    x = round(_project_x(dist, angle))
    y = round(263. + 1160. / (dist + 4.))
    gray = cv2.cvtColor(image[y - 52:y + 52, x - 140:x + 140], cv2.COLOR_RGB2GRAY)
    if gray.shape != (104, 280):
        return False
    centres = []
    templates = list(zip(get_button(MG_MOLE_RING).templates, (7.66, 5.63)))
    if getattr(spec, 'id', None) == 12055 and game_lang() == 'cn':
        templates.append((get_button(MG_MOLE_SHADED_RING).templates[0], 6.29))
    for template, reference in templates:
        scale = (reference + 4.) / (dist + 4.)
        for size in (scale * .94, scale, scale * 1.06):
            tile = cv2.resize(template.image_luma, None, fx=size, fy=size)
            scores = cv2.matchTemplate(gray, tile, cv2.TM_CCOEFF_NORMED)
            peaks = (scores >= template.similarity) & (scores == cv2.dilate(scores, np.ones((13, 23), np.uint8)))
            for v, u in zip(*np.where(peaks)):
                dx = int(u) + tile.shape[1] // 2 - 140
                dy = int(v) + tile.shape[0] // 2 - 52
                if abs(dx) <= 55 and abs(dy) <= 21:
                    centres.append((dx, dy))
    if not centres or any(math.dist(centres[0], p) > 16. for p in centres):
        return False
    for other in holes:
        if other == point:
            continue
        other_dist = math.dist(fix.position, other[:2])
        a = angle_diff(bearing(fix.position, other), fix.camera)
        if abs(a) < 38. and abs(x + centres[0][0] - _project_x(other_dist, a)) < 65.:
            if abs(y + centres[0][1] - (263. + 1160. / (other_dist + 4.))) < 32.:
                return False
    return True


def _level_walk(mesh, here, point, metres):
    """Require dry ground at the intended height across the whole short step."""
    from tasks.map.route.navmesh import WATER_TAG

    if mesh is None or mesh.vertex_y is None:
        return False
    angle = math.radians(bearing(here, point))
    dx, dz = math.sin(angle), math.cos(angle)
    for forward in np.linspace(0., metres + .5, 6):
        for side in (-.4, 0., .4):
            pos = here[0] + forward * dx + side * dz, here[1] + forward * dz - side * dx
            floors = [t for t in mesh.candidates(pos) if mesh.contains(t, pos)]
            if not floors or any(mesh.tags[t] == WATER_TAG or abs(mesh.height(t, pos) - point[2]) > .8
                                 for t in floors):
                return False
    return True


def _clock_sample(image, limit):
    """MM:SS:hundredths, independent of the static centre slash and the 0/10 goal."""
    text = OCR_MOLE_CLOCK.ocr_single_line(image).replace(' ', '').replace('：', ':')
    if not re.fullmatch(r'\d{2}:[0-5]\d:\d{2}', text):
        return None
    minutes, seconds, hundredths = map(int, text.split(':'))
    left = minutes * 60 + seconds + hundredths / 100
    return left if 0 < left <= limit else None


def _protected(ui):
    return ui.field_special_kibo() is not None or bool(ui.field_kibo_plates()) or _close_plate(ui.device.image)


def _locked(ui):
    """Distinguish a golden target lock from sunlight behind the transparent reticle.

    PL12055 09:43: the sand under the white icon matched the field gold threshold
    before the sign opened. Require both the full white reticle and its bright rim.
    The rim of a real lock is dark against the gold fill.
    """
    if not ui.is_field_locked_on():
        return False
    image = ui.device.image
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return True
    match = get_button(MG_MOLE_UNLOCKED).match(image)
    if not match:
        return True
    x1, y1, x2, y2 = match.area
    patch = cv2.cvtColor(image[y1:y2, x1:x2], cv2.COLOR_RGB2GRAY)
    return patch[_RIM].mean() - patch[_FILL].mean() < 10.


def _at_sign(ui, spec, pos):
    fix = ui.minimap.update(ui.device.image, rotation=False)
    return (getattr(fix, 'local', True) and getattr(fix, 'plane', spec.plane) == spec.plane
            and fix.position is not None and fix.similarity >= 0.68 and fix.inlier >= 0.42
            and math.dist(fix.position, pos[:2]) <= 2.0)


def _plaza_framed(spec, fix, holes, error):
    if getattr(spec, 'id', None) == 12055 and game_lang() == 'cn':
        from tasks.explore.minigames.mole_plaza import keep_sign_view

        return keep_sign_view(spec, fix, holes, error)
    # PL20267: at 114° two nearby rings were on screen. A
    # small drag to aim at one overshot to 175° and hid all five.
    if getattr(spec, 'id', None) != 20267 or game_lang() != 'cn' or abs(error) > 22.:
        return False
    return sum(
        math.dist(fix.position, p[:2]) <= 8. and abs(angle_diff(bearing(fix.position, p), fix.camera)) <= 24.
        for p in holes) >= 2


def _recheck_field(ui, spec, holes, point, origin, before, drag):
    """Recheck the first drag while still at the sign. Never move or start the round here."""
    last = None
    for _ in ui.loop(skip_first=False, timeout=4.):
        image = ui.device.image
        if (getattr(image, 'shape', None) != (720, 1280, 3) or not ui.is_in_main() or ui.is_field_combat()
                or ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD) or _protected(ui) or _locked(ui)
                or ui.is_flying() or ui.is_mounted() or enemy_bars(image) or ui._mg_is_challenge_hud()):
            return SKIP
        fix = ui.minimap.update(image, rotation=False)
        if (fix.position is None or not fix.local or fix.plane != spec.plane or fix.camera is None
                or not (fix.similarity >= .68 and fix.inlier >= .42 and math.isfinite(fix.camera))
                or math.dist(fix.position, origin) > .35 or _view_hole(fix, holes) != point):
            return FAILED
        error = angle_diff(bearing(fix.position, point), fix.camera)
        if abs(error) <= 14.:
            return None
        # 20016 and 20505 turned by 1.43 and 1.37 times the requested
        # angle. Only correct a measured undershoot, never reverse on noise.
        gain = angle_diff(fix.camera, before) / drag
        if error * drag <= 0. or not .75 <= gain <= 2.5 or abs(error) > 72.:
            return None
        view = image[120:540:8, 240:1060:8]
        if (last and abs(angle_diff(last[0], fix.camera)) <= 5. and math.dist(last[1], fix.position) <= .25
                and np.count_nonzero(cv2.absdiff(view, last[2]).max(axis=2) > 20) >= 8):
            correction = max(-40., min(40., .85 * error / gain))
            logger.info(f'T24 pl={spec.id}: field still {error:.1f}° off, correcting by {correction:.1f}°')
            ui.joystick.camera_turn(correction)
            ui._mg_settle(.7)
            return None
        last = fix.camera, fix.position, view.copy()
    return FAILED


def _face_field(ui, sign, holes, spec=None):
    """Aim at the front holes before reading. The timer should start with the plaza in view."""
    previous = None
    for _ in ui.loop(skip_first=False, timeout=3.):
        if not ui.is_in_main() or ui.is_field_combat() or ui.appear(POPUP_CONFIRM) or _protected(ui):
            return SKIP
        fix = ui.minimap.update(ui.device.image, rotation=False)
        if (fix.position is None or fix.similarity < .68 or fix.inlier < .42
                or math.dist(fix.position, sign[:2]) > 2.):
            previous = None
            continue
        if getattr(fix, 'camera', None) is None:
            # A missing cone only prevents panning. A confirmed sign is still readable.
            return None
        hole = _view_hole(fix, holes)
        if hole is None:
            return None
        error = angle_diff(bearing(fix.position, hole), fix.camera)
        if abs(error) <= 14 or _plaza_framed(spec, fix, holes, error):
            return None
        if (previous and previous[0] == hole and math.dist(fix.position, previous[1]) < .35
                and abs(angle_diff(fix.camera, previous[2])) < 6):
            # At yaw 308° a leaf at (1081,256) looked like a wild kibo
            # on the very next countdown frame. Pan while still at the sign.
            logger.info(f'T24: facing the field from {fix.position}, yaw {fix.camera:.0f}°, error {error:+.0f}°')
            drag = max(-65., min(65., error * .55))
            ui.joystick.camera_turn(drag)
            ui._mg_settle(.7)
            if getattr(spec, 'id', None) in (20016, 20505) and game_lang() == 'cn':
                return _recheck_field(ui, spec, holes, hole, fix.position, fix.camera, drag)
            return None
        previous = hole, fix.position, fix.camera
    return FAILED


def _failure_exit(image):
    """The failed round shifts the common CHALLENGE title and exit door down (PL12055)."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return None
    header = get_button(MG_LINK_RESULT_HEADER).templates[0].match(image, search=(547, 233, 733, 272))
    if not header:
        return None
    door = get_button(MG_CLOUD_RESULT_EXIT).templates[0].match(image, search=(342, 575, 435, 659))
    return tuple(door.button) if door else None


def _check_countdown(ui, limit, now, previous):
    """Only a measured, advancing clock can keep a long T24 round alive."""
    left = _clock_sample(ui.device.image, limit)
    if left is None:
        return previous
    if previous and left < previous[1] and abs(now + left - sum(previous)) < 1.5:
        ui.device.stuck_record_clear()
    return now, left


def _round_hud(ui, spec):
    if not ui.appear(MG_MOLE_TIMER):
        return False
    if ui.appear(MG_MOLE_GOAL):
        return True
    # PL20016: the field behind the objective stayed bright, scoring
    # .75–.78. Without the label even the countdown stopped updating.
    return (spec.id == 20016 and game_lang() == 'cn'
            and ui.appear(MG_SUBMAP_CHALLENGE_CHECK, similarity=.75)
            and ui.match_white(MG_MOLE_GOAL, threshold=190, similarity=.86))


def _clock_only(ui):
    """PL20267: one frame at 37.49 s lost the entire goal line. It can only extend observation."""
    return ui.appear(MG_MOLE_TIMER) and ui.appear(MG_SUBMAP_CHALLENGE_CHECK)


def wait_mole_end(ui, spec):
    """T24 stays in the field while the menu is hidden. BACK opens the logout prompt."""
    # PL20016: there were two completely blank transition frames between
    # the last timer and the failed panel. Keep ownership across the fade.
    if getattr(ui, '_mole_sign_read', None) != spec.id and not _round_hud(ui, spec) and not _clock_only(ui):
        return None
    try:
        return _wait_result(ui, spec)
    except GameStuckError:
        # A frozen round has no reliable exit. Do not retry with the
        # generic overlay handler, which can return to the login screen.
        logger.warning(f'T24 pl={spec.id}: no verified clock progress or result, leaving controls idle')
        return False
    finally:
        ui._mole_sign_read = None


def _wait_result(ui, spec):
    logger.info(f'T24 pl={spec.id}: waiting for the active round to end without field inputs')
    limit = int(spec.parsed_params()['challengeTime'])
    next_sample = 0.
    clock = previous = None
    exited = getattr(ui, '_mole_exit_sent', None) == spec.id
    sent_at = None
    for _ in ui.loop(skip_first=False, timeout=8. if exited else limit + 14.):
        if ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD):
            return False
        if sent_at is not None and time.monotonic() - sent_at > 8.:
            return False
        if _round_hud(ui, spec) or _clock_only(ui):
            previous = None
            now = time.monotonic()
            if now >= next_sample:
                clock = _check_countdown(ui, limit, now, clock)
                next_sample = now + 4.
            continue
        if ui.is_in_main():
            return True
        if not exited:
            button = _failure_exit(ui.device.image)
            if button and previous == button:
                ui._mole_exit_sent = spec.id
                ui.device.click(ClickButton(button, name='T24_RESULT_EXIT'))
                exited = True
                sent_at = time.monotonic()
            previous = button
    return False


def _wait_plaza_clear(ui, spec, here):
    """PL12055: wait out the sunlit sand at the sign. Never unlock or strike from these observations."""
    from tasks.explore.minigames.mole_sand import _white_icons

    if (spec.id != 12055 or spec.plane != 100000 or game_lang() != 'cn'
            or getattr(ui, '_mole_sign_read', None) != spec.id or math.dist(here, (-215.57, -575.68)) > 1.):
        return False
    clear = None
    for _ in ui.loop(skip_first=False, timeout=Timer(18., count=3)):
        image = ui.device.image
        if (getattr(image, 'shape', None) != (720, 1280, 3) or not _round_hud(ui, spec)
                or ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD) or ui.is_field_combat() or ui.is_combo()
                or ui.is_auto_fighting() or ui.is_mounted() or ui.is_flying() or enemy_bars(image)):
            return False
        fix = ui.minimap.update(image, rotation=False)
        if (not fix.local or fix.plane != spec.plane or fix.position is None or fix.camera is None
                or not (fix.similarity >= .68 and fix.inlier >= .42 and math.dist(fix.position, here) <= .25)
                or _protected(ui)):
            return False
        if ui.is_field_locked_on() or not _white_icons(image):
            clear = None
            continue
        if OCR_MOLE_GOAL.ocr_single_line(image) != (0, 10, 10):
            return False
        sample = image[120:540:8, 240:1060:8]
        if (clear is not None and abs(angle_diff(clear[0], fix.camera)) < 6.
                and np.count_nonzero(cv2.absdiff(clear[1], sample).max(axis=2) > 20) >= 8):
            return True
        clear = fix.camera, sample.copy()
    return False


def _play(ui, spec, holes):
    """The normal world menu disappears while the timed HUD owns the screen."""
    params = spec.parsed_params()
    goal = int(params['tier3'])
    limit = int(params['challengeTime'])
    score = 0
    digits = _MoleScore()
    previous = None
    attempted = False
    confirmed = False
    moves = 0
    staged = None
    steps = 0
    turns = 0
    last_pan = None
    next_sample = time.monotonic() + 4.
    clock = None
    end_frames = 0
    sand_reviewed = False
    plaza = None
    for _ in ui.loop(skip_first=False, timeout=limit + 12):
        if ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD) or ui.is_field_combat():
            return FAILED
        if not _round_hud(ui, spec):
            digits.clear()
            if plaza is not None:
                plaza.reset_pair()
            if _clock_only(ui):
                previous = None
                end_frames = 0
                now = time.monotonic()
                if now >= next_sample:
                    clock = _check_countdown(ui, limit, now, clock)
                    next_sample = now + 4.
                continue
            button = _failure_exit(ui.device.image)
            if button and previous == ('failed', button):
                logger.info(f'T24 pl={spec.id}: failed round, exiting without retry')
                ui._mole_exit_sent = spec.id
                ui.device.click(ClickButton(button, name='T24_RESULT_EXIT'))
                ui._mg_settle(.8)
                return FAILED
            previous = ('failed', button) if button else None
            end_frames = end_frames + 1 if ui.is_in_main() and not ui._mg_is_challenge_hud() else 0
            if end_frames >= 2:
                if confirmed and score >= goal:
                    from tasks.explore.minigames.rewards import collect_result

                    return collect_result(ui, spec, gold=True)
                return FAILED
            continue
        end_frames = 0
        now = time.monotonic()
        if now >= next_sample:
            # The 70–90 s round outlasts the device's 60 s wait limit. Require real
            # countdown progress at wall-clock speed even while waiting for a score.
            next_sample = now + 4.
            clock = _check_countdown(ui, limit, now, clock)
        fix = ui.minimap.update(ui.device.image)
        if (fix.position is None or fix.similarity < .68 or fix.inlier < .42 or fix.camera is None
                or not getattr(fix, 'local', True) or getattr(fix, 'plane', spec.plane) != spec.plane):
            if plaza is not None:
                plaza.reset_pair()
            previous = None
            continue
        if _protected(ui):
            return SKIP
        if _locked(ui) or enemy_bars(ui.device.image) or ui.is_mounted() or ui.is_flying():
            if (not sand_reviewed and spec.id == 12055 and not (score or attempted or moves or steps or turns)
                    and _locked(ui) and not ui.is_mounted() and not ui.is_flying() and not enemy_bars(ui.device.image)):
                sand_reviewed = True
                if _wait_plaza_clear(ui, spec, fix.position):
                    previous = last_pan = staged = None
                    continue
            if (not sand_reviewed and spec.id == 20015 and game_lang() == 'cn'
                    and not (score or attempted or moves or steps or turns)):
                from tasks.explore.minigames.mole_sand import review_sand_view

                sand_reviewed = True
                if review_sand_view(ui, spec, holes):
                    previous = last_pan = staged = None
                    continue
            logger.info(f'T24 pl={spec.id}: lock, enemy or mount visible, stopping without a strike')
            return SKIP
        current, _, total = digits.current(ui.device.image, now, score, goal, attempted)
        if total != goal or current < score or current > goal:
            if plaza is not None:
                plaza.reset_pair()
            previous = None
            continue
        if current > score:
            if previous == ('score', current):
                logger.info(f'T24 pl={spec.id}: score {score} -> {current}/{goal}')
                ui.device.stuck_record_clear()
                confirmed = confirmed or attempted
                attempted = False
                previous = None
                score = current
            else:
                previous = ('score', current)
            continue
        # Never repeat a strike without an observed score advance. An effect, MISS or
        # disappearing target does not show that the action worked.
        if attempted or score == goal:
            previous = None
            continue
        if plaza is not None and not plaza.refreshed(fix, ui.device.image):
            previous = None
            continue
        # PL12055: the sign is 5.6–7.7m from the nearest ring, but the
        # question mark can disappear in 2s. Stage while the ring is empty.
        # A visible pair always has priority over an empty ring, even if
        # the walk to that ring was blocked on the previous frame.
        visible = _visible_hole(ui.device.image, fix, holes, spec)
        ring = pair = None
        if not visible and not moves and not score and steps < 3:
            if staged is None:
                ring = _front_ring(ui.device.image, fix, holes, spec)
                if not ring and not steps and spec.id == 12055 and game_lang() == 'cn':
                    from tasks.explore.minigames.mole_rings import paired_rings

                    pair = paired_rings(ui, spec, fix, holes)
                    if pair is not None:
                        ring = pair.point
            else:
                start, origin, point = staged
                gain = math.dist(origin, point[:2]) - math.dist(fix.position, point[:2])
                if 1.1 <= gain <= 2.6 and math.dist(origin, fix.position) <= gain + .2:
                    if _follow_ring(ui.device.image, fix, holes, start, point, spec):
                        ring = point
                    elif game_lang() == 'cn':
                        from tasks.explore.minigames.mole_rings import following_rings

                        pair = following_rings(ui, spec, fix, holes, start, point)
                        if pair is not None:
                            ring = pair.point
        if ring is not None:
            if plaza is not None:
                plaza.reset_pair()
            if (previous and previous[:2] == ('ring', ring)
                    and (pair.follows(previous[5]) if pair is not None else previous[5] is None)
                    and abs(angle_diff(previous[2], fix.camera)) < 6
                    and math.dist(previous[3], fix.position) < .35 and now - previous[4] <= 2.):
                mesh = getattr(ui.nav_walk(spec.plane), 'mesh', None)
                metres = min(1.9, math.dist(fix.position, ring[:2]) - 2.1)
                if (_level_walk(mesh, fix.position, ring, metres)
                        and time.monotonic() - now <= .55):
                    heading = bearing(fix.position, ring) - fix.camera - GotoController.CONE_OFFSET
                    logger.info(f'T24 pl={spec.id}: step from {fix.position} towards front ring {ring[:2]}')
                    walk_pulse(ui.device, heading, min(1450, round(1000 * metres / MotionModel.WALK_SPEED)))
                    staged = (staged[0] if staged else fix.position), fix.position, ring
                    steps += 1
                    turns = 0
                    previous = last_pan = None
                    continue
            previous = ('ring', ring, fix.camera, fix.position, now, pair)
            continue
        if not visible:
            if (spec.id == 12055 and game_lang() == 'cn' and steps >= 2 and staged and not (score or moves)):
                from tasks.explore.minigames.mole_plaza import PlazaView

                if plaza is None:
                    plaza = PlazaView()
                before = plaza.turns
                if plaza.observe(ui, spec, fix, holes, staged, steps, now, turns):
                    turns += plaza.turns - before
                    previous = last_pan = None
                    continue
            # PL12055 arrived facing the stalls at 289 degrees. The nearest three
            # holes were at 344, 13 and 42 degrees, all outside the visible cone.
            point = _view_hole(fix, holes)
            if not point or turns >= 4 or time.monotonic() - now > .55:
                previous = None
                continue
            direction = bearing(fix.position, point)
            error = angle_diff(direction, fix.camera)
            if abs(error) <= 14 or _plaza_framed(spec, fix, holes, error):
                previous = None
                continue
            if (not previous or previous[:2] != ('pan', point)
                    or abs(angle_diff(previous[2], fix.camera)) > 7
                    or math.dist(previous[3], fix.position) > .5):
                previous = ('pan', point, fix.camera, fix.position)
                continue
            damping = .5
            if last_pan:
                gain = abs(angle_diff(fix.camera, last_pan[0]) / last_pan[1])
                damping = .8 / max(1.3, min(gain, 3.5))
            drag = error * damping
            logger.info(f'T24 pl={spec.id}: camera {fix.camera:.0f} -> {direction:.0f}, turn {drag:.1f}')
            ui.joystick.camera_turn(drag)
            ui._mg_settle(.7)
            turns += 1
            last_pan = fix.camera, drag
            previous = None
            continue
        if plaza is not None:
            plaza.reset_pair()
        dist, point = visible
        view = None
        if spec.id in (20015, 20016) and game_lang() == 'cn':
            from tasks.explore.minigames.mole_garden import garden_changed, garden_view

            view = garden_view(ui.device.image)
        if (not previous or previous[:2] != ('hole', point)
                or math.dist(previous[2], fix.position) > .35
                or abs(angle_diff(previous[3], fix.camera)) > 6.
                or now - previous[4] > 2.
                or (view is not None and not garden_changed(ui.device.image, previous[5]))):
            previous = ('hole', point, fix.position, fix.camera, now, view)
            continue
        previous = None
        if time.monotonic() - now > .55:
            continue
        direction = bearing(fix.position, point)
        aligned = fix.rotation is not None and abs(angle_diff(direction, fix.rotation)) < 22.
        if dist > 2.5 or not aligned:
            if moves >= 6:
                continue
            heading = direction - (fix.camera + GotoController.CONE_OFFSET)
            duration = max(.13, min(1.45, (dist - 1.8) / MotionModel.WALK_SPEED))
            logger.info(f'T24 pl={spec.id}: approach verified hole {point[:2]}, {dist:.1f}m')
            walk_pulse(ui.device, heading, round(duration * 1000))
            moves += 1
            turns = 0
            last_pan = None
            continue
        if _protected(ui) or ui.is_field_combat() or _locked(ui):
            return SKIP
        if time.monotonic() - now > .55:
            continue
        logger.info(f'T24 pl={spec.id}: one normal attack on verified hole {point[:2]} at {dist:.1f}m')
        ui.field_attack(taps=1)
        attempted = True
        moves = 0
    return FAILED


def observe_mole(ui, spec):
    """Only start on a known entry. A world-space yellow patch cannot identify a live target."""
    from tasks.explore.minigames.runner import find_safe_interact_row

    ui._mole_sign_read = ui._mole_exit_sent = None
    entries = spec.objects_by_spawner(6040761)
    holes = spec.objects_by_spawner(6040770)
    params = spec.parsed_params()
    if (len(entries) != 1 or not holes or not spec.objects_by_spawner(6040760)
            or not all(params.get(key, '').isdigit() for key in ('tier3', 'challengeTime'))):
        return SKIP
    sign = spec.object_world_pos(entries[0])
    ui._mg_dismount()
    if not ui.is_in_main() or ui.is_field_combat() or _protected(ui):
        return SKIP
    if not ui._mg_move_to(spec.plane, sign, threshold=1.65, allow_fly=False, timeout=18.):
        return FAILED
    positions = [spec.object_world_pos(o) for o in holes]
    stopped = _face_field(ui, sign, positions, spec)
    if stopped:
        return stopped
    previous = False
    for _ in ui.loop(skip_first=False, timeout=5.):
        if not ui.is_in_main() or ui.appear(POPUP_CONFIRM) or ui.is_field_combat():
            return FAILED
        if _protected(ui):
            return SKIP
        row = find_safe_interact_row(ui.device.image, keywords=('阅读',))
        valid = bool(row and row[0] == '阅读' and _at_sign(ui, spec, sign))
        if previous and valid:
            ui._mole_sign_read = spec.id
            ui.device.click(row[1])
            break
        previous = valid
    else:
        return FAILED

    # PL12055: the normal menu and quest list are still visible during the 3-2-1 banner.
    frames = 0
    blocked = False
    for _ in ui.loop(skip_first=False, timeout=17.):
        if ui.appear(POPUP_CONFIRM) or ui.appear(GET_REWARD) or ui.is_field_combat():
            return FAILED
        if ui.field_special_kibo() is not None:
            return SKIP
        if ui.field_kibo_plates() or _close_plate(ui.device.image):
            # Do not move or strike on a plate, even a single frame. A transient
            # plate during the countdown must not hand the game to overlay recovery.
            if not blocked:
                logger.info(f'T24 pl={spec.id}: waiting for a clear field after reading')
            blocked = True
            frames = 0
            continue
        blocked = False
        active = (ui.appear(MG_CHALLENGE_CHECK) and ui.appear(MG_EXIT)) or ui.appear(MG_SUBMAP_CHALLENGE_CHECK)
        frames = frames + 1 if active else 0
        if frames == 2:
            logger.info(f'T24 pl={spec.id}: challenge HUD after reading sign, {len(holes)} holes')
            ui._mg_diag(spec, 'mole_hud')
        if frames >= 2 and _round_hud(ui, spec):
            return _play(ui, spec, positions)
    return SKIP if blocked else FAILED
