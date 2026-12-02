"""
KiboCatch: the daily 星结1只奇波 and the weekly 星结10只奇波, by catching wild kibo in the open world.

The wild kibo come from the game data (tasks/kibo/target.py): teleport to the landing point with the most
kibo around, walk to each one, face it and star-link it (tasks/kibo/catch.py). Spots tried are skipped for a
while, caught ones longer, so the next run goes where kibo are left.
"""
from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from tasks.kibo.catch import KiboCatchUI
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.target import SpotRecord, kibo_clusters
from tasks.map.bigmap.bigmap import BigMap
from tasks.map.control.control import MapControl
from tasks.map.control.waypoint import Waypoint
from tasks.map.resource.resource import bearing, distance

# Stop this far from where a kibo stands in the data, it wanders around that point; star-link reaches 26 m
CATCH_DISTANCE = 8.
# Hours a spot is skipped after a catch (the kibo is gone), after a miss or a walk that failed
SPOT_CAUGHT_HOURS = 20
SPOT_FAILED_HOURS = 4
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

    def kibo_caught_add(self):
        with self.config.batch_set():
            self.config.KiboCaughtToday.add()
            self.config.KiboCaughtWeek.add()

    def kibo_visit(self, target):
        """
        Walk to a wild kibo, face it, catch it.

        Args:
            target (KiboTarget):

        Returns:
            str: Result of catch(), or 'unreachable'

        Pages:
            in: page_main, on the plane of the target
            out: page_main
        """
        logger.hr(f'Kibo {target.species.cn}', level=2)
        logger.info(f'{target}')
        result = self.goto(Waypoint(target.position, threshold=CATCH_DISTANCE))
        if result != ['arrive']:
            logger.warning(f'Kibo spot not reached: {result}')
            return 'unreachable'
        here = self.minimap.position
        if here is not None and distance(here, target.position) > 1:
            self.camera_set(bearing(here, target.position))
        return self.catch(card=self.config.KiboCatch.Card, reserve=self.config.KiboCatch.CardReserve)

    def kibo_hunt(self, need):
        """
        Args:
            need (int): Kibo to catch

        Returns:
            tuple[int, bool]: Caught, and True if out of cards

        Pages:
            in: Any
            out: page_main
        """
        record = SpotRecord(self.config.KiboSpots.Record)
        caught = 0
        clusters = kibo_clusters(species=self.kibo_species(), exclude=self.teleport_locked, skip=record.skipped())
        logger.info(f'Kibo clusters: {clusters[:5]}')
        for cluster in clusters:
            if cluster.teleport in self.teleport_locked:
                continue
            if not self.teleport(cluster.teleport):
                continue
            self.map_init(cluster.plane, cluster.teleport.landing)
            for target in cluster.targets:
                result = self.kibo_visit(target)
                if result == 'caught':
                    caught += 1
                    self.kibo_caught_add()
                    record.add(target, hours=SPOT_CAUGHT_HOURS)
                elif result == 'no_card':
                    logger.warning('Out of 星结卡 above the reserve, stop catching')
                    self.config.KiboSpots.Record = record.dump()
                    return caught, True
                else:
                    record.add(target, hours=SPOT_FAILED_HOURS)
                self.config.KiboSpots.Record = record.dump()
                if caught >= need:
                    return caught, False
        logger.warning(f'Kibo left to catch: {need - caught}, no more spots for now')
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
