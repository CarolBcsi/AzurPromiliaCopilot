"""T19: where a roll goes. It follows the way the armadillo looks, off the fences and in or out of the area."""
import math
import random
from dataclasses import replace

import numpy as np
import pytest

from tasks.explore.minigames import bowling, bowling_rolls as rolls
from tasks.explore.minigames.data import minigame_spec

BOARDS = 12035, 12036, 20009, 20095, 20202, 20203


def _board(pid):
    spec = minigame_spec(pid)
    origin = spec.object_world_pos(spec.objects_by_tag('start')[0])[:2]
    return spec, origin, [spec.object_world_pos(o)[:2] for o in bowling._barrels(spec)]


def _roll(pid, bearings, travel=60.):
    """Barrels down and metres to the edge of the area for each bearing"""
    spec, origin, barrels = _board(pid)
    down, out = rolls.roll(origin, bearings, barrels, rolls.spec_rails(spec), area=(spec.pos[:2], spec.range),
                           travel=travel)
    return np.isfinite(down).sum(1), out


def _hits(barrels, rails, bearing=0., **kwargs):
    down, _ = rolls.roll((0., 0.), [bearing], barrels, rails, travel=24., **kwargs)
    return np.flatnonzero(np.isfinite(down[0])).tolist()


def test_a_rail_across_the_lane_bounces_the_roll_back():
    barrels = [(0., 10.), (0., 12.)]
    assert _hits(barrels, []) == [0, 1]
    # A fence across the lane at 11 m: the first barrel falls, the roll comes back
    assert _hits(barrels, [((0., 11.), 90., 2., .15)]) == [0]
    assert _hits(barrels, [((0., 8.), 90., 2., .15)]) == []
    # A fence along the lane beside it does not stop it
    assert _hits(barrels, [((1.3, 8.), 0., 2., .15)]) == [0, 1]


def test_a_rail_at_45_degrees_banks_the_roll_sideways():
    # Rolling north into a fence running north-east turns the roll east: (3, 4.3) is reached, (0, 8) is not
    assert _hits([(3., 4.3), (0., 8.)], [((0., 5.), 45., 2., .15)]) == [0]


def test_the_area_ends_the_roll_where_it_is_left():
    _, out = rolls.roll((0., 0.), [0., 90.], [], [((0., 11.), 90., 2., .15)], area=((3., 0.), 20.), travel=60.)
    # North to the fence and back over the launch, east straight on
    assert out == pytest.approx([2 * 10.35 + math.sqrt(400 - 9), 23.], abs=.01)
    _, out = rolls.roll((0., 0.), [0., 90.], [], [], area=((3., 0.), 20.), travel=15.)
    assert np.isinf(out).all()


def test_rails_come_from_the_playable_asset():
    # Fence 21 of 20095 at yaw 38.68 runs at 128.68°, 8.3 m out across the axis: the front rail the wave cl
    # rolls ran into (measured on the replay as 126.5° at 9.1 m before the asset was decoded)
    spec = minigame_spec(20095)
    rails = rolls.spec_rails(spec)
    assert len(rails) == len(spec.objects_by_tag('Rebound0')) == 11
    front = [r for r in rails if abs(r[0][0] - (spec.pos[0] - 3.915)) < .01][0]
    assert front[1] == pytest.approx(128.68) and front[2] == 2. and front[3] == .15
    assert rolls.spec_rails(replace(spec, id=1)) == []


# Every lost round of 12-15 to 12-25 with the direction walked before 奇波变身 in the log: none hit a barrel, whatever
# lane the camera was turned to
@pytest.mark.parametrize('pid,walked', (
    (12035, 131), (12035, 132), (12036, 309), (12036, 358), (12036, 81), (20009, 67), (20009, 255), (20095, 208),
    (20095, 213), (20202, 303), (20202, 305), (20203, 181)))
def test_the_lost_rounds_missed_because_she_looked_another_way(pid, walked):
    hits, _ = _roll(pid, [walked - 1., walked, walked + 1.])
    assert hits.tolist() == [0, 0, 0]


def test_12036_leaves_the_area_where_it_did():
    # 12-25 05:49: the camera at 68.5° by the barrels, the character at 81°, found 33 m out at 82°, no fence on the way
    _, out = _roll(12036, [81.])
    assert out[0] == pytest.approx(32., abs=1.5)


