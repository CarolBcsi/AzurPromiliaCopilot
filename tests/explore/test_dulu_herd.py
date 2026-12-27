"""The herder of 嘟噜回巢: the ground round a pen, which marker is which Dulu, and rounds played to their end in a
model of the game (dulu_game)."""
import copy
import csv
import math
import random
from types import SimpleNamespace

import numpy as np
import pytest
from alasio.base.image.imfile import image_load

from dev_tools import dulu_values
from module.base import frames
from tasks.explore.minigames import dulu, dulu_herd, dulu_plan, dulu_record, escort
from tasks.explore.minigames.camera_track import CameraTrack
from tasks.explore.minigames.data import minigame_spec, minigame_specs
from tasks.explore.minigames.dulu_field import Ground
from tasks.explore.minigames.dulu_herd import (
    Dulu,
    Feet,
    HerdRound,
    Marker,
    clock_left,
    follow,
    landmark_camera,
    posts,
    prepare,
    towards,
    walk_to,
)
from tasks.explore.minigames.dulu_pens import PENS
from tasks.explore.minigames.dulu_plan import Drive, Driver
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.walk import load_walk
from tasks.map.world.world import FAILED
from tests.explore.dulu_game import Errors, Game, parts

ROUNDS = [s for s in minigame_specs() if s.type == 26]


@pytest.mark.parametrize('text, seconds', [
    ('02:16:63', 136), ('02:41', 161), ('00:04', 4), ('0O:12', 12), ('2:05', 125), ('大业', None), ('', None),
    ('4', None),
])
def test_clock(text, seconds):
    assert clock_left(text) == seconds


def test_markers_of_a_recorded_look_find_their_dulu():
    # 20113, 12-21 22:20, 50 s into the recording: two on screen, one held at the right rim
    herd = [Dulu((609.75, 191.13)), Dulu((613.49, 156.8)), Dulu((628., 181.))]
    markers = [Marker(835, 300, 28), Marker(729, 380, 5), Marker(1048, 401, 20, 'right')]
    shown = follow(herd, markers, (628., 181.), 191.)
    assert {id(d) for d in shown} == {id(herd[1]), id(herd[2])}
    assert math.dist(herd[1].position, (613.5, 156.8)) < 3.
    assert math.dist(herd[2].position, (626., 176.5)) < 2.
    # The game cuts 20.x off to 20
    assert math.dist(herd[0].position, (628., 181.)) == pytest.approx(20.5)


@pytest.mark.parametrize('x, y, metres, up, degrees', [
    # 20111, 12-24 15:36, of Dulu nobody had come near yet
    (273, 470, 33, .5, -150.6), (225, 380, 35, .4, -109.1), (224, 350, 30, -.1, -79.8), (235, 304, 40, -.2, -46.),
    (278, 255, 31, .5, -29.9), (1040, 296, 34, .4, 47.2), (1051, 326, 27, .6, 71.9), (1054, 378, 32, .2, 107.3),
    (1030, 438, 41, .5, 141.5),
])
def test_a_marker_on_the_rim_tells_the_direction(x, y, metres, up, degrees):
    marker = Marker(x, y, metres, 'left' if x < 640 else 'right')
    assert abs(marker.offset(up) - degrees) < 7.
    # And with the direction known, how far the camera looks down
    a = math.radians(degrees)
    if abs(math.cos(a)) > .5:
        assert marker.pitch(up, metres * math.cos(a), metres * math.sin(a)) == pytest.approx(dulu_herd.PITCH, abs=.07)


def test_a_marker_on_the_rim_does_not_change_its_dulu_with_another_one():
    # Both 20 m off, one behind her on the right, one ahead on the right. By the distance alone either could be either
    behind, ahead = towards((0., 0.), 140., 20.5), towards((0., 0.), 60., 20.5)
    herd = [Dulu(behind), Dulu(ahead)]

    def rim(degrees):
        a = math.radians(degrees)
        ring = math.atan2(math.sin(a), dulu_herd.PITCH * math.cos(a))
        return Marker(638 + 416 * math.sin(ring), 364 - 234 * math.cos(ring), 20, 'right')

    follow(herd, [rim(60.), rim(140.)], (0., 0.), 4.)
    assert math.dist(herd[0].position, behind) < 1. and math.dist(herd[1].position, ahead) < 1.
    assert not any(d.missed for d in herd)


def test_markers_are_given_out_for_the_least_metres_of_all():
    # The first one's nearest marker is the only one the second can have
    assert dulu_herd.give_out([[1., 2.], [1.5, 30.]], 2) == [1, 0]
    assert dulu_herd.give_out([[1.], [2.]], 1) == [0, None]
    # A marker far from all is still the one of the Dulu without any (it ran on unseen)
    assert dulu_herd.give_out([[40.]], 1) == [0]
    assert dulu_herd.give_out([[3.], [40.]], 0) == [None, None]


