"""
T02 pilot: every course flown in a simulator with the flight that was measured in the game (race_sim).

The pilot sees what the device shows: a noisy place and cone, the seed counter, the speed, and the blue marker with its
range cut to whole metres, on the edge of the view when the seed is out of it.
"""
import itertools
import math
from types import SimpleNamespace
from unittest.mock import MagicMock

import cv2
import numpy as np
import pytest
from alasio.base.timer import Timer

from tasks.explore.minigames import race, race_look, race_motion, race_pilot
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.race_motion import Motion, best_inputs, wrap
from tasks.explore.minigames.race_look import Marker
from tasks.explore.minigames.race_pilot import Altitude, Pilot
from tasks.explore.minigames.race_place import place_by_marker
from tests.explore.race_sim import Mount

ALL_COURSES = [10053, 12081, 10048, 10077, 10039, 10041, 10107, 10117, 12061, 20017, 20018, 20039, 20040,
               20041, 20117, 20042, 20116, 20118, 20134]


@pytest.fixture
def fly(clock, monkeypatch):
    def run(pl, **kwargs):
        mount = Mount(clock, pl, trunk=pl == 10041, **{'seed': pl, **kwargs})
        won, seconds = mount.fly(monkeypatch)
        assert won == (mount.count == len(mount.course.seeds) and seconds < mount.course.limit)
        return mount, won, seconds
    return run


@pytest.mark.parametrize('pl', ALL_COURSES)
def test_every_course_is_flown_for_three_stars(fly, pl):
    # In this simulator the pilot of 12-24 morning won 63 of 76 rounds, 34 of them for three stars, and took the times
    # it took in the game (10041 56 s, 10053 46 s)
    mount, won, seconds = fly(pl)
    # 20018: 38 s without a mistake, 40 for three stars
    assert won and seconds <= mount.course.gold + 4. * (pl == 20018)


@pytest.mark.parametrize('pl', ALL_COURSES)
def test_a_seed_left_behind_is_flown_to_again(fly, pl):
    # 10041 12-24 15:45:46: 14/16 with seed 14 still there, the pilot stood at seed 15, taken long ago, to the end.
    # 20118 12-15 12:16 and 12-22 18:19 the same with seeds 1 and 2
    assert fly(pl, skip=(pl % 3 + 1, pl % 5 + 4))[1]


VARIANTS = {
    'slow_looks': dict(look=.5, think=.35, slow=.15), 'quick_looks': dict(look=.2, think=.1),
    'late': dict(delay=.4), 'early': dict(delay=.2), 'agile': dict(ease=1.3), 'lazy': dict(ease=.75),
    'slow_mount': dict(pace=.75), 'narrow': dict(pickup=2.5), 'noisy': dict(noise=.7, misread=.08),
    'blind': dict(blind=.15), 'no_rings': dict(rings=0.), 'camera_low': dict(pitch=5.), 'camera_high': dict(pitch=11.),
    'starts_higher': dict(lift=9., floor=30.), 'starts_lower': dict(lift=-9., floor=30.),
    'cone_off': dict(cone=25.), 'cone_flips': dict(flip=(10, 11, 40)), 'held_stick': dict(held=True),
    'covered': dict(hide=2.), 'high_seeds': dict(upright=2.5), 'flat_seeds': dict(upright=1.2),
}


@pytest.mark.parametrize('variant', VARIANTS)
@pytest.mark.parametrize('pl', [10041, 10117, 20118, 20134])
def test_another_host_mount_or_camera_is_flown_as_well(fly, pl, variant):
    assert fly(pl, **VARIANTS[variant])[1]


