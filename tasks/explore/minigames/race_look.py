"""
T02: what a picture of the race shows, read without OCR: the marker over the next seed with its range, the flight button
that is held down, and if anything moves at all.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cache

import cv2
import numpy as np

from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from module.ocr.ocr import Digit
from tasks.explore.minigames.race_digits import SpeedShown, read_range
from tasks.map.resource.const import CAMERA_FOCAL

MARKER_SEARCH = (0, 60, 1280, 640)
# A seed out of the view puts its marker on this ellipse, centre and half axes in px. Fitted on
# 27 attempts: y=132 at the top, 600 at the bottom centre, 552 at x=894, x=225 and x=1047 at the sides.
MARKER_EDGE = (640, 366, 418, 234)
FOCAL = CAMERA_FOCAL
MARKER_YAW = np.arange(-15, 16, 3)
# The lower side of that ellipse
MARKER_UNDER = (300, 490, 980, 615)
# The flight camera: pitch down, degrees, and distance behind the rider, metres
CAMERA_PITCH = 7.5
CAMERA_BACK = 6.
# The printed range is to the rider's feet, so far under the height she passes the seeds at: over 473 looks the range
# fits the row of the marker in 99 % with it, in 88 % without
FEET = 2.75
# The mount's speed on the HUD in cm/s: 805-926, 1409 after a ring
OCR_SPEED = Digit((538, 514, 600, 540), name='OCR_T02_SPEED')


@dataclass(frozen=True)
class Marker:
    x: int
    y: int
    metres: int | None

    @property
    def place(self):
        """In half axes of the edge ellipse from its centre"""
        cx, cy, a, b = MARKER_EDGE
        return (self.x - cx) / a, (self.y - cy) / b

    @property
    def radius(self):
        return math.hypot(*self.place)

    @property
    def edge(self):
        """Normalised position on the edge ellipse, None while the seed is in view"""
        u, v = self.place
        return (u / self.radius, v / self.radius) if self.radius >= .95 else None

    @property
    def bottom(self):
        """The seed is out of the view under the rider"""
        edge = self.edge
        return edge is not None and edge[1] > .6

    @property
    def top(self):
        """The seed is out of the view over the rider"""
        edge = self.edge
        return edge is not None and edge[1] < -.6


# The marker's ring and what is in it, x, y and radius in px on the template. Compared by colour there 99 of 100 markers
# (780 of 12-24 and 12-25) are over MARKER_FITS, behind her wings as well, where the whole template in gray says .57 to
# .85. Nothing else came over .69
MARKER_DISC = 11.5, 3.5, 12.
MARKER_FITS = .72
# With the stars of a chest over it, on the lower edge and with a range that can be read
MARKER_COVERED = .6
# Looked for at half the size first: at so many places that fit this well
MARKER_HINT = .4
MARKER_HINTS = 10


# How far off that place, px
MARKER_OFF = 2


@cache
def _marker_template():
    """
    Returns:
        tuple: The template at half the size in gray, its size, where the px of the marker are from each place within
            MARKER_OFF, and their colours, normalised
    """
    image = get_button(MG_RACE_SEED).templates[0].image
    height, width = image.shape[:2]
    x, y, radius = MARKER_DISC
    ys, xs = np.mgrid[:height, :width]
    ys, xs = np.nonzero(np.hypot(xs - x, ys - y) < radius)
    half = cv2.resize(cv2.cvtColor(image, cv2.COLOR_RGB2GRAY), (width // 2, height // 2), interpolation=cv2.INTER_AREA)
    offs = np.array([(v, u) for v in range(2 * MARKER_OFF + 1) for u in range(2 * MARKER_OFF + 1)])
    return half, (width, height), (ys + offs[:, :1], xs + offs[:, 1:]), _normal(image[ys, xs][None])[0]


def _normal(pixels):
    pixels = pixels.reshape(len(pixels), -1).astype(np.float32)
    pixels -= pixels.mean(axis=1, keepdims=True)
    return pixels / np.maximum(np.linalg.norm(pixels, axis=1, keepdims=True), 1e-3)


def find_markers(image):
    """
    Returns:
        list: (how well it fits, x, y) of what may be a marker, the best first
    """
    half, (width, height), places, colours = _marker_template()
    left, top, right, bottom = MARKER_SEARCH
    gray = cv2.cvtColor(image[top:bottom, left:right], cv2.COLOR_RGB2GRAY)
    fits = cv2.matchTemplate(cv2.resize(gray, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA), half,
                             cv2.TM_CCOEFF_NORMED)
    found = []
    for _ in range(MARKER_HINTS):
        _, value, _, (x, y) = cv2.minMaxLoc(fits)
        if value < MARKER_HINT:
            break
        cv2.rectangle(fits, (x - 5, y - 5), (x + 5, y + 5), -1., -1)
        x = min(max(left + 2 * x - MARKER_OFF, 0), image.shape[1] - width - 2 * MARKER_OFF)
        y = top + 2 * y - MARKER_OFF
        near = _normal(image[y:, x:][places]) @ colours
        k = int(near.argmax())
        if near[k] >= MARKER_COVERED:
            y, x = y + k // (2 * MARKER_OFF + 1), x + k % (2 * MARKER_OFF + 1)
            found.append((float(near[k]), x + width // 2, y + height // 2))
    return sorted(found, reverse=True)


def read_markers(image, ranged=True):
    """Every blue seed marker on screen, with the distance printed under it if `ranged`."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return []
    found = find_markers(image)
    markers = [_marker(image, x, y, ranged) for value, x, y in found if value >= MARKER_FITS][:3]
    if not markers and ranged:
        # The stars of a chest under the rider cover the marker: nine looks of 12-24
        left, top, right, bottom = MARKER_UNDER
        for _, x, y in found:
            if left < x < right and top < y < bottom:
                marker = _marker(image, x, y, False)
                if marker.bottom and marker.radius <= 1.03:
                    marker = _marker(image, x, y, True)
                    if marker.metres is not None:
                        return [marker]
    return markers