def view(here, places, camera=0.):
    markers = []
    for p in places:
        r = math.dist(here, p)
        rel = math.atan2(p[0] - here[0], p[1] - here[1]) + math.radians(4. - camera)
        markers.append(Marker(640 + 600 * r * math.sin(rel) / (r * math.cos(rel) + 5.25), 360, round(r)))
    return markers


def test_two_dulu_at_their_places_show_the_camera():
    herd = [Dulu(p, spawn=p) for p in ((0., 10.), (8., 25.))]
    markers = view((0., 0.), [d.spawn for d in herd])
    assert abs((landmark_camera(markers, (0., 0.), herd) + 180) % 360 - 180) < 4
    assert landmark_camera(markers[:1], (0., 0.), herd) is None
    # One that was driven is no landmark
    herd[0].spawn = None
    assert landmark_camera(markers, (0., 0.), herd) is None


def test_a_read_while_the_camera_turns_does_not_stay():
    # 20111, 12-22 18:24:57: 67.5 read once after the drag, 103 from then on, 68 was used for the next 50 s
    track = CameraTrack()
    track.turned(98.)
    for cone in (67.5, 103., 66.9, 102.6, 102.5, 103.5, 68.1, 103.1):
        track.cone(cone)
    assert abs(track.read() - 103.) < 1.


@pytest.mark.parametrize('look', [.3, .8])
def test_a_cone_read_backwards_for_six_seconds_loses(look):
    # 20115, 12-19: 211, then 25-28 for 6 s at rest. The history is in seconds, faster looks do not shorten it
    track = CameraTrack()
    for k in range(int(8 / look)):
        track.cone(211., k * look)
    for k in range(int(5.9 / look)):
        track.cone(26., 8. + k * look)
        if k * look < 2.:
            assert track.read() == pytest.approx(211.)
    # What was read longer ago than that is gone
    for k in range(int(8 / look)):
        track.cone(26., 14. + k * look)
    assert track.read() == pytest.approx(26.) and 14. - track.samples[0][2] < 10.


def test_the_way_two_runs_went_outweighs_a_steady_misread():
    track = CameraTrack()
    for _ in range(4):
        track.cone(200.)
    assert track.read() == pytest.approx(200.)
    track.witness(100.)
    track.witness(104.)
    assert track.read() == pytest.approx(102.)
    track.turned(30.)
    assert not track.settled and track.read() == 30.


# ---- the ground and the plan ----
def test_every_pen_is_open_on_one_side_and_reached_from_every_dulu():
    assert set(PENS) == {s.id for s in ROUNDS}
    for spec in ROUNDS:
        pen, animals = parts(spec)
        _, radius, rails = PENS[spec.id]
        ground = Ground(pen, rails, None)
        way = ground.at(ground.to_pen(radius), [a[:2] for a in animals])
        assert all(w < 60 for w in way), (spec.id, way)
        # A fence, not a hole in the ground: some way in is a detour
        straight = [math.dist(a[:2], pen[:2]) for a in animals]
        assert all(w > s - radius - 1. for w, s in zip(way, straight)), (spec.id, way, straight)


def test_what_stands_round_a_pen_is_no_ground_and_leaves_a_way_in():
    for spec in ROUNDS:
        pen, animals = parts(spec)
        _, radius, rails = PENS[spec.id]
        near = posts(spec, pen)
        ground = Ground(pen, [*rails, *near], None)
        assert not ground.is_free([(pen[0] + x, pen[1] + z) for x, z, *_ in near]).any(), spec.id
        assert max(ground.at(ground.to_pen(radius), [a[:2] for a in animals])) < 60., spec.id
    # 12-24 15:36: she ran against this ore twice and against Guagua in the opening
    pen, _ = parts(minigame_spec(20111))
    places = [(x, z) for x, z, *_ in posts(minigame_spec(20111), pen)]
    for at in ((-16.7, 18.), (.1, -5.3)):
        assert min(math.dist(at, p) for p in places) < .5


def test_the_same_ground_blocked_twice_keeps_its_first_walls():
    pen, _ = parts(minigame_spec(20113))
    ground = Ground(pen, PENS[20113][2], None)
    before = ground.free.copy()
    Ground(pen, PENS[20113][2], None)
    assert (ground.free == before).all()


def pen_parts(plid):
    spec = minigame_spec(plid)
    pen, animals = parts(spec)
    cone, radius, rails = PENS[plid]
    return spec, pen, animals, cone, radius, [*rails, *posts(spec, pen)], load_walk(spec.plane).mesh


