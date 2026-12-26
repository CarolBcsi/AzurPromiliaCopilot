import math
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from tasks.kibo.kibo import KiboCatch
from tasks.kibo.walk_limit import ON_FOOT, Pace, WalkLimit, WalkLimitMixin
from tasks.map.route.planner import RouteStop
from tasks.map.route.walk import WalkPath, load_walk
from tasks.map.world import world
from tests.map.test_flight_nav import _DummyNav


def walk(limit, positions, frame=.5, start=0., **kwargs):
    """The seconds walked until the limit says stop, None if it does not"""
    for k, position in enumerate(positions):
        reason = limit.step(position, now=start + k * frame, **kwargs)
        if reason:
            return k * frame, reason
    return None


def line(a, b, speed, frame=.5):
    steps = max(int(math.dist(a, b) / speed / frame), 1)
    return [(a[0] + (b[0] - a[0]) * k / steps, a[1] + (b[1] - a[1]) * k / steps) for k in range(steps + 1)]


class TestWalkLimit:
    def test_walk_that_arrives(self):
        assert walk(WalkLimit([(120., 0.)], ON_FOOT), line((0., 0.), (120., 0.), 5.)) is None

    def test_stuck_near_the_stop(self):
        # 笑面蝠 of 12-23: 12 m from the stop for 80 s, one detour after the other
        way = line((100., 0.), (12., 0.), 6.) + [(12. + k % 3, 0.) for k in range(200)]
        seconds, reason = walk(WalkLimit([(0., 0.)], ON_FOOT), way)
        assert 20 < seconds < 30 and reason

    def test_standing_still(self):
        seconds, reason = walk(WalkLimit([(300., 0.)], ON_FOOT), [(0., 0.)] * 200)
        assert seconds == 15.5 and reason == 'no nearer than 300 m in 16 s'

    def test_slow_all_the_way(self):
        # Always a bit nearer, three times as slow as planned (夏露露村, 257 s)
        seconds, reason = walk(WalkLimit([(120., 0.)], ON_FOOT), line((0., 0.), (120., 0.), 1.5))
        assert seconds == pytest.approx(30.5) and reason == '30 s for a way of 20 s'

    def test_round_a_lake(self):
        """The way leads away from the stop first: nearer is measured along the points"""
        points = [(0., 150.), (100., 150.), (100., 0.)]
        way = line((0., 0.), points[0], 5.) + line(points[0], points[1], 5.) + line(points[1], points[2], 5.)
        assert walk(WalkLimit(points, ON_FOOT), way) is None

    def test_slow_host(self):
        """Standing: it takes a number of frames, not a few slow ones. The planned seconds are on the clock"""
        for frame, seconds in ((.5, 15.5), (2., 32.), (4., 64.)):
            assert walk(WalkLimit([(300., 0.)], ON_FOOT), [(0., 0.)] * 50, frame=frame)[0] == seconds
        seconds, reason = walk(WalkLimit([(120., 0.)], ON_FOOT), [(0., 0.)] * 50, frame=4.)
        assert seconds == 32. and reason == '32 s for a way of 20 s'

    @pytest.mark.parametrize('blind', [0, 6])
    def test_awake_somewhere_else(self, blind):
        """Dead after 60 m of the way, awake at a landing 233 m off: planned anew, also if the position comes later"""
        limit = WalkLimit([(50., 40.), (100., 0.)], ON_FOOT)
        assert walk(limit, line((0., 0.), (50., 40.), 5.)) is None
        way = [None] * blind + line((333., 0.), (100., 0.), 5.)
        assert walk(limit, way, start=60.) is None
        assert limit.planned == pytest.approx(233 / 6, abs=1)

    def test_jump(self):
        """Elsewhere from one look to the next"""
        limit = WalkLimit([(100., 0.)], ON_FOOT)
        assert walk(limit, line((0., 0.), (50., 0.), 5.) + line((-200., 0.), (100., 0.), 5.)) is None

    def test_a_fight_does_not_count(self):
        limit = WalkLimit([(120., 0.)], ON_FOOT)
        assert walk(limit, line((0., 0.), (60., 0.), 5.)) is None
        assert walk(limit, line((50., 0.), (120., 0.), 5.), start=300.) is None

    def test_in_the_air(self):
        # Climbing on the spot, then over the lake
        points, pace = [(0., 150.), (100., 150.), (100., 0.)], Pace(fly=6.5)
        way = [(0., 0.)] * 36 + line((0., 0.), (100., 0.), 7.)
        limit = WalkLimit(points, pace)
        assert walk(limit, way, flying=True) is None
        # Down again beside the stop, the points of the ground are behind
        assert walk(limit, line((95., 0.), (100., 0.), 5.), start=25.) is None
        assert limit.way_left((95., 0.), whole=True) == pytest.approx((5., 5.))

    @pytest.mark.parametrize('when', [2, 12, 25, 40])
    @pytest.mark.parametrize('gap', [2.6, 3.5])
    def test_one_slow_frame_while_running(self, when, gap):
        """One picture that took 2.6 s on a way 2.5 times as long as the straight line: the points still count"""
        points = [(0., 100.), (100., 100.), (100., 0.)]
        way = [p for a, b in zip([(0., 0.)] + points, points) for p in line(a, b, 5.5, frame=.1)]
        limit, now, frame = WalkLimit(points, ON_FOOT), 0., 0
        while round(now / .1) < len(way):
            assert limit.step(way[round(now / .1)], now=now) == ''
            now, frame = now + (gap if frame == when else .5), frame + 1
        assert limit.planned == pytest.approx(300 / 6) and limit.new_ways == 0

    def test_blind_on_a_long_way_round(self):
        points = [(0., 100.), (100., 100.), (100., 0.)]
        way = [p for a, b in zip([(0., 0.)] + points, points) for p in line(a, b, 5.5)]
        for k in range(0, len(way) - 6, 5):
            limit = WalkLimit(points, ON_FOOT)
            assert walk(limit, way[:k] + [None] * 6 + way[k + 6:]) is None

    def test_long_legs(self):
        """The next leg is seen from the end of this one, however long this one is"""
        points = [(300., 0.), (300., 300.)]
        limit = WalkLimit(points, ON_FOOT)
        assert walk(limit, line((0., 0.), points[0], 5.) + line(points[0], points[1], 5.)) is None
        assert limit.leg == 1 and limit.new_ways == 0

    def test_sharp_turn_back(self):
        """The end is near the start, with the turn 80 m off"""
        points = [(0., 80.), (20., 0.)]
        limit = WalkLimit(points, ON_FOOT)
        way = [(x + 3 * (k % 2), y) for k, (x, y) in
               enumerate(line((0., 0.), points[0], 5.) + line(points[0], points[1], 5.))]
        assert walk(limit, way) is None

    def test_circles_come_to_an_end(self):
        way = [(60 * math.cos(k / 24), 60 * math.sin(k / 24)) for k in range(2000)]
        seconds, _ = walk(WalkLimit([(300., 0.)], ON_FOOT), way)
        assert seconds < 300

    def test_position_not_known(self):
        assert walk(WalkLimit([(50., 0.)], ON_FOOT), [None] * 200) is None

    @pytest.mark.parametrize('frame, frames, reason', [
        (1., 16, 'no nearer than 180 m in 16 s'),
        (4., 12, '48 s for a way of 30 s'),
    ])
    def test_identical_replans_do_not_extend_deadline(self, frame, frames, reason):
        start, via, stop = (0., 0.), (0., 60.), (120., 60.)
        limit = WalkLimit([stop], ON_FOOT)
        limit.replan(start, [via, stop], ground_only=True)
        assert limit.step(start, now=0.) == ''
        for k in range(1, frames + 1):
            limit.replan(start, [via, stop], ground_only=True)
            assert limit.step(start, now=k * frame) == ('' if k < frames else reason)
            assert limit.planned == 30. and limit.clock == k * frame

    def test_fly_capable_ground_detour_uses_ground_budget(self):
        start, points = (0., 0.), [(0., 150.), (100., 150.), (100., 0.)]
        pace = Pace(fly=6.5)
        limit = WalkLimit(points, pace)
        assert limit.step(start, now=0.) == ''
        assert limit.planned == pace.air(100.)
        limit.replan(start, points, ground_only=True)
        assert limit.planned == pytest.approx(400 / pace.ground)
        way = [p for a, b in zip([start] + points, points) for p in line(a, b, 5.)]
        assert walk(limit, way) is None

    def test_ground_switch_preserves_elapsed_clock(self):
        start, points = (0., 0.), [(0., 150.), (100., 150.), (100., 0.)]
        pace = Pace(fly=6.5)
        limit = WalkLimit(points, pace)
        first_leg = line(start, (0., 150.), 5.)
        assert walk(limit, first_leg) is None
        elapsed = limit.clock
        assert elapsed == pytest.approx(30.)
        # Same remaining suffix switches from aerial estimate to ground-only after 30 s elapsed.
        rest = [(100., 150.), (100., 0.)]
        limit.replan((0., 150.), rest, ground_only=True)
        assert limit.planned == pytest.approx(elapsed / 1.5 + 250 / pace.ground)
        way = line((0., 150.), (100., 150.), 4.5) + line((100., 150.), (100., 0.), 4.5)
        assert walk(limit, way[1:], start=limit.last + .5) is None

    @pytest.mark.parametrize('flying', [False, True])
    def test_replan_after_combat_or_landing(self, flying):
        stop = (120., 0.)
        limit = WalkLimit([(60., 0.), stop], ON_FOOT)
        assert walk(limit, line((0., 0.), (30., 0.), 5.), flying=flying) is None
        here = (30., 80.)
        points = [stop] if flying else [(120., 80.), stop]
        limit.replan(here, points, ground_only=True)
        assert limit.clock == limit.walked == 6.
        assert limit.way == [here, *points] and limit.leg == 0
        assert limit.left == ([math.dist(here, stop), 0.] if flying else [170., 80., 0.])
        way = [p for a, b in zip([here] + points, points) for p in line(a, b, 5.)]
        assert walk(limit, way, start=300.) is None
        assert limit.new_ways == 0


