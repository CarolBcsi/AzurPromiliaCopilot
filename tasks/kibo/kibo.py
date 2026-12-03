"""
KiboCatch: the daily 星结1只奇波 and the weekly 星结10只奇波, by catching wild kibo in the open world.

The game data tells where kibo live, not which kibo stands where today, so the hunt visits habitat spots: the
placements of the data grouped into spots near the landing points (tasks/kibo/target.py). The route planner
orders the spots in legs (tasks/map/route), the world navigator runs them (tasks/map/world). At a spot the
player stands in its middle, enters star-link mode and sweeps the camera for kibo (tasks/kibo/catch.py), then
turns around and sweeps again. Spots where kibo were caught are written down and come first next time; the
route record keeps a visited spot out until the 04:00 refresh, a spot without kibo is tried again later.
"""
from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from tasks.codex.record import CodexRecord
from tasks.kibo.catch import KiboCatchUI
from tasks.kibo.hunt import missing_species
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.target import KIBO_PLANES, KiboSpotLog, kibo_spots, target_species
from tasks.map.route.planner import plan_route
from tasks.map.route.record import RouteRecord
from tasks.map.world.world import DONE, FAILED, World

# A leg walks at most this far from its landing point
LEG_LENGTH = 300.
# Seconds of a teleport and of the look around at a spot, to rank the legs by kibo per minute
TELEPORT_SECONDS = 20.
SPOT_SECONDS = 60.
# Kibo caught at one spot before going on, a spot rarely has more in reach
SPOT_CATCHES = 3
# Hours before the next try when the kibo near the teleports ran out
RETRY_HOURS = 6
# A spot of a species the codex lacks weighs this many kibo in the order of the legs
MISSING_WEIGHT = 2


class KiboHuntOver(Exception):
    """Enough kibo caught, or no card left to throw: the route stops"""
    pass


class KiboCatch(KiboCatchUI, World):
    # Stand in the middle of a spot, star-link reaches 26 m around; blocked on the way this close is close enough
    STOP_THRESHOLD = 5.
    STOP_BLOCKED = 12.
    # A kibo of the data may have been caught by the player, or wander off: many misses in a row are normal
    FAILURES_IN_ROW = 15

    # Kibo to catch in this run, caught so far, and if the cards ran out
    kibo_need = 0
    kibo_caught = 0
    kibo_no_card = False
    kibo_record: RouteRecord = None
    kibo_log: KiboSpotLog = None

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
            need (int): Kibo to catch, the plan takes a few spots more than that per map

        Returns:
            list[RoutePlan]: One per map in the order of KIBO_PLANES, the legs with the most kibo per minute first
        """
        species = self.kibo_species()
        log = self.kibo_log
        # Any species counts for the quests; one the codex lacks also moves the codex and 奇波侦查队, its spots first
        missing = set()
        if species is None:
            missing = {s.id for s in missing_species(CodexRecord.for_config(self.config.config_name))}

        def value(leg):
            kibo = sum(max(log.caught(t) if log is not None else 0, 1) * (MISSING_WEIGHT if t.ref in missing else 1)
                       for t in leg.targets)
            seconds = leg.length / 6 + TELEPORT_SECONDS + len(leg.targets) * SPOT_SECONDS
            return kibo / seconds

        plans = []
        for plane in KIBO_PLANES:
            teleports = self.world_teleports(plane)
            spots = kibo_spots(plane, teleports, species=species, log=log)
            if missing:
                spots.sort(key=lambda t: t.ref not in missing)
            spots = record.filter(spots)
            spots = spots[:max(need * 2, 8)]
            if not spots:
                continue
            plan = plan_route(spots, teleports, plane=plane, max_leg_length=LEG_LENGTH)
            plan.legs.sort(key=value, reverse=True)
            if plan.legs:
                plans.append(plan)
        logger.info(f'Kibo plans: {[(p.plane, p.legs[:3]) for p in plans]}')
        return plans

    def kibo_caught_add(self, spot):
        self.kibo_caught += 1
        with self.config.batch_set():
            self.config.KiboCaughtToday.add()
            self.config.KiboCaughtWeek.add()
        if self.kibo_log is not None:
            self.kibo_log.add(spot)
            self.kibo_log.save()

    def kibo_seen_add(self, spot):
        # A kibo locked on and not caught: it lives here, the spot is worth another look
        if self.kibo_log is not None:
            self.kibo_log.add(spot, caught=False)
            self.kibo_log.save()

    def kibo_turn_around(self):
        """
        Turn the camera to the other half of the circle, closed loop on the view cone of the minimap

        Pages:
            in: page_main
        """
        result = self.minimap.update(self.device.screenshot())
        if result.camera is not None and self.camera_set((result.camera + 180) % 360, threshold=25):
            return
        logger.info('Turn around without the view cone')
        self.joystick.camera_turn(180)

    def kibo_stop(self, stop):
        """
        Route handler at a spot: look around for kibo and catch them, then turn around and look again.

        Returns:
            str: 'done' if a kibo was caught here, 'failed' if not

        Raises:
            KiboHuntOver: When enough kibo are caught, or no card is left above the reserve

        Pages:
            in: page_main, in the middle of the spot
            out: page_main
        """
        spot = stop.target
        kibo = target_species(spot) if spot is not None else None
        logger.hr(f'Kibo spot {kibo.cn if kibo else stop}', level=2)
        caught = 0
        for look in range(2):
            if look:
                self.kibo_turn_around()
            result = None
            while caught < SPOT_CATCHES:
                result = self.catch(card=self.config.KiboCatch.Card, reserve=self.config.KiboCatch.CardReserve)
                if result == 'caught':
                    caught += 1
                    self.kibo_caught_add(spot)
                    if self.kibo_caught >= self.kibo_need:
                        # The route stops here, the stop is not counted by route_run
                        self.kibo_record.done(spot)
                        raise KiboHuntOver(f'Caught {self.kibo_caught} kibo')
                    continue
                if result == 'no_card':
                    self.kibo_no_card = True
                    raise KiboHuntOver('No 星结卡 left above the reserve')
                if self.kibo_seen:
                    self.kibo_seen_add(spot)
                break
            if result == 'refused':
                # Star-link does not open here, e.g. in a fight
                break
        return DONE if caught else FAILED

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
        if self.kibo_log is None:
            self.kibo_log = KiboSpotLog.for_config(self.config)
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