@pytest.mark.parametrize('plid', [plid for plid in sorted(PENS) if plid != 20112])
def test_the_plan_of_a_pen_was_made_from_its_data(plid):
    # If this fails the game data or the rules changed: dev_tools.dulu_values makes the plans again
    spec, pen, animals, cone, radius, rails, mesh = pen_parts(plid)
    values = dulu_plan.load(plid, dulu_plan.key(pen, cone, radius, rails, mesh))
    assert values is not None
    drive = Drive(Ground(pen, rails, mesh), radius, cone, values)
    sides = np.arange(0, 360, 10)
    for x, z, _ in animals:
        # From some side of its first place every Dulu can be brought in, and it takes longer from others
        seconds = drive.left(np.array([towards((x, z), a, 8.) for a in sides]), np.full((len(sides), 2), (x, z)))
        assert 2. < seconds.min() < 30. and seconds[seconds < 100.].max() > seconds.min() + 2.


@pytest.mark.parametrize('change', ['cone', 'fence', 'post', 'ground', 'rules'])
def test_a_plan_made_from_other_data_is_not_used(monkeypatch, change):
    _, pen, _, cone, radius, rails, mesh = pen_parts(20113)
    key = dulu_plan.key(pen, cone, radius, rails, mesh)
    assert key == dulu_plan.key(pen, cone, radius, list(rails), mesh)
    if change == 'cone':
        cone += 15
    elif change == 'fence':
        rails = [(rails[0][0] + .1, *rails[0][1:]), *rails[1:]]
    elif change == 'post':
        rails = rails[:-1]
    elif change == 'ground':
        mesh = copy.copy(mesh)
        mesh.vertex_y = mesh.vertex_y + .2
    else:
        monkeypatch.setattr(dulu_plan, 'SPEED', 5.5)
    other = dulu_plan.key(pen, cone, radius, rails, mesh)
    assert other != key
    said = []
    monkeypatch.setattr(dulu_plan.logger, 'warning', said.append)
    assert dulu_plan.load(20113, other) is None
    assert len(said) == 1 and '20113' in said[0]


def test_a_plan_solved_kept_and_read_again(monkeypatch, tmp_path):
    # An open pen on flat ground: behind the Dulu she only has to run at it, before it she has to get round first
    ground = Ground((0., 0., 0.), (), None)
    value, sweeps = dulu_values.solve(ground, 2., 30, 5.)
    assert sweeps < dulu_values.SWEEPS
    dulu_plan.save(1, 'key', value, tmp_path)
    drive = Drive(ground, 2., 30, dulu_plan.load(1, 'key', tmp_path))
    dulu = np.array([[0., 5.]] * 2)
    behind, before = drive.left(np.array([[0., 11.], [0., -1.]]), dulu)
    assert behind < 1.5 and before > behind + 2.
    assert abs((drive.heading((0., 11.), (0., 5.)) + 180.) % 360. - 0.) < 30.
    # Between two places of the grid it changes little
    near = drive.left(np.array([[0., 11.]] * 5), np.array([[x, 5.] for x in (0., .1, .2, .3, .4)]))
    assert np.abs(np.diff(near)).max() < .15


def test_a_dulu_she_is_near_without_moving_it_stands_in_a_corner(driver):
    herder = again(driver)
    dulu = parts(minigame_spec(12040))[1][0][:2]
    near, far = towards(dulu, 0., 6.), towards(dulu, 0., 12.)
    now = 0.
    # She goes to and fro, out of its reach it may stand as long as it likes
    for here, seconds in ((far, 9.), (near, 2.5), (far, 9.), (near, 1.)):
        for _ in range(round(seconds / .5)):
            herder.decide(here, dulu, (), now)
            now += .5
            assert not herder.cornered(dulu)
    for _ in range(4):
        herder.decide(near, dulu, (), now)
        now += .5
    assert herder.cornered(dulu)
    herder.decide(near, towards(dulu, 180., 2.), (), now)
    assert not herder.cornered(dulu)


@pytest.fixture(scope='module')
def driver():
    """12040's plan"""
    spec = minigame_spec(12040)
    return prepare(spec, *parts(spec))


def again(driver):
    """For a round of its own: a driver keeps what it blocked and worked out on the way"""
    drive = copy.copy(driver.drive)
    drive.ground = copy.copy(drive.ground)
    return Driver(drive)


def played(monkeypatch, driver, seed, **kwargs):
    game = Game(minigame_spec(12040), seed, monkeypatch, driver=again(driver), **kwargs)
    return game, game.play()


# A faster screenshot: more looks, and one lost marker is lost for more of them
FAST = dict(checks=.02, counter=.02, metres=.01, again=.65, slow=.02)