class GroundWalk(WalkLimitMixin, _DummyNav):
    """Run goto() and its ground plans without a mount."""
    _special_armed = True

    def __init__(self, start, points):
        super().__init__()
        self.minimap.position = start
        self.joystick = nullcontext()
        self.NAV_FLY = self.map_mount = False
        self.nav_learn = lambda: None
        self._walk_limit = WalkLimit(points, Pace(fly=6.5))


def test_fly_fallback_expanded_to_ground_path():
    # 森彩灵蝶: fly_fallback has no via points. The mesh takes her 433 m round the mountain.
    start, stop = (-407.64, 369.07), (-301.52, 167.34)
    task = GroundWalk(start, [stop])
    task.nav_walk = lambda plane=None: load_walk(100000)
    limit = task._walk_limit
    assert limit.step(start, now=0.) == ''

    def move(waypoint, end, motion):
        if task.minimap.position == start:
            assert len(limit.way) == 52 and limit.left[0] == pytest.approx(433., abs=1.)
            assert limit.way[1] == waypoint.position
        way = line(task.minimap.position, waypoint.position, 5.)
        assert walk(limit, way[1:], start=limit.last + .5) is None
        task.minimap.position = waypoint.position
        return ['arrive']

    task._goto = move
    assert task.goto(stop) == ['arrive']
    assert task.minimap.position == stop and limit.new_ways == 0


