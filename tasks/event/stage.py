"""
Events of type 100 (祖灵战歌): twelve stages in a chain, fought like a commission and part of the stamina plan of
Dungeon (Dungeon.EventStage).

What the game does (seen live 2026-12-22):
- The first claims of a day give 60 points on top, whatever the stage: 今日剩余额外奖励次数 6/6 is shared by all stages.
- The first claim of a stage costs no stamina and uses one of the six too. A new stage is therefore fought while some
  of them are left, not all twelve on one day.
- After that a claim costs 30 原初之流 and a higher stage gives a few points more.
- A stage opens when the one before it is cleared.
"""
import re
from datetime import timedelta

from alasio.base.timer import Timer, getnow
from alasio.logger import logger

from assets.base.page.asset import MENU_CLOSE
from assets.event.stage.asset import EVENT_GOTO_STAGE, EVENT_STAGE_CHECK
from assets.freebies.asset import EVENT_CHECK
from module.base.button import ClickButton
from module.base.server_day import server_day, server_now
from module.base.words import has_word, variants
from module.ocr.ocr import Ocr
from module.ui.draggable_list import DragList
from tasks.base.page import page_event, page_event_road, page_event_stage, page_main
from tasks.combat.combat import Combat
from tasks.combat.stamina import StaminaCounter
from tasks.combat.team import CombatTeam
from tasks.event.keywords import EventStage, GameEvent
from tasks.event.record import event_record_set, event_records, event_window
from tasks.freebies.notice import red_dots
from tasks.grow.feed import stage_drops

EVENT_TYPE_STAGE = 100

# Tabs of the events page. The label of the selected one is a banner further right
OCR_EVENT_TABS = Ocr((60, 100, 300, 640), name='OCR_EVENT_TABS')
EVENT_TABS = DragList('EVENT_TABS', area=(20, 100, 300, 600), drag_vector=(0.55, 0.65), drag_area=(140, 200, 160, 540))
EVENT_TAB_SELECTED_X = 165

# Stage page: the names on the banners, a locked one has 未解锁 below its name
OCR_EVENT_STAGES = Ocr((55, 270, 800, 440), name='OCR_EVENT_STAGES')
EVENT_STAGE_LIST = DragList('EVENT_STAGE_LIST', area=(60, 130, 780, 600), direction='right', drag_vector=(0.4, 0.5),
                            drag_area=(80, 470, 760, 560))
OCR_EVENT_STAGE_TITLE = Ocr((930, 118, 1115, 158), name='OCR_EVENT_STAGE_TITLE')
# 首次领取不消耗原初之流, or 领取奖励需要消耗 30
OCR_EVENT_STAGE_COST = Ocr((985, 474, 1195, 500), name='OCR_EVENT_STAGE_COST')
# 今日剩余额外奖励次数：6/6
OCR_EVENT_BONUS = Ocr((640, 24, 830, 50), name='OCR_EVENT_BONUS')
# 剩余：13日18时
OCR_EVENT_LEFT = Ocr((398, 34, 525, 60), name='OCR_EVENT_LEFT')
OCR_EVENT_STAMINA = StaminaCounter((884, 22, 988, 53), name='OCR_EVENT_STAMINA')
# 挑战 of the selected stage
EVENT_STAGE_START = ClickButton((900, 640, 1150, 668), name='EVENT_STAGE_START')
# Red dot of 指引之路
EVENT_ROAD_DOT = (265, 615, 300, 645)
# 指引之路: 领取 of its rows, one tap claims every row that is ready
OCR_EVENT_ROAD = Ocr((1130, 100, 1240, 640), name='OCR_EVENT_ROAD')

# The sentence of 打开宝箱, lower than on the other commissions: 可能获得的奖励如下(首次领取不消耗原初之流)
OCR_EVENT_CHEST_COST = Ocr((315, 257, 720, 282), name='OCR_EVENT_CHEST_COST')
# Of 首次领取不消耗原初之流: OCR often loses its first character to the dotted line in front of it
FREE_CLAIM = '次领取'


def time_left(text):
    """
    Args:
        text (str): Countdown of an event, 剩余：13日18时, 残り：5時間20分

    Returns:
        timedelta | None:
    """
    found = [re.search(rf'(\d+)\s*{unit}', text) for unit in ('[日天]', '小?[时時]', '分')]
    if not any(found):
        return None
    days, hours, minutes = [int(m[1]) if m else 0 for m in found]
    return timedelta(days=days, hours=hours, minutes=minutes)


def event_end(left, now=None):
    """
    Events end a minute before a full hour, and their countdown drops what is less than its last unit.

    Args:
        left (timedelta): From time_left()
        now (datetime): Default now

    Returns:
        datetime: On the clock of the server
    """
    end = server_now(now or getnow()) + left + timedelta(hours=1)
    return end.replace(minute=0, second=0, microsecond=0) - timedelta(minutes=1)


