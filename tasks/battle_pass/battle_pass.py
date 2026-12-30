from datetime import timedelta

from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.battle_pass.asset import (
    BATTLE_PASS_CHECK, CARD_CLAIMED, CLAIM_ALL, LEVEL_UP, SEASON_START, TAB_REWARD_ON, TAB_TASK_ON,
    TASK_DAILY_ON, TASK_SEASON_ON, TASK_WEEKLY_ON)
from module.base.button import get_button
from module.base.server_day import is_week_end
from module.base.words import has_word
from module.ocr.ocr import Digit, Ocr
from module.ui.switch import Switch
from tasks.base.page import page_battle_pass
from tasks.battle_pass.soul import SOUL_BOX_LEVEL, SoulChoice
from tasks.daily.activity import red_count
from tasks.daily.calls import claim_looks, claim_rests, is_late, quests_delay
from tasks.event.page import time_left
from tasks.kibo.caught_count import pass_kibo_count

BATTLE_PASS_TAB = Switch('BattlePassTab', is_selector=True)
BATTLE_PASS_TAB.add_state('reward', check_button=TAB_REWARD_ON)
BATTLE_PASS_TAB.add_state('task', check_button=TAB_TASK_ON)

BATTLE_PASS_TASK_TAB = Switch('BattlePassTaskTab', is_selector=True)
BATTLE_PASS_TASK_TAB.add_state('daily', check_button=TASK_DAILY_ON)
BATTLE_PASS_TASK_TAB.add_state('weekly', check_button=TASK_WEEKLY_ON)
BATTLE_PASS_TASK_TAB.add_state('season', check_button=TASK_SEASON_ON)

# Where a claimed card has its tick, on the first card of the row
FIRST_CARD_TICK = (325, 484, 375, 528)
# Level in the badge at the left, e.g. "23" above 游记等级
OCR_LEVEL = Digit((78, 268, 122, 302), name='OCR_BATTLE_PASS_LEVEL')
# What is left of the season below the title, 34天7小时 / 13日12時間
OCR_SEASON_LEFT = Ocr((92, 218, 180, 240), name='OCR_BATTLE_PASS_SEASON_LEFT')
# The last level of a season of 游记
BATTLE_PASS_LEVEL_MAX = 70
# Body of the 提示 confirm dialog shown when clicking 一键领取 after hitting the weekly EXP cap
OCR_CAP_DIALOG = Ocr((350, 320, 930, 410), name='OCR_BATTLE_PASS_CAP')
# Red notice dot at the upper right of 一键领取
CLAIM_ALL_NOTICE = (1215, 540, 1245, 570)


