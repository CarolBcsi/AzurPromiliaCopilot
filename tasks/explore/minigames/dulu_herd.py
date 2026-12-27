"""One round of 嘟噜回巢 played until its clock ends, on the run the whole time.

Up to 12-22 every step was a run of a few metres, a stop, two looks and a plan: 3 to 4.5 s, about 15 steps for a Dulu,
and all of them aimed at the centre of the pen, whose fences are open on one side only (`dulu_pens`).
Here the stick stays held. Every look gives the places, the driver (`dulu_plan`) the direction, and nothing ends the
round but its clock. Every remaining Dulu has a marker with its distance (up to 70 m, held at the rim of the view when
it is outside). One whose marker is not read is never pushed: walk on to where a push starts, then stand and look.
"""
import math
import re
import time
from dataclasses import dataclass

import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.ocr.ocr import Ocr
from tasks.chest.indicator import HELD_AXES, HELD_CENTRE, arrow_side
from tasks.explore.minigames.camera_track import CameraTrack
from tasks.explore.minigames.dulu_field import HALF, LAYER, Ground
from tasks.explore.minigames.dulu_pens import PENS
from tasks.explore.minigames.dulu_plan import FLEE, RUN_SPEED, Drive, Driver, key, load
from tasks.explore.minigames.dulu_record import HerdRecord
from tasks.explore.minigames.look_time import picture_age
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.objects import load_objects
from tasks.map.route.walk import load_walk

# The countdown over the score panel, minutes and seconds; an activity icon covers the hundredths
OCR_HERD_CLOCK = Ocr((542, 40, 652, 70), name='OCR_T26_CLOCK')
# The marker of a Dulu outside the view is held at the screen's rim, on the ellipse of the chest indicators. Where on it
# tells the direction (Marker.offset), 216 of 20111, 12-24 15:36: 4 degrees off by the median, 10 for 90 %
RIM = .97
# How much of that place comes from ahead and behind: the camera looks down on her. Measured in each round with the Dulu
# still at their first places, the first at least this many metres ahead or behind, from this many looks on
PITCH, PITCH_FROM, PITCH_LOOKS = .3, 6., 5
# How much of it comes from the height of the Dulu over her: the width of the ellipse to its height
RIM_UP = HELD_AXES[0] / HELD_AXES[1]
# Seconds without the score panel after which the round is over
HUD_LOST = 1.5
# Seconds from an order to the character's answer in the picture. With .28 of the look that is 0.6 from what is seen to
# what is done about it, she runs 2.5 m on meanwhile (20111, 12-24)
HAND = .32
# Seconds between two orders
ORDERS = .5
# Seconds between two readings of the clock on screen, it is only needed for the result
CLOCK = 5.
# Seconds without its marker after which a Dulu is not pushed any more, and more of them for every turn of the search
UNSEEN, SEARCH = 1.6, 1.3
# Metres a marker may be off its Dulu's expected place before a second look has to confirm it, for one at the rim and
# one on screen (2 of 1800 distances were misread, but a Dulu held up by a wall is quickly far from where it should be),
# and metres between the two looks, it runs on meanwhile
DOUBT, DOUBT_SHOWN, AGREE = 3.5, 9., 7.
# How much a new reading of its place counts, for one she moves and for one out of her reach: that one stands, and the
# readings go .5 m to and fro. Beside a fence they fell on either side of it, and she turned round on every look for a
# minute (simulated, 20111). One STROLLS metres off counts as moved, it walks home
READ, READ_STILL, STROLLS = .6, .2, 1.5
# Metres from what was read to a place on the side of the fence it was on up to which it is taken to be there still
SAME_SIDE = 1.2
# Degrees of one turn of the view, a single drag, and when it turns: from .2 s after its start, for .4 s. On the film of
# 20111 (12-24 15:36, the stick held) 67 % of a turn were still to go on pictures that came .3 s after the order, 23 %
# after .5 s and nothing after .65 s, in 39 turns of 31 to 126 degrees; by the picture's own time in the cloud it is
# .35 s (182 turns of 12-26 and 12-27). It was 1.1 s here until then, and for a second after a turn the Dulu were taken
# to be up to 57 degrees beside where they were. Measured in the cloud on 12-27: 40 turns of 15 to 90 degrees, 16 with
# the stick held, were nine tenths done or more .6 s after their start. How far a drag turns is measured by the walks
# (CameraDrag)
TURN_MOST = 126.
DRAG_START, DRAG_SECONDS = .2, .4
# A device that is slower shows it by the cone: how long a turn takes is the middle of the last TURN_KEPT that the cone
# told. The turn goes on while the cone is short of TURN_DONE of it, up to so many seconds after its start. The cone may
# be TURN_BESIDE of the turn before its start or past its end
TURN_DONE, TURN_LONGEST, TURN_BESIDE, TURN_KEPT = .85, 2., .15, 5
# Some drags do not turn the view, or by a part of it: 2 of 8 with the stick held on the phone of 12-27. When its time
# is over and the cone stays within so many degrees for so many seconds, the turn has ended there
STANDS, STANDS_SECONDS = 5., .3
# Degrees beside the middle of the view up to which a Dulu is on the screen
VIEW = 31.
# What a marker says about the direction counts this much against where its Dulu should be, up to so many degrees
# between the two: for one on the rim, and for all while the view turns
ASIDE, ASIDE_MOST = .3, 25.
# Metres a Dulu without a marker of its own counts, when the markers are given out
NO_MARKER = 12.
# She runs for this long and does not get on, metres: a step she can only jump up (the pier of 20111), or something that
# is not in the data. The jump first, then a way round it: how much of the ground is taken for it, more every time
STUCK_SECONDS, STUCK_METRES, STUCK_TURN = 1.1, 1., 60.
IN_THE_WAY, MOST_IN_THE_WAY = .6, 2.4
# Held up there once more: metres back the way she came, for at most so many seconds, and round it from there
BACK, BACK_SECONDS = 3.5, 2.
# Half the width of what stands in the open, metres
POSTS = {'ore': .9, 'stone': .5, 'tree': .4, 'npc': .25}
# Metres from the pen beyond which a Dulu is left to walk home (more if its home is further), and for how many seconds.
# The round is lost for whoever goes 60 m away.
FAR, REST = 37., 9.


