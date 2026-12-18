from alasio.testing.screenshot import image

from assets.training.asset import TRAINING_START, TRAINING_TAB_BATTLE, TRAINING_TAB_HERO
from tasks.base.page import page_training
from tasks.training.keywords import TrainingLesson
from tasks.training.training import Training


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
        assert not main.training_chest_ready()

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


class TestTrainingCleared:
    @image('training/battle_cleared_chest.webp')
    def test_cleared_and_chest(self, main: Training):
        # Live 12-17: three lessons cleared (CLEAR ribbons), the chest glowing at 3/3
        cards = main.training_cards(1)
        assert {lesson.id: card.cleared for lesson, card in cards.items()} == {
            201: True, 202: True, 203: True, 204: False, 205: False}
        assert main.training_chest_ready()


class TestFails:
    def test_week(self):
        from tasks.training.training import dump_fails, fail_waits, parse_fails
        fails = parse_fails('204:2026-12-17;bad;205:')
        assert fails == {204: '2026-12-17', 205: ''}
        assert fail_waits(fails[204], '2026-12-20') and not fail_waits(fails[204], '2026-12-24')
        assert not fail_waits(fails[205], '2026-12-20')
        assert dump_fails({205: '2026-12-18', 204: '2026-12-17'}) == '204:2026-12-17;205:2026-12-18'


class TestHeroTab:
    @image('training/hero_cleared.webp')
    def test_cleared_cards(self, main: Training):
        # Live 12-18 after the third sweep: CLEAR under 米蒂 / 芃芃 / 寒悠悠, not under the three left
        cards = {lesson.cn: card.cleared for lesson, card in main.training_hero_cards().items()}
        assert cards == {'米蒂': True, '忒拉拉': False, '西芙莉雅': False, '莉莉': False, '芃芃': True, '寒悠悠': True}

    @image('training/hero_first_clear.webp')
    def test_first_clear(self, main: Training):
        cards = {lesson.cn: card.cleared for lesson, card in main.training_hero_cards().items()}
        assert cards['涂山小玉'] and not cards['卡塔露']
        assert main.training_chest_ready()

    def test_alike_names(self):
        from tasks.training.training import match_hero_name
        candidates = [x for x in TrainingLesson.instances.values() if x.group == 2]
        assert match_hero_name('源干代', candidates).cn == '源千代'
        assert match_hero_name('3709首', candidates) is None


class TestHeroClearColours:
    @image('training/hero_cleared_beige.webp')
    def test_beige_and_red(self, main: Training):
        cards = {lesson.cn: card.cleared for lesson, card in main.training_hero_cards().items()}
        assert cards == {
            '源千代': True, '诺诺': True, '卡塔露': True, '涂山小玉': True, '姬瑟贝露': True, '法兰塔': True,
        }

    @image('training/hero_cleared_yellow.webp')
    def test_yellow(self, main: Training):
        cards = {lesson.cn: card.cleared for lesson, card in main.training_hero_cards().items()}
        # 米砂 on a yellow card; 红宝石 not cleared; 枫糖 cut by the edge (read again after a drag)
        assert cards['米砂'] and cards['阿比'] and cards['佩佩'] and not cards['红宝石']
