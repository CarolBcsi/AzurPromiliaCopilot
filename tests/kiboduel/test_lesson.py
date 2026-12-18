from alasio.testing.screenshot import image

from assets.kiboduel.asset import (
    DUEL_FIRST, DUEL_GUIDE_DRAG, DUEL_GUIDE_FIRST, DUEL_GUIDE_NEXT, DUEL_VICTORY, DUEL_VICTORY_EXIT, LESSON_CHEST)
from tasks.base.page import page_training
from tasks.kiboduel.kiboduel import KiboDuel


class TestLessonTab:
    @image('kiboduel/lesson_tab_todo.webp')
    def test_todo(self, main: KiboDuel):
        # 奇波对决训练 with the 4 lessons not cleared, no CLEAR badge
        assert main.ui_get_current_page() == page_training
        assert [card.name for card in main.lesson_todo()] == [
            'LESSON_ROLE_CARD', 'LESSON_ELEMENT_CARD', 'LESSON_ENTRY_CARD', 'LESSON_RESONANCE_CARD']
        assert not main.appear(LESSON_CHEST)

    @image('kiboduel/lesson_tab_chest.webp')
    def test_chest(self, main: KiboDuel):
        # 奇波定位 cleared (CLEAR; the cards shifted left), its chest lit 1/1
        assert [card.name for card in main.lesson_todo()] == [
            'LESSON_ELEMENT_CARD', 'LESSON_ENTRY_CARD', 'LESSON_RESONANCE_CARD']
        assert main.appear(LESSON_CHEST)


class TestLessonGuide:
    @image('kiboduel/lesson_first_guide.webp')
    def test_first(self, main: KiboDuel):
        # 点击选择首发奇波: the guide is followed, not the usual first pick
        assert main.appear(DUEL_FIRST)
        assert main.appear(DUEL_GUIDE_FIRST)
        assert not main.appear(DUEL_GUIDE_NEXT)
        # duel_guide() presses 选择首发奇波 through the touch stream, which the screenshot device has not

    @image('kiboduel/lesson_bubble.webp')
    def test_bubble(self, main: KiboDuel):
        assert main.appear(DUEL_GUIDE_NEXT)
        assert not main.appear(DUEL_GUIDE_DRAG)

    @image('kiboduel/lesson_drag.webp')
    def test_drag(self, main: KiboDuel):
        # 请拖拽奇波至部署区域: the arrow is over the first of the 6 cards in hand (浮云)
        assert main.appear(DUEL_GUIDE_DRAG)
        assert not main.appear(DUEL_GUIDE_NEXT)
        assert main.duel_reserve() == (2, 6)

    @image('kiboduel/lesson_victory.webp')
    def test_victory(self, main: KiboDuel):
        # A lesson won: 退出挑战 alone, further left than on a duelist's victory page
        assert main.appear(DUEL_VICTORY)
        assert main.appear(DUEL_VICTORY_EXIT)
        assert main.duel_result() == 'victory'


@image('kiboduel/lesson_tab_two.webp')
def test_lesson_opened_not_cleared(main: KiboDuel):
    # 属性克制 and 星脉共鸣 were opened (no red dot) but are not cleared: still to do; 2 chests to claim
    assert [card.name for card in main.lesson_todo()] == ['LESSON_ELEMENT_CARD', 'LESSON_RESONANCE_CARD']
    assert main.appear(LESSON_CHEST)