@dataclass
class Dulu:
    position: tuple
    # Seconds of looks since its marker was last read, not those while the view turns
    missed: float = 0.
    # Where it stands as long as nobody came near it
    spawn: tuple = None
    # A place read once far from the expected one
    doubt: tuple = None
    # Where it walks to when left alone, and until when it is
    home: tuple = None
    rests: float = 0.


@dataclass
class Marker:
    x: float
    y: float
    distance: int
    side: str = ''

    @property
    def metres(self):
        """The game cuts the digits off: 326 looks at Dulu at their first places were .47 m further on average"""
        return self.distance + .5

    def offset(self, up=0., pitch=PITCH):
        """
        Degrees from the view to the Dulu as the player sees it, the camera stands 5.25 m behind him.

        Args:
            up: Metres the Dulu stands above the player
            pitch: How far the camera looks down, see PITCH
        """
        if self.side:
            ahead, right = self.ring
            most = math.hypot(ahead, pitch)
            turn = math.atan2(pitch, ahead) + math.asin(max(-1., min(1., RIM_UP * up / self.metres / most)))
            return math.copysign(math.degrees(min(max(turn, .4), math.pi)), right)
        ray = math.atan2(self.x - 640., 600.)
        sine = 5.25 * math.sin(ray) / max(self.metres, 1)
        return math.degrees(ray + math.asin(max(-1., min(1., sine))))

    @property
    def ring(self):
        """Its place on the ellipse, (up for one metre to the side, side)"""
        right, up = (self.x - HELD_CENTRE[0]) / HELD_AXES[0], (HELD_CENTRE[1] - self.y) / HELD_AXES[1]
        return up / max(abs(right), .01), right

    def pitch(self, up, ahead, right):
        """What PITCH is if the Dulu stands so many metres above, ahead and to the right of her"""
        return (self.ring[0] * abs(right) - RIM_UP * up) / ahead


def read_markers(image):
    """Every Dulu marker with its distance; `side` for one held at the rim."""
    from tasks.explore.minigames.dulu import _range, _ranges, marker_centres

    centres = list(marker_centres(image))
    ranges = _ranges(image, centres) if len(centres) > 1 else [_range(image, *c) for c in centres]
    markers = []
    for (x, y), distance in zip(centres, ranges):
        if not 1 <= distance <= 90:
            continue
        side = ''
        # On screen up to the rim. A Dulu on a ledge above shows at the top of the rim without an arrow too (20113),
        # at the sides the arrow fades on every other frame (20112, 12-20 14:27: x=229)
        if (math.hypot((x - 640) / 420, (y - 360) / 205) >= RIM
                and (abs(x - 640) >= 280 or y >= 340 or arrow_side(image, (x, y)))):
            side = 'left' if x < 640 else 'right'
        markers.append(Marker(x, y, distance, side))
    return markers


def place(marker, here, camera, up=0., pitch=PITCH):
    """(x, z) of a Dulu, with the cone's camera."""
    return towards(here, camera - 4. + marker.offset(up, pitch), marker.metres)


def towards(here, degrees, metres):
    a = math.radians(degrees)
    return here[0] + metres * math.sin(a), here[1] + metres * math.cos(a)


