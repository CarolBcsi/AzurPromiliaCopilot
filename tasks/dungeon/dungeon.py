from alasio.base.scheduler.task_entry import alasio_task
from alasio.ext.cache import cached_property
from alasio.logger import logger

from assets.combat.prepare.asset import DIFFICULTY_LOCK
from assets.dungeon.page.asset import (
    DUNGEON_TAB_BOSS,
    DUNGEON_TAB_MATERIAL,
    DUNGEON_TAB_WEAPON,
)
from module.ocr.keyword import normalize
from module.ocr.ocr import Ocr
from module.ui.draggable_list import DragList
from module.ui.switch import Switch
from tasks.base.page import page_dungeon_daily, page_main, page_main_quest
from tasks.battle_pass.keywords import BattlePassTask
from tasks.battle_pass.progress import BattlePassProgress
from tasks.combat.difficulty import DIFFICULTY_NAMES, CombatDifficulty, DifficultyBar
from tasks.combat.potion import StaminaPotion
from tasks.combat.stamina import CHEST_MULTI_MAX, STAMINA_MINUTES
from tasks.combat.team import CombatTeam
from tasks.dungeon.double_drop import (
    DEFAULT_DOUBLE_DROP_DAILY_CAP,
    detect_double_drop_badge,
    pick_double_drop_stage,
)
from tasks.dungeon.keywords import DailyDungeon, MainQuestStage
from tasks.dungeon.main_quest import MainQuest
from tasks.grow.feed import grow_wanted, stage_drops
from tasks.planner.dungeon import DungeonPlanner
from tasks.weekly.keywords import WeeklyBoss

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
DUNGEON_CARD_LIST = DragList('DUNGEON_CARD_LIST', area=(40, 160, 710, 560), direction='right')
# Detail panel on the right of the catalog
OCR_DUNGEON_TITLE = (930, 150, 1140, 198)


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


# Weekly tasks of 游记 the weekly runs are for, and the counters of APC that stand in for an unreadable card
WEEKLY_TASK_COUNTERS = {
    'BattlePassTask_1001203': 'DungeonWeekWeapon',
    'BattlePassTask_1001204': 'DungeonWeekMaterial',
    'BattlePassTask_1001205': 'MainQuestWeek',
}


