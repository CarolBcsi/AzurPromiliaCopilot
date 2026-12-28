"""
Plays T24 without the game: the pilot of tasks/explore/minigames/mole_pilot.py on the real holes, with the moles drawn
as the game's blueprint draws them, late pictures, a minimap a little off and a question mark that is not always read.

    python -m tests.explore.mole_sim 20267 --rounds 40
"""
import argparse
import logging
import math
import random
from functools import lru_cache
from types import SimpleNamespace

from tasks.explore.minigames.cage_route import _floor
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.mole import straight
from tasks.explore.minigames.mole_pilot import Pilot, clear, plan_post
from tasks.explore.minigames.mole_sight import CAMERAS, GLYPH_AT, holes_of, mark_at, readable
from tasks.explore.minigames.scarecrow import _wild_places
from tasks.map.control.waypoint import GotoController
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.walk import load_walk

TICK = .02
HOLE, SIGN = 6040770, 6040761
# Every round begins with 70 s on the clock: 21 recorded ones on 7 boards, 12-15 to 12-27, showed 1:00 to 1:05 some 5 s
# after their start. challengeTime of the table says 90 at 12056 and 20016, 80 at 12055
SECONDS = 70.


class Moles:
    """Two moles and a decoy, one drawn for a free hole after every pause: 2 to 3 s, 0 to 1 s in the second half"""

    def __init__(self, holes, seconds, rng, up=3., dig=1., caught=1.):
        self.holes, self.seconds, self.random = holes, seconds, rng
        self.up, self.dig, self.caught = up, dig, caught
        self.free, self.empty = [0, 1, 2], list(range(len(holes)))
        # Which one: (hole, since when, when it was hit)
        self.shown = {}
        self.next = rng.uniform(2, 3)
        self.score = self.came = 0

    def step(self, now):
        for one, (hole, since, hit) in list(self.shown.items()):
            if now >= (since + (5. if one == 2 else self.up + self.dig) if hit is None else hit + self.caught):
                del self.shown[one]
                self.free.append(one)
                self.empty.append(hole)
        while now >= self.next:
            if self.free:
                one = self.free.pop(self.random.randrange(len(self.free)))
                hole = self.empty.pop(self.random.randrange(len(self.empty)))
                self.shown[one] = hole, self.next, None
                self.came += one < 2
            self.next += self.random.uniform(2, 3) if self.next < self.seconds / 2 else self.random.uniform(0, 1)

    def swing(self, now, here, facing, reach, wide):
        """A hit takes everything in reach, the decoy too"""
        for one, (hole, since, hit) in list(self.shown.items()):
            at = self.holes[hole]
            dist = math.dist(here, at[:2])
            if (hit is None and dist <= reach and (dist < .6 or abs(angle_diff(bearing(here, at), facing)) <= wide)
                    and now - since < (5. if one == 2 else self.up)):
                self.shown[one] = hole, since, now
                self.score = max(0, self.score + (1 if one < 2 else -2))


