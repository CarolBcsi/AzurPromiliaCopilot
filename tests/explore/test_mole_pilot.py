"""T24 阻止捣乱的地息灵: what she does in a round, and rounds against the game's own rules."""
import math
from types import SimpleNamespace

import pytest

from tasks.explore.minigames import mole, mole_pilot
from tasks.explore.minigames.mole import wild_beside
from tasks.explore.minigames.mole_pilot import REACHES, Heading, Pilot, Post, clear, holes_left, plan_post
from tasks.explore.minigames.mole_sight import CAMERAS
from tasks.explore.minigames.scarecrow import _wild_places
from tasks.map.route.walk import load_walk
from tests.explore import mole_sim

HOLES = [(0., 5., 0.), (4., 6., 0.), (-9., 4., 0.)]


class Stick:
    """The joystick with a clock: a touch takes the time it waits"""

    def __init__(self):
        self.now, self.camera, self.is_down, self.sent = 10., 0., False, []

    def steer(self, bearing, radius, after=0.):
        self.now += after
        self.sent.append(('go', round((bearing + 180.) % 360. - 180.), round(self.now, 2)))
        self.is_down = True

    def release(self, after=0.):
        self.now += after
        self.sent.append(('stop', round(self.now, 2)))
        self.is_down = False

    def camera_turn(self, degree):
        self.sent.append(('turn', degree))

    def tap(self, point, delay_ms=0):
        self.now += delay_ms / 1000.
        self.sent.append(('swing', round(self.now, 2)))


POST = Post((0., 0.), 0.)


def _pilot(moles=(), place=(0., 0.), post=POST):
    """`moles`: (hole, column) seen on every look"""
    stick = Stick()
    pilot = Pilot(SimpleNamespace(joystick=stick), SimpleNamespace(id=1), HOLES, post, clock=lambda: stick.now,
                  see=lambda image, here, view, holes, floor: sorted(
                      (math.dist(here, hole[:2]), hole, (column, 0.)) for hole, column in seen))
    seen = list(moles)

    def look(at=place, camera=0.):
        pilot.look(None, SimpleNamespace(position=at, camera=camera), stick.now, stick.now - .1)

    return pilot, stick, look, seen


def test_she_runs_at_the_mole_she_is_at_first_and_swings_on_the_way():
    pilot, stick, look, _ = _pilot([(HOLES[0], 640), (HOLES[1], 860)])
    look()
    pilot.act()
    # Five metres away: she is not there before the next look
    assert [s[0] for s in stick.sent] == ['go'] and stick.sent[0][1] == 0
    stick.now += .35
    look((0., 3.))
    pilot.act()
    go, swing = stick.sent[1:]
    # 2 m, less the way until the push shows, to 1.1 m from it, in one touch with the run
    assert go[0] == 'go' and swing[0] == 'swing' and swing[1] - go[2] == pytest.approx(.9 / 4.25, abs=.25)
    assert pilot.strikes == 1 and HOLES[0] not in pilot.moles and HOLES[1] in pilot.moles


def test_a_swing_faces_its_mole_until_it_hits():
    pilot, stick, look, seen = _pilot([(HOLES[0], 640)], (0., 4.))
    look()
    pilot.act()
    hit = stick.sent[-1][1]
    seen.clear()
    stick.now = hit + .3
    look((0., 4.))
    pilot.act()
    # Home again, but not before the swing is over
    kind, angle, until = stick.sent[-1]
    assert kind == 'go' and abs(angle) == 180 and until == pytest.approx(hit + mole_pilot.SWING, abs=.01)


def test_the_picture_from_before_the_hit_shows_no_new_mole():
    pilot, stick, look, _ = _pilot([(HOLES[0], 640)], (0., 4.))
    look()
    pilot.act()
    look((0., 4.))
    assert HOLES[0] not in pilot.moles
    # Still there after it: missed, and as old as it was
    begun = pilot.struck[HOLES[0]][1].early
    stick.now += .8
    look((0., 4.))
    assert pilot.moles[HOLES[0]].early == begun and pilot.tally[0] == [0, 1]


def test_no_swing_with_something_beside_her():
    pilot, stick, look, _ = _pilot([(HOLES[0], 640)], (0., 4.))
    look()
    pilot.act(lambda: False)
    assert [s[0] for s in stick.sent] == ['go', 'stop'] and not pilot.strikes


def test_a_mole_that_is_gone_before_she_is_there_is_left():
    pilot, stick, look, _ = _pilot([(HOLES[2], 100)])
    look()
    stick.now += 1.6
    look()
    pilot.act()
    assert not stick.sent


def test_moles_do_not_stay_for_ever():
    pilot, stick, look, seen = _pilot([(HOLES[0], 640)], (0., -2.))
    look()
    seen.clear()
    stick.now += .3
    look((0., -2.))
    # One look without it: grass moves. Hidden behind her it stays as long as it can be there
    assert HOLES[0] in pilot.moles
    stick.now += 2.6
    look((0., -2.))
    assert not pilot.moles


