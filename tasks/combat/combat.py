from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from assets.combat.finish.asset import (
    CHEST_CHECK,
    CHEST_CLAIM,
    CHEST_DECLINE,
    CRISIS_RESULT_BACK,
    CRISIS_STATISTICS,
    DEFEAT_CHECK,
    DEFEAT_EXIT,
    MAIN_RESULT_AGAIN,
    MAIN_RESULT_BACK,
    RESULT_AGAIN,
    RESULT_BACK,
)
from assets.combat.prepare.asset import COMBAT_SOLO, CRISIS_SOLO, SETUP_START
from assets.combat.state.asset import COMBAT_EXIT
from module.base.button import ClickButton
from tasks.base.page import Page
from tasks.combat.stamina import CombatStamina
from tasks.combat.state import CombatState

# Blank area at the bottom of the crisis MVP and score pages, a tap goes to the next page
CRISIS_RESULT_NEXT = ClickButton((560, 640, 720, 690), name='CRISIS_RESULT_NEXT')
# A fight longer than this is not progressing, let the stuck detector restart the game
FIGHT_TIMEOUT = 20 * 60
# No damage dealt for this long with the HUD up: an enemy that cannot be reached or hurt,
# leave the fight instead of waiting for its timer. Leaving costs nothing, like a loss
FIGHT_STALL = 120


