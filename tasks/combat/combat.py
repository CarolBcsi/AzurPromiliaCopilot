import time
from difflib import SequenceMatcher

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CANCEL, POPUP_CONFIRM
from assets.combat.finish.asset import (
    CHEST_CHECK,
    CHEST_CLAIM,
    CHEST_DECLINE,
    CRISIS_MVP,
    CRISIS_MVP_SMALL,
    CRISIS_RESULT_BACK,
    CRISIS_STATISTICS,
    DEFEAT_CHECK,
    DEFEAT_EXIT,
    DEFEAT_REVIVE,
    MAIN_RESULT_AGAIN,
    MAIN_RESULT_BACK,
    RESULT_AGAIN,
    RESULT_BACK,
)
from assets.combat.prepare.asset import COMBAT_SOLO, CRISIS_SOLO, SETUP_START
from assets.combat.state.asset import (
    COMBAT_APPROACH, COMBAT_AUTO_OFF, COMBAT_AUTO_ON, COMBAT_EXIT)
from module.base.button import ClickButton
from module.base.frames import save_frame
from module.base.words import new_kanji, variants
from module.exception import ChestKeptError
from module.ocr.keyword import normalize
from module.ocr.ocr import Ocr
from module.turns import turn_stopped
from tasks.base.page import Page
from tasks.combat.chest_goal import CombatChestGoal
from tasks.combat.enemy import enemy_bars
from tasks.combat.field import FieldCombat
from tasks.combat.marker_walk import ApproachWalk
from tasks.combat.stamina import CHEST_MULTI_MAX, CombatStamina
from tasks.combat.state import JOYSTICK_RADIUS, WALK_SPIRAL
from tasks.daily.calls import quests_call

# Seconds for the page of the stage to come back after a fight was left by its door. The game opens it again by itself,
# once in 63 visits of KiboSkill it stayed in the world (12-24 05:45, GameStuckError)
READY_WAIT = 6
# Seconds after the last tap on a result page: a loading screen is waited for that long (25 to 52 s until the page of
# the stage in four wins of 12-21 to 12-24, any wait ends after 60 s). From its end on a frame of a screen nobody knows
# is kept, then what closes it is looked for: the world shows without its buttons first, the page of the stage was there
# one look later. 12-24 10:38 a won fight ended after 60 s on a screen that was not seen by anyone
RETURN_LOADING = 180
RETURN_FRAME = 15
RETURN_RESCUE = 35
# The dialog at the door is its question when this much of the text is the same: 确定退出副本 with one wrong letter is
# 0.83. Seconds of another one before it is cancelled, and how many are: one that reads differently each time is the
# question too
EXIT_SIMILAR = 0.8
EXIT_UNREAD = 5
EXIT_CANCELS = 2
# Blank area at the bottom of the crisis MVP and score pages, a tap goes to the next page
CRISIS_RESULT_NEXT = ClickButton((560, 640, 720, 690), name='CRISIS_RESULT_NEXT')
# 危机讨伐 asks this after 不领取结算 (first seen 12-25), a chest for stamina or for nothing is left without a question
# (12-06, 12-21, 12-22)
CHEST_QUESTION = '是否放弃领取奖励并结算？'
OCR_CHEST_QUESTION = Ocr((300, 316, 1000, 404), name='OCR_CHEST_QUESTION')
# A fight longer than this is not progressing, let the stuck detector restart the game
FIGHT_TIMEOUT = 20 * 60
# No damage dealt for this long with the HUD up: an enemy that cannot be reached or hurt,
# leave the fight instead of waiting for its timer. Leaving costs nothing, like a loss
FIGHT_STALL = 120
# Seconds of the dungeon HUD without the auto toggle before the fight is taken by hand (live 12-04 01:15-01:20:
# 银光闪闪 II auto on and won, III without the toggle, nobody attacked and no damage for 120 s). Read from the HUD, any
# account, any stage. The toggle seems to need the three stars of the stage, not a clear: 8 wins by hand within its
# star time had it on the next run, 7 wins over it did not (production logs 12-04 .. 12-22)
MANUAL_AFTER = 3
# Native auto battle can stand idle among the enemies until the member is dead, neither its toggle nor another member
# woke it (JP 12-22, 告灵之章, two recorded fights): the fight is taken by hand after so many seconds without damage.
# Longer than a boss that cannot be hurt for a while: 33 s in a weekly boss that auto battle won (CN 12-21)
AUTO_IDLE = 60
# Auto battle walks to the chest itself, by hand when the goal 打开宝箱 stands so many seconds without the popup
AUTO_CHEST = 20
# Seconds without an enemy bar by hand before a turn of the walk spiral looks for the next wave
MANUAL_SEEK = 6


