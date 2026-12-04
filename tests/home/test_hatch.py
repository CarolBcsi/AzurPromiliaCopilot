from alasio.testing.screenshot import image

from assets.base.popup.asset import POPUP_CANCEL
from assets.home.hatch.asset import HATCH_CARD_SHORT, HATCH_COLLECT, HATCH_EGG, HATCH_START, SHOWCASE_CLOSE
from module.base.button import get_button
from tasks.base.page import page_home_building, page_home_cook, page_home_hatch
from tasks.home.hatch import OCR_HATCH_NAME
from tasks.home.home import HomeHatchTask


def center(button):
    x1, y1, x2, y2 = button.area
    return (x1 + x2) // 2, (y1 + y2) // 2


class TestBuildingList:
    @image('home/building.webp')
    def test_top(self, main: HomeHatchTask):
        # the top of the list has no hatchery
        assert main.ui_get_current_page() == page_home_building
        assert main.hatch_tiles() == []

    @image('home/hatch_building_end.webp')
    def test_end(self, main: HomeHatchTask):
        # NO.11, its name under the bubble of the hatched egg
        assert main.ui_get_current_page() == page_home_building
        tiles = main.hatch_tiles()
        assert len(tiles) == 1
        tile, state = tiles[0]
        x, y = center(tile)
        assert abs(x - 541) < 8 and abs(y - 237) < 8
        assert '待收取' in state


    @image('home/hatch_building_idle.webp')
    def test_idle(self, main: HomeHatchTask):
        # every kibo taken: no bubble, NO.11 孵化桩 shows; the name and the egg find the same tile
        tiles = main.hatch_tiles()
        assert len(tiles) == 1
        tile, state = tiles[0]
        x, y = center(tile)
        assert abs(x - 541) < 8 and abs(y - 487) < 8
        assert '空闲' in state


    @image('home/hatch_building_idle.webp')
    def test_idle_by_name(self, main: HomeHatchTask):
        # a hatchery whose egg has no template, e.g. a 高级孵化桩, is found by its name
        main.match_multi = lambda *args, **kwargs: []
        tiles = main.hatch_tiles()
        assert len(tiles) == 1
        tile, state = tiles[0]
        x, y = center(tile)
        assert abs(x - 541) < 12 and abs(y - 487) < 12
        assert '空闲' in state


class TestPanel:
    @image('home/hatch_panel_ready.webp')
    def test_ready(self, main: HomeHatchTask):
        assert main.ui_get_current_page() == page_home_hatch
        assert OCR_HATCH_NAME.ocr_single_line(main.device.image) == '孵化桩'
        assert main.hatch_ready_rows() == 4
        assert main.hatch_idle_rows() == 0
        # the first egg is selected, hatched
        assert main.appear(HATCH_COLLECT)
        assert not main.appear(HATCH_START)
        # 4 eggs in no slot, the 4 in the slots carry a 星结卡
        assert len(main.match_multi(HATCH_EGG, search=None)) == 4

    @image('home/hatch_panel_free_egg.webp')
    def test_free_egg(self, main: HomeHatchTask):
        # one kibo taken, an egg in no slot selected
        assert main.ui_get_current_page() == page_home_hatch
        assert main.hatch_ready_rows() == 3
        assert main.hatch_idle_rows() == 1
        assert main.appear(HATCH_START)
        assert not main.appear(HATCH_COLLECT)
        # 当前选择的星结卡不足
        assert main.appear(HATCH_CARD_SHORT)
        assert main.hatch_record() == (4, 3)

    @image('home/cook_finished.webp')
    def test_cook_is_no_hatchery(self, main: HomeHatchTask):
        assert main.ui_get_current_page() == page_home_cook
        assert not main.ui_page_appear(page_home_hatch)

    @image('home/hatch_showcase_new.webp')
    def test_showcase_new_species(self, main: HomeHatchTask):
        # The showcase of a kibo new to the codex (NEW, a lighter bottom): matched by brightness, the colour differs
        # (production 12-03 20:49 waited on it until GameStuckError)
        assert main.appear(SHOWCASE_CLOSE)
        x1, y1, x2, y2 = get_button(SHOWCASE_CLOSE).button
        assert y1 > 660 and x1 > 500
        assert not main.appear(HATCH_CARD_SHORT)


class TestPopup:
    @image('home/hatch_popup_cards_out.webp')
    def test_cards_out(self, main: HomeHatchTask):
        # 原本选定的星结卡已在游戏中被用尽，是否调整本次孵化使用的星结卡？ 取消 / 去调整: choose another card
        main.hatch_cards_out = False
        assert main.handle_hatch_popup()
        assert not main.hatch_cards_out
        assert str(main.device.clicks[-1]) == 'POPUP_ADJUST'
        # no card can be spared any more: cancel
        main.hatch_cards_out = True
        assert main.handle_hatch_popup()
        assert str(main.device.clicks[-1]) == str(get_button(POPUP_CANCEL))

    @image('home/hatch_showcase.webp')
    def test_showcase(self, main: HomeHatchTask):
        assert main.appear(SHOWCASE_CLOSE)
        # the close click lands on the blank bottom, below and away from 一键放生 (336..420, 625..648)
        x1, y1, x2, y2 = get_button(SHOWCASE_CLOSE).button
        assert y1 > 660 and x1 > 500
        assert not main.ui_page_appear(page_home_hatch)
