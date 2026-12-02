from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.combat.prepare.asset import DIFFICULTY_LOCK
from assets.dungeon.page.asset import (
    DUNGEON_TAB_BOSS,
    DUNGEON_TAB_MATERIAL,
    DUNGEON_TAB_WEAPON,
)
from module.ocr.ocr import Digit, Ocr
from module.ui.switch import Switch
from tasks.base.page import page_dungeon_daily, page_main, page_main_quest
from tasks.combat.difficulty import DIFFICULTY_NAMES, CombatDifficulty, DifficultyBar
from tasks.combat.potion import StaminaPotion
from tasks.combat.stamina import STAMINA_MINUTES
from tasks.combat.team import CombatTeam
from tasks.dungeon.keywords import DailyDungeon
from tasks.dungeon.main_quest import MAIN_QUEST_COST, MainQuest

DUNGEON_TAB = Switch('DungeonTab', is_selector=True)
DUNGEON_TAB.add_state('DailyDungeonTab_1', DUNGEON_TAB_MATERIAL)
DUNGEON_TAB.add_state('DailyDungeonTab_2', DUNGEON_TAB_BOSS)
DUNGEON_TAB.add_state('DailyDungeonTab_3', DUNGEON_TAB_WEAPON)

# Difficulty bar of the detail panel, I of a 6-difficulty stage is at x=893, the bar
# is shorter for stages with fewer difficulties
DIFFICULTY_AREA = (850, 215, 1235, 258)
DIFFICULTY_PITCH = 55.6
DIFFICULTY_Y = 235
# Stage names on the capsule cards, the card list scrolls horizontally
OCR_DUNGEON_CARDS = (40, 385, 710, 525)
# Detail panel on the right of the catalog
OCR_DUNGEON_TITLE = (930, 150, 1140, 198)
# 领取奖励需要消耗 [icon] 30
OCR_DUNGEON_COST = (985, 409, 1030, 437)


def difficulty_lower(losses, fallback, losses_per_step):
    """
    How far below the configured difficulty to fight after lost fights: one step
    every `losses_per_step` losses of the day.

    Args:
        losses (int): Fights lost today
        fallback (bool): The setting to lower the difficulty, False to never lower it
        losses_per_step (int):

    Returns:
        int: Difficulties below the configured one
    """
    if not fallback:
        return 0
    return losses // max(losses_per_step, 1)


