from alasio.testing.screenshot import image

from assets.codex.shop.asset import SHOP_BUY
from assets.shop.world.asset import WORLD_SHOP_UNI
from tasks.base.page import page_codex_shop, page_main, page_world_shop
from tasks.shop.keywords import Shop_1000, Shop_1110, Shop_1211, Shop_1212, Shop_130200, ShopGoods
from tasks.shop.special import SPECIAL_GRID, SPECIAL_PANEL
from tasks.shop.world import WORLD_NPCS, WorldShop

NPC = {n.name: n for n in WORLD_NPCS}


def cards(main, shop):
    return [(c.goods.id, c.left, c.price) for c in main.shop_cards(SPECIAL_GRID, shop.goods)]


def lefts(main, shop):
    # as the scan reads: the price of the data for goods of a name of their own
    return [(c.goods.id, c.left) for c in main.shop_cards(SPECIAL_GRID, shop.goods, read_unique_price=False)]


class TestRows:
    @image('shop/world_books_rows.webp')
    def test_row_not_plate(self, main: WorldShop):
        # the name plate over 柳德米拉 says 伊冬书铺 too, above the row: the row is the one to tap
        assert main.ui_get_current_page() == page_main
        row = main.world_shop_row(NPC['FrisBooks'])
        x1, y1, x2, y2 = row.button
        assert x1 >= 780 and 325 <= (y1 + y2) // 2 <= 355


class TestPage:
    @image('shop/world_town_top.webp')
    def test_town(self, main: WorldShop):
        assert main.ui_get_current_page() == page_world_shop
        assert main.world_shop_balance() == 1_000_000
        # the books, 萦光的灵粹 and the 星赐 box (permanent), the cards (permanent 10), 星结之辉 (daily 20)
        assert cards(main, Shop_1110) == [
            (1110001, 1, 5000), (1110002, 1, 5000), (1110003, 2, 15000),
            (1110004, 2, 25000), (1110005, 10, 400), (1110006, 20, 30)]

    @image('shop/world_town_bottom.webp')
    def test_town_bottom(self, main: WorldShop):
        assert lefts(main, Shop_1110) == [(1110007, 35), (1110008, 15), (1110009, 15), (1110010, 35),
                                          (1110011, 35), (1110012, 55)]

    @image('shop/world_fruit.webp')
    def test_fruit(self, main: WorldShop):
        assert main.ui_get_current_page() == page_world_shop
        assert cards(main, Shop_1000) == [(1000001 + i, 5, 200) for i in range(5)]

    @image('shop/world_books.webp')
    def test_books(self, main: WorldShop):
        # 伊冬书铺: three lore books, the first two names cut with ...
        assert main.ui_get_current_page() == page_world_shop
        assert main.world_shop_balance() == 1_000_000
        assert (1302003, 1) in lefts(main, Shop_130200)

    @image('shop/world_traveller_forge_sold.webp')
    def test_traveller_sold(self, main: WorldShop):
        # 百炼: the accessories, 微甜星语果; 青涩的源脉果 bought today: 售罄 and the time to the refresh
        assert main.ui_get_current_page() == page_world_shop
        assert lefts(main, Shop_1212) == [(1212001, 1), (1212002, 1), (1212003, 1), (1212004, 1), (1212007, 5),
                                          (1212005, 0)]
        # the other tab's goods are not on this one
        assert not main.shop_cards(SPECIAL_GRID, Shop_1211.goods)

    @image('shop/world_traveller_sundry_sold.webp')
    def test_sundry_sold(self, main: WorldShop):
        assert lefts(main, Shop_1211) == [(1211001, 6), (1211002, 1), (1211003, 1), (1211004, 0)]

    @image('shop/world_town_panel.webp')
    def test_panel(self, main: WorldShop):
        # 珍贵的星结卡 selected: x1 for 400 尤尼
        assert main.appear(SHOP_BUY) and main.appear(WORLD_SHOP_UNI)
        assert main.shop_dialog_goods(SPECIAL_PANEL, Shop_1110.goods) == ShopGoods.find(1110005)
        assert SPECIAL_PANEL.quantity.ocr_single_line(main.device.image) == 1
        assert main.shop_dialog_price(SPECIAL_PANEL) == 400

    @image('codex/shop_top.webp')
    def test_not_special(self, main: WorldShop):
        # 特殊兑换 is not a world shop, its balance is not 尤尼
        assert main.ui_get_current_page() == page_codex_shop
        assert main.world_shop_balance() == -1
