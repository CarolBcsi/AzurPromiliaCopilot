import math
from typing import NamedTuple

from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from tasks.combat.field import FieldCombat
from tasks.map.bigmap.bigmap import nearest_teleport
from tasks.map.keywords import MapMarkerType, MapPlane
from tasks.map.world.world import World
from tasks.world.keywords import WorldBoss

# Elites start a fight within 3 m (world_enemy_group enterBattleRange), stop next to them
ELITE_THRESHOLD = 3
# A walk that ends this close fights from there: the last metres blocked, or the fight pushed the character
ELITE_NEAR = 12
# Big map markers of elites the server places (MapMarkerType): 未知气息·头目, 未知气息·影
RANDOM_ELITE_MARKERS = (26, 28)


class FightTarget(NamedTuple):
    # Name in the logs
    name: str
    plane: int
    # World (x, z)
    position: tuple


def elite_options():
    """
    Returns:
        list[WorldBoss]: Elites (头目) of the open world, by map
    """
    return sorted([b for b in WorldBoss.all() if b.kind == 'elite'], key=lambda b: (b.plane_id, b.id))


class WorldFight(FieldCombat, World):
    """
    Beat elites (头目) of the open world: what the daily 击败或星结1只头目或特异体奇波 asks for,
    and their drops.
    """

    def world_fight_target(self, target):
        """
        Go to an elite and fight it.

        Args:
            target (FightTarget):

        Returns:
            str: Result of field_fight(), or 'unreachable'

        Pages:
            in: Any
            out: page_main
        """
        logger.hr(f'World fight {target.name} ({target.position[0]:.0f}, {target.position[1]:.0f})', level=1)
        if not self.world_goto(target.plane, target.position, threshold=ELITE_THRESHOLD):
            here = self.minimap.position
            distance = math.dist(here, target.position) if here is not None else math.inf
            if distance > ELITE_NEAR:
                logger.warning(f'{target.name} not reached')
                return 'unreachable'
            logger.info(f'{target.name} is {distance:.1f} m away, fight from here')
        return self.field_fight()

    def world_fight_fixed(self):
        """
        Returns:
            list[FightTarget]: The elites of the settings, at their fixed places
        """
        targets = []
        for name in self.config.WorldFight.Elites:
            boss = WorldBoss.find(name)
            targets.append(FightTarget(boss.cn, boss.plane_id, boss.position))
        return targets

    def world_fight_reach(self, target):
        """
        Returns:
            float: Metres from the nearest teleport landing to the target, straight
        """
        teleport = nearest_teleport(target.plane, target.position, exclude=self.teleport_locked)
        if teleport is None:
            return math.inf
        return math.dist(teleport.landing, target.position)

    def world_fight_targets(self):
        """
        Returns:
            list[FightTarget]: Elites to visit, in order: the ones the server placed, found on the big map of
                the maps of the settings, then the fixed ones of the settings

        Pages:
            in: Any
            out: page_bigmap
        """
        fixed = self.world_fight_fixed()
        kinds = [MapMarkerType.find(k) for k in RANDOM_ELITE_MARKERS]
        targets = []
        for plane in sorted({t.plane for t in fixed}):
            for marker in self.bigmap_scan(MapPlane.find(plane), kinds=kinds):
                # The scan also returns the static markers of its views and overlays it cannot name.
                # 头目 and 影 alike: a name label at the edge of a view can make one look like the other
                if marker.kind is None or marker.kind.id not in RANDOM_ELITE_MARKERS or marker.position is None:
                    continue
                targets.append(FightTarget(marker.kind.cn, plane, marker.position))
        logger.attr('WorldFightMarkers', len(targets))
        # The server places them anywhere, the one with the shortest walk first
        targets.sort(key=self.world_fight_reach)
        return targets + fixed

    @alasio_task('WorldFight')
    def run(self):
        wanted = self.config.WorldFight.Count
        beaten = 0
        for target in self.world_fight_targets():
            result = self.world_fight_target(target)
            logger.attr(f'WorldFight {target.name}', result)
            if result == 'win':
                beaten += 1
                if beaten >= wanted:
                    break
        logger.attr('WorldFightBeaten', beaten)
        self.ui_goto_main()
        if beaten:
            self.config.task_call('DailyQuest', force_call=False)
            self.config.task_call('BattlePass', force_call=False)
        self.config.task_delay(server_update=True)