class Round:
    """
    Args:
        look: Seconds between two pictures
        late: Seconds from a touch to its effect
        age: Seconds a picture is old when it is there
        noise: Metres the minimap is off
        reach, wide: Metres and degrees to a side of a swing
        root: Seconds a swing holds her
        read: Share of the question marks read of those in plain sight
        run: Her speed
        check: Seconds the search for kibo takes before a swing, up to twice that
        up: Seconds a mole can be hit
        shows: Seconds its question mark is there
        floor: Ground height at a place, None for all at the height of the holes
        rough: Metres the ground at a hole, and where she stands, is higher or lower than the map has it
        sway: Degrees the view turns while she runs, and until it has caught up with her
        blind: Share of the time the cone of the minimap is read 30 to 75 degrees off or not at all, for 5 to 40 s in a
            row, as on the golden field of 20015. The view was turned by it before the round
    """

    def __init__(self, holes, sign, post, seconds, seed=0, look=.35, late=.2, age=.15, noise=.12, reach=1.7, wide=50.,
                 root=.45, read=.9, run=4.25, cone=2., check=.15, up=3., shows=2.2, floor=None, rough=.18, sway=2.,
                 blind=0.):
        self.random = random.Random(seed)
        self.moles = Moles(holes, seconds, self.random, up=up)
        self.shows, self.floor, self.rough, self.sway = shows, floor, rough, sway
        self.heights = {}
        # The game has one of the two, nothing tells which
        self.camera = CAMERAS[seed % len(CAMERAS)]
        self.holes, self.seconds, self.now = holes, seconds, 0.
        self.x, self.z = sign[:2]
        # (until when, degrees the cone is read off, None for not at all)
        self.cones, until = [], 0.
        while until < seconds + 40.:
            until += self.random.uniform(5, 40)
            lies = blind > 0 and self.random.random() < blind
            wrong = self.random.choice((-1, 1)) * self.random.uniform(30, 75)
            self.cones.append((until, 0. if not lies else None if self.random.random() < .3 else wrong))
        begun = self.cones[0][1]
        self.view = (post.view + self.random.gauss(0, 4)
                     - (begun if begun is not None else self.random.uniform(-60, 60))) % 360.
        self.look, self.late, self.age, self.noise, self.read = look, late, age, noise, read
        self.reach, self.wide, self.root, self.run, self.cone, self.check = reach, wide, root, run, cone, check
        self.stick, self.facing, self.held, self.orders, self.swings = None, 0., 0., [], []
        self.pictures = [(0., (self.x, self.z), {})]
        self.scores, self.strikes, self.struck = [], 0, []
        self.joystick = SimpleNamespace(camera=0., steer=self.steer, tap=self.tap, release=self.release,
                                        camera_turn=self.camera_turn, is_down=False)

    def wait(self, seconds):
        end = self.now + seconds
        while self.now < end:
            self.now += TICK
            self.moles.step(self.now)
            while self.orders and self.orders[0][0] <= self.now:
                _, what, value = self.orders.pop(0)
                if what == 'stick':
                    self.stick = value
                elif what == 'turn':
                    self.view = (self.view + value) % 360.
                else:
                    self.held = self.now + self.root
                    self.swings.append(self.now + .2)
                    self.strikes += 1
                    self.struck.append(self.now)
            if self.stick is not None:
                self.facing = self.stick
                if self.now >= self.held:
                    turn = math.radians(self.stick)
                    self.x, self.z = (self.x + self.run * TICK * math.sin(turn),
                                      self.z + self.run * TICK * math.cos(turn))
            for swing in [s for s in self.swings if s <= self.now]:
                self.swings.remove(swing)
                self.moles.swing(self.now, (self.x, self.z), self.facing, self.reach, self.wide)
            self.pictures.append((self.now, (self.x, self.z), dict(self.moles.shown)))
            self.scores.append(self.moles.score)

    def order(self, what, value=None):
        self.orders.append((self.now + self.late, what, value))

    def steer(self, bearing_, radius, after=0.):
        self.wait(after)
        # Seen from the view she has, sent by the view the pilot believes in
        self.order('stick', (bearing_ - self.joystick.camera + self.view) % 360.)
        self.wait(.03 if self.joystick.is_down else .08)
        self.joystick.is_down = True

    def release(self, after=0.):
        self.wait(after)
        self.order('stick')
        self.joystick.is_down = False

    def camera_turn(self, degree):
        """The drag takes .1 s, and the view a second"""
        self.wait(.1)
        for n in range(10):
            self.orders.append((self.now + self.late + n * .1, 'turn', degree * self.random.uniform(.95, 1.05) / 10.))
        self.orders.sort(key=lambda o: o[0])
        return True

    def tap(self, point, delay_ms=0):
        self.wait(delay_ms / 1000.)
        self.order('tap')
        self.wait(.04)

    def off(self, what):
        """Metres the ground at a place is off the map, the same for the whole round"""
        return self.heights.setdefault(what, self.random.gauss(0, self.rough))

    def picture(self):
        """(when it was taken, fix, question marks on it)"""
        taken = self.now - self.age
        when, place, shown = next((p for p in reversed(self.pictures) if p[0] <= taken), self.pictures[0])
        # The camera comes after her
        behind = next((p[1] for p in reversed(self.pictures) if p[0] <= taken - .12), place)
        view = self.view + self.random.gauss(0, self.sway if math.dist(place, behind) > .1 else self.sway / 4)
        self.pictures = self.pictures[-200:]
        found = []
        for one, (hole, since, hit) in shown.items():
            at = self.holes[hole]
            if one == 2 or hit is not None or not .5 <= when - since <= .5 + self.shows:
                continue
            floor = self.floor(place) if self.floor is not None else None
            rise = 0. if floor is None else at[2] - floor + self.off(at) - self.off((place[0] // 2, place[1] // 2))
            if self.random.random() < self.read * clear(behind, view, at, rise, self.camera):
                x, y, depth = mark_at(math.dist(behind, at[:2]), angle_diff(bearing(behind, at), view), rise,
                                      self.camera)
                # As on the films: 5 px, 8 px, and one that just came up is bigger
                size = GLYPH_AT / depth * self.random.uniform(.85, 1.15) * (1.35 if when - since < .8 else 1.)
                if not readable(size):
                    # 20268 12-28 was lost 3 of 10 to this, with every simulated round at 9 and 10
                    continue
                found.append((x + self.random.gauss(0, 5), y + self.random.gauss(0, 8), size))
        off = self.random.uniform(-18, 18) if self.random.random() < .2 else self.random.gauss(0, self.cone)
        lie = next(c[1] for c in self.cones if c[0] > when)
        cone = None if lie is None else (self.view - GotoController.CONE_OFFSET + off + lie) % 360.
        fix = SimpleNamespace(position=tuple(v + self.random.gauss(0, self.noise) for v in place), camera=cone)
        return when, fix, found


def course(plid):
    spec = minigame_spec(plid)
    holes = [tuple(spec.object_world_pos(o)) for o in spec.objects_by_spawner(HOLE)]
    sign = tuple(spec.object_world_pos(spec.objects_by_spawner(SIGN)[0]))
    return spec, holes, sign


def play(plid, post, seed=0, **kwargs):
    """
    Returns:
        Round: After its last second
    """
    spec, holes, sign = course(plid)
    walk = load_walk(spec.plane)

    @lru_cache(maxsize=None)
    def ground(x, z):
        return _floor(walk.mesh, (x, z))

    def floor(here):
        # The holes are 1 m apart in height at 20267
        return ground(round(here[0], 1), round(here[1], 1))

    game = Round(holes, sign, post, kwargs.pop('seconds', SECONDS), seed=seed, floor=floor, **kwargs)
    seen = []
    pilot = Pilot(game, spec, holes, post, floor=floor, free=lambda a, b: straight(walk, a, b),
                  see=lambda image, here, view, all_, floor: holes_of(seen, here, view, all_, floor),
                  clock=lambda: game.now, wild=_wild_places(spec, spec.pos))
    due, score = 0., 0
    while game.now < game.seconds:
        if game.now < due:
            game.wait(due - game.now)
        due = game.now + game.look * game.random.uniform(.8, 1.3)
        taken, fix, seen[:] = game.picture()
        # The counter is read twice before it counts
        points = game.scores[-int(.5 / TICK):][:1]
        if points and points[0] != score:
            if points[0] > score:
                pilot.scored()
            score = points[0]
        pilot.look(None, fix, game.now, taken)
        pilot.act(lambda: game.wait(game.check * game.random.uniform(.7, 2.)) or True)
    return game


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('id', type=int, nargs='+')
    parser.add_argument('--rounds', type=int, default=40)
    parser.add_argument('--first', type=int, default=0)
    parser.add_argument('--set', nargs='*', default=[], help='name=value of Round')
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    from tasks.explore.minigames import chick_pilot, mole_pilot

    chick_pilot.logger = mole_pilot.logger = SimpleNamespace(info=lambda *a: None)
    more = {k: float(v) for k, v in (s.split('=') for s in args.set)}
    for plid in args.id:
        spec, holes, sign = course(plid)
        post = plan_post(load_walk(spec.plane), sign, holes)
        if post is None:
            print(plid, 'no post')
            continue
        games = [play(plid, post, seed, **more) for seed in range(args.first, args.first + args.rounds)]
        n = len(games)
        tiers = [int(spec.parsed_params()[t]) for t in ('tier1', 'tier2', 'tier3')]
        print(plid, post, f'{sum(clear(post.point, post.view, h) for h in holes):.1f} of {len(holes)} seen,',
              f'score {sum(g.moles.score for g in games) / n:.1f},',
              'stars ' + ' '.join(f'{sum(g.moles.score >= t for g in games)}' for t in tiers) + f' of {n},',
              f'{sum(g.moles.came for g in games) / n:.0f} moles, {sum(g.strikes for g in games) / n:.0f} strikes',
              flush=True)


if __name__ == '__main__':
    main()
