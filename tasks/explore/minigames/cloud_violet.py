"""PL20403 wave two. Follow the unmarked far sheep even as lightning fragments its shadow."""
import math

import cv2
import numpy as np


def tassel(shapes, width, height):
    """The closer animal carries a long blue strip or two distinct ends."""
    whole = [n for x, y, w, h, n in shapes if .42*width <= x <= .70*width and .72*height <= y <= .93*height
             and 6 <= w <= 17 and 17 <= h <= 30 and 65 <= n <= 184]
    if whole:
        return len(whole) == 1
    ends = sorted((x, y, n) for x, y, w, h, n in shapes
                  if .4*width <= x <= .72*width and .78*height <= y < height
                  and 6 <= w <= 20 and 6 <= h <= 12 and 32 <= n <= 107)
    return (len(ends) == 2 and 15 <= ends[1][0]-ends[0][0] <= 30 and abs(ends[1][1]-ends[0][1]) <= 10
            and sum(p[2] for p in ends) >= 92)


def lower_shadow(image, centre, shapes, width, height):
    """A blue fringe at the base of the wool and a separate violet cloud below."""
    if not any(.28*width <= u <= .68*width and .78*height <= v <= height
               and 14 <= w <= 49 and 10 <= h <= 22 and 106 <= n <= 625
               for u, v, w, h, n in shapes):
        return False
    x, y = centre
    r, g, b = cv2.split(image[y+21:y+107, x-88:x+88].astype(np.int16))
    shadow = ((b-r >= 18) & (b-g >= 16) & (g < 158) & (g > 40) & (r > 46)).astype(np.uint8)
    if not 2300 <= cv2.countNonZero(shadow) <= 4800:
        return False
    closed = cv2.morphologyEx(shadow, cv2.MORPH_CLOSE, np.ones((4, 4), np.uint8))
    parts = [row for row in cv2.connectedComponentsWithStats(closed)[2][1:].tolist() if row[-1] >= 250]
    if not 1 <= len(parts) <= 3:
        return False
    return any(u <= 62 and v <= 37 and 57 <= w <= 98 and 37 <= h <= 86
               and 1650 <= area <= 3350 and u+w >= 62 and v+h >= 65 for u, v, w, h, area in parts)


def violet_lead(image, old, current):
    """Two consistent motions and a clear point on an otherwise unused frame."""
    from tasks.explore.minigames.count_cloud import Cloud, _already_counted, _bank_star, _crowded

    start, a, b = old
    now, near, far = current
    dt = now-start
    if not .22 <= dt <= .75:
        return None
    dx, du = near[0]-a[0], far[0]-b[0]
    dy, dv = near[1]-a[1], far[1]-b[1]
    if (not -163. <= dx/dt <= -66. or not -123. <= du/dt <= -42.
            or not -30 <= dx-du <= 3 or max(abs(dy), abs(dv)) > 12 or abs(dy-dv) > 10):
        return None
    point = far[0] + round(max(-48., .49*du/dt)), far[1]
    body, future = Cloud(*far, 24, .9), Cloud(*point, 24, .9)
    if (math.dist(point, near) < 198. or _crowded(image, body, point)
            or _already_counted(image, future) or _bank_star(image, future)):
        return None
    return point
