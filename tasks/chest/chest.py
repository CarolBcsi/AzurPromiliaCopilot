"""
Field chests (野外宝箱) for the weekly quest 开启10个野外随机宝箱: every chest opened in the open world counts
(condition 12072 BigWorldOpenBox, measured: a one-time iron chest took it from 0/10 to 1/10).

The chests come from the game data, the one-time chests of assets/map/<plane>/objects.json: they do not come
back once opened, the route record keeps the ones taken. The chests the server places at random have no position
in the data and are not on the big map; near one the world HUD shows the chest indicator (tasks/chest/indicator.py).

At a chest the interaction list right of the character shows the row 宝箱: a tap opens it, the items it held show
as a card and toasts on the left. A chest already opened is just not there: no row, no indicator; the record takes
it as done, it does not count for this run.

Only chests a short walk from an activated landing are planned (CHEST_WALK), a leg whose teleport turns out locked
is skipped: measured live, the walks of 150-200 m across country to the chests of a locked area got stuck on cliffs
and an air wall for half an hour without one chest.
"""
import math
import time

from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer
from alasio.logger import logger

from module.base.button import ClickButton
from module.ocr.ocr import Ocr
from tasks.chest.indicator import chest_indicators
from tasks.daily.activity import ActivityUI
from tasks.map.keywords import MapPlane
from tasks.map.route.planner import RoutePlan, plan_route, route_points
from tasks.map.route.record import RouteRecord
from tasks.map.route.roads import OFFROAD, load_roads
from tasks.map.route.target import select_targets
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED, World

# The weekly quest 开启10个野外随机宝箱
WEEKLY_QUEST = 1007
# Maps with one-time chests, minimap images and walk grids
CHEST_PLANES = (100000, 101000)
# Column of the interaction rows right of the character
CHEST_ROWS = (735, 110, 1000, 620)
# Metres a chest may be above or below the landing it is reached from, the walk does not climb cliffs yet
CHEST_HEIGHT_LIMIT = 25.
# Chests planned beyond the ones the quest still needs, some are opened already or out of reach
CHEST_SPARE = 4
# Only chests a short walk from an activated landing: at most CHEST_WALK metres across country, an off-road metre
# counted as OFFROAD road metres (longer along the roads). The far ones are where the walk gets stuck on cliffs and
# air walls, and the quest needs 10 a week, not the hard ones
CHEST_WALK = 60.


def chest_row(results):
    """
    Args:
        results (list[BoxedResult]): OCR of the interaction rows

    Returns:
        ClickButton | None: The row 宝箱
    """
    for result in results:
        if '宝箱' in result.ocr_text.replace(' ', ''):
            return ClickButton(result.box, name='CHEST_ROW')
    return None


def node_heights(plane):
    """
    Returns:
        dict[int, float]: Teleport id to the height of its node object, objects.json star_node / simple_node
    """
    heights = {}
    for target in select_targets(plane, categories=['star_node', 'simple_node']):
        if target.ref:
            heights[target.ref] = target.height
    return heights


def reachable(target, teleports, heights, limit=CHEST_HEIGHT_LIMIT):
    """
    If a chest is about as high as the node of the nearest landing: a chest on a cliff or a tower is left for
    later, the walk does not climb yet

    Args:
        target (RouteTarget):
        teleports (list[Teleport]): Usable teleports of the plane
        heights (dict[int, float]): node_heights()
    """
    if not teleports:
        return True
    nearest = min(teleports, key=lambda t: math.hypot(t.landing[0] - target.position[0],
                                                      t.landing[1] - target.position[1]))
    height = heights.get(nearest.id)
    if height is None:
        return True
    return abs(target.height - height) <= limit


def chest_walk(target, teleports, walk, roads):
    """
    Args:
        target (RouteTarget):
        teleports (list[Teleport]): Usable teleports of the plane
        walk (WalkGrid | None):
        roads (RoadNetwork | None):

    Returns:
        float: The way from the nearest landing in road metres, an off-road metre counts OFFROAD, inf if none is
            within reach
    """
    best = math.inf
    for teleport in teleports:
        if math.dist(teleport.landing, target.position) > OFFROAD * CHEST_WALK:
            continue
        route = route_points(walk, roads, teleport.landing, target.position)
        best = min(best, route.road + OFFROAD * route.offroad)
    return best


def cut_plan(plan, count):
    """
    The legs of a plan that hold the first `count` chests, the legs with the most chests per metre first

    Returns:
        RoutePlan:
    """
    legs = sorted(plan.legs, key=lambda leg: -len(leg.targets) / max(leg.length, 1.))
    kept, total = [], 0
    for leg in legs:
        if total >= count:
            break
        kept.append(leg)
        total += len(leg.targets)
    return RoutePlan(plane=plan.plane, legs=kept, unreachable=plan.unreachable)


