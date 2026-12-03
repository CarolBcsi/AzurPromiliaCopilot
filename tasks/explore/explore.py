"""
Explore: activate the teleport nodes (星脉节点 / 简易节点) this account has not reached yet. Every route task gets
more landings: the chests, gather nodes and kibo behind a locked node come within reach.

A node is activated in the world, not on the big map: walk to it from the nearest activated landing
(World.world_goto, fights on the way by FieldCombat), then
- a 星脉节点 (interaction 31 激活星脉节点, 6 m) shows that row: a tap activates it, its region of the map opens;
- a 简易节点 (interaction 180, no text, 15 m) activates as the character comes close [verify live].
The big map tells if it worked: the detail of the node shows 传送 instead of 追踪 (BigMap.teleport_activated).

日渡尘影·日渡塔遗迹 is not a node: its object (1500125) shows after a quest step and its interaction is 开始挑战,
a challenge. It is left out, as is anything that advances story or quests.

No story or quest on purpose: a story dialog on the way is closed by the standard handling and the node is given
up for this run; one attempt per node per run, within a time limit. Random chests met on the way are opened.
"""
import math
import time

from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer
from alasio.ext.cache import cached_property
from alasio.logger import logger

from module.base.button import ClickButton
from module.ocr.ocr import Ocr
from tasks.chest.chest import CHEST_ROWS, ChestOpen
from tasks.combat.field import FieldCombat
from tasks.map.bigmap.track import marker_position, tracked_marker
from tasks.map.control.waypoint import GotoController
from tasks.map.keywords import MapPlane, Teleport
from tasks.map.route.planner import RouteStop, route_points
from tasks.map.route.roads import OFFROAD, load_roads
from tasks.map.route.walk import load_walk

# Maps with walk grids
EXPLORE_PLANES = (100000, 101000)
# Kinds of teleports activated by going there
EXPLORE_KINDS = ('star_node', 'simple_node')
# Metres of walk (on and off the roads) from an activated landing to a node that is tried
EXPLORE_WALK = 700.
# The same on a map all fog, where the walk homes on the marker of the node: the first 星脉节点 of 弗利斯城邦 is 817 m
# from its landing on the navmesh grid (弗利斯城·星脉节点), every other one farther
EXPLORE_FOG_WALK = 1000.
# Metres from the node object that count as arrived, the row 激活星脉节点 shows within 6 m
EXPLORE_THRESHOLD = 3.
# Checks in a row the big map cannot be read in before a plane is given up
EXPLORE_UNREAD = 2
# Exploration experience of an activation, explore table: exploreType 1 星脉激活 70, 6 小型星脉激活 15. It raises
# the exploration level of the map (its rewards: 尤尼, crystals, flight at level 2); there is no 星识经验 in it, the
# player level comes from daily activity (600 per tier) and stamina (300 per run of 30)
EXPLORE_EXP = {'star_node': 70, 'simple_node': 15}
# Seconds of the teleport and the activation of a node, besides the walk
EXPLORE_NODE_SECONDS = 30
# Metres per second of a walk, a road metre; an off-road metre counts OFFROAD of them (Gather's leg_value)
WALK_SPEED = 6.

# Results of a node
ACTIVATED = 'activated'
ALREADY = 'already'
STUCK = 'stuck'
STORY = 'story'
FAILED = 'failed'
# Arrived and the row tapped, but the big map could not be read after it
UNVERIFIED = 'unverified'


def activate_row(results):
    """
    Args:
        results (list[BoxedResult]): OCR of the interaction rows

    Returns:
        ClickButton | None: The row 激活星脉节点
    """
    for result in results:
        if '激活' in result.ocr_text.replace(' ', ''):
            return ClickButton(result.box, name='ACTIVATE_ROW')
    return None


def explore_nodes(plane):
    """
    Returns:
        list[Teleport]: The nodes on a plane, the ones activated by going there. Some land on another plane: the
            node 弗利斯城邦 of 新芽山谷 (1000101) is the way into 弗利斯城邦, it is walked to on 新芽山谷
    """
    plane = MapPlane.find(plane)
    return [t for t in Teleport.instances.values()
            if t.kind in EXPLORE_KINDS and t.plane_id == plane.id and t.position and t.landing]


def explore_value(node, cost):
    """
    Args:
        node (Teleport):
        cost (float): The way to it in road metres, an off-road metre counts OFFROAD

    Returns:
        float: Exploration experience per minute of going there and activating it
    """
    minutes = (cost / WALK_SPEED + EXPLORE_NODE_SECONDS) / 60
    return EXPLORE_EXP.get(node.kind, 0) / minutes


