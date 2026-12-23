"""
The quests of tab 活动任务 (QuestType 4): an event may stay closed until its quest is done (game_events guideTaskId:
开幕，狩猎盛典！ 900001 opens 刃鸣！狩猎盛典！). They run in the SideQuest task, before the side quests.

Such a quest has one step, "go to a place", and is done by a story dungeon there. The dungeon has a quest of its own of
the same name (type 11, its parent is the event's quest), its steps are on the HUD while she is inside.
"""
from dataclasses import replace

from alasio.logger import logger

from tasks.base.page import page_main
from tasks.story.keywords import Quest
from tasks.story.side_story import SideQuest, side_quest_state

EVENT_QUEST_TYPE = 4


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


class EventQuest(SideQuest):
    """
    Pages:
        in: Any
        out: page_main
    """
    quest_type = EVENT_QUEST_TYPE
    side_tab = 'event'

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

    def side_run_quest(self, quest, deadline, skip_store, run):
        outcome = super().side_run_quest(quest, deadline, skip_store, run)
        if self.is_story_dungeon():
            # Its door is the way out, after the last step as well as after one that can not be done
            logger.info(f'Event quest: {outcome}, out of the story dungeon')
            self.story_leave()
        return outcome
