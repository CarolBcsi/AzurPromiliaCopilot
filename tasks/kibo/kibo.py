"""
KiboCatch: the daily 星结1只奇波 and the weekly 星结10只奇波, by catching wild kibo in the open world.

The wild kibo near the landing points come from the game data (tasks/kibo/target.py) and the route planner
orders them in legs (tasks/map/route): teleport to the landing of the densest leg, walk to each kibo, face it
and star-link it (tasks/kibo/catch.py). The route record remembers the kibo caught (back at the daily reset)
and the ones that failed (tried again later), so a rerun goes where kibo are left.
"""
from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from tasks.kibo.catch import KiboCatchUI
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.target import KIBO_PLANES, kibo_targets, landing_teleports, target_species
from tasks.map.bigmap.bigmap import BigMap
from tasks.map.control.control import MapControl
from tasks.map.control.waypoint import Waypoint
from tasks.map.resource.resource import bearing, distance
from tasks.map.route.planner import plan_route
from tasks.map.route.record import RouteRecord

# Stop this far from where a kibo stands in the data: it wanders around that point, star-link reaches 26 m,
# and from there the kibo is near the level of the crosshair
CATCH_DISTANCE = 14.
# Blocked on the way this close to the kibo is close enough
BLOCKED_DISTANCE = 20.
# A leg walks at most this far from its landing point
LEG_LENGTH = 300.
# Hours before the next try when the kibo near the teleports ran out
RETRY_HOURS = 6


class KiboCatch(KiboCatchUI, MapControl, BigMap):
    def kibo_need(self):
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

    def kibo_legs(self, record, need):
        """
        Args:
            record (RouteRecord):
            need (int): Kibo to catch, the plan takes a few times more of the nearest ones per map

        Returns:
            list[RouteLeg]: Legs over the wild kibo near the landing points, the most kibo per metre first
        """
        species = self.kibo_species()
        legs = []
        for plane in KIBO_PLANES:
            teleports = landing_teleports(plane, exclude=self.teleport_locked)
            targets = record.filter(kibo_targets(plane, teleports, species=species))
            targets = targets[:max(need * 4, 20)]
            if not targets:
                continue
            plan = plan_route(targets, teleports, plane=plane, max_leg_length=LEG_LENGTH)
            legs += plan.legs
        legs.sort(key=lambda leg: -len(leg.targets) / max(leg.length, 30.))
        logger.info(f'Kibo legs: {legs[:5]}')
        return legs

    def kibo_stop(self, stop):
        """
        Face the kibo of a stop and catch it.

        Returns:
            str: Result of catch()

        Pages:
            in: page_main, near the stop
            out: page_main
        """
        here = self.minimap.position
        if here is not None and distance(here, stop.position) > 1:
            self.camera_set(bearing(here, stop.position))
        return self.catch(card=self.config.KiboCatch.Card, reserve=self.config.KiboCatch.CardReserve)

    def kibo_leg(self, leg, record, need):
        """
        Teleport to the landing of a leg and catch the kibo along it.

        Args:
            leg (RouteLeg):
            record (RouteRecord):
            need (int): Kibo to catch

        Returns:
            tuple[int, bool]: Caught, and True if out of cards

        Pages:
            in: Any
            out: page_main
        """
        logger.hr(f'Kibo leg {leg.teleport.cn}', level=1)
        if not self.teleport(leg.teleport):
            return 0, False
        self.map_init(leg.teleport.arrival_plane_id, leg.teleport.landing)
        caught = 0
        via = []
        for stop in leg.stops:
            if stop.is_via:
                via.append(Waypoint(stop.position))
                continue
            target = stop.target
            kibo = target_species(target)
            logger.hr(f'Kibo {kibo.cn if kibo else target.ref}', level=2)
            end = Waypoint(stop.position, threshold=CATCH_DISTANCE, blocked_threshold=BLOCKED_DISTANCE)
            result = self.goto(*via, end)
            via = []
            if result[-1:] != ['arrive']:
                logger.warning(f'Kibo not reached: {result}')
                record.failed(target)
                record.save()
                continue
            result = self.kibo_stop(stop)
            if result == 'caught':
                caught += 1
                with self.config.batch_set():
                    self.config.KiboCaughtToday.add()
                    self.config.KiboCaughtWeek.add()
                record.done(target)
            elif result == 'no_card':
                logger.warning('Out of 星结卡 above the reserve, stop catching')
                return caught, True
            else:
                record.failed(target)
            record.save()
            if caught >= need:
                break
        return caught, False

    def kibo_hunt(self, need, record=None):
        """
        Args:
            need (int): Kibo to catch
            record (RouteRecord): The route record of the config if None

        Returns:
            tuple[int, bool]: Caught, and True if out of cards

        Pages:
            in: Any
            out: page_main
        """
        if record is None:
            record = RouteRecord.for_config(self.config.config_name)
        caught = 0
        for leg in self.kibo_legs(record, need):
            got, no_card = self.kibo_leg(leg, record, need - caught)
            caught += got
            if no_card:
                return caught, True
            if caught >= need:
                return caught, False
        logger.warning(f'Kibo left to catch: {need - caught}, none left near the teleports for now')
        return caught, False

    @alasio_task('KiboCatch')
    def run(self):
        need = self.kibo_need()
        if need <= 0:
            logger.info('Kibo targets reached')
            self.config.task_delay(server_update=True)
            return

        self.ui_goto_main()
        caught, no_card = self.kibo_hunt(need)
        self.ui_goto_main()
        if caught:
            self.config.task_call('DailyQuest', force_call=False)
            self.config.task_call('BattlePass', force_call=False)
        if no_card or caught >= need:
            self.config.task_delay(server_update=True)
        else:
            self.config.task_delay(minute=RETRY_HOURS * 60, server_update=True)
