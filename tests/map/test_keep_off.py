"""
Ways that keep a distance: 12-26 07:10:20 one that was to end 34 m from an elite came down 6 m from it, and the corners
of the way to it on foot lie 12 and 10 m from it.
"""
from types import SimpleNamespace

import numpy as np
import pytest

import tasks.map.control.control as control
from tasks.map.control.keep_off import RIDE_SLIDE
from tasks.map.control.waypoint import KeepOff, Waypoint
from tasks.map.resource.resource import distance
from tests.map.test_flight_nav import _DummyNav
from tests.map.test_fly_landing import land

# 蓝羽西格尼 on its platform, and the landing nearest to it
ELITE, HEIGHT, NODE = (19.6, 308.8), 257., (87., 316.8)


class TestFlight:
    @pytest.mark.parametrize('frame', [0.3, 0.8])
    @pytest.mark.parametrize('metres', [10., 17., 34.])
    def test_it_comes_down_before_it(self, metres, frame, monkeypatch):
        """Without `keep_off` she lands within 2 m of the target whatever its threshold is, as on 12-26"""
        def flown(seed, **kwargs):
            return land(monkeypatch, frame, seed, metres=metres + 60., height=10., threshold=metres, **kwargs)

        assert np.median([flown(seed)[0] for seed in range(12)]) <= 2.
        landings = [flown(seed, keep_off=KeepOff(None, metres, metres + 3.)) for seed in range(12)]
        off = sorted(m for m, _ in landings)
        assert metres <= off[0] and off[6] <= metres + 6. and off[-1] <= metres + 12., off
        assert all(flyer.result == ['arrive'] and not flyer.mounted for _, flyer in landings)


class Ground:
    """A mesh: heights(point) are those of the ground there"""
    def __init__(self, heights):
        self.heights = heights
        self.mesh = self

    def candidates(self, point, radius=0.):
        return range(len(self.heights(point)))

    def contains(self, tri, point):
        return True

    def height(self, tri, point):
        return self.heights(point)[tri]


def nav(monkeypatch, here, heights=lambda point: [0.], keep=None, riding=False):
    main = _DummyNav()
    ground = Ground(heights)
    main.nav_walk = lambda plane=None: ground
    main.minimap.plane, main.minimap.position = 101000, here
    main.nav_height_here = lambda position: None
    main.nav_riding, main.nav_keep_off = riding, keep
    monkeypatch.setattr(control, 'load_walk', lambda plane: ground)
    return main


class TestLanding:
    KEEP = KeepOff((0., 0.), 17., 20.)

    def test_on_the_straight_way(self, monkeypatch):
        to = nav(monkeypatch, (100., 0.), keep=self.KEEP).keep_off_landing(Waypoint((0., 0.), threshold=17.))
        assert to.position == pytest.approx((20., 0.), abs=.1) and to.height == 0. and to.threshold == 3.

    def test_there_is_water_on_the_straight_way(self, monkeypatch):
        main = nav(monkeypatch, (100., 0.), lambda p: [0.] if abs(p[1]) > 12. else [], keep=self.KEEP)
        to = main.keep_off_landing(Waypoint((0., 0.), threshold=17.))
        assert distance(to.position, (0., 0.)) == pytest.approx(20.) and abs(to.position[1]) > 12. + 4.

    @pytest.mark.parametrize('heights', [lambda p: [], lambda p: [-60.], lambda p: [0., 30.]])
    @pytest.mark.parametrize('or_land', [True, False])
    def test_no_ground_for_it(self, monkeypatch, heights, or_land):
        """A small island, a peak or a cave: nothing at that height around it, or a roof"""
        keep, way = KeepOff((0., 0.), 17., 20., or_land=or_land), Waypoint((0., 0.), threshold=17., height=0.)
        to = nav(monkeypatch, (100., 0.), heights, keep=keep).keep_off_landing(way)
        assert to is (way if or_land else None)

    def test_she_is_near_already(self, monkeypatch):
        main = nav(monkeypatch, (24., 0.), keep=self.KEEP)
        assert main.keep_off_landing(Waypoint((0., 0.), threshold=17.)) is None
        assert main._goto_fly(Waypoint((0., 0.), threshold=17.)) == ['no_fly']

    def test_away_from_it(self, monkeypatch):
        way = Waypoint((60., 0.))
        assert nav(monkeypatch, (10., 0.), keep=self.KEEP).keep_off_landing(way) is way


