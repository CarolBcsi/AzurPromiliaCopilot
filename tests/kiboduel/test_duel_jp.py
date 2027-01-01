import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from assets.base.page.asset import MENU_BACK
from assets.kiboduel.asset import (
    DUEL_CENTER_CHECK, DUEL_DEFEAT, DUEL_FIRST, DUEL_GOTO_MAP, DUEL_MAP_CHECK, DUEL_RETRY)
from dev_tools.background_check import check_template, iter_templates
from module.base.button import get_button
from tasks.base.page import page_duel_center, page_duel_map
from tasks.kiboduel.kiboduel import KiboDuel
from tests.jp_util import jp, jp_only

pytestmark = pytest.mark.usefixtures(jp.__name__)


class TestDuelJP:
    @image('kiboduel/jp_duel_center.webp')
    def test_center(self, main: KiboDuel):
        # キボファイトセンター with おすすめ (JP 12-18)
        assert jp_only(main, DUEL_CENTER_CHECK)
        assert main.appear(DUEL_GOTO_MAP)
        assert main.ui_page_appear(page_duel_center)

    @image('kiboduel/jp_duel_map.webp')
    def test_map(self, main: KiboDuel):
        # キボファイト with the panel of ララカ open: the return arrow is hidden while a duelist is selected
        assert jp_only(main, DUEL_MAP_CHECK)
        assert main.ui_page_appear(page_duel_map)
        assert not main.appear(MENU_BACK)

    @pytest.mark.parametrize('scene', ['purple', 'flowers', 'meadow', 'night'])
    def test_map_of_another_region(self, scene):
        # The title stands on the map itself: on the lighter one of シャルル村 it was not seen, the task hung
        (state,) = [s for s in iter_templates() if s.key == 'kiboduel/DUEL_MAP_CHECK.jp']
        assert check_template(state)[scene][0]

    @pytest.mark.parametrize('name', ['jp_duel_center', 'jp_region_level', 'jp_duel_first'])
    def test_same_title_on_other_pages(self, name):
        frame = image_load(f'collection/kiboduel/{name}.webp')
        assert bool(get_button(DUEL_MAP_CHECK).match(frame)) == (name == 'jp_region_level')

    @image('kiboduel/jp_duel_first.webp')
    def test_first(self, main: KiboDuel):
        # 先発キボを選択
        assert jp_only(main, DUEL_FIRST)

    @image('kiboduel/jp_duel_defeat.webp')
    def test_defeat(self, main: KiboDuel):
        # DUEL DEFEAT, 挑戦を終了 / 再挑戦
        assert main.appear(DUEL_DEFEAT)
        assert jp_only(main, DUEL_RETRY)

    @image('kiboduel/jp_duel_guide_first.webp')
    def test_guide_first(self, main: KiboDuel):
        # a duel lesson: 先発キボを選択を押してください over 先発キボを選択
        from assets.kiboduel.asset import DUEL_GUIDE_FIRST
        assert jp_only(main, DUEL_GUIDE_FIRST)
        assert main.appear(DUEL_FIRST)

    @image('kiboduel/jp_duel_victory.webp')
    def test_victory(self, main: KiboDuel):
        # DUEL VICTORY of a lesson, 挑戦を終了
        from assets.kiboduel.asset import DUEL_VICTORY, DUEL_VICTORY_EXIT
        assert main.appear(DUEL_VICTORY)
        assert jp_only(main, DUEL_VICTORY_EXIT)

    @image('kiboduel/jp_duel_guide_drag.webp')
    def test_guide_drag(self, main: KiboDuel):
        # キボをドラッグして配置エリアに配置してください, the arrow over カメレウス
        from assets.kiboduel.asset import DUEL_GUIDE_ARROW, DUEL_GUIDE_DRAG
        assert jp_only(main, DUEL_GUIDE_DRAG)
        arrows = main.match_multi(DUEL_GUIDE_ARROW, search=None)
        assert arrows and abs(arrows[0].area[0] - 454) < 10

    @image('kiboduel/jp_duel_guide_replace.webp')
    def test_guide_replace(self, main: KiboDuel):
        # the field full: キボ入れ替えを押してください over the round icon of マグマロス, pressed at its x
        from assets.kiboduel.asset import DUEL_GUIDE_REPLACE
        from module.base.button import get_button
        assert jp_only(main, DUEL_GUIDE_REPLACE)
        x1, _, x2, _ = get_button(DUEL_GUIDE_REPLACE).button
        assert abs((x1 + x2) // 2 - 490) < 20

    @image('kiboduel/jp_duel_guide_next.webp')
    def test_guide_next(self, main: KiboDuel):
        # a bubble of テララ (入れ替えを使って…), its chevron closer to the text than on CN
        from assets.kiboduel.asset import DUEL_GUIDE_NEXT
        assert main.appear(DUEL_GUIDE_NEXT)

    @image('kiboduel/jp_guide_card_last.webp')
    def test_guide_card(self, main: KiboDuel):
        # 天候 card of the 星脈共鳴 lesson on its last page: 閉じる
        from assets.base.popup.asset import GUIDE_CARD_CHECK, GUIDE_CARD_CLOSE
        assert jp_only(main, GUIDE_CARD_CHECK, GUIDE_CARD_CLOSE)
        # The hint 左右の矢印で... is grey and hardly there over a pale scene (live 01-01), 閉じる is
        main.device.image[665:700, 430:850] = 150
        assert not main.appear(GUIDE_CARD_CHECK)
        assert main.handle_guide_card()

    @image('kiboduel/jp_lesson_tab_two.webp')
    def test_lesson_todo(self, main: KiboDuel):
        # キボのロール and 登場スキル CLEAR (the badge 15 px right of where a CN name puts it):
        # 属性相性 and 星脈共鳴 left
        names = [card.name for card in main.lesson_todo()]
        assert names == ['LESSON_ELEMENT_CARD', 'LESSON_RESONANCE_CARD']

    @image('kiboduel/jp_duel_victory_challenge.webp')
    def test_victory_challenge(self, main: KiboDuel):
        # DUEL VICTORY of 芽吹の谷 I: 再挑戦 / 挑戦を終了 in a smaller font than a lesson's
        from assets.kiboduel.asset import DUEL_VICTORY, DUEL_VICTORY_EXIT
        assert main.appear(DUEL_VICTORY)
        assert jp_only(main, DUEL_VICTORY_EXIT)
