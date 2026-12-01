from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.dungeon.page.asset import (
    DUNGEON_TAB_BOSS,
    DUNGEON_TAB_MATERIAL,
    DUNGEON_TAB_WEAPON,
)
from module.ocr.ocr import Digit, Ocr
from module.ui.switch import Switch
from tasks.base.page import page_dungeon_daily
from tasks.combat.combat import Combat
from tasks.combat.difficulty import CombatDifficulty, DifficultyBar
from tasks.combat.stamina import STAMINA_MINUTES
from tasks.dungeon.stage import find_stage

DUNGEON_TAB = Switch('DungeonTab', is_selector=True)
DUNGEON_TAB.add_state('material', DUNGEON_TAB_MATERIAL)
DUNGEON_TAB.add_state('boss', DUNGEON_TAB_BOSS)
DUNGEON_TAB.add_state('weapon', DUNGEON_TAB_WEAPON)

DUNGEON_DIFFICULTY = DifficultyBar('DungeonDifficulty', first=(893, 235))
# Detail panel on the right of the catalog
OCR_DUNGEON_TITLE = (930, 150, 1140, 198)
# 领取奖励需要消耗 [icon] 30
OCR_DUNGEON_COST = (986, 409, 1030, 437)
DUNGEON_COST_DEFAULT = 30


class Dungeon(Combat, CombatDifficulty):
    def dungeon_title(self):
        text = Ocr(OCR_DUNGEON_TITLE, name='DungeonTitle').ocr_single_line(self.device.image)
        return text.replace(' ', '')

    def dungeon_stage_set(self, stage, skip_first_screenshot=True):
        """
        Args:
            stage (DungeonStage):

        Pages:
            in: page_dungeon_daily
            out: page_dungeon_daily, stage selected
        """
        logger.hr('Dungeon stage set', level=2)
        DUNGEON_TAB.set(stage.tab, main=self)
        click_timer = Timer(2, count=3)
        for _ in self.loop(skip_first=skip_first_screenshot):
            if self.dungeon_title() == stage.cn:
                logger.info(f'Stage selected: {stage.name}')
                break
            if click_timer.reached():
                self.device.click(stage.card)
                click_timer.reset()
                continue

    def dungeon_get_cost(self):
        """
        Returns:
            int: Stamina of one claim
        """
        cost = Digit(OCR_DUNGEON_COST, name='DungeonCost').ocr_single_line(self.device.image)
        if cost not in (10, 20, 30, 40, 50, 60):
            logger.warning(f'Unexpected dungeon cost {cost}, assume {DUNGEON_COST_DEFAULT}')
            cost = DUNGEON_COST_DEFAULT
        logger.attr('DungeonCost', cost)
        return cost

    def dungeon_weekly_reserve(self):
        """
        Keep the stamina of the weekly remnant while it still has claims this week,
        Weekly runs before Dungeon when both are due.

        Returns:
            int:
        """
        if not self.config.is_task_enabled('Weekly'):
            return 0
        self.config.WeeklyRemnant.update()
        if self.config.WeeklyRemnant.Value <= 0:
            return 0
        return 40

    def dungeon_stamina_delay(self, stamina, cost, reserve):
        """
        Wait until the next run is affordable, or the daily reset if sooner.
        """
        if stamina is None:
            stamina = 0
        need = cost + reserve - stamina
        if need <= 0:
            # Affordable but not wanted, the daily limit is reached
            self.config.task_delay(server_update=True)
            return
        minute = need * STAMINA_MINUTES
        logger.info(f'Stamina {stamina}, next run needs {cost + reserve}, wait {minute} min')
        self.config.task_delay(minute=minute, server_update=True)

    def dungeon_call_quests(self):
        # Runs earn activity, let the reward tasks claim it when they exist
        for task in ['DailyQuest', 'BattlePass']:
            try:
                self.config.task_call(task, force_call=False)
            except Exception as e:
                logger.warning(f'Cannot call {task}: {e}')

    @alasio_task('Dungeon')
    def run(self):
        stage = find_stage(self.config.Dungeon.Stage)
        logger.attr('DungeonStage', stage.name)
        self.config.DungeonRunsToday.update()
        limit = 0
        if self.config.Dungeon.MaxRuns:
            limit = self.config.Dungeon.MaxRuns - self.config.DungeonRunsToday.Value
            if limit <= 0:
                logger.info('Reached the max runs of today')
                self.config.task_delay(server_update=True)
                return

        self.combat_leftover()
        self.ui_ensure(page_dungeon_daily)
        self.dungeon_stage_set(stage)
        self.difficulty_set(DUNGEON_DIFFICULTY, self.config.Dungeon.Difficulty)
        cost = self.dungeon_get_cost()
        reserve = self.config.Dungeon.StaminaReserve + self.dungeon_weekly_reserve()

        done = self.combat(cost=cost, limit=limit, reserve=reserve)
        if done:
            self.config.DungeonRunsToday.add(done)
            self.dungeon_call_quests()
        if self.combat_defeated:
            logger.error(f'Lost the fight of {stage.name} {self.config.Dungeon.Difficulty}, '
                         f'the team is not strong enough, please choose a lower difficulty')
            self.config.task_delay(server_update=True)
            return

        if self.config.Dungeon.MaxRuns and self.config.DungeonRunsToday.Value >= self.config.Dungeon.MaxRuns:
            self.config.task_delay(server_update=True)
            return
        stamina = self.stamina_get()
        self.dungeon_stamina_delay(stamina, cost=cost, reserve=reserve)