class Combat(CombatState, CombatStamina):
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
    # Runs finished in this call (chest reached), and claims among them
    combat_done = 0
    combat_claimed = 0
    # Stamina as last read or computed, None if unknown
    combat_resource = None
    # The last fight was lost
    combat_defeated = False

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

    """
    Prepare
    """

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
        for _ in self.loop(skip_first=skip_first_screenshot):
            # End
            if self.is_combat_executing() or self.is_combat_cutscene():
                logger.info('Combat started')
                break
            if self.appear(CHEST_CHECK):
                # Auto battle persists between fights, a fight may end before we see it
                logger.info('Combat started and already ended')
                break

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
            # Still on the result page after 再次挑战, same interval as combat_finish()
            if self.appear_then_click(RESULT_AGAIN, interval=3):
                continue
            if self.appear_then_click(MAIN_RESULT_AGAIN, interval=3):
                continue
        return True

    """
    Execute
    """

    def combat_execute(self, skip_first_screenshot=True):
        """
        Pages:
            in: dungeon HUD, or loading into it
            out: chest popup (victory) or the CHALLENGE FAILED page

        Returns:
            bool: True on victory, False on defeat
        """
        logger.hr('Combat execute', level=2)
        self.device.screenshot_interval_set('combat')
        self.combat_approach_reset()
        self.combat_progress_reset()
        stuck_timer = Timer(10).start()
        fight_timeout = Timer(FIGHT_TIMEOUT).start()
        win = True
        for _ in self.loop(skip_first=skip_first_screenshot):
            # End
            if self.appear(CHEST_CHECK):
                logger.info('Combat win')
                break
            if self.appear(DEFEAT_CHECK):
                logger.warning('Combat lost')
                win = False
                break

            # In the fight, native auto does the job, the HUD stays while it goes on
            if self.is_combat_executing():
                if stuck_timer.reached() and not fight_timeout.reached():
                    self.device.stuck_record_clear()
                    stuck_timer.reset()
                stalled = self.combat_progress_update()
                if stalled > FIGHT_STALL:
                    logger.warning(f'No damage dealt for {int(stalled)}s, the fight does not progress, leave it')
                    self.combat_leave()
                    win = False
                    break
                if self.handle_combat_auto():
                    continue
                if self.handle_combat_approach():
                    continue
                continue
            self.combat_progress_update(hud=False)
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
            # Loading screens and skill cut-ins have no HUD, just wait
            if self.handle_auto_collect_popup():
                continue

        self.device.screenshot_interval_set()
        return win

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
        self.combat_done += 1
        if not self.combat_claim:
            logger.info('Leave the chest, as asked')
            return False
        if self.combat_cost <= 0:
            self.combat_claimed += 1
            return True

        resource = self.combat_resource_get_chest()
        if resource is None:
            resource = self.combat_resource
        cost = self.chest_get_cost(default=self.combat_cost)
        logger.attr('ChestCost', cost)
        if resource is not None and resource < cost:
            logger.warning(f'Not enough to claim the chest: {resource} < {cost}, leave it')
            self.combat_resource = resource
            return False
        self.combat_claimed += 1
        if resource is not None:
            self.combat_resource = resource - cost
        return True

    def _combat_can_again(self):
        """
        Returns:
            bool: If another run is wanted and affordable, decided on the result page
        """
        remaining = self.combat_remaining(self.combat_resource)
        logger.info(f'Combat done {self.combat_done}, stamina left {self.combat_resource}, '
                    f'remaining runs {remaining}')
        return remaining > 0

    def combat_finish(self, skip_first_screenshot=True):
        """
        Pages:
            in: chest popup, or any page after it
            out: ready page when leaving,
                or loading into the next fight after 再次挑战

        Returns:
            bool: True if left to the ready page, False if running again
        """
        logger.hr('Combat finish', level=2)
        claim = None
        again = None
        stuck_timer = Timer(10).start()
        for _ in self.loop(skip_first=skip_first_screenshot):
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
                    continue
                continue
            # BATTLE RESULTS
            if self.appear(RESULT_AGAIN):
                if again is None:
                    again = self._combat_can_again()
                if again:
                    if self.appear_then_click(RESULT_AGAIN, interval=3):
                        return False
                else:
                    if self.appear_then_click(RESULT_BACK, interval=3):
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
                        continue
                continue
            # Crisis: MVP -> score -> result with its own 返回
            if self.appear_then_click(CRISIS_RESULT_BACK, interval=3):
                continue
            if self.appear(CRISIS_STATISTICS, interval=3):
                self.device.click(CRISIS_RESULT_NEXT)
                continue
            # After a claim some stages show the HUD again with a countdown
            # (打开宝箱，领取任务奖励), it can last a minute
            if self.is_combat_executing():
                if stuck_timer.reached():
                    self.device.stuck_record_clear()
                    stuck_timer.reset()
                continue
            if self.handle_reward():
                continue
        return True

    def combat_leave(self, skip_first_screenshot=True):
        """
        Leave the fight: the door at the top left, then 确认 on 确定退出副本?

        Pages:
            in: dungeon HUD
            out: loading out of the dungeon, see combat_defeat_exit()
        """
        logger.hr('Combat leave', level=2)
        confirmed = False
        for _ in self.loop(skip_first=skip_first_screenshot):
            # End
            if confirmed and not self.is_combat_executing() and not self.appear(POPUP_CONFIRM):
                break

            if self.handle_popup_confirm():
                confirmed = True
                continue
            if not confirmed and self.appear_then_click(COMBAT_EXIT, interval=3):
                continue

    def combat_defeat_exit(self, skip_first_screenshot=True):
        """
        Pages:
            in: CHALLENGE FAILED page, or the loading after combat_leave()
            out: wherever the game goes after it, the world or the catalog
        """
        logger.hr('Combat defeat exit', level=2)
        for _ in self.loop(skip_first=skip_first_screenshot):
            # End
            if not self.appear(DEFEAT_CHECK):
                if self.is_combat_ready() or any(self.ui_page_appear(page) for page in Page.iter_pages()):
                    break

            if self.appear_then_click(DEFEAT_EXIT, interval=3):
                continue

    def combat_call_quests(self):
        """
        Runs earn activity and battle pass exp, let their tasks claim it.
        Both calls do nothing when the task is disabled.
        """
        self.config.task_call('DailyQuest', force_call=False)
        self.config.task_call('BattlePass', force_call=False)

    """
    Main loop
    """

    def combat(self, cost, limit=0, reserve=0, claim=True):
        """
        Run the stage whose ready page is on screen.

        Args:
            cost (int): Stamina (or tickets) one claim costs, 0 for a free stage
            limit (int): Runs wanted, 0 for as many as the stamina allows
            reserve (int): Stamina to keep
            claim (bool): False to leave every chest (no cost, no reward)

        Returns:
            int: Runs finished

        Pages:
            in: ready page (or setup page) of the stage
            out: ready page, or wherever the game goes after a defeat (see combat_defeated)
        """
        if not claim and not limit:
            limit = 1
        self.combat_cost = cost
        self.combat_limit = limit
        self.combat_reserve = reserve
        self.combat_claim = claim
        self.combat_done = 0
        self.combat_claimed = 0
        self.combat_resource = None
        self.combat_defeated = False

        while 1:
            logger.hr('Combat', level=2)
            logger.info(f'Combat, cost={cost}, limit={limit or "-"}, reserve={reserve}, claim={claim}, '
                        f'done={self.combat_done}')
            if not self.combat_prepare():
                break
            if not self.combat_execute():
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
                       or self.appear(CRISIS_STATISTICS) or self.appear(DEFEAT_CHECK))
        if not in_fight and not after_fight:
            return False

        logger.hr('Combat leftover', level=1)
        self.combat_cost = 0
        # One run, already counted: no 再次挑战
        self.combat_limit = 1
        self.combat_done = 1
        self.combat_reserve = 0
        self.combat_claim = True
        self.combat_claimed = 0
        self.combat_resource = None
        self.combat_defeated = False
        if self.appear(CHEST_CHECK):
            # The chest tells its own cost
            self.combat_cost = self.chest_get_cost(default=0)
        if in_fight or self.appear(DEFEAT_CHECK):
            if not self.combat_execute():
                self.combat_defeated = True
                self.combat_defeat_exit()
                return True
            self.combat_cost = self.chest_get_cost(default=0)
        self.combat_finish()
        return True