class Combat(FieldCombat, CombatStamina, CombatChestGoal, ApproachWalk):
    """
    One stage of the commissions, from its catalog (the page with 单人挑战) to its
    catalog again, as many times as wanted and affordable:

        ready page -> 单人挑战 -> setup -> 开始委托 -> loading -> dungeon HUD
        -> native auto walks and fights -> chest popup 打开宝箱
        -> 领取结算 (costs stamina or a ticket) / 不领取结算 (costs nothing)
        -> BATTLE RESULTS -> 再次挑战 / 返回 -> ready page

    Stamina is debited by 领取结算 only, entering and losing are free.
    Tasks navigate to the ready page of their stage and call combat().
    """
    # Stamina (or tickets) one claim costs, 0 for a free stage
    combat_cost = 0
    # Runs wanted in this call, 0 for as many as affordable
    combat_limit = 0
    # Stamina to keep
    combat_reserve = 0
    # False to leave the chest, the run then costs nothing (and gives nothing)
    combat_claim = True
    # The stage is known to be won before. Only then its chest may be given up when the game asks (CHEST_QUESTION): what
    # that costs a first clear was never seen
    combat_won_before = False
    # Desired max chest claim multiplier (1..3); default 1 keeps weekly/crisis/legacy callers untouched
    combat_chest_multiplier = 1
    # Runs finished in this call (chest reached), and claims among them
    combat_done = 0
    combat_claimed = 0
    # A won chest of this call was left because its price was not read: the next one would be as well
    combat_chest_unread = False
    # (TierMemory, group) the fights are counted in, set by the task before combat()
    combat_fights = None
    # Stamina as last read or computed, None if unknown
    combat_resource = None
    # The last fight ended without a win: lost or stalled, the character is out of the stage
    combat_defeated = False
    # How the last fight of this call ended, None if there was none:
    #   'won'      every wave beaten, also when its chest was not reached or was left (combat_claimed tells the claims)
    #   'lost'     the game says so (the CHALLENGE FAILED page)
    #   'stalled'  left after combat_stall seconds without damage and without the chest goal: says nothing about the
    #              strength of the team, an enemy may only have been out of reach
    combat_result = None
    # The stage was won by hand and left without its chest in this call
    combat_cleared_by_hand = False
    # Why a fight is taken by hand when its HUD shows no auto toggle
    combat_manual_reason = 'No auto battle on this stage: fight by hand'
    # Seconds without damage read before a fight is left as stalled
    combat_stall = FIGHT_STALL
    # Seconds native auto battle may stand idle before the fight is taken by hand, None to leave it to combat_stall
    combat_auto_patience = AUTO_IDLE
    # False for stages known to have no auto battle: the fight by hand starts at once, without 3 s looking for the
    # toggle (日渡尘影)
    combat_auto_exists = None

    """
    Hooks, overridden by stages with another currency or another catalog
    """

    def combat_resource_get(self):
        """
        Pages:
            in: ready page

        Returns:
            int | None: What the stage costs, stamina by default
        """
        return self.stamina_get()

    def combat_resource_get_chest(self):
        """
        Pages:
            in: chest popup

        Returns:
            int | None:
        """
        return self.stamina_get(chest=True)

    def is_combat_ready(self):
        """
        Returns:
            bool: If on the catalog of a stage, with the 单人挑战 button
        """
        return self.appear(COMBAT_SOLO) or self.appear(CRISIS_SOLO)

    def handle_combat_ready(self, interval=5):
        """
        Returns:
            bool: If clicked 单人挑战
        """
        if self.appear_then_click(COMBAT_SOLO, interval=interval):
            return True
        if self.appear_then_click(CRISIS_SOLO, interval=interval):
            return True
        return False

    """
    Run count
    """

    def combat_remaining(self, resource):
        """
        Args:
            resource (int | None): Current stamina

        Returns:
            int: Runs still wanted and affordable
        """
        if self.combat_limit:
            left = self.combat_limit - self.combat_done
        else:
            left = 999
        if self.combat_claim and self.combat_cost > 0:
            if resource is None:
                return 0
            left = min(left, (resource - self.combat_reserve) // self.combat_cost)
        return max(left, 0)

    def combat_chest_target_multiplier(self, resource, base_cost):
        """
        Compute the safe chest claim multiplier in 1..CHEST_MULTI_MAX.
        Respects `combat_chest_multiplier`, `combat_reserve`, and remaining `combat_limit - combat_done`.

        Args:
            resource (int | None): Current stamina
            base_cost (int): Stamina cost of one (1x) claim

        Returns:
            int: Safe multiplier >= 1
        """
        max_mult = max(1, min(int(self.combat_chest_multiplier), CHEST_MULTI_MAX))
        if max_mult <= 1 or base_cost <= 0 or resource is None:
            return 1
        affordable = (resource - self.combat_reserve) // base_cost
        if self.combat_limit > 0:
            remaining_runs = self.combat_limit - self.combat_done
        else:
            remaining_runs = max_mult
        return max(1, min(max_mult, affordable, remaining_runs))

    """
    Prepare
    """

    # The stage may go to its result pages before its HUD or its chest was seen
    combat_direct_result = False

    def combat_prepare(self, skip_first_screenshot=True):
        """
        Pages:
            in: ready page, setup page, or loading into the dungeon after 再次挑战
            out: dungeon HUD (or anything after it: cutscene, chest popup)

        Returns:
            bool: False if no run is wanted or affordable
        """
        logger.hr('Combat prepare', level=2)
        checked = False
        # The result page is the one of the run before until it was gone, 再次挑战 is tapped on that one only
        old_result = self.combat_done > 0
        gone = Timer(1, count=3)
        for _ in self.loop(skip_first=skip_first_screenshot):
            # End
            if self.is_combat_executing() or self.is_combat_cutscene():
                logger.info('Combat started')
                break
            new_result = False
            if self.combat_direct_result:
                result = self.appear(RESULT_AGAIN) or self.combat_execute_end() is not None
                if result:
                    # One picture without it was no other page
                    gone.clear()
                elif old_result and (self.is_loading() or self.is_combat_ready() or gone.start().reached()):
                    old_result = False
                new_result = result and not old_result
            if self.appear(CHEST_CHECK) or new_result and self.combat_execute_end() is not None:
                # Auto battle persists between fights, a fight may end before we see it
                logger.info('Combat started and already ended')
                break

            # It may show before the HUD does (入门训练, live 12-25)
            if self.handle_fight_guide():
                continue
            if self.handle_combat_popup():
                continue
            # Setup page
            if self.appear_then_click(SETUP_START, interval=5):
                continue
            # Ready page
            if self.is_combat_ready():
                if not checked:
                    checked = True
                    self.combat_resource = self.combat_resource_get()
                    remaining = self.combat_remaining(self.combat_resource)
                    logger.attr('CombatRemaining', remaining)
                    if remaining <= 0:
                        logger.info('No more combat wanted or affordable')
                        return False
                if self.handle_combat_ready():
                    continue
            if new_result:
                # 再次挑战 shows before 返回: the page is not all there yet
                continue
            # Still on the result page after 再次挑战, same interval as combat_finish()
            if self.appear_then_click(RESULT_AGAIN, interval=3):
                continue
            if self.appear_then_click(MAIN_RESULT_AGAIN, interval=3):
                continue
        # The next fight is on: six runs in a row are six times 领取 and 再次挑战 with nothing between them
        self.device.click_record_clear()
        return True

    """
    Execute
    """

    def combat_execute(self, skip_first_screenshot=True):
        """
        Pages:
            in: dungeon HUD, or loading into it
            out: chest popup or BATTLE RESULTS (victory), or the CHALLENGE FAILED page

        Returns:
            bool | str: True on victory, False on defeat, 'cleared' when a stage fought by hand was won but its
                chest was not reached, and it was left without it
        """
        logger.hr('Combat execute', level=2)
        self.device.screenshot_interval_set('combat')
        self.combat_approach_reset()
        self.combat_progress_reset()
        self.approach_walk_begin()
        self.combat_chest_reset()
        self.combat_result = None
        stuck_timer = Timer(10).start()
        fight_timeout = Timer(FIGHT_TIMEOUT).start()
        # None until the HUD tells: True when the stage has no auto battle
        self.combat_manual = None
        self.combat_auto_idle = False
        self._auto_waited = 0.
        no_toggle = Timer(MANUAL_AFTER, count=3)
        win = True
        try:
            win = self._combat_execute_loop(skip_first_screenshot, stuck_timer, fight_timeout, no_toggle)
        finally:
            if self.combat_manual:
                self.control_end()
                self.approach_walk_end()
                self.joystick.release()
        self.device.screenshot_interval_set()
        if self.combat_result is None:
            self.combat_result = 'won' if win else 'lost'
        logger.attr('CombatResult', self.combat_result)
        return win

    def _combat_execute_loop(self, skip_first_screenshot, stuck_timer, fight_timeout, no_toggle):
        win = True
        auto_chest = Timer(AUTO_CHEST)
        for _ in self.loop(skip_first=skip_first_screenshot):
            # End
            end = self.combat_execute_end()
            if end is not None:
                if end:
                    logger.info('Combat win')
                else:
                    logger.warning('Combat lost')
                    win = False
                break

            # In the fight, native auto does the job, the HUD stays while it goes on
            if self.is_combat_executing():
                if stuck_timer.reached() and not fight_timeout.reached():
                    self.device.stuck_record_clear()
                    stuck_timer.reset()
                if self.is_combat_chest_goal():
                    # Won: no stall and no loss from here on, only the chest is left
                    if not self.combat_manual:
                        if not auto_chest.start().reached():
                            continue
                        logger.info('Auto battle does not open the chest')
                        self.combat_manual = True
                        self.combat_manual_reset()
                    self.control_release()
                    if self.combat_chest_step() == 'timeout':
                        logger.warning('The chest was not reached, leave the stage without it')
                        self.combat_leave()
                        win = 'cleared'
                        break
                    continue
                auto_chest.clear()
                stalled = self.combat_progress_update(read=not self._approach_seen)
                if stalled > self.combat_stall:
                    logger.warning(f'No damage dealt for {int(stalled)}s, the fight does not progress, leave it')
                    self.combat_leave()
                    self.combat_result = 'stalled'
                    win = False
                    break
                if self.combat_manual is None:
                    if self.combat_auto_exists is False:
                        logger.info(self.combat_manual_reason)
                        self.combat_manual = True
                        self.combat_manual_reset()
                    elif self.appear(COMBAT_AUTO_ON) or self.appear(COMBAT_AUTO_OFF):
                        self.combat_manual = False
                    else:
                        no_toggle.start()
                        if no_toggle.reached():
                            logger.warning(self.combat_manual_reason)
                            self.combat_manual = True
                            self.combat_manual_reset()
                if self.combat_manual:
                    # The toggle is at the same place on and off, the asset of on is the gear beside it
                    if self.combat_auto_idle and self.is_combat_auto_on():
                        self.click_interval(COMBAT_AUTO_OFF, interval=3)
                    self.combat_manual_step()
                    continue
                if self.is_combat_auto_idle():
                    logger.warning('Auto battle stands idle among the enemies: turn it off, fight by hand')
                    self.combat_auto_idle = self.combat_manual = True
                    self.combat_manual_reset()
                    self.combat_progress_reset()
                    continue
                if self.handle_combat_auto():
                    continue
                if self.handle_combat_approach():
                    continue
                continue
            self.combat_progress_update(hud=False)
            if self.handle_fight_guide():
                continue
            # The boss entrance cutscene, skipped like the story (SKIP next to AUTO)
            if self.is_combat_cutscene():
                if stuck_timer.reached() and not fight_timeout.reached():
                    self.device.stuck_record_clear()
                    stuck_timer.reset()
                if self.handle_story_skip():
                    continue
                continue
            # The question SKIP may ask, 是否确认跳过本段剧情
            if self.handle_story_skip():
                continue
            if self.handle_combat_popup():
                continue
            # The card of a reward over the chest popup, a tap on the chest came late
            if self.handle_item_detail():
                continue
            # Loading screens and skill cut-ins have no HUD, just wait. A held attack is lifted until the HUD is back
            if self.combat_manual:
                self.control_release()
            if self.handle_auto_collect_popup():
                continue
        return win

    def handle_combat_popup(self):
        """
        A popup of a stage of its own over its HUD, overridden by the stages that have one

        Returns:
            bool: If clicked
        """
        return False

    def is_combat_approach(self):
        """
        Returns:
            bool: If the HUD asks to walk to the place to investigate (前往调查) before the enemies come
        """
        return self.appear(COMBAT_APPROACH)

    def approach_got_on(self):
        """
        The way back takes its time too: combat_stall counts from here
        """
        self._progress_time = time.time()

    def combat_exit_button(self):
        """
        Returns:
            Asset: The door of the HUD that leaves the fight
        """
        return COMBAT_EXIT

    def combat_execute_end(self):
        """
        Returns:
            bool | None: True on the chest popup or the result page, False on the page of a lost fight,
                None while the fight goes on
        """
        if self.appear(CHEST_CHECK):
            return True
        if self.appear(DEFEAT_CHECK):
            return False
        # The game can go straight to BATTLE RESULTS without showing the chest.
        if self.appear(RESULT_AGAIN) and self.appear(RESULT_BACK):
            return True
        return None

    """
    By hand, on a stage without auto battle
    """

    combat_manual = None
    # Taken from native auto battle, its toggle has to stay off
    combat_auto_idle = False
    _manual_seek = None
    _manual_holds = 0

    # The last time auto battle had nothing to fight
    _auto_waited = 0.

    def is_combat_auto_idle(self):
        """
        Returns:
            bool: If native auto battle has dealt no damage for combat_auto_patience seconds with enemies in reach. The
                way to a wave (前往调查, 待机中) does not count
        """
        if self.combat_auto_patience is None:
            return False
        now = time.time()
        if self.is_combat_waiting():
            self._auto_waited = now
            return False
        return (now - max(self._progress_time, self._auto_waited) > self.combat_auto_patience
                and self.is_combat_auto_on())

    def combat_manual_reset(self):
        self.field_timers_reset()
        self._manual_locked = False
        self._manual_seek = Timer(MANUAL_SEEK).start()
        self._manual_holds = 0
        self.control_reset()

    def combat_manual_step(self):
        """
        One look of a fight by hand (tasks/combat/controller.py: a look every ~0.25 s, one input a look). 前往调查 is
        walked to, an outward spiral looks for the next wave.

        Pages:
            in: dungeon HUD
        """
        bars = enemy_bars(self.device.image)
        if not bars and self.is_approach_goal():
            self.control_release()
            self._manual_seek.reset()
            if not self.approach_walk_step():
                # No marker seen yet. The place to investigate is ahead of the character when the fight begins
                self.control_step(bars, approach=True)
            return
        self.approach_walk_end()
        # In a fight: an enemy bar, the COMBO counter, or damage dealt a moment ago. The bar of a big enemy close by
        # is often cut at the top of the screen or drawn with its level beside it (苍雷之卫 I, live 12-03)
        if bars or self.is_combo() or time.time() - self._progress_time < MANUAL_SEEK:
            self._manual_seek.reset()
            self._manual_holds = 0
            self.control_step(bars)
            return
        self._manual_locked = False
        if self._manual_seek.reached() and self._manual_holds < len(WALK_SPIRAL):
            dx, dy, duration = WALK_SPIRAL[self._manual_holds]
            self._manual_holds += 1
            logger.info(f'Nothing to fight in sight, walk ({dx}, {dy}) for {duration}s')
            self.control_release()
            self.joystick_hold(dx=dx * JOYSTICK_RADIUS, dy=dy * JOYSTICK_RADIUS, duration=duration)
            self._manual_seek.reset()
            return
        # Enemies hidden by the camera or the HUD: the attacks reach what is close
        self.control_step(bars)

    """
    Finish
    """

    def _combat_chest_decide(self):
        """
        Pages:
            in: chest popup

        Returns:
            bool: True to claim, False to leave the chest
        """
        if not self.combat_claim:
            self.combat_done += 1
            logger.info('Leave the chest, as asked')
            return False
        if self.combat_cost <= 0:
            if (self.chest_get_multiplier() or 1) > 1 and self.chest_set_multiplier(1) != 1:
                return self._combat_chest_leave('the multiplier is not set back to 1')
            self.combat_done += 1
            self.combat_claimed += 1
            return True

        # The client keeps the multiplier selected last, one for the chests of every kind, also over a restart
        # (pageDungeonReward_LastSaveRate in the PlayerPrefs, saved on selecting it). Only a weekly boss is always 1x
        resource = self.combat_resource_get_chest()
        if resource is None:
            resource = self.combat_resource
        self.combat_resource = resource
        shown, price = self.chest_look(self.combat_cost, select=self.combat_chest_multiplier > 1)
        if shown is None:
            if price is None:
                if not self.combat_chest_price_known():
                    return self._combat_chest_leave('neither its price nor its multiplier is read', unread=True)
                logger.warning(f'Chest cost not readable, it is always {self.combat_cost} here')
            elif price > self.combat_cost and not self._combat_chest_single(price):
                return self._combat_chest_leave(
                    f'it costs {price} in place of {self.combat_cost}, no multiplier read', unread=True)
        cost = self.combat_cost
        if resource is not None and resource < cost:
            return self._combat_chest_leave(f'not enough to claim it: {resource} < {cost}')

        mult = 1
        if shown is not None:
            # No more than wanted, planned and there: a won chest is claimed fewer times before it is left
            target = self.combat_chest_target_multiplier(resource, cost)
            mult = shown
            if shown != target:
                mult = self.chest_set_multiplier(target) or shown
                if mult <= target:
                    # The price follows the selector
                    for _ in self.loop(timeout=2):
                        price = self.chest_read_price(cost * mult)
                        if price == cost * mult:
                            break
            if mult > target:
                return self._combat_chest_leave(f'its multiplier stays at {mult}, wanted {target}')
            if price is not None and price > cost * mult:
                return self._combat_chest_leave(f'it costs {price} at {mult}x, not {cost * mult}')

        logger.attr('ChestCost', cost * mult)
        if mult > 1:
            logger.attr('ChestMultiplier', mult)
        self.combat_done += mult
        self.combat_claimed += mult
        if resource is not None:
            self.combat_resource = resource - cost * mult
        return True

    def _combat_chest_single(self, price):
        """
        A price of two or three claims tells of a selector that was not read: set it to one claim.

        Args:
            price (int): As read, more than one claim

        Returns:
            bool: If the popup says the price of one claim now
        """
        cost = self.combat_cost
        if price not in [cost * mult for mult in range(2, CHEST_MULTI_MAX + 1)]:
            return False
        logger.info(f'The chest costs {price}, {price // cost} claims by its price, its multiplier is not read')
        self.chest_set_multiplier(1, current=price // cost)
        for _ in self.loop(timeout=2):
            if self.chest_read_price(cost) == cost:
                return True
        return False

    def combat_chest_price_known(self):
        """
        Returns:
            bool: If the popup on screen is surely of a chest that has one price only, then it need not be read
        """
        return False

    def _combat_chest_leave(self, reason, unread=False):
        """
        A won chest that is not claimed as planned: never for more than that. The popup is kept in log/combat, and no
        further run of the stage is started for the same answer.

        Args:
            reason (str): For the log
            unread (bool): If its price is not told. The fights of the day end (combat_fights), and the player is told

        Returns:
            bool: False, for _combat_chest_decide()
        """
        from module.base.private import privacy_mask
        logger.warning(f'Leave the chest: {reason}')
        file = save_frame(privacy_mask(self.device.image), 'combat', 'chest_left')
        if unread:
            self.combat_chest_unread = True
            if self.combat_fights is not None:
                # Now: the game may ask about the chest of a first clear, ChestKeptError ends the task before result()
                tiers, group = self.combat_fights
                tiers.chest_unread(group)
            self._combat_chest_tell(file)
        self.combat_done += 1
        self.combat_limit = self.combat_done
        return False

    def _combat_chest_tell(self, file):
        """
        Args:
            file (str | None): The picture of the popup
        """
        from module.notify import notify_lang, send, text
        lang = notify_lang(self.config)
        send(self.config, 'need_you', text(
            lang, '打赢了，但宝箱没有领', 'A fight was won, its chest was not claimed',
            '戦闘には勝利しましたが、宝箱を受け取っていません'), [
            text(lang, '读不出这个宝箱要花多少体力或钥石，所以没有领，也没有花费。今天不再打这类关卡，其他任务照常',
                 'The price of the chest was not readable, so it was left and nothing was spent. No more stages of '
                 'this kind are fought today, the other tasks go on',
                 '宝箱の消費量を読み取れなかったため、受け取らず、何も消費していません。この種類のステージは今日は'
                 'もう戦いません。ほかのタスクは通常どおりです'),
            text(lang, '请把截图发给我们，并先手动领取今天的奖励',
                 'Please send us the screenshot, and claim the rewards of today by hand for now',
                 'スクリーンショットをお送りください。今日の報酬は手動で受け取ってください'),
            text(lang, f'截图：{file}', f'Screenshot: {file}', f'スクリーンショット：{file}') if file else ''])

    def _combat_chest_question(self):
        """
        CHEST_QUESTION, asked after 不领取结算. Any other dialog is left alone.

        Returns:
            bool: If the question is up and answered with 确认

        Raises:
            ChestKeptError: The stage may be a first clear, its chest is not given up. The question would come again
                after each 不领取结算, so the game is opened anew
        """
        from module.base.private import privacy_mask
        if not self.appear(POPUP_CONFIRM):
            return False
        text = normalize(''.join(r.ocr_text for r in OCR_CHEST_QUESTION.detect_and_ocr(self.device.image)))
        if not any(normalize(word) in text for word in variants(CHEST_QUESTION)):
            return False
        if not self.combat_won_before:
            logger.warning('Asked to give up a chest of what may be a first clear: 取消, neither claimed nor given up')
            save_frame(privacy_mask(self.device.image), 'combat', 'chest_question')
            self.device.click(POPUP_CANCEL)
            raise ChestKeptError('The chest of a stage not known to be won before is left')
        if self.appear_then_click(POPUP_CONFIRM, interval=3):
            logger.info('Give up the chest, the stage was won before')
        return True

    def _combat_can_again(self):
        """
        Returns:
            bool: If another run is wanted and affordable, decided on the result page
        """
        remaining = self.combat_remaining(self.combat_resource)
        logger.info(f'Combat done {self.combat_done}, stamina left {self.combat_resource}, '
                    f'remaining runs {remaining}')
        return remaining > 0 and not turn_stopped(self.config)

    def combat_finish(self, skip_first_screenshot=True):
        """
        Pages:
            in: chest popup, or any page after it
            out: ready page when leaving, or page_main if the game does not open it again,
                or loading into the next fight after 再次挑战

        Returns:
            bool: True if left to the ready page, False if running again
        """
        logger.hr('Combat finish', level=2)
        claim = None
        again = None
        answered = reopen = False
        # What the decision on the chest changes
        before = self.combat_done, self.combat_claimed, self.combat_resource
        stuck_timer = Timer(10).start()
        self._return_since = None
        for _ in self.loop(skip_first=skip_first_screenshot):
            if reopen and not self.is_combat_executing():
                # The stage may end itself on the way back to the chest: no finger is left down on what comes next
                self.joystick.release()
            # End
            if self.is_combat_ready():
                logger.info('Combat finished')
                return True

            # Chest popup
            if self.appear(CHEST_CHECK):
                if claim is None:
                    claim = self._combat_chest_decide()
                button = CHEST_CLAIM if claim else CHEST_DECLINE
                if self.appear_then_click(button, interval=3):
                    answered = True
                    continue
                continue
            # Only after the own 不领取结算
            if answered and not claim and self._combat_chest_question():
                continue
            # The second tap on the chest came late and opened the card of a reward over the popup
            if self.handle_item_detail():
                continue
            # BATTLE RESULTS
            if self.appear(RESULT_AGAIN):
                if again is None:
                    if claim is None:
                        # No chest decision: the cost and claim count are unknown. A leftover is already counted.
                        if not self.combat_limit or self.combat_done < self.combat_limit:
                            self.combat_done += 1
                        self.combat_resource = None
                        logger.info('Result without a chest popup, return to the catalog')
                        again = False
                    else:
                        again = self._combat_can_again()
                if again:
                    if self.appear_then_click(RESULT_AGAIN, interval=3):
                        return False
                else:
                    if self.appear_then_click(RESULT_BACK, interval=3):
                        self.combat_return_reset()
                        continue
                continue
            # 主线委托: 返回 / 再次挑战 / 下一关, its buttons sit further left
            if self.appear(MAIN_RESULT_AGAIN):
                if again is None:
                    again = self._combat_can_again()
                if again:
                    if self.appear_then_click(MAIN_RESULT_AGAIN, interval=3):
                        return False
                else:
                    if self.appear_then_click(MAIN_RESULT_BACK, interval=3):
                        self.combat_return_reset()
                        continue
                continue
            if self.handle_combat_result():
                continue
            # Crisis: MVP -> score -> result with its own 返回
            if self.appear_then_click(CRISIS_RESULT_BACK, interval=3):
                self.combat_return_reset()
                continue
            if (self.is_crisis_result() and not self.appear(CRISIS_RESULT_BACK)
                    and self.click_interval(CRISIS_RESULT_NEXT, interval=3)):
                continue
            # After a claim some stages show the HUD again with a countdown
            # (打开宝箱，领取任务奖励), it can last a minute
            if self.is_combat_executing():
                if stuck_timer.reached():
                    self.device.stuck_record_clear()
                    stuck_timer.reset()
                # A tap beside the popup closed it before the answer: open the chest again, else the stage ends itself
                # after five minutes without a claim (JP 12-22). The new popup is decided on anew
                if claim is not None and not answered:
                    logger.warning('The chest popup closed without an answer')
                    self.combat_done, self.combat_claimed, self.combat_resource = before
                    claim = None
                    reopen = True
                    self.combat_chest_reset()
                if reopen and self.is_combat_chest_goal():
                    if self.combat_chest_step() == 'timeout':
                        logger.warning('The chest was not reached again')
                        reopen = False
                continue
            if self.handle_reward():
                continue
            if self.combat_return():
                return True
        return True

    def combat_return_reset(self):
        """
        The last result page was tapped away
        """
        self._return_since = Timer(0).start()
        # Since the last look with a screen that is known
        self._return_unknown = Timer(RETURN_FRAME).start()
        self._return_loading = self._return_frame = False
        self._return_world = Timer(READY_WAIT, count=3)
        # No BACK: nobody knows what it does on the way out of a fight
        self.rescue_reset(wait=RETURN_RESCUE, back_wait=RETURN_LOADING)

    def combat_return(self):
        """
        One look on the way from the last result page to the page of the stage, at a screen nothing else handled

        Returns:
            bool: If the game is in the world and stays there, the page of the stage does not come back
        """
        if self._return_since is None:
            return False
        seconds = self._return_since.current_time()
        if self.is_loading():
            if not self._return_loading:
                self._return_loading = True
                logger.info(f'Loading after the fight, {seconds:.0f}s after its last page')
            self._return_world.clear()
            self._return_unknown.reset()
            if seconds < RETURN_LOADING:
                self.device.stuck_record_clear()
                self.rescue_reset(wait=RETURN_RESCUE, back_wait=RETURN_LOADING)
            return False
        if self.is_in_main():
            if self._return_world.start().reached():
                logger.warning('The page of the stage did not come back after the fight, the game is in the world')
                return True
            return False
        self._return_world.clear()
        if not self._return_frame and self._return_unknown.reached():
            self._return_frame = True
            path = save_frame(self.device.image, 'combat', 'return_unknown', keep=50)
            logger.warning(f'Nothing known for {self._return_unknown.current_time():.0f}s, {seconds:.0f}s after the '
                           f'last page of the fight: {path}')
        self.ui_rescue()
        return False

    def is_crisis_result(self):
        """
        Returns:
            bool: If one of the pages after 危机讨伐 is on: MVP, score, result. The button 战斗统计 lets the scenery
                through and one click may come too early: 12-23 07:27 it was not seen again on the MVP page, stuck
        """
        return self.appear(CRISIS_MVP) or self.appear(CRISIS_MVP_SMALL) or self.appear(CRISIS_STATISTICS)

    def handle_combat_result(self):
        """
        Pages of a stage of its own after its fight, overridden by the stages that have them

        Returns:
            bool: If clicked
        """
        return False

    # The question of the door, for fights where it can come again after combat_leave(): in the loading after a lesson
    # (12-28). None confirms any dialog
    combat_exit_question = None
    # Since when a dialog is on that does not read as the question, and what those said that were cancelled
    _exit_unread = None
    _exit_cancelled = ()

    def is_exit_question(self):
        """
        Returns:
            bool: If the dialog asks combat_exit_question, a letter may be misread
        """
        return self._is_one_of(self.dialog_text(), variants(self.combat_exit_question))

    @staticmethod
    def _is_one_of(text, words):
        text = normalize(new_kanji(text))
        return any(SequenceMatcher(None, text, normalize(new_kanji(word))).ratio() >= EXIT_SIMILAR for word in words)

    def handle_combat_exit(self):
        """
        Returns:
            bool: If the question of the door was confirmed
        """
        if not self.combat_exit_question:
            return self.handle_popup_confirm()
        if not self.appear(POPUP_CONFIRM):
            self._exit_unread = None
            return False
        if not self.interval_is_reached(POPUP_CONFIRM, interval=2):
            return False
        if self.is_exit_question():
            # OCR can outlast the dialog. Verify the text again on a fresh screenshot before touching it.
            before = getattr(self.device, 'frame_time', None)
            self.device.screenshot()
            if before is not None and self.device.frame_time <= before:
                # The same picture of the cloud game again
                return False
            if self.appear(POPUP_CONFIRM) and self.is_exit_question():
                self._exit_unread, self._exit_cancelled = None, ()
                return self.handle_popup_confirm()
            return False
        if self._exit_unread is None:
            self._exit_unread = Timer(EXIT_UNREAD).start()
        if not self._exit_unread.reached():
            return False
        # Waiting on would end in a restart, and the same again in the next lesson
        self._exit_unread = None
        self._rescue_notice()
        path = save_frame(self.device.image, 'combat', 'exit_unread', keep=20)
        text = self.dialog_text()
        if len(self._exit_cancelled) < EXIT_CANCELS and not self._is_one_of(text, self._exit_cancelled):
            self._exit_cancelled += (text,)
            logger.warning(f'Not the question of the door, cancel it: {path}')
            if self.appear_then_click(POPUP_CANCEL, interval=2):
                return False
        # The door brings it again: it is its question, whatever is read
        logger.warning(f'The dialog at the door comes again, confirm it: {path}')
        self._exit_cancelled = ()
        return self.handle_popup_confirm()

    def combat_leave(self, skip_first_screenshot=True):
        """
        Leave the fight: the door at the top left, then 确认 on 确定退出副本?

        Pages:
            in: dungeon HUD
            out: loading out of the dungeon, see combat_defeat_exit()
        """
        logger.hr('Combat leave', level=2)
        # A walk may end here: its finger was down for 4.5 min on all that came after it (live 12-26)
        self.joystick.release()
        confirmed = False
        self._exit_unread, self._exit_cancelled = None, ()
        for _ in self.loop(skip_first=skip_first_screenshot):
            # End
            if confirmed and not self.is_combat_executing() and not self.appear(POPUP_CONFIRM):
                break

            if self.handle_combat_exit():
                confirmed = True
                continue
            if self.combat_exit_question and self.appear(POPUP_CONFIRM):
                continue
            if not confirmed and self.appear_then_click(self.combat_exit_button(), interval=3):
                continue

    def combat_defeat_exit(self, skip_first_screenshot=True):
        """
        Pages:
            in: CHALLENGE FAILED page, or the loading after combat_leave()
            out: wherever the game goes after it, the world or the catalog
        """
        logger.hr('Combat defeat exit', level=2)
        for _ in self.loop(skip_first=skip_first_screenshot):
            if self.combat_result == 'stalled' and self.combat_exit_question and self.appear(POPUP_CONFIRM):
                self.handle_combat_exit()
                continue
            # Back in the lesson after a dialog that was cancelled
            if self._exit_cancelled and self.is_combat_executing():
                self.appear_then_click(self.combat_exit_button(), interval=3)
                continue
            # End
            if not self.appear(DEFEAT_CHECK):
                if self.is_combat_ready() or any(self.ui_page_appear(page) for page in Page.iter_pages()):
                    break

            if self.appear_then_click(DEFEAT_EXIT, interval=3):
                continue
            if self.appear_then_click(DEFEAT_REVIVE, interval=3):
                continue

    def combat_ready_wait(self):
        """
        Returns:
            bool: If the page of the stage came back by itself after a fight that was left

        Pages:
            in: wherever combat_defeat_exit() ended
        """
        for _ in self.loop(skip_first=False, timeout=READY_WAIT):
            if self.is_combat_ready():
                return True
        logger.info('The page of the stage did not come back after the fight')
        return False

    def combat_reopen(self):
        """
        Open the page of the stage of combat() again from anywhere, overridden by the tasks that know the way.

        Returns:
            bool: If the stage is selected, ready for combat_prepare()
        """
        return False

    def combat_call_quests(self):
        """
        Runs earn activity and battle pass exp, let their tasks claim it.
        Both calls do nothing when the task is disabled.
        """
        quests_call(self.config)

    """
    Main loop
    """

    def combat(self, cost, limit=None, reserve=0, claim=True):
        """
        Run the stage whose ready page is on screen.

        Args:
            cost (int): Stamina (or tickets) one claim costs, 0 for a free stage
            limit (int | None): Runs wanted, None for as many as the stamina allows. A rest of 0 is no run
            reserve (int): Stamina to keep
            claim (bool): False to leave every chest (no cost, no reward)

        Returns:
            int: Runs finished

        Pages:
            in: ready page (or setup page) of the stage
            out: ready page, or wherever the game goes after a defeat (see combat_defeated)
        """
        if not claim and limit is None:
            limit = 1
        self.combat_cost = cost
        self.combat_limit = limit or 0
        self.combat_reserve = reserve
        self.combat_claim = claim
        self.combat_done = 0
        self.combat_claimed = 0
        self.combat_chest_unread = False
        self.combat_resource = None
        self.combat_defeated = False
        self.combat_result = None
        self.combat_cleared_by_hand = False
        if limit is not None and limit <= 0:
            logger.info('Combat: no run left to do')
            return 0

        while 1:
            logger.hr('Combat', level=2)
            logger.info(f'Combat, cost={cost}, limit={limit or "-"}, reserve={reserve}, claim={claim}, '
                        f'done={self.combat_done}')
            if not self.combat_prepare():
                break
            result = self.combat_execute()
            if result == 'cleared':
                # Out of the arena the way of a defeat, then the run again, with auto battle if it is there now.
                # Once: the same chest is as far away the second time
                again = not self.combat_cleared_by_hand
                self.combat_cleared_by_hand = True
                self.combat_defeat_exit()
                if again and (self.combat_ready_wait() or self.combat_reopen()):
                    continue
                if again:
                    logger.warning('The page of the stage cannot be opened again, no more runs of it')
                else:
                    logger.warning('Won by hand twice without reaching the chest, no more runs of this stage')
                # The limits of a loss hold for the caller (losses of the day, a lower difficulty, tomorrow): with
                # stamina left the task would come back to the same chest every half hour. combat_result says 'won'
                self.combat_defeated = True
                break
            if not result:
                self.combat_defeated = True
                self.combat_defeat_exit()
                break
            if self.combat_finish():
                break

        logger.attr('CombatDone', self.combat_done)
        logger.attr('CombatClaimed', self.combat_claimed)
        return self.combat_done

    def combat_leftover(self, skip_first_screenshot=True):
        """
        Finish a fight left over on screen, the game may be anywhere when a task starts.
        A leftover chest is claimed if the stamina allows, there is no next run.

        Returns:
            bool: If a combat page was handled
        """
        if not skip_first_screenshot or not self.device.has_cached_screenshot():
            self.device.screenshot()
        in_fight = self.is_combat_executing() or self.is_combat_cutscene()
        after_fight = (self.appear(CHEST_CHECK) or self.appear(RESULT_AGAIN)
                       or self.is_crisis_result() or self.appear(DEFEAT_CHECK))
        if not in_fight and not after_fight:
            return False

        logger.hr('Combat leftover', level=1)
        self.combat_cost = 0
        # One run, already counted: no 再次挑战
        self.combat_limit = 1
        self.combat_done = 1
        self.combat_reserve = 0
        self.combat_claim = True
        self.combat_chest_multiplier = 1
        self.combat_claimed = 0
        self.combat_resource = None
        self.combat_defeated = False
        if self.appear(CHEST_CHECK):
            # The chest tells its own cost
            self.combat_cost = self.chest_single_cost()
        if in_fight or self.appear(DEFEAT_CHECK):
            result = self.combat_execute()
            if result == 'cleared':
                self.combat_defeat_exit()
                return True
            if not result:
                self.combat_defeated = True
                self.combat_defeat_exit()
                return True
            self.combat_cost = self.chest_single_cost()
        self.combat_finish()
        return True
