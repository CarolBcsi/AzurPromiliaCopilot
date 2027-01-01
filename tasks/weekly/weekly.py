import difflib
from typing import NamedTuple, Optional

import numpy as np
from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from alasio.base.timer import Timer

from assets.weekly.boss.asset import WEEKLY_CARD_1, WEEKLY_CARD_2, WEEKLY_CARD_3
from module.base.button import ClickButton, get_button
from module.base.lang import game_lang
from module.exception import ChestKeptError, GameStuckError
from module.ocr.keyword import names_of, normalize
from module.ocr.ocr import Digit, Ocr, TotalCounter
from module.turns import turn_delay, turn_stopped
from tasks.base.page import page_weekly_remnant
from tasks.combat.combat import Combat
from tasks.combat.difficulty import DIFFICULTY_NAMES, CombatDifficulty, DifficultyBar
from tasks.combat.stamina import STAMINA_MINUTES
from tasks.combat.tiers import TierMemory
from tasks.planner.farm import unlock_player_level
from tasks.planner.model import item_text, plan_load
from tasks.weekly.boss import boss_material, boss_pick
from tasks.weekly.keywords import WeeklyBoss

WEEKLY_DIFFICULTY = DifficultyBar('WeeklyDifficulty', first=(891, 268))
# Pill 本周剩余次数：N/3 left of the stamina, it moves with the digit count of the stamina
OCR_WEEKLY_REMAIN = (815, 26, 1008, 52)
# The same pill on the chest popup
OCR_WEEKLY_REMAIN_CHEST = (870, 30, 1080, 62)
# 领取奖励需消耗 [icon] 40
OCR_WEEKLY_COST = (960, 466, 1000, 494)
WEEKLY_TOTAL = 3
# Boss cards at the bottom left, two and the edge of the third are shown, the row is dragged for the others.
# A card is where its picture is found. The dark bar with the name at its foot, 214 px long, tells of a card whose
# picture is not known
CARD_ROW = (25, 578, 615, 638)
CARD_BARS = (25, 634, 615, 649)
# From one card to the next, and how far off the place of a card may be read
CARD_PITCH = 260
CARD_NEAR = 60
# Right ends of the bars between which a card is shown whole, the row is cut at x 600
CARD_FIRST, CARD_LAST = 236, 600
# On the card, x from the right end of its bar: the name, where it is clicked
CARD_NAME = (-175, 630, -39, 654)
CARD_CLICK = (-160, 600, -60, 640)
# By id of the boss: a piece of the picture on its card, and px from the left of it to the right end of the bar. A card
# with none of them (another picture, a new boss) is told by its name
CARD_PICTURES = {1: (WEEKLY_CARD_1, 147), 2: (WEEKLY_CARD_2, 127), 3: (WEEKLY_CARD_3, 152)}
# Drags at most to one end of the row, two that move nothing end it before
CARD_DRAGS = 6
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


class WeeklyCard(NamedTuple):
    # Right end of the name bar
    x: int
    # None if neither the picture nor the name tells it
    boss: Optional[WeeklyBoss]

    def area(self, area):
        x1, y1, x2, y2 = area
        return self.x + x1, y1, self.x + x2, y2


def card_ends(image):
    """
    The name bars of the cards. Beside them it may be as dark (CN 12-30, 暗焰兽 behind the row: two cards were one bar),
    so both ends of a bar, beside the letters, are compared with the gaps to the next cards.

    Args:
        image: Screenshot of page_weekly_remnant

    Returns:
        list[int]: x of the right end of the name bar of every card that is shown whole, from left to right
    """
    x1, y1, x2, y2 = CARD_BARS
    bars = image[y1:y2, x1:x2]
    low, high = bars.min(axis=2), bars.max(axis=2)
    dark = ((low >= 40) & (high <= 62) & (high - low <= 12)).mean(axis=0)
    total = np.concatenate([[0], np.cumsum(dark)])
    width = x2 - x1
    ends = np.arange(206, CARD_LAST - x1 + 1)

    def mean(left, right):
        left, right = np.clip(ends + left, 0, width), np.clip(ends + right, 0, width)
        return (total[right] - total[left]) / np.maximum(right - left, 1)

    inside = np.minimum(np.minimum(mean(-196, -176), mean(-40, -14)), 1.4 * mean(-172, -44))
    score = inside - np.maximum(mean(6, 38), mean(-246, -218))
    found = []
    while score.max() > 0.3:
        best = int(score.argmax())
        found.append(int(ends[best]) + x1)
        score[max(best - 200, 0):best + 200] = -1
    return sorted(found)


class WeeklyRemainCounter(TotalCounter):
    def after_process(self, result):
        result = super().after_process(result)
        # 本周剩余次数：2/3, keep the counter only
        return result.replace(' ', '').split(':')[-1]