class ExploreWays:
    """
    Ways from landings to nodes on the walk grid and the roads, each computed once
    """

    def __init__(self, plane):
        self.walk = load_walk(plane)
        self.roads = load_roads(plane) if self.walk is not None else None
        # (landing id, node id) -> (metres, cost)
        self.ways = {}

    def way(self, landing, node):
        """
        Returns:
            tuple[float, float]: Metres on and off the roads, and their cost in road metres (an off-road metre
                counts OFFROAD)
        """
        key = (landing.id, node.id)
        if key not in self.ways:
            route = route_points(self.walk, self.roads, landing.landing, node.position)
            self.ways[key] = (route.road + route.offroad, route.road + OFFROAD * route.offroad)
        return self.ways[key]

    def next_node(self, nodes, landings, limit=EXPLORE_WALK):
        """
        Args:
            nodes (list[Teleport]): Nodes to activate
            landings (list[Teleport]): Activated teleports of the plane
            limit (float): Metres a walk may have

        Returns:
            Teleport | None: The node with the most exploration experience per minute, from the activated landing
                with the cheapest way to it; None if none is within limit. A 星脉节点 (70) also opens the map of its
                region, it goes before a 简易节点 (15) four times nearer
        """
        best, best_value = None, 0.
        for node in nodes:
            cost = math.inf
            for landing in landings:
                if math.dist(landing.landing, node.position) > limit:
                    continue
                metres, way = self.way(landing, node)
                if metres <= limit:
                    cost = min(cost, way)
            if cost == math.inf:
                continue
            value = explore_value(node, cost)
            if value > best_value:
                best, best_value = node, value
        return best