def test_20202_comes_back_over_the_launch():
    # 12-24 14:24 and 01:15, walked at 304° and 298°: found at 35 and 37 m from the middle, behind the launch
    spec, origin, _ = _board(20202)
    for walked, seen in ((305., (63.1, 503.7)), (303., (30.1, 477.3))):
        _, out = _roll(20202, [walked], travel=70.)
        assert 50. < out[0] < 65.
        assert math.dist(seen, origin) > 45.


def test_the_only_hits_of_all_rounds_are_there_too():
    # 20202 12-21 21:13: 8 of 10 with the first roll, walked at 286 to 290°, the camera at 339.5°
    hits, out = _roll(20202, [286., 287., 288., 289., 290.])
    assert hits.max() >= 8 and hits.min() >= 6 and np.isinf(out).all()


def _path(origin, bearing, ends, travel, rng, scatter):
    """One roll as a list of corners, with the reflections of another program than bowling_rolls"""
    p, a = origin, math.radians(bearing)
    points = [p]
    while travel > 1e-6 and len(points) < 14:
        step = .05
        u = math.sin(a), math.cos(a)
        moved = 0.
        wall = None
        while moved < travel:
            q = p[0] + u[0] * step, p[1] + u[1] * step
            for (x1, z1), (x2, z2), r in ends:
                ex, ez = x2 - x1, z2 - z1
                t = max(0., min(1., ((q[0] - x1) * ex + (q[1] - z1) * ez) / (ex * ex + ez * ez)))
                n = q[0] - x1 - t * ex, q[1] - z1 - t * ez
                d = math.hypot(*n)
                if d < r and n[0] * u[0] + n[1] * u[1] < 0:
                    wall = n[0] / d, n[1] / d
                    break
            if wall:
                break
            p, moved = q, moved + step
        points.append(p)
        travel -= moved
        if wall is None:
            break
        dot = u[0] * wall[0] + u[1] * wall[1]
        v = u[0] - 2 * dot * wall[0], u[1] - 2 * dot * wall[1]
        a = math.atan2(*v) + math.radians(rng.gauss(0., scatter))
        travel *= .93
    return points


def _played(board, rng, aim, scatter):
    """A round: the lanes are asked for as in the game, with the count on the screen only"""
    spec, origin, barrels = board
    ends = [(*rolls._rail_ends(rail), rolls.BODY_RADIUS + rail[3]) for rail in rolls.spec_rails(spec)]
    chooser = rolls.spec_rolls(spec)
    down = set()
    for turn in range(3):
        lane = chooser.next(turn, len(down))[0]
        points = _path(origin, lane + rng.gauss(0., aim), ends, rng.uniform(32., 58.), rng, scatter)
        for a, b in zip(points, points[1:]):
            length = max(math.dist(a, b), 1e-6)
            for i, (x, z) in enumerate(barrels):
                t = max(0., min(1., ((x - a[0]) * (b[0] - a[0]) + (z - a[1]) * (b[1] - a[1])) / length ** 2))
                if math.dist((x, z), (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))) < rolls.HIT_RADIUS:
                    down.add(i)
            if math.dist(b, spec.pos[:2]) > spec.range:
                return -1
    return sum(len(down) >= score for score in spec.scores)


@pytest.mark.parametrize('pid', BOARDS)
def test_every_board_is_won_from_the_launch(pid):
    board = _board(pid)
    stars = [_played(board, random.Random(100 * pid + n), 2., 6.) for n in range(12)]
    # Never out of the area: that loses the round
    assert min(stars) >= 0
    assert sum(s == 3 for s in stars) >= 10, stars


def test_with_three_stars_down_the_roll_stays_inside():
    for pid in BOARDS:
        chooser = rolls.spec_rolls(minigame_spec(pid))
        chooser.next(0, 0)
        assert chooser.next(1, minigame_spec(pid).target_3star_score)[2] >= .99


def test_a_board_without_barrels_has_no_rolls():
    spec = minigame_spec(20203)
    empty = replace(spec, objects=tuple(o for o in spec.objects if o.tag != 'blq'))
    assert rolls.spec_rolls(empty) is None and rolls.view_bearing(empty) is None