class Weekly(Combat, CombatDifficulty):
    # The boss and the difficulty fought, for combat_reopen()
    _weekly_selected = None
    # The chest popup shows the claims of the week
    _weekly_popup = False
    # What the last walk along the row of cards showed, None in it is a card that is not told
    weekly_row = ()

    def combat_reopen(self):
        if self._weekly_selected is None:
            return False
        boss, difficulty = self._weekly_selected
        self.ui_ensure(page_weekly_remnant)
        if not self.weekly_boss_set(boss):
            return False
        name = DIFFICULTY_NAMES[difficulty - 1]
        return self.difficulty_set(WEEKLY_DIFFICULTY, name) == name

    def weekly_remain_get(self, chest=False, skip_first_screenshot=True):
        """
        Pages:
            in: page_weekly_remnant, or the chest popup if chest=True

        Returns:
            int | None: Claims left this week
        """
        area = OCR_WEEKLY_REMAIN_CHEST if chest else OCR_WEEKLY_REMAIN
        ocr = WeeklyRemainCounter(area, totals=[WEEKLY_TOTAL], name='WeeklyRemain')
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

    def weekly_boss_selected(self, boss):
        title = Ocr(OCR_WEEKLY_TITLE, name='WeeklyTitle').ocr_single_line(self.device.image)
        return boss_named(title, boss)

    def weekly_boss_set(self, boss, skip_first_screenshot=True):
        """
        Args:
            boss (WeeklyBoss):

        Returns:
            bool: If selected. If not, `weekly_row` tells what is there instead, no other one is selected for it

        Pages:
            in: page_weekly_remnant
        """
        if not skip_first_screenshot:
            self.device.screenshot()
        if self.weekly_boss_selected(boss):
            logger.info(f'Boss selected: {boss.cn}')
            return True
        for cards in self.weekly_walk():
            if any(card.boss == boss for card in cards):
                return self.weekly_card_select(boss)
        return False

    def weekly_card_select(self, boss, skip_first_screenshot=True):
        """
        Pages:
            in: page_weekly_remnant, the card of the boss is shown
        """
        click_timer = Timer(2, count=3)
        for _ in self.loop(skip_first=skip_first_screenshot, timeout=20):
            # Only the title says which boss a fight would be
            if self.weekly_boss_selected(boss):
                logger.info(f'Boss selected: {boss.cn}')
                return True
            if click_timer.reached():
                for card in self.weekly_cards():
                    if card.boss == boss:
                        self.device.click(ClickButton(card.area(CARD_CLICK), name=f'WEEKLY_CARD_{boss.id}'))
                        break
                click_timer.reset()
        logger.warning(f'The card of {boss.cn} was clicked, the page does not show this boss')
        return False

    def weekly_card_named(self, card):
        """
        Args:
            card (WeeklyCard):

        Returns:
            WeeklyBoss | None: By the name on its bar. The letters are not searched on the whole row: that never found
                シャドウブレイズ on the bar, and の舞 for 双翼の舞
        """
        name = Ocr(card.area(CARD_NAME), name='WeeklyCard').ocr_single_line(self.device.image)
        for boss in WeeklyBoss.all():
            if boss_named(name, boss):
                return boss
        return None

    def weekly_cards(self):
        """
        Returns:
            list[WeeklyCard]: Cards shown whole on this screenshot, from left to right
        """
        cards = []

        def is_new(x):
            return all(abs(x - card.x) >= CARD_PITCH - CARD_NEAR for card in cards)

        for boss in WeeklyBoss.all():
            asset, end = CARD_PICTURES.get(boss.id, (None, 0))
            if asset is not None:
                result = get_button(asset).match(self.device.image, search=CARD_ROW)
                if result:
                    cards.append(WeeklyCard(int(result.area[0]) + end, boss))
        others = [x for x in card_ends(self.device.image) if is_new(x)]
        # The row begins at the left of the page: a card at the right has another one before it, found or not. One that
        # is missed would be a boss that is not unlocked
        others += [x - CARD_PITCH for x in [card.x for card in cards] + others
                   if x - CARD_PITCH >= CARD_FIRST and is_new(x - CARD_PITCH)
                   and all(abs(x - CARD_PITCH - other) >= CARD_NEAR for other in others)]
        for x in others:
            card = WeeklyCard(x, None)
            cards.append(card._replace(boss=self.weekly_card_named(card)))
        return sorted(cards, key=lambda card: card.x)

    def weekly_cards_wait(self):
        """
        Returns:
            list[WeeklyCard]: The cards once the row stands still, [] if there is none
        """
        shown = []
        still = Timer(0.3, count=1)
        for _ in self.loop(skip_first=False, timeout=3):
            ends = card_ends(self.device.image)
            if ends and len(ends) == len(shown) and all(abs(x - last) <= 4 for x, last in zip(ends, shown)):
                if still.reached():
                    break
            else:
                shown = ends
                still.reset()
        return self.weekly_cards()

    @staticmethod
    def is_cards_same(cards, others):
        """
        Returns:
            bool: If both views show the same cards at the same place
        """
        return len(cards) == len(others) and all(
            card.boss == other.boss and abs(card.x - other.x) <= 10 for card, other in zip(cards, others))

    def weekly_cards_drag(self, right=True):
        """
        Args:
            right (bool): Show the cards further right
        """
        p1, p2 = (500, 610), (200, 610)
        self.device.drag(*((p1, p2) if right else (p2, p1)), name='WEEKLY_CARDS_SWIPE', slow=True)

    def weekly_walk(self):
        """
        The row as the page opened it, which may be anywhere on JP, then to its left end, then to the right one.
        One drag may get lost, two in a row that move nothing are the end.

        Yields:
            list[WeeklyCard]: The cards of each view

        Pages:
            in: page_weekly_remnant
        """
        self.weekly_row = row = []

        def look():
            cards = self.weekly_cards_wait()
            row.extend(card.boss for card in cards if card.boss not in row)
            return cards

        shown = look()
        yield shown
        for right in (False, True):
            still = 0
            for _ in range(CARD_DRAGS):
                self.weekly_cards_drag(right=right)
                cards = look()
                # CARD_DRAGS limits them, this is not the same drag for ever
                self.device.click_record_remove('WEEKLY_CARDS_SWIPE')
                yield cards
                still = still + 1 if self.is_cards_same(cards, shown) else 0
                shown = cards
                if still >= 2:
                    break

    def weekly_bosses(self):
        """
        Returns:
            list[WeeklyBoss | None]: Bosses with a card, None among them for a card that is not told

        Pages:
            in: page_weekly_remnant
        """
        every = set(WeeklyBoss.all())
        for _ in self.weekly_walk():
            if every.issubset(self.weekly_row):
                self.weekly_row = [boss for boss in self.weekly_row if boss is not None]
                break
        logger.attr('WeeklyBosses', [boss.cn if boss is not None else 'unknown card' for boss in self.weekly_row])
        return self.weekly_row

    def weekly_boss_choose(self):
        """
        Returns:
            WeeklyBoss | None: Weekly.Boss, for auto the one of the material the growth plan lacks. None if that one is
                not found surely: a claim of the week is not spent on another boss for a card that is not read

        Pages:
            in: page_weekly_remnant
        """
        if self.config.Weekly.Boss != 'auto':
            return WeeklyBoss.find(self.config.Weekly.Boss)
        plan = plan_load(self.config)
        row = self.weekly_bosses()
        boss = boss_pick(plan, [boss for boss in row if boss is not None])
        if boss is None:
            logger.warning('No boss card read, no weekly fight now, look again in an hour')
            return None
        if None in row:
            wanted = boss_pick(plan, WeeklyBoss.all())
            if wanted not in row:
                logger.warning(f'A boss card is not told and may be {wanted.cn}, the one the plan needs: '
                               f'no other boss is fought for it, look again in an hour')
                return None
        logger.attr('WeeklyBoss', boss.cn)
        return boss

    def weekly_boss_missing(self, boss):
        """
        The boss could not be selected: say why once and come back later, no other one is fought.
        """
        row = self.weekly_row
        if row and None not in row and boss not in row:
            # The page shows the other bosses: this one has no card yet
            logger.error(f'Weekly boss {boss.cn} is not unlocked, please choose another one')
            self.config.task_delay(server_update='04:00')
            return
        logger.warning(f'Weekly boss {boss.cn} not found surely, no other boss is fought for it, look again in an hour')
        self.config.task_delay(minute=60, server_update='04:00')

    def weekly_difficulty_set(self, tiers, key):
        """
        Args:
            tiers (TierMemory):
            key (str): The boss in it

        Returns:
            int: Difficulty selected, 1 is I; 0 if every one was lost

        Pages:
            in: page_weekly_remnant, boss selected
        """
        wanted = self.config.Weekly.Difficulty
        cap = tiers.cap(key, today=wanted != 'highest')
        if cap is not None:
            if cap <= 0:
                return 0
            if wanted == 'highest' or DIFFICULTY_NAMES.index(wanted) >= cap:
                logger.info(f'{DIFFICULTY_NAMES[cap]} was lost and the team is not stronger yet, '
                            f'at most {DIFFICULTY_NAMES[cap - 1]}')
                wanted = DIFFICULTY_NAMES[cap - 1]
        return DIFFICULTY_NAMES.index(self.difficulty_set(WEEKLY_DIFFICULTY, wanted)) + 1

    def weekly_climb(self, boss, difficulty, cap):
        """
        A win opens the next difficulty, without the chest and so without stamina or a claim: the claims of the week
        are made at the highest one.

        Args:
            boss (WeeklyBoss):
            difficulty (int): The highest unlocked one, 1 is I
            cap (int | None): TierMemory.cap()

        Returns:
            bool: If a win at `difficulty` should open the next one, by the 星识等级 of the growth plan
        """
        if self.config.Weekly.Difficulty != 'highest' or cap is not None or difficulty + 1 not in boss.difficulties:
            return False
        plan = plan_load(self.config)
        return plan is not None and unlock_player_level(boss.stage(difficulty + 1).unlock) <= plan.player_level

    def _combat_chest_decide(self):
        # Re-check the claims on the chest, a claim of another device may have used one
        remain = self.weekly_remain_get(chest=True)
        # Only the popup of a weekly boss has the pill N/3. It has no multiplier, its price is that of the game data
        self._weekly_popup = remain is not None
        if remain == 0:
            logger.warning('No weekly claim left, leave the chest')
            self.combat_done += 1
            return False
        return super()._combat_chest_decide()

    def combat_chest_price_known(self):
        return self._weekly_popup

    def weekly_call_growth(self, boss):
        """
        A character of the growth plan waited for the material just claimed: read the bag and let Grow make the 临阶
        now. Both have run before this task on a Monday, and Grow presses only on what the Planner has read.

        Args:
            boss (WeeklyBoss): The one claimed
        """
        if not self.combat_claimed or not all(
                self.config.cross_get('Grow', 'Grow', arg, False) for arg in ('TeamStar', 'TeamRankUp', 'RankUpBoss')):
            return
        plan = plan_load(self.config)
        if plan is None or not any(need.short > 0 and tuple(need.item) == boss_material(boss) for need in plan.needs):
            return
        logger.info(f'The growth plan waited for {item_text(boss_material(boss))}, call Planner and Grow')
        for task in ('Planner', 'Grow'):
            self.config.task_call(task, force_call=False)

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

        boss = self.weekly_boss_choose()
        if boss is None:
            self.config.task_delay(minute=60, server_update='04:00')
            return
        tiers = TierMemory(self.config)
        key = f'weekly:{boss.id}'
        climbed = set()
        while 1:
            if not tiers.fights_left('weekly'):
                self.config.task_delay(server_update='04:00')
                return
            if turn_stopped(self.config):
                turn_delay(self.config, more=True)
                return
            self.ui_ensure(page_weekly_remnant)
            if not self.weekly_boss_set(boss):
                self.weekly_boss_missing(boss)
                return
            difficulty = self.weekly_difficulty_set(tiers, key)
            if not difficulty:
                logger.error(f'Lost the fights of {boss.cn} on every difficulty')
                self.config.task_delay(server_update='04:00')
                return
            self._weekly_selected = boss, difficulty
            self.combat_fights = tiers, 'weekly'
            cost = self.weekly_get_cost(boss, difficulty)
            climb = (difficulty not in climbed and tiers.climb_left(key, difficulty)
                     and self.weekly_climb(boss, difficulty, tiers.cap(key)))
            if climb:
                climbed.add(difficulty)
                logger.info(f'Clear {boss.cn} {DIFFICULTY_NAMES[difficulty - 1]} without its chest for the next one')
                try:
                    self.combat(cost=cost, limit=1, claim=False)
                except GameStuckError as e:
                    # The run after the restart would come back to the same fight. The page may ask before a chest is
                    # given up, a first clear is not (Combat.combat_won_before)
                    tiers.leave_climb(key, difficulty, always=isinstance(e, ChestKeptError))
                    raise
            elif self.combat(cost=cost, limit=remain or WEEKLY_TOTAL):
                self.combat_call_quests()
                self.weekly_call_growth(boss)
            # The one below was cleared, or this one would be locked
            tiers.mark(key, difficulty - 1)
            tiers.result(key, difficulty, self)
            if not self.combat_defeated:
                if climb:
                    continue
                break
            # The claims of the week are worth more a difficulty lower than not made
            logger.warning(f'Lost the fight of {boss.cn} {DIFFICULTY_NAMES[difficulty - 1]}')
            self.ui_ensure(page_weekly_remnant)
            remain = self.weekly_remain_get()
            if remain == 0:
                break

        self.ui_ensure(page_weekly_remnant)
        remain = self.weekly_remain_get()
        if remain == 0:
            self.weekly_delay_monday()
            return
        if not tiers.fights_left('weekly'):
            self.config.task_delay(server_update='04:00')
            return
        stamina = self.stamina_get()
        if stamina is None:
            stamina = 0
        need = max(cost - stamina, 1)
        logger.info(f'Stamina {stamina}, a weekly claim needs {cost}, wait {need * STAMINA_MINUTES} min')
        self.config.task_delay(minute=need * STAMINA_MINUTES, server_update='weekday1-04:00')
