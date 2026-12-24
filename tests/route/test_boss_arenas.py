"""
Ways round the fights of the open-world bosses (tasks/map/route/walk.py: plan, arenas_on). 12-24 07:37 and 14:36: the
way to chest 9302201 went 3.4 m past 炎鬃霸主 Lv.70, and the unseen wall round its fight stopped her at 29.8 m.
"""
import math
from types import SimpleNamespace

import numpy as np
import pytest

from tasks.map.route import extra
from tasks.map.route.planner import route_points
from tasks.map.route.roads import RoadRoute
from tasks.map.route.walk import ARENA_MARGIN, LAND, OBSTACLE, WATER, WalkGrid, load_walk

BOSS, REACH = (551.7, 115.1), 30.
CHEST = (504.0, 105.7)


def nearest(points, here, boss):
    """The nearest the way comes to the boss, a point every metre or less"""
    out = []
    for point in points:
        steps = max(int(math.dist(here[:2], point[:2])), 1)
        out += [math.dist((here[0] + (point[0] - here[0]) * k / steps, here[1] + (point[1] - here[1]) * k / steps),
                          boss) for k in range(steps + 1)]
        here = point
    return min(out)


def test_every_boss_has_its_fight():
    assert (*BOSS, REACH) in extra.boss_arenas(101000)
    assert [len(extra.boss_arenas(plane)) for plane in (100000, 101000, 0)] == [15, 12, 0]
    assert all(20 <= radius <= 32 for plane in (100000, 101000) for _, _, radius in extra.boss_arenas(plane))


@pytest.mark.parametrize('start', [(640.98, 80.76), (709.2, 310.3)])
def test_the_chest_beside_the_lv70_boss(start):
    # From the landing of 终战之痕·星脉节点, and from the stop before it of 12-23
    walk = load_walk(101000)
    before, plan = walk.way(start, CHEST, radius=2.2), walk.plan(start, CHEST, radius=2.2)
    assert nearest(before.points, start, BOSS) < REACH + ARENA_MARGIN - 2.
    assert plan.ok and math.dist(plan.points[-1], CHEST) <= 2.2
    assert nearest(plan.points, start, BOSS) > REACH + 2.
    # 192 m and 26 more, 408 m and 5 less
    assert walk.length(start, plan.points) < walk.length(start, before.points) + 40.


def test_a_way_that_meets_no_boss_stays_as_it_was():
    walk = load_walk(101000)
    a, b = (207.6, 821.8), (72.8, 796.1)
    assert walk.plan(a, b, radius=2.2) == walk.way(a, b, radius=2.2)


@pytest.fixture
def meadow(monkeypatch):
    """160 x 160 m of open ground with a boss in the middle"""
    monkeypatch.setattr(extra, 'boss_arenas', lambda plane: ((80., 80., 20.),))
    grid = WalkGrid(np.full((80, 80), LAND, np.uint8), cell=2., origin=(0., 160.), plane=1)
    grid._mesh = False
    return grid


def test_round_the_boss_on_open_ground(meadow):
    a, b = (20., 80.), (140., 80.)
    assert meadow.way(a, b).status == 'straight'
    plan = meadow.plan(a, b)
    assert plan.ok and nearest(plan.points, a, (80., 80.)) > 20. + ARENA_MARGIN - 2.
    assert (meadow.classes == LAND).all() and meadow.plan(a, (20., 20.)).status == 'straight'


def test_to_the_boss_itself_and_away_from_it(meadow):
    boss = (80., 80.)
    assert meadow.plan((20., 80.), boss).status == 'straight'
    assert meadow.plan((78., 80.), (140., 80.)).status == 'straight'
    # A node 15 m from it on the far side: no nearer to the boss than the node is
    node = (95., 80.)
    plan = meadow.plan((20., 80.), node)
    assert plan.points[-1] == node and 12. < nearest(plan.points, (20., 80.), boss) <= 15.


def test_no_way_round_goes_through(meadow):
    # A pass 40 m wide: a flight goes over it, she on foot takes it as before
    meadow.classes = meadow.classes.copy()
    meadow.classes[:30] = OBSTACLE
    meadow.classes[50:] = OBSTACLE
    meadow._cost = None
    a, b = (20., 80.), (140., 80.)
    assert meadow.plan(a, b) == meadow.way(a, b) and meadow.arenas_on(a, meadow.plan(a, b).points)


def test_a_road_through_the_fight_is_not_taken(meadow):
    a, b = (20., 80.), (140., 80.)
    for x, z, taken in ((80., 80., False), (80., 40., True)):
        road = RoadRoute(points=[(x, z), b], cost=1., road=1., ends=(0., 0.))
        found = route_points(meadow, SimpleNamespace(route=lambda *_a, way=road: way), a, b)
        assert (found is road) == taken and found.points[-1] == b
        assert nearest(found.points, a, (80., 80.)) > 20.


def test_a_road_through_the_fight_is_better_than_no_way_round(meadow):
    meadow.classes = meadow.classes.copy()
    meadow.classes[:30] = OBSTACLE
    meadow.classes[50:] = OBSTACLE
    meadow._cost = None
    a, b = (20., 80.), (140., 80.)
    road = RoadRoute(points=[(80., 80.), b], cost=1., road=1., ends=(0., 0.))
    assert route_points(meadow, SimpleNamespace(route=lambda *_a: road), a, b) is road


def test_no_swim_to_get_round(meadow):
    # Land up to 10 m north of the way, water beyond it, a wall south of it
    meadow.classes = meadow.classes.copy()
    meadow.classes[:35] = WATER
    meadow.classes[45:] = OBSTACLE
    meadow._cost = None
    a, b = (20., 80.), (140., 80.)
    assert meadow._without([(80., 80., 25.)]).way(a, b).ok
    assert meadow.plan(a, b) == meadow.way(a, b)
