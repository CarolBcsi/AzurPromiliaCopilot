"""嘟噜回巢 as the client plays it, for the real HerdRound: its behaviour trees, and eyes and hands with the
errors measured on our recorded rounds.

A Dulu (bevtree_puzzle_herd_dulu, .._escape, .._idle): with the player within 8 m it stops for 0.35 s, then every 0.3 s
takes a point 3-5 m away in a cone straight away from him and runs there at 5 m/s. Out of his reach it stops, and 5 s
later strolls back to within 2 m of its first place at 2 m/s.
It stops every time he comes near: in the five rounds of 12-25 the nearest Dulu was 5 to 7 m off in 45 of 100 looks
near one, here in 50. With the stop only once in 5 s, as this was before, in 24.
"""
import math
import random
from dataclasses import dataclass
from types import SimpleNamespace

import numpy as np

from tasks.explore.minigames import dulu, dulu_herd, escort
from tasks.explore.minigames.dulu_field import Ground
from tasks.explore.minigames.dulu_herd import HerdRound, Marker, posts, prepare
from tasks.explore.minigames.dulu_pens import PENS
from tasks.map.control.waypoint import GotoController
from tasks.map.route.walk import load_walk

TICK = .05
BUSY = 4.


@dataclass
class Errors:
    """
    Measured on 1275 frames of seven rounds, 12-21 and 12-22, and on the round of 20111 of 12-24 15:36: 0 of 3 there,
    while a model with a quicker hand, finer places and no obstacles was won every time.
    """
    # Share of the markers that drop out, on screen and at the rim, and how likely the next look misses it too (42
    # dropouts: 25 of one look, 10 of two, 7 of three)
    unseen: float = .06
    unseen_rim: float = .06
    again: float = .4
    # A digit misread (2 of 1800, taken higher), a marker where none is
    digit: float = .005
    ghost: float = .02
    # The cone: spread in degrees, share of the reads that are far off
    cone: float = 1.5
    flip: float = .09
    # Metres of a place beside its raster, that raster, share of the looks without one
    place: float = .1
    raster: float = .84
    lost: float = .01
    # Seconds of a look, from 1440 looks of the five rounds of 12-25 17:36 to 18:00, .40 to .64 apart by the median and
    # .83 to 1.15 at the slowest tenth: from an order to the next picture, from there to the counter, the counter and
    # the clock, the minimap, the distance of one marker, the decision. Each is that times a log-normal of `uneven`
    shot: float = .07
    checks: float = .04
    counter: float = .16
    minimap: float = .09
    metres: float = .003
    think: float = .025
    uneven: float = .3
    # A busy host is slow for seconds on end (a look and the one eight later still go together, .08 to .36): the most a
    # whole round is slower than that, and the log-normal of every BUSY seconds
    host: float = 1.35
    bursts: float = .25
    # Share of the looks that take longer, and how long
    slow: float = .02
    pause: float = .6
    # Seconds from an order to the character's answer
    hand: float = .32
    # Degrees of a marker on the rim beside its ellipse
    rim: float = 1.5
    # Things that are in no data: posts, and steps she can go down but only jump up
    posts: int = 3
    steps: int = 2
    # A drag turns the camera by what was asked (CameraDrag), 3 of 39 much less. Seconds from its start until the view
    # moves, and until it stands: the bearings of the Dulu after 182 turns of the rounds of 12-26 and 12-27, in the
    # pictures .1, .2, .3 s after the order 0, .1 and .95 of a turn of up to 70 degrees are done, .9 of a longer one
    # after .4 s; and 9 turns with the marker of a chest on the screen. It was 1.1 s here until then
    turn: float = 1.
    turn_spread: float = .055
    turn_weak: float = .08
    turn_start: float = .15
    turn_seconds: float = .2
    # Seconds the drag itself takes, nothing else is done meanwhile
    drag: float = .25


def parts(spec):
    return (spec.object_world_pos(spec.objects_by_tag('trigger')[0]),
            [spec.object_world_pos(o) for o in spec.objects_by_tag('qibo')])


