"""
The quest an event wants done before its page opens (GameEvent.quest), as far as it is one talk in the homestead: with
栗栗花 for 栗栗花的大计划 (401002). Her menu has a row with the text of the step, above the rows of her shop.
"""
from alasio.base.timer import Timer
from alasio.ext.cache import cached_property
from alasio.logger import logger

from assets.event.delivery.asset import DELIVERY_CHECK
from assets.freebies.asset import EVENT_CHECK
from module.base.button import ClickButton
from module.ocr.keyword import normalize
from tasks.home.scene import OCR_TALK_MENU, SCENE_PLANE
from tasks.home.seed_shop import HomeSeedShop
from tasks.story.event_story import EventQuest
from tasks.story.objective import objective_goal, step_objectives
from tasks.story.story import StoryScene, row_matches, target_buttons

TALK_TRIES = 3
# Taps on the row in one try. She walks off now and then, the next try walks to her again
TALK_TAPS = 3


def talk_words(quest, target):
    """
    Args:
        quest (Quest):
        target (QuestTarget): Its step

    Returns:
        list[str]: Texts the row of the step may have in the talk menu. The row of an event quest has its name, which
            the words of the game do not have in Japanese
    """
    words = target_buttons(target)
    if quest.jp and normalize(target.button) == normalize(quest.cn):
        words.append(quest.jp)
    return words


def talk_goal(quest):
    """
    Args:
        quest (Quest):

    Returns:
        tuple[QuestTarget, tuple[float, float]] | None: Its only step and where the character of it stands, None if the
            quest is anything but one talk in the homestead
    """
    targets = quest.target_keywords
    if len(targets) != 1:
        return None
    for objective in step_objectives(quest, targets[0].step_keyword, targets[0]):
        goal = objective_goal(objective)
        if goal is not None:
            return (targets[0], goal.position) if goal.plane == SCENE_PLANE else None
    return None


class EventTalk(HomeSeedShop):
    def talk_row(self, words):
        """
        Args:
            words (list[str]): From talk_words()

        Returns:
            ClickButton | None: The row of the quest in the talk menu
        """
        for result in OCR_TALK_MENU.detect_and_ocr(self.device.image):
            if any(row_matches(result.ocr_text, word) for word in words):
                return ClickButton(result.box, name='TALK_EVENT')
        return None

    @cached_property
    def talk_scenes(self):
        # Has the player's setting for the scenes of event quests, SideQuest.Scenes, and plays them
        return EventQuest(self.config, device=self.device)

    def handle_talk_scene(self):
        """
        The scene on screen: skipped, or played to its end with the setting on auto, however long that takes.

        Returns:
            bool: If clicked or played

        Raises:
            StoryScene: 'choice' for an answer that is the player's
        """
        if self.talk_scenes.story_scenes != 'auto':
            # SKIP goes past the answers too
            return self.handle_story_skip()
        if not self.talk_scenes.handle_story_skip():
            return False
        self.loop_timeouts_reset()
        return True

    def talk_play(self, words):
        """
        Take the row and skip or play the talk. The game opens the events page after it (live 12-26).

        Args:
            words (list[str]): From talk_words()

        Returns:
            bool: If the talk took place

        Pages:
            in: the homestead scene, beside the character
            out: page_event, or the homestead scene
        """
        talked = False
        taps = 0
        quiet = Timer(4, count=4)
        for _ in self.loop(skip_first=False, timeout=60):
            if self.appear(EVENT_CHECK) or self.appear(DELIVERY_CHECK):
                return True
            if self.is_in_scene():
                row = self.talk_row(words)
                if row is not None:
                    quiet.clear()
                    if self.interval_is_reached(row, interval=3):
                        if taps >= TALK_TAPS:
                            break
                        taps += self.click_interval(row, interval=3)
                elif quiet.start().reached():
                    return talked
                continue
            quiet.clear()
            try:
                if self.handle_talk_scene():
                    talked = True
                    continue
            except StoryScene:
                break
            self.ui_additional()
        logger.warning('The talk of the event did not end')
        return False

    def event_talk(self, quest):
        """
        Returns:
            bool: If the talk took place

        Pages:
            in: Any
            out: page_main in the open world
        """
        logger.hr(f'Event quest: {quest.cn}', level=2)
        found = talk_goal(quest)
        if found is None:
            logger.info(f'{quest.cn} is no talk in the homestead')
            return False
        target, position = found
        self.scene_enter()
        # It returns after 90 s in any case, and the map of the homestead leads astray in the open world
        if not any(self.is_in_scene() for _ in self.loop(skip_first=False, timeout=5)):
            logger.warning('The homestead did not open')
            self.scene_leave()
            return False
        talked = False
        for attempt in range(TALK_TRIES):
            if self.world_goto(SCENE_PLANE, position, threshold=1.5) and self.seed_shop_face() \
                    and self.talk_play(talk_words(quest, target)):
                talked = True
                break
            logger.info(f'No talk about {quest.cn}, try {attempt + 1}')
            self.ui_goto_main()
        self.ui_goto_main()
        self.scene_leave()
        logger.attr('EventTalk', talked)
        return talked