@pytest.mark.parametrize('errors', [{}, FAST], ids=['measured', 'fast'])
def test_rounds_with_the_measured_errors_are_won(monkeypatch, driver, errors):
    # 19 and 20 of 20 on the ground of 12040, 12-23: a single round can be lost
    wins = 0
    for seed in range(6):
        game, won = played(monkeypatch, driver, seed, errors=Errors(**errors))
        assert not won or not game.birds and game.now < game.duration
        # Played to its end, the stick is up then
        assert won or game.now >= game.duration - 1. or not game.birds
        assert game.orders[-1][1] is None if game.orders else game.stick is None
        wins += won
    assert wins >= 5


@pytest.mark.parametrize('turn', [.7, 1.4])
def test_a_round_with_a_camera_speed_not_learnt_yet(monkeypatch, driver, turn):
    # Nothing is measured while she runs, the view is read after every turn
    game, won = played(monkeypatch, driver, 1, errors=Errors(turn=turn, turn_weak=0.))
    assert won


@pytest.mark.parametrize('seconds', [.2, 1.1])
def test_where_the_view_is_during_a_turn_comes_from_the_cone(monkeypatch, driver, seconds):
    # 12-26 and 12-27: the view stood .35 s after the order and was taken to be on its way for 1.3 s, the Dulu up to 57
    # degrees beside their place. A slower device tells it by its cone
    errors = Errors(turn_seconds=seconds, turn_weak=0., turn_spread=0., flip=0., cone=0., raster=.01, place=0.)
    game = Game(minigame_spec(12040), 2, monkeypatch, driver=again(driver), errors=errors)
    off, look = [], HerdRound.look

    def watched(self):
        known = look(self)
        # In the picture, and from the second turn on: the first one shows how fast this device is
        if known and self.turning() and len(self.paces) > 3:
            off.append(abs(angle_diff(self.camera(), game.picture.view)))
        return known

    monkeypatch.setattr(HerdRound, 'look', watched)
    game.play()
    assert len(off) >= 5
    assert sorted(off)[int(.9 * len(off))] < 12.
    assert abs(game.round.pace - seconds) < .25


@pytest.mark.parametrize('share', [0., .4])
def test_a_turn_that_ends_short_of_what_was_asked(monkeypatch, driver, share):
    # The phone on 12-27, the stick held: -45 degrees did not turn the view at all, 90 turned it by 39 % and no further
    errors = Errors(turn_weak=.5, turn_short=share, turn_spread=0., flip=0., cone=0., raster=.01, place=0.)
    game = Game(minigame_spec(12040), 2, monkeypatch, driver=again(driver), errors=errors)
    late, look = [], HerdRound.look

    def watched(self):
        begun = self.turned
        known = look(self)
        # Later than it takes to see that the view stands: what she steers by is where it is
        if known and begun and 1.3 < self.now - begun[2] < 3.:
            late.append(abs(angle_diff(self.camera(), game.picture.view)))
        return known

    monkeypatch.setattr(HerdRound, 'look', watched)
    game.play()
    assert len(late) >= 5 and sorted(late)[int(.9 * len(late))] < 12.


def test_the_order_goes_out_before_the_counter_is_read(monkeypatch, driver):
    # 12-25: counter and clock took .16 s of every third look before the order, and what was seen counted as newer
    game = Game(minigame_spec(12040), 0, monkeypatch, driver=again(driver), errors=Errors(posts=0, steps=0, slow=0.))
    done, steer, count, clock = [], game.steer, game.count, game.clock
    game.joystick.steer = lambda *a, **k: (done.append('order'), steer(*a, **k))[1]
    monkeypatch.setattr(escort, '_herd_count', lambda ui, total: (done.append('count'), count(ui, total))[1])
    monkeypatch.setattr(dulu_herd, 'OCR_HERD_CLOCK', SimpleNamespace(
        ocr_single_line=lambda image: (done.append(('clock', game.now)), clock(image))[1]))
    taken, seen = [], []
    shoot, assign = game.shoot, HerdRound.assign
    monkeypatch.setattr(game, 'shoot', lambda: (taken.append(game.now), shoot())[1])
    monkeypatch.setattr(HerdRound, 'assign', lambda self, *args, **kwargs: (
        seen.append((self.now, taken[-1])), assign(self, *args, **kwargs))[1])
    assert game.play()
    # What she knows is as old as the picture
    assert seen and all(now == at for now, at in seen)
    counts = [i for i, d in enumerate(done) if d == 'count']
    assert len(counts) > 10 and all(done[i - 1] == 'order' or done[i - 1][0] == 'clock' for i in counts[1:])
    clocks = [d[1] for d in done if d[0] == 'clock']
    assert len(clocks) > 5 and min(b - a for a, b in zip(clocks, clocks[1:])) >= dulu_herd.CLOCK