def _marker(image, x, y, ranged):
    return Marker(x, y, read_range(image, x, y) if ranged else None)


_SPEED = SpeedShown()


def read_speed(image, now):
    """
    The speed on the HUD, m/s. Up to 12-25 it was read once and taken for every later one: the pictures were told apart
    by their white px, and the digits are green.
    """
    speed = _SPEED.read(image, now)
    if speed is None:
        speed = OCR_SPEED.ocr_single_line(image)
        if speed >= 300:
            _SPEED.learn(image, now, speed)
    return speed / 100.


def marker_place(here, seed, rise, camera):
    """
    Where the marker of a seed `rise` metres over the rider is drawn, in half axes of MARKER_EDGE from its centre.
    Out of the view it sits on that ring, a seed behind the camera on its true side. Over 176 frames of the ten rounds
    of 12-24 the middle error is .04, nine of ten are under .17. `rise` and `camera` may be arrays.
    """
    yaw, pitch = np.radians(camera), math.radians(CAMERA_PITCH)
    dx, dz = seed[0] - here[0], seed[1] - here[1]
    forward = dx * np.sin(yaw) + dz * np.cos(yaw) + CAMERA_BACK
    side = dx * np.cos(yaw) - dz * np.sin(yaw)
    depth = forward * math.cos(pitch) - rise * math.sin(pitch)
    up = forward * math.sin(pitch) + rise * math.cos(pitch)
    cx, cy, a, b = MARKER_EDGE
    scale = FOCAL / np.maximum(np.abs(depth), .3)
    u, v = (640 + scale * side - cx) / a, (360 - scale * up - cy) / b
    radius = np.hypot(u, v)
    onto = np.where((depth <= 0) | (radius > 1.), np.maximum(radius, 1e-6), 1.)
    return u / onto, v / onto


def marker_error(marker, here, seed, camera):
    """
    How far off the marker is drawn from the place of this seed at the printed range, over or under the rider. The
    range is cut to whole metres, and the view may read up to 15 degrees off: straight behind the camera the marker
    changes sides within a few degrees.
    """
    planar = math.dist(here, seed[:2])
    gap = np.sqrt(np.maximum(0., (marker.metres + np.array((0., .5, 1.))) ** 2 - planar ** 2))
    u, v = marker_place(here, seed, np.concatenate((gap, -gap))[:, None] - FEET, camera + MARKER_YAW)
    error = np.hypot(u - marker.place[0], v - marker.place[1]).min()
    # A range shorter than the planar distance is not that seed's either
    return float(error) + .15 * max(0., planar - marker.metres - 1.)


