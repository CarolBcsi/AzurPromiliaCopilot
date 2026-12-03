"""
KiboCatch: the daily 星结1只奇波 and the weekly 星结10只奇波, by catching wild kibo in the open world.

The game data tells where kibo live, not which kibo stands where today, so the hunt visits habitat spots: the
placements of the data grouped into spots near the landing points (tasks/kibo/target.py). The route planner
orders the spots in legs (tasks/map/route), the world navigator runs them (tasks/map/world). At a spot the
minimap shows the wild kibo within ~44 m as white heads (tasks/kibo/radar.py): the player walks to a few metres
from the nearest one, turns the camera to it and catches it in star-link mode (tasks/kibo/catch.py). A spot
without heads is left at once. Spots where kibo were caught are written down and come first next time; the
route record keeps a visited spot out until the 04:00 refresh, a spot without kibo is tried again later.
"""
import math

from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from tasks.kibo.catch import KiboCatchUI
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.radar import radar_kibo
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
# Kibo tried at one spot, caught or not
SPOT_TRIES = 4
# Hours before the next try when the kibo near the teleports ran out
RETRY_HOURS = 6
# Metres from a kibo the throw is made from: the hit test of the client is a 0.5 m cylinder around the aim, wide
# up close (9.5 degrees at 3 m, 2.9 at 10 m); kibo nearer than KIBO_NEAR are thrown at from where the player is
KIBO_APPROACH = 5.
KIBO_NEAR = 7.
# A head this close to where a kibo was before the walk is the same kibo
KIBO_SAME = 8.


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

        def value(leg):
            kibo = sum(max(log.caught(t) if log is not None else 0, 1) for t in leg.targets)
            seconds = leg.length / 6 + TELEPORT_SECONDS + len(leg.targets) * SPOT_SECONDS
            return kibo / seconds

        plans = []
        for plane in KIBO_PLANES:
            teleports = self.world_teleports(plane)
            spots = record.filter(kibo_spots(plane, teleports, species=species, log=log))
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

    def kibo_radar(self):
        """
        Returns:
            list[RadarKibo]: The wild kibo on the minimap, nearest first

        Pages:
            in: page_main
        """
        now = self.map_screenshot()
        result = self.minimap.update(self.device.image, now=now)
        plane = result.plane or self.minimap.plane
        kibo = radar_kibo(self.device.image, plane=plane or None, position=result.position)
        logger.attr('KiboRadar', kibo)
        return kibo

    def kibo_approach(self, kibo):
        """
        Walk to KIBO_APPROACH metres from a kibo of the radar and turn the camera to it.

        Args:
            kibo (RadarKibo):

        Returns:
            RadarKibo | None: The kibo as the radar shows it now, None if it is gone

        Pages:
            in: page_main
            out: page_main, the camera on the kibo
        """
        if kibo.distance > KIBO_NEAR and kibo.position is not None and self.minimap.position is not None:
            here = self.minimap.position
            k = (kibo.distance - KIBO_APPROACH) / kibo.distance
            point = (here[0] + (kibo.position[0] - here[0]) * k, here[1] + (kibo.position[1] - here[1]) * k)
            logger.info(f'Kibo approach {kibo}: to ({point[0]:.1f}, {point[1]:.1f})')
            self.world_goto(self.minimap.plane, point, threshold=2.)
            # The same kibo after the walk, it may have moved a bit
            near = [k for k in self.kibo_radar()
                    if k.position is not None and math.dist(k.position, kibo.position) <= KIBO_SAME]
            if not near:
                logger.info('Kibo gone after the approach')
                return None
            kibo = min(near, key=lambda k: math.dist(k.position, kibo.position))
        self.camera_set(kibo.bearing, threshold=6)
        return kibo

    def kibo_stop(self, stop):
        """
        Route handler at a spot: the kibo on the minimap, nearest first: walk up to it, face it, catch it.

        Returns:
            str: 'done' if a kibo was caught here, 'failed' if not

        Raises:
            KiboHuntOver: When enough kibo are caught, or no card is left above the reserve

        Pages:
            in: page_main, in the middle of the spot
            out: page_main
        """
        spot = stop.target
        species = target_species(spot) if spot is not None else None
        logger.hr(f'Kibo spot {species.cn if species else stop}', level=2)
        caught = 0
        for _ in range(SPOT_TRIES):
            radar = self.kibo_radar()
            if not radar:
                logger.info('No kibo on the minimap')
                break
            kibo = self.kibo_approach(radar[0])
            if kibo is None:
                continue
            result = self.catch(card=self.config.KiboCatch.Card, reserve=self.config.KiboCatch.CardReserve)
            if result == 'caught':
                caught += 1
                self.kibo_caught_add(spot)
                if self.kibo_caught >= self.kibo_need:
                    # The route stops here, the stop is not counted by route_run
                    self.kibo_record.done(spot)
                    raise KiboHuntOver(f'Caught {self.kibo_caught} kibo')
                if caught >= SPOT_CATCHES:
                    break
                continue
            if result == 'no_card':
                self.kibo_no_card = True
                raise KiboHuntOver('No 星结卡 left above the reserve')
            if self.kibo_seen:
                self.kibo_seen_add(spot)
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
            self.kibo_log = KiboSpotLog.for_config(self.config.config_name)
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