def test_a_clock_misread_is_put_right_by_the_next_reading(monkeypatch, driver):
    # 12-25: 00:35 read at 39 s, 02:35 at 159 s. Too much is never taken
    game = Game(minigame_spec(12040), 0, monkeypatch, driver=again(driver), errors=Errors(posts=0, steps=0, slow=0.))
    clock, off, shown = game.clock, {3: -4, 5: 60}, []

    def read(image):
        clock(image)
        shown.append((game.now, game.round.left, game.picture.left))
        left = int(game.picture.left) + off.get(len(shown), 0)
        return f'{left // 60:02d}:{left % 60:02d}:00'

    monkeypatch.setattr(dulu_herd, 'OCR_HERD_CLOCK', SimpleNamespace(ocr_single_line=read))
    assert game.play() and len(shown) > 6
    wrong = [abs(left - right) > 2. for _, left, right in shown]
    assert wrong[3] and not any(wrong[:3] + wrong[4:])


@pytest.mark.parametrize('shot', [.07, .6])
@pytest.mark.parametrize('gap, over', [(1.1, False), (3.5, True)])
def test_a_panel_hidden_for_a_moment_does_not_end_the_round(monkeypatch, driver, shot, gap, over):
    game = Game(minigame_spec(12040), 0, monkeypatch, driver=again(driver), errors=Errors(shot=shot, slow=0.))
    hud = dulu.escort_hud
    monkeypatch.setattr(dulu, 'escort_hud', lambda ui: hud(ui) and not 12. < game.now < 12. + gap)
    game.play()
    assert (game.now < 17.) is over


def test_a_dulu_without_its_marker_is_never_pushed(monkeypatch, driver):
    game = Game(minigame_spec(12040), 0, monkeypatch, driver=again(driver),
                errors=Errors(unseen=1., unseen_rim=1., again=1., ghost=0.))
    pushed = []
    decide = game.driver.decide

    def watched(here, dulu, others, now, push=True):
        out = decide(here, dulu, others, now, push)
        pushed.append((out[1], game.round.target.missed))
        return out

    monkeypatch.setattr(game.driver, 'decide', watched)
    steered = []
    monkeypatch.setattr(game.joystick, 'steer', lambda heading, run=False: (
        steered.append(game.round.target.missed if pushed[-1][0] else 0), game.steer(heading, run)))
    assert not game.play()
    # The round is played to its clock, and a push stops UNSEEN seconds after the last look with the marker
    assert game.now >= game.duration
    assert max(steered) <= dulu_herd.UNSEEN
    assert any(push for push, _ in pushed)


def test_a_ride_on_the_way_does_not_slow_the_herder_down(monkeypatch, driver):
    # On a mount the stick is pushed 40 px, on foot that is a walk
    game = Game(minigame_spec(12040), 0, monkeypatch, driver=again(driver))
    game.nav_riding = game.nav_flying = True
    monkeypatch.setattr(game, 'appear', lambda button, **kwargs: game.now > 5.)
    game.play()
    assert not game.nav_riding and not game.nav_flying


def test_a_dialog_ends_the_round_with_the_stick_up(monkeypatch, driver):
    game = Game(minigame_spec(12040), 0, monkeypatch, driver=again(driver))
    monkeypatch.setattr(game, 'appear', lambda button, **kwargs: game.now > 20.)
    assert not game.play()
    assert game.now < 23. and (game.orders[-1][1] if game.orders else game.stick) is None


@pytest.mark.parametrize('left, metres, won', [(40., 4., True), (40., 25., False), (3., 4., False)])
def test_a_round_whose_hud_left_is_won_only_with_time_and_the_last_dulu_at_the_pen(monkeypatch, driver, left, metres,
                                                                                  won):
    game = Game(minigame_spec(12040), 0, monkeypatch, driver=again(driver))
    pen, animals = parts(game.spec)
    played_round = HerdRound(game, game.spec, pen, animals, game.duration, game.driver)
    played_round.left = left
    played_round.herd = [Dulu((pen[0] + metres, pen[1]))]
    assert played_round.result('hud') is won
    assert not played_round.result('clock') and played_round.result('won')


