"""Verify the west switch's lower emblem when blue scenery covers the usual colour window."""
import math

import cv2
import numpy as np


def _tile(image):
    if getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8:
        return None
    rgb = image[535:711, 272:890]
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    return rgb, cv2.inRange(hsv, (3, 72, 170), (32, 255, 255)), cv2.inRange(hsv, (94, 68, 210), (132, 255, 255))


def lowered(image):
    """Keep the original blue surface only when the two illuminated arms are present."""
    data = _tile(image)
    if data is None:
        return None
    rgb, orange, blue = data
    if cv2.countNonZero(orange) > 90 or not 37700 <= cv2.countNonZero(blue) <= 42900:
        return None
    if (not 8900 <= cv2.countNonZero(blue[55:175, 25:201]) <= 12300
            or not 5600 <= cv2.countNonZero(blue[34:119, 256:429]) <= 7810
            or not 6800 <= cv2.countNonZero(blue[48:173, 482:578]) <= 8800):
        return None
    r, g, b = np.median(rgb[blue != 0], axis=0)
    return blue if 62 <= r <= 103 and 147 <= g <= 196 and b >= 230 else None


def lifted(image, before):
    """02:54:53: the first glow replaced the entire tile. Require the settled split strokes instead."""
    data = _tile(image)
    if data is None or before is None:
        return None
    rgb, orange, blue = data
    if (not 4700 <= cv2.countNonZero(orange) <= 5590 or cv2.countNonZero(blue) > 450
            or cv2.countNonZero(orange[:67]) > 50):
        return None
    r, g, b = np.median(rgb[orange != 0], axis=0)
    if not (r >= 242 and 183 <= g <= 218 and 141 <= b <= 179 and g-b >= 29):
        return None
    changed = cv2.bitwise_and(orange, before)
    if cv2.countNonZero(changed) < .94 * cv2.countNonZero(orange):
        return None
    # Stem above the HP bar, two arms and the central oval below it.
    # The short transition between the flash and the raised state
    # still has a broad stem and lacks the returned interaction row.
    parts = cv2.connectedComponentsWithStats(changed)[2][1:].tolist()
    large = sorted((x, y, w, h, area) for x, y, w, h, area in parts if area > 390)
    if len(large) != 4:
        return None
    expected = (
        (219, 124, 89, 52, 740, 930),
        (282, 159, 74, 17, 403, 540),
        (302, 76, 24, 39, 620, 808),
        (320, 123, 215, 53, 2420, 2860),
    )
    for (x, y, w, h, area), (u, v, width, height, low, high) in zip(large, expected):
        if (not low <= area <= high or math.dist((x, y), (u, v)) > 6.
                or math.dist((w, h), (width, height)) > 10.):
            return None
    rows, cols = np.nonzero(changed)
    return (np.median(cols), np.median(rows)), orange


def _front(image):
    """Level the near-horizontal lip, then locate its two visible halves around the player."""
    if getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8:
        return None
    # From the north at 349 degrees the white lip slopes up by 6 px per 100 px.
    # Sample inside the board only, away from the bottom corners.
    cols = np.arange(280, 850)
    rows = np.arange(515, 702)[:, None] + np.rint(.06 * (560 - cols)).astype(int)
    rgb = image[rows, cols]
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    white = cv2.inRange(hsv, (0, 0, 216), (179, 61, 255))
    edge = int(np.argmax(np.count_nonzero(white[:100, 140:450], axis=1)))
    if not 8 <= edge <= 83:
        return None
    line = white[edge-3:edge+4].any(axis=0)
    if line[140:250].sum() < 90 or line[350:450].sum() < 75:
        return None
    return (edge, white, rgb, cv2.inRange(hsv, (3, 72, 170), (32, 255, 255)),
            cv2.inRange(hsv, (94, 68, 210), (132, 255, 255)))


def _corners(white, edge):
    """The outer frame must remain at the old height even as the centre rises."""
    line = white[edge-3:edge+4].any(axis=0)
    return line[30:70].sum() >= 26 and line[490:525].sum() >= 23


def blue_frame(image):
    data = _front(image)
    if data is None:
        return None
    edge, white, rgb, orange, blue = data
    if (edge < 53 or not _corners(white, edge) or cv2.countNonZero(orange) > 130
            or not 18200 <= cv2.countNonZero(blue) <= 32000):
        return None
    r, g, b = np.median(rgb[blue != 0], axis=0)
    if not (55 <= r <= 110 and 143 <= g <= 196 and b >= 230):
        return None
    # The narrow blue stripe beyond the crossbar gives the centre of the emblem.
    stripe = np.flatnonzero(np.count_nonzero(blue[edge+81:edge+103, 200:360], axis=0) >= 16)
    if not 19 <= len(stripe) <= 38 or stripe[-1] - stripe[0] > len(stripe) + 2:
        return None
    x = 200 + int(np.median(stripe))
    if (not 248 <= x <= 319 or cv2.countNonZero(blue[edge+30:edge+56, x-70:x+100]) < 3550
            or cv2.countNonZero(blue[edge+38:edge+100, x-200:x-165]) < 1230
            or cv2.countNonZero(blue[edge+38:edge+100, x+196:x+240]) < 1260):
        return None
    return x, edge, blue


def raised_frame(image, before):
    """At 03:40:42 only the middle rim rose, by 43 px. A glow alone has no raised edge."""
    if before is None or (data := _front(image)) is None:
        return None
    x, old, prior = before
    y, white, rgb, orange, blue = data
    if (not 35 <= old-y <= 51 or not _corners(white, old) or cv2.countNonZero(blue) > 430
            or not 10500 <= cv2.countNonZero(orange) <= 18000):
        return None
    r, g, b = np.median(rgb[orange != 0], axis=0)
    if not (r >= 242 and 182 <= g <= 214 and 139 <= b <= 174 and g-b >= 29):
        return None
    # Require the stem, the negative space beside it, and both curved shoulders.
    stem = orange[y+5:y+40, x-18:x+18]
    pixels = cv2.countNonZero(stem)
    if not 605 <= pixels <= 1010 or cv2.countNonZero(orange[y+5:y+40, x-116:x+116]) - pixels > 60:
        return None
    centre = x - 18 + np.median(np.nonzero(stem)[1])
    if abs(centre - x) > 4.:
        return None
    for spread, depth in ((40, 54), (70, 63), (95, 79)):
        for u in (x-spread, x+spread):
            if cv2.countNonZero(orange[y+depth-6:y+depth+6, u-7:u+7]) < 65:
                return None
    # Check the two arms and both parts of the inner oval against the actual
    # lowered blue pixels. The health bar obscures the middle of the oval.
    changed = cv2.bitwise_and(orange, prior)
    if (cv2.countNonZero(changed) < .35 * cv2.countNonZero(orange)
            or cv2.countNonZero(changed[y+101:y+125, x-210:x-151]) < 500
            or cv2.countNonZero(changed[y+99:y+123, x+136:x+180]) < 245
            or cv2.countNonZero(changed[y+80:y+96, x-19:x+19]) < 125
            or cv2.countNonZero(changed[y+115:y+128, x-17:x+17]) < 192):
        return None
    return (centre, y), orange