class EventStageCombat(Combat):
    """
    The fight of an event stage: its page is the ready page, the chest shows its price at another place
    """
    # The stage page is on the way of other tasks too, it is a ready page only while a stage is fought
    event_stage_running = False

    def is_event_stage_page(self):
        return self.appear(EVENT_STAGE_CHECK) and self.appear(MENU_CLOSE)

    def is_combat_ready(self):
        if self.event_stage_running and self.is_event_stage_page():
            return True
        return super().is_combat_ready()

    def handle_combat_ready(self, interval=5):
        if self.event_stage_running and self.is_event_stage_page():
            return self.click_interval(EVENT_STAGE_START, interval=interval)
        return super().handle_combat_ready(interval=interval)

    def stamina_read_top(self):
        if self.is_event_stage_page():
            current, _, total = OCR_EVENT_STAMINA.ocr_single_line(self.device.image)
            return current if total else None
        return super().stamina_read_top()

    def event_chest_is_free(self):
        """
        Returns:
            bool: If the chest says 首次领取不消耗原初之流, read for a moment while the dialog comes in

        Pages:
            in: chest popup
        """
        for _ in self.loop(timeout=2, skip_first=True):
            text = OCR_EVENT_CHEST_COST.ocr_single_line(self.device.image)
            if has_word(text, FREE_CLAIM):
                return True
        return False

    def _combat_chest_decide(self):
        # A free claim is only made where the game says so: nothing else would stop it from spending stamina
        if self.event_stage_running and self.combat_claim and self.combat_cost <= 0 and not self.event_chest_is_free():
            logger.warning('The chest does not say that it is free, leave it')
            self.combat_done += 1
            return False
        return super()._combat_chest_decide()

    def handle_combat_result(self):
        # A second tap on the chest that came late opens the card of an item over 打开宝箱
        if self.event_stage_running and self.handle_item_detail():
            return True
        return super().handle_combat_result()