@pytest.mark.parametrize('pictures', [False, True])
def test_a_lost_round_leaves_every_look_and_a_won_one_nothing(monkeypatch, driver, tmp_path, pictures):
    for module in (dulu_record, frames):
        monkeypatch.setattr(module, 'log_folder', lambda name: tmp_path / name)
    monkeypatch.setattr(dulu_record, 'debug_frames', lambda: pictures)
    game = Game(minigame_spec(12040), 0, monkeypatch, driver=again(driver))
    game.device.image = np.full((720, 1280, 3), 200, np.uint8)
    monkeypatch.setattr(game, 'appear', lambda button, **kwargs: game.now > 20.)
    assert not game.play()
    path, = tmp_path.glob('minigames/*_T26_pl12040_lost.csv')
    rows = list(csv.DictReader(path.open()))
    assert len(rows) > 20 and 15. < float(rows[-1]['seconds']) < 20.
    assert len(rows[0]['herd'].split()) == game.round.total and any(row['markers'] for row in rows)
    if pictures:
        game.round.record.writer.join()
    sheets = sorted(tmp_path.glob('minigames/*.webp'))
    assert bool(sheets) is pictures
    if sheets:
        sheet = image_load(str(sheets[0]))
        assert sheet.shape == (1440, 2560, 3)
        # The UID strip of every picture is black
        assert sheet[348:358, 54:118].max() < 40 and sheet[100, 300].min() > 180
    before = set(tmp_path.glob('minigames/*'))
    assert game.round.result('won') and set(tmp_path.glob('minigames/*')) == before


# ---- what is in her way ----
def test_she_jumps_where_she_is_held_up_then_goes_round_it_then_back():
    jumps, blocked = [], []
    feet = Feet(SimpleNamespace(joystick=SimpleNamespace(jump=lambda: jumps.append(1))),
                lambda point, radius: blocked.append((point, radius)))
    # She gets on
    for k in range(10):
        here = 0., k * 1.2
        assert feet.way_back(here, k * .4) is None
        feet.run(here, 0., k * .4)
    assert not jumps and not blocked
    # Held up there: once a jump, then an obstacle ahead, larger each time, then back the way she came
    k, back = 10, None
    while back is None and k < 40:
        back = feet.way_back(here, k * .4)
        if back is None:
            feet.run(here, 0., k * .4)
        k += 1
    assert len(jumps) == 1
    assert [radius for _, radius in blocked] == [.6, 1.2, 2.4]
    assert all(point[1] > here[1] for point, _ in blocked)
    assert back == pytest.approx(180.)
    # Until she is there, or for BACK_SECONDS
    place, until = feet.back
    assert dulu_herd.BACK < math.dist(place, here) < dulu_herd.BACK + 1.3
    assert feet.way_back((place[0], place[1] + .5), k * .4) is None
    feet.back = place, until
    assert feet.way_back(here, until + .1) is None
    # Standing on purpose is no hold-up
    feet.stood()
    feet.run(here, 0., 99.)
    assert len(jumps) == 1


@pytest.fixture
def standing(monkeypatch, driver):
    """She stands 14 m from a Dulu that stands at a fence of 12040, on its outer side"""
    game = Game(minigame_spec(12040), 0, monkeypatch, driver=again(driver), errors=Errors(posts=0, steps=0))
    pen, animals = parts(game.spec)
    herd = HerdRound(game, game.spec, pen, animals, game.duration, game.driver)
    ground = game.driver.ground
    x, z, along, half, _ = PENS[12040][2][0]
    out = max((towards((pen[0] + x, pen[1] + z), along + side, .8) for side in (90., 270.)),
              key=lambda p: math.dist(p, pen[:2]))
    out = ground.nearest(out)
    middle = pen[0] + x, pen[1] + z
    herd.here = towards(out, bearing(middle, out), 14.)
    herd.herd = [Dulu(out, home=out)]
    herd.target = herd.herd[0]
    return herd, ground, out, towards(middle, bearing(out, middle), .7)


def test_a_dulu_at_a_fence_stays_on_its_side_of_it(standing):
    herd, ground, out, inside = standing
    assert not ground.line(out, inside)
    camera = bearing(herd.here, out) + 4.
    rng = random.Random(3)
    places = []
    for _ in range(40):
        # Read .7 m to and fro, across the fence and back
        read = out[0] + rng.uniform(-.7, .7), out[1] + rng.uniform(-.7, .7)
        far, rel = math.dist(herd.here, read), math.radians(bearing(herd.here, read) - camera + 4.)
        x = 640 + 600 * far * math.sin(rel) / (far * math.cos(rel) + 5.25)
        herd.assign([Marker(x, 360, int(far))], herd.here, camera, .4)
        places.append(herd.herd[0].position)
    assert all(ground.is_free([p])[0] and ground.line(out, p) for p in places)
    # And she does not turn round for it
    assert max(math.dist(a, b) for a, b in zip(places, places[1:])) < .6


