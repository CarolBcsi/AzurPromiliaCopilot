"""27-01-01 06:06 to 07:03: a 星彩火烈鹰 over the nest on a rock pillar, seen seven times until it was caught"""
import math
import time
from types import SimpleNamespace

import numpy as np
import pytest

from alasio.base.timer import Timer
from tasks.kibo import special_catch, special_ground
from tasks.kibo.catch import VIEW_PITCH
from tasks.kibo.marker import SpecialMarker
from tasks.kibo.special_ground import (
    EDGE, foothold, ground_heights, ground_known, is_fall, is_water, layer_goal, own_ground)
from tasks.kibo.special_record import species_told
from tasks.map.control.control import MapControl
from tasks.map.resource.resource import distance
from tasks.map.route.navmesh import WATER_TAG, load_navmesh
from tests.kibo.test_special_approach import Island, Place

VALLEY = 100000
# Id of two KiboSpecies
FLAMINGO, DEER = (species_told(name) for name in ('火烈鹰', '棕木鹿'))
# Where it flew, about, and the height of the rock below it
BIRD, TOP = (384., -127.), 160.


@pytest.fixture(scope='module')
def mesh():
    return load_navmesh(VALLEY)


class Flat:
    """One wide triangle at 0 m"""

    def __init__(self, water):
        self.tags = [WATER_TAG if water else 0]

    def candidates(self, point, radius=0.):
        return [0]

    def contains(self, t, point):
        return True

    def height(self, t, point):
        return 0.


class TestMesh:
    @pytest.mark.parametrize('place, height', [
        # "Straight above her", at 06:14, 06:16 and 06:24: her own place, 5, 5 and 11 m beside that ground
        ((398., -115.3), 166.), ((400.1, -119.3), 164.), ((398.7, -136.8), 164.),
        # Its place as told from below
        ((378.3, -134.), 165.), ((376., -119.), 162.), ((386., -130.), 161.), ((383.3, -122.), 162.)])
    def test_the_landing_is_on_the_rock(self, mesh, place, height):
        goal = layer_goal(mesh, place, height, special_catch.REACH_RADIUS, special_catch.LAYER_FIT)
        assert any(abs(y - TOP) < 2 for y in ground_heights(mesh, goal))
        assert distance(goal, BIRD) < special_catch.STAND_METRES
        # A landing ends beside its goal
        for turn in range(0, 360, 45):
            spot = goal[0] + 2 * math.sin(math.radians(turn)), goal[1] + 2 * math.cos(math.radians(turn))
            assert any(abs(y - TOP) < 4 for y in ground_heights(mesh, spot, radius=1.))

    def test_a_place_on_wide_ground_stays(self, mesh):
        assert layer_goal(mesh, (366., -112.), 142., 15., 8.) == (366., -112.)
        # No such ground
        assert layer_goal(mesh, (366., -112.), 300., 15., 8.) == (366., -112.)

    @pytest.mark.parametrize('here, goal', [
        # The walks that ended below it: off it to aim, from another side, to see if it is gone
        ((383.2, -127.8), (372.7, -116.2)), ((383.5, -128.2), (375., -126.3)), ((386.7, -127.5), (401.7, -141.4)),
        ((382.2, -129.9), (387.9, -110.3)), ((383.5, -120.8), (387.4, -100.4))])
    def test_no_walk_over_the_edge(self, mesh, here, goal):
        height = ground_known(mesh, here)
        assert height == pytest.approx(TOP, abs=2) and is_fall(mesh, goal, height)
        spot = foothold(mesh, here, height, goal, off=BIRD)
        assert not is_fall(mesh, spot, height)
        # As far off it as the rock goes: 11 to 12 m, its marker shows from there
        assert distance(spot, BIRD) > min(distance(goal, BIRD), 12) - 1
        assert not is_fall(mesh, foothold(mesh, here, height, goal), height)

    def test_a_ledge_a_step_down_is_no_fall(self, mesh):
        """07:02: 3.5 m down to it, and the card flew from beside it"""
        assert foothold(mesh, (387.5, -127.5), TOP, (398.5, -128.8), off=BIRD) == (398.5, -128.8)

    def test_her_ground(self, mesh):
        # A flight to 177 m that landed at 160, one to 166 that landed in the valley under a rock at 101 and 107
        assert ground_known(mesh, (383.4, -129.3), 177.) == pytest.approx(TOP, abs=1)
        assert ground_known(mesh, (396.5, -115.4), 166.) is None
        assert ground_known(mesh, (396.5, -115.4), 105.) == pytest.approx(106.5, abs=1)

    def test_land_over_water(self, mesh):
        """A landing or a step off it ends where star-link opens, if there is any land"""
        wet = [tuple(map(float, mesh.vertices[mesh.triangles[t]].mean(axis=0)[[0, -1]]))
               for t in np.flatnonzero(mesh.tags == WATER_TAG)[::400]]
        landed = swum = 0
        for place in wet:
            height = ground_heights(mesh, place)[0]
            goal = layer_goal(mesh, place, height, 15., 8.)
            assert distance(goal, place) <= 15.1
            if goal != place:
                landed += 1
                # Away from it into the water again
                spot = foothold(mesh, goal, ground_known(mesh, goal, height) or height, place)
                swum += is_water(mesh, goal, height, fit=8.) or is_water(mesh, spot, height, fit=8.)
        assert landed >= 10 and swum <= landed * .1

    def test_water_all_round_is_left_as_it_is(self):
        mesh = Flat(water=True)
        assert layer_goal(mesh, (3., 4.), 0., 15., 8.) == (3., 4.)
        assert foothold(mesh, (0., 0.), 0., (17., 0.), off=(0., 0.)) == (17., 0.)

    def test_fast_enough(self, mesh):
        start = time.perf_counter()
        layer_goal(mesh, (398., -115.3), 166., 15., 8.)
        own_ground(mesh, (383.2, -127.8), TOP, 20.)
        assert time.perf_counter() - start < 5


