"""
T02: what a picture of the race shows, read without OCR: the marker over the next seed with its range, the flight button
that is held down, and if anything moves at all.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

import cv2
import numpy as np
from alasio.base.image.imfile import crop

from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from module.ocr.ocr import Digit
from tasks.explore.minigames.race_ascent import OCR_SEED_METRES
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


def read_markers(image, ranged=True):
    """Every blue seed marker on screen, with the distance printed under it if `ranged`."""
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return []
    button = get_button(MG_RACE_SEED)
    markers = []
    for hit in button.match_multi(image, similarity=.85, search=MARKER_SEARCH)[:3]:
        markers.append(_marker(image, hit, ranged))
    if not markers and ranged:
        # The stars of a chest under the rider cover the marker: nine looks of 12-24 matched .57 to .84 there
        for hit in button.match_multi(image, similarity=.57, search=MARKER_UNDER):
            place = _marker(image, hit, False)
            if place.bottom and place.radius <= 1.03:
                marker = _marker(image, hit, True)
                if marker.metres is not None:
                    return [marker]
    return markers


def _marker(image, hit, ranged):
    x1, y1, x2, y2 = hit.area
    x, y = (x1 + x2) // 2, (y1 + y2) // 2
    label = image[y + 11:y + 28, x - 20:x + 20]
    return Marker(x, y, _read_range(label) if ranged and label.shape == (17, 40, 3) else None)


_RANGES = {}


def _read_range(label):
    """The printed range, OCR only for text pixels not seen recently: a hovering rider repeats them."""
    key = (cv2.cvtColor(label, cv2.COLOR_RGB2GRAY) > 200).tobytes()
    if key in _RANGES:
        return _RANGES[key]
    canvas = np.zeros((100, 240, 3), dtype=np.uint8)
    canvas[8:93, 20:220] = cv2.resize(label, (200, 85), interpolation=cv2.INTER_CUBIC)
    text = OCR_SEED_METRES.ocr_single_line(canvas).replace(' ', '')
    match = re.fullmatch(r'(\d{1,3})m', text)
    metres = int(match[1]) if match else None
    if len(_RANGES) >= 64:
        _RANGES.clear()
    _RANGES[key] = metres
    return metres


_SPEEDS = {}


def read_speed(image):
    """
    The speed on the HUD, m/s. OCR only for text not seen before: she flies at four speeds, and 116 looks of a round
    had four pictures of them.
    """
    key = (cv2.cvtColor(crop(image, OCR_SPEED.area, copy=False), cv2.COLOR_RGB2GRAY) > 240).tobytes()
    if key not in _SPEEDS:
        if len(_SPEEDS) >= 64:
            _SPEEDS.clear()
        _SPEEDS[key] = OCR_SPEED.ocr_single_line(image) / 100.
    return _SPEEDS[key]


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
            bool: If nothing moved since the last look. False too without one or where there is nothing to see
        """
        if getattr(image, 'shape', None) != (720, 1280, 3):
            return False
        gray = cv2.resize(cv2.cvtColor(image, cv2.COLOR_RGB2GRAY), self.SIZE, interpolation=cv2.INTER_AREA)
        gray = gray.astype(np.int16)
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