def landmark_camera(markers, here, herd):
    """
    The camera from the Dulu nobody came near yet: two of them on screen are landmarks, their places are in the data.

    Returns:
        float: or None unless exactly one direction puts two markers on two of them
    """
    rays = [(m, d, (bearing(here, d.spawn) - m.offset() + 4.) % 360) for m in markers if not m.side
            for d in herd if d.spawn and abs(math.dist(here, d.spawn) - m.metres) <= 1.5]
    found = [a for i, (m, d, a) in enumerate(rays) for n, e, b in rays[i + 1:]
             if n is not m and e is not d and abs(angle_diff(a, b)) <= 6.]
    if not found or any(abs(angle_diff(a, found[0])) > 10. for a in found):
        return None
    return found[0]


def give_out(costs, markers):
    """
    Args:
        costs: For each Dulu, metres to each marker
        markers: How many

    Returns:
        list: Index of the marker of each Dulu, None without one, for the least metres of all together
    """
    best = [math.inf, []]

    def go(i, total, taken):
        if total >= best[0]:
            return
        if i == len(costs):
            best[:] = total, taken
            return
        for k in sorted((k for k in range(markers) if k not in taken), key=lambda k: costs[i][k]):
            go(i + 1, total + min(costs[i][k], NO_MARKER - .1), [*taken, k])
        go(i + 1, total + NO_MARKER, [*taken, None])

    go(0, 0., [])
    return best[1]


def follow(herd, markers, here, camera, seconds=1., up=None, pitch=PITCH, turning=False):
    """
    Give every marker its Dulu and move it there. One without a marker was missed for the seconds since the last look.

    Args:
        up: Function of a Dulu, metres it stands above her
        turning: The camera is only roughly known

    Returns:
        list: Dulu whose marker is on screen
    """
    ups = [up(d) if up else 0. for d in herd]

    def aside(d, m, u):
        return angle_diff(camera - 4. + m.offset(u, pitch), bearing(here, d.position))

    def gap(d, m, u):
        off = m.metres * math.radians(min(abs(aside(d, m, u)), 90.))
        return math.hypot(math.dist(here, d.position) - m.metres, off * (.4 if m.side or turning else 1.))

    shown = []
    for d, u, k in zip(herd, ups, give_out([[gap(d, m, u) for m in markers] for d, u in zip(herd, ups)], len(markers))):
        if k is None:
            d.missed += seconds
            continue
        m = markers[k]
        off = aside(d, m, u)
        if (m.side or turning) and abs(off) <= ASIDE_MOST:
            off *= ASIDE
        d.position = towards(here, bearing(here, d.position) + off, m.metres)
        d.missed = 0.
        if not m.side and not turning:
            shown.append(d)
    return shown


def clock_left(text):
    """Seconds of '02:16:63' or None."""
    m = re.match(r'0?(\d)[:：.](\d\d)', text.replace(' ', '').replace('O', '0'))
    return int(m.group(1)) * 60 + int(m.group(2)) if m and int(m.group(2)) < 60 else None


def posts(spec, pen):
    """
    Returns:
        list: What stands round the pen beside its fences, like PENS: Guagua, ores, trees. 12-24 20111 she ran against
            an ore twice and against Guagua once, 3 s each
    """
    near = [(POSTS[kind], row) for kind in POSTS for row in load_objects(spec.plane).rows(kind)]
    near += [(POSTS['npc'], spec.object_world_pos(o)) for o in spec.objects_by_tag('npc')]
    return [(row[0] - pen[0], row[1] - pen[1], 0, half, half) for half, row in near
            if math.dist(row[:2], pen[:2]) <= HALF and abs(row[2] - pen[2]) <= LAYER]


class Feet:
    """
    She runs and stays where she is: jump, and if that does not help take it for an obstacle, a larger one each time.
    If that does not help either she stands in a corner of it: back the way she came
    """

    def __init__(self, ui, block):
        self.ui, self.block = ui, block
        # (time, place, heading) since when she does not get on, and if she jumped there
        self.held, self.jumped = None, False
        # (place, radius) of what was last taken for an obstacle
        self.blocked = None
        # Where she was, a place every half metre, and (place, until when) she goes back to
        self.trail, self.back = [], None

    def stood(self):
        self.held, self.jumped = None, False

    def way_back(self, here, now):
        """
        Returns:
            float: Degrees to run in while she goes back, None else
        """
        if not self.trail or math.dist(self.trail[-1], here) > .5:
            self.trail = [*self.trail[-30:], here]
        if self.back is None or now > self.back[1] or math.dist(here, self.back[0]) < 1.:
            self.back = None
            return None
        return bearing(here, self.back[0])

    def run(self, here, heading, now):
        if (self.held is None or math.dist(self.held[1], here) > STUCK_METRES
                or abs(angle_diff(heading, self.held[2])) > STUCK_TURN):
            # Turned round she is at the same place for a second as well
            self.held, self.jumped = (now, here, heading), False
            return
        if now - self.held[0] < STUCK_SECONDS:
            return
        self.held = now, here, heading
        if not self.jumped:
            logger.info(f'T26: held up at ({here[0]:.1f}, {here[1]:.1f}), jump')
            self.jumped = True
            self.ui.joystick.jump()
            return
        radius = IN_THE_WAY
        if self.blocked is not None and math.dist(self.blocked[0], here) < 3.:
            if self.blocked[1] >= MOST_IN_THE_WAY:
                place_ = next((p for p in reversed(self.trail) if math.dist(p, here) > BACK), None)
                if place_ is not None:
                    logger.info(f'T26: still held up, back to ({place_[0]:.1f}, {place_[1]:.1f})')
                    self.back, self.blocked = (place_, now + BACK_SECONDS), None
                    return
            radius = min(2 * self.blocked[1], MOST_IN_THE_WAY)
        self.blocked = here, radius
        logger.info(f'T26: something of {radius} m in the way at {heading:.0f}°')
        self.block(towards(here, heading, radius + .2), radius)


