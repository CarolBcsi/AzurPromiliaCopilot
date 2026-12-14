"""PL20388. Verify the west switch directly under the character after its second press."""
import math

import cv2
import numpy as np

from assets.base.popup.asset import GET_REWARD
from tasks.map.resource.resource import angle_diff
from tasks.map.route.navmesh import WATER_TAG


def _surface(image):
    if getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8:
        return None
    rgb = image[544:709, 418:850]
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    return rgb, cv2.inRange(hsv, (3, 86, 150), (32, 255, 255)), cv2.inRange(hsv, (94, 68, 170), (132, 255, 255))


def blue_centre(image):
    """The pre-press view must show blue under both edges and the central glyph."""
    data = _surface(image)
    if data is None:
        return None
    rgb, orange, blue = data
    if (cv2.countNonZero(orange) > 40 or not 38500 <= cv2.countNonZero(blue) <= 57000
            or cv2.countNonZero(blue[108:, 34:84]) < 2650 or cv2.countNonZero(blue[127:, 300:365]) < 2250
            or cv2.countNonZero(blue[111:141, 238:312]) < 1640):
        return None
    red, green, value = np.median(rgb[blue != 0], axis=0)
    return blue if 55 <= red <= 108 and 119 <= green <= 164 and value >= 222 else None


def centre_stop(ui, fix, mesh):
    """A low floor also lies below this tile. The board and tracked heights must agree."""
    p = fix.position
    if (not fix.local or fix.plane != 101000 or fix.camera is None
            or not (fix.similarity >= .92 and fix.inlier >= .60 and abs(angle_diff(fix.camera, 351.)) <= 4.)
            or ui.appear(GET_REWARD) or ui.is_world_dead() or ui.is_field_locked_on() or ui.is_fly_up_visible()
            or ui.joystick.is_down or not ui.is_hp_bar() or not .98 <= ui.hp_ratio() <= 1.):
        return False
    tracked = ui.nav_height_here(p)
    if tracked is None or not abs(tracked - 245.22) <= .5:
        return False
    return any(mesh.contains(t, p) and mesh.tags[t] != WATER_TAG and abs(mesh.height(t, p) - tracked) <= .5
               for t in mesh.candidates(p))


def lifted_centre(image, prior):
    """Look below the health bar for the matching left foot, right arc and split orange emblem."""
    data = _surface(image)
    if data is None or prior is None:
        return None
    rgb, orange, blue = data
    n = cv2.countNonZero(orange)
    if (not 6250 <= n <= 7600 or not 3700 <= cv2.countNonZero(blue) <= 4850
            or cv2.countNonZero(orange[:60]) > 25):
        return None
    r, g, b = np.median(rgb[orange != 0], axis=0)
    if not (r >= 242 and 182 <= g <= 214 and 139 <= b <= 174 and g-b >= 29):
        return None
    # 23:44:46: a transient glow filled the entire left foot while the
    # emblem was still rising. Each arc must replace the old blue pixels.
    changed = cv2.bitwise_and(prior, orange)
    if cv2.countNonZero(changed) < .96 * n:
        return None
    regions = (
        (32, 108, 52, 57, 1830, 2140, 29, 31),
        (86, 114, 155, 51, 1720, 2220, 77, 13),
        (300, 127, 65, 38, 590, 890, 40, 23),
        (369, 89, 52, 22, 345, 525, 22, 13),
        (238, 111, 74, 30, 440, 780, 37, 12),
        (235, 88, 81, 22, 200, 360, 36, 6),
        (178, 70, 48, 38, 225, 445, 25, 21),
    )
    for x, y, w, h, low, high, u, v in regions:
        ys, xs = np.nonzero(changed[y:y+h, x:x+w])
        if not low <= len(xs) <= high or math.dist((np.median(xs), np.median(ys)), (u, v)) > 6.:
            return None
    ys, xs = np.nonzero(orange)
    return (np.median(xs), np.median(ys)), orange