class TestLeg:
    KEEP = KeepOff((0., 0.), 17., 20.)

    def leg(self, monkeypatch, here, to, end=False, **kwargs):
        main = nav(monkeypatch, here, keep=self.KEEP, **kwargs)
        return main.keep_off_leg(Waypoint(to), end)

    @pytest.mark.parametrize('riding', [False, True])
    def test_a_corner_that_is_nearer(self, monkeypatch, riding):
        to, end = self.leg(monkeypatch, (60., 0.), (10., 5.), riding=riding)
        metres = 17. + RIDE_SLIDE * riding
        assert end and metres - 1. <= distance(to.position, (0., 0.)) <= metres + 1.
        # On the leg, which is known to be free
        assert to.position[1] == pytest.approx((60. - to.position[0]) / 10., abs=.1)

    def test_the_corners_behind_it_are_left_out(self, monkeypatch):
        assert self.leg(monkeypatch, (17.3, 0.), (5., 0.)) == (None, False)

    def test_right_past_it(self, monkeypatch):
        to, _ = self.leg(monkeypatch, (60., 2.), (-60., 2.))
        assert 16. < to.position[0] < 18.

    @pytest.mark.parametrize('here, to', [
        ((60., 0.), (30., 0.)), ((60., 20.), (-60., 20.)), ((3., 0.), (50., 0.)), ((17., 0.), (12., 40.))])
    def test_others_are_as_they_were(self, monkeypatch, here, to):
        waypoint, end = self.leg(monkeypatch, here, to)
        assert waypoint.position == to and not end

    def test_only_with_a_distance_to_keep(self, monkeypatch):
        main, way = nav(monkeypatch, (60., 0.)), Waypoint((1., 0.))
        assert main.keep_off_leg(way, True) == (way, True) and main.keep_off_landing(way) is way


class Stick:
    camera, is_down = 0., False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def release(self):
        pass


@pytest.mark.parametrize('start', [NODE, (60., 340.), (-20., 300.), (20., 270.), (15., 350.)])
@pytest.mark.parametrize('metres', [17., 45.])
def test_on_foot_on_the_real_mesh(start, metres, monkeypatch):
    """The corners of the planned ways to 蓝羽西格尼 lie up to 2 m from it"""
    legs, near = [], []

    def walk(self, waypoint, end=True, motion=None):
        waypoint, end = self.keep_off_leg(waypoint, end)
        if waypoint is None:
            return ['arrive']
        here, spot = self.minimap.position, tuple(waypoint.position)[:2]
        go = max(distance(here, spot) - waypoint.get_threshold(end), 0.) / max(distance(here, spot), .1)
        way = [tuple(a + (b - a) * go * k / 20 for a, b in zip(here, spot)) for k in range(21)]
        near.append(min(distance(point, ELITE) for point in way))
        legs.append(spot)
        self.minimap.position = way[-1]
        return ['arrive']

    def link(self, kind, takeoff, landing):
        self.minimap.position = tuple(landing)[:2]
        return 'over'

    monkeypatch.setattr(control.MapControl, '_goto', walk)
    monkeypatch.setattr(control.MapControl, 'nav_link', link)
    main = _DummyNav()
    main.joystick, main.NAV_FLY, main.map_mount = Stick(), False, False
    main.device = SimpleNamespace(
        image=np.zeros((720, 1280, 3), np.uint8), stuck_record_clear=lambda: None, click_record_clear=lambda: None,
        screenshot_interval_set=lambda *args: None)
    main.nav_learn = lambda: None
    main.minimap.plane, main.minimap.position = 101000, start
    keep = KeepOff(ELITE, metres, metres + 3., or_land=False)
    path = main.nav_plan(start, ELITE, radius=3., heights=None).points
    corners = [Waypoint(tuple(point)) for point in path[:-1]]
    end = Waypoint(ELITE, threshold=metres, height=HEIGHT, keep_off=keep)
    assert main.goto(*corners, end)[-1] == 'arrive' and main.nav_keep_off is None
    assert min(near) >= min(metres, distance(start, ELITE)) - 1. and len(legs) >= 1
    assert distance(main.minimap.position, ELITE) <= metres + .1
    # The same way without it
    near.clear()
    main.minimap.position = start
    main.goto(*corners, Waypoint(ELITE, threshold=metres, height=HEIGHT))
    assert min(near) <= 14.1 or not corners