class Pillar(Place):
    """
    A rock of 12 m radius, 30 m high, and the kibo 9 m over its middle. The marker is out within 8 m on the map whatever
    the height is, the plate is seen in the picture only
    """
    MIDDLE = (200., 200.)

    def __init__(self, at, up=0., bird=(200., 200., 39.), **kwargs):
        super().__init__(bird, **kwargs)
        self.ground = Island(self.MIDDLE, 12., 0., 30.)
        self.at = self.minimap.position = at
        self.up, self.falls = up, 0

    def walk(self, position, height):
        before = self.up
        super().walk(position, height)
        if distance(position, self.MIDDLE) > 12 and self.up > 0:
            self.up = 0.
        self.falls += before > 0 and self.up == 0

    def world_goto(self, plane, position, threshold=None, height=None, allow_teleport=True):
        on = height is not None and abs(height - 30) <= 8 and distance(position, self.MIDDLE) <= 12
        self.walk(position, 30. if on else self.up)
        return on

    def world_position(self, toward=None):
        return SimpleNamespace(id=self.minimap.plane), self.at

    def world_start(self, *args, **kwargs):
        return SimpleNamespace(kind='walk')

    def nav_has_roof_above(self, plane, position, height):
        return False

    def nav_height_set(self, height, position):
        pass

    def is_special_unproven(self):
        return False

    def special_follower_away(self):
        return True

    def special_lift_view(self, lifts=1.):
        self.pitch += special_catch.LIFT_DEGREES * lifts
        self._special_pitch = self.pitch

    def special_marker(self, seconds=1.2):
        if distance(self.at, self.kibo[:2]) < 8:
            return None
        return super().special_marker(seconds)

    def special_sign(self, seconds=1.2):
        marker = self.special_marker()
        if marker is not None or self.metres() > 15:
            return marker
        # Its plate, in the picture
        sign = Place.special_marker(self)
        return None if sign is None or sign.side else sign