@pytest.mark.parametrize('pl', [10041, 10117, 12061, 20017, 20042, 20134])
def test_over_a_roof_that_looks_the_same_all_round_the_model_tells_where_she_is(fly, pl):
    # 12061 12-25: 45 s at a standstill 12 m over orb 6 at 06:58, 10 s at 06:37. Up to then 18 of 152 rounds were won
    # here with 25 m of such a roof
    seeds = race.Course.from_spec(minigame_spec(pl)).seeds
    assert fly(pl, plain=(*seeds[len(seeds) // 2][:2], 20.), look=.37, think=.34)[1]


@pytest.mark.parametrize('pl, seed, metres, more', [
    (12061, 7, 25., {}), (12061, 5, 40., dict(wings=.6)), (10041, 7, 40., {}), (20118, 7, 40., dict(skip=(6, 8))),
    (20017, 8, 40., dict(drag=.25)), (20134, 16, 60., {}), (20042, 7, 40., dict(faint=True))])
def test_where_the_minimap_finds_nothing_she_flies_by_the_marker(fly, pl, seed, metres, more):
    # 12061, 12-25 11:02:27: 6/8 with 47 s left, and 42 of them at a standstill in the air. The pilot of that round
    # wins none of these but the last one
    x, z, _ = race.Course.from_spec(minigame_spec(pl)).seeds[seed - 1]
    assert fly(pl, gone=(x, z, metres), look=.37, think=.29, **more)[1]


@pytest.mark.parametrize('marker, there, off, place, height, spread', [
    # 12-25 11:02:27.4: she was at (-532.7, 486.7), 4 m over the seed
    (Marker(459, 456, 12), (-523.1, 480.4), 8., (-532.7, 486.7), 225., 3.),
    # Up to the end of the round she was at (-544.8, 493.0). The marker on the edge only says that it is on her left
    (Marker(228, 397, 25), (-537.5, 497.3), 14., (-544.8, 493.0), 222., 15.)])
def test_the_marker_alone_shows_where_she_is(marker, there, off, place, height, spread):
    seed = race.Course.from_spec(minigame_spec(12061)).seeds[6]
    look = place_by_marker(marker, seed, 172., there, off, Altitude(height).likely)
    assert math.dist(look.place, place) < spread and look.off < spread and abs(look.height - height) < 3.
    assert look.cost < 6. and math.dist((*look.place, look.height - race_look.FEET), seed) == pytest.approx(
        marker.metres + .5)


def test_the_marker_of_a_seed_far_from_the_model_is_not_believed(clock):
    # A misread range, and the marker of the next seed: the place would be 30 m on
    pilot = pilot_of(12061, 6)
    pilot.motion.time, pilot.motion.place, pilot.motion.view, pilot.off = 5., (-532.7, 486.7), 169., 3.
    pilot.altitude = Altitude(225.)
    assert pilot._by_marker([Marker(459, 456, 42)], 5.) == (None, None)
    assert pilot._by_marker([Marker(459, 456, None)], 5.) == (None, None)
    place, marker = pilot._by_marker([Marker(459, 456, 12)], 5.)
    assert math.dist(place, (-532.7, 486.7)) < 2. and marker.metres == 12 and pilot.known == 5.


def test_a_place_far_off_the_model_needs_the_marker_or_a_second_look(clock, monkeypatch):
    # 12-25 11:02:29.6: 16 m off the model, and hers
    pilot = pilot_of(12061, 6)
    pilot.ui.device = SimpleNamespace(image=None)
    pilot.motion.time, pilot.motion.view = 5., 171.5
    markers = [Marker(228, 397, 25)]
    monkeypatch.setattr(race_pilot, 'read_markers', lambda image: markers)
    assert pilot._agrees((-544.9, 493.0), 5.)
    assert not pilot._agrees((-505., 470.), 5.3)
    markers.clear()
    assert not pilot._agrees((-544.9, 493.0), 9.) and not pilot._agrees((-520., 510.), 9.4)
    assert pilot._agrees((-521., 512.), 9.8)


def test_the_seed_that_counts_is_the_one_she_is_at(clock):
    pilot = pilot_of(12061, 2)
    pilot.motion.time, pilot.motion.place, pilot.off = 5., (-460., 441.), 5.
    assert pilot._count(3, 5.) and pilot.taken == [0, 1, 3] and pilot.index == 2
    # Between the two it is the next one, the marker tells if not
    pilot = pilot_of(12061, 2)
    pilot.motion.time, pilot.motion.place, pilot.off = 5., (-452., 436.), 5.
    assert pilot._count(3, 5.) and pilot.taken == [0, 1, 2]


def test_a_count_given_to_the_wrong_seed_gives_its_height_back(clock):
    # Taken for seed 4 of 12061, the marker then shows that one still there: it was seed 3 after all, 21 m lower
    pilot = pilot_of(12061, 2)
    pilot.altitude = Altitude(151.)
    pilot.motion.time, pilot.motion.place, pilot.off = 5., (-460., 441.), 5.
    assert pilot._count(3, 5.) and pilot.taken == [0, 1, 3]
    pilot._shows(3)
    assert pilot.taken == [0, 1, 2] and abs(pilot.altitude.height - pilot.seeds[2][2]) < 3.


def test_a_seed_taken_after_the_wrong_one_keeps_her_height(clock):
    # Seed 4 was booked for seed 3 as above, then seed 6 at its own height: that one was taken last, and she is there
    pilot = pilot_of(12061, 5)
    pilot.altitude = Altitude(151.)
    pilot.taken = [0, 1, 3, 5]
    pilot.altitude.correct(pilot.seeds[5][2])
    pilot._shows(3)
    assert pilot.taken == [0, 1, 2, 5] and abs(pilot.altitude.height - pilot.seeds[5][2]) < .1


def test_lost_for_long_she_is_not_at_the_finish(clock):
    pilot = pilot_of(12061, 7)
    pilot.last, pilot.known, pilot.off, pilot.motion.place = 60., 20., 80., (-460., 441.)
    assert not pilot._near_last()
    pilot.previous = 60., pilot.seeds[7][:2]
    assert pilot._near_last()


def test_with_neither_the_minimap_nor_the_marker_she_goes_back_then_up(clock):
    # Held still she has what she sees now to the end of the round: her wings over the marker
    mount = Mount(clock, 12061)
    pilot = Pilot(mount.ui, mount.course, Timer(80.).start(), mount, index=4)
    pilot.motion.fix((-480.7, 450.9), 0., 325.)
    pilot.camera.camera, pilot.known = 328., 0.
    pilot.trail = [(-460. - 3. * i, 440. + 1.5 * i) for i in range(7)]
    done = []
    for now in (1.5, 3.1, 3.5, 4.3, 5.7, 6.4, 7., 8.2):
        clock.now = now
        pilot._back_off(now)
        # Back is towards 119 degrees
        back = mount.command is not None and abs(wrap(pilot.pushed - 119.)) < 25.
        done.append(('back' if back else mount.command, mount.lift, len(mount.turns)))
    assert done == [(None, 0, 0), ('back', 0, 0), ('back', 0, 0), (None, 0, 0), (None, 1, 1), (None, 1, 1),
                    (None, 0, 1), ('back', 0, 1)]
    # The model goes along: 1 s back and 1 s up
    assert 5. < math.dist(pilot.motion.place, (-480.7, 450.9)) < 12. and pilot.off < 12.
    assert pilot.camera.camera == (328. + 90.) % 360.


def test_a_long_time_without_a_look_leaves_the_ladder_as_long_as_it_is():
    altitude = Altitude(150.)
    altitude.move(30., 60.)
    assert len(altitude.chance) == len(altitude.heights) and abs(altitude.height - 180.) < 5.


@pytest.mark.parametrize('pl', [10041, 10117, 12061, 20017, 20042, 20134])
def test_a_place_no_mount_can_have_reached_is_not_hers(fly, pl):
    # 12061 12-25 06:38:32: 52 m on within .8 s, for 3.5 s
    assert fly(pl, stray=.03, look=.37, think=.34)[1]


@pytest.mark.parametrize('blink', [False, True])
def test_a_look_without_the_hud_does_not_stop_the_clock(clock, monkeypatch, blink):
    # The HUD is hard to read over bright water, the round ends later by its counter
    mount, looks = Mount(clock, 20042, seed=20042, misread=0.), itertools.count(1)
    monkeypatch.setattr(race_pilot, '_active', lambda ui: not (blink and next(looks) == 30))
    monkeypatch.setattr(race_pilot, '_clock_running', lambda ui: False)
    won, seconds = mount.fly(monkeypatch)
    assert won and seconds > 20. and mount.ui._mg_race_over is None


# Recorded 12-24 17:20: (seconds, x, z) of the pictures, the inputs (seconds, angle off the view), the view, the speed
TRACKS = {
    'aside': (((.4, 0., 0.), (.7, -.7, .1), (1., -2.9, .7), (1.3, -5.5, 1.4), (1.6, -7.7, 2.1), (1.9, -10.4, 2.8),
               (2.2, -12.7, 3.5), (2.5, -15.4, 4.2), (2.77, -16.8, 5.6), (3.08, -17.5, 8.2), (3.37, -17.5, 10.6),
               (3.67, -16.9, 13.2), (3.98, -16.7, 15.9), (4.28, -16., 18.1), (4.59, -15.3, 20.8), (4.88, -14.6, 23.),
               (5.18, -14., 25.7), (5.49, -13.3, 27.1), (5.8, -13.3, 27.1), (6.4, -13.3, 27.1)),
              ((.21, 0.), (2.31, 90.), (5.01, None)), 289.3, 8.45),
    'back': (((.44, 0., 0.), (.72, 0., .6), (1.06, .6, 2.8), (1.35, 1.1, 5.6), (1.65, 1.4, 8.4), (1.96, 2., 11.1),
              (2.25, 2.7, 13.9), (2.55, 2.8, 16.7), (2.85, 2.1, 18.7), (3.12, .7, 18.8), (3.42, -1.4, 16.8),
              (3.76, -2.8, 14.1), (4.06, -3.5, 11.8), (4.33, -4.2, 9.1), (4.68, -4.8, 6.2), (4.96, -5.1, 3.5),
              (5.26, -5.6, 1.4), (5.56, -5.6, 1.4), (6.47, -5.6, 1.4)),
             ((.24, 0.), (2.36, 180.), (4.81, None)), 13.5, 9.26),
}


@pytest.mark.parametrize('name', TRACKS)
def test_the_model_flies_the_recorded_track(name):
    places, inputs, view, speed = TRACKS[name]
    motion = Motion()
    motion.pace, motion.time, motion.place = speed, 0., (0., 0.)
    motion.view = motion.yaw = view - 3.
    for time, angle in inputs:
        motion.send(time, stick=angle)
    for time, x, z in places:
        there = motion.ahead(0., time)
        assert math.dist(there[:2], (x, z)) < 2.2, time
    # She stands within .3 s of the delay, and never came near a turning circle
    assert there[5] == 0.


def test_a_turn_of_the_view_turns_her_too():
    motion = Motion()
    motion.time, motion.place, motion.speed = 0., (0., 0.), 8.
    motion.send(-1., stick=0.)
    motion.turn_view(0., 87.)
    assert motion.view_at(.4) == pytest.approx(70., abs=1.) and motion.view_at(.7) == pytest.approx(85., abs=1.)
    assert motion.ahead(0., 2.)[3] == pytest.approx(85., abs=3.)


def test_the_climb_after_the_button_is_reckoned_with():
    # 10041, 20116 and 10053: 6 to 14 m further up after it was let go
    motion = Motion()
    motion.time, motion.place, motion.speed, motion.pitch = 0., (0., 0.), 13.3, 68.
    motion.pace, motion.ringed = 8.85, 0.
    motion.send(-1., stick=0., button=1)
    motion.send(0., button=0)
    assert 7. < motion.rest(0., 0.) < 10.
    motion = Motion()
    motion.time, motion.place = 0., (0., 0.)
    for target in (1.5, -2., 3.):
        button, seconds = motion.press(0., 0., target)
        assert motion.rest(0., 0., button, seconds) == pytest.approx(target, abs=.4)


def test_a_fix_corrects_place_speed_and_direction():
    motion = Motion()
    motion.fix((0., 0.), 0., 0.)
    motion.send(0., stick=0.)
    for tick in range(1, 5):
        motion.fix((0., 0.), .3 * tick, 0.)
    # Against something: no speed, whatever the stick says
    assert motion.speed < 7. and math.hypot(*motion.place) < .7
    assert motion.fix(None, 1.5, 0.) == 0. and motion.place[1] > .5
    # Out of place for seconds
    motion.fix((50., 50.), 5., 0.)
    assert motion.place == (50., 50.)


def test_the_speed_of_the_mount_is_read_twice():
    motion = Motion()
    motion.time = 0.
    motion.clock(9.26, 1.)
    assert motion.pace == race_motion.CRUISE
    motion.clock(9.26, 1.5)
    assert motion.pace == motion.cruise == 9.26
    # On the way down from it, standing, and a misread
    for speed in (6.1, 3.2, 0., 0., 92.6):
        motion.clock(speed, 2.)
    assert motion.pace == 9.26
    motion.time = motion.ringed = 3.
    assert motion.cruise == pytest.approx(13.89)
    for now in (4.2, 4.7):
        motion.clock(13.28, now)
    assert motion.pace == pytest.approx(8.853, abs=.01)


def test_a_ring_the_model_missed_shows_in_the_speed():
    motion = Motion()
    motion.time = 20.
    for now in (20., 20.5):
        motion.clock(13.28, now)
    assert motion.pace == pytest.approx(8.853, abs=.01) and motion.cruise == pytest.approx(13.28)
    # A number that is no speed of hers, read twice, changes nothing (3.26 for 9.26 made the right one after it a ring)
    for speed in (3.26, 80.5):
        for now in (30., 30.5):
            motion.clock(speed, now)
    motion.time = 31.5
    for now in (31., 31.5):
        motion.clock(9.26, now)
    assert motion.pace == motion.cruise == 9.26
    # And one she was not through after all
    motion.ringed = motion.time = 40.
    for now in (41.2, 41.7):
        motion.clock(9.26, now)
    assert motion.pace == motion.cruise == 9.26


def test_a_wait_is_not_put_off_again_and_again():
    # 10041 in the simulator: she stood 4 s, every look found the start .3 s later as good
    push, _, _ = best_inputs((-50.1, -414.3, 109.3, 346.9, -62.9, 0.), 12.1,
                             [(-55.2, -393.3, 102.9, 1.7), (-60.7, -380.1, 101.7, 2.4), (-57., -368.7, 101.8, 2.4)],
                             [((-66., -366.9), (-44., -366.9), 110.)])
    assert push is not None and abs(wrap(push - 346.)) < 60.


def leg(monkeypatch, fly, number, **kwargs):
    """The seconds from the count before a seed to its own"""
    counts, booked = {}, Pilot._count

    def count(self, score, now, here=None):
        taken = booked(self, score, now, here)
        if taken:
            counts[self.count] = now
        return taken

    with monkeypatch.context() as patch:
        patch.setattr(Pilot, '_count', count)
        won = fly(10041, **kwargs)[1]
    return won, counts[number] - counts[number - 1]


@pytest.mark.parametrize('pl, seed', [(12061, 6), (20118, 5), (10077, 8), (20042, 10)])
def test_a_place_found_but_never_confirmed_does_not_stop_her(fly, pl, seed):
    # 12061, 12-25 05:39:41: 35 s without a move under seed 6, to the end of the round
    x, z, _ = race.Course.from_spec(minigame_spec(pl)).seeds[seed - 1]
    assert fly(pl, plain=(x, z, 9.))[1]


def test_a_place_found_far_from_the_last_one_is_not_hers(clock):
    pilot = pilot_of(12061, 5)
    pilot.ui.minimap = SimpleNamespace(pending=None)
    pilot.motion.place = -513.1, 468.4
    assert pilot._found_again(1.) is None
    for now, found, here in ((1.1, (-511.6, 468.5), None), (2.2, (-511.6, 468.4), (-511.6, 468.4)),
                             (3.3, (-300., 200.), None), (4.4, (-300., 201.), None), (5.5, (-511., 468.), None),
                             (9.9, (-511., 468.), None), (10.5, (-511., 468.), (-511., 468.))):
        pilot.ui.minimap.pending = tuple(list(found))
        assert pilot._found_again(now) == here
        # The same find again: the minimap was hidden, nothing was searched
        assert pilot._found_again(now + .5) is None


def test_the_trunk_of_10041_is_flown_over(fly, monkeypatch):
    # Rounds before 12-24: 16 to 49 s from seed 6 to seed 7, 6.4 s with the first planned way over it
    rounds = [leg(monkeypatch, fly, 7, seed=seed) for seed in range(6)]
    assert all(won for won, _ in rounds)
    assert sorted(seconds for _, seconds in rounds)[4] < 9.


def test_a_canopy_over_the_place_to_climb_is_got_round(fly):
    for seed in range(1, 4):
        assert fly(10041, seed=seed, roof=(-55.5, -370.3, 6., 105.))[1]


def test_only_the_leg_over_the_trunk_has_something_across():
    course = race.Course.from_spec(minigame_spec(10041))
    trunk, = course.obstacles
    legs = [i for i, (a, b) in enumerate(zip(course.seeds, course.seeds[1:]), 2) if trunk.between(a, b)]
    assert legs == [7]
    seed, after = course.seeds[5], course.seeds[6]
    assert trunk.place(seed) == (-55.5, -370.3) and math.dist(trunk.place(seed), seed[:2]) < 3.
    assert trunk.side(trunk.place(after)) == trunk.side(after)
    # Round its end nothing is across
    assert not trunk.between((-70., -372.), (-70., -360.))


@pytest.mark.parametrize('pl,seed,above,wide', [
    # A canopy, and something tall the walk grid does not know (10117 12-20 12:24-27: stuck 150 s)
    (20039, 2, 4., 3.), (12081, 3, 3., 3.), (10117, 3, 10., 4.), (10107, 5, 10., 4.), (20116, 4, 10., 4.),
])
def test_something_on_the_way_is_got_over(fly, pl, seed, above, wide):
    course = race.Course.from_spec(minigame_spec(pl))
    a, b = course.seeds[seed - 1], course.seeds[seed]
    assert fly(pl, wall=((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, wide, max(a[2], b[2]) + above))[1]


def pilot_of(pl, index=0, **kwargs):
    course = race.Course.from_spec(minigame_spec(pl))
    return Pilot(SimpleNamespace(is_flying=lambda: True), course, Timer(course.limit).start(), None, index=index,
                 **kwargs)


# Recorded in 10041 12-24 15:45:47-46:22: (seconds, place, marker), the view at 258 degrees
BESIDE_15 = [(46.5, (-141.7, -267.6), (229, 401, 10)), (46.8, (-142.5, -267.7), (235, 419, 11)),
             (47.1, (-142.6, -267.7), (235, 418, 11))]


def test_the_marker_of_a_seed_passed_by_sends_the_pilot_back(clock):
    pilot = pilot_of(10041, 14)
    pilot.altitude.anchor(102.2)
    for t, here, marker in BESIDE_15:
        assert pilot.index == 14
        pilot.previous = t, here
        assert pilot._other_seed([Marker(*marker)], here, 258., t)
    assert pilot.index == 13 and pilot.count == 14 and pilot.left == [13, 15]


@pytest.mark.parametrize('index,here,camera,marker', [
    # Other places of that round and of 10041 14:21, 12061 and 10107 on 12-19, with the seed flown to shown
    (7, (-55.4, -357.4), 346., (574, 231, 21)), (12, (-111.8, -287.3), 309., (851, 243, 12)),
    (6, (-51.3, -371.4), 208., (1039, 433, 16)), (6, (-58.2, -355.5), 97., (641, 600, 20)),
    (6, (-53.9, -372.7), 10., (555, 595, 23)), (6, (-52.0, -374.9), 86., (237, 423, 19)),
])
def test_the_marker_of_the_seed_flown_to_is_its_own(clock, index, here, camera, marker):
    pilot = pilot_of(10041, index)
    for t in (.3, .6, .9, 1.2, 1.5):
        assert not pilot._other_seed([Marker(*marker)], here, camera, t)
    assert pilot.index == index


def test_the_route_goes_through_the_rings(clock):
    pilot = pilot_of(10041, 2)
    # Seed 3 has a ring round it, seed 5 none
    near = {i + 1: near for i, near in zip(pilot.left, [p[3] for p in pilot._route((-45.6, -445.), (0., 0., 0.))])}
    assert near == {3: pilot.THROUGH, 4: pilot.THROUGH, 5: pilot.REACH}
    # 12081: three of them on the 79 m to seed 7, those behind her are done with
    pilot = pilot_of(12081, 6)
    a, b = (seed[:2] for seed in pilot.seeds[5:7])
    assert [p[3] for p in pilot._route(a, (0., 0., 0.))] == [pilot.THROUGH] * 3
    late = [x + .9 * (y - x) for x, y in zip(a, b)]
    assert pilot._route(late, (0., 0., 0.))[0][:3] == pilot.seeds[6]


def test_a_seed_just_flown_through_is_not_turned_back_to(clock):
    pilot = pilot_of(10041, 1)
    seed, after = pilot.seeds[1:3]
    before = seed[0], seed[1] - 2.
    assert pilot._route(before, (seed[0], seed[1] + 3., seed[2]))[0][:3] == after
    pilot.altitude.height = seed[2]
    pilot._pass((*before, seed[2]), (seed[0], seed[1] + 1.), 1.)
    assert pilot._route((seed[0], seed[1] + 3.), (seed[0], seed[1] + 6., seed[2]))[0][:3] == after
    # No count for a while: she did not get it
    pilot._pass((seed[0], seed[1] + 3., seed[2]), (seed[0], seed[1] + 9.), 1.9)
    assert pilot._route((seed[0], seed[1] + 9.), (seed[0], seed[1] + 9., seed[2]))[0][:3] == seed


def test_the_height_of_a_wrong_pickup_is_taken_back():
    altitude = Altitude(100.)
    altitude.move(8., 1.)
    # Taken for the seed at 130 m, it was one at 109
    altitude.anchor(130.)
    assert 127. < altitude.height < 129.
    altitude.move(-3., 1.)
    altitude.correct(109.)
    assert altitude.height == pytest.approx(105., abs=1.)


def look(altitude, marker, planar, seed, now):
    """A look at a seed so many metres in front of the rider"""
    altitude.measure(Marker(*marker), (seed[0], seed[1] - planar), seed, 0., now)


def test_marker_on_the_bottom_edge_puts_the_seed_under_the_rider():
    # PL10107, 01:38:44: 9 m on the bottom edge 1.6 m from the seed, estimated level with it
    altitude = Altitude(157.3)
    for now in (0., .3, .6, .9):
        look(altitude, (631, 600, 9), 1.6, (-114.9, 649.4, 157.3), now)
    # Her feet are 9 m over it, the height she passes seeds at 2.75 m more
    assert altitude.height == pytest.approx(157.3 + 12., abs=1.)


@pytest.mark.parametrize('planar,rise,row', [
    # Readings just after a pickup, the rider at the last seed's height (2026-12-15)
    (27.7, -16.5, 553), (34.2, -16.5, 513), (16., -5.9, 452), (12.7, -6., 471), (20.3, 3.4, 191),
    (11.8, -.3, 277), (24.9, 0., 299),
])
def test_the_row_of_the_marker_shows_the_height_of_the_seed(planar, rise, row):
    _, v = race_look.marker_place((0., 0.), (0., planar), rise, 0.)
    assert race_look.MARKER_EDGE[1] + v * race_look.MARKER_EDGE[3] == pytest.approx(row, abs=26.)


def test_range_corrects_an_underestimated_climb():
    altitude = Altitude(141.3)
    altitude.move(4., 1.)
    # Truly 8 m up, 8 m under a seed 16 m above the start at 10 m planar
    for now in (1., 1.3):
        look(altitude, (640, 160, 14), 10., (0., 10., 157.3), now)
    assert 147. < altitude.height < 151.


def test_pressed_against_a_wall_she_does_not_rise():
    # 12061, 12-25 05:39:34-40: ranges of 46 to 38 m, the model climbed on and had her 4 m under a seed 37 m up
    seed = -507.7, 468.4, 200.7
    altitude, height = Altitude(168.), 163.5
    for k, (x, z, metres) in enumerate((
            (-484.3, 456.4, 46), (-486.9, 457.3, 45), (-489.9, 458.6, 44), (-492.5, 459.4, 43), (-496., 461.9, 41),
            (-501.3, 463.7, 39), (-507.2, 465.9, 38))):
        altitude.move(3.4, .35)
        altitude.measure(Marker(640, 132, metres), (x, z), seed, 292., .35 * k)
    assert abs(altitude.height - height) < 4.


def test_held_under_a_canopy_for_long_her_height_can_still_be_found():
    # Simulated, 10041: pressed up again and again, the marker held her where she was, but the ladder went up with the
    # model. After 60 m her height was not on it any more
    seed, here, camera = (0., 0., 101.6), (0., -13.6), 0.
    altitude = Altitude(105.)
    u, v = race_look.marker_place(here, seed, seed[2] - 105., camera)
    cx, cy, a, b = race_look.MARKER_EDGE
    for n in range(100):
        altitude.move(.9, .3)
        altitude.measure(Marker(int(cx + a * u), int(cy + b * v), 13), here, seed, camera, .3 * n)
    assert altitude.height == pytest.approx(105., abs=1.5)


def test_one_wrong_look_does_not_move_the_rider():
    # PL20134 23:24:44-25:26: readings put the rider 197 <-> 245 m around orb 3 at 224.6 m, frame to frame
    seed = (0., 0., 224.6)
    altitude = Altitude(245.)
    under, top = (640, 600, 18), (640, 132, 25)
    look(altitude, under, 4., seed, 0.)
    for n in range(1, 9):
        look(altitude, top if n % 3 == 0 else under, 4., seed, .12 * n)
        assert altitude.height == pytest.approx(245., abs=1.5)
    # A second of it is no misread
    for n in range(9, 20):
        look(altitude, top, 4., seed, .12 * n)
    assert altitude.height == pytest.approx(224.6 - 22., abs=1.5)


def test_a_seed_out_of_the_view_corrects_the_height_although_it_still_moves():
    # 20118, 12-22 18:20:37-39: the seed 20 m, then 30 m under the rider, believed 8 m under it. Both were refused
    seed, here, camera = (0., 0., 240.7), (0., -6.4), 120.
    altitude, height = Altitude(232.7), 260.
    for n in range(7):
        # Behind the camera on the left, drawn on the lower edge
        u, v = race_look.marker_place(here, seed, seed[2] - height, camera)
        cx, cy, a, b = race_look.MARKER_EDGE
        marker = Marker(int(cx + a * u), int(cy + b * v), int(math.hypot(6.4, height - 2.75 - seed[2])))
        assert marker.bottom and marker.x < 600
        altitude.measure(marker, here, seed, camera, .2 * n)
        altitude.move(1.8, .2)
        height += 1.8
    assert altitude.height == pytest.approx(height, abs=1.)


def test_a_seed_passed_without_a_count_was_higher_or_lower():
    altitude = Altitude(150.)
    altitude.missed(altitude.moved, 150.)
    assert abs(altitude.height - 150.) > 1.4
    # Against something 160 m high she is under its edge
    altitude = Altitude(161.)
    altitude.under(157.)
    assert 154. < altitude.height < 157.


@pytest.mark.parametrize('failure', ['combat', 'popup', 'no_hud'])
def test_pilot_interrupt_releases_every_input_and_claims_nothing(clock, monkeypatch, failure):
    mount = Mount(clock, 10107)
    if failure == 'combat':
        mount.ui.is_field_combat = lambda: mount.frame > 3
    if failure == 'popup':
        mount.ui.appear = lambda button, **kw: button is race.POPUP_CONFIRM and mount.frame > 3
    if failure == 'no_hud':
        mount.ui._mg_is_challenge_hud = lambda: mount.frame < 3
    won, seconds = mount.fly(monkeypatch)
    assert not won and mount.count == 0 and seconds < 10.
    assert mount.command is None and mount.lift == 0


@pytest.mark.parametrize('failure', ['lost', 'global', 'landed'])
def test_pilot_stays_in_the_round_until_the_clock_ends(clock, monkeypatch, failure):
    # A round that runs its clock out can count on the exploration panel: never leave it early
    mount = Mount(clock, 20118)
    ui = mount.ui
    ui.fly_takeoff = MagicMock(return_value=False)
    place = SimpleNamespace(position=None if failure == 'lost' else (1, 2), camera=3, local=False, similarity=.9,
                            inlier=.8, near=False)
    if failure == 'landed':
        ui.is_flying = lambda: mount.frame < 3
        # On the ground the stick moves nothing
        monkeypatch.setattr(Mount, 'steer', lambda self, angle, **kwargs: setattr(self, 'point', angle))
    else:
        ui.minimap.update = lambda *a, **k: place
    won, seconds = mount.fly(monkeypatch)
    assert not won and seconds >= mount.course.limit
    assert mount.command is None and mount.lift == 0
    assert ui.fly_takeoff.called == (failure == 'landed')


def test_pilot_flies_on_through_one_frame_off_the_world_hud(clock, monkeypatch):
    # PL10117 04:59:34: one frame off the world HUD 7 s in ended the pilot; the race ran on unflown
    mount = Mount(clock, 12061)
    mount.ui.is_in_main = lambda: mount.frame != 6
    assert mount.fly(monkeypatch)[0]


def test_pilot_climbs_over_an_obstacle_before_the_grid_way_round(clock):
    # PL10117 12-20 12:24-27: 150 s against a tree or rock the walk grid does not have. 20039 12-24 19:20:02: 4 s of
    # pressing again and a step aside. Straight up 15 m over the higher of rider and seed, then aside; the grid's way
    # round comes last.
    from tasks.map.route.walk import load_walk

    mount = Mount(clock, 10053)
    mount.ui.nav_walk = load_walk
    mount.ui.minimap.plane = 100000
    pilot = Pilot(mount.ui, mount.course, Timer(50.).start(), mount, index=2)
    seed = mount.course.seeds[2]
    here = (219.15, -441.86)
    pilot._escape(here, seed, 0., 10.)
    assert pilot.escape[1] == 1 and pilot.escape[4] == pytest.approx(max(pilot.altitude.height, seed[2]) + 15.)
    pilot._escape(here, seed, 0., 16.)
    assert pilot.escape[1:3] == (0, 70.) and not pilot.detour
    # The way round after the vertical and side steps
    for t in range(4):
        pilot._escape(here, seed, 0., 20. + 3 * t)
    assert pilot.detour and all(point[2] == seed[2] for point in pilot.detour)
    # Never moved from the start: the stick is pressed again first (20134)
    pilot = Pilot(mount.ui, mount.course, Timer(50.).start(), mount)
    pilot._escape(here, seed, 0., 10.)
    assert pilot.escape is None and not pilot.detour


def test_pilot_counter_rejects_a_far_jump_and_takes_a_steady_lower_count(clock):
    # PL20040 10:10:24: 1/15 read as 10/15 twice, 168 m from seed 10
    pilot = pilot_of(20040)
    seeds = pilot.seeds
    pilot.previous = (0., seeds[0][:2])
    assert pilot._count(1, 0.) and pilot.index == 1
    assert not pilot._count(10, 1.) and not pilot._count(10, 2.)
    assert pilot.index == 1
    # By the seed it would have just taken, a jump read twice is booked
    pilot.previous = (0., seeds[3][:2])
    assert not pilot._count(4, 3.) and not pilot._count(4, 3.12) and pilot.index == 1
    assert pilot._count(4, 3.7) and pilot.index == 4
    # A booked misread is corrected by lower readings over a second, never down to zero
    assert not any(pilot._count(2, 5. + .12 * i) for i in range(5)) and pilot.index == 4
    assert not pilot._count(2, 6.3) and pilot.index == 2
    assert not any(pilot._count(0, 7. + i) for i in range(5)) and pilot.index == 2


def test_the_last_seed_is_read_twice(clock):
    # One misread of it ended the flight, the race ran on
    pilot = pilot_of(20040, 14)
    pilot.previous = (0., pilot.seeds[13][:2])
    assert not pilot._count(15, 1.) and not pilot._count(14, 1.1) and not pilot._count(15, 1.5)
    assert pilot._count(15, 1.6) and pilot.count == pilot.total


def test_a_camera_reading_far_off_needs_a_second():
    camera = race_pilot.CameraFilter()
    camera.update(10., 0.)
    assert [camera.update(90., 1. + .12 * i) for i in range(6)] == [10.] * 6
    assert camera.update(90., 2.3) == 90.


def hang_under(pl, seed, angle):
    """A round that goes on where she hangs under something, 7 m under a seed counted from 1 and 5.5 m aside"""
    x, z, height = race.Course.from_spec(minigame_spec(pl)).seeds[seed - 1]
    return dict(statue=seed, begun=seed - 1, floor=40.,
                place=(x + 5.5 * math.sin(angle), z + 5.5 * math.cos(angle), height - 7.2))


@pytest.mark.parametrize('angle', [0., 2., 4.])
@pytest.mark.parametrize('pl', [10041, 10117, 12061, 20017, 20042, 20134])
def test_held_up_under_something_she_gets_out_from_under_it(fly, pl, angle):
    # 12061, 12-25 07:25:08-26:10: 45 s under the ornament below orb 4, believed on her way up, to the end of the round.
    # The pilot of that round lost 80 of 152 here
    assert fly(pl, look=.4, think=.37, **hang_under(pl, 4, angle))[1]


@pytest.mark.parametrize('pl', [10041, 10117, 12061, 20017, 20042, 20134])
def test_a_flight_button_the_game_did_not_get_is_pressed_again(fly, pl):
    # 12061, 12-25 05:39:32 and 06:57:46: down for 2 to 4 s by what was sent, and dark on the picture
    mount, won, seconds = fly(pl, look=.4, think=.37, dead=.25, kept=.1)
    assert won and seconds <= mount.course.gold + 20.


def test_out_from_under_something_the_way_she_came_then_beside_it(clock):
    # 20017, 12-22 18:37:03: under the arch, the climb held, the seed 29 m off for a minute
    pilot = pilot_of(20017, height=150.)
    here, seed = (346.7, 684.5), pilot.seeds[0]
    pilot.trail = [(346.7, 684.5 + 2. * (11 - i)) for i in range(12)]
    pilot._get_out(here, seed)
    out = 346.7, pytest.approx(692.5)
    assert pilot.detour == [(*out, pytest.approx(150.), math.inf), (*out, seed[2] + 1., 1.5)] and pilot.leaving
    # There, but not up yet: still on her way out, the view stays as it is
    pilot._waypoint((346.7, 692.), seed)
    assert len(pilot.detour) == 1 and pilot._view_due((346.7, 692.), seed, 180., 5.) is None
    pilot.altitude = Altitude(seed[2])
    assert pilot._waypoint((346.7, 692.), seed) == seed[:2] and not pilot.leaving
    # Under it again: another way, until all of them were tried
    ways = []
    for _ in range(4):
        pilot._get_out(here, seed)
        ways.append(math.degrees(math.atan2(pilot.detour[0][0] - here[0], pilot.detour[0][1] - here[1])))
    assert all(abs(wrap(a)) > 40. for a in ways)


def picture(seed=0, **kwargs):
    """Something with edges all over, and the flight buttons on it"""
    noise = np.random.default_rng(seed).integers(30, 220, (36, 64, 3), np.uint8)
    image = cv2.resize(noise, (1280, 720), interpolation=cv2.INTER_NEAREST)
    return with_buttons(image, **kwargs)


def with_buttons(image, up=0., down=0.):
    """The two sectors, darker than what is behind them, blue on top if held"""
    image = image.astype(np.float32)
    for held, area in ((up, ((1019.8, 552.5), 117.6, 1018, 1100, 380, 470)),
                       (down, ((988.3, 532.1), 126.9, 1095, 1170, 463, 531))):
        (cx, cy), radius, x1, x2, y1, y2 = area
        ys, xs = np.mgrid[y1:y2, x1:x2]
        part = image[y1:y2, x1:x2]
        inside = np.hypot(xs - cx, ys - cy) >= radius
        part[inside] = part[inside] * race_look.BUTTON_DARK + np.array((0., 20., held))
    return np.clip(image, 0, 255).astype(np.uint8)


@pytest.mark.parametrize('level', [20, 90, 200])
def test_the_picture_shows_which_flight_button_is_held(level):
    ground = np.full((720, 1280, 3), level, np.uint8)
    assert race_look.read_button(with_buttons(ground)) == 0
    assert race_look.read_button(with_buttons(ground, up=45.)) == 1
    assert race_look.read_button(with_buttons(ground, down=45.)) == -1
    # On its way, or both of them: not clear
    assert race_look.read_button(with_buttons(ground, up=20.)) is None
    assert race_look.read_button(with_buttons(ground, up=45., down=45.)) is None
    assert race_look.read_button(None) is None


def test_the_model_takes_the_button_shown_not_the_one_sent():
    motion = Motion()
    motion.fix((0., 0.), 0., 0.)
    motion.send(0., stick=0., button=1)
    # It takes effect at .29 and is shown some tenths of a second later
    assert not motion.showed(.5, 0) and not motion.showed(1., 1)
    assert motion.showed(1., 0) and motion.fix((0., 5.), 1., 0.) == 0.
    # And one that stayed down
    motion.send(1., button=0)
    assert motion.acting(2.)[1] == 0
    motion.send(2., button=-1)
    motion.send(3., button=0)
    assert not motion.showed(3.5, -1)
    assert motion.showed(3.9, -1) and motion.acting(3.9) == (0., -1)
    # A time before all that is kept
    assert motion.acting(-9.) == motion.inputs[0][1:] and not motion.showed(-9., motion.inputs[0][2])


def test_a_picture_that_stands_still():
    scene, image = race_look.Scene(), picture()
    # The same scene in the next pictures, a little lighter each time
    again = [np.minimum(image, 249) + np.uint8(i) for i in range(1, 4)]
    assert not scene.still(image, 0.) and scene.still(again[0], .3)
    # Too soon after the last one to tell
    assert not scene.still(again[1], .35)
    assert not scene.still(np.roll(image, 9, axis=1), .8)
    assert scene.still(np.roll(again[1], 9, axis=1), 1.2)
    # The very same picture: nothing new came, she may well fly
    assert not scene.still(np.roll(again[1], 9, axis=1), 1.6)
    assert scene.still(np.roll(again[2], 9, axis=1), 1.9)
    # Nothing to see on a plain wall, or in the clouds
    plain = np.full_like(image, 90)
    assert not scene.still(plain, 2.) and not scene.still(plain, 2.4)
    assert not scene.still(None, 3.)


def test_a_picture_that_stands_still_ends_the_belief_in_a_climb():
    altitude = Altitude(100.)
    for _ in range(20):
        altitude.move(3.2, .4, still=True)
    assert abs(altitude.height - 100.) < 1.
    altitude.move(3.2, .4)
    assert altitude.height > 102.
