from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from tasks.combat.field import FieldCombat
from tasks.map.world.world import World
from tasks.world.keywords import WorldBoss

# Elites start a fight within 3 m (world_enemy_group enterBattleRange), stop next to them
ELITE_THRESHOLD = 3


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

    def world_fight_elite(self, boss):
        """
        Go to an elite and fight it.

        Args:
            boss (WorldBoss):

        Returns:
            str: Result of field_fight(), or 'unreachable'

        Pages:
            in: Any
            out: page_main
        """
        logger.hr(f'World fight {boss.cn}', level=1)
        if not self.world_goto(boss.plane_id, boss.position, threshold=ELITE_THRESHOLD):
            logger.warning(f'{boss.cn} not reached')
            return 'unreachable'
        return self.field_fight()

    @alasio_task('WorldFight')
    def run(self):
        wanted = self.config.WorldFight.Count
        beaten = 0
        for name in self.config.WorldFight.Elites:
            boss = WorldBoss.find(name)
            result = self.world_fight_elite(boss)
            logger.attr(f'WorldFight {boss.cn}', result)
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