class Bird:
    def __init__(self, place):
        self.place = self.home = place
        self.way = None
        self.goal = self.stroll = None
        self.pick = self.quiet = self.wait = 0.
        self.startled = True
        self.unread = False

    def step(self, player, move, ground, cone, now, rng):
        if math.dist(player, self.place) >= 8.:
            self.goal, self.startled = None, True
            if now - self.quiet > 5.:
                if self.stroll is None or math.dist(self.place, self.stroll) < .3 or rng.random() < .003:
                    a, r = rng.uniform(0, 2 * math.pi), 2 * rng.random()
                    self.stroll = self.home[0] + r * math.cos(a), self.home[1] + r * math.sin(a)
                if self.way is not None and math.dist(self.place, self.home) > 3.:
                    # Its agent finds the way round fences
                    self.go(ground.down(self.way, self.place, 2.)[0], 2., move)
                else:
                    self.go(self.stroll, 2., move)
            return
        self.quiet, self.stroll = now, None
        if self.startled:
            self.startled, self.wait = False, now + .35
        if now < self.wait:
            return
        if self.goal is None or now >= self.pick:
            self.pick = now + .3
            away = math.atan2(self.place[0] - player[0], self.place[1] - player[1])
            for _ in range(8):
                h, r = away + math.radians(rng.uniform(-cone / 2, cone / 2)), rng.uniform(3., 5.)
                self.goal = self.place[0] + r * math.sin(h), self.place[1] + r * math.cos(h)
                if ground.is_free([self.goal])[0]:
                    break
        self.go(self.goal, 5., move)

    def go(self, to, speed, move):
        far = math.dist(self.place, to)
        if far > .05:
            heading = math.atan2(to[0] - self.place[0], to[1] - self.place[1])
            self.place = move(self.place, heading, min(speed * TICK, far))


