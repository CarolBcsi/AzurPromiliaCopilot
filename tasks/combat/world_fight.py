from typing import NamedTuple

from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from tasks.combat.field import FieldCombat
from tasks.map.world.world import World
from tasks.world.keywords import WorldBoss

# Elites start a fight within 3 m (world_enemy_group enterBattleRange), stop next to them
ELITE_THRESHOLD = 3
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
        logger.hr(f'World fight {target.name}', level=1)
        if not self.world_goto(target.plane, target.position, threshold=ELITE_THRESHOLD):
            logger.warning(f'{target.name} not reached')
            return 'unreachable'
        return self.field_fight()

    def world_fight_targets(self):
        """
        Returns:
            list[FightTarget]: Elites to visit, in order: the ones of the settings at their fixed places.
                The elites the server places (big map markers RANDOM_ELITE_MARKERS) come first once the
                big map scan is on main.
        """
        targets = []
        for name in self.config.WorldFight.Elites:
            boss = WorldBoss.find(name)
            targets.append(FightTarget(boss.cn, boss.plane_id, boss.position))
        return targets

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