@pytest.fixture(autouse=True)
def game(monkeypatch):
    monkeypatch.setattr(MapControl, 'mount_set', lambda self, ride: self.mounted(ride))
    monkeypatch.setattr(MapControl, 'fly_land', lambda self, **kwargs: self.landed(**kwargs))
    monkeypatch.setattr(special_catch, 'minimap_special', lambda image, near=False: None)
    monkeypatch.setattr(special_catch, 'is_riding', lambda image: False)
    monkeypatch.setattr(special_catch, '_SEARCHED', [])


class TestPillar:
    @pytest.mark.parametrize('camera', [0., 90., 200., 300.])
    @pytest.mark.parametrize('at', [(200., 203.), (196., 200.), (205., 196.)])
    def test_on_the_rock_below_it(self, at, camera):
        """Nothing in the picture and no marker: it is over her head"""
        main = Pillar(at, up=30., camera=camera)
        main._special_at = (200., 201.)
        sign = main.special_approach()
        assert sign is not None and main.up == 30 and not main.falls
        # Off it for the star-link, as far as the rock goes
        assert distance(main.at, (200., 200.)) > 8 and main._special_off

    def test_off_to_aim(self):
        main = Pillar((200., 203.), up=30.)
        main._special_at, main.sign_markers = (200., 200.), lambda: []
        assert main.special_stand_off() and not main.falls
        assert distance(main.at, (200., 200.)) > 8

    @pytest.mark.parametrize('goal, water, told', [
        ((200., 230.), False, 'over the edge of'), ((200., 230.), True, 'over the edge of'),
        ((200., 210.), True, 'in the water off')])
    def test_the_log_tells_why(self, monkeypatch, goal, water, told):
        main, lines = Pillar((200., 203.), up=30.), []
        monkeypatch.setattr(special_ground, 'is_water', lambda mesh, point, height, fit=0.: water and point[1] > 208)
        monkeypatch.setattr(special_catch.logger, 'info', lines.append)
        assert main.special_foothold(goal)[1] <= (208 if water else 212)
        assert told in lines[0]

    def test_away_from_a_fight_she_may_fall(self):
        main = Pillar((200., 203.), up=30.)
        main._special_at = (200., 200.)
        main.special_walk_off(special_catch.WITHDRAW_METRES, 0, stay=False)
        assert main.falls == 1

    def test_not_gone_from_right_below(self):
        """28 m under it neither shows, on foot and from the mount: "gone", and its marker was there some steps on"""
        main = Pillar((200., 203.))
        main.reach = 45
        main._special_at = None
        main.special_quiet = lambda seconds: main.special_marker() is None
        assert main.special_gone() is False
        assert distance(main.at, (200., 203.)) > special_catch.CATCH_METRES

    def test_gone_from_the_edge_is_no_proof(self):
        """10 m off a place that may be 17 m wrong: its place is kept. From the ground round the rock it is one"""
        main = Pillar((200., 203.), up=30.)
        main.there = False
        main._special_at = (200., 200.)
        main.special_quiet = lambda seconds: True
        assert main.special_gone() and main._special_gone_near and not main.falls
        main = Pillar((200., 214.))
        main.there = False
        main._special_at = (200., 200.)
        main.special_quiet = lambda seconds: True
        assert main.special_gone() and not main._special_gone_near

    @pytest.mark.parametrize('limit, again', [(None, 1), (Timer(900), 4)])
    def test_the_sides_again(self, limit, again):
        """Still here each time: without a time limit the sides are gone through twice"""
        main = Pillar((200., 203.))
        main._special_limit, rounds = limit, 0
        main.special_quiet = lambda seconds: True
        main.special_ride_ready = lambda: True
        main.special_ride = lambda seconds=0: SpecialMarker((640, 300), 20)
        for _ in range(4):
            main.at = main.minimap.position = (200., 203.)
            main._special_at, main._special_side, main._special_above = (200., 200.), 5, True
            assert main.special_gone() is False
            rounds += main._special_side == 0 and not main._special_above
        assert rounds == again

    @pytest.mark.parametrize('pitch', [VIEW_PITCH, VIEW_PITCH + 27, VIEW_PITCH + 54, None])
    def test_the_view_is_level_after_the_look_above(self, pitch):
        """It was lifted before or an aim left it somewhere, and the game stops it 80 degrees up"""
        main = Pillar((200., 203.), up=30.)
        main._special_pitch = pitch
        real = [20. if pitch is None else pitch]

        def turn(degrees):
            real[0] = min(real[0] + degrees, VIEW_PITCH + 80)
            return True

        def lift(lifts=1.):
            turn(27 * lifts)
            if main._special_pitch is not None:
                main._special_pitch += 27 * lifts

        seen = []
        main.special_lift_view, main.is_in_main, main.special_on_rock = lift, lambda: True, lambda: False
        main._level_camera_pitch = lambda: turn(140) and turn(-80)
        main.special_sign = lambda seconds=1.2: seen.append(real[0])
        main._special_at = (200., 200.)
        assert main.special_look_above() is None
        assert seen == [pytest.approx(VIEW_PITCH + 54)] * 4
        assert real[0] == pytest.approx(VIEW_PITCH) and main._special_pitch == pytest.approx(VIEW_PITCH)

    def test_gone_all_the_same(self):
        main = Pillar((200., 203.))
        main.there = False
        main._special_at = None
        main.special_quiet = lambda seconds: True
        assert main.special_gone() and main._special_at is None

    def test_the_way_up_ends_on_it(self):
        """Its marker straight above her tells the height only: not to that height over her own place"""
        main = Pillar((200., 215.))
        goal = main.special_layer_goal(main.minimap.plane, main.at, 30.)
        assert distance(goal, (200., 200.)) <= 12 - EDGE + 1.5


