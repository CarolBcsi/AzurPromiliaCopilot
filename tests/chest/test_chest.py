from alasio.testing.screenshot import image

from tasks.chest.chest import Chest, chest_row, cut_plan, node_heights, reachable
from tasks.chest.indicator import chest_indicators
from tasks.map.keywords import Teleport
from tasks.map.route.planner import RouteLeg, RoutePlan, RouteStop
from tasks.map.route.target import select_targets

ACTIVATED = [Teleport.find(i) for i in (1000001, 1000002, 1000004, 1000011, 1000013)]


class TestChestRow:
    @image('chest/row.webp')
    def test_row(self, main: Chest):
        # At the iron chest 401157 of 灰石遗迹: the interaction row 宝箱
        row = chest_row(main.chest_rows())
        assert row is not None
        x1, y1, x2, y2 = row.button
        assert 780 <= x1 and x2 <= 840 and 345 <= y1 and y2 <= 385

    @image('chest/opened.webp')
    def test_opened(self, main: Chest):
        # Right after the tap: the row is gone, the items show on the left (精致的贝壳 x2)
        assert chest_row(main.chest_rows()) is None

    @image('chest/above.webp')
    def test_out_of_reach(self, main: Chest):
        # The gold chest 401152 is 4 m away up on the boathouse: an indicator, no row
        assert chest_row(main.chest_rows()) is None
        indicator = chest_indicators(main)[0]
        assert indicator.distance == 4
        assert indicator.distance <= main.CHEST_NEAR

    @image('base/world_day.webp')
    def test_no_row(self, main: Chest):
        assert chest_row(main.chest_rows()) is None


class TestTargets:
    def test_heights(self):
        heights = node_heights(100000)
        # 狼嚎平原·星脉节点 stands at 137.3 m, 灰石遗迹·简易节点 at 105.6 m
        assert abs(heights[1000001] - 137.3) < 0.5
        assert abs(heights[1000011] - 105.6) < 0.5

    def test_reachable(self):
        heights = node_heights(100000)
        chests = {t.object_id: t for t in select_targets(100000, categories=['chest'])}
        # The iron chest next to 灰石遗迹 is at the height of its node, the gold one on the cliff of 缘岩山地 114 m
        # above the landing is left for later
        assert reachable(chests[401157], ACTIVATED, heights)
        assert not reachable(chests[400359], ACTIVATED, heights)

    def test_cut_plan(self):
        def leg(count, length):
            stops = [RouteStop(position=(i, 0), kind='chest', target=object()) for i in range(count)]
            return RouteLeg(teleport=ACTIVATED[0], stops=stops, length=length)
        plan = RoutePlan(plane=100000, legs=[leg(1, 500), leg(3, 300), leg(2, 100)], unreachable=[])
        cut = cut_plan(plan, 4)
        # The legs with the most chests per metre first: 2 in 100 m, then 3 in 300 m
        assert [len(leg.targets) for leg in cut.legs] == [2, 3]
