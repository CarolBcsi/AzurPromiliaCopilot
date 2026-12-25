"""A flying mount as measured in the game on 12-24 (20 tests, 347 looks), on the courses of T02."""
import math
import random
from types import SimpleNamespace

import numpy as np
from alasio.base.timer import Timer

from tasks.explore.minigames import race, race_look, race_pilot
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.race_look import Marker

# 10041, between seeds 6 and 7: a trunk across the way, from x to x at z, its half width by height. Out of the places of
# five recorded rounds (12-18 to 12-24). Pushed against it the mount stands still, or goes along it at SLIDE m/s with
# the push more than 45 degrees off it, and it rises only as far as it comes out, at SLIDE m/s too
TRUNK = (-66., -44., -366.9), ((101.9, .9), (102.6, 1.2), (103.4, 2.9), (104.5, 3.3), (107., 3.3), (108.9, 2.4),
                                (109.8, 0.))
SLIDE = 1.3
# The range under a marker is measured from so far under the height the camera looks from, metres
FEET = 2.75
# 20039, between seeds 8 and 9: a crate on a crane, x, z, radius and top
CRATE = 563.6, 473., 5., 210.
# The canopy south-east of it, x, z, radius and height: with the button held for 6 s the mount stayed under it
ROOF = (-51.5, -375.5, 2., 107.6)
# 12061, 12-25 07:25:08-26:10: the ornament of stone under seed 4. She got under what juts out of it, 7 m under the seed
# and 5.5 m aside, was held up there and pushed against its foot, to the end of the round. How far the foot and what
# juts out reach from the seed, and their height under it, metres
STATUE = 5., 9., 7., 3.


def trunk_width(height):
    return float(np.interp(height, *zip(*TRUNK[1])))


def turn(angle):
    return (angle + 180.) % 360. - 180.


