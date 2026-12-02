"""
KiboCatch: the daily 星结1只奇波 and the weekly 星结10只奇波, by catching wild kibo in the open world.

The wild kibo near the landing points come from the game data (tasks/kibo/target.py), the route planner orders
them in legs (tasks/map/route) and the world navigator runs the legs (tasks/map/world): teleport to the landing,
walk to each kibo, then face it and star-link it (tasks/kibo/catch.py). The route record remembers the kibo
caught (they come back at the daily reset) and the ones that failed (tried again later), so a rerun goes where
kibo are left.
"""
from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from tasks.kibo.catch import KiboCatchUI
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.target import KIBO_PLANES, kibo_targets, target_species
from tasks.map.resource.resource import bearing, distance
from tasks.map.route.planner import plan_route
from tasks.map.route.record import RouteRecord
from tasks.map.world.world import DONE, FAILED, World

# A leg walks at most this far from its landing point
LEG_LENGTH = 300.
# Seconds of a teleport and of a catch, to rank the legs by kibo per minute
TELEPORT_SECONDS = 20.
CATCH_SECONDS = 30.
# Hours before the next try when the kibo near the teleports ran out
RETRY_HOURS = 6


class KiboHuntOver(Exception):
    """Enough kibo caught, or no card left to throw: the route stops"""
    pass


class KiboCatch(KiboCatchUI, World):
    # Stop this far from where a kibo stands in the data: it wanders around that point, star-link reaches 26 m,
    # and from there the kibo is near the level of the crosshair. Blocked on the way this close is close enough
    STOP_THRESHOLD = 14.
    STOP_BLOCKED = 20.
    # A kibo of the data may have been caught by the player, or wander off: many misses in a row are normal
    FAILURES_IN_ROW = 15

    # Kibo to catch in this run, caught so far, and if the cards ran out
    kibo_need = 0
    kibo_caught = 0
    kibo_no_card = False
    kibo_record: RouteRecord = None

    def kibo_missing(self):
        """
        Returns:
            int: Kibo still to catch for the daily and the weekly target
        """
        self.config.KiboCaughtToday.update()
        self.config.KiboCaughtWeek.update()
        today = self.config.KiboCaughtToday.Value
        week = self.config.KiboCaughtWeek.Value
        need = max(self.config.KiboCatch.DailyTarget - today, self.config.KiboCatch.WeeklyTarget - week, 0)
        logger.attr('KiboCaught', f'today {today}, week {week}, need {need}')
        return need

    def kibo_species(self):
        """
        Returns:
            list[KiboSpecies] | None: The species to hunt, None for any
        """
        species = self.config.KiboCatch.Species
        if species == 'any':
            return None
        return [KiboSpecies.find(species)]

    def kibo_plans(self, record, need):
        """
        Args:
            record (RouteRecord):
            need (int): Kibo to catch, the plan takes a few times more of the nearest ones per map

        Returns:
            list[RoutePlan]: One per map in the order of KIBO_PLANES, the legs with the most kibo per minute first
        """
        species = self.kibo_species()

        def value(leg):
            seconds = leg.length / 6 + TELEPORT_SECONDS + len(leg.targets) * CATCH_SECONDS
            return len(leg.targets) / seconds

        plans = []
        for plane in KIBO_PLANES:
            teleports = self.world_teleports(plane)
            targets = record.filter(kibo_targets(plane, teleports, species=species))
            targets = targets[:max(need * 4, 20)]
            if not targets:
                continue
            plan = plan_route(targets, teleports, plane=plane, max_leg_length=LEG_LENGTH)
            plan.legs.sort(key=value, reverse=True)
            if plan.legs:
                plans.append(plan)
        logger.info(f'Kibo plans: {[(p.plane, p.legs[:3]) for p in plans]}')
        return plans

    def kibo_stop(self, stop):
        """
        Route handler at a wild kibo: face it, catch it.

        Returns:
            str: 'done' if caught, 'failed' if not

        Raises:
            KiboHuntOver: When enough kibo are caught, or no card is left above the reserve

        Pages:
            in: page_main, near the kibo
            out: page_main
        """
        kibo = target_species(stop.target) if stop.target is not None else None
        logger.hr(f'Kibo {kibo.cn if kibo else stop}', level=2)
        here = self.minimap.position
        if here is not None and distance(here, stop.position) > 1:
            self.camera_set(bearing(here, stop.position))
        result = self.catch(card=self.config.KiboCatch.Card, reserve=self.config.KiboCatch.CardReserve)
        if result == 'caught':
            self.kibo_caught += 1
            with self.config.batch_set():
                self.config.KiboCaughtToday.add()
                self.config.KiboCaughtWeek.add()
            if self.kibo_caught >= self.kibo_need:
                # The route stops here, the stop is not counted by route_run
                self.kibo_record.done(stop.target)
                raise KiboHuntOver(f'Caught {self.kibo_caught} kibo')
            return DONE
        if result == 'no_card':
            self.kibo_no_card = True
            raise KiboHuntOver('No 星结卡 left above the reserve')
        return FAILED

    def kibo_hunt(self, need, record=None):
        """
        Args:
            need (int): Kibo to catch
            record (RouteRecord): The route record of the config if None

        Returns:
            int: Kibo caught

        Pages:
            in: Any
            out: page_main
        """
        if record is None:
            record = RouteRecord.for_config(self.config.config_name)
        self.kibo_need = need
        self.kibo_caught = 0
        self.kibo_no_card = False
        self.kibo_record = record
        try:
            for plan in self.kibo_plans(record, need):
                run = self.route_run(plan, self.kibo_stop, record=record)
                if run.aborted == 'failures':
                    logger.warning('Too many kibo missed in a row, stop for now')
                    break
        except KiboHuntOver as e:
            logger.info(f'Kibo hunt over: {e}')
            record.save()
            return self.kibo_caught
        logger.warning(f'Kibo left to catch: {need - self.kibo_caught}, none left near the teleports for now')
        return self.kibo_caught

    @alasio_task('KiboCatch')
    def run(self):
        need = self.kibo_missing()
        if need <= 0:
            logger.info('Kibo targets reached')
            self.config.task_delay(server_update=True)
            return

        self.ui_goto_main()
        caught = self.kibo_hunt(need)
        self.ui_goto_main()
        if caught:
            self.config.task_call('DailyQuest', force_call=False)
            self.config.task_call('BattlePass', force_call=False)
        if caught >= need or self.kibo_no_card:
            self.config.task_delay(server_update=True)
        else:
            # The kibo near the teleports ran out or got away, try again later
            self.config.task_delay(minute=RETRY_HOURS * 60, server_update=True)
