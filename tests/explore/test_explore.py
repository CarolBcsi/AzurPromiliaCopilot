"""
Explore on stubs: the order of the nodes on the real walk grid, the flow of a node with the device-facing steps
answering as told.
"""
import math

from alasio.base.timer import Timer
from alasio.testing.screenshot import image

from tasks.explore.explore import (
    ACTIVATED, ALREADY, FAILED, STORY, STUCK, Explore, ExploreWays, explore_nodes)
from tasks.map.keywords import Teleport

# Activated on this account (2026-12-03): 狼嚎平原, 倚风林地, 缘岩山地 (star), 灰石遗迹, 沐风小径 (simple)
ACTIVATED_IDS = (1000001, 1000002, 1000004, 1000011, 1000013)
NORTH_IDS = (1000005, 1000015, 1000016, 1000017)


def teleports(ids):
    return [Teleport.find(i) for i in ids]


class Script:
    """Stubs of the device-facing steps of Explore, recording the calls"""

    def __init__(self, explore, activated=ACTIVATED_IDS, walks=None, story_on=(), activates=(), missed=(), unread=()):
        self.calls = []
        # Ids whose icon is missed on the first check, ids the big map cannot be read for
        self.missed = set(missed)
        self.unread = set(unread)
        # Ids activated now, ids a walk arrives at (all if None), walks that run into a story, ids the tap activates
        self.activated = set(activated)
        self.walks = walks
        self.story_on = set(story_on)
        self.activates = set(activates)
        explore.teleport_locked = set()
        explore.teleport_activated = self.teleport_activated
        explore.world_goto = self.world_goto
        explore.explore_activate = self.explore_activate
        explore.explore_beacon_walk = self.beacon_walk
        # A map is read unless every check of it came back unread
        explore.bigmap_readable = self.readable
        self.explore = explore

    def teleport_activated(self, teleport, centre=None):
        self.calls.append(('check', teleport.id))
        if teleport.id in self.missed:
            # Not drawn once: not locked yet
            self.missed.discard(teleport.id)
            return False
        if teleport.id in self.activated:
            # Readable once activated: the fog around a node lifts
            self.explore.teleport_locked.discard(teleport)
            return True
        if teleport.id in self.unread:
            return None
        self.explore.teleport_locked.add(teleport)
        return False

    def world_goto(self, plane, position, threshold=None, height=None):
        node = min(explore_nodes(plane), key=lambda t: math.dist(t.position, position))
        self.calls.append(('goto', node.id))
        if node.id in self.story_on:
            self.explore.explore_story = True
        return self.walks is None or node.id in self.walks

    def readable(self, plane):
        return not (self.unread and {t.id for t in explore_nodes(plane)} <= self.unread)

    def beacon_walk(self, node):
        self.calls.append(('beacon', node.id))
        return self.walks is None or node.id in self.walks

    def explore_activate(self, node):
        self.calls.append(('activate', node.id))
        if node.id in self.activates:
            self.activated.add(node.id)
        return True


class TestNodes:
    def test_nodes(self):
        nodes = {t.id for t in explore_nodes(100000)}
        # 5 星脉节点 and 7 简易节点, and the nodes 夏露露村 / 弗利斯城邦 that land on other maps; not the tower
        # 日渡塔遗迹 (a challenge behind a quest step), not the scene gates
        assert len(nodes) == 14
        assert 100101 not in nodes and 1004004 not in nodes
        assert {1000003, 1000017, 1000100, 1000101} <= nodes
        assert len(explore_nodes(101000)) == 13

    def test_order(self):
        ways = ExploreWays(100000)
        # The nodes of 新芽山谷 itself, the ones landing on other maps are activated on this account
        todo = [t for t in explore_nodes(100000) if t.id not in ACTIVATED_IDS + (1000100, 1000101)]
        first = ways.next_node(todo, teleports(ACTIVATED_IDS))
        # Experience per minute: the 星脉节点 雾叶密林 (70, 531 m from 灰石遗迹) before the 简易节点 风障山坞 and
        # 残迹深涧 (15, 164 m and 237 m)
        assert first.id == 1000003
        simple = [t for t in todo if t.kind == 'simple_node']
        assert ways.next_node(simple, teleports(ACTIVATED_IDS)).id in (1000012, 1000014)
        # The north is more than 700 m from every activated landing
        assert ways.next_node(teleports(NORTH_IDS), teleports(ACTIVATED_IDS)) is None
        # With 雾叶密林 activated, 帝那图姆 comes within reach
        node = ways.next_node(teleports(NORTH_IDS), teleports(ACTIVATED_IDS + (1000003,)))
        assert node is not None and node.id == 1000016

    def test_value(self):
        from tasks.explore.explore import explore_value
        star, simple = Teleport.find(1000003), Teleport.find(1000012)
        # 70 for a star node, 15 for a simple node; per minute of 30 s at the node plus the walk at 6 m/s
        assert abs(explore_value(star, 0) - 140.) < 1e-6
        assert abs(explore_value(simple, 360) - 15 / 1.5) < 1e-6