@pytest.mark.parametrize('side', [0., -60., 60., 120., 180.])
def test_she_does_not_run_up_to_a_dulu_a_wall_holds(standing, side):
    # 20002, simulated: up to 1 m, past it, and it fled the way it came
    herd, ground, out, inside = standing
    here, nearest = towards(out, bearing(inside, out) + side, 9.), 99.
    for k in range(24):
        heading, push, _ = herd.driver.decide(here, out, (), k * .5)
        for _ in range(5 if heading is not None else 0):
            on = towards(here, heading, .425)
            here = on if ground.is_free([on])[0] else here
        nearest = min(nearest, math.dist(here, out))
    assert 2. < nearest < 8.


def test_a_dulu_read_far_behind_a_fence_did_go_round_it(standing):
    herd, ground, out, inside = standing
    beyond = ground.nearest(towards(out, bearing(out, inside), 3.5))
    assert math.dist(herd.same_side(out, beyond), beyond) < .5


@pytest.mark.parametrize('degrees', range(0, 360, 45))
def test_an_obstacle_beside_the_pen_leaves_a_way_in(driver, degrees):
    # The largest one, as near as it can be
    herder = again(driver)
    pen, radius = herder.ground.centre, herder.drive.radius
    herder.block(towards(pen, degrees, radius + 1.), 2.4)
    assert herder.ground.is_free([towards(pen, d, radius) for d in range(0, 360, 10)]).any()
    animals = [a[:2] for a in parts(minigame_spec(12040))[1]]
    assert max(herder.ground.at(herder.ground.to_pen(radius), animals)) < 60.


@pytest.mark.parametrize('degrees', [-120., -60., 60., 120.])
def test_she_stays_on_her_way_while_the_view_turns(monkeypatch, driver, degrees):
    # 20111, 12-24 15:36:55: 125 degrees to turn, two seconds later she stood 5 m beside the way
    game = Game(minigame_spec(12040), 0, monkeypatch, driver=again(driver),
                errors=Errors(posts=0, steps=0, slow=0., flip=0., turn_weak=0., turn_spread=0.))
    game.free = lambda place: True
    herd = HerdRound(game, game.spec, game.pen, parts(game.spec)[1], game.duration, game.driver)
    monkeypatch.setattr(herd.driver, 'decide', lambda here, dulu, others, now, push=True: (90., False, (999., 0.)))
    game.turning = 0., 0., -9.
    turns = [degrees]
    monkeypatch.setattr(herd, 'turn_to', lambda *args: turns.pop() if turns and game.now > 5. else 0.)
    start = None
    for _ in game.loop():
        if turns:
            start, since = game.here, game.now
        elif game.now > since + 3.:
            break
        if herd.look():
            herd.step()
    assert game.here[0] - start[0] > 8.
    assert abs(game.here[1] - start[1]) < 2.


def test_a_step_is_jumped_up(monkeypatch, driver):
    # The pier of 20111, 12-24: 25 s and 12 s lost at its edge. Here a step lies between her and every Dulu
    game = Game(minigame_spec(12040), 0, monkeypatch, driver=again(driver), errors=Errors(posts=0, steps=0))
    ahead = min((b.home for b in game.birds), key=lambda p: math.dist(p, game.here))
    a = math.atan2(ahead[0] - game.here[0], ahead[1] - game.here[1])
    game.edges = [(game.here[0] + 3 * math.sin(a), game.here[1] + 3 * math.cos(a), math.sin(a), math.cos(a), 40.)]
    jumps, jump = [], game.joystick.jump
    monkeypatch.setattr(game.joystick, 'jump', lambda: (jumps.append(game.now), jump()))
    assert game.play()
    assert jumps


# ---- the way to Guagua ----
@pytest.mark.parametrize('walked, talked, asked', [(True, True, 0), (True, False, 1), (False, True, 1)])
def test_the_round_starts_from_the_walk_or_from_the_ways_known_before(monkeypatch, walked, talked, asked):
    calls = []
    ui = SimpleNamespace(
        _mg_dismount=lambda: calls.append('foot'), _mg_move_to=lambda *a, **k: calls.append('route') or True,
        _mg_trigger_prompt=lambda *a, **k: calls.append('prompt') or 'row')
    monkeypatch.setattr(escort, '_real_minimap', lambda ui: False)
    monkeypatch.setattr(dulu_herd, 'prepare', lambda *a: calls.append('plan') or 'driver')
    monkeypatch.setattr(dulu_herd, 'walk_to', lambda ui, spec, driver, to: calls.append('walk') or walked)
    monkeypatch.setattr(escort, '_talk_round', lambda *a: calls.append('talk') or talked)
    monkeypatch.setattr(escort, '_start_herd', lambda *a: calls.append('start') and False)
    assert escort.dulu_herding(ui, minigame_spec(20111)) == FAILED
    # The plan and the walk before the clock runs, on foot
    assert calls[:3] == ['plan', 'foot', 'walk'] and calls[-1] == 'start'
    assert calls.count('prompt') == calls.count('route') == asked