def test_inner_via_keep_outer_tail():
    start, inner, outer, stop = (0., 0.), (0., 30.), (40., 30.), (60., 30.)
    task = GroundWalk(start, [outer, stop])
    task.nav_plan = lambda a, b, **kwargs: WalkPath([inner, b] if a == start else [b], 'mesh')
    plans = []

    def move(waypoint, end, motion):
        plans.append(task._walk_limit.way)
        task.minimap.position = waypoint.position
        return ['arrive']

    task._goto = move
    assert task.goto(outer, stop) == ['arrive', 'arrive']
    assert plans == [[start, inner, outer, stop]] * 2 + [[outer, stop]]


def test_obstacle_replan_updates_remaining_path():
    start, here, via, stop = (0., 0.), (30., 0.), (30., 100.), (120., 0.)
    task = GroundWalk(start, [stop])
    limit = task._walk_limit
    task.nav_plan = lambda a, b, **kwargs: WalkPath([b] if a == start else [via, b], 'mesh')
    task.nav_back_off = lambda heading: 1.
    task.nav_block = lambda *args, **kwargs: None
    task.is_locked_on = lambda image: False

    def move(waypoint, end, motion):
        if task.minimap.position == start:
            assert walk(limit, line(start, here, 5.) + [here] * 26) is None
            task.minimap.position = here
            return ['stuck']
        if task.minimap.position == here:
            assert waypoint.position == via
            assert limit.way == [here, via, stop] and limit.clock == 19.
            assert walk(limit, [here] * 8, start=19.5) is None
        task.minimap.position = waypoint.position
        return ['arrive']

    task._goto = move
    assert task.goto(stop) == ['arrive']
    assert task.nav_stats['replan'] == 1