class EventStageRun(EventStageCombat, CombatTeam):
    """
    Which stage, how often. The tier memory, the potions and the counters are those of Dungeon.
    """
    # Claims of this run
    event_claimed = 0

    """
    What is known without the page
    """

    @staticmethod
    def event_stage_events():
        """
        Returns:
            list[GameEvent]: Events with stages, of the game data
        """
        return [event for event in GameEvent.all() if event.type == EVENT_TYPE_STAGE]

    def event_stage_open(self, every=False):
        """
        Args:
            every (bool): Also without bonus claims left

        Returns:
            GameEvent | None: An event with stages worth a visit: not known to be over, not seen without bonus claims
                (or without its tab) today
        """
        if self.config.Dungeon.EventStage == 'skip':
            return None
        records = event_records(self.config)
        for event in self.event_stage_events():
            _, end = event_window(self.config, event.id)
            if end is not None and getnow() > end:
                continue
            record = records.get(str(event.id), {})
            if record.get('day') == server_day() and (
                    not record.get('tab') or not record.get('bonus') and not every):
                continue
            return event
        return None

    def event_stage_record(self, event, bonus, tab=True):
        """
        Args:
            event (GameEvent):
            bonus (int): Bonus claims left today
            tab (bool): If the events page has the event
        """
        event_record_set(self.config, event.id, day=server_day(), bonus=bonus, tab=tab)

    """
    The way there
    """

    def event_tab_find(self, event):
        """
        Returns:
            tuple[ClickButton, bool] | None: The tab of an event on screen, and if it is the selected one
        """
        for result in OCR_EVENT_TABS.detect_and_ocr(self.device.image):
            if GameEvent.find_ocr(result.ocr_text) == event:
                x, y = result.center
                return ClickButton((x - 45, y - 12, x + 45, y + 12), name='EVENT_TAB'), x > EVENT_TAB_SELECTED_X
        return None

    def event_stage_enter(self, event):
        """
        Returns:
            bool: False if the events page has no tab of the event

        Pages:
            in: Any
            out: page_event_stage, or page_event without the tab
        """
        logger.hr('Event stage enter', level=2)
        self.device.screenshot()
        if self.is_event_stage_page():
            return True
        self.ui_ensure(page_event)
        # The tabs slide in after the page opens
        self.wait_until_stable(EVENT_TABS.button, timeout=Timer(3, count=6))
        if EVENT_TABS.insight(self, find=lambda: self.event_tab_find(event)) is None \
                and EVENT_TABS.insight(self, find=lambda: self.event_tab_find(event), forward=False) is None:
            logger.info(f'The events page has no {event.cn}')
            return False
        for _ in self.loop(timeout=60):
            if self.is_event_stage_page():
                return True
            if self.handle_reward():
                continue
            if self.appear(EVENT_CHECK):
                if self.appear(EVENT_GOTO_STAGE):
                    self.click_interval(EVENT_GOTO_STAGE, interval=3)
                    continue
                tab = self.event_tab_find(event)
                if tab is not None and not tab[1]:
                    self.click_interval(tab[0], interval=2)
                continue
        logger.warning(f'The stages of {event.cn} did not open')
        return False

    """
    The stage page
    """

    def event_read_left(self, event):
        """
        Keep the end of the event, from its countdown

        Pages:
            in: page_event_stage
        """
        left = time_left(OCR_EVENT_LEFT.ocr_single_line(self.device.image))
        if left is None:
            return
        end = event_end(left)
        logger.attr('EventEnd', end)
        event_record_set(self.config, event.id, end=int(end.timestamp()), seen=int(getnow().timestamp()))

    def event_read_bonus(self):
        """
        Returns:
            int | None: Bonus claims left today, None if it cannot be read

        Pages:
            in: page_event_stage
        """
        for _ in self.loop(timeout=4, skip_first=True):
            res = re.search(r'(\d)\s*/\s*(\d)\s*$', OCR_EVENT_BONUS.ocr_single_line(self.device.image))
            if res and int(res[1]) <= int(res[2]):
                logger.attr('EventBonus', f'{res[1]}/{res[2]}')
                return int(res[1])
        logger.warning('The bonus claims of today cannot be read')
        return None

    def event_stages_shown(self, event):
        """
        Returns:
            dict[int, tuple[ClickButton, bool]]: Index of the stages on screen -> (its banner, if it is open)

        Pages:
            in: page_event_stage
        """
        results = OCR_EVENT_STAGES.detect_and_ocr(self.device.image)
        stages = [s for s in EventStage.all() if s.event == event.id]
        # Of a banner cut off at the right edge the word is cut too, its name does not match then
        locks = [r.center for r in results if has_word(r.ocr_text, '未解锁')]
        shown = {}
        for result in results:
            stage = EventStage.find_ocr(result.ocr_text, candidates=stages)
            if stage is None:
                continue
            x, y = result.center
            locked = any(abs(lx - x) < 45 and 0 < ly - y < 90 for lx, ly in locks)
            shown[stage.index] = (ClickButton((x - 30, y - 15, x + 30, y + 15), name=f'EVENT_STAGE_{stage.index}'),
                                  not locked)
        return shown

    def event_stage_top(self, event):
        """
        Returns:
            int: Index of the highest open stage, 0 if none was found

        Pages:
            in: page_event_stage
        """
        def find():
            shown = self.event_stages_shown(event)
            opened = [index for index, (_, is_open) in shown.items() if is_open]
            best.extend(opened)
            # The first locked one ends the chain
            return True if len(opened) < len(shown) and opened else None

        best = []
        # The page opens somewhere in the list, back towards I only if everything here is locked
        if EVENT_STAGE_LIST.insight(self, find=find) is None and not best:
            EVENT_STAGE_LIST.insight(self, find=find, forward=False)
        top = max(best, default=0)
        logger.attr('EventStageTop', top)
        return top

    def event_stage_select(self, event, index):
        """
        Returns:
            EventStage | None: The stage, selected; None if that failed

        Pages:
            in: page_event_stage
            out: page_event_stage
        """
        stages = {s.index: s for s in EventStage.all() if s.event == event.id}
        stage = stages[index]
        logger.info(f'Event stage {index}: {stage.cn}, level {stage.level}')
        for _ in self.loop(timeout=40, skip_first=True):
            if not self.is_event_stage_page():
                continue
            title = EventStage.find_ocr(OCR_EVENT_STAGE_TITLE.ocr_single_line(self.device.image),
                                        candidates=list(stages.values()))
            if title == stage:
                return stage
            shown = self.event_stages_shown(event)
            if index in shown:
                self.click_interval(shown[index][0], interval=2)
                continue
            if shown:
                EVENT_STAGE_LIST.drag(self, forward=index > max(shown))
        logger.warning(f'Event stage {stage.cn} cannot be selected')
        return None

    def event_stage_cost(self, stage):
        """
        Returns:
            int | None: Stamina of a claim of the selected stage, 0 for its first one, None if it cannot be read

        Pages:
            in: page_event_stage
        """
        for _ in self.loop(timeout=4, skip_first=True):
            text = OCR_EVENT_STAGE_COST.ocr_single_line(self.device.image)
            digits = re.search(r'(\d+)\s*$', text)
            if digits:
                if int(digits[1]) == stage.stamina:
                    return stage.stamina
                continue
            if has_word(text, FREE_CLAIM):
                return 0
        logger.warning(f'The price of {stage.cn} cannot be read')
        return None

    """
    指引之路
    """

    def event_road_claim(self):
        """
        Claim the rewards for stars and clears when 指引之路 has its red dot.

        Returns:
            int: Taps on 领取, one claims every row that is ready

        Pages:
            in: page_event_stage
            out: page_event_stage
        """
        if not red_dots(self.device.image, EVENT_ROAD_DOT):
            return 0
        logger.hr('Event road claim', level=2)
        self.ui_goto(page_event_road)
        claimed = 0
        confirm = Timer(1.5, count=3)
        for _ in self.loop(timeout=40):
            if self.handle_reward():
                confirm.clear()
                continue
            if not self.ui_page_appear(page_event_road):
                confirm.clear()
                continue
            rows = [r for r in OCR_EVENT_ROAD.detect_and_ocr(self.device.image) if r.ocr_text in variants('领取')]
            if rows:
                confirm.clear()
                x, y = rows[0].center
                if self.click_interval(ClickButton((x - 30, y - 12, x + 30, y + 12), name='EVENT_ROAD_CLAIM'),
                                       interval=3):
                    claimed += 1
                continue
            if confirm.start().reached():
                break
        logger.attr('EventRoadClaimed', claimed)
        self.ui_goto(page_event_stage)
        return claimed

    """
    The plan
    """

    def event_stage_pick(self, event):
        """
        The highest open stage the team has not lost (tier memory): a new one is free, else the one with most points.

        Returns:
            tuple[EventStage, int] | None: Stage, selected, and the stamina of one claim

        Pages:
            in: page_event_stage
            out: page_event_stage
        """
        top = self.event_stage_top(event)
        cap = self.dungeon_tiers.cap(f'event:{event.id}')
        index = top if cap is None else min(top, cap)
        if index <= 0:
            logger.warning(f'No stage of {event.cn} left to try')
            return None
        stage = self.event_stage_select(event, index)
        if stage is None:
            return None
        cost = self.event_stage_cost(stage)
        if cost is None:
            return None
        return stage, cost

    def event_stage_fight(self, event, stage, cost, limit, reserve):
        """
        Pages:
            in: page_event_stage, the stage selected
            out: page_event_stage, or wherever the game goes after a defeat
        """
        self.combat_enemies = stage.enemy_elements
        self.event_stage_running = True
        try:
            self.combat(cost=cost, limit=limit, reserve=reserve)
        finally:
            self.event_stage_running = False
        key = f'event:{event.id}'
        self.dungeon_tiers.mark(key, stage.index - 1)
        self.dungeon_tiers.result(key, stage.index, self)
        self.event_claimed += self.combat_claimed
        if self.combat_claimed:
            self.dungeon_drops |= stage_drops(stage)
        # A free claim is no run of MaxRuns
        if cost and self.combat_claimed:
            self.config.DungeonRunsToday.add(self.combat_claimed)

    def event_stage_run(self, reserve, every=False):
        """
        The bonus claims of today: new stages first, they are free, then the highest one for stamina.

        Args:
            reserve (int): Stamina to keep
            every (bool): Go on without the bonus while the stamina lasts

        Returns:
            int: Stamina of the claim it waits for, 0 when the rest of the stamina is free for the commissions

        Pages:
            in: Any
            out: Any
        """
        event = self.event_stage_open(every)
        if event is None:
            return 0
        logger.hr(f'Event stage {event.cn}', level=1)
        if not self.event_stage_enter(event):
            self.event_stage_record(event, bonus=0, tab=False)
            return 0
        self.event_read_left(event)
        potion = member = False
        while self.dungeon_tiers.fights_left('event'):
            if not self.event_stage_enter(event):
                return 0
            bonus = self.event_read_bonus()
            if bonus is None:
                return 0
            self.event_stage_record(event, bonus=bonus)
            self.event_road_claim()
            if not bonus and not every:
                return 0
            picked = self.event_stage_pick(event)
            if picked is None:
                return 0
            stage, cost = picked
            left = self.dungeon_runs_left()
            if cost:
                if left is not None and left <= 0:
                    return 0
                stamina = self.stamina_get()
                if stamina is None:
                    return 0
                if stamina < cost + reserve:
                    # Potions as the settings allow, one look into the bag for a run of them
                    if potion or not self.potion_run(need=cost + reserve):
                        return cost
                    potion = True
                    continue
                potion = False
            if not member and self.config.Dungeon.ActiveSlot:
                # The fight starts with the member on the field in the world
                member = True
                self.ui_ensure(page_main)
                self.team_active_set(self.config.Dungeon.ActiveSlot)
                continue
            # A new stage once; a claimed one goes on with 再次挑战
            limit = 1 if not cost else 0 if every else bonus
            if cost and left is not None:
                limit = min(limit, left) if limit else left
            self.event_stage_fight(event, stage, cost, limit, reserve)
            if not self.combat_claimed and not self.combat_defeated:
                # Won and nothing claimed: the chest was misread, not again before the next visit
                return 0
        return 0
