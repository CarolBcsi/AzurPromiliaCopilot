"""T02: fly a course seed by seed in three dimensions.

The minimap gives the place and the yaw of the view, the game data every seed and ring in (x, z, height), the counter
how many seeds are taken. Between two pictures the model of the mount (race_motion) carries place, direction, speed and
height on, with the inputs on their way, and every look it flies some thirty ways through the next three places ahead
and sends the first inputs of the soonest.

The height is the one quantity the screen does not show. The model knows it for as long as it knows the inputs. The blue
marker over the next seed corrects it: it shows the range, so with the distance on the map the vertical gap, and its row
on the screen the side, a seed under the rider sits on the bottom edge of the view.

Up to 12-24 the pilot believed in a turning circle, a slower speed at a smaller push, a mount that does not turn back
against the view, and guessed the rates of the flight buttons. None of that is so (race_motion), and what it flew
against it, slow circles, brakes and pulses beside a seed, was most of the time of a round.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

import cv2
import numpy as np
from alasio.base.image.imfile import crop
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.race_result.asset import MG_RACE_CLEARED
from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from module.device.control import TouchBuilder
from module.ocr.ocr import Digit
from tasks.explore.minigames.race import _active, _score
from tasks.explore.minigames.race_ascent import OCR_SEED_METRES
from tasks.explore.minigames.race_motion import CRUISE, DELAY, UPRIGHT, Motion, best_inputs, wrap
from tasks.map.control.joystick import CONTACT_ACTION, FLY_DOWN_BUTTON, FLY_UP_BUTTON
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.const import CAMERA_FOCAL
from tasks.map.resource.resource import angle_diff, bearing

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
# Passed this near, metres aside, a seed should have counted
PICKUP = 2.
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


class Altitude:
    """
    Height of the rider: how likely every height of a ladder is that moves with her. The model of the flight (Motion)
    carries it on, a seed taken narrows it, and a look at the marker weighs every height by where the marker is drawn
    from there and by its range. A marker that fits over and under the seed keeps both heights until one fits better.

    Up to 12-24 it was one number: the marker's row corrected it, the range set it to the nearer one of two heights, and
    rules decided which side a seed out of the view was on, and when a jump was believed. 20017 12-24 19:24:52-25:09
    flew 17 m over a seed with it, 20134 changed the side on every look.
    """

    # The ladder, metres
    STEP = .25
    SPAN = 60.
    # A seed counts within this many metres above and below her, the count shows some tenths of a second later
    TAKEN = 1.6
    LATE = .8
    # How well a look fits: the marker's place in half axes of MARKER_EDGE, its range in metres with .5 m of the fix,
    # and what is left to a height that does not fit, for a misread
    PLACE = .1
    RANGE = .7
    MISREAD = .05
    # Every height stays this likely, those near her more
    REST = 1e-4
    NEAR = 15.
    # Looks closer together than this see the same picture, seconds
    FRESH = .3
    # How often something holds her up where the model has her climb. 12061, 12-25 05:39:34: pressed against a tower for
    # 3 s, believed 32 m higher, and she stopped climbing under the seed
    HELD = .1
    # And how often she does move although the picture stands still
    MOVES = .05

    def __init__(self, height):
        self.steps = np.arange(-self.SPAN, self.SPAN + self.STEP / 2, self.STEP)
        self.heights = height + self.steps
        self.chance = np.zeros(len(self.steps))
        self.height = float(height)
        # Metres the model moved her since the start, the ladder before the last seed taken, and when a marker was read
        self.moved = 0.
        self.before = None
        self.looked = -math.inf
        self._weigh(np.exp(-.5 * self.steps ** 2), fresh=True)

    def _weigh(self, fit, fresh=False):
        chance = fit if fresh else self.chance * fit
        chance = chance / chance.max()
        top = self.heights[chance.argmax()]
        self.chance = chance + self.REST * np.exp(-np.abs(self.heights - top) / self.NEAR)
        near = np.abs(self.heights - top) <= 1.5
        self.height = float(np.average(self.heights[near], weights=self.chance[near]))
        rungs = round((self.height - self.heights[len(self.steps) // 2]) / self.STEP)
        if abs(rungs) * self.STEP > self.SPAN / 4:
            # The ladder goes with the model, whether she does or not. Under a canopy the button was pressed again and
            # again, and after 60 m the height she was held at was not on it any more (simulated, 10041)
            heights = self.heights + rungs * self.STEP
            self.chance = np.interp(heights, self.heights, self.chance, left=self.chance[0], right=self.chance[-1])
            self.heights = heights

    def move(self, change, seconds, still=False):
        """What the model says for the time since the last picture, or something held her where she was"""
        if still:
            moved = np.interp(self.heights - change, self.heights, self.chance, left=0., right=0.)
            self.chance = (1. - self.MOVES) * self.chance + self.MOVES * moved
            return
        still = np.interp(self.heights + change, self.heights, self.chance, left=0., right=0.)
        self.heights = self.heights + change
        self.height += change
        self.moved += change
        sigma = math.sqrt(.6 * seconds + (.25 * change) ** 2) / self.STEP
        if sigma > .2:
            reach = np.arange(-math.ceil(3. * sigma), math.ceil(3. * sigma) + 1)
            kernel = np.exp(-.5 * (reach / sigma) ** 2)
            self.chance = np.convolve(self.chance, kernel / kernel.sum(), 'same')
        if abs(change) > self.STEP:
            self.chance = (1. - self.HELD) * self.chance + self.HELD * still

    def anchor(self, height):
        """A seed taken: she is at its height, or nearly"""
        self.before = self.heights, self.chance, self.moved
        self._take(height)

    def _take(self, height):
        heights = height + self.steps
        self.chance = np.interp(heights, self.heights, self.chance) + .01
        self.heights = heights
        self._weigh(np.exp(-.5 * (np.maximum(0., np.abs(self.steps) - self.TAKEN) / self.LATE) ** 2))

    def correct(self, height):
        """The last seed taken was another one, at this height"""
        if self.before is None:
            return
        self.heights, self.chance, moved = self.before
        self._take(height)
        self.heights = self.heights + self.moved - moved
        self.height += self.moved - moved

    def missed(self, moved, height):
        """She went through a seed at this height, when the model had moved her so far, and it did not count"""
        then = self.heights - (self.moved - moved)
        self._weigh(np.where(np.abs(then - height) <= self.TAKEN, .1, 1.))

    def under(self, height):
        """Something stands in her way that ends at this height"""
        self._weigh(np.where(self.heights < height, 1., 1e-5))

    def measure(self, marker, here, seed, camera, now):
        """
        Args:
            marker (Marker): Of this seed
            here: Place of the rider (x, z)
            seed: (x, z, height)
            camera: Yaw of the view, degrees
            now (float): Seconds
        """
        rise = seed[2] - self.heights
        u, v = marker_place(here, seed, rise[:, None], camera + self._YAW)
        off = np.hypot(u - marker.place[0], v - marker.place[1])
        fit = np.exp(-.5 * (off / self.PLACE) ** 2) @ self._YAW_CHANCE + self.MISREAD
        if marker.metres is not None:
            distance = np.hypot(math.dist(here, seed[:2]), rise + FEET)
            fit = fit * (np.exp(-.5 * ((distance - marker.metres - .5) / self.RANGE) ** 2) + self.MISREAD)
        self._weigh(fit ** min(1., (now - self.looked) / self.FRESH))
        self.looked = now

    # The view may read some degrees off
    _YAW = np.arange(-15., 16., 5.)
    _YAW_CHANCE = np.exp(-.5 * (_YAW / 6.) ** 2) / np.exp(-.5 * (_YAW / 6.) ** 2).sum()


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


def _line_distance(point, a, b):
    """Distance of a point from the segment a-b, planar metres."""
    dx, dz = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dz * dz
    t = 0. if not length else max(0., min(1., ((point[0] - a[0]) * dx + (point[1] - a[1]) * dz) / length))
    return math.dist(point, (a[0] + t * dx, a[1] + t * dz))


def flat(place):
    """A place with its height as it counts for a seed"""
    return place[0], place[1], UPRIGHT * place[2]


def closest(a, b, point):
    """Distance of a place from the way between two others, metres"""
    way, off = [q - p for p, q in zip(a, b)], [q - p for p, q in zip(a, point)]
    length = sum(w * w for w in way)
    t = 0. if not length else max(0., min(1., sum(w * o for w, o in zip(way, off)) / length))
    return math.dist(point, [p + t * w for p, w in zip(a, way)])


class CameraFilter:
    """
    The minimap cone can misread by 60-110 degrees for a frame, and flip by about 180 degrees for
    many frames while the mount hovers. Follow agreeing readings only, a jump after AGREE of them over AGREE_TIME
    seconds: a misread lasts as long as the ground under it, and a drag takes about a second to turn the view.
    """

    JUMP = 25.
    AGREE = 3
    AGREE_TIME = 1.2

    def __init__(self):
        self.camera = None
        self.pending = []
        self.since = 0.

    def update(self, reading, now):
        if reading is None:
            return self.camera
        if self.camera is None or abs(angle_diff(reading, self.camera)) <= self.JUMP:
            self.camera = reading if self.camera is None else (self.camera + angle_diff(reading, self.camera) / 2) % 360
            self.pending = []
            return self.camera
        if self.pending and abs(angle_diff(reading, self.pending[-1])) > 15.:
            self.pending = []
        if not self.pending:
            self.since = now
        self.pending.append(reading)
        if len(self.pending) >= self.AGREE and now - self.since >= self.AGREE_TIME:
            self.camera, self.pending = reading, []
        return self.camera


def _clock_running(ui):
    """The race clock is on screen: the race is still on, whatever the challenge HUD check says."""
    from tasks.explore.minigames.race import OCR_RACE_CLOCK

    image = ui.device.image
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return False
    return re.fullmatch(r'\d{2}[:：][0-5]\d', OCR_RACE_CLOCK.ocr_single_line(image).replace(' ', '')) is not None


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


def fly_pulse(device, direction, seconds):
    """Press a flight button for a measured time, shorter than a frame."""
    button = FLY_UP_BUTTON if direction > 0 else FLY_DOWN_BUTTON
    TouchBuilder(device, contact=CONTACT_ACTION).down(*button).commit().wait(int(seconds * 1000)).up().commit().send()


class Pilot:
    """Fly through every remaining seed of a course. The counter decides which seed is next."""

    # Planar distance and height tolerance at a seed, metres
    LEVEL = .8
    # Seconds without planar motion while steering before pressing the stick again, then climbing
    STALL = .9
    # Seconds without a place on the minimap flown by the model, then she stands still, and until that is reported
    BLIND = 1.2
    LOST = 3.
    # Metres from her last place a place the minimap finds twice but does not confirm may be
    FOUND_NEAR = 12.
    # Seconds the model may tell the minimap where to look, without a place that stands out on the map in between, and
    # how far off the model a place can be, metres, and that many more for every second since the last one
    NEAR_TIME = 12.
    STRAY, FASTEST = 8., 14.
    # Read the counter, and the marker's range, on every frame this close to the seed, planar metres
    COUNT_NEAR = 10.
    RANGE_NEAR = 25.
    # Turn the camera to a seed this far off the view, at most once per VIEW_INTERVAL seconds,
    # within 3 m of it only when behind
    VIEW_ANGLE = 35.
    VIEW_BEHIND = 110.
    VIEW_INTERVAL = 1.2
    # A counter jump of more than one needs the rider this close to its last seed, metres; LOWER frames
    # of a lower count correct a booked misread
    JUMP_NEAR = 25.
    LOWER = 3
    # Seconds a jump of the counter, and a lower count, have to be read for
    JUMP_TIME = .6
    LOWER_TIME = 1.2
    # The marker is another seed's: within SHOWN_FIT of its place and further off that of the seed flown to by SHOWN_OFF
    # (marker_error), on SHOWN_READS readings, two of three in SHOWN_WINDOW seconds, over SHOWN_TIME seconds
    SHOWN_FIT = .2
    SHOWN_OFF = .25
    SHOWN_READS = 3
    SHOWN_TIME = .4
    SHOWN_WINDOW = 1.5
    # Frames in a row off the world HUD before leaving the round
    AWAY = 3
    # How far past the seed's height a vertical escape goes, metres; ESCAPE_CLIMB for the climb over an
    # obstacle the grid does not know (a tree, a rock)
    ESCAPE_CLIMB = 15.
    ESCAPE_HEIGHT = 5.
    # She moves again so far from where she stalled, and is past the obstacle there, metres
    FREE = 1.5
    OVER = 6.
    # The other side of the seed is only tried with less than this to its height, metres
    NEAR_GAP = 6.

    def __init__(self, ui, course, timer, stick, *, index=0, height=None):
        self.ui, self.course, self.timer, self.stick = ui, course, timer, stick
        self.seeds = course.seeds
        # The seeds taken, in the order they were, as many as the counter reads
        self.taken = list(range(index))
        # (when, seeds it fits) of the last readings of a marker that is not the seed flown to
        self.shown = []
        if height is None:
            height = course.seeds[index - 1][2] if index else course.start[2]
        # Seeds with a ring round them, and the rings on the way to a seed
        self.ringed, self.loose = self._rings()
        self.altitude = Altitude(height)
        self.camera = CameraFilter()
        self.motion = Motion()
        self.vertical = 0
        # World direction of the stick, for the log
        self.pushed = None
        self.previous = None
        self.pending = None
        # (place, when) the minimap found her last without confirming it
        self.found = None
        # When her place was known last, and when the minimap knew it without the model
        self.seen = self.sure = -math.inf
        self.pending_since = self.lower_since = 0.
        # (seed, when, metres moved in height) she went through by the estimate, the counter does not show it yet
        self.passed = None
        # When the speed was read last
        self.clocked = -math.inf
        self.stall = None
        self.stalls = 0
        # Planned way round an obstacle to the seed (x, z, height)
        self.detour = []
        # (until, vertical input, steering offset, where it stalled) while getting free of an obstacle
        self.escape = None
        # Steps left in the current escape cycle
        self.escapes = []
        self.frame = .4
        self.last = None
        self.view = None
        # Lower counter readings in a row, and their value
        self.lower, self.lowered = 0, None
        # Frames since the counter was read
        self.unread = 0
        # Where it flew, a place every 2 m, and (since when, where, range, button) of a height that does not change
        self.trail = []
        self.scene = Scene()
        # Since when the picture stands still while she is steered, and while the button up is in effect
        self.held = self.under = None
        # (from where, world direction) of the ways out from under something, and if she is on one
        self.tried = []
        self.leaving = False

    def _rings(self):
        places = [self.course.start, *self.seeds]
        ringed, loose = set(), {}
        for ring in self.course.rings:
            near = min(range(self.total), key=lambda i: math.dist(ring, self.seeds[i]))
            if math.dist(ring, self.seeds[near]) <= self.REACH:
                ringed.add(near)
                continue
            more, leg = min((math.dist(a, ring) + math.dist(ring, b) - math.dist(a, b), i)
                            for i, (a, b) in enumerate(zip(places, self.seeds)))
            if more <= self.ROUND:
                loose.setdefault(leg, []).append(ring)
        return ringed, {i: sorted(r, key=lambda p: math.dist(p, places[i])) for i, r in loose.items()}

    @property
    def total(self):
        return len(self.seeds)

    @property
    def count(self):
        return len(self.taken)

    @property
    def left(self):
        """The seeds not taken yet, in the order of the course"""
        return [i for i in range(self.total) if i not in self.taken]

    @property
    def index(self):
        """
        The seed to fly to: the first one not taken, the marker shows it. Every seed of the course can be taken at any
        time and the counter only says how many are. 10041 12-24 15:45:46: seed 14 passed at 3.7 m without a count, seed
        15 taken 0.4 s later as the fourteenth, and the pilot looked for it again for 36 s with the marker at seed 14,
        11 m away. 20118 lost four rounds the same way.
        """
        return next(iter(self.left), self.total)

    @property
    def after(self):
        """The seed to fly to once the next one is taken, None at the last one"""
        return next((self.seeds[i] for i in self.left[1:]), None)

    def _count(self, score, now):
        """
        Book the counter: one more at once, a larger jump only when read twice and the rider is by its
        last seed. PL20040 10:10:24: 1/15 read as 10/15 on two frames 1 s into the round, and the pilot
        flew for seed 11, 168 m off, while the counter showed 1/15 for the rest of the round. A lower
        count read on LOWER frames in a row corrects a booked misread.
        """
        if score is not None and score < self.count:
            if score != self.lowered:
                self.lower, self.lower_since = 0, now
            self.lower += 1
            self.lowered = score
            if self.lower >= self.LOWER and now - self.lower_since >= self.LOWER_TIME and score >= 1:
                logger.warning(f'T02: counter reads {score}/{self.total} under {self.count}, taking it')
                self.taken, self.lower, self.lowered = self.taken[:score], 0, None
                self.shown = []
                self.detour, self.escape, self.escapes = [], None, []
            return False
        self.lower, self.lowered = 0, None
        if score is None or score <= self.count or score > self.total:
            self.pending = None
            return False
        # Very likely the next one. If it was not, the marker tells (_other_seed)
        took = self.left[:score - self.count]
        jump = len(took) > 1
        if jump or score == self.total:
            # The last one ends the round here, so it is read twice too, or the HUD goes
            if score != self.pending:
                self.pending, self.pending_since = score, now
                return False
            if jump and now - self.pending_since < self.JUMP_TIME:
                return False
            if self.previous is not None and math.dist(self.previous[1], self.seeds[took[-1]][:2]) > self.JUMP_NEAR:
                # Read twice, yet nowhere near the seed it would have just taken
                self.pending = None
                return False
        self.pending = None
        self.taken += took
        self.shown = []
        self.altitude.anchor(self.seeds[took[-1]][2])
        self.passed = None
        self.stalls = 0
        self.escapes = []
        self.escape = None
        self.detour = []
        return True

    def _errors(self, marker, here, camera):
        """marker_error of every seed it can be. Those before the one shown are all taken, so not one far ahead"""
        return {i: marker_error(marker, here, self.seeds[i], camera) for i in range(min(self.count + 1, self.total))}

    def _other_seed(self, markers, here, camera, now):
        """
        The marker always shows the first seed not taken. Where it is drawn and its range tell which one that is, at
        any height of the rider: a seed taken for counted is still there, or the one flown to is gone.

        Returns:
            bool: If the marker on this look is another seed's
        """
        markers = [m for m in markers if m.metres is not None]
        if len(markers) != 1:
            return False
        off, fits = {}, set()
        first = marker_error(markers[0], here, self.seeds[self.index], camera)
        if first >= self.SHOWN_OFF:
            off = self._errors(markers[0], here, camera)
            fits = {i for i, e in off.items() if e <= min(self.SHOWN_FIT, first - self.SHOWN_OFF)}
        self.shown = [(t, f) for t, f in self.shown if now - t <= self.SHOWN_WINDOW] + [(now, fits)]
        for i in sorted(fits, key=off.get):
            looks = [t for t, f in self.shown if i in f]
            if (len(looks) >= self.SHOWN_READS and now - looks[0] >= self.SHOWN_TIME
                    and 3 * len(looks) >= 2 * sum(t >= looks[0] for t, _ in self.shown)):
                self._shows(i)
                break
        return bool(fits)

    def _shows(self, i):
        """The marker is at seed `i`: every seed before it is taken, it is not, another one was instead"""
        count, first = self.count, self.index
        later = [k for k in self.taken if k > i]
        if len(later) < count - i:
            place = self.previous[1] if self.previous is not None else self.seeds[i][:2]
            later += sorted((k for k in range(i + 1, self.total) if k not in later),
                            key=lambda k: (k != first, math.dist(place, self.seeds[k][:2])))
        later = later[:count - i]
        new = [k for k in later if k not in self.taken]
        self.taken = [*range(i), *later]
        if new:
            self.altitude.correct(self.seeds[new[-1]][2])
        logger.info(f'T02: the marker shows seed {i + 1}, not {first + 1}, taken instead: '
                    f'{", ".join(str(k + 1) for k in later) or "none"}')
        self.shown = []
        self.stall = self.held = self.under = self.passed = None
        self.stalls = 0
        self.detour, self.escape, self.escapes = [], None, []

    def _counter_due(self, planar):
        """
        Read the counter near the seed, else every third frame. Counter and range OCR took 0.3-0.9 s
        of each 1.3-2.5 s frame on the first live run (2026-12-15 07:25), on a mount covering 15 m.
        A pickup only happens at the seed; a skipped read is caught on a later frame.
        """
        self.unread += 1
        if planar is not None and planar > self.COUNT_NEAR and self.unread < 3 and self.pending is None:
            return False
        self.unread = 0
        return True

    def _set_vertical(self, want):
        if want == self.vertical:
            if want:
                self.stick.action_keepalive()
            return
        self.stick.fly_vertical_release()
        if want > 0:
            self.stick.fly_up_hold()
        elif want < 0:
            self.stick.fly_down_hold()
        self.motion.send(self.timer.current_time(), button=want)
        self.vertical = want

    def _pulse(self, button, seconds):
        """A flight button pressed for a time shorter than a look: the touch itself measures it"""
        self._set_vertical(0)
        now = self.timer.current_time()
        fly_pulse(self.ui.device, button, seconds)
        self.motion.send(now, button=button)
        self.motion.send(now + seconds, button=0)

    def _push(self, direction):
        """The stick towards a world direction, by the view as it is when the push takes effect"""
        now, self.pushed = self.timer.current_time(), direction % 360
        self.stick.camera = view = self.motion.view_at(now + DELAY + .1)
        self.stick.steer(direction % 360)
        self.motion.send(now, stick=wrap(direction - view))

    # How near a ring gives its speed, metres, and the seconds between two readings of the speed
    RING_NEAR = 2.
    CLOCK = .5

    def _read_speed(self, here, now):
        """
        The rings are known, the HUD shows what they gave: 8.05 to 9.26 m/s, half as much again after a ring, and
        anything while she starts or stops.
        """
        place = *here, self.altitude.height
        if any(math.dist(place, ring) <= self.RING_NEAR for ring in self.course.rings):
            self.motion.ringed = now
        if now - self.clocked < self.CLOCK or self.stick.point is None:
            return
        self.clocked = now
        self.motion.clock(read_speed(self.ui.device.image), now)

    def _let_go(self):
        self.pushed = None
        self.stick.release()
        self.motion.send(self.timer.current_time(), stick=None)

    def _release(self):
        self._let_go()
        self._set_vertical(0)

    # Seconds the picture may stand still with an input in effect, and how far out from under something, metres
    HELD = .5
    OUT = 8.

    def _against(self, still, span, now):
        """
        If the picture stands still although she is steered: since when, and since when with the button up.
        """
        stick, button = self.motion.acting(now - span)
        if not still or stick is None and not button:
            self.held = self.under = None
            return
        if self.held is None:
            self.held = now - span
        if button <= 0:
            self.under = None
        elif self.under is None:
            self.under = now - span

    def _get_out(self, here, seed):
        """
        The button up does nothing: something is over her. Out from under it, the way she came or away from the seed,
        up there, and to the seed at its height. 20017 12-22 18:37:03-38:10: a minute under an arch, 12061 12-25.
        """
        away = bearing(seed, here)
        came = next((bearing(here, p) for p in reversed(self.trail) if math.dist(p, here) >= self.OUT / 2), away)
        tried = [way for place, way in self.tried if math.dist(place, here) < self.OUT / 2]
        ways = [w for w in (came, away, away + 70., away - 70., away + 140., away - 140.)
                if all(abs(angle_diff(w, t)) > 40. for t in tried)]
        if not ways:
            self.tried, ways = [], [away]
        way = ways[0] % 360.
        self.tried = [*self.tried[-9:], (here, way)]
        rad = math.radians(way)
        out = here[0] + self.OUT * math.sin(rad), here[1] + self.OUT * math.cos(rad)
        self.detour = [(*out, self.altitude.height, math.inf), (*out, seed[2] + 1., 1.5)]
        self.leaving = True
        self.escape, self.escapes, self.stall, self.held, self.under = None, [], None, None, None
        logger.info(f'T02: something is over her at {here}, out from under it towards {way:.0f}')

    def _marker_camera(self, here, seed, marker, camera):
        """
        The view's yaw from where the seed's marker sits on screen, the camera CAMERA_BACK behind the
        rider. PL20039 08:19-08:20: the minimap cone was 4-42 degrees off it, and orbs went by 3-6 m
        aside on the way in.

        Returns:
            float | None: Yaw in degrees, None unless the marker is in view well in front
        """
        # Off the middle the game draws the marker on its edge ring before the seed leaves the view:
        # PL20116 12:47-12:49 read x 1000-1050 for a seed further out and circled orb 2 for 3 minutes
        if (marker.edge is not None or marker.metres is None or abs(marker.x - 640) > 300
                or math.dist(here, seed[:2]) < 2.5):
            return None
        yaw = camera
        for _ in range(4):
            rad = math.radians(yaw)
            eye = here[0] - CAMERA_BACK * math.sin(rad), here[1] - CAMERA_BACK * math.cos(rad)
            towards = bearing(eye, seed)
            if abs(angle_diff(towards, yaw)) > 60.:
                return None
            yaw = (towards - math.degrees(math.atan((marker.x - 640) / FOCAL))) % 360
        if abs(angle_diff(yaw, camera)) > 45.:
            return None
        return yaw

    def _pick(self, markers, here, seed, camera):
        """The seed's marker: a printed range that fits the planar distance, near the expected column."""
        planar = math.dist(here, seed[:2])
        relative = angle_diff(bearing(here, seed), camera)
        after = self.after
        best = None
        for marker in markers:
            if marker.metres is None:
                # Range not read on a far seed: only a marker in view where the seed should be
                if planar < 20. or marker.edge is not None or abs(relative) >= 45.:
                    continue
                column = 640 + FOCAL * math.tan(math.radians(relative))
                if abs(marker.x - column) <= 150 and (best is None or abs(marker.x - column) < best[0]):
                    best = abs(marker.x - column), marker
                continue
            if not planar - 2. <= marker.metres <= planar + 60.:
                continue
            if after is not None and planar < 8.:
                # Just past a pickup the marker moves on before the counter is read. A range that
                # fits the next seed far better is that seed's marker, not a height error here.
                height = self.altitude.height
                here_gap = abs(marker.metres + .5 - math.hypot(planar, seed[2] - height))
                after_gap = abs(marker.metres + .5 - math.hypot(math.dist(here, after[:2]), after[2] - height))
                if after_gap < 3. and after_gap < here_gap - 3.:
                    continue
            if abs(relative) < 45. and planar > 3. and marker.edge is None:
                column = 640 + FOCAL * math.tan(math.radians(relative))
                if abs(marker.x - column) > 220:
                    continue
                score = abs(marker.x - column)
            else:
                score = 1000.
            if best is None or score < best[0]:
                best = score, marker
        return best[1] if best else None

    def _view_due(self, here, seed, camera, now):
        """
        The view towards the seed, so that its marker shows how high it is. The mount flies any way off the view, and
        the turn takes her along: the stick is pushed by the view.

        Returns:
            float | None: Degrees to turn it by
        """
        target = self._waypoint(here, seed)
        error = angle_diff(bearing(here, target), camera)
        distance = math.dist(here, target)
        limit = self.VIEW_ANGLE if distance >= 3. else self.VIEW_BEHIND
        if (abs(error) <= limit or distance < .5 or self.leaving
                or (self.view is not None and now - self.view < self.VIEW_INTERVAL)):
            return None
        return max(-126., min(126., error))

    def _turn_view(self, camera, degree, now):
        self.stick.camera_turn(degree)
        self.view = now
        # Expect the view where the turn should have put it. PL10053 17:35:15-45: taking the next cone
        # reading as it came, misread or flipped by 110-150 degrees, set off the next 90 degree turn,
        # round and round 25-38 m from orb 4 for 30 s. A reading far off it needs AGREE frames.
        self.camera.camera = (camera + degree) % 360
        self.camera.pending = []
        self.stall = None

    # A seed counts from this near for the plan, metres: .4 m of the fix and .5 m of the height are kept off 3 m
    REACH = 2.4
    # And a ring, which gives the speed
    THROUGH = 1.7
    # Metres of a way round for a ring that stands on the way to a seed
    ROUND = 4.
    # Longest pulse of a flight button, seconds: she flies blind in it
    PULSE = .25
    # Metres over the top of an obstacle
    CLEAR = 1.5
    # Seconds until the counter shows a seed
    COUNTED = .8

    def _route(self, here, place):
        """
        Args:
            here: Place on the picture (x, z)
            place: Place and height when the next inputs take effect

        Returns:
            list: The next up to three places to pass (x, z, height, how near)
        """
        self._waypoint(here, self.seeds[self.index])
        if self.detour:
            return [(*p[:3], self.REACH) for p in (*self.detour, self.seeds[self.index])][:3]
        left = self.left[:4]
        off = closest(flat((*here, self.altitude.height)), flat(place), flat(self.seeds[left[0]]))
        if len(left) > 1 and (self.passed is not None and self.passed[0] == self.index or off <= self.REACH):
            # Through it already, only the counter does not show it yet
            left = left[1:]
        route, start = [], here
        for i in left:
            seed = self.seeds[i]
            route += self._over(start, seed, self.altitude.height if start is here else -math.inf)
            for ring in self.loose.get(i, ()):
                if start is not here or math.dist(here, seed[:2]) > math.dist(ring[:2], seed[:2]) + 1.:
                    route.append((*ring, self.THROUGH))
            route.append((*seed, self.THROUGH if i in self.ringed else self.REACH))
            start = seed
        return route[:3]

    def _over(self, start, seed, height):
        """The way over what stands between two places: up where the climb is free, down on the other side"""
        for obstacle in self.course.obstacles:
            if obstacle.between(start, seed):
                up, down = ((*obstacle.place(p), obstacle.top + self.CLEAR, self.CLEAR) for p in (start, seed))
                return [down] if height >= obstacle.top + .5 else [up, down]
        return []

    def _stalled(self, here, now):
        """The stick is pushed, but she has been at the same place for STALL seconds, or the picture stands still"""
        if self.stick.point is None:
            self.stall = None
        elif self.stall is None or math.dist(self.stall[1], here) > 1.:
            self.stall = now, here
        return self.stall is not None and now - self.stall[0] > self.STALL or self._holds(self.held, now)

    def _holds(self, since, now):
        return since is not None and now - since >= self.HELD

    def _fly(self, here, seed, now):
        """The inputs that bring her through this seed and the next ones soonest, tried out on the model of the mount"""
        if self._stalled(here, now):
            obstacle = next((o for o in self.course.obstacles if o.between(here, seed)), None)
            if obstacle is not None and self.altitude.height > obstacle.top - 6.:
                # Against it, so she is lower than believed
                self.altitude.under(obstacle.top - 3.)
                self.stall = None
                return 'against'
            self._escape(here, seed, seed[2] - self.altitude.height, now)
            return 'stall'
        sent = self.timer.current_time()
        state = self.motion.ahead(self.altitude.height, sent + DELAY - self.motion.time)
        targets = self._route(here, state[:3])
        push, button, _ = best_inputs(state, self.motion.cruise, targets,
                                      [(o.a, o.b, o.top) for o in self.course.obstacles])
        if push is None:
            self._let_go()
        else:
            self._push(push)
        self._lift(button, targets[0][2])
        return 'wait' if push is None else 'fly'

    def _lift(self, button, height):
        """A flight button for this look, or as long as it takes to come to rest at a height"""
        if button:
            want, seconds = self.motion.press(self.altitude.height, self.timer.current_time(), height)
            if want != button:
                button = 0
            elif seconds < min(self.frame, self.PULSE):
                self._pulse(button, max(.06, seconds))
                return
        self._set_vertical(button)

    def _get_free(self, here, seed, now):
        """On the way out of an obstacle: beside the way to the seed, and well past its height, no matter how far"""
        if (self.escape is None or not self.escape[1]) and self._stalled(here, now):
            self._escape(here, seed, seed[2] - self.altitude.height, now)
        rise = self._escape_rise(here, seed, seed[2] - self.altitude.height, now)
        aside = self.escape[2] if self.escape is not None and now < self.escape[0] else 0.
        self._push(bearing(here, self._waypoint(here, seed)) + aside)
        self._lift(0 if abs(rise) <= self.LEVEL or not self.ui.is_flying() else 1 if rise > 0 else -1,
                   self.altitude.height + rise)
        return 'free'

    def _waypoint(self, here, seed):
        """The next point of a planned way round an obstacle, else the seed."""
        while (self.detour and math.dist(here, self.detour[0][:2]) < 1.5
                and abs(self.detour[0][2] - self.altitude.height) <= self.detour[0][3]):
            self.detour.pop(0)
        if not self.detour:
            self.leaving = False
        return self.detour[0][:2] if self.detour else seed[:2]

    def _walk(self):
        nav_walk = getattr(self.ui, 'nav_walk', None)
        if not callable(nav_walk):
            return None
        try:
            return nav_walk(getattr(self.ui.minimap, 'plane', None))
        except Exception as e:
            logger.warning(f'T02: no walk grid: {e}')
            return None

    def _plan_detour(self, here, seed):
        """
        PL10041 17:31:48-32:41: stuck 50 s at the fallen trunk 12 m before orb 7. The walk grid has the
        way: along the water channel under the trunk, (-56.0,-361.2) and (-55.8,-359.7). Low seeds by
        an obstacle follow the planned ground or water way at the seed's height.
        """
        walk = self._walk()
        if walk is None:
            return False
        path = walk.plan(here, seed[:2])
        points = [tuple(p) for p in path.points[:-1] if math.dist(p, here) > 1.5]
        straight = math.dist(here, seed[:2])
        length = sum(math.dist(a, b) for a, b in zip((here, *path.points), path.points))
        # 20:16:57-18:31: from (-56.8,-367.3) the grid line is open water, yet the bank stops the rider
        # at z=-361; the planned way keeps to x=-55.8. Take it when it leaves the straight line.
        off = max((_line_distance(p, here, seed[:2]) for p in points), default=0.)
        if path.status not in ('mesh', 'grid') or off < .8 or length > 3. * straight + 10.:
            return False
        self.detour = [(*p, seed[2], math.inf) for p in points]
        self.leaving = False
        logger.info(f'T02: way round to seed {self.index + 1} via {points}')
        return True

    def _escape(self, here, seed, rise, now):
        """
        PL20134: the stick held from the countdown did not move the rider, press it again.
        PL10041: the rider stuck in the canopy of the tree over the river, and PL20039 between
        a roof and a tree. Then try the seed's side vertically, the other side, and both sides.
        """
        self.stalls += 1
        self.stall = self.held = None
        self._let_go()
        if not self.escapes:
            # A cycle: up over it, the seed's side vertically, decided before the first move changes the estimate, the
            # other side and aside, and the walk grid's way round last. PL10117 12-20 12:24-27: 150 s against a tree
            # or rock 35 m before orb 4 that the grid does not have; the mount flies, height clears it. 20039 12-24
            # 19:20:02: a crate on a crane, 4 s of pressing again and a step aside before the climb did nothing.
            # PL12061 21:31:16: 12 m under orb 4, the other vertical side dove 8 m more.
            towards = 1 if rise >= 0 else -1
            self.escapes = [(1, 0., self.ESCAPE_CLIMB), (0, 70.), (towards, 0.), (-towards, 0.), (0, -70.), 'detour']
            if abs(rise) >= self.NEAR_GAP:
                self.escapes.remove((-towards, 0.))
            if not self.count and len(self.trail) < 3:
                # Never moved: the stick held from the countdown on does nothing until it is pressed again
                self.escapes.insert(0, (0, 0.))
            if not self.ui.is_flying():
                # On the ground: no climbing, the grid's way round once pressing again failed
                self.escapes = [(0, 0.), 'detour', (0, 70.), (0, -70.)]
        step = self.escapes.pop(0)
        if step == 'detour':
            if self._plan_detour(here, seed):
                self.escape = None
                return
            if not self.escapes:
                self.escape = None
                return
            step = self.escapes.pop(0)
        vertical, offset = step[:2]
        size = step[2] if len(step) > 2 else self.ESCAPE_HEIGHT
        if not self.ui.is_flying():
            vertical = 0
        # A vertical step goes `size` past the higher (lower) of the rider and the seed: 1.2 s of climb
        # after a dive the wrong way only came back to the seed's height, under the canopy
        if vertical > 0:
            target = max(self.altitude.height, seed[2]) + size
        elif vertical < 0:
            target = min(self.altitude.height, seed[2]) - size
        else:
            target = None
        duration = max(3., size / CRUISE + 1.) if vertical else 1.2
        self.escape = (now + duration, vertical, offset, here, target) if vertical or offset else None
        logger.info(f'T02: no planar motion towards seed {self.index + 1} at {here}, '
                    f'press again, vertical {vertical}, aside {offset:.0f}')

    def _escape_rise(self, here, seed, rise, now):
        """
        Vertical input while getting free: the escape's own until she moves on (over it) or is far enough, then hold
        the new height for OVER metres, past the obstacle, or until near the seed.
        """
        if self.escape is None:
            return rise
        until, vertical, _, origin, target = self.escape
        if now < until:
            if not vertical:
                return rise
            # No planar stall while on the way up or down, nor right after
            self.stall = None
            gap = target - self.altitude.height
            if gap * vertical > .5 and math.dist(here, origin) < self.FREE:
                return gap
            # There: hold it from here on
            until = now
            self.escape = (now, vertical, self.escape[2], origin, target)
        if vertical and now < until + 5. and math.dist(here, origin) < self.OVER and math.dist(here, seed[:2]) > 4.:
            return 0.
        self.escape = None
        return rise

    def _find(self, now):
        """
        Returns:
            tuple: Her place on this picture, None if it is not known, and what the minimap says
        """
        ui, there, blind = self.ui, None, now - self.seen
        if self.motion.place is not None:
            there = self.motion.ahead(self.altitude.height, now - self.motion.time)[:2]
        # Over a plain roof the model is what tells one place from the next, but not for long
        near = None if there is None or now - self.sure > self.NEAR_TIME else (there, min(8., 3. + 2. * blind))
        fix = ui.minimap.update(ui.device.image, rotation=False, near=near)
        if fix.position is None or not fix.near and (not fix.local or fix.similarity < .68 or fix.inlier < .42):
            place = self._found_again(now)
        else:
            place = tuple(fix.position[:2])
            if there is not None and blind <= self.LOST and math.dist(place, there) > self.STRAY + self.FASTEST * blind:
                # 12061, 12-25 06:38:32: 52 m on within .8 s, for 3.5 s, on a roof that looks the same
                logger.info(f'T02: no place {place}, she is near {there}')
                ui.minimap.reckon(there, min(8., 3. + 2. * blind))
                place = None
            elif not fix.near:
                self.sure = now
        if place is not None:
            self.seen = now
        return place, fix

    def _found_again(self, now):
        """
        12061, 12-25 05:39:41: over a plain roof every search of the whole map found her within 1 m of the same place,
        none was confirmed. She held still there for 35 s, the seed 32 m over her head.

        Returns:
            tuple | None: Where the minimap finds her, once two searches agree, near where she was last
        """
        found = getattr(self.ui.minimap, 'pending', None)
        if not isinstance(found, tuple) or self.motion.place is None or self.found and found is self.found[0]:
            # The one of the last look stays there while the minimap is not to be seen
            return None
        agrees = self.found is not None and now - self.found[1] <= self.LOST and math.dist(found, self.found[0]) <= 4.
        self.found = found, now
        return tuple(found[:2]) if agrees and math.dist(found, self.motion.place) <= self.FOUND_NEAR else None

    def run(self):
        """
        Returns:
            bool: If every seed was counted, or the HUD went on the last one. Inputs are released.
        """
        try:
            return self._run()
        finally:
            self._release()

    def _run(self):
        ui, total = self.ui, self.total
        lost = Timer(self.LOST)
        grounded = Timer(1.5, count=2)
        # Looks in a row, and seconds: a HUD that is hard to read over bright water is so for more than one quick look
        inactive = Timer(1., count=1)
        away = Timer(1.5, count=self.AWAY - 1)
        self.last = self.timer.current_time()
        for _ in ui.loop(skip_first=False):
            now = self.timer.current_time()
            dt = now - self.last
            self.last = now
            if .02 <= dt <= 1.5:
                self.frame = .7 * self.frame + .3 * dt
            if self.timer.reached():
                logger.warning(f'T02: out of time at {self.count}/{total}')
                return False
            if ui.appear(POPUP_CONFIRM) or ui.is_field_combat():
                return False
            if not ui.is_in_main():
                # PL12081, 09:12:25: the HUD went on the last pickup, then the level-up banner. PL10053:
                # the CHALLENGE CLEARED screen. The caller waits for the world and checks the chests.
                if ui.appear(MG_RACE_CLEARED) or (inactive.started() and self.count >= total - 1 and self._near_last()):
                    self._release()
                    return True
                # PL10117 04:59:34: one frame off the world HUD 7 s into the round ended the pilot, and the
                # race ran on unflown for 2:50. Leave only on a few such frames in a row.
                if not away.start().reached():
                    self._release()
                    continue
                return False
            away.clear()
            if not _active(ui) and not _clock_running(ui):
                # The HUD goes when the last seed registers. Anything else is a failure. PL20041,
                # 07:35:53: the HUD check missed twice over bright water while the clock showed 00:40.
                self._release()
                if not inactive.started():
                    ui._mg_race_over = now
                if inactive.start().reached():
                    # The last two seeds can go in one frame gap, the counter never read in between
                    return self.count >= total - 2 and self._near_last()
                continue
            inactive.clear()
            ui._mg_race_over = None
            # A flight course cannot be finished on the ground: the mount landed or ran out of stamina.
            # Take off again rather than leave the round, it counts once the clock ends.
            if self.course.kind != 1 or ui.is_flying():
                grounded.clear()
            elif grounded.start().reached():
                logger.warning(f'T02: landed on a flight course at {self.count}/{total}, taking off')
                self._release()
                grounded.clear()
                if not ui.fly_takeoff(climb_s=0, heading=bearing(self.previous[1], self.seeds[self.index])
                                      if self.previous else None):
                    logger.warning('T02: no take-off, staying in the round')
                continue
            place, fix = self._find(now)
            valid = place is not None
            planar = math.dist(place, self.seeds[self.index][:2]) if valid else None
            if self._counter_due(planar) and self._count(_score(ui, total), now):
                logger.info(f'T02: HUD {self.count}/{total} in {now:.1f}s, height {self.altitude.height:.1f}m')
                if self.count >= total:
                    return True
            camera = None
            if valid:
                camera = self.camera.update(fix.camera, now)
            elif self.previous is not None and now - self.previous[0] <= self.BLIND:
                # The model knows where she is for a while
                camera = self.camera.camera
            swinging = self.motion.swinging(now)
            if swinging and camera is not None:
                # The cone shows where the view is on its way
                camera = (self.motion.view_at(now) - GotoController.CONE_OFFSET) % 360
                if valid and fix.camera is not None and abs(angle_diff(fix.camera, camera)) <= 25.:
                    camera = fix.camera
            if camera is None:
                self._release()
                self.previous = None
                if lost.start().reached():
                    # Hold still until the minimap reads again, the round runs on regardless
                    logger.warning(f'T02: lost the position at {self.count}/{total}')
                    lost.clear()
                continue
            lost.clear()
            ui.device.stuck_record_clear()
            before = None if self.motion.place is None else (*self.motion.place, self.altitude.height)
            span = 0. if self.motion.time is None else now - self.motion.time
            still = self.scene.still(ui.device.image, now)
            change = self.motion.fix(place, now, (camera + GotoController.CONE_OFFSET) % 360)
            self.altitude.move(change, span, still)
            if still:
                self.motion.stand()
            self._against(still, span, now)
            here = self.motion.place
            self._read_speed(here, now)
            self.previous = now if valid else self.previous[0], here
            seed = self.seeds[self.index]
            if before is not None:
                self._pass(before, here, now)
            planar = math.dist(here, seed[:2])
            marker = None
            if planar <= 45.:
                # Far off the range adds little to the row, read it on every other frame only
                ranged = planar <= self.RANGE_NEAR or self.unread % 2 == 0
                markers = read_markers(ui.device.image, ranged=ranged)
                if self._other_seed(markers, here, camera, now):
                    if self.seeds[self.index] != seed:
                        continue
                    markers = []
                marker = self._pick(markers, here, seed, camera)
                seen = None if marker is None else self._marker_camera(here, seed, marker, camera)
                if seen is not None and not swinging:
                    # Steer by the marker: the view's yaw it shows beats the cone's
                    camera = self.camera.camera = seen
                    self.motion.view = (camera + GotoController.CONE_OFFSET) % 360
                if marker is not None:
                    self.altitude.measure(marker, here, seed, camera, now)
            if not self.trail or math.dist(self.trail[-1], here) >= 2.:
                self.trail = [*self.trail[-39:], here]
            if ui.is_flying() and (self._holds(self.under, now) or self.leaving and self._stalled(here, now)):
                self._get_out(here, seed)
            turn = self._view_due(here, seed, camera, now)
            if turn is not None:
                # The drag takes .2 to .4 s. The inputs go out before it: the push for the view as it will be, it takes
                # effect while the view swings, and no flight button is held on meanwhile
                self.motion.turn_view(self.timer.current_time(), turn)
            free = self.escape is not None or not ui.is_flying()
            mode = (self._get_free if free else self._fly)(here, seed, now)
            if turn is not None:
                self._turn_view(camera, turn, now)
                mode += '+view'
            rise = seed[2] - self.altitude.height
            logger.info(f'T02 pilot {self.count}/{total} dt={dt:.2f} P={here} h={planar:.1f}m '
                        f'y={self.altitude.height:.1f} rise={rise:+.1f} '
                        f'M={None if marker is None else (marker.x, marker.y, marker.metres)} C={camera:.0f} {mode} '
                        f'v={self.vertical} push={self.pushed and round(self.pushed)}')
        return False

    def _pass(self, before, here, now):
        """
        Through the seed by the estimate, since the last picture, but no count: the estimate is wrong. The counter
        takes some time to change, within .2 s on 130 seeds of 12-24.
        """
        seed = self.seeds[self.index]
        if self.passed is None:
            if closest(flat(before), flat((*here, self.altitude.height)), flat(seed)) <= PICKUP:
                self.passed = self.index, now, self.altitude.moved
            return
        if now - self.passed[1] < self.COUNTED or self.pending is not None:
            return
        self.altitude.missed(self.passed[2], seed[2])
        self.passed = None
        logger.info(f'T02: no count at seed {self.index + 1}, passed at {here}, {self.altitude.height:.1f}m')

    def _near_last(self):
        if self.previous is None:
            return False
        # The HUD goes on the frame of the last pickup, a frame or two after the last fix, which
        # at full speed on a slow frame is 15-20 m before the seed
        reach = max(20., 5. + 2. * self.frame * self.motion.speed)
        return any(math.dist(self.previous[1], self.seeds[i][:2]) <= reach for i in self.left or [self.total - 1])


def fly_course(ui, course, timer, stick, *, index=0, height=None):
    return Pilot(ui, course, timer, stick, index=index, height=height).run()