class TestExplore:
    @image('base/world_day.webp')
    def test_plane(self, main: Explore):
        # Every walk arrives and every tap activates: the chain goes through the fog, the north last
        locked = [t.id for t in explore_nodes(100000) if t.id not in ACTIVATED_IDS]
        script = Script(main, activates=locked)
        results = main.explore_plane(100000, Timer(600).start())
        assert {t.id for t, r in results.items() if r == ALREADY} == set(ACTIVATED_IDS)
        assert {t.id for t, r in results.items() if r == ACTIVATED} == set(locked)
        gotos = [c[1] for c in script.calls if c[0] == 'goto']
        assert gotos.index(1000003) < gotos.index(1000016)
        assert not main.teleport_locked

    @image('base/world_day.webp')
    def test_results(self, main: Explore):
        # 残迹深涧 walk stuck, 风障山坞 story on the way, 雾叶密林 arrived but not activated
        Script(main, walks={1000003}, story_on={1000014})
        results = {t.id: r for t, r in main.explore_plane(100000, Timer(600).start()).items()}
        assert results[1000012] == STUCK and results[1000014] == STORY and results[1000003] == FAILED
        # Then the farther ones (EXPLORE_FAR_WALK), one attempt each: 帝那图姆 from 雾叶密林's landing
        assert results[1000016] == STUCK
        assert {1000003, 1000012, 1000014} <= {t.id for t in main.teleport_locked}

    @image('base/world_day.webp')
    def test_deadline(self, main: Explore):
        script = Script(main)
        results = main.explore_plane(100000, Timer(0).start())
        assert not [c for c in script.calls if c[0] == 'goto']
        assert all(r == ALREADY for r in results.values())

    @image('base/world_day.webp')
    def test_scan(self, main: Explore):
        # 沐风小径 missed once and found the second time: activated, a landing, not walked to
        script = Script(main, missed={1000013})
        results = {t.id: r for t, r in main.explore_plane(100000, Timer(600).start()).items()}
        assert results[1000013] == ALREADY
        assert [c for c in script.calls if c == ('check', 1000013)] == [('check', 1000013)] * 2
        assert ('goto', 1000013) not in script.calls
        # A map that cannot be read (all fog): two checks, then its nodes count as not activated; no landing,
        # nothing walked
        main.explore_activated.clear()
        script = Script(main, activated=(), unread={t.id for t in explore_nodes(100000)})
        assert main.explore_plane(100000, Timer(600).start()) == {}
        assert len(script.calls) == 2
        assert {t.id for t in explore_nodes(100000)} <= {t.id for t in main.teleport_locked}

    @image('base/world_day.webp')
    def test_into_another_map(self, main: Explore):
        # 弗利斯城邦 with its map readable and nothing activated in it: the node 弗利斯城邦 of 新芽山谷 is the landing,
        # 丰饶谷地 125 m from it comes first
        script = Script(main, activated=ACTIVATED_IDS + (1000101,), walks={1010014}, activates={1010014})
        main.explore_plane(100000, Timer(600).start())
        script.calls.clear()
        results = {t.id: r for t, r in main.explore_plane(101000, Timer(600).start()).items()}
        gotos = [c[1] for c in script.calls if c[0] == 'goto']
        assert gotos[0] == 1010014 and results[1010014] == ACTIVATED
        assert Teleport.find(1010014) in main.explore_activated

    @image('base/world_day.webp')
    def test_never_explored(self, main: Explore):
        # 弗利斯城邦 at 探索度 lv0 (live 12-03): its big map all fog. Only its 星脉节点 are drawn there to be tracked,
        # they are walked to by the marker; the first one activated opens its region, the rest is for the next run
        inside = {t.id for t in explore_nodes(101000)}
        stars = {t.id for t in explore_nodes(101000) if t.kind == 'star_node'}
        script = Script(main, activated=ACTIVATED_IDS + (1000101,), unread=inside, activates=stars)
        main.explore_plane(100000, Timer(600).start())
        script.calls.clear()
        results = {t.id: r for t, r in main.explore_plane(101000, Timer(600).start()).items()}
        beacons = [c[1] for c in script.calls if c[0] == 'beacon']
        assert not [c for c in script.calls if c[0] == 'goto']
        # 弗利斯城·星脉节点 first: 70 for 817 m from the landing of 弗利斯城邦 (EXPLORE_FOG_WALK)
        assert beacons == [1010003] and results == {1010003: ACTIVATED}
        assert inside - {1010003} <= {t.id for t in main.teleport_locked}