class ChestOpen(World):
    # Chests opened by this run, the ones found opened before do not count
    chest_count = 0
    # Seconds to wait for the row 宝箱 at a chest, the list fills in a moment after arriving
    CHEST_ROW_WAIT = 3
    # A row still there this long after a tap is tapped again, CHEST_TAPS times at most
    CHEST_RETAP = 2.5
    CHEST_TAPS = 3
    # An indicator this close without a row: the chest is right there but above or below, out of reach
    CHEST_NEAR = 6

    def chest_rows(self):
        return Ocr(CHEST_ROWS, name='OCR_CHEST_ROWS').detect_and_ocr(self.device.image)

    def chest_open(self, stop):
        """
        Open the chest at a stop.

        Returns:
            str: 'done' if opened or not there any more (opened before), 'failed' if it shows but cannot be opened

        Pages:
            in: page_main, at the chest
            out: page_main
        """
        logger.info(f'Chest at {stop}')
        wait = Timer(self.CHEST_ROW_WAIT, count=3).start()
        retap = Timer(self.CHEST_RETAP)
        taps = 0
        for _ in self.loop():
            if not self.is_in_main():
                if self.ui_additional():
                    continue
                continue

            row = chest_row(self.chest_rows())
            if row is not None:
                if taps and not retap.reached():
                    continue
                if taps >= self.CHEST_TAPS:
                    logger.warning(f'Chest at {stop}: the row stays after {taps} taps')
                    return FAILED
                self.device.click(row)
                taps += 1
                retap.reset()
                continue
            if taps:
                # The row went away with the tap: opened
                logger.info(f'Chest opened at {stop}')
                self.chest_count += 1
                return DONE

            indicators = chest_indicators(self)
            if not wait.reached():
                continue
            if not indicators:
                logger.info(f'Chest at {stop}: not there, opened before')
                return DONE
            nearest = indicators[0]
            logger.warning(f'Chest at {stop}: {nearest} but no row, out of reach')
            return FAILED

    def chest_weekly_progress(self):
        """
        Returns:
            tuple[int, int]: (current, total) of 开启10个野外随机宝箱, (0, 0) if the row is not found

        Pages:
            in: Any
            out: page_activity, 周常活跃
        """
        self.activity_tab_set('weekly')
        self.activity_list_top()
        for _ in range(8):
            self.device.screenshot()
            for row in self.activity_rows(tab='weekly'):
                if row.quest is not None and row.quest.id == WEEKLY_QUEST:
                    logger.attr('ChestWeekly', f'{row.current}/{row.total}')
                    return row.current, row.total
            if self.is_list_bottom():
                break
            self.activity_list_scroll('down')
        logger.warning('Weekly quest of the chests not found')
        return 0, 0


class Chest(ChestOpen, ActivityUI):
    # A leg whose teleport turns out locked is skipped, not walked from another landing: the chests are planned
    # near their landing
    FALLBACK_METRES = 0.

    def chest_stop(self, stop):
        return self.chest_open(stop)

    def chest_targets(self, plane, record):
        """
        Returns:
            list[RouteTarget]: One-time chests of a plane not taken yet, near an activated landing, about as high
        """
        teleports = self.world_teleports(plane)
        heights = node_heights(plane)
        walk = load_walk(plane)
        roads = load_roads(plane) if walk is not None else None
        targets = [t for t in record.filter(select_targets(plane, categories=['chest']))
                   if reachable(t, teleports, heights)
                   and chest_walk(t, teleports, walk, roads) <= OFFROAD * CHEST_WALK]
        logger.attr('ChestTargets', f'{MapPlane.find(plane).cn}: {len(targets)}')
        return targets

    def chest_plane(self, plane, record, need, deadline):
        """
        Open chests on a plane until this run has opened `need`.
        """
        teleports = self.world_teleports(plane)
        targets = self.chest_targets(plane, record)
        if not targets or not teleports:
            return
        plan = cut_plan(plan_route(targets, teleports, plane=plane), need - self.chest_count + CHEST_SPARE)
        run = self.route_run(plan, self.chest_stop, record=record, deadline=deadline,
                             enough=lambda: self.chest_count >= need)
        logger.info(f'Chests on {MapPlane.find(plane).cn}: {run}')

    @alasio_task('Chest')
    def run(self):
        current, total = self.chest_weekly_progress()
        target = min(self.config.Chest.WeeklyTarget, total or self.config.Chest.WeeklyTarget)
        logger.attr('ChestWeekly', f'{current}/{target}')
        if current >= target and not self.config.Chest.AllOneTime:
            logger.info('Chests of the week done')
            self.ui_goto_main()
            self.config.task_delay(server_update='weekday1-04:00')
            return

        need = max(target - current, 0)
        if self.config.Chest.AllOneTime:
            need = 999
        record = RouteRecord.for_config(self.config.config_name)
        teleports = self.world_teleports_load()
        deadline = time.time() + self.config.Chest.TimeLimit * 60
        self.chest_count = 0
        for name in self.config.Chest.Planes:
            plane = MapPlane.find(name).id
            if self.chest_count >= need or time.time() >= deadline:
                break
            if plane not in CHEST_PLANES:
                continue
            if not self.bigmap_plane_set(plane):
                logger.warning(f'Chest: {MapPlane.find(plane).cn} is not reachable yet')
                continue
            self.chest_plane(plane, record, need, deadline)
        record.save()
        self.world_teleports_save(teleports)
        logger.attr('ChestOpened', self.chest_count)

        current, total = self.chest_weekly_progress()
        self.ui_goto_main()
        self.config.task_call('DailyQuest')
        self.config.task_call('BattlePass')
        if current >= target:
            self.config.task_delay(server_update='weekday1-04:00')
        else:
            # Out of chests or time for today, try again tomorrow
            self.config.task_delay(server_update=True)
