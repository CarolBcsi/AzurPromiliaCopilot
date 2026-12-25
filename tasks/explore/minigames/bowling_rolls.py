"""
T19 滚地飞犰: which way to roll, from the places of the barrels and fences in the game data.

The armadillo rolls the way it looks, not the way the camera looks. It keeps the direction the character had when
奇波变身 was tapped until the movement stick turns it. Up to 12-25 only the camera was turned: all 20 rounds of
12-15..12-25 in which every roll missed go through no barrel by the direction walked before the tap, and the one that
hit, 8 of 10 on 20202 at 288° with the camera at 339°, goes through 7 to 9. 12036 on 12-25 left the area at 82° from the
launch, the character had looked to 81°, the camera to 68.5°.

A roll comes off the fences like a ball, up to six times inside a pen, and goes on for 40 to 60 m. One that gets out of
the challenge area loses the round with all that is down.
"""
import math
from functools import lru_cache

import numpy as np

# A barrel falls when the armadillo passes within this distance of its centre (body + barrel radius), metres
HIT_RADIUS = .9
# The armadillo touches a fence when its centre comes within this distance of the fence line: the rolling body
# (barrel radius 0.49 in world_item 602164, about the same) plus the half width of the fence box
BODY_RADIUS = .5
# Bearings looked at, degrees
STEP = .5
# How far a roll goes, metres, released at .58 of the gauge. Seen: under 50 on 12035 (it came back over the launch and
# lay inside), over 40 on 12036, about 60 down the slope of 20202
TRAVELS = 30., 37., 45., 52., 60.
BOUNCES = 10
# Degrees a roll may start beside the bearing asked, and come off a fence beside the angle of a ball (middle error)
AIM_ERROR = 1.5
BOUNCE_ERROR = 5.
# Sets of such rebounds, and rounds played for a decision
VARIANTS = 4
ROUNDS = 240


def _rail_ends(rail):
    """A rail is ((x, z) centre, fence bearing, half length, half width)."""
    (cx, cz), direction, half, _ = rail
    ux, uz = math.sin(math.radians(direction)), math.cos(math.radians(direction))
    return (cx - ux * half, cz - uz * half), (cx + ux * half, cz + uz * half)


def spec_rails(spec):
    """Rebound0 fences of a board from the client playable asset (bowling_rails.RAILS)."""
    from tasks.explore.minigames.bowling_rails import FENCE_HALF_LENGTH, FENCE_HALF_WIDTH, RAILS

    return [((spec.pos[0] + dx, spec.pos[1] + dz), (yaw + 90.) % 360., FENCE_HALF_LENGTH * scale,
             FENCE_HALF_WIDTH * scale) for _, dx, dz, yaw, scale in RAILS.get(spec.id, ())]


def _contact(p, u, rails):
    """
    First contact of circles moving from p along the units u with the rails.

    Args:
        p, u: Arrays (rolls, 2)
        rails: Arrays of the ends a and b (rails, 2) and the distance r between the lines at a contact (rails)

    Returns:
        tuple[np.ndarray, np.ndarray]: Metres to it (inf: none) and the unit normal there
    """
    a, b, r = rails
    if not len(a):
        return np.full(len(p), np.inf), np.zeros_like(p)
    length = np.linalg.norm(b - a, axis=1)
    e = (b - a) / length[:, None]
    n = np.stack([-e[:, 1], e[:, 0]], axis=1)
    times, normals = [], []
    with np.errstate(divide='ignore', invalid='ignore'):
        # The two sides
        rel = a[None] - p[:, None]
        across, dn = (rel * n).sum(2), u @ n.T
        for side in (1., -1.):
            t = (across + side * r) / dn
            along = ((t[..., None] * u[:, None] - rel) * e).sum(2)
            times.append(np.where((t > 1e-6) & (along >= 0) & (along <= length), t, np.inf))
            normals.append(np.broadcast_to(n, (len(p), *n.shape)))
        # The two ends
        for c in (a, b):
            f = p[:, None] - c[None]
            k = (f * u[:, None]).sum(2)
            t = -k - np.sqrt(k * k - ((f * f).sum(2) - r * r))
            t = np.where(t > 1e-6, t, np.inf)
            times.append(t)
            normals.append((f + np.where(np.isfinite(t), t, 0.)[..., None] * u[:, None]) / r[None, :, None])
    times, normals = np.concatenate(times, 1), np.concatenate(normals, 1)
    first = times.argmin(1)
    rows = np.arange(len(p))
    return times[rows, first], normals[rows, first]


