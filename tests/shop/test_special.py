from alasio.testing.screenshot import image

from assets.codex.shop.asset import SHOP_BUY, SHOP_COST_SHELL, SHOP_SHELL
from tasks.base.page import page_codex_shop, page_main
from tasks.map.keywords import WorldInteraction_1011
from tasks.shop.keywords import Shop_130100, ShopGoods
from tasks.shop.special import SPECIAL_GRID, SPECIAL_PANEL, SpecialExchange

GOODS = Shop_130100.goods
BEAVER = ShopGoods.find(1301006)
WOLF = ShopGoods.find(1301005)


def center(button):
    x1, y1, x2, y2 = button.button
    return (x1 + x2) // 2, (y1 + y2) // 2


def cards(main):
    return [(c.goods.id, c.left, c.price) for c in main.shop_cards(SPECIAL_GRID, GOODS)]


class TestRows:
    @image('codex/chief_rows.webp')
    def test_row(self, main: SpecialExchange):
        # next to the 村长 on his porch: the rows 特殊兑换 and 村长 (talk) right of the character
        assert main.ui_get_current_page() == page_main
        x, y = center(main.interact_row(WorldInteraction_1011))
        assert 760 <= x <= 900 and 325 <= y <= 355

    @image('codex/shop_top.webp')
    def test_no_row_in_shop(self, main: SpecialExchange):
        assert main.interact_row(WorldInteraction_1011) is None


class TestGrid:
    @image('codex/shop_top.webp')
    def test_top(self, main: SpecialExchange):
        assert main.ui_get_current_page() == page_codex_shop
        assert main.special_shells() == 223
        # the lore books and 斗技大会规则 (permanent 1), the first eggs (weekly 2); the third row is cut.
        # 萨满的手札·关于元素如何使世界运转 is cut to 萨满的手札·关 / 于... on two lines, too short to tell
        assert cards(main) == [(1301001, 1, 15), (1301003, 1, 15),
                               (1301004, 1, 15), (1301005, 2, 75), (1301006, 2, 75)]

    @image('codex/shop_scrolled.webp')
    def test_scrolled(self, main: SpecialExchange):
        # 焰哞哞蛋 reads 焰哞哗蛋, the 回响 are weekly 8 for 10
        found = cards(main)
        assert (1301007, 2, 75) in found and (1301008, 2, 75) in found
        assert (1301011, 8, 10) in found and (1301012, 8, 10) in found and (1301010, 8, 10) in found


class TestPanel:
    @image('codex/shop_panel.webp')
    def test_panel(self, main: SpecialExchange):
        # 河狸仔蛋 selected, x1 for 75 精致的贝壳
        assert main.appear(SHOP_BUY) and main.appear(SHOP_COST_SHELL)
        assert main.shop_dialog_goods(SPECIAL_PANEL, GOODS) == BEAVER
        assert SPECIAL_PANEL.quantity.ocr_single_line(main.device.image) == 1
        assert SPECIAL_PANEL.price.ocr_single_line(main.device.image) == 75

    @image('codex/shop_top.webp')
    def test_no_panel(self, main: SpecialExchange):
        assert not main.appear(SHOP_BUY)

    @image('freebies/codex.webp')
    def test_not_shop(self, main: SpecialExchange):
        assert not main.ui_page_appear(page_codex_shop)
        assert not main.appear(SHOP_SHELL)