def test_the_reach_is_learnt_from_hits_and_misses():
    pilot, *_ = _pilot()

    def swing(rung, met):
        pilot.swings.append((0., rung, HOLES[0], True))
        pilot.scored() if met else pilot._learn(pilot.swings[-1], 1)
        return pilot.rung

    # A hit lets her try from farther, a miss there takes her back
    assert [swing(0, True), swing(1, True), swing(2, False)] == [1, 2, 1]
    # One miss after three hits says little, and the first step is always left
    assert [swing(1, True), swing(1, True), swing(1, False)] == [1, 1, 1]
    pilot, *_ = _pilot()
    assert [swing(0, False), swing(0, False)] == [0, 0]
    assert len(REACHES) == len(pilot.tally)


def test_a_point_belongs_to_the_swing_old_enough_for_it():
    pilot, stick, look, _ = _pilot()
    pilot.swings = [(9., 0, HOLES[0], True), (9.8, 1, HOLES[1], True)]
    # Read twice at 10.0: too late for the swing of 9.8
    pilot.scored()
    assert pilot.tally[:2] == [[1, 0], [0, 0]] and [s[1] for s in pilot.swings] == [1]
    # The other one never scored, wherever its mole was then
    stick.now = 12.
    look()
    assert pilot.tally[1] == [0, 1] and not pilot.swings


def test_no_swing_on_an_old_picture_nor_at_a_hole_that_is_not_on_it():
    pilot, stick, look, seen = _pilot([(HOLES[0], 640)], (0., 4.))
    look()
    stick.now += .55
    pilot.act()
    assert [s[0] for s in stick.sent] == ['go']
    # The mole of a look before, its hole is behind the camera now
    pilot, stick, look, seen = _pilot([(HOLES[0], 640)], (0., 3.8))
    look()
    seen.clear()
    pilot.heading.cones = [180.] * 40
    look((0., 2.), camera=180.)
    pilot.act()
    assert HOLES[0] in pilot.moles and [s[0] for s in stick.sent] == ['go']


@pytest.mark.parametrize('takes, swings', [(.3, 1), (1.2, 0)])
def test_no_swing_when_the_look_for_kibo_took_too_long(takes, swings):
    # One may have walked beside the mole since the picture
    pilot, stick, look, _ = _pilot([(HOLES[0], 640)], (0., 4.))
    look()

    def clear():
        stick.now += takes
        return True

    pilot.act(clear)
    assert [s[0] for s in stick.sent].count('swing') == swings == pilot.strikes
    # She does not run on until the next picture
    assert swings or not stick.is_down


def test_behind_a_rock_she_goes_by_the_post():
    pilot, stick, look, _ = _pilot([(HOLES[0], 640)], (1.5, 2.))
    pilot.free = lambda here, hole: False
    look()
    pilot.act()
    assert [s[0] for s in stick.sent] == ['go'] and stick.sent[0][1] == pytest.approx(-143, abs=8)
    # From the post every way is free
    look((.3, .3))
    pilot.act()
    assert abs(stick.sent[-1][1]) < 40


def test_the_view_is_the_middle_of_its_readings():
    """20505: a third of the cones 15 to 18 degrees off. The view is 3 degrees left of the cone"""
    pilot, stick, look, _ = _pilot()
    for camera in (44., 30., 44., 29., 43., 359., 44.):
        stick.now += .3
        look(camera=camera)
    assert pilot.view == pytest.approx(40., abs=1.)


def _walk(heading, start, bearing, seconds=.6, speed=mole_pilot.RUN, stick=0., ways=1):
    """She is sent `stick` degrees off the view and goes to a bearing, seen on two pictures a way"""
    turn, x, z, now = math.radians(bearing), 0., 0., start
    heading.sent.push(now - .3, stick, mole_pilot.RUN)
    heading.went((x, z), now, .3)
    for _ in range(ways):
        now += seconds
        x, z = x + speed * seconds * math.sin(turn), z + speed * seconds * math.cos(turn)
        heading.went((x, z), now, .3)
    return now


def test_her_ways_tell_the_view_where_the_cone_is_read_wrong():
    """20015 12-16 22:24: the cone said 260 for 40 s, by the moles on the screen the view was 290"""
    heading = Heading()
    for _ in range(40):
        heading.cone(43.)
    assert heading.view == 40. and not heading.sure
    now = _walk(heading, 10., 100.)
    assert heading.view == 40.
    _walk(heading, now + 5., 130., stick=30.)
    assert heading.view == pytest.approx(100.) and heading.sure
    heading.turned(-60.)
    assert heading.view == pytest.approx(40.)


def test_a_way_along_a_wall_says_nothing():
    heading = Heading()
    heading.cone(43.)
    _walk(heading, 10., 100., seconds=.9, speed=mole_pilot.RUN / 2, ways=3)
    assert heading.view == 40. and not heading.walks