class BattlePass(SoulChoice):
    def handle_weekly_cap(self):
        """
        Confirm the 提示 dialog '已达本周游记经验值上限，不会再通过完成日常、周常任务获得经验值'
        so claiming completed daily/weekly tasks still clears them cleanly instead of hanging.
        Never confirms any dialog whose body does not explicitly mention 游记 + 上限.
        """
        if not self.appear(POPUP_CONFIRM):
            return False
        text = OCR_CAP_DIALOG.ocr_single_line(self.device.image)
        if has_word(text, '游记') and has_word(text, '上限'):
            if self.appear_then_click(POPUP_CONFIRM, interval=2):
                logger.info('Battle pass weekly EXP cap reached, confirming claim')
            return True
        return False

    def handle_level_up(self):
        """
        Full screen popup 游记等级提升 after claiming enough experience, closed by clicking anywhere
        """
        if self.appear_then_click(LEVEL_UP, interval=2):
            return True
        return False

    def ui_additional(self):
        if super().ui_additional():
            return True
        if self.handle_level_up():
            return True
        # The cover of a new season, shown once
        if self.appear_then_click(SEASON_START, interval=3):
            return True
        # The showcase of the 灵子 of the level 30 box
        if self.handle_soul_get():
            return True
        return False

    def is_claim_all_available(self):
        # 一键领取 is replaced by the gold 已解锁游记拾遗 when there is nothing to claim,
        # the red dot tells it is not a disabled look
        return self.appear(CLAIM_ALL) and red_count(self.device.image, CLAIM_ALL_NOTICE) >= 40

    def battle_pass_claim_all(self):
        """
        Click 一键领取 until it is gone, the free and the paid track share the same button.

        Returns:
            bool: If claimed anything

        Pages:
            in: page_battle_pass
            out: page_battle_pass
        """
        claimed = False
        confirm = Timer(1.5, count=3)
        self.interval_clear(CLAIM_ALL)
        for _ in self.loop():
            if self.handle_level_up():
                confirm.clear()
                continue
            if self.handle_reward():
                confirm.clear()
                continue
            # The 五星灵子 box of level 30
            if self.handle_soul_choice():
                confirm.clear()
                continue
            # Weekly EXP cap confirmation dialog after hitting the weekly 10,000 BP EXP limit
            if self.handle_weekly_cap():
                confirm.clear()
                continue
            if not self.appear(BATTLE_PASS_CHECK):
                confirm.clear()
                continue
            if self.is_claim_all_available():
                confirm.clear()
                if self.get_interval_timer(CLAIM_ALL, interval=3).reached():
                    self.device.click(CLAIM_ALL)
                    self.interval_reset(CLAIM_ALL, interval=3)
                    claimed = True
                continue
            if not confirm.started():
                confirm.start()
            if confirm.reached():
                break
        return claimed

    def soul_box_coming(self):
        """
        Returns:
            bool: If this claim crosses level 30 and brings the 灵子 box, whose choice needs the team

        Pages:
            in: page_battle_pass, tab reward
        """
        if not self.config.BattlePass.SoulChoice or not self.is_claim_all_available():
            return False
        level = self.battle_pass_level()
        return level >= SOUL_BOX_LEVEL > self.config.BattlePassLevel.Value

    def battle_pass_level(self):
        level = OCR_LEVEL.ocr_single_line(self.device.image)
        if not 1 <= level <= 200:
            logger.warning(f'Invalid battle pass level: {level}')
            return 0
        return level

    def battle_pass_tab_over(self):
        """
        Returns:
            bool: If all tasks of the tab are claimed. The cards are sorted when it opens, claimable, in progress and
                claimed: the first one tells

        Pages:
            in: page_battle_pass, tab task
        """
        return bool(get_button(CARD_CLAIMED).match(self.device.image, search=FIRST_CARD_TICK))

    def battle_pass_rests(self, level, over):
        """
        Args:
            level (int): The lower one of this look and the one before: a misread digit costs no day. 0 if not read
            over (set[str]): Task tabs with all of their tasks claimed

        Returns:
            bool: If nothing done before the server update can earn a reward that is lost then. The tasks give nothing
                but experience, of no use at the last level. Below it the open tasks of the week and of the season can
                wait for the next day, unless the week is over as well. Never on the last day of a season: the next one
                may open before the server update

        Pages:
            in: page_battle_pass
        """
        if level < BATTLE_PASS_LEVEL_MAX and (
                not is_late(self.config) or 'daily' not in over or ('weekly' not in over and is_week_end())):
            return False
        left = time_left(OCR_SEASON_LEFT.ocr_single_line(self.device.image))
        return left is not None and left >= timedelta(days=1)

    @alasio_task('BattlePass')
    def run(self):
        day = claim_looks('BattlePass')
        self.ui_ensure(page_battle_pass)

        logger.hr('Battle pass tasks', level=2)
        BATTLE_PASS_TAB.set('task', main=self)
        over = set()
        for tab in ('daily', 'weekly', 'season'):
            BATTLE_PASS_TASK_TAB.set(tab, main=self)
            # After a claim the cards may not be sorted again
            if not self.battle_pass_claim_all() and self.battle_pass_tab_over():
                over.add(tab)
        if 'weekly' in over:
            pass_kibo_count(self.config, done=True)

        logger.hr('Battle pass rewards', level=2)
        BATTLE_PASS_TAB.set('reward', main=self)
        if self.soul_box_coming():
            logger.info('This claim brings the 灵子 box of level 30, read the team first')
            self.team_professions_read()
            self.ui_ensure(page_battle_pass)
            BATTLE_PASS_TAB.set('reward', main=self)
        self.battle_pass_claim_all()
        # A box left in the bag, by this claim or an earlier one
        if self.config.BattlePass.SoulBox and self.config.BattlePass.SoulChoice:
            if not self.team_professions:
                self.team_professions_read()
            self.soul_box_open()
            self.ui_ensure(page_battle_pass)
            BATTLE_PASS_TAB.set('reward', main=self)

        level, before = self.battle_pass_level(), self.config.BattlePassLevel.Value
        logger.attr('BattlePassLevel', level)
        if level:
            self.config.BattlePassLevel.set(level)
        if self.battle_pass_rests(min(level, before), over):
            claim_rests('BattlePass', day)
        quests_delay(self.config)