class TestBeacon:
    @image('map/track/tracked.webp')
    def test_beacon_fix(self, main: Explore):
        # 雾叶密林·星脉节点 tracked from the landing of 灰石遗迹: "296m", 3D (the node is 60 m higher, 290 m on the map)
        # With the camera bearing that puts the node where its marker is, the fix lands near the landing
        from tasks.map.control.waypoint import GotoController
        node, landing = Teleport.find(1000003), Teleport.find(1000011).landing
        bearing = math.degrees(math.atan2(node.position[0] - landing[0], node.position[1] - landing[1]))
        offset = math.degrees(math.atan2(226.5 - 640, 640 / math.tan(math.radians(35))))
        main.minimap.result.camera = bearing - offset - GotoController.CONE_OFFSET
        assert main.nav_beacon_fix() is None
        main.explore_beacon = node
        fix = main.nav_beacon_fix()
        assert fix is not None and math.dist(fix, landing) < 10
        main.explore_beacon = None

    @image('base/world_day.webp')
    def test_known_locked_fog(self, main: Explore):
        # Every node of 弗利斯城邦 in the record since the last run (live 12-03 20:00): none checked, the map is
        # looked at once; all fog, so its 星脉节点 by the marker, not a walk on the minimap
        inside = {t.id for t in explore_nodes(101000)}
        script = Script(main, activated=ACTIVATED_IDS + (1000101,), unread=inside)
        main.explore_plane(100000, Timer(600).start())
        main.teleport_locked |= {Teleport.find(i) for i in inside}
        script.calls.clear()
        main.explore_plane(101000, Timer(600).start())
        # No walk on the minimap, no check before the first walk: the record said locked
        assert not [c for c in script.calls if c[0] == 'goto']
        assert script.calls[0] == ('beacon', 1010003)
        # 弗利斯城·星脉节点 not activated by the stub: the next ones within EXPLORE_FOG_WALK, by value, 丰饶谷地 too
        beacons = [c[1] for c in script.calls if c[0] == 'beacon']
        assert beacons[:2] == [1010003, 1010002] and 1010014 in beacons

    @image('base/world_day.webp')
    def test_beacon_height(self, main: Explore):
        # From 丰饶谷地 (326.6 m) to 融冬湖·星脉节点 (241.2 m): 85 m below at the start, the player's height goes to
        # the node's as the distance shrinks
        main.explore_beacon_heights = (241.2, 326.6, None)
        assert abs(main.explore_beacon_height(600) + 85.4) < 0.1
        assert abs(main.explore_beacon_height(300) + 42.7) < 0.1
        assert abs(main.explore_beacon_height(0)) < 0.1
        main.explore_beacon_heights = None
        assert main.explore_beacon_height(300) == 0.

    def test_beacon_node(self):
        from tasks.explore.explore import Explore as ExploreTask
        star = Teleport.find(1010003)
        # 弗利斯城·星脉节点 is not drawn while its area is fog (fog_hidden): the nearest node drawn there is tracked
        assert star.fog_hidden
        assert ExploreTask.explore_beacon_node(None, star).id == 1010007
        # A node drawn in the fog is its own beacon
        simple = Teleport.find(1010014)
        assert ExploreTask.explore_beacon_node(None, simple) is simple