@pytest.mark.parametrize('plid, mesh', [(12040, False), (20111, True), (20112, True), (20114, False)])
def test_the_way_from_the_tent_to_guagua(monkeypatch, plid, mesh):
    # 12040, 12-24: the steps along the fence left their lane and the round was not started. The tents of 20111 and
    # 20112 stand on a pier and on a ledge the mesh leaves out
    spec = minigame_spec(plid)
    pen, _ = parts(spec)
    _, radius, rails = PENS[plid]
    ground = Ground(pen, [*rails, *posts(spec, pen)], load_walk(spec.plane).mesh if mesh else None)
    npc = spec.object_world_pos(spec.objects_by_tag('npc')[0])
    if mesh:
        x, z = ground.x + pen[0] - npc[0], ground.z + pen[1] - npc[1]
        way = ground.spread(np.where(np.hypot(x, z) < 1.9, 0., np.inf))
        assert not np.isfinite(ground.at(way, [spec.pos[:2]])[0])
    game = Game(spec, 3, monkeypatch, flat=True, driver=Driver(SimpleNamespace(ground=ground, radius=radius)))
    game.here = game.ground.nearest(spec.pos[:2])
    assert walk_to(game, spec, game.driver, npc)
    assert math.dist(game.here, npc[:2]) < 3.5 and game.now < 20.
    assert game.orders[-1][1] is None


def test_the_last_metres_at_a_walk_are_no_hold_up(monkeypatch):
    spec = minigame_spec(12040)
    pen, _ = parts(spec)
    npc = spec.object_world_pos(spec.objects_by_tag('npc')[0])
    ground = Ground(pen, PENS[12040][2], None)
    for seed in range(5):
        game = Game(spec, seed, monkeypatch, flat=True, driver=Driver(SimpleNamespace(ground=ground, radius=2.)),
                    errors=Errors(posts=0, steps=0))
        monkeypatch.setattr(game.joystick, 'jump', lambda: pytest.fail('jumped'))
        monkeypatch.setattr(game.driver, 'block', lambda *args: pytest.fail('taken for an obstacle'))
        game.here = game.ground.nearest(towards(npc, 72. * seed, 7.))
        assert walk_to(game, spec, game.driver, npc)


def test_a_cliff_is_no_way_where_the_mesh_has_holes():
    ground = Ground((0., 0., 0.), (), None)
    ground.height = np.where(ground.x < 0., 0., -4.)
    ground.height[(np.abs(ground.x) < 2.) & (ground.z > 20.)] = np.nan
    ground.free = ground.open & ~np.isnan(ground.height)
    ground._link()
    start = np.where(np.hypot(ground.x - 10., ground.z) < 1., 0., np.inf)
    assert not np.isfinite(ground.at(ground.spread(start), [(-10., 0.)])[0])
    # Round by the hole, not over the edge
    assert ground.at(ground.off_mesh().spread(start), [(-10., 0.)])[0] > 40.


def test_no_way_to_guagua_ends_with_the_stick_up(monkeypatch):
    spec = minigame_spec(12040)
    pen, _ = parts(spec)
    ground = Ground(pen, PENS[12040][2], None)
    game = Game(spec, 0, monkeypatch, flat=True, driver=Driver(SimpleNamespace(ground=ground, radius=2.)))
    game.here = spec.pos[:2]
    # Nothing moves her
    monkeypatch.setattr(game, 'move', lambda place, heading, metres: place)
    assert not walk_to(game, spec, game.driver, spec.object_world_pos(spec.objects_by_tag('npc')[0]), timeout=9.)
    assert game.now < 12. and game.orders[-1][1] is None


@pytest.mark.parametrize('metres, reached, ok', [(10.1, True, True), (10.1, False, False), (22., True, False)])
def test_the_last_metres_to_guagua_without_a_route(metres, reached, ok):
    # 12-22 21:58:14 20111: 10.08 m off on a piece of the mesh that is cut off
    npc = 100., 200., 5.
    ui = SimpleNamespace(minimap=SimpleNamespace(position=(npc[0] + metres, npc[1])), is_in_main=lambda: True)
    walks = []

    def goto(waypoint, end, motion):
        walks.append(waypoint)
        if reached:
            ui.minimap.position = npc[0] + 2., npc[1]

    ui._goto = goto
    assert escort._straight_to(ui, npc) is ok
    assert len(walks) == (metres < 15)