class Game:
    """What HerdRound needs of the UI, over a model of the round."""

    def __init__(self, spec, seed, monkeypatch, errors=None, flat=False, driver=None):
        self.spec, self.rng, self.errors = spec, random.Random(seed), errors or Errors()
        self.pen, animals = parts(spec)
        self.cone, self.radius, rails = PENS[spec.id]
        self.ground = Ground(self.pen, [*rails, *posts(spec, self.pen)], None if flat else load_walk(spec.plane).mesh)
        self.birds = [Bird(tuple(a[:2])) for a in animals]
        for bird in self.birds:
            x, z = self.ground.x + self.pen[0] - bird.home[0], self.ground.z + self.pen[1] - bird.home[1]
            bird.way = self.ground.spread(np.where(np.hypot(x, z) < 2., 0., np.inf))
        self.total = len(self.birds)
        self.here = self.ground.nearest(tuple(spec.object_world_pos(spec.objects_by_tag('npc')[0])[:2]))
        self.now, self.duration = 0., float(spec.parsed_params()['gameDuration'])
        self.pitch, self.jumped, self.edges = self.rng.uniform(.26, .34), -9., []
        self.clutter()
        self.driver = driver or prepare(spec, self.pen, animals)
        # (from, degrees, start) of the last turn of the camera
        self.turning = self.rng.uniform(0, 360), 0., -9.
        self.stick, self.speed, self.orders, self.facing = None, 0., [], None
        self.map_camera = None
        self.trace = []
        # Every look takes that much longer than measured by the median, by the seconds of the round
        host = self.rng.uniform(1., self.errors.host)
        self.busy = [host * math.exp(self.rng.gauss(0., self.errors.bursts)) for _ in range(100)]
        self.due, self.picture = 0., self.shoot()
        self.device = SimpleNamespace(image=None)
        self.minimap = SimpleNamespace(update=self.fix, position=None)
        self.joystick = SimpleNamespace(camera=None, steer=self.steer, release=lambda: self.order(None), jump=self.jump,
                                        camera_turn=self.camera_turn)
        game = self

        class Clock:
            def __init__(self, limit, count=0):
                self.limit, self.started = limit, None

            def start(self):
                self.started = game.now
                return self

            reset = start

            def reached(self):
                return self.started is None or game.now - self.started >= self.limit

        monkeypatch.setattr(dulu_herd, 'Timer', Clock)
        monkeypatch.setattr(dulu_herd, 'time', SimpleNamespace(monotonic=lambda: game.now))
        monkeypatch.setattr(dulu_herd, 'read_markers', lambda image: self.markers())
        monkeypatch.setattr(dulu, 'escort_hud', self.hud)
        monkeypatch.setattr(escort, '_herd_count', self.count)
        monkeypatch.setattr(dulu_herd, 'OCR_HERD_CLOCK', SimpleNamespace(ocr_single_line=self.clock))

    # ---- the world ----
    @property
    def left(self):
        return max(0., self.duration - self.now)

    @property
    def view(self):
        start, degrees, since = self.turning
        return (start + degrees * min(1., max(0., (self.now - since) / self.errors.turn_seconds))) % 360

    def move(self, place, heading, metres):
        for a in (0., .5, -.5, 1., -1., 1.4, -1.4):
            length = metres * max(math.cos(a), .2)
            to = place[0] + math.sin(heading + a) * length, place[1] + math.cos(heading + a) * length
            if self.free(to):
                return to
        return place

    def clutter(self):
        """What stands there that no data knows, not at the pen and not where a Dulu starts"""
        def spot():
            while 1:
                a, r = self.rng.uniform(0, 2 * math.pi), self.rng.uniform(7., 22.)
                at = self.pen[0] + r * math.sin(a), self.pen[1] + r * math.cos(a)
                if self.free(at) and min(math.dist(at, self.here), *(math.dist(at, b.home) for b in self.birds)) > 4.:
                    return at
        for _ in range(self.errors.posts):
            self.ground.block(spot(), 1.3)
        for _ in range(self.errors.steps):
            x, z = spot()
            a = self.rng.uniform(0, 2 * math.pi)
            # Middle, direction up the step, half its length
            self.edges.append((x, z, math.sin(a), math.cos(a), 4.))
        self.here = self.ground.nearest(self.here)

    def up(self, a, b):
        """Whether the way from a to b leads up a step"""
        for x, z, ux, uz, half in self.edges:
            p, q = ((c[0] - x) * ux + (c[1] - z) * uz for c in (a, b))
            if p < 0. <= q and abs((b[0] - x) * uz - (b[1] - z) * ux) <= half:
                return True
        return False

    def jump(self):
        self.jumped = self.now + self.errors.hand

    def free(self, place):
        return bool(self.ground.is_free([place])[0])

    def run(self, seconds):
        """The world goes on for some seconds."""
        for _ in range(round(seconds / TICK)):
            self.now += TICK
            while self.orders and self.orders[0][0] <= self.now:
                _, self.stick, self.speed = self.orders.pop(0)
            if self.stick is not None:
                # Seen from the camera: she turns with it
                heading = (self.stick + self.view + GotoController.CONE_OFFSET) % 360
                self.facing = heading
                to = self.move(self.here, math.radians(heading), self.speed * TICK)
                if not self.up(self.here, to) or 0. <= self.now - self.jumped < .7:
                    self.here = to
            for bird in self.birds:
                bird.step(self.here, self.move, self.ground, self.cone, self.now, self.rng)
            self.birds = [b for b in self.birds if math.dist(b.place, self.pen[:2]) > self.radius]

    # ---- hands ----
    def steer(self, heading, run=False):
        self.order(heading - self.joystick.camera, 4.25 if run else 1.3)

    def order(self, stick, speed=0.):
        self.orders.append((self.now + max(.1, self.rng.gauss(self.errors.hand, .06)), stick, speed))

    def camera_turn(self, degrees):
        e, rng = self.errors, self.rng
        ratio = rng.gauss(e.turn, e.turn_spread) * (.6 if rng.random() < e.turn_weak else 1.)
        self.turning = self.view, degrees * ratio, self.now + self.errors.turn_start
        self.run(e.drag)

    # ---- eyes ----
    def shoot(self):
        """What the picture of a look shows, however long it takes to read it"""
        return SimpleNamespace(here=self.here, view=self.view, facing=self.facing, left=self.left,
                               birds=[(b, b.place) for b in self.birds])

    def takes(self, seconds):
        self.due += seconds * self.busy[int(self.now / BUSY) % 100] * math.exp(self.rng.gauss(0., self.errors.uneven))
        ticks = int(self.due / TICK)
        self.due -= ticks * TICK
        self.run(ticks * TICK)

    def hud(self, ui):
        self.takes(self.errors.checks)
        return self.picture.left > 0 and bool(self.picture.birds)

    def count(self, ui, total):
        self.takes(self.errors.counter / 2)
        return total - len(self.picture.birds)

    def clock(self, image):
        self.takes(self.errors.counter / 2)
        left = int(self.picture.left)
        return f'{left // 60:02d}:{left % 60:02d}:00'

    def loop(self, timeout=None, **kwargs):
        # A limit of its own (the walk), or the clock of the round
        limit = getattr(timeout, 'limit', self.duration + 20.)
        if timeout is not None:
            timeout.start()
        while self.now < limit:
            e = self.errors
            if self.rng.random() < e.slow:
                self.run(e.pause)
            self.takes(e.shot)
            self.picture = self.shoot()
            yield

    def appear(self, *args):
        return False

    def is_in_main(self):
        return True

    def fix(self, *args, **kwargs):
        e, rng, seen = self.errors, self.rng, self.picture
        self.takes(e.minimap)
        cone = seen.view + (rng.uniform(40, 320) if rng.random() < e.flip else rng.gauss(0, e.cone))
        place = None if rng.random() < e.lost else tuple(
            round(v / e.raster) * e.raster + rng.gauss(0, e.place) for v in seen.here)
        return SimpleNamespace(position=place, camera=cone % 360, similarity=.97, local=True, rotation=seen.facing)

    def markers(self):
        read, e, rng, seen = [], self.errors, self.rng, self.picture
        for bird, place in seen.birds:
            r = math.dist(seen.here, place)
            rel = math.radians(math.degrees(math.atan2(place[0] - seen.here[0], place[1] - seen.here[1]))
                               - seen.view + 4)
            ahead, side = r * math.cos(rel) + 5.25, r * math.sin(rel)
            shown = ahead > .5 and abs(side / ahead * 600) < 405
            bird.unread = rng.random() < (e.again if bird.unread else e.unseen if shown else e.unseen_rim)
            if bird.unread:
                continue
            metres = int(r)
            if rng.random() < e.digit:
                metres = rng.choice([metres % 10 or 1, metres + 10, abs(metres - rng.randint(2, 6)) or 1])
            if shown:
                read.append(Marker(640 + side / ahead * 600 + rng.gauss(0, 6), 360, metres))
            else:
                # On the ellipse, where the direction and the height over hers put it
                up = float(np.subtract(*self.ground.at(self.ground.height, [place, seen.here])))
                up = self.pitch * (ahead - 5.25) + dulu_herd.RIM_UP * (0. if math.isnan(up) else up)
                ring = math.atan2(side, up) + math.radians(rng.gauss(0, e.rim))
                read.append(Marker(638 + 416 * math.sin(ring), 364 - 234 * math.cos(ring), metres,
                                   'right' if side > 0 else 'left'))
        if rng.random() < e.ghost:
            read.append(Marker(rng.uniform(300, 980), 300, rng.randint(1, 40)))
        # What was seen gets old while it is worked out
        self.takes(e.metres * max(1, len(read)))
        self.takes(e.think)
        return read

    def play(self):
        self.round = HerdRound(self, self.spec, self.pen, parts(self.spec)[1], self.duration, self.driver)
        return self.round.play()
