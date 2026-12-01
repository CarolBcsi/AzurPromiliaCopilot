from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from module.base.button import ClickButton
from module.ocr.ocr import Digit, DigitCounter
from tasks.base.page import page_weekly_remnant
from tasks.combat.combat import Combat
from tasks.combat.difficulty import CombatDifficulty, DifficultyBar
from tasks.combat.stamina import STAMINA_MINUTES

WEEKLY_DIFFICULTY = DifficultyBar('WeeklyDifficulty', first=(891, 268))
# Pill 本周剩余次数：N/3 left of the stamina, it moves with the digit count of the stamina
OCR_WEEKLY_REMAIN = (815, 26, 1008, 52)
# The same pill on the chest popup
OCR_WEEKLY_REMAIN_CHEST = (870, 30, 1080, 62)
# 领取奖励需消耗 [icon] 40
OCR_WEEKLY_COST = (960, 466, 1000, 494)
WEEKLY_COST_DEFAULT = 40
WEEKLY_TOTAL = 3
# Boss cards at the bottom left
WEEKLY_BOSSES = {
    'DarkFlameBeast': ClickButton((120, 625, 265, 660), name='WEEKLY_DARK_FLAME_BEAST'),
}


class WeeklyRemainCounter(DigitCounter):
    def after_process(self, result):
        result = super().after_process(result)
        # 本周剩余次数：2/3, keep the counter only
        return result.replace(' ', '').split(':')[-1]


class Weekly(Combat, CombatDifficulty):
    def weekly_remain_get(self, chest=False, skip_first_screenshot=True):
        """
        Pages:
            in: page_weekly_remnant, or the chest popup if chest=True

        Returns:
            int | None: Claims left this week
        """
        area = OCR_WEEKLY_REMAIN_CHEST if chest else OCR_WEEKLY_REMAIN
        ocr = WeeklyRemainCounter(area, name='WeeklyRemain')
        for _ in self.loop(skip_first=skip_first_screenshot, timeout=2):
            current, _, total = ocr.ocr_single_line(self.device.image)
            if total == WEEKLY_TOTAL and current <= total:
                logger.attr('WeeklyRemain', current)
                self.config.WeeklyRemnant.set(current, error='cap')
                return current
        logger.warning('Weekly remain not readable')
        return None

    def weekly_get_cost(self):
        cost = Digit(OCR_WEEKLY_COST, name='WeeklyCost').ocr_single_line(self.device.image)
        if cost not in (20, 30, 40, 50, 60):
            logger.warning(f'Unexpected weekly cost {cost}, assume {WEEKLY_COST_DEFAULT}')
            cost = WEEKLY_COST_DEFAULT
        logger.attr('WeeklyCost', cost)
        return cost

    def weekly_select(self):
        """
        Pages:
            in: page_weekly_remnant
            out: page_weekly_remnant, boss and difficulty selected
        """
        boss = WEEKLY_BOSSES[self.config.Weekly.Boss]
        self.device.click(boss)
        self.difficulty_set(WEEKLY_DIFFICULTY, self.config.Weekly.Difficulty, skip_first_screenshot=False)

    def _combat_chest_decide(self):
        # Re-check the claims on the chest, a claim of another device may have used one
        remain = self.weekly_remain_get(chest=True)
        if remain == 0:
            logger.warning('No weekly claim left, leave the chest')
            self.combat_done += 1
            return False
        return super()._combat_chest_decide()

    def weekly_delay_monday(self):
        logger.info('No weekly claim left, wait for next week')
        self.config.task_delay(server_update='weekday1-04:00')

    @alasio_task('Weekly')
    def run(self):
        self.combat_leftover()
        self.ui_ensure(page_weekly_remnant)
        remain = self.weekly_remain_get()
        if remain == 0:
            self.weekly_delay_monday()
            return

        self.weekly_select()
        cost = self.weekly_get_cost()
        done = self.combat(cost=cost, limit=remain or WEEKLY_TOTAL)
        if done:
            for task in ['DailyQuest', 'BattlePass']:
                try:
                    self.config.task_call(task, force_call=False)
                except Exception as e:
                    logger.warning(f'Cannot call {task}: {e}')
        if self.combat_defeated:
            logger.error(f'Lost the fight of the weekly remnant {self.config.Weekly.Difficulty}, '
                         f'the team is not strong enough, please choose a lower difficulty')
            self.config.task_delay(server_update='04:00')
            return

        remain = self.weekly_remain_get()
        if remain == 0:
            self.weekly_delay_monday()
            return
        stamina = self.stamina_get()
        if stamina is None:
            stamina = 0
        need = max(cost - stamina, 1)
        logger.info(f'Stamina {stamina}, a weekly claim needs {cost}, wait {need * STAMINA_MINUTES} min')
        self.config.task_delay(minute=need * STAMINA_MINUTES, server_update='weekday1-04:00')