class Dungeon(MainQuest, CombatDifficulty, CombatTeam, StaminaPotion, BattlePassProgress, DungeonPlanner):
    # Max chest claim multiplier for normal daily commission runs (weekly/main quest always keep 1x)
    dungeon_max_multiplier = CHEST_MULTI_MAX
    # Active double-drop event group IDs (from event_staminachestup.json); empty when no event is active
    dungeon_double_drop_groups = ()
    dungeon_double_drop_cap = DEFAULT_DOUBLE_DROP_DAILY_CAP
    dungeon_double_drop_used = 0
    # False once a run gave what the data does not list (a main quest stage)
    dungeon_drops_known = True

    @cached_property
    def dungeon_drops(self):
        """
        set[str]: What the claims of this task gave that Grow spends, kinds of tasks/grow/feed.py KINDS
        """
        return set()

    def dungeon_chest_multiplier(self):
        """
        Returns:
            int: Desired max chest claim multiplier (1..3) for normal daily commission runs
        """
        value = getattr(self.config.Dungeon, 'ChestMultiplier', None)
        if value is None:
            value = self.dungeon_max_multiplier
        return max(1, min(int(value), CHEST_MULTI_MAX))

    def dungeon_double_drop_detect(self):
        """
        Scan the current dungeon catalog screenshot for a double-drop badge ('双倍' / '剩余次数').

        Pages:
            in: page_dungeon_daily

        Returns:
            DoubleDropBadge:
        """
        return detect_double_drop_badge(self.device.image)

    def dungeon_double_drop_pick(self, preferred_stage, available_stages=None):
        """
        Pick a double-drop priority stage if an event group is active and daily bonus attempts remain.
        Places `preferred_stage` first so the user's configured/planned stage wins when covered.

        Returns:
            DoubleDropPick | None:
        """
        if not self.dungeon_double_drop_groups:
            return None
        if available_stages is None:
            available_stages = [preferred_stage] + [
                d for d in DailyDungeon.all() if d != preferred_stage
            ]
        return pick_double_drop_stage(
            self.dungeon_double_drop_groups,
            available_stages,
            daily_used=self.dungeon_double_drop_used,
            daily_cap=self.dungeon_double_drop_cap,
        )

    def dungeon_double_drop_run(self, preferred_stage, reserve):
        """
        Prioritize an active double-drop stage up to its remaining daily bonus cap before normal farming.

        Returns:
            str | None: None when no double-drop run was needed or quota was met and normal farming continues;
                'stamina' / 'max' / 'lost' when the task should stop
        """
        pick = self.dungeon_double_drop_pick(preferred_stage)
        if pick is None:
            return None
        logger.hr(f'Dungeon double drop {pick.stage.cn}', level=1)
        logger.info(f'Double-drop event group {pick.group_id}: {pick.stage.cn}, {pick.remaining} bonus claims left')
        runs_before = self.config.DungeonRunsToday.Value
        result = self.dungeon_run(pick.stage, reserve, limit=pick.remaining)
        used = max(self.config.DungeonRunsToday.Value - runs_before, 0)
        self.dungeon_double_drop_used += used
        if result == 'limit':
            return None
        return result

    def dungeon_title(self):
        text = Ocr(OCR_DUNGEON_TITLE, name='DungeonTitle').ocr_single_line(self.device.image)
        return text.replace(' ', '')

    def dungeon_cards(self, dungeon):
        """
        Returns:
            dict[DailyDungeon, OcrResultButton]: Visible cards of the tab of `dungeon`
        """
        candidates = [d for d in DailyDungeon.all() if d.tab == dungeon.tab]
        results = Ocr(OCR_DUNGEON_CARDS, name='DungeonCards').matched_ocr(
            self.device.image, DailyDungeon, candidates=candidates)
        return {result.matched_keyword: result for result in results}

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
        dragged = False
        # Stages on screen before the last drag: the same after it is the end of the list
        before = None
        for _ in self.loop(skip_first=skip_first_screenshot, timeout=40):
            if normalize(self.dungeon_title()) in dungeon.keywords():
                logger.info(f'Stage selected: {dungeon.cn}')
                if dragged:
                    # Drags that repeat on purpose, out of the record of clicks
                    self.device.click_record_clear()
                return True
            cards = self.dungeon_cards(dungeon)
            if dungeon in cards:
                self.click_interval(cards[dungeon].button, interval=2)
                continue
            if cards:
                if before is not None and set(cards) == before:
                    break
                before = set(cards)
                # Toward the target, the cards are in the order of the data
                visible = [order.index(d) for d in cards]
                dragged = True
                DUNGEON_CARD_LIST.drag(self, forward=order.index(dungeon) > max(visible))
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
            losses (int): Fights lost today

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
            auto_diff = getattr(self, '_dungeon_target_difficulty', None)
            use_auto = bool(auto_diff and stage == dungeon)
            target_diff = auto_diff if use_auto else conf.Difficulty
            eff_losses = max(0, losses - getattr(self, '_dungeon_auto_base_losses', 0)) if use_auto else losses
            _, top = self.dungeon_difficulty_top(stage, target_diff)
            lower = difficulty_lower(eff_losses, conf.Fallback, conf.FallbackLosses)
            if lower <= top:
                if lower:
                    logger.warning(f'{losses} lost fights of {stage.cn} count, use difficulty '
                                   f'{DIFFICULTY_NAMES[top - lower]} for the rest of the day')
                difficulty = self.dungeon_difficulty_set(stage, target_diff, lower=lower)
                return stage, difficulty
            # Every difficulty of this stage was lost, the losses beyond them go to the next stage
            losses -= conf.FallbackLosses * (top + 1)
        logger.error(f'Lost the fights of {dungeon.cn} on every difficulty today, try again tomorrow')
        return None

    def dungeon_prepare(self, dungeon, reserve, losses=None):
        """
        Select the stage and difficulty to fight on the catalog. When a run is affordable, put the
        configured member on the field first: a commission starts with the character on the field
        in the world.

        Args:
            dungeon (DailyDungeon): The configured stage
            reserve (int): Stamina to keep
            losses (int): Losses that pick the difficulty, None for the losses of today

        Returns:
            tuple[DailyDungeon, int, int] | None: Stage, difficulty (1 is I) and the stamina of one claim,
                None if nothing is left to try today

        Pages:
            in: Any
            out: page_dungeon_daily, stage and difficulty selected
        """
        if losses is None:
            losses = self.config.DungeonLossesToday.Value
        self.ui_ensure(page_dungeon_daily)
        selected = self.dungeon_select(dungeon, losses)
        if selected is None:
            return None
        stage, difficulty = selected
        cost = self.dungeon_get_cost(stage, difficulty)
        self.combat_enemies = stage.stage(difficulty).enemy_elements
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
        self.combat_enemies = stage.stage(difficulty).enemy_elements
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
        stage, difficulty, cost = prepared
        # Weekly battle pass tasks (BattlePassTask_1001203/1001204, condition 15010 DungeonMaterialDifNum):
        # keep multiplier=1 until live-verified whether multi-claim counts as N clears
        self.combat_chest_multiplier = 1
        self.combat(cost=cost, limit=need, reserve=reserve)
        self.dungeon_claimed_add(stage, difficulty)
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
        cost = MainQuestStage.find_code(code).stamina
        logger.hr(f'Main quest {code}', level=1)
        logger.info(f'Main quest {code}: {need} runs of the week left')
        self.potion_run(need=cost + reserve)
        if self.config.Dungeon.ActiveSlot:
            self.ui_ensure(page_main)
            self.team_active_set(self.config.Dungeon.ActiveSlot)
        self.ui_ensure(page_main_quest)
        stamina = self.stamina_get()
        if stamina is None or stamina < cost + reserve:
            logger.info(f'Stamina {stamina}, not enough for the main quest')
            return 0, False
        if not self.main_quest_stage_set(code):
            logger.error(f'Main quest {code} not found, please choose a stage you cleared')
            return 0, True
        self.main_quest_running = True
        self.combat_chest_multiplier = 1
        try:
            self.combat(cost=cost, limit=need, reserve=reserve)
        finally:
            self.main_quest_running = False
        if self.combat_claimed:
            # what a main quest stage gives again is not in the data: Grow is not ruled out for it
            self.dungeon_drops_known = False
            self.config.DungeonRunsToday.add(self.combat_claimed)
            self.config.MainQuestWeek.update()
            self.config.MainQuestWeek.add(self.combat_claimed)
        self.main_quest_leave()
        if self.combat_defeated:
            logger.warning(f'Lost the fight of main quest {code}, the weekly runs wait for tomorrow')
            self.config.DungeonWeeklyLosses.add()
            return self.combat_claimed, True
        return self.combat_claimed, self.combat_claimed >= need

    def dungeon_runs_left(self):
        """
        Returns:
            int | None: Runs left today under MaxRuns, None without a limit
        """
        if not self.config.Dungeon.MaxRuns:
            return None
        return self.config.Dungeon.MaxRuns - self.config.DungeonRunsToday.Value

    def dungeon_weekly_sync(self, dungeon):
        """
        Take the progress of the weekly tasks from 游记 when the counters say runs are left: the game counts the
        runs done by hand too (a coverage audit found 主线委托 4/5 there and 3 in APC). A card that cannot be read
        leaves its counter as it is.

        Pages:
            in: Any
            out: page_battle_pass if read
        """
        if not self.dungeon_main_quest_need() and not self.dungeon_weekly_plan(dungeon):
            return
        cards = self.battle_pass_progress('weekly')
        for name, counter_name in WEEKLY_TASK_COUNTERS.items():
            card = cards.get(BattlePassTask.find(name))
            if card is None:
                logger.warning(f'Battle pass card {name} not read, keep the counter {counter_name}')
                continue
            counter = getattr(self.config, counter_name)
            counter.update()
            value = card.total if card.done else card.current
            if counter.Value != value:
                logger.info(f'{counter_name}: {counter.Value} -> {value}, from 游记 ({card})')
                counter.set(value)

    def dungeon_weekly(self, dungeon, reserve):
        """
        The runs the weekly tasks of the battle pass still ask for, before the configured stage: the main quest
        first (the easiest), then the tabs of the daily commissions.

        Returns:
            bool: If the configured stage may run after them, False when the stamina or the max runs are used up
        """
        need = self.dungeon_main_quest_need()
        if need:
            left = self.dungeon_runs_left()
            claimed, enough = self.dungeon_main_quest_run(need if left is None else min(need, left), reserve)
            if not enough or left is not None and self.dungeon_runs_left() <= 0:
                return False
        for stage, need in self.dungeon_weekly_plan(dungeon):
            left = self.dungeon_runs_left()
            claimed, enough = self.dungeon_weekly_run(stage, need if left is None else min(need, left), reserve)
            if not enough or left is not None and self.dungeon_runs_left() <= 0:
                return False
        return True

    def dungeon_run(self, dungeon, reserve, limit=0):
        """
        Run the configured stage while the stamina and the potions last: a lower difficulty every FallbackLosses
        lost fights of the day, the fallback stage once every difficulty was lost.

        Args:
            dungeon (DailyDungeon):
            reserve (int): Stamina to keep
            limit (int): Claims of this stage to make at most, 0 for no limit

        Returns:
            str: 'stamina' when the stamina ran out, 'max' at the max runs of the day,
                'lost' when nothing is left to try today, 'limit' when the claims of `limit` are made

        Pages:
            in: Any
            out: page_dungeon_daily
        """
        cost = max(dungeon.stage(d).stamina for d in dungeon.difficulties)
        claimed = 0
        # A lost fight spends nothing, the next try needs no look into the bag
        potion = True
        while 1:
            if potion:
                self.potion_run(need=cost + reserve)
            left = self.dungeon_runs_left()
            if left is not None and left <= 0:
                return 'max'
            if limit:
                left = limit - claimed if left is None else min(left, limit - claimed)
            prepared = self.dungeon_prepare(dungeon, reserve)
            if prepared is None:
                return 'lost'
            stage, difficulty, cost = prepared
            name = f'{stage.cn} {DIFFICULTY_NAMES[difficulty - 1]}'
            self.combat_chest_multiplier = self.dungeon_chest_multiplier()
            try:
                self.combat(cost=cost, limit=left or 0, reserve=reserve)
            finally:
                self.combat_chest_multiplier = 1
            self.dungeon_claimed_add(stage, difficulty)
            claimed += self.combat_claimed
            if self.combat_defeated:
                self.config.DungeonLossesToday.add()
                logger.warning(f'Lost the fight of {name}, {self.config.DungeonLossesToday.Value} lost today')
                if not self.config.Dungeon.Fallback:
                    logger.error(f'Lost the fight of {name}, the team is not strong enough, '
                                 f'please choose a lower difficulty')
                    return 'lost'
                potion = False
                continue
            potion = True
            if limit and claimed >= limit:
                return 'limit'
            if not self.combat_claimed or not self.dungeon_potion_left():
                return 'stamina'

    def dungeon_auto_run(self, reserve):
        """
        Dungeon.Stage = auto: the stage the growth plan lacks most, for the claims it stays that, then the next one,
        while the stamina lasts.

        Returns:
            str: As dungeon_run()
        """
        conf = self.config.Dungeon
        lower = difficulty_lower(self.config.DungeonLossesToday.Value, conf.Fallback, conf.FallbackLosses)
        stage, runs = self.dungeon_auto_next(lower)
        while 1:
            self._dungeon_target_difficulty = getattr(self, 'dungeon_auto_difficulty', None)
            self._dungeon_auto_base_losses = self.config.DungeonLossesToday.Value
            try:
                result = self.dungeon_run(stage, reserve, limit=runs)
            finally:
                self._dungeon_target_difficulty = None
                self._dungeon_auto_base_losses = 0
            if result != 'limit':
                return result
            # The claims of that stage are made, another one is worth a look only with the stamina for it
            self.ui_ensure(page_dungeon_daily)
            stamina = self.stamina_get()
            lower = difficulty_lower(self.config.DungeonLossesToday.Value, conf.Fallback, conf.FallbackLosses)
            stage, runs = self.dungeon_auto_next(lower)
            cost = min(stage.stage(d).stamina for d in stage.difficulties)
            if stamina is not None and stamina < cost + reserve and not self.dungeon_potion_left():
                return 'stamina'

    def dungeon_claimed_add(self, stage, difficulty):
        """
        Count the claims of the last combat(), in the growth plan too
        """
        if not self.combat_claimed:
            return
        self.dungeon_drops |= stage_drops(stage.stage(difficulty))
        self.dungeon_auto_claimed(stage, difficulty, self.combat_claimed)
        self.config.DungeonRunsToday.add(self.combat_claimed)
        counter = self.dungeon_week_counter(stage)
        if counter is not None:
            counter.update()
            counter.add(self.combat_claimed)

    def dungeon_get_cost(self, dungeon, difficulty):
        """
        Returns:
            int: Stamina of one claim, from the game data
        """
        cost = dungeon.stage(difficulty).stamina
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
        boss = WeeklyBoss.find(self.config.Weekly.Boss)
        difficulty = self.config.Weekly.Difficulty
        # Weekly selects the highest unlocked stage up to the configured cap.
        # The unlocked bar is unavailable here. Reserve at most one claim.
        cap = len(DIFFICULTY_NAMES) if difficulty == 'highest' else DIFFICULTY_NAMES.index(difficulty) + 1
        return max((sum(amount for table, ident, amount in stage.cost if (table, ident) == ('currency', 3))
                    for stage in boss.stages if stage.difficulty <= cap), default=0)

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
        self.config.DungeonRunsToday.update()
        self.config.DungeonLossesToday.update()
        if self.dungeon_is_auto():
            # The stage the growth plan lacks most now; the weekly runs of its tab and the wait are counted with it
            conf = self.config.Dungeon
            dungeon, _ = self.dungeon_auto_next(
                difficulty_lower(self.config.DungeonLossesToday.Value, conf.Fallback, conf.FallbackLosses))
        else:
            dungeon = DailyDungeon.find(self.config.Dungeon.Stage)
        logger.attr('DungeonStage', dungeon.cn)
        left = self.dungeon_runs_left()
        if left is not None and left <= 0:
            logger.info('Reached the max runs of today')
            self.config.task_delay(server_update=True)
            return

        self.combat_leftover()
        reserve = self.config.Dungeon.StaminaReserve + self.dungeon_weekly_reserve()
        runs = self.config.DungeonRunsToday.Value
        result = 'stamina'
        self.dungeon_weekly_sync(dungeon)
        if self.dungeon_weekly(dungeon, reserve):
            dd_result = self.dungeon_double_drop_run(dungeon, reserve)
            if dd_result is not None:
                result = dd_result
            elif self.dungeon_is_auto():
                result = self.dungeon_auto_run(reserve)
            else:
                result = self.dungeon_run(dungeon, reserve)
        if self.config.DungeonRunsToday.Value > runs:
            self.combat_call_quests()
            # Grow only for what it ran short of, not after every run (12-22: four 6-min runs in two hours)
            if grow_wanted(self.config, self.dungeon_drops if self.dungeon_drops_known else None):
                self.config.task_call('Grow', force_call=False)
        left = self.dungeon_runs_left()
        if result == 'lost' or left is not None and left <= 0:
            self.config.task_delay(server_update=True)
            return
        self.ui_ensure(page_dungeon_daily)
        stamina = self.stamina_get()
        cost = max(dungeon.stage(d).stamina for d in dungeon.difficulties)
        self.dungeon_stamina_delay(stamina, cost=cost, reserve=reserve)
