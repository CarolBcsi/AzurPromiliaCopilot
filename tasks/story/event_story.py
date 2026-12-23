"""
The quests of tab 活动任务 (QuestType 4): an event may stay closed until its quest is done (game_events guideTaskId:
开幕，狩猎盛典！ 900001 opens 刃鸣！狩猎盛典！). They run in the SideQuest task, before the side quests.

Such a quest has one step, "go to a place", and is done by a story dungeon there. The dungeon has a quest of its own of
the same name (type 11, its parent is the event's quest), its steps are on the HUD while she is inside.
"""
import re
from dataclasses import replace

from alasio.logger import logger

from assets.combat.prepare.asset import SETUP_CHECK, SETUP_START
from module.base.words import has_any_word
from module.ocr.ocr import Ocr
from tasks.base.page import page_main
from tasks.combat.stamina import CombatStamina
from tasks.story.keywords import Quest
from tasks.story.side_story import SideQuest, side_quest_state

EVENT_QUEST_TYPE = 4
# What the page 单人挑战 says the reward costs: 领取奖励需要消耗 30, or 首次领取不消耗原初之流
OCR_SETUP_COST = Ocr((130, 526, 540, 556), name='OCR_SETUP_COST')
SETUP_FREE = '首次领取不消耗原初之流'
SETUP_PRICE = re.compile(r'(?:消耗|消費)(\d+)$')
# Stamina a dungeon of an event quest may cost. Prices are tens: a 30 read in part is a 3
SETUP_COSTS = (0, 10, 20)
# Taps on 开始委托 in a run of a quest: the second one if the first was lost, no new try of a lost dungeon
SETUP_STARTS = 2


def is_event_quest(quest, inside=False):
    """
    Args:
        quest (Quest):
        inside (bool): A part of one inside its story dungeon

    Returns:
        bool: If it is a quest of tab 活动任务
    """
    if inside:
        return quest.type == 11 and quest.tab == EVENT_QUEST_TYPE
    return quest.type == EVENT_QUEST_TYPE


def match_event_quest(name, inside=False):
    """
    Args:
        name (str): A quest name as read
        inside (bool): Read inside a story dungeon

    Returns:
        Quest | None:
    """
    return Quest.find_ocr(name, candidates=[
        q for q in Quest.instances.values() if q.cn and is_event_quest(q, inside)])


def event_quest_state(entry, inside=False):
    """
    Args:
        entry (TrackerEntry):
        inside (bool): Read inside a story dungeon

    Returns:
        QuestState | None: None if the entry is no quest of tab 活动任务
    """
    quest = match_event_quest(entry.name, inside)
    if quest is None:
        return None
    state = side_quest_state(entry, quest=quest)
    if state.target is None or state.target.quest == quest.id:
        return state
    # 前往冒险公会 is the line of the quest and of the first step inside
    target = next((t for t in quest.target_keywords if t.cn == state.target.cn), None)
    return replace(state, quest=quest, target=target, candidates=(target,) if target is not None else ())


def setup_cost(text):
    """
    Args:
        text (str): OCR_SETUP_COST

    Returns:
        int | None: Stamina, 0 if the first run is free, None if the line is not read
    """
    if has_any_word(text, SETUP_FREE):
        return 0
    matched = SETUP_PRICE.search(text.replace(' ', ''))
    return int(matched[1]) if matched else None


class EventQuest(CombatStamina, SideQuest):
    """
    Pages:
        in: Any
        out: page_main
    """
    quest_type = EVENT_QUEST_TYPE
    side_tab = 'event'
    # (cost, stamina) of the page 单人挑战 read last, two equal reads decide
    _setup_last = None
    _setup_starts = 0

    def side_match(self, name):
        return match_event_quest(name)

    def side_state(self, entry):
        return event_quest_state(entry, inside=self.is_story_dungeon())

    def side_is_active(self, quest):
        return super().side_is_active(quest) or quest.parent == self.side_active_quest.id

    def story_state(self):
        if not self.is_story_dungeon():
            self.ui_ensure(page_main)
        return self.story_tracker()

    def handle_story_setup(self):
        """
        Enter the quest's dungeon from the page 单人挑战 with the team that stands there, if its price is read, at most
        20 and there is as much natural stamina. Nothing is refilled. Any other page is left by the caller.

        Returns:
            bool: If handled
        """
        if not self.appear(SETUP_CHECK) or self._setup_starts >= SETUP_STARTS:
            return False
        read = setup_cost(OCR_SETUP_COST.ocr_single_line(self.device.image)), self.stamina_read_top()
        if read != self._setup_last:
            self._setup_last = read
            return True
        cost, stamina = read
        if cost not in SETUP_COSTS or stamina is None or stamina < cost:
            logger.warning(f'Event quest: the dungeon costs {cost}, stamina {stamina}, not entered')
            return False
        if self.appear_then_click(SETUP_START, interval=5):
            logger.info(f'Event quest: enter the dungeon, it costs {cost} of {stamina} stamina')
            self.story_capture('event_setup')
            self._setup_starts += 1
        return True

    def side_run_quest(self, quest, deadline, skip_store, run):
        self._setup_last, self._setup_starts = None, 0
        outcome = super().side_run_quest(quest, deadline, skip_store, run)
        if self.is_story_dungeon():
            # Its door is the way out, after the last step as well as after one that can not be done
            logger.info(f'Event quest: {outcome}, out of the story dungeon')
            self.story_leave()
        return outcome