def walk_to(ui, spec, driver, to, metres=1.9, timeout=40.):
    """
    On foot to a place round the pen. The ground of the round knows its fences, the nav mesh does not (12040, 12-24: the
    measured steps along the fence left their lane by .6 m and the round was not started, four slots in a row), and the
    tents of 20111 and 20112 stand where the mesh has a hole.

    Returns:
        bool: If she stands there
    """
    ground, track = driver.ground.off_mesh(), CameraTrack()
    x, z = ground.x + ground.centre[0] - to[0], ground.z + ground.centre[1] - to[1]
    start = np.where(np.hypot(x, z) < metres, 0., np.inf)
    off = ~driver.ground.free
    field = None

    def block(point, radius):
        nonlocal field
        ground.block(point, min(radius, math.dist(point, to[:2]) - 1.2))
        field = None

    feet = Feet(ui, block)
    seen = Timer(1.2).start()
    ui.nav_riding = ui.nav_flying = False
    try:
        for _ in ui.loop(skip_first=False, timeout=Timer(timeout)):
            if not ui.is_in_main() or ui.appear(POPUP_CONFIRM):
                return False
            now = time.monotonic()
            fix = ui.minimap.update(ui.device.image, rotation=True)
            track.cone(fix.camera, now)
            if fix.position is None or track.read() is None:
                if seen.reached():
                    ui.joystick.release()
                    feet.stood()
                continue
            seen.reset()
            here = tuple(fix.position[:2])
            if math.dist(here, to[:2]) <= metres:
                return True
            if field is None:
                field = ground.spread(start, 1. + 2. * ground.edge + 4. * off)
            if not np.isfinite(ground.at(field, [ground.nearest(here)])[0]):
                logger.warning(f'T26 pl={spec.id}: no way round the fences from {here}')
                return False
            heading, run = feet.way_back(here, now), math.dist(here, to[:2]) > 4.
            if heading is None:
                heading = bearing(here, ground.down(field, here)[0])
                if run:
                    feet.run(here, heading, now)
                else:
                    # The last metres at 1.3 m/s: slower than what counts as held up
                    feet.stood()
            ui.joystick.camera = (track.read() + GotoController.CONE_OFFSET) % 360
            ui.joystick.steer(heading, run=run)
        logger.warning(f'T26 pl={spec.id}: not at Guagua after {timeout:.0f} s')
        return False
    finally:
        ui.joystick.release()


def prepare(spec, pen, animals):
    """
    Everything about a pen that does not change: its ground and the values of every place, read from a file.

    Returns:
        Driver: None without a plan for this pen
    """
    cone, radius, rails = PENS[spec.id]
    mesh = load_walk(spec.plane).mesh
    ground = Ground(pen, [*rails, *posts(spec, pen)], mesh)
    values = load(spec.id, key(pen, cone, radius, ground.rails, mesh))
    if values is None:
        return None
    drive = Drive(ground, radius, cone, values)
    logger.info(f'T26 pl={spec.id}: way into the pen '
                f'{[round(float(w)) for w in ground.at(drive.way, [a[:2] for a in animals])]} m')
    return Driver(drive)


