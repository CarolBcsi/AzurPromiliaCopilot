from alasio.testing.screenshot import image

from assets.codex.shop.asset import SHOP_BUY, SHOP_COST_SHELL, SHOP_SHELL
from tasks.base.page import page_codex_shop, page_main
from tasks.codex.keywords import CodexShopEgg
from tasks.codex.shop import KiboEggShop, goods_left

WOLF, BEAVER, CALF, FOX = (CodexShopEgg.find(e) for e in ('小雪狼蛋', '河狸仔蛋', '焰哞哞蛋', '小芽狐蛋'))


def center(button):
    x1, y1, x2, y2 = button.button
    return (x1 + x2) // 2, (y1 + y2) // 2


class TestRows:
    @image('codex/chief_rows.webp')
    def test_row(self, main: KiboEggShop):
        # next to the 村长 on his porch: the rows 特殊兑换 and 村长 (talk) right of the character
        assert main.ui_get_current_page() == page_main
        row = main.shop_row()
        x, y = center(row)
        assert 760 <= x <= 900 and 325 <= y <= 355

    @image('codex/shop_top.webp')
    def test_no_row_in_shop(self, main: KiboEggShop):
        assert main.shop_row() is None


class TestShop:
    @image('codex/shop_top.webp')
    def test_top(self, main: KiboEggShop):
        assert main.ui_get_current_page() == page_codex_shop
        assert main.appear(SHOP_SHELL)
        assert main.shop_shells() == 223
        offers = main.shop_offers()
        # 焰哞哞蛋 and 小芽狐蛋 are cut by the end of the view
        assert {g.cn: left for g, (left, _) in offers.items()} == {'小雪狼蛋': 2, '河狸仔蛋': 2}
        x, y = center(offers[BEAVER][1])
        assert 410 <= x <= 476 and 400 <= y <= 470

    @image('codex/shop_scrolled.webp')
    def test_scrolled(self, main: KiboEggShop):
        offers = main.shop_offers()
        assert {g.cn: left for g, (left, _) in offers.items()} == {'焰哞哞蛋': 2, '小芽狐蛋': 2}

    def test_left(self):
        assert goods_left('本周限购:2') == 2
        assert goods_left('本周限购：0') == 0
        assert goods_left('已售罄') == 0


class TestPanel:
    @image('codex/shop_panel.webp')
    def test_panel(self, main: KiboEggShop):
        # 河狸仔蛋 selected, x1 for 75 精致的贝壳
        assert main.appear(SHOP_COST_SHELL)
        assert main.appear(SHOP_BUY)
        assert main.shop_panel_check(BEAVER, 1) == 'buy'
        assert main.shop_panel_check(BEAVER, 2) == 'more'
        assert main.shop_panel_check(WOLF, 1) == 'select'

    @image('codex/shop_top.webp')
    def test_no_panel(self, main: KiboEggShop):
        assert not main.appear(SHOP_BUY)
        assert main.shop_panel_check(BEAVER, 1) == 'select'

    @image('freebies/codex.webp')
    def test_not_shop(self, main: KiboEggShop):
        assert not main.ui_page_appear(page_codex_shop)
        assert not main.appear(SHOP_SHELL)