def roll(origin, bearings, barrels, rails, *, area=None, travel=TRAVELS[-1], bounces=BOUNCES, turned=None):
    """
    Rolls along some bearings, all at once.

    Args:
        origin: The launch, (x, z)
        bearings: Degrees
        barrels: [(x, z)]
        rails: See spec_rails
        area: ((x, z), radius) of the challenge
        turned (np.ndarray): Degrees each roll comes off its fences beside the angle of a ball, (rolls, bounces)

    Returns:
        tuple[np.ndarray, np.ndarray]: Metres rolled when each barrel falls (rolls, barrels), and when the roll gets out
            of the area (rolls), inf where it does not
    """
    angle = np.radians(np.asarray(bearings, float))
    p = np.repeat(np.asarray(origin, float)[None], len(angle), 0)
    u = np.stack([np.sin(angle), np.cos(angle)], 1)
    ends = [_rail_ends(rail) for rail in rails]
    walls = (np.array([e[0] for e in ends]).reshape(-1, 2), np.array([e[1] for e in ends]).reshape(-1, 2),
             np.array([BODY_RADIUS + rail[3] for rail in rails]))
    barrels = np.asarray(barrels, float).reshape(-1, 2)
    down, out = np.full((len(p), len(barrels)), np.inf), np.full(len(p), np.inf)
    gone = np.zeros(len(p))
    for bounce in range(bounces + 1):
        contact, normal = _contact(p, u, walls)
        leg = np.minimum(contact, travel - gone)
        rel = barrels[None] - p[:, None]
        ahead = (rel * u[:, None]).sum(2)
        beside = np.abs(rel[..., 0] * u[:, None, 1] - rel[..., 1] * u[:, None, 0])
        hit = (ahead > 0) & (ahead < leg[:, None]) & (beside < HIT_RADIUS)
        down = np.where(hit, np.minimum(down, gone[:, None] + ahead), down)
        if area is not None:
            f = p - np.asarray(area[0], float)
            k = (f * u).sum(1)
            edge = -k + np.sqrt(np.maximum(0., k * k - ((f * f).sum(1) - area[1] ** 2)))
            out = np.where(edge <= leg, np.minimum(out, gone + edge), out)
        gone = gone + leg
        if (gone >= travel - 1e-6).all():
            break
        p = p + u * leg[:, None]
        straight = u - 2 * (u * normal).sum(1)[:, None] * normal
        u = straight
        if turned is not None and bounce < turned.shape[1]:
            t = np.radians(turned[:, bounce])
            u = np.stack([straight[:, 0] * np.cos(t) + straight[:, 1] * np.sin(t),
                          straight[:, 1] * np.cos(t) - straight[:, 0] * np.sin(t)], 1)
            # Not into the fence again
            into = (u * normal).sum(1) * (straight * normal).sum(1) <= 0
            u = np.where(into[:, None], straight, u)
    return down, out


class Rolls:
    """
    The three rolls of a round, each chosen when it comes up: the bearing with the most stars over ROUNDS simulated
    rounds that have as many barrels down as the screen shows.
    """

    def __init__(self, origin, barrels, rails, area, scores, seed=1):
        self.scores = scores
        self.bearings = np.arange(0., 360., STEP)
        rng = np.random.default_rng(seed)
        turned = rng.normal(0., BOUNCE_ERROR, (VARIANTS, BOUNCES))
        down, out = roll(origin, np.tile(self.bearings, VARIANTS), barrels, rails, area=area,
                         turned=np.repeat(turned, len(self.bearings), 0))
        bits = 1 << np.arange(len(barrels))
        shape = VARIANTS, len(self.bearings), len(TRAVELS)
        # Which barrels fall, one bit each, and if the roll stays in the area: variant x bearing x travel
        self.falls = np.stack([(down <= t) @ bits for t in TRAVELS], 1).reshape(shape)
        self.stays = np.stack([out > t for t in TRAVELS], 1).reshape(shape)
        counts = np.array([bin(i).count('1') for i in range(1 << len(barrels))])
        self.counts = counts
        stars = sum((counts >= score).astype(float) for score in scores)
        # A round played to its end counts for the region, every star has its chest, and more barrels help the next roll
        self.worth = 1. + stars + .5 * np.minimum(counts, scores[-1]) / scores[-1]
        self.beside = np.rint(rng.normal(0., AIM_ERROR / STEP, (3, ROUNDS))).astype(int)
        self.variant = rng.integers(VARIANTS, size=(3, ROUNDS))
        self.travel = rng.integers(len(TRAVELS), size=(3, ROUNDS))
        self.down = np.zeros(ROUNDS, int)

    def next(self, turn, knocked):
        """
        Args:
            turn (int): 0 to 2
            knocked (int): Barrels down

        Returns:
            tuple[float, float, float]: Bearing, barrels down after it, and how likely it stays in the area
        """
        far = np.abs(self.counts[self.down] - knocked)
        self.down = np.resize(self.down[far == far.min()], ROUNDS)
        index = (np.arange(len(self.bearings))[:, None] + self.beside[turn]) % len(self.bearings)
        after = self.falls[self.variant[turn], index, self.travel[turn]] | self.down
        stays = self.stays[self.variant[turn], index, self.travel[turn]]
        value = np.where(stays, self.worth[after], 0.).mean(1)
        # The middle of bearings that are as good
        around = np.stack([np.roll(value, k) for k in range(-4, 5)]).mean(0)
        best = int((value + .1 * around).argmax())
        self.down = after[best][stays[best]] if stays[best].any() else self.down
        return float(self.bearings[best]), float(self.counts[after[best]].mean()), float(stays[best].mean())


@lru_cache(maxsize=8)
def _board(spec):
    from tasks.explore.minigames.bowling import _barrels

    starts = spec.objects_by_tag('start')
    barrels = _barrels(spec)
    if len(starts) != 1 or not barrels or not spec.target_3star_score:
        return None
    return spec.object_world_pos(starts[0])[:2], [spec.object_world_pos(o)[:2] for o in barrels]


def spec_rolls(spec):
    """
    Returns:
        Rolls | None: None without a launch or barrels
    """
    board = _board(spec)
    if board is None:
        return None
    return Rolls(*board, spec_rails(spec), (spec.pos[:2], spec.range), spec.scores, seed=spec.id)


def view_bearing(spec):
    """Bearing from the launch to the middle of the barrels: there most of them are on screen, and tell the view"""
    board = _board(spec)
    if board is None:
        return None
    (x0, z0), barrels = board
    x, z = np.mean(barrels, 0)
    return math.degrees(math.atan2(x - x0, z - z0)) % 360.