class Explore(FieldCombat, ChestOpen):
    # Random chests met on the way are opened (ChestOpen)
    WORLD_CHESTS = True
    # Seconds to wait for the row 激活星脉节点 at the node, the list fills in a moment after arriving
    EXPLORE_ROW_WAIT = 3
    # A row still there this long after a tap is tapped again, EXPLORE_TAPS times at most
    EXPLORE_RETAP = 3
    EXPLORE_TAPS = 3
    # Seconds the activation may take, its animation and the popups after it
    EXPLORE_ACTIVATE_TIMEOUT = 40
    # Seconds on the world HUD without the row that count as done
    EXPLORE_SETTLE = 2
    # Set when the standard handling closed a story dialog
    explore_story = False

    def handle_story_skip(self, interval=2):
        if super().handle_story_skip(interval=interval):
            self.explore_story = True
            return True
        return False

    def explore_rows(self):
        return Ocr(CHEST_ROWS, name='OCR_EXPLORE_ROWS').detect_and_ocr(self.device.image)

    def explore_activate(self, node):
        """
        At a node: tap 激活星脉节点 while it shows, until the world HUD is back without it.

        Returns:
            bool: If the row was tapped, False if there was none (a simple node, or out of reach)

        Pages:
            in: page_main, at the node
            out: page_main
        """
        logger.info(f'Explore activate {node.cn}')
        wait = Timer(self.EXPLORE_ROW_WAIT, count=3).start()
        retap = Timer(self.EXPLORE_RETAP)
        settle = Timer(self.EXPLORE_SETTLE, count=4)
        taps = 0
        for _ in self.loop(timeout=self.EXPLORE_ACTIVATE_TIMEOUT):
            if not self.is_in_main():
                # The activation plays, or its popups: rewards and story go to the standard handling
                settle.clear()
                self.ui_additional()
                continue

            row = activate_row(self.explore_rows())
            if row is not None:
                settle.clear()
                if taps and not retap.reached():
                    continue
                if taps >= self.EXPLORE_TAPS:
                    logger.warning(f'Explore {node.cn}: the row stays after {taps} taps')
                    return True
                self.device.click(row)
                taps += 1
                retap.reset()
                continue
            if taps:
                # The row went away with the tap, done once the HUD stays
                if not settle.started():
                    settle.start()
                if settle.reached():
                    return True
                continue
            if wait.reached():
                logger.info(f'Explore {node.cn}: no row')
                return False
        logger.warning(f'Explore {node.cn}: not back on the world HUD')
        self.ui_goto_main()
        return bool(taps)

    # The node tracked for the walk in the fog, its marker on the world HUD is the position (nav_beacon_fix)
    explore_beacon = None

    def nav_beacon_fix(self):
        """
        Where the player is from the marker of the node tracked: on a map all fog neither the minimap nor the big map
        tells, the walk asks this every 8 m it reckons (MapControl, feat-nav)
        """
        node = self.explore_beacon
        if node is None:
            return None
        marker = tracked_marker(self, kind=node.kind)
        camera = self.minimap.result.camera
        if marker is None or camera is None:
            return None
        return marker_position(marker, node.position, camera + GotoController.CONE_OFFSET)

    def explore_beacon_walk(self, node):
        """
        To a node of a map all fog (never explored): teleport to the nearest landing, track the node (its icon is
        drawn grey in the fog, a 星脉节点 only) and walk by its marker, then stop tracking.

        Returns:
            bool: If arrived
        """
        plane = node.plane
        teleport = self.teleport_nearest(plane, node.position)
        if teleport is None:
            return False
        self.map_init(teleport.arrival_plane, teleport.landing)
        if not self.teleport_track(node, centre=teleport.landing):
            logger.warning(f'Explore {node.cn}: cannot track it')
            return False
        self.explore_beacon = node
        try:
            walk = self.nav_walk(plane)
            roads = load_roads(plane) if walk is not None else None
            points = route_points(walk, roads, teleport.landing, node.position).points
            stop = RouteStop(position=points[-1], kind='goto')
            arrived = self.route_walk(points[:-1], stop, threshold=EXPLORE_THRESHOLD) == 'arrive'
        finally:
            self.explore_beacon = None
        here = self.minimap.position or (node.position if arrived else None)
        if here is not None and not self.teleport_track(node, track=False, centre=here):
            logger.warning(f'Explore {node.cn}: still tracked')
        return arrived

    def explore_node(self, node, fog=False):
        """
        Walk to a node and activate it, one attempt.

        Args:
            node (Teleport):
            fog (bool): If its map is all fog, the walk by the marker of the node tracked

        Returns:
            str: ACTIVATED, STUCK (the walk did not arrive), STORY (a story dialog on the way), FAILED (arrived,
                still not activated)
        """
        logger.hr(f'Explore {node.cn}', level=2)
        self.explore_story = False
        if fog:
            arrived = self.explore_beacon_walk(node)
        else:
            arrived = self.world_goto(node.plane, node.position, threshold=EXPLORE_THRESHOLD)
        if self.explore_story:
            logger.warning(f'Explore {node.cn}: a story dialog on the way, given up')
            return STORY
        if not arrived:
            return STUCK
        self.explore_activate(node)
        # At the node: the map opens centred on it
        state = self.teleport_activated(node, centre=node.position if fog else None)
        if state:
            return ACTIVATED
        if state is None:
            return UNVERIFIED
        self.teleport_locked.add(node)
        return STORY if self.explore_story else FAILED

    @cached_property
    def explore_activated(self):
        # Teleports found activated in this run, of every plane: the landings to plan from
        return set()

    def explore_plane(self, plane, deadline):
        """
        Activate what is in reach on a plane, the cheapest way first; a node activated is a landing for the next.
        The landings are the activated teleports that land on the plane, also those of other planes (弗利斯城邦 of
        新芽山谷 for 弗利斯城邦): explore that plane first.

        Returns:
            dict[Teleport, str]: Result of each node: ALREADY, or what explore_node() said
        """
        plane = MapPlane.find(plane)
        results = {}
        nodes = explore_nodes(plane)
        todo = []
        unread = []
        for node in nodes:
            if node in self.teleport_locked:
                # Found locked since the daily reset
                todo.append(node)
                continue
            if len(unread) >= EXPLORE_UNREAD:
                unread.append(node)
                continue
            state = self.teleport_activated(node)
            if state is False and node not in self.teleport_locked:
                # Not drawn once: a covered icon or a view gone wrong in the fog (live: 沐风小径, activated), the
                # second miss counts
                state = self.teleport_activated(node)
            if state is None:
                unread.append(node)
                continue
            unread = []
            if state:
                results[node] = ALREADY
                self.explore_activated.add(node)
            else:
                # 追踪, or not drawn on the map twice
                self.teleport_locked.add(node)
                todo.append(node)
        fog = len(unread) >= EXPLORE_UNREAD
        if fog:
            # The big map cannot be read: a map never explored is all fog (live: 弗利斯城邦 at 探索度 lv0), its nodes
            # are not activated. Walking there needs the marker of a tracked node for a position, and only a
            # 星脉节点 is drawn in the fog to be tracked; activated, it opens its region of the map
            logger.warning(f'Explore: the big map of {plane.cn} cannot be read, {len(unread)} nodes count as not '
                           f'activated, its 星脉节点 are walked to by their marker')
            self.teleport_locked |= set(unread)
            todo = [node for node in todo + unread if node.kind == 'star_node']
        ways = ExploreWays(plane)
        while todo:
            if time.time() >= deadline:
                logger.info('Explore: time is up')
                break
            landings = [t for t in self.explore_activated if t.arrival_plane_id == plane.id]
            node = ways.next_node(todo, landings, limit=EXPLORE_FOG_WALK if fog else EXPLORE_WALK)
            if node is None:
                logger.info(f'Explore: out of reach: {[t.cn for t in todo]}')
                break
            todo.remove(node)
            result = self.explore_node(node, fog=fog)
            logger.attr('Explore', f'{node.cn}: {result}')
            results[node] = result
            if result == ACTIVATED:
                self.explore_activated.add(node)
                if fog:
                    # Its region of the map is open now, the next run plans there as on any map
                    logger.info(f'Explore: {node.cn} opened its region of {plane.cn}')
                    break
        return results

    @alasio_task('Explore')
    def run(self):
        record = self.world_teleports_load()
        deadline = time.time() + self.config.Explore.TimeLimit * 60
        results = {}
        for name in self.config.Explore.Planes:
            plane = MapPlane.find(name)
            if plane.id not in EXPLORE_PLANES:
                continue
            if time.time() >= deadline:
                break
            if not self.bigmap_plane_set(plane):
                logger.warning(f'Explore: {plane.cn} is not reachable yet')
                continue
            results.update(self.explore_plane(plane, deadline))
        self.world_teleports_save(record)
        logger.attr('ExploreResults', {t.cn: r for t, r in results.items() if r != ALREADY})
        self.ui_goto_main()
        self.config.task_delay(server_update=True)
