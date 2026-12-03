from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import getnow
from alasio.logger import logger

from assets.kiboduel.asset import DUEL_DEFEAT, DUEL_FORFEIT_CHECK, DUEL_PAUSE
from tasks.base.page import page_duel_editor, page_duel_prep
from tasks.kiboduel.duel import KiboDuelUI
from tasks.map.world.world import World

# 燎焰, a duelist of 新芽山谷 a short walk from the landing 狼嚎平原·星脉节点 (spawner 8004275, worldmap_100):
# his first challenge (kibo_duel 1001, Lv.20) is offered as long as it is not won
DUELIST_PLANE = 100000
DUELIST = (-208.10, -567.08)
# Taking part is what the quests count, a given up duel counts (seen live): 参与1次 (daily), 参与3次 (weekly,
# activity and battle pass). Auto battle is locked below the region level III, which only wins raise
WEEKLY_RESET = 'weekday1-04:00'


def duels_needed(daily, weekly, days_left):
    """
    Args:
        daily (int): Duels the daily target still misses
        weekly (int): Duels the weekly target still misses
        days_left (int): Daily runs left in the week after today's

    Returns:
        int: Duels to take part in today: one a day reaches the weekly target on the days left,
            more only when the week is short of days
    """
    return max(daily, weekly - days_left, 0)


class KiboDuel(KiboDuelUI, World):
    def duel_need(self):
        """
        Returns:
            int: Duels to take part in now
        """
        self.config.KiboDuelToday.update()
        self.config.KiboDuelWeek.update()
        today = self.config.KiboDuelToday.Value
        week = self.config.KiboDuelWeek.Value
        daily = max(self.config.KiboDuel.DailyTarget - today, 0)
        weekly = max(self.config.KiboDuel.WeeklyTarget - week, 0)
        # Daily runs left in the week after today's
        left = (self.config.servertime.get_next_update(WEEKLY_RESET) - getnow()).days
        need = duels_needed(daily, weekly, left)
        logger.attr('KiboDuel', f'today {today}, week {week}, days left {left}, need {need}')
        return need

    def duel_leftover(self):
        """
        A duel, its dialog or its result left on screen by an interrupted run: give it up and leave,
        like combat_leftover(). Other tasks leave it through the popup handling and the page graph.

        Returns:
            bool: If a duel was left over, it was taken part in
        """
        self.device.screenshot()
        if not (self.appear(DUEL_PAUSE) or self.appear(DUEL_FORFEIT_CHECK) or self.appear(DUEL_DEFEAT)):
            return False
        logger.hr('Duel leftover', level=2)
        self.duel_forfeit()
        self.ui_goto_main()
        return True

    def duel_once(self):
        """
        Go to the duelist, take part in one duel and give it up.

        Returns:
            bool: If a duel was taken part in

        Pages:
            in: Any
            out: page_main
        """
        if not (self.ui_page_appear(page_duel_prep) or self.ui_page_appear(page_duel_editor)):
            if not self.world_goto(DUELIST_PLANE, DUELIST, threshold=2.0):
                logger.warning('Duelist not reached')
                return False
            if not self.duel_talk():
                return False
        if not self.duel_start():
            return False
        if not self.duel_forfeit():
            return False
        self.ui_goto_main()
        return True

    @alasio_task('KiboDuel')
    def run(self):
        need = self.duel_need()
        if need <= 0:
            logger.info('Duel targets reached')
            self.config.task_delay(server_update=True)
            return

        done = 0
        while done < need:
            if self.duel_leftover():
                pass
            elif not self.duel_once():
                break
            done += 1
            with self.config.batch_set():
                self.config.KiboDuelToday.add()
                self.config.KiboDuelWeek.add()
        logger.attr('KiboDuelDone', done)
        self.ui_goto_main()
        if done:
            self.config.task_call('DailyQuest', force_call=False)
            self.config.task_call('BattlePass', force_call=False)
        if done >= need:
            self.config.task_delay(server_update=True)
        else:
            # The duelist was not reached or the duel did not start, try again later today
            self.config.task_delay(minute=60, server_update=True)