class Mount:
    """
    The place she has on a frame is that of the frame, the pilot sees it `think` seconds later, and what it sends then
    takes effect after `delay`. The stick gives a direction on the screen, whatever the push, so a turn of the view
    turns her too. Her direction eases towards that of the inputs, the speed along it does not depend on it: a flight
    button alone goes straight up or down, together with the stick at LIFT degrees.
    """
    EASE = 2.56
    LIFT = 68.
    SPEED_UP = 23.
    STOP = 34.
    CRUISE = 8.05
    RING = 1.5
    RING_TIME = 6.

    def __init__(self, clock, pl, *, seed=0, look=.28, think=.17, slow=.05, delay=.29, ease=1., pickup=3.2, upright=1.6,
                 noise=.3, rings=2.2, misread=.02, lasting=.5, floor=3., trunk=False, skip=(), wall=None, roof=None,
                 blind=0., pace=1., lift=0., pitch=None, cone=0., flip=(), held=False, hide=0., plain=None, stray=0.,
                 wings=0., statue=None, begun=0, place=None, dead=0., kept=0., frozen=False, gone=None, faint=False,
                 drag=.05):
        self.clock, self.framed = clock, clock.now
        self.course = race.Course.from_spec(minigame_spec(pl))
        self.random = random.Random(seed)
        # Seconds from frame to frame, `slow` of them take twice as long, and until the pilot acts on it
        self.look, self.think, self.slow = look, think, slow
        self.pace, self.tilt = pace, pitch or race_look.CAMERA_PITCH
        self.delay, self.ease, self.noise = delay, self.EASE * ease, noise
        # How near a seed counts, metres aside, and above or below
        self.pickup, self.upright = pickup, upright
        # Of a look: a wrong cone or counter, and no place at all, each for `lasting` seconds
        self.misread, self.blind, self.lasting, self.wrong = misread, blind, lasting, {}
        # How near a ring speeds her up, metres
        self.ring = rings
        # Ground so far under the course, the trunk of 10041, something round to fly over (x, z, radius, top) and
        # something she does not get up through (x, z, radius, height)
        self.floor, self.trunk, self.roof = floor, trunk, roof or (ROOF if trunk else None)
        self.wall = wall or (CRATE if pl == 20039 else None)
        # Of the looks with the marker on the lower edge: the stars of a chest cover it
        self.hide = hide
        # Of the looks near the seed: her wings are behind the marker or over it (12-24 and 12-25: 26 to 44 of 100 looks
        # within 8 m had no marker with its range)
        self.wings = wings
        # The seed that stands over a STATUE, counted from 1
        self.statue = statue
        # Of the presses of a flight button that are held, and of the releases: the game never sees it (12061, 12-25
        # 05:39:32 and 06:57:46)
        self.dead, self.kept = dead, kept
        # The speed on the HUD is read once and taken for every later one
        self.frozen = frozen
        # Where the minimap finds her only by a search of the whole map, every fourth look, unconfirmed: x, z, radius
        self.plain = plain
        # Where it does not find her at all, or only where the pilot has it look and well enough to stand out there: she
        # stood 16 m from the place of the model to the end of the round (12061, 12-25 11:02:27)
        self.gone, self.faint = gone, faint
        # A drag turns the view by up to this part more or less
        self.drag = drag
        # Of a look: the minimap takes a place 50 m on that looks the same for hers, until it is told otherwise
        self.stray, self.strayed = stray, None
        # The cone reads up to this far off the view and drifts, and the other way round on some frames, from to
        self.cone, self.cone_error, self.flip = cone, 0., flip
        # A stick held from the countdown on does nothing until it is pressed again (20134)
        self.held = held
        # She starts this much higher than believed
        self.pos = list(place or self.course.start)
        self.believed = self.pos[2] if place else None
        self.pos[2] += lift
        # Direction she flies or looks, up or down, and speed along it
        self.yaw, self.pitch, self.speed = self.random.uniform(0, 360), 0., 0.
        self.velocity = [0., 0.]
        # Seconds in the air, of the last frame, and of the last ring
        self.time, self.ringed = 0., -math.inf
        self.rings = self.course.rings if rings else ()
        # (when it takes effect, angle on the screen or None, flight button)
        self.inputs = [(-math.inf, None, 0)]
        self.command, self.lift, self.point = None, 0, 0. if held else None
        # The view, and the turns of it under way: (from when, degrees)
        self.yawed, self.turns = self.random.uniform(0, 360), []
        self.camera = self.view - 3.
        self.speeds, self.stood = [], None
        # Any seed at any time: the counter shows how many, the marker the first one left. Those of `skip`, counted
        # from 1, are passed too far aside once
        self.got = list(range(begun))
        self.begun = begun
        self.skip = {i - 1 for i in skip}
        self.inside = set()
        self.frame = 0
        self.ui = SimpleNamespace(
            device=SimpleNamespace(image=None, stuck_record_clear=lambda: None),
            minimap=SimpleNamespace(update=self.fix, pending=None, reckon=self.reckon),
            is_in_main=lambda: True, is_field_combat=lambda: False, appear=lambda *a, **k: False,
            match_white=lambda *a, **k: False, is_flying=lambda: True,
            _mg_is_challenge_hud=lambda: self.count < len(self.course.seeds),
            loop=self.loop,
        )

    def fly(self, monkeypatch):
        """
        Returns:
            tuple[bool, float]: What the pilot says, and the seconds it took
        """
        monkeypatch.setattr(race.OCR_SEEDS, 'ocr_single_line', self.score)
        monkeypatch.setattr(race_pilot, 'read_speed', self.hud_speed)
        monkeypatch.setattr(race_pilot, 'read_markers', self.markers)
        monkeypatch.setattr(race_pilot, 'fly_pulse', self.pulse)
        if hasattr(race_pilot, 'read_button'):
            monkeypatch.setattr(race_pilot, 'read_button', self.held_button)
            monkeypatch.setattr(race_pilot, 'fly_wait', lambda device, seconds: self.clock.tick(seconds))
        if hasattr(race_pilot, 'Scene'):
            monkeypatch.setattr(race_pilot.Scene, 'still', self.still)
        timer = Timer(self.course.limit).start()
        pilot = race_pilot.Pilot(self.ui, self.course, timer, self, index=self.begun, height=self.believed)
        return pilot.run(), timer.current_time()

    @property
    def count(self):
        return len(self.got)

    @property
    def shown(self):
        return next(i for i in range(len(self.course.seeds)) if i not in self.got)

    @property
    def view(self):
        """A drag of 87 degrees: 70 of them .4 s after it began, 85 after .7 s"""
        return (self.yawed + sum(d * (1. - math.exp(-max(0., self.time - t - .2) / .125)) for t, d in self.turns)) % 360

    # Joystick, called `think` after the frame and later
    @property
    def _now(self):
        return self.time + self.clock.now - self.framed

    def _send(self):
        self.inputs.append((self._now + self.delay, self.command, self.lift))

    def steer(self, angle, run=False, radius=None):
        self.point = angle
        if self.held:
            return
        self.command = turn(angle - self.camera)
        self._send()

    def release(self):
        if self.point is not None:
            self.command = self.point = None
            self._send()
        self.held = False

    def fly_up_hold(self):
        self.lift = 0 if self.random.random() < self.dead else 1
        self._send()

    def fly_down_hold(self):
        self.lift = 0 if self.random.random() < self.dead else -1
        self._send()

    def fly_vertical_release(self):
        if self.lift and self.random.random() >= self.kept:
            self.lift = 0
            self._send()

    def held_button(self, image):
        """The flight button held down in the game as the picture shows it, .1 to .2 s until that is clear"""
        states = {[i for i in self.inputs if i[0] <= self.time - ago][-1][2] for ago in (0., .15)}
        return states.pop() if len(states) == 1 else None

    def action_keepalive(self):
        pass

    def camera_turn(self, degree):
        self.turns.append((self._now, degree * self.random.uniform(1. - self.drag, 1. + self.drag)))
        self.camera = (self.camera + degree) % 360
        # The touch takes this long, the pilot waits for it
        self.clock.tick(.11 + .015 * abs(degree) / 6.)

    def pulse(self, device, direction, seconds):
        self.lift = direction
        self._send()
        self.clock.tick(seconds)
        self.lift = 0
        self._send()

    # Physics
    def _advance(self, seconds):
        steps = max(1, math.ceil(seconds * 50))
        dt = seconds / steps
        for _ in range(steps):
            self.time += dt
            _, stick, lift = [i for i in self.inputs if i[0] <= self.time][-1]
            cruise = self.pace * self.CRUISE * min(1.15, 1. + .05 * (self.time // 10.))
            if self.time - self.ringed < self.RING_TIME:
                cruise *= self.RING
            part = min(1., self.ease * dt)
            if stick is None and not lift:
                self.speed = max(0., self.speed - self.STOP * dt)
            else:
                self.speed += max(-self.STOP * dt, min(self.SPEED_UP * dt, cruise - self.speed))
                pitch = 0. if not lift else math.copysign(90. if stick is None else self.LIFT, lift)
                if self.speed < 1.:
                    self.pitch = pitch
                self.pitch += part * (pitch - self.pitch)
                if stick is not None:
                    self.yaw = (self.yaw + part * turn(self.view - 3. + stick - self.yaw)) % 360
            yaw, pitch = math.radians(self.yaw), math.radians(self.pitch)
            level = self.speed * math.cos(pitch)
            self.velocity = [level * math.sin(yaw), level * math.cos(yaw)]
            before = tuple(self.pos)
            x, z = self.pos[0] + self.velocity[0] * dt, self.pos[1] + self.velocity[1] * dt
            if self.wall is not None and math.dist((x, z), self.wall[:2]) < self.wall[2] and self.pos[2] < self.wall[3]:
                self.velocity = [0., 0.]
            else:
                self.pos[0], self.pos[1] = x, z
            self.pos[2] += self.speed * math.sin(pitch) * dt
            if self.roof is not None and math.dist(self.pos[:2], self.roof[:2]) < self.roof[2]:
                if before[2] <= self.roof[3]:
                    self.pos[2] = min(self.pos[2], self.roof[3])
            if self.trunk:
                self._beside_trunk(before, dt)
            if self.statue:
                self._beside_statue(before)
            if self.floor is not None:
                self.pos[2] = max(self.pos[2], self._ground() - self.floor)
            self._collect()

    def _ground(self):
        """Height of the course where it is nearest, the lowest of legs over each other (20134, seeds 12 to 14)"""
        x, z, _ = self.pos
        near = []
        places = [self.course.start, *self.course.seeds]
        for a, b in zip(places, places[1:]):
            dx, dz = b[0] - a[0], b[1] - a[1]
            t = max(0., min(1., ((x - a[0]) * dx + (z - a[1]) * dz) / max(1e-6, dx * dx + dz * dz)))
            near.append((math.dist((x, z), (a[0] + t * dx, a[1] + t * dz)), min(a[2], b[2]) if dx * dx + dz * dz < 1.
                         else a[2] + t * (b[2] - a[2])))
        closest = min(near)[0]
        return min(height for off, height in near if off <= closest + 8.)

    def _collect(self):
        inside = {i for i, s in enumerate(self.course.seeds)
                  if i not in self.got and math.dist(self.pos[:2], s[:2]) <= self.pickup
                  and abs(self.pos[2] - s[2]) <= self.upright}
        for i in inside - self.inside:
            if i in self.skip:
                self.skip.discard(i)
                continue
            self.got.append(i)
        self.inside = inside
        if any(math.dist(self.pos, ring) <= self.ring for ring in self.rings):
            self.ringed = self.time

    def _beside_trunk(self, before, dt):
        """The trunk stops the rider or lets it go along, and it rises only as far as it comes out from below"""
        (west, east, middle), _ = TRUNK
        x, z, y = self.pos
        off = abs(z - middle)
        if not west < x < east or off >= trunk_width(y):
            return
        off, height = abs(before[1] - middle), before[2]
        if y > height:
            # Out a little, then up as far as there is room
            off += SLIDE * dt
            while y > height and trunk_width(y) > off:
                y = max(height, y - .005)
        push = math.radians(self.yaw)
        along = math.copysign(SLIDE, math.sin(push)) if abs(math.sin(push)) > abs(math.cos(push)) else 0.
        self.pos = [before[0] + along * dt, middle + math.copysign(max(off, trunk_width(y)), before[1] - middle), y]
        self.velocity = [0., 0.]

    def _beside_statue(self, before):
        """Something round that is wider at its top: nobody gets through it, nor up through what juts out"""
        seed = self.course.seeds[self.statue - 1]
        foot, wide, low, top = STATUE
        off, was = math.dist(self.pos[:2], seed[:2]), math.dist(before[:2], seed[:2])
        low, top = seed[2] - low, seed[2] - top
        if off >= wide or self.pos[2] >= top or off >= foot and self.pos[2] <= low:
            return
        if before[2] >= top:
            self.pos[2] = top
        elif was >= wide or was >= foot and off < foot:
            # Against it
            self.pos[:2] = before[:2]
            self.velocity = [0., 0.]
            off = was
        if foot <= off < wide and before[2] <= low:
            self.pos[2] = min(self.pos[2], low)

    def still(self, image, now):
        """If the picture is the one of the last look, but for her wings"""
        last, self.stood = self.stood, (*self.pos, self.view)
        return last is not None and math.dist(last[:3], self.pos) < .1 and abs(turn(last[3] - self.view)) < .5

    def loop(self, **kwargs):
        self.framed = self.clock.now
        while self.frame < 6000:
            shot = (self.look - self.think) * self.random.uniform(.8, 1.4)
            if self.random.random() < self.slow:
                shot += self.look
            # What the pilot did since the last frame took time as well
            passed = self.clock.now - self.framed + shot
            self._advance(passed)
            self.framed = self.clock.now = self.framed + passed
            self.frame += 1
            self.speeds = [s for s in self.speeds if s[0] >= self.time - 1.] + [(self.time, self.speed)]
            yield None

    # Readings
    def misreads(self, name, value, chance=None):
        """The wrong reading of `name` on this look, None for a right one"""
        until, wrong = self.wrong.get(name, (0., None))
        if self.time < until:
            return wrong
        if self.random.random() < (self.misread if chance is None else chance) * self.look / self.lasting:
            wrong = value()
            self.wrong[name] = self.time + self.lasting, wrong
            return wrong
        return None

    def reckon(self, place, radius):
        self.strayed = None

    def fix(self, image, rotation=False, near=None):
        self.clock.tick(self.think * self.random.uniform(.8, 1.2))
        if self.blind and self.misreads('place', lambda: True, self.blind):
            return SimpleNamespace(position=None, plane=100000, camera=None, local=False, similarity=.3, inlier=.1)
        noise = self.random.uniform(-self.noise, self.noise), self.random.uniform(-self.noise, self.noise)
        self.ui.minimap.pending = None
        if self.gone is not None and math.dist(self.pos[:2], self.gone[:2]) < self.gone[2] and not (
                self.faint and near is not None and math.dist(self.pos[:2], near[0]) < max(12., near[1])):
            return SimpleNamespace(position=None, plane=100000, camera=None, local=False, similarity=.4, inlier=.8)
        plain = self.plain is not None and math.dist(self.pos[:2], self.plain[:2]) < self.plain[2]
        if plain and near is not None and near[2] and math.dist(self.pos[:2], near[0]) < near[1]:
            # The best place of those near is hers, or some metres along the roof
            noise = 5. * noise[0], 5. * noise[1]
        elif plain:
            if self.frame % 4 == 0:
                self.ui.minimap.pending = self.pos[0] + noise[0], self.pos[1] + noise[1]
            return SimpleNamespace(position=None, plane=100000, camera=None, local=False, similarity=0., inlier=0.)
        if self.cone:
            self.cone_error = max(-self.cone, min(self.cone, self.cone_error + self.random.uniform(-8., 8.)))
        camera = (self.view + self.random.uniform(-4., 4.) + self.cone_error) % 360
        if self.frame in self.flip:
            camera = (camera + 180.) % 360
        off = self.misreads('cone', lambda: self.random.choice((-1, 1)) * self.random.uniform(60, 110))
        if off is not None:
            camera = (camera + off) % 360
        if self.strayed is None and self.random.random() < self.stray * self.look:
            angle = self.random.uniform(0., 2. * math.pi)
            self.strayed = 50. * math.sin(angle), 50. * math.cos(angle)
        if self.strayed is not None:
            noise = self.strayed
        return SimpleNamespace(position=(self.pos[0] + noise[0], self.pos[1] + noise[1]), plane=100000,
                               camera=camera, local=True, similarity=.95, inlier=.8, near=plain, margin=None)

    def markers(self, image, ranged=True):
        """The flight camera 6 m behind the rider at its height, 7.5 degrees down, along the camera yaw."""
        if self.count >= len(self.course.seeds):
            return []
        seed = self.course.seeds[self.shown]
        yaw = math.radians(self.view)
        eye = self.pos[0] - 6. * math.sin(yaw), self.pos[1] - 6. * math.cos(yaw), self.pos[2]
        dx, dz, dy = (s - e for s, e in zip(seed, eye))
        forward = dx * math.sin(yaw) + dz * math.cos(yaw)
        side = dx * math.cos(yaw) - dz * math.sin(yaw)
        # Pinhole through the pitched camera
        pitch = math.radians(self.tilt)
        depth = forward * math.cos(pitch) - dy * math.sin(pitch)
        if abs(depth) < .3:
            depth = .3 if depth >= 0 else -.3
        up = forward * math.sin(pitch) + dy * math.cos(pitch)
        x = 640 + 623.5 * side / abs(depth)
        y = 360 - 623.5 * up / abs(depth) + self.random.uniform(-15, 15)
        # Out of the view: on the edge ellipse towards the seed, behind the camera on its true side (157 degrees to the
        # left of the view it was drawn at (235, 418), 10041 12-24 15:45:47-46:22)
        cx, cy, a, b = race_look.MARKER_EDGE
        radius = math.hypot((x - cx) / a, (y - cy) / b)
        if radius > 1. or depth < 0:
            x, y = cx + (x - cx) / radius, cy + (y - cy) / radius
        if y > cy + .6 * b and (radius > 1. or depth < 0) and self.misreads('hidden', lambda: True, self.hide):
            return []
        near = math.dist(self.pos[:2], seed[:2])
        if near < 25. and self.misreads('wings', lambda: True, self.wings * (1. if near < 8. else .5)):
            return []
        x, y = int(x), int(y)
        # From her feet, cut to whole metres
        feet = *self.pos[:2], self.pos[2] - FEET
        return [Marker(x, y, int(math.dist(feet, seed)) if ranged else None)]

    def score(self, image):
        total = len(self.course.seeds)
        more = self.count + 9
        wrong = self.misreads('counter',
                              lambda: self.random.choice(((0, 0, 0), (more if more <= total else 0, 0, total))))
        if wrong is not None:
            return wrong
        return self.count, total - self.count, total

    def hud_speed(self, image, now=None):
        """In m/s, .3 s behind her place"""
        if self.frozen:
            return 8.05
        return round(next((v for t, v in reversed(self.speeds) if t <= self.time - .3), 0.), 2)
