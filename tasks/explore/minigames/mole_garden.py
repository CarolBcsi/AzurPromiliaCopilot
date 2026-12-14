"""Recognize two partially obscured T24 targets from the measured views at their signs."""
import math
from functools import lru_cache

import cv2
import numpy as np

from assets.explore.mole.asset import MG_MOLE_MOUND, MG_MOLE_QUESTION
from module.base.button import get_button
from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff, bearing


def garden_view(image):
    """Only sample the two foreground targets. A clock change is not a second sighting."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return None
    return image[318:490:2, 505:773:2].copy()


def garden_changed(image, previous):
    current = garden_view(image)
    if current is None or getattr(previous, 'shape', None) != current.shape:
        return False
    diff = cv2.absdiff(previous, current).max(axis=2)
    # A moving character on the other side of a frozen mark is insufficient.
    # Keep both the clock and the HUD outside these regions.
    regions = [(x, y) for close, x, y in ((False, 19, 2), (True, 94, 10)) if _question(image, close)]
    if not regions:  # Ordinary detector after the player moved away from the sign.
        return np.count_nonzero(diff > 28) >= 30
    x, y = regions[0]
    return len(regions) == 1 and np.count_nonzero(diff[y:y+24, x:x+31] > 28) >= 30


def _ink(image):
    # The sand behind the floating question mark matches the grey
    # template on empty frames. Isolate yellow ink on both images.
    r, g, b = cv2.split(image.astype(np.int16))
    return np.clip(.6 * (r + g - 2 * b) - 20., 0, 160).astype(np.uint8)


def _channel(image, channels):
    if channels is None:
        return cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    a, b = channels
    return np.clip(image[:, :, a].astype(np.int16) - image[:, :, b] + 127, 0, 255).astype(np.uint8)


@lru_cache(maxsize=2)
def _glyphs(close):
    question = get_button(MG_MOLE_QUESTION).templates[0].image
    scales = (1.4, 1.45, 1.7, 1.75) if close else (.9, .95, 1., 1.05)
    return tuple(cv2.resize(_ink(question), None, fx=s, fy=s) for s in scales)


def _question(image, close):
    left, top, right, bottom = (680, 319, 773, 402) if close else (537, 320, 610, 374)
    patch = image[top:bottom, left:right]
    ink = _ink(patch)
    best = None
    for glyph in _glyphs(close):
        h, w = glyph.shape
        _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(ink, glyph, cv2.TM_CCOEFF_NORMED))
        if score < .85 or (best and score <= best[0]):
            continue
        r, g, b = cv2.split(patch[y:y+h, x:x+w].astype(np.int16))
        gold = (r > 170) & (g > 120) & (r - g > 15) & (g - b > 32) & (r - b > 63)
        if .13 <= gold.mean() <= .42:
            best = score, left + x + w // 2, top + y + h // 2
    return best[1:] if best else None


@lru_cache(maxsize=4)
def _body_template(index, scale, crop, channels):
    face = get_button(MG_MOLE_MOUND).templates[index].image
    tile = cv2.resize(face, None, fx=scale, fy=scale)
    h, w = tile.shape[:2]
    x, y, x2, y2 = (int(r * s) for r, s in zip(crop, (w, h, w, h)))
    return _channel(tile[y:y2, x:x2], channels), x - w // 2, y - h // 2


def _match(image, centre, index, scale, crop, channels, threshold):
    template, dx, dy = _body_template(index, scale, crop, channels)
    h, w = template.shape
    x, y = centre[0] + dx, centre[1] + dy
    tile = _channel(image[y-10:y+10+h, x-10:x+10+w], channels)
    _, score, _, (u, v) = cv2.minMaxLoc(cv2.matchTemplate(tile, template, cv2.TM_CCOEFF_NORMED))
    if score >= threshold:
        return centre[0] + u - 10, centre[1] + v - 10
    return None


def _body(image, close):
    if close:
        # PL20016: the character hides the left half. Match the exposed
        # shoulder and the taller right side in two separate colour channels.
        a = _match(image, (688, 440), 0, 1.7, (.48, .12, .9, .68), (0, 1), .80)
        b = _match(image, (688, 440), 2, 1.7, (.5, 0., 1., 1.), (1, 2), .84)
    else:
        # PL20015: verify the raised centre against the sunlit mound and
        # its upper contour against the daytime face, excluding the grass.
        a = _match(image, (545, 395), 3, 1.41, (.2, .1, .8, .9), None, .79)
        b = _match(image, (545, 395), 2, 1.21, (.1, .1, .95, .7), (0, 1), .78)
    if not a or not b or math.dist(a, b) > 9.:
        return None
    return a


def garden_target(image, fix, holes, spec):
    """One sighting for the normal guarded two-frame loop. No input and no score inference."""
    from tasks.explore.minigames.mole import _project_x

    if (getattr(spec, 'id', None) not in (20015, 20016) or game_lang() != 'cn' or spec.plane != 101000
            or spec != minigame_spec(spec.id) or getattr(image, 'shape', None) != (720, 1280, 3)
            or not getattr(fix, 'local', False) or getattr(fix, 'plane', None) != spec.plane
            or fix.position is None or fix.camera is None
            or not all(map(math.isfinite, (*fix.position, fix.camera)))
            or not (fix.similarity >= .9 and fix.inlier >= .5)
            or list(holes) != [spec.object_world_pos(o) for o in spec.objects_by_spawner(6040770)]):
        return None
    close = spec.id == 20016
    stance, camera = ((129.53, 572.53), 78.) if close else ((478.61, 633.73), 267.)
    if math.dist(fix.position, stance) > .15 or abs(angle_diff(camera, fix.camera)) > 2.:
        return None
    question = _question(image, close)
    if question is None:
        return None
    body = _body(image, close)
    if body is None:
        return None
    x, y = body
    dx, dy = question[0] - x, y - question[1]
    if close:
        if not (27 <= dx <= 47 and 66 <= dy <= 89):
            return None
    elif not (21 <= dx <= 38 and 39 <= dy <= 57):
        return None
    candidates = []
    for point in holes:
        dist = math.dist(fix.position, point[:2])
        angle = angle_diff(bearing(fix.position, point), fix.camera)
        if not .8 <= dist <= 16. or abs(angle) >= 38.:
            continue
        projected = _project_x(dist, angle, 940. if close else 640.)
        if abs(x - projected) <= (42. if close else 27.) and abs(y - (225. + 1160. / (dist + 4.))) <= 24.:
            candidates.append((dist, point))
    if len(candidates) != 1:
        return None
    dist, point = candidates[0]
    expected = (130.804, 572.709, 253.834) if close else (475.187, 632.214, 221.069)
    if math.dist(point, expected) > .05 or abs(dist - (1.29 if close else 3.74)) > .15:
        return None
    return dist, point
