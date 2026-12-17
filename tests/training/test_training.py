from alasio.testing.screenshot import image

from assets.training.asset import TRAINING_START, TRAINING_TAB_BATTLE, TRAINING_TAB_HERO
from tasks.base.page import page_training
from tasks.training.keywords import TrainingLesson
from tasks.training.training import OCR_CHEST_COUNTER, Training


class TestTrainingPage:
    @image('training/battle_tab.webp')
    def test_battle_tab(self, main: Training):
        assert main.ui_page_appear(page_training)
        assert main.appear(TRAINING_TAB_BATTLE) and not main.appear(TRAINING_TAB_HERO)
        cards = main.training_cards(1)
        assert sorted(lesson.id for lesson in cards) == [201, 202, 203, 204, 205]
        # The card of 入场技/留场技 is the first, its art above its name
        x1, y1, x2, y2 = cards[TrainingLesson.find(201)].area
        assert x1 < 340 and y1 < 360
        assert OCR_CHEST_COUNTER.ocr_single_line(main.device.image) == (0, 1, 1)

    @image('training/hero_tab.webp')
    def test_hero_tab(self, main: Training):
        assert main.ui_page_appear(page_training)
        assert main.appear(TRAINING_TAB_HERO) and not main.appear(TRAINING_TAB_BATTLE)

    @image('training/lesson_start.webp')
    def test_lesson_start(self, main: Training):
        assert main.appear(TRAINING_START)
        assert main.is_combat_ready()


class TestLessons:
    def test_data(self):
        battle = sorted((x for x in TrainingLesson.instances.values() if x.group == 1), key=lambda x: x.sort)
        assert [x.cn for x in battle] == ['入场技/留场技', '元素克制', '印记超限', '闪避反制', '星结合击']
        assert TrainingLesson.find(201).team == (1107001, 1199003)