def searched(seconds, ago=0, **kwargs):
    special_catch._SEARCHED.append(special_catch.Searched(VALLEY, BIRD, time.time() - ago, seconds, **kwargs))


class TestClock:
    def test_one_clock_in_a_task(self):
        seconds = special_catch.special_seconds
        assert seconds(VALLEY, BIRD, 900) == 900
        searched(420.)
        # Seen from the way, 45 m off
        assert seconds(VALLEY, (BIRD[0] + 45, BIRD[1]), 900) == 480
        assert seconds(VALLEY, (BIRD[0] + 90, BIRD[1]), 900) == seconds(101000, BIRD, 900) == 900
        searched(480.)
        # Never none, and never more than the player set
        assert seconds(VALLEY, BIRD, 900) == special_catch.SEARCH_LEAST and seconds(VALLEY, BIRD, 120) == 120

    def test_the_next_task_has_all_of_it(self):
        searched(900.)
        special_catch.special_seconds_again(VALLEY, BIRD)
        assert special_catch.special_seconds(VALLEY, BIRD, 900) == 900
        searched(900., ago=special_catch.LEFT_SECONDS + 1)
        assert special_catch.special_seconds(VALLEY, BIRD, 900) == 900

    def test_another_one_does_not_pay(self):
        """Two within 60 m, told apart by the name, the kind or because both showed at one time"""
        near, key = (BIRD[0] + 40, BIRD[1]), (VALLEY, *BIRD)
        searched(600., key=key, who=(FLAMINGO, 'StarColor'))
        seconds = special_catch.special_seconds
        assert seconds(VALLEY, near, 900) == seconds(VALLEY, near, 900, who=(FLAMINGO, 'StarColor')) == 300
        assert seconds(VALLEY, near, 900, who=(FLAMINGO, 'OffColor')) == 900
        assert seconds(VALLEY, near, 900, who=(DEER, '')) == 900
        assert seconds(VALLEY, near, 900, apart={key: (0, '')}) == 900
        # The other one is caught: this one's time stays spent
        special_catch.special_seconds_again(VALLEY, near, who=(DEER, 'StarColor'))
        assert seconds(VALLEY, near, 900) == 300


def test_a_marker_far_off_in_the_lifted_view():
    main = Pillar((200., 203.), up=30.)
    main.special_sign = lambda seconds=1.2: SpecialMarker((640, 300), 34)
    main._special_at = (200., 200.)
    assert main.special_look_above().distance == 34 and not main._special_off
    # Once on the way to it
    assert main.special_look_above() is None