class Scene:
    """
    If the picture stands still: then she does not move, whatever the inputs are and the model says. 12061, 12-25
    07:25:08-26:10: held up under an ornament of stone and pushed against its foot, for 45 s believed on her way up.
    """
    SIZE = 160, 90
    # Without the HUD, and without her and her wings in the middle, in that size
    PARTS = ((24, 12, 52, 78), (0, 32, 24, 78), (108, 12, 128, 78))
    # Light and dark differ by so much at an edge, that many of them have to be there, and what stands still changes
    # less there: 0 to 2 while she stands (5 films of 12-25), 3 to 60 from look to look while she moves
    EDGE = 16
    EDGES = 100
    CHANGE = 2.

    def __init__(self):
        self.last = None

    def still(self, image, now):
        """
        Returns:
            bool: If nothing moved since the last look. False too without one or where there is nothing to see. The same
                picture once more is no new look: the game or the stream hangs
        """
        if getattr(image, 'shape', None) != (720, 1280, 3):
            return False
        gray = cv2.resize(cv2.cvtColor(image, cv2.COLOR_RGB2GRAY), self.SIZE, interpolation=cv2.INTER_AREA)
        gray = gray.astype(np.int16)
        if self.last is not None and np.array_equal(gray, self.last[0]):
            return False
        last, self.last = self.last, (gray, now)
        if last is None or now - last[1] < .1:
            return False
        changes = []
        for x1, y1, x2, y2 in self.PARTS:
            old, new = last[0][y1:y2, x1:x2], gray[y1:y2, x1:x2]
            edge = np.abs(old[1:-1, 2:] - old[1:-1, :-2]) + np.abs(old[2:, 1:-1] - old[:-2, 1:-1]) > self.EDGE
            changes.append(np.abs(new - old)[1:-1, 1:-1][edge])
        changes = np.concatenate(changes)
        return len(changes) >= self.EDGES and float(np.median(changes)) <= self.CHANGE


def _arc(centre, radius, begin, end, count=24):
    """Points on an arc, from one point on it to another"""
    a, b = (math.atan2(p[1] - centre[1], p[0] - centre[0]) for p in (begin, end))
    return [(centre[0] + radius * math.cos(t), centre[1] + radius * math.sin(t)) for t in np.linspace(a, b, count)]


def _across(points, centre, off=5.):
    """Places just inside and just outside of a flight button, over its edge"""
    out = []
    for x, y in points:
        length = math.dist((x, y), centre)
        ux, uy = (x - centre[0]) / length * off, (y - centre[1]) / length * off
        out.append(((x + ux, y + uy), (x - ux, y - uy)))
    return out


# The two flight buttons are parts of a ring round the run button
_EDGES = {
    1: _across(_arc((1019.8, 552.5), 117.6, (1028, 435), (1084, 454)), (1019.8, 552.5))
    + [((1029, y), (1018, y)) for y in range(388, 432, 3)],
    -1: _across(_arc((988.3, 532.1), 126.9, (1095, 463), (1115, 521)), (988.3, 532.1))
    + [((x, 519), (x, 531)) for x in range(1120, 1165, 3)],
}
_EDGES = {k: np.round(np.array(v)).astype(int) for k, v in _EDGES.items()}
# A button darkens what is behind it to this part. One that is held down is blue on top: blue over red, -10 to 10
# without and 30 to 55 with it (425 pictures of 14 races)
BUTTON_DARK = .62
BUTTON_FREE, BUTTON_HELD = 14., 26.


def read_button(image):
    """
    Returns:
        int | None: The flight button that is held down in the game, 1 up, -1 down, 0 none. None if it is not clear, for
            the first tenths of a second the blue fades in and out
    """
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return None
    held = {}
    for button, edge in _EDGES.items():
        (x1, y1), (x2, y2) = edge.min(axis=(0, 1)) - 1, edge.max(axis=(0, 1)) + 2
        part = cv2.blur(image[y1:y2, x1:x2], (3, 3)).astype(np.float32)
        at = edge - (x1, y1)
        inside, outside = part[at[:, 0, 1], at[:, 0, 0]], part[at[:, 1, 1], at[:, 1, 0]]
        red, _, blue = np.median(inside - BUTTON_DARK * outside, axis=0)
        held[button] = blue - red
    if max(held.values()) < BUTTON_FREE:
        return 0
    button = max(held, key=held.get)
    return button if held[button] > BUTTON_HELD and held[-button] < BUTTON_FREE else None