class Dungeon(MainQuest, CombatDifficulty, CombatTeam, StaminaPotion):
    def dungeon_title(self):
        text = Ocr(OCR_DUNGEON_TITLE, name='DungeonTitle').ocr_single_line(self.device.image)
        return text.replace(' ', '')

    def dungeon_cards(self, dungeon):
        """
        Returns:
            dict[DailyDungeon, BoxedResult]: Visible cards of the tab of `dungeon`
        """
        candidates = [d for d in DailyDungeon.all() if d.tab == dungeon.tab]
        cards = {}
        for result in Ocr(OCR_DUNGEON_CARDS, name='DungeonCards').detect_and_ocr(self.device.image):
            keyword = DailyDungeon.find_ocr(result.ocr_text, candidates=candidates)
            if keyword is not None:
                cards[keyword] = result
        return cards

    def dungeon_stage_set(self, dungeon, skip_first_screenshot=True):
        """
        Args:
            dungeon (DailyDungeon):

        Pages:
            in: page_dungeon_daily
            out: page_dungeon_daily, stage selected
        """
        logger.hr('Dungeon stage set', level=2)
        DUNGEON_TAB.set(dungeon.tab_keyword.name, main=self)
        order = sorted([d for d in DailyDungeon.all() if d.tab == dungeon.tab], key=lambda d: d.sort)
        click_timer = Timer(2, count=3)
        for _ in self.loop(skip_first=skip_first_screenshot, timeout=40):
            if self.dungeon_title() == dungeon.cn:
                logger.info(f'Stage selected: {dungeon.cn}')
                return True
            if not click_timer.reached():
                continue
            cards = self.dungeon_cards(dungeon)
            if dungeon in cards:
                self.device.click(cards[dungeon].button)
            elif cards:
                # Scroll the card list toward the target
                visible = [order.index(d) for d in cards]
                if order.index(dungeon) > max(visible):
                    self.device.drag((600, 300), (150, 300), name='DUNGEON_CARD_NEXT')
                else:
                    self.device.drag((150, 300), (600, 300), name='DUNGEON_CARD_PREV')
            click_timer.reset()
        logger.warning(f'Stage {dungeon.cn} not selected')
        return False

    def dungeon_difficulty_bar(self, dungeon):
        """
        The bar has one slot per difficulty of the stage, the locked ones are at its right end
        """
        count = len(dungeon.difficulties)
        locks = [(lock.area[0] + lock.area[2]) / 2
                 for lock in self.match_multi(DIFFICULTY_LOCK, search=DIFFICULTY_AREA)]
        if locks:
            first = max(locks) - (count - 1) * DIFFICULTY_PITCH
        else:
            first = 893 + (6 - count) * 22
        return DifficultyBar('DungeonDifficulty', first=(int(round(first)), DIFFICULTY_Y),
                             pitch=DIFFICULTY_PITCH, count=count)

    def dungeon_difficulty_top(self, dungeon, difficulty):
        """
        Args:
            dungeon (DailyDungeon):
            difficulty (str): The configured one, 'highest' or I, II ... VI

        Returns:
            tuple[DifficultyBar, int]: The difficulty bar, and the slot of the configured difficulty on it,
                0 is the first slot, capped to the unlocked ones
        """
        bar = self.dungeon_difficulty_bar(dungeon)
        unlocked = self.difficulty_unlocked(bar)
        if difficulty == 'highest':
            index = unlocked - 1
        else:
            # Slot index of the bar, some stages start at II or IV
            wanted = DIFFICULTY_NAMES.index(difficulty) + 1
            available = [i for i, d in enumerate(dungeon.difficulties) if d <= wanted]
            if not available:
                logger.warning(f'{dungeon.cn} has no difficulty {difficulty}, '
                               f'use {DIFFICULTY_NAMES[dungeon.difficulties[0] - 1]}')
                available = [0]
            index = min(available[-1], unlocked - 1)
        return bar, max(index, 0)

    def dungeon_difficulty_set(self, dungeon, difficulty, lower=0):
        """
        Args:
            dungeon (DailyDungeon):
            difficulty (str): 'highest' or I, II ... VI
            lower (int): Use the difficulty this many below it, after lost fights

        Returns:
            int | None: Difficulty selected, 1 is I. None if `lower` goes below the lowest one
        """
        bar, index = self.dungeon_difficulty_top(dungeon, difficulty)
        index -= lower
        if index < 0:
            return None
        selected = self.difficulty_set(bar, DIFFICULTY_NAMES[index])
        return dungeon.difficulties[DIFFICULTY_NAMES.index(selected)]

    def dungeon_fallback_stage(self, dungeon):
        """
        Returns:
            DailyDungeon | None: The stage to use once `dungeon` was lost on every difficulty today
        """
        conf = self.config.Dungeon
        if not conf.Fallback or conf.FallbackStage == 'none':
            return None
        if conf.FallbackStage == 'next':
            order = sorted([d for d in DailyDungeon.all() if d.tab == dungeon.tab], key=lambda d: d.sort)
            stage = order[(order.index(dungeon) + 1) % len(order)]
        else:
            stage = DailyDungeon.find(conf.FallbackStage)
        return None if stage == dungeon else stage

    def dungeon_select(self, dungeon, losses):
        """
        Select the stage and the difficulty to fight: the configured ones, a lower difficulty every
        FallbackLosses fights lost today, then the fallback stage once every difficulty was lost.

        Args:
            dungeon (DailyDungeon): The configured stage
            losses (int): Fights lost, see dungeon_losses()

        Returns:
            tuple[DailyDungeon, int] | None: Stage and difficulty (1 is I) selected,
                None if nothing is left to try today

        Pages:
            in: page_dungeon_daily
            out: page_dungeon_daily, stage and difficulty selected
        """
        conf = self.config.Dungeon
        for stage in (dungeon, self.dungeon_fallback_stage(dungeon)):
            if stage is None:
                break
            if not self.dungeon_stage_set(stage):
                logger.error(f'Stage {stage.cn} is not available, please choose another one')
                return None
            if stage != dungeon:
                logger.warning(f'{dungeon.cn} was lost on every difficulty today, '
                               f'use {stage.cn} for the rest of the day')
            _, top = self.dungeon_difficulty_top(stage, conf.Difficulty)
            lower = difficulty_lower(losses, conf.Fallback, conf.FallbackLosses)
            if lower <= top:
                if lower:
                    logger.warning(f'{losses} lost fights of {stage.cn} count, use difficulty '
                                   f'{DIFFICULTY_NAMES[top - lower]} for the rest of the day')
                difficulty = self.dungeon_difficulty_set(stage, conf.Difficulty, lower=lower)
                return stage, difficulty
            # Every difficulty of this stage was lost, the losses beyond them go to the next stage
            losses -= conf.FallbackLosses * (top + 1)
        logger.error(f'Lost the fights of {dungeon.cn} on every difficulty today, try again tomorrow')
        return None

    def dungeon_losses(self):
        """
        Returns:
            int: Losses that pick the stage and the difficulty (see dungeon_select): the fights lost today,
                plus, from the first loss of a day on, the losses of the day of the last won fight. A stage
                that keeps losing (银光闪闪 since 12-02) is tried once a day, then the fallback that won.
        """
        losses = self.config.DungeonLossesToday.Value
        start = self.config.Dungeon.FallbackStart
        if losses and start and self.config.Dungeon.Fallback:
            return losses + start - 1
        return losses

    def dungeon_prepare(self, dungeon, reserve, losses=None):
        """
        Select the stage and difficulty to fight on the catalog. When a run is affordable, put the
        configured member on the field first: a commission starts with the character on the field
        in the world.

        Args:
            dungeon (DailyDungeon): The configured stage
            reserve (int): Stamina to keep
            losses (int): Losses that pick the difficulty, None for dungeon_losses()

        Returns:
            tuple[DailyDungeon, int, int] | None: Stage, difficulty (1 is I) and the stamina of one claim,
                None if nothing is left to try today

        Pages:
            in: Any
            out: page_dungeon_daily, stage and difficulty selected
        """
        if losses is None:
            losses = self.dungeon_losses()
        self.ui_ensure(page_dungeon_daily)
        selected = self.dungeon_select(dungeon, losses)
        if selected is None:
            return None
        stage, difficulty = selected
        cost = self.dungeon_get_cost(stage, difficulty)
        slot = self.config.Dungeon.ActiveSlot
        if not slot:
            return stage, difficulty, cost
        stamina = self.stamina_get()
        if stamina is None or stamina < cost + reserve:
            return stage, difficulty, cost
        self.ui_ensure(page_main)
        self.team_active_set(slot)
        # The catalog keeps its selection, this only checks it again
        self.ui_ensure(page_dungeon_daily)
        selected = self.dungeon_select(dungeon, losses)
        if selected is None:
            return None
        stage, difficulty = selected
        return stage, difficulty, cost

    def dungeon_week_counter(self, stage):
        """
        Returns:
            The weekly counter of the tab of a stage (DungeonWeekWeapon, DungeonWeekMaterial),
                None for 首领挑战 that no weekly task asks for
        """
        if stage.tab == 3:
            return self.config.DungeonWeekWeapon
        if stage.tab == 1:
            return self.config.DungeonWeekMaterial
        return None

    def dungeon_weekly_plan(self, dungeon):
        """
        Runs the weekly tasks of the battle pass still ask for (完成5次日常委托-武备获取 / -基础材料).
        The tab of the configured stage gets its runs from that stage.

        Args:
            dungeon (DailyDungeon): The configured stage

        Returns:
            list[tuple[DailyDungeon, int]]: Stage and runs to do this week, before the configured stage
        """
        conf = self.config.Dungeon
        plan = []
        if not conf.WeeklyRuns:
            return plan
        self.config.DungeonWeeklyLosses.update()
        if self.config.DungeonWeeklyLosses.Value:
            logger.info('A weekly run was lost today, the weekly runs wait for tomorrow')
            return plan
        for name in (conf.WeeklyWeapon, conf.WeeklyMaterial):
            if name == 'none':
                continue
            stage = DailyDungeon.find(name)
            if stage.tab == dungeon.tab:
                continue
            counter = self.dungeon_week_counter(stage)
            counter.update()
            need = conf.WeeklyRuns - counter.Value
            if need > 0:
                plan.append((stage, need))
        return plan

    def dungeon_weekly_run(self, stage, need, reserve):
        """
        Runs of a stage for the weekly tasks, at its highest unlocked difficulty. A lost fight leaves the
        weekly runs for the next day (DungeonWeeklyLosses), the task runs several times a day.

        Returns:
            tuple[int, bool]: Runs claimed, and False if the stamina ran out before the runs were done
        """
        logger.hr(f'Dungeon weekly {stage.cn}', level=1)
        logger.info(f'{stage.cn}: {need} runs of the week left')
        cost = max(stage.stage(d).stamina for d in stage.difficulties)
        self.potion_run(need=cost + reserve)
        prepared = self.dungeon_prepare(stage, reserve, losses=0)
        if prepared is None:
            return 0, True
        _, _, cost = prepared
        self.combat(cost=cost, limit=need, reserve=reserve)
        self.dungeon_claimed_add(stage)
        if self.combat_defeated:
            logger.warning(f'Lost the fight of {stage.cn}, the weekly runs wait for tomorrow')
            self.config.DungeonWeeklyLosses.add()
            return self.combat_claimed, True
        return self.combat_claimed, self.combat_claimed >= need

    def dungeon_main_quest_need(self):
        """
        Returns:
            int: Runs of the main quest the weekly task 完成5次主线委托 still asks for
        """
        conf = self.config.Dungeon
        if not conf.WeeklyRuns or conf.WeeklyMainQuest == 'none':
            return 0
        self.config.DungeonWeeklyLosses.update()
        if self.config.DungeonWeeklyLosses.Value:
            return 0
        self.config.MainQuestWeek.update()
        return max(conf.WeeklyRuns - self.config.MainQuestWeek.Value, 0)

    def dungeon_main_quest_run(self, need, reserve):
        """
        Runs of the configured main quest stage, a stage the player cleared already.

        Returns:
            tuple[int, bool]: Runs claimed, and False if the stamina ran out before the runs were done

        Pages:
            in: Any
            out: page_main_quest
        """
        code = self.config.Dungeon.WeeklyMainQuest
        logger.hr(f'Main quest {code}', level=1)
        logger.info(f'Main quest {code}: {need} runs of the week left')
        self.potion_run(need=MAIN_QUEST_COST + reserve)
        if self.config.Dungeon.ActiveSlot:
            self.ui_ensure(page_main)
            self.team_active_set(self.config.Dungeon.ActiveSlot)
        self.ui_ensure(page_main_quest)
        stamina = self.stamina_get()
        if stamina is None or stamina < MAIN_QUEST_COST + reserve:
            logger.info(f'Stamina {stamina}, not enough for the main quest')
            return 0, False
        if not self.main_quest_stage_set(code):
            logger.error(f'Main quest {code} not found, please choose a stage you cleared')
            return 0, True
        self.main_quest_running = True
        try:
            self.combat(cost=MAIN_QUEST_COST, limit=need, reserve=reserve)
        finally:
            self.main_quest_running = False
        if self.combat_claimed:
            self.config.DungeonRunsToday.add(self.combat_claimed)
            self.config.MainQuestWeek.update()
            self.config.MainQuestWeek.add(self.combat_claimed)
        self.main_quest_leave()
        if self.combat_defeated:
            logger.warning(f'Lost the fight of main quest {code}, the weekly runs wait for tomorrow')
            self.config.DungeonWeeklyLosses.add()
            return self.combat_claimed, True
        return self.combat_claimed, self.combat_claimed >= need

    def dungeon_weekly_runs(self, dungeon, reserve):
        """
        Returns:
            list[tuple[callable, int]]: The weekly runs to do before the configured stage, each a function of
                the runs wanted that returns (claimed, enough), and the runs wanted.
                The main quest first, its stage is the easiest of them.
        """
        runs = []
        need = self.dungeon_main_quest_need()
        if need:
            runs.append((lambda n: self.dungeon_main_quest_run(n, reserve), need))
        for stage, need in self.dungeon_weekly_plan(dungeon):
            runs.append((lambda n, s=stage: self.dungeon_weekly_run(s, n, reserve), need))
        return runs

    def dungeon_claimed_add(self, stage):
        """
        Count the claims of the last combat()
        """
        if not self.combat_claimed:
            return
        self.config.DungeonRunsToday.add(self.combat_claimed)
        counter = self.dungeon_week_counter(stage)
        if counter is not None:
            counter.update()
            counter.add(self.combat_claimed)

    def dungeon_get_cost(self, dungeon, difficulty):
        """
        Returns:
            int: Stamina of one claim
        """
        expected = dungeon.stage(difficulty).stamina
        cost = Digit(OCR_DUNGEON_COST, name='DungeonCost').ocr_single_line(self.device.image)
        if cost != expected:
            logger.warning(f'Dungeon cost on screen is {cost}, the game data says {expected}')
            cost = expected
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

    def dungeon_potion_left(self):
        """
        Returns:
            bool: If the settings may use another potion when the stamina ran out,
                from the counts of the last look into the bag
        """
        conf = self.config.StaminaPotion
        self.config.PotionUsedToday.update()
        if conf.DailyLimit > 0 and self.config.PotionUsedToday.Value >= conf.DailyLimit:
            return False
        if conf.Expiring == 'when_short' and self.config.PotionExpiring.Value > 0:
            return True
        if conf.Normal == 'when_short' and self.config.Potion.Value > conf.NormalReserve:
            return True
        return False

    def dungeon_stamina_delay(self, stamina, cost, reserve):
        """
        Wait until the next run is affordable, or the daily reset if sooner.
        """
        if stamina is None:
            stamina = 0
        need = cost + reserve - stamina
        if need <= 0:
            # Enough stamina but no run, the counter or the chest was misread, retry soon
            logger.warning(f'Stamina {stamina} is enough for a run but none was done, retry later')
            self.config.task_delay(minute=30)
            return
        minute = need * STAMINA_MINUTES
        logger.info(f'Stamina {stamina}, next run needs {cost + reserve}, wait {minute} min')
        self.config.task_delay(minute=minute, server_update=True)

    @alasio_task('Dungeon')
    def run(self):
        dungeon = DailyDungeon.find(self.config.Dungeon.Stage)
        logger.attr('DungeonStage', dungeon.cn)
        self.config.DungeonRunsToday.update()
        self.config.DungeonLossesToday.update()
        limit = 0
        if self.config.Dungeon.MaxRuns:
            limit = self.config.Dungeon.MaxRuns - self.config.DungeonRunsToday.Value
            if limit <= 0:
                logger.info('Reached the max runs of today')
                self.config.task_delay(server_update=True)
                return

        self.combat_leftover()
        reserve = self.config.Dungeon.StaminaReserve + self.dungeon_weekly_reserve()
        # What a run costs before the catalog tells: the difficulties of a stage cost the same
        cost = max(dungeon.stage(d).stamina for d in dungeon.difficulties)
        quest = False
        # Lost too often today, nothing more to do before the reset
        tomorrow = False
        # A lost fight spends nothing, the next try needs no look into the bag
        potion = True
        # The other tabs the weekly tasks of the battle pass ask for come first, the configured stage gets
        # the rest of the stamina
        rest = True
        for weekly_run, need in self.dungeon_weekly_runs(dungeon, reserve):
            if limit:
                need = min(need, limit)
            claimed, enough = weekly_run(need)
            quest = quest or claimed > 0
            if limit:
                limit -= claimed
                if limit <= 0:
                    rest = False
                    break
            if not enough:
                rest = False
                break
            if self.config.DungeonWeeklyLosses.Value:
                # A lost weekly fight, the other weekly runs wait for tomorrow too
                break
        while rest:
            # Potions first, the bag is another page. Fights follow as long as potions were used
            if potion:
                self.potion_run(need=cost + reserve)
            prepared = self.dungeon_prepare(dungeon, reserve)
            if prepared is None:
                tomorrow = True
                break
            stage, difficulty, cost = prepared
            name = f'{stage.cn} {DIFFICULTY_NAMES[difficulty - 1]}'

            done = self.combat(cost=cost, limit=limit, reserve=reserve)
            self.dungeon_claimed_add(stage)
            if done:
                quest = True
            if self.combat_defeated:
                self.config.DungeonLossesToday.add()
                losses = self.config.DungeonLossesToday.Value
                logger.warning(f'Lost the fight of {name}, {losses} lost today')
                if not self.config.Dungeon.Fallback:
                    logger.error(f'Lost the fight of {name}, the team is not strong enough, '
                                 f'please choose a lower difficulty')
                    tomorrow = True
                    break
                if losses == 1 and self.config.Dungeon.FallbackStart > 1:
                    logger.warning('Lost the first fight of the day, go on with the fallback that won last time '
                                   f'({self.config.Dungeon.FallbackStart} losses)')
                # Again, at a lower difficulty once the losses ask for it
                potion = False
                continue
            if done and self.config.Dungeon.FallbackStart != self.dungeon_losses():
                # Where tomorrow goes on after a lost first fight, 0 once the settings win again
                self.config.Dungeon.FallbackStart = self.dungeon_losses()
            potion = True
            if limit:
                limit -= done
                if limit <= 0:
                    break
            if not self.combat_claimed or not self.dungeon_potion_left():
                break

        if quest:
            self.combat_call_quests()
        if tomorrow:
            self.config.task_delay(server_update=True)
            return
        if self.config.Dungeon.MaxRuns and self.config.DungeonRunsToday.Value >= self.config.Dungeon.MaxRuns:
            self.config.task_delay(server_update=True)
            return
        self.ui_ensure(page_dungeon_daily)
        stamina = self.stamina_get()
        self.dungeon_stamina_delay(stamina, cost=cost, reserve=reserve)