def test_a_picture_without_a_cone_counts():
    pilot, stick, look, _ = _pilot(moles=[(HOLES[0], 640)])
    look(camera=None)
    assert pilot.view == pytest.approx(POST.view, abs=4.) and HOLES[0] in pilot.moles


def test_the_view_is_turned_to_the_one_of_the_post():
    pilot, stick, look, _ = _pilot(moles=[(HOLES[0], 640)])
    pilot.heading.walks = [60., 62.]
    look(camera=3.)
    pilot.act()
    assert [s[0] for s in stick.sent] == ['turn'] and stick.sent[0][1] == pytest.approx(-61., abs=2.)
    stick.now += .5
    look(camera=3.)
    pilot.act()
    assert len(stick.sent) == 1
    # The cone of the turning view is not read
    assert not pilot.heading.cones
    # Another mole by then
    stick.now += 3.
    look(camera=3.)
    pilot.act()
    assert stick.sent[1][0] == 'go' and pilot.view == pytest.approx(0., abs=4.)


def test_what_can_be_read():
    # Beside her and out to the edges of the screen, not behind her body, not behind the camera, not across the field
    assert clear((0., 0.), 0., (2., 4.)) == 1. and clear((0., 0.), 0., (3., 1.5)) > 0.
    assert clear((0., 0.), 0., (0., 4.)) == 0. and clear((0., 0.), 0., (1., -4.)) == 0.
    assert clear((0., 0.), 0., (3., 11.)) == 0.


@pytest.mark.parametrize('plid', (12055, 12056, 20015, 20016, 20267, 20268, 20505))
def test_every_field_has_a_post(plid):
    spec, holes, sign = mole_sim.course(plid)
    post = plan_post(load_walk(spec.plane), sign, holes)
    seen = [sum(clear(post.point, post.view, h, camera=camera) for h in holes) for camera in CAMERAS]
    assert min(seen) >= 2.5 and max(seen) >= 3
    assert max(math.dist(post.point, h[:2]) for h in holes) < 13.


@pytest.mark.parametrize('plid', (20267, 12056))
@pytest.mark.parametrize('kwargs', ({}, dict(look=.5, age=.3), dict(blind=.5)))
def test_rounds(plid, kwargs):
    spec, holes, sign = mole_sim.course(plid)
    post = plan_post(load_walk(spec.plane), sign, holes)
    scores = [mole_sim.play(plid, post, seed, **kwargs).moles.score for seed in range(6)]
    # With rough ground, a view that sways and late pushes: two stars on average, near to one with slow pictures
    # The bar was the first star itself while a simulated round had 90 s, the game's have 70
    assert sum(scores) / len(scores) >= int(spec.parsed_params()['tier1' if kwargs else 'tier2']) - bool(kwargs), scores


@pytest.mark.parametrize('wild, rung, struck', [
    # Beyond the hole 5 m ahead of (0, 0): 7 and 5 m from it
    ((0., 12.), 0, 1), ((0., 10.), 0, 0),
    # Behind her: 6.9 m from where the shortest swing begins, 5.5 m from where the longest does
    ((0., -3.), 0, 1), ((0., -3.), 4, 0)])
def test_no_swing_near_the_place_of_a_wild_kibo(wild, rung, struck):
    pilot, stick, look, _ = _pilot([(HOLES[0], 640)], (0., 2.5))
    pilot.wild, pilot.left, pilot.rung = [wild], set(holes_left(pilot.holes, [wild])), rung
    for _ in range(3):
        look()
        pilot.act()
        stick.now += .35
    assert min(pilot.strikes, 1) == struck


@pytest.mark.parametrize('plid, left, count', [
    (20268, 1, 5), (20016, 1, 6), (12055, 0, 6), (20015, 4, 5), (12056, 0, None), (20267, 0, None), (20505, 0, None)])
def test_the_holes_beside_wild_kibo_by_the_game_data(monkeypatch, plid, left, count):
    spec, holes, _ = mole_sim.course(plid)
    assert len(holes_left(holes, _wild_places(spec, spec.pos))) == left and count in (None, len(holes))
    assert wild_beside(plid) == (plid == 20015 or plid in mole.NOT_WATCHED)
    monkeypatch.setattr(mole, 'NOT_WATCHED', ())
    wild_beside.cache_clear()
    assert wild_beside(plid) == (plid == 20015)
    wild_beside.cache_clear()


def test_a_round_with_a_hole_left_out():
    # The panel counts from one star on, 6 at 20268. 40 rounds: 37 with one star, 22 with three
    spec, holes, sign = mole_sim.course(20268)
    post = plan_post(load_walk(spec.plane), sign, holes)
    scores = [mole_sim.play(20268, post, seed).moles.score for seed in range(6)]
    assert sum(score >= int(spec.parsed_params()['tier1']) for score in scores) >= 5, scores
