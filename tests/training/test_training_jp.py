import pytest
from alasio.testing.screenshot import image

from assets.kiboduel.asset import LESSON_ELEMENT, LESSON_ENTRY, LESSON_RESONANCE, LESSON_ROLE, LESSON_TAB
from assets.training.asset import TRAINING_CHECK, TRAINING_GO, TRAINING_TAB_BATTLE, TRAINING_TAB_HERO
from tasks.training.keywords import TrainingLesson
from tasks.training.training import Training
from tests.jp_util import jp, jp_only

pytestmark = pytest.mark.usefixtures(jp.__name__)


class TestTrainingJP:
    @image('training/jp_tab_hero.webp')
    def test_hero_tab(self, main: Training):
        # 入門訓練, キャラクター訓練 selected (the yellow brush), 訓練へ (JP 12-18)
        assert main.appear(TRAINING_CHECK)
        assert jp_only(main, TRAINING_TAB_HERO, TRAINING_GO, LESSON_TAB)
        assert not main.appear(TRAINING_TAB_BATTLE)
        cards = main.training_hero_cards()
        assert TrainingLesson.find(next(t.id for t in TrainingLesson.instances.values() if t.cn == '源千代')) in cards

    @image('training/jp_tab_battle.webp')
    def test_battle_tab(self, main: Training):
        # 戦闘の基礎 selected: 登場スキル／持続スキル, 属性相性, 刻印EX, 回避カウンター, スターリンク攻撃
        assert jp_only(main, TRAINING_TAB_BATTLE)
        assert not main.appear(TRAINING_TAB_HERO)
        assert not main.appear(LESSON_ROLE)
        names = {lesson.cn for lesson in main.training_cards(1)}
        assert {'入场技/留场技', '元素克制', '印记超限', '闪避反制', '星结合击'} <= names

    @image('training/jp_tab_kibo.webp')
    def test_kibo_tab(self, main: Training):
        # キボファイト: キボのロール, 属性相性, 登場スキル, 星脈共鳴
        assert jp_only(main, LESSON_ROLE, LESSON_ELEMENT, LESSON_ENTRY, LESSON_RESONANCE)
        assert not main.appear(TRAINING_TAB_HERO) and not main.appear(TRAINING_TAB_BATTLE)

    @image('training/jp_lesson_page.webp')
    def test_lesson_page(self, main: Training):
        # 登場スキル／持続スキル with its trial team, 行動開始
        from assets.training.asset import TRAINING_START
        assert jp_only(main, TRAINING_START)
        assert main.is_combat_ready()