class Walk(KiboCatch):
    """The real route_walk() and kibo_goto(), goto() asks the interrupts as the walk does"""
    def __init__(self, monkeypatch, meets=False):
        self.minimap = SimpleNamespace(plane=101000, position=(0., 0.), observer=None)
        self.now, self.meets, self.met = 1000., meets, 0
        self.nav_fly_has_stamina = None
        monkeypatch.setattr('tasks.kibo.walk_limit.time', SimpleNamespace(time=lambda: self.now))
        monkeypatch.setattr(world.World, 'nav_interrupts', lambda s: [s.is_met])

    def is_met(self):
        return self.meets and not self._walk_inner and self.now > 1005

    def handle_met(self):
        # Something on the way: a walk of its own that stands for long
        self.meets, self._walk_inner = False, True
        assert self.is_walk_over not in self.nav_interrupts()
        self.met = self.route_walk((), RouteStop(position=(9., 9.), kind='goto'))
        self._walk_inner = False
        return True

    _walk_inner = False

    def world_interrupts(self):
        return []

    def world_hud_interrupts(self):
        return [(self.is_met, self.handle_met)]

    def world_goto(self, plane, position, **kwargs):
        return self.route_walk((), RouteStop(position=position, kind='goto')) == 'arrive'

    def _is_low_ceiling_pocket(self, waypoint):
        return False

    def route_detour(self, target, side):
        pass

    def goto(self, *waypoints):
        for _ in range(100):
            self.now += .5
            result = self.nav_interrupted()
            if result:
                return [result]
        return ['arrive'] * len(waypoints)


def test_walk_given_up(monkeypatch):
    task = Walk(monkeypatch)
    assert task.kibo_goto(101000, (100., 0.)) is False
    assert task.walk_given_up == 'no nearer than 100 m in 16 s'
    # The walks of other tasks are as they were
    assert task.world_goto(101000, (100., 0.)) is True


def test_what_is_met_on_the_way_has_no_limit(monkeypatch):
    task = Walk(monkeypatch, meets=True)
    assert task.kibo_goto(101000, (100., 0.)) is False
    assert task.met == 'arrive' and task.walk_given_up


def test_nested_walk_does_not_replace_outer_plan(monkeypatch):
    task = Walk(monkeypatch)
    stop, other = (100., 0.), (9., 9.)
    outer = task._walk_limit = WalkLimit([stop], ON_FOOT)
    assert outer.step(task.minimap.position, now=0.) == ''

    def nested(*waypoints):
        assert task._walk_limit is None
        task.nav_path_planned(task.minimap.position, [other])
        return ['arrive'] * len(waypoints)

    task.goto = nested
    assert task.route_walk((), RouteStop(position=other, kind='goto')) == 'arrive'
    # A step aside between two attempts at the outer walk
    task.nav_path_planned(task.minimap.position, [other])
    # Riding to a temporary dismount point while the outer walk is armed
    task._special_armed = True
    task.nav_path_planned(task.minimap.position, [other])
    assert task._walk_limit is outer and outer.way == [(0., 0.), stop]


@pytest.mark.parametrize('pace', [Pace(fly=6.5), ON_FOOT])
def test_airborne_replan_keeps_air_budget(pace):
    start, stop = (0., 0.), (100., 0.)
    detour = [(0., 150.), (100., 150.), stop]
    task = GroundWalk(start, [stop])
    task._walk_limit = WalkLimit([stop], pace)
    task.nav_flying = True
    assert task._walk_limit.step(start, flying=True, now=0.) == ''
    task.nav_path_planned(start, detour)
    assert task._walk_limit.ground_only is False
    assert task._walk_limit.planned == pytest.approx(pace.air(100.))
