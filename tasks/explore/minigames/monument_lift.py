"""Verify the same blue tile turning orange below the player at PL20388."""
import cv2
import numpy as np


def _surface(image):
    if getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8:
        return None
    rgb = image[523:708, 248:563]
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    orange = cv2.inRange(hsv, (3, 86, 150), (32, 255, 255))
    blue = cv2.inRange(hsv, (94, 68, 170), (132, 255, 255))
    return rgb, orange, blue


def lowered_tile(image):
    """Keep the original lit pixels only if the lowered tile fills the bottom of the view."""
    surface = _surface(image)
    if surface is None:
        return None
    rgb, orange, blue = surface
    if (cv2.countNonZero(orange) > 90 or not 31000 <= cv2.countNonZero(blue) <= 38500
            or cv2.countNonZero(blue[:35]) > 2700 or cv2.countNonZero(blue[130:, 34:246]) < 8900):
        return None
    r, g, b = np.median(rgb[blue != 0], axis=0)
    if r <= 110 and 128 <= g <= 179 and b >= 229:
        return blue
    return None


def lifted_tile(image, original):
    """Require the flared horns, central emblem and curved foot on the newly raised tile."""
    surface = _surface(image)
    if surface is None or original is None:
        return None
    rgb, orange, blue = surface
    if (not 9200 <= cv2.countNonZero(orange) <= 12600 or not 8500 <= cv2.countNonZero(blue) <= 14200
            or cv2.countNonZero(orange[6:33, 115:216]) > 70 or cv2.countNonZero(orange[141:, 243:298]) > 95):
        return None
    r, g, b = np.median(rgb[orange != 0], axis=0)
    if not (r >= 242 and 182 <= g <= 214 and 139 <= b <= 174 and g-b >= 29):
        return None
    # 19:25:11: the first flash has the correct colour, but the
    # centre is still below the old surface. Both sides, the emblem
    # and the lower curve must replace blue at the same pixels.
    changed = cv2.bitwise_and(original, orange)
    if (not 6300 <= cv2.countNonZero(changed) <= 8500
            or not 610 <= cv2.countNonZero(changed[72:130, 28:84]) <= 1050
            or not 780 <= cv2.countNonZero(changed[57:123, 242:297]) <= 1320
            or not 930 <= cv2.countNonZero(changed[68:126, 119:205]) <= 1490
            or not 2920 <= cv2.countNonZero(changed[130:183, 34:246]) <= 4100):
        return None
    # The outer strokes converge at the necks, then spread again.
    for x, y, w, h, expected in ((0, 47, 99, 13, 34), (0, 76, 99, 10, 74), (0, 116, 99, 11, 49),
                                 (222, 7, 85, 10, 53), (222, 32, 85, 13, 20), (222, 100, 85, 19, 43)):
        cols = np.nonzero(orange[y:y+h, x:x+w])[1]
        if not 95 <= len(cols) <= 580 or abs(np.median(cols) - expected) > 9:
            return None
    ys, xs = np.nonzero(orange)
    return (np.median(xs), np.median(ys)), orange


def same_lift(first, second, changes):
    """The minimap heading jittered by 5.5° with both the floor and scenery stationary."""
    if first is None or second is None or not 10 <= changes <= 380:
        return False
    overlap = cv2.countNonZero(cv2.bitwise_and(first, second))
    return overlap >= .95 * max(cv2.countNonZero(first), cv2.countNonZero(second))
