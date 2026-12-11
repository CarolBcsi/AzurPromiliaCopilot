import difflib

from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from alasio.base.timer import Timer

from module.base.lang import game_lang
from module.ocr.keyword import names_of, normalize
from module.ocr.ocr import Digit, DigitCounter, Ocr
from tasks.base.page import page_weekly_remnant
from tasks.combat.combat import Combat
from tasks.combat.difficulty import DIFFICULTY_NAMES, CombatDifficulty, DifficultyBar
from tasks.combat.stamina import STAMINA_MINUTES
from tasks.weekly.keywords import WeeklyBoss

WEEKLY_DIFFICULTY = DifficultyBar('WeeklyDifficulty', first=(891, 268))
# Pill 本周剩余次数：N/3 left of the stamina, it moves with the digit count of the stamina
OCR_WEEKLY_REMAIN = (815, 26, 1008, 52)
# The same pill on the chest popup
OCR_WEEKLY_REMAIN_CHEST = (870, 30, 1080, 62)
# 领取奖励需消耗 [icon] 40
OCR_WEEKLY_COST = (960, 466, 1000, 494)
WEEKLY_TOTAL = 3
# Boss cards at the bottom left, one per unlocked boss
OCR_WEEKLY_CARDS = (30, 560, 330, 665)
# Boss name in the detail panel
# the JP names are wider: シャドウブレイズ
OCR_WEEKLY_TITLE = (890, 150, 1170, 200)


def boss_named(title, boss):
    """
    Args:
        title (str): The title of the boss on screen, in the language of the game
        boss (WeeklyBoss):

    Returns:
        bool: If it is this boss. A JP title may lose a glyph to the OCR (シャドウブレイズ -> ャドウブレイ).
    """
    text = normalize(title)
    names = names_of(boss.cn)
    if text in names:
        return True
    return game_lang() == 'jp' and len(text) >= 4 and any(
        difflib.SequenceMatcher(None, text, name).ratio() >= 0.8 for name in names[1:])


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

    def weekly_get_cost(self, boss, difficulty):
        expected = boss.stage(difficulty).cost[0][2]
        cost = Digit(OCR_WEEKLY_COST, name='WeeklyCost').ocr_single_line(self.device.image)
        if cost != expected:
            logger.warning(f'Weekly cost on screen is {cost}, the game data says {expected}')
            cost = expected
        logger.attr('WeeklyCost', cost)
        return cost

    def weekly_boss_set(self, boss, skip_first_screenshot=True):
        """
        Args:
            boss (WeeklyBoss):

        Returns:
            bool: If selected, False if the boss is not unlocked

        Pages:
            in: page_weekly_remnant
        """
        click_timer = Timer(2, count=3)
        for _ in self.loop(skip_first=skip_first_screenshot, timeout=15):
            title = Ocr(OCR_WEEKLY_TITLE, name='WeeklyTitle').ocr_single_line(self.device.image)
            if boss_named(title, boss):
                logger.info(f'Boss selected: {boss.cn}')
                return True
            if click_timer.reached():
                for card in Ocr(OCR_WEEKLY_CARDS, name='WeeklyCards').detect_and_ocr(self.device.image):
                    if WeeklyBoss.find_ocr(card.ocr_text) == boss:
                        self.device.click(card.button)
                        break
                click_timer.reset()
        logger.warning(f'Boss {boss.cn} not found')
        return False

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

        boss = WeeklyBoss.find(self.config.Weekly.Boss)
        if not self.weekly_boss_set(boss):
            logger.error(f'Weekly boss {boss.cn} is not unlocked, please choose another one')
            self.config.task_delay(server_update='weekday1-04:00')
            return
        name = self.difficulty_set(WEEKLY_DIFFICULTY, self.config.Weekly.Difficulty)
        cost = self.weekly_get_cost(boss, DIFFICULTY_NAMES.index(name) + 1)
        done = self.combat(cost=cost, limit=remain or WEEKLY_TOTAL)
        if done:
            self.combat_call_quests()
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
