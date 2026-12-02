from alasio.testing.screenshot import image

from assets.story.asset import STORY_REMIND_OFF, STORY_REMIND_ON, STORY_SKIP_QUESTION
from tasks.base.ui import UI


def clicks(main):
    return [str(c) for c in main.device.clicks]


class TestStorySkip:
    @image('story/dialogue.webp')
    def test_dialogue(self, main: UI):
        # A dialogue with an NPC: hide-UI and log at the top left, AUTO and SKIP at the top right
        assert main.ui_additional()
        assert clicks(main) == ['STORY_SKIP']
        assert not main.story_skip_timer.reached(), 'a synopsis card may follow'

    @image('combat/cutscene.webp')
    def test_cutscene(self, main: UI):
        # Boss entrance of a commission, the same AUTO and SKIP as a dialogue
        assert main.handle_story_skip()
        assert clicks(main) == ['STORY_SKIP']

    @image('story/skip_question.webp')
    def test_question(self, main: UI):
        # 普罗米利亚之上，旅途还将继续，是否确认跳过本段剧情？ with 本次登录不再提示 not ticked
        assert main.appear(STORY_SKIP_QUESTION)
        assert main.appear(STORY_REMIND_OFF)
        assert not main.appear(STORY_REMIND_ON)
        assert main.ui_additional()
        assert clicks(main) == ['STORY_REMIND_OFF'], 'tick before confirming'
        # Only the circle takes the tap, a tap on the label does nothing (seen live)
        x1, y1, x2, y2 = main.device.clicks[-1].button
        assert 560 <= x1 and x2 <= 580 and 362 <= y1 and y2 <= 384
        assert not main.handle_story_skip(), 'wait for the tick'

    @image('story/skip_question_ticked.webp')
    def test_question_ticked(self, main: UI):
        assert main.appear(STORY_REMIND_ON)
        assert not main.appear(STORY_REMIND_OFF)
        assert main.handle_story_skip()
        assert clicks(main) == ['POPUP_CONFIRM']


class TestNoStory:
    @image('base/world_day.webp')
    def test_world(self, main: UI):
        assert not main.handle_story_skip()
        assert not main.device.clicks

    @image('base/popup_confirm.webp')
    def test_other_confirm_dialog(self, main: UI):
        # 提示 with another question: never confirmed by the story skip
        assert not main.appear(STORY_SKIP_QUESTION)
        assert not main.handle_story_skip()
        assert not main.device.clicks

    @image('redeem/dialog_empty.webp')
    def test_redeem_dialog(self, main: UI):
        assert not main.handle_story_skip()
        assert not main.device.clicks

    @image('base/world_day.webp')
    def test_world_after_skip(self, main: UI):
        # Right after SKIP the screen is read for the synopsis card, the world HUD has no 跳过剧情
        assert main.story_skip_timer.reached(), 'only looked for right after SKIP'
        main.story_skip_timer.reset()
        assert not main.handle_story_skip()
        assert not main.device.clicks