class HerdRound:
    """
    Args:
        ui: WorldMinigames
        spec: The challenge
        pen: (x, z, height) of the pen
        animals: Spawns of the Dulu
        duration: Seconds of the round
        driver: What `prepare` gave
    """

    def __init__(self, ui, spec, pen, animals, duration, driver):
        self.ui, self.spec, self.pen, self.driver = ui, spec, pen, driver
        self.herd = [Dulu(tuple(a[:2]), spawn=tuple(a[:2]), home=tuple(a[:2])) for a in animals]
        self.total = len(animals)
        self.far = max(FAR, max(math.dist(a[:2], pen[:2]) for a in animals) + 5.)
        self.count = 0
        self.duration = self.left = float(duration)
        self.clock = Timer(duration + 20.).start()
        # Between two readings of the clock its seconds are counted
        self.counter, self.clocked = Timer(1.5), Timer(CLOCK)
        self.track = CameraTrack()
        self.target = None
        self.here = None
        self.now = self.seen = self.begun = time.monotonic()
        # (bearing seen from the camera, time) of the run going on
        self.run = None
        # (time, bearing seen from the camera or None to stand) of the last orders
        self.sent = []
        # (camera before, degrees, start) of the last turn, and (time, share of it that is done) by the last cone
        self.turned = self.part = None
        # (time, bearing) from when on the cone shows the same while the view should turn
        self.still = None
        # Seconds the last turns took, by the cone, and if this one has told
        self.paces, self.paced = [DRAG_SECONDS], False
        self.sweeps = 0
        # Since when the score panel is not there
        self.gone = None
        # (time of the picture, how old it was when the look at it began)
        self.looks = []
        # PITCH as the first Dulu show it
        self.pitches = []
        self.feet = Feet(ui, driver.block)
        self.record = HerdRecord(spec)

    def lag(self):
        """
        Returns:
            float: Seconds from the picture to the character's answer to an order of now
        """
        return time.monotonic() - self.now + HAND

    @property
    def pitch(self):
        return sorted(self.pitches)[len(self.pitches) // 2] if len(self.pitches) >= PITCH_LOOKS else PITCH

    def up(self, place_):
        """Metres the ground of a place is above hers"""
        ground = self.driver.ground
        there, here = ground.at(ground.height, [place_, self.here])
        return 0. if math.isnan(there - here) else float(there - here)

    # ---- reading ----
    def look(self):
        """
        One look at the round, while she runs.

        Returns:
            bool: Whether the places are known

        Raises:
            RoundOver: Once the HUD is gone, every Dulu is in, or a dialog is open
        """
        from tasks.explore.minigames.dulu import escort_hud

        ui = self.ui
        # What is seen is that old by the time it is worked out
        age = picture_age(ui.device) or 0.
        taken = time.monotonic() - age
        if ui.appear(POPUP_CONFIRM):
            raise RoundOver('dialog')
        if not ui.is_in_main():
            return False
        if not escort_hud(ui):
            now = time.monotonic()
            self.gone = now if self.gone is None else self.gone
            if now - self.gone >= HUD_LOST:
                raise RoundOver('hud')
            return False
        self.gone = None
        before, self.now = self.now, taken
        self.looks.append((taken, age))
        self.left = max(0., self.left - (self.now - before))
        fix = ui.minimap.update(ui.device.image, rotation=True)
        if fix.position is None or not getattr(fix, 'local', True) or fix.similarity < .6:
            return False
        here, last = tuple(fix.position[:2]), self.here
        self.here, self.seen = here, self.now
        markers = read_markers(ui.device.image)
        self.expect(last or here, here, self.now - before)
        for d in self.herd:
            if d.spawn and math.dist(here, d.spawn) < FLEE + 2.:
                d.spawn = None
        if self.turning() and not self.ended_short(fix.camera):
            # What is on the screen moves, the camera is where the drag takes it
            camera = self.camera()
            if fix.camera is not None:
                start, degrees, _ = self.turned
                part = angle_diff(fix.camera, start) / degrees
                if -TURN_BESIDE <= part <= 1. + TURN_BESIDE:
                    # On its way from one end to the other: that is where it is, however fast this device turns
                    self.part, camera = (self.now, min(1., max(0., part))), fix.camera
                    self.measure_turn()
                elif abs(angle_diff(fix.camera, camera)) <= ASIDE_MOST:
                    camera = fix.camera
            cone = 'nothing' if fix.camera is None else f'{fix.camera:.0f}°'
            logger.info(f'T26 pl={self.spec.id}: {self.now - self.turned[2]:.2f}s after the order to turn from '
                        f'{self.turned[0] % 360:.0f}° by {self.turned[1]:.0f}° the cone says {cone}, '
                        f'taken as {camera % 360:.0f}°')
            self.record.note(fix.camera, camera, True, markers)
            self.assign(markers, here, camera, self.now - before, turning=True)
            return True
        self.track.cone(fix.camera, self.now)
        landmark = landmark_camera(markers, here, self.herd)
        if landmark is not None:
            self.track.witness(landmark, 2., self.now)
        facing = getattr(fix, 'rotation', None)
        if (self.run and facing is not None and last is not None and self.now - self.run[1] > .8
                and math.dist(last, here) > .8):
            # She faces where the stick points, seen from the camera
            self.track.witness(facing - self.run[0] - GotoController.CONE_OFFSET, 1., self.now)
        camera = self.camera()
        if camera is None:
            return False
        self.record.note(fix.camera, camera, False, markers)
        self.measure_pitch(markers, here, camera)
        self.assign(markers, here, camera, self.now - before)
        return True

    def read_count(self):
        """
        Counter and clock from the picture of this look, once she has her order. The counter every look while a Dulu
        is about to go in.
        """
        from tasks.explore.minigames.escort import _herd_count

        if not self.counter.reached() and not (self.driver.pushing and self._close(4.)):
            return
        self.counter.reset()
        if self.clocked.reached():
            self.clocked.reset()
            left = clock_left(OCR_HERD_CLOCK.ocr_single_line(self.ui.device.image))
            # 3 of 1572 were read 4 s too low (12-24, 12-25): the next one puts that right
            if left is not None and left <= self.duration - (self.now - self.begun) + 2:
                self.left = float(left)
        count = _herd_count(self.ui, self.total)
        if count is not None and count > self.count:
            self._delivered(count)
            if self.count >= self.total:
                raise RoundOver('won')

    def expect(self, last, here, seconds):
        """Where the Dulu are now, from how they flee."""
        for d in self.herd:
            d.position = self.driver.drive.flee(last, here, d.position, seconds)

    def measure_pitch(self, markers, here, camera):
        """From the markers on the rim that belong to one Dulu still at its first place, and to no other"""
        for m in markers:
            near = [d for d in self.herd if abs(math.dist(here, d.position) - m.metres) <= 1.5]
            if not m.side or len(near) != 1 or near[0].spawn is None:
                continue
            a, metres = math.radians(bearing(here, near[0].spawn) - camera + 4.), math.dist(here, near[0].spawn)
            ahead, right = metres * math.cos(a), metres * math.sin(a)
            if abs(ahead) >= PITCH_FROM and right * m.ring[1] > 0:
                self.pitches = [*self.pitches, max(.15, min(.6, m.pitch(self.up(near[0].spawn), ahead, right)))][-15:]

    def assign(self, markers, here, camera, seconds, turning=False):
        """Markers to their Dulu. One far from where it should be counts once a second look agrees."""
        expected = [(d, d.position, d.missed) for d in self.herd]
        reach = {id(d) for d in self.herd if math.dist(here, d.position) < FLEE + 1.5}
        shown = {id(d) for d in follow(self.herd, markers, here, camera, seconds, up=lambda d: self.up(d.position),
                                       pitch=self.pitch, turning=turning)}
        for d, place_, missed in expected:
            if d.missed:
                continue
            gap = math.dist(place_, d.position)
            if id(d) not in shown:
                # The rim tells the distance only
                gap = abs(math.dist(here, place_) - math.dist(here, d.position))
            if gap <= DOUBT:
                still = id(d) not in reach and gap < STROLLS
                if still or id(d) in shown:
                    share = READ_STILL if still else READ
                    d.position = self.same_side(
                        place_, tuple((1 - share) * p + share * q for p, q in zip(place_, d.position)))
                d.doubt = None
            elif gap <= DOUBT_SHOWN and id(d) in shown:
                d.doubt = None
            elif d.doubt is None or math.dist(d.doubt, d.position) > AGREE:
                d.doubt, d.position, d.missed = d.position, place_, missed + seconds
            else:
                d.doubt = None

    def same_side(self, last, place_):
        """A Dulu does not go through a fence: the free place nearest to the one read, on the side it was on if near"""
        ground = self.driver.ground
        last = ground.nearest(last)
        if ground.is_free([place_])[0] and ground.line(last, place_):
            return place_
        turns = np.arange(16) * math.pi / 8
        for metres in np.arange(.3, SAME_SIDE + .01, .3):
            near = np.stack([place_[0] + metres * np.sin(turns), place_[1] + metres * np.cos(turns)], 1)
            for p in near[ground.is_free(near)]:
                if ground.line(last, p):
                    return tuple(map(float, p))
        return ground.nearest(place_)

    def _delivered(self, count):
        for _ in range(count - self.count):
            if self.herd:
                gone = min(self.herd, key=lambda d: math.dist(d.position, self.pen[:2]))
                self.herd.remove(gone)
        self.count = count
        self.target = None
        logger.info(f'T26 pl={self.spec.id}: {count}/{self.total} in the pen, {self.left:.0f}s left')

    # ---- moving ----
    def stand(self):
        self.ui.joystick.release()
        self.run = None
        self.order(None)

    def order(self, stick):
        self.sent = [*self.sent[-9:], (time.monotonic(), stick)]

    def turning(self):
        if self.turned is None:
            return False
        since = self.now - self.turned[2]
        return since < DRAG_START + self.pace or (
            since < TURN_LONGEST and self.part is not None and self.part[1] < TURN_DONE)

    def ended_short(self, cone):
        """
        If the turn ended short of what was asked. Without this the way she runs goes by the clock, which says that it
        is done, and that for up to two seconds.
        """
        start, degrees, since = self.turned
        if cone is None:
            return False
        if not -TURN_BESIDE <= angle_diff(cone, start) / degrees < TURN_DONE:
            self.still = None
            return False
        if self.still is None or abs(angle_diff(cone, self.still[1])) > STANDS:
            self.still = self.now, cone
        if self.now - since < DRAG_START + self.pace or self.now - self.still[0] < STANDS_SECONDS:
            return False
        logger.info(f'T26 pl={self.spec.id}: the turn by {degrees:.0f}° ended after {angle_diff(cone, start):.0f}°')
        self.turned = self.part = self.still = None
        self.track.turned(cone % 360)
        return True

    @property
    def pace(self):
        """
        Returns:
            float: Seconds a turn of the view takes on this device
        """
        return sorted(self.paces)[len(self.paces) // 2]

    def measure_turn(self):
        """
        How long this turn takes, by the first part of it the cone shows. Later ones say the same or less: a drag that
        turned the view by half stays there. One at the very start is no more than a cone read before it.
        """
        at, part = self.part
        seconds = at - self.turned[2] - DRAG_START
        if self.paced or part <= .1 or seconds <= 0.:
            return
        self.paced = True
        # Past .9 it was over by then at the latest
        took = min(self.pace, seconds) if part > .9 else seconds / part
        self.paces = [*self.paces, max(.1, min(TURN_LONGEST - DRAG_START, took))][-TURN_KEPT:]

    def camera(self, ahead=0.):
        """Where the camera points, some seconds ahead while it turns."""
        if not self.turning():
            return self.track.read()
        start, degrees, since = self.turned
        done = (self.now + ahead - since - DRAG_START) / self.pace
        if self.part is not None:
            at, part = self.part
            if part > 0.:
                done = part + (self.now + ahead - at) / self.pace
            elif at - since > DRAG_START + self.pace / 2:
                # Half its time was over and the view had not moved
                done = 0.
        return start + degrees * min(1., max(0., done))

    def turn(self, off, heading=None):
        """
        Turn the view by some degrees.

        Args:
            heading: Degrees on the map to run in meanwhile, None to stand
        """
        camera = self.track.read()
        off = max(-TURN_MOST, min(TURN_MOST, off))
        self.turned, self.part, self.still = (camera, off, time.monotonic()), None, None
        self.paced = False
        if heading is not None:
            self.steer(heading)
        logger.info(f'T26 pl={self.spec.id}: turn the view by {off:.0f}°')
        self.ui.joystick.camera_turn(off)
        self.track.turned((camera + off) % 360)
        if self.run:
            self.run = self.run[0], self.turned[2] + DRAG_START + self.pace

    def steer(self, heading):
        """
        Run in a direction of the map. The stick holds one of the screen and she turns with the view: what counts is
        where that is half way to the next order (20111, 12-24 15:36:55: 5 m beside the way after a turn by 125
        degrees, and 52 turns in that round).

        Returns:
            bool: Whether this is another direction on the screen than before
        """
        ui = self.ui
        ui.map_camera = (self.camera(self.lag() + ORDERS / 2) + GotoController.CONE_OFFSET) % 360
        ui.joystick.camera = ui.map_camera
        ui.joystick.steer(heading, run=True)
        stick = (heading - ui.map_camera) % 360
        self.order(stick)
        if self.run is not None and abs(angle_diff(stick, self.run[0])) <= 8.:
            return False
        self.run = stick, self.now
        return True

    def runs_on(self, seconds):
        """
        Where she will be some seconds after the picture. The last order counts only from HAND after it on, until then
        the one before: with the last one alone she was taken to be 1.3 m further on whenever she had just turned
        round, and turned round again.
        """
        at, end = self.here, self.now + seconds
        for (since, stick), (until, _) in zip(self.sent, [*self.sent[1:], (math.inf, None)]):
            start, stop = max(self.now, since + HAND), min(end, until + HAND)
            if stop <= start or stick is None:
                continue
            to = towards(at, stick + self.camera((start + stop) / 2 - self.now) + GotoController.CONE_OFFSET,
                         RUN_SPEED * (stop - start))
            if not self.driver.ground.line(at, to):
                break
            at = to
        return at

    def turn_to(self, push, heading, place_):
        """
        Returns:
            float: Degrees to turn the view by now, 0 to leave it
        """
        if self.turning():
            return 0.
        view, dulu = self.camera() - 4., self.target.position
        if push or heading is None:
            off = angle_diff(bearing(self.here, dulu), view)
        elif math.dist(self.here, place_) > 5. and (self.turned is None or self.now - self.turned[2] > 5.):
            # Look early to where the Dulu will be once she arrives, one turn instead of three
            off = angle_diff(bearing(place_, dulu), view)
        else:
            return 0.
        return off if abs(off) > VIEW else 0.

    def choose(self):
        """The Dulu that takes the least time, once chosen it stays until it is in or can't be found."""
        if self.target in self.herd and self.target.rests <= self.now:
            off = math.dist(self.target.position, self.pen[:2])
            if off > self.far or self.driver.cornered(self.target.position):
                # Nothing but its own way home brings it back from there
                logger.info(f'T26 pl={self.spec.id}: the Dulu {off:.0f} m from the pen '
                            f'{"stands in a corner" if off <= self.far else "is too far"}, let it go home')
                self.target.rests = self.now + REST
                self.target = self.driver.held = None
        if self.target not in self.herd:
            self.target = min(self.herd, key=lambda d: self.driver.cost(self.here, d.position) + 6. * min(d.missed, 3.3)
                              + 40. * (d.rests > self.now))
            self.driver.new()
            self.sweeps = 0
            logger.info(f'T26 pl={self.spec.id}: next Dulu at ({self.target.position[0]:.0f}, '
                        f'{self.target.position[1]:.0f}), {math.dist(self.here, self.target.position):.0f} m off')
        return self.target

    def step(self):
        """What to do after one look: run on, stand, or turn the view."""
        target = self.choose()
        view = self.camera() - 4.
        lag = self.lag()
        ahead = self.runs_on(lag)
        there = self.driver.drive.flee(self.here, ahead, target.position, lag)
        others = [d.position for d in self.herd if d is not target]
        if target.rests > self.now:
            # The only one left: on to the side it is pushed from at its home
            heading, push, place_ = self.driver.decide(ahead, target.home, others, self.now, push=False)
        else:
            heading, push, place_ = self.driver.decide(ahead, there, others, self.now)
        back = self.feet.way_back(self.here, self.now)
        if back is not None:
            heading, push = back, False
            self.driver.new()
        if push and target.missed > UNSEEN:
            # Never blind: stand, look where it should be, then all round
            self.search(angle_diff(bearing(self.here, target.position), view))
            return
        if push:
            self.sweeps = 0
        if heading is None:
            self.stand()
        elif self.run is None:
            self.feet.stood()
        elif not self.turning() and back is None:
            self.feet.run(self.here, heading, self.now)
        off, before = self.turn_to(push, heading, place_), self.run
        if off:
            self.turn(off, heading)
        elif heading is not None:
            self.steer(heading)
        if self.run != before:
            logger.info(f'T26 pl={self.spec.id}: {"push" if push else "walk"} {heading:.0f}° from '
                        f'({self.here[0]:.1f}, {self.here[1]:.1f}), Dulu ({target.position[0]:.1f}, '
                        f'{target.position[1]:.1f}){f" unseen {target.missed:.1f}s" if target.missed else ""}, '
                        f'view {view % 360:.0f}°, seen {time.monotonic() - self.now:.2f}s ago')

    def search(self, off):
        """The marker of the target is not read: look where it should be, then all round, then take another one."""
        self.stand()
        if self.turning() or self.target.missed <= UNSEEN + SEARCH * self.sweeps:
            return
        self.sweeps += 1
        if self.sweeps == 1 and abs(off) > VIEW / 2:
            self.turn(off)
        elif self.sweeps <= 5:
            self.turn(75.)
        else:
            self.target.missed += 3.3
            self.target = None

    # ---- the round ----
    def play(self):
        """
        Returns:
            bool: If every Dulu went into the pen
        """
        ui = self.ui
        # She is on foot in the round. A ride still remembered from the way would push the stick to a walk only
        ui.nav_riding = ui.nav_flying = False
        try:
            for _ in ui.loop(skip_first=False, timeout=self.clock):
                if hasattr(ui.device, 'stuck_record_clear'):
                    ui.device.stuck_record_clear()
                if self.look():
                    if self.herd:
                        self.step()
                    self.record.look(self)
                    # Only now: with counter and clock read before it the order was .16 s later on every third look
                    self.read_count()
                elif self.gone is not None or time.monotonic() - self.seen > 1.2:
                    # Without a place she does not run on
                    self.stand()
        except RoundOver as e:
            return self.result(str(e))
        finally:
            ui.joystick.release()
        return self.result('clock')

    def result(self, why):
        # The last one in ends the round at once, 3/3 is seen on few rounds. A round over with time on its clock and the
        # last Dulu sent into the pen is won; one over at 00:00 is not (20113, 12-21 22:20: 2/3, logged as won).
        # Else the round only ended as a won one does
        self.ui._mg_proven = why == 'won'
        won = why == 'won' or (why == 'hud' and self.left > 6.
                               and all(math.dist(d.position, self.pen[:2]) <= FLEE + 2. for d in self.herd))
        logger.info(f'T26 pl={self.spec.id}: round over ({why}), {self.count}/{self.total}, {self.left:.0f}s left, '
                    f'{"won" if won else "not won"}')
        if len(self.looks) > 1:
            times, ages = np.array(self.looks).T
            apart = np.percentile(np.diff(times), (50, 90))
            logger.info(f'T26 pl={self.spec.id}: {len(times)} looks, {apart[0]:.2f}s apart, one in ten '
                        f'{apart[1]:.2f}s, pictures {np.median(ages):.2f}s old, a turn of the view takes '
                        f'{self.pace:.2f}s by {len(self.paces) - 1} readings')
        if not won:
            self.record.lost()
        return won

    def _close(self, metres=FLEE):
        return min((math.dist(d.position, self.pen[:2]) for d in self.herd), default=99.) <= metres


class RoundOver(Exception):
    pass
