from alasio.testing.screenshot import image

from assets.freebies.asset import SHOP_DIALOG_CLOSE
from tasks.shop.keywords import Shop_401, Shop_402, Shop_502, ShopGoods
from tasks.shop.mall import MALL_BALANCE, MALL_DIALOG, MALL_GRID, MALL_SUB_TAB, MALL_TAB, MallShop
from tasks.shop.planner import plan_purchase
from tasks.shop.ui import parse_limit, parse_price, shop_offers


def cards(main, shop):
    return [(c.goods.id, c.left, c.price, c.locked) for c in main.shop_cards(MALL_GRID, shop.goods)]


class TestParse:
    def test_price(self):
        assert parse_price('3000') == 3000
        assert parse_price('2.5万') == 25000
        assert parse_price('10万') == 100000
        assert parse_price(';120') == 120
        # the price and the struck-through one before the discount, a leading 0 of the coin icon
        assert parse_price('3000 30万') == 3000
        assert parse_price('03000 30万') == 3000
        assert parse_price('免费') == 0
        assert parse_price('') == -1

    def test_limit(self):
        assert parse_limit('本周限购:1/1') == ('weekly', 1)
        assert parse_limit('本期限购：24/24') == ('monthly', 24)
        assert parse_limit('永久限购:0') == ('permanent', 0)
        assert parse_limit('本日限购:10') == ('daily', 10)
        assert parse_limit('本周限购:') == ('weekly', -1)
        assert parse_limit('已售罄') == ('', 0)
        assert parse_limit('30天06小时') == ('', -1)


class TestTabs:
    @image('shop/mall_crisis.webp')
    def test_crisis(self, main: MallShop):
        assert MALL_TAB.get(main) == '资源交换'
        assert MALL_SUB_TAB.get(main) == '危机讨伐'

    @image('shop/mall_track_return.webp')
    def test_track(self, main: MallShop):
        assert MALL_TAB.get(main) == '星轨兑换'
        assert MALL_SUB_TAB.get(main) == '星辉重聚'

    @image('shop/mall_track_bar.webp')
    def test_bar_scrolled(self, main: MallShop):
        # the bar scrolled to its end: 资源交换 in view, not selected
        assert MALL_TAB.get(main) == '星轨兑换'
        assert '资源交换' in MALL_TAB.read(main)

    @image('shop/mall_featured_daily.webp')
    def test_other_tab(self, main: MallShop):
        # 甄选星品 > 日常珍供: none of the exchanges
        assert MALL_TAB.get(main) == 'unknown'
        assert MALL_SUB_TAB.get(main) == 'unknown'


class TestGrid:
    @image('shop/mall_crisis.webp')
    def test_crisis(self, main: MallShop):
        assert MALL_BALANCE[Shop_502].ocr_single_line(main.device.image) == 692
        # whole cards only, the fifth column is cut; 尤尼*1000 has no limit
        assert cards(main, Shop_502) == [
            (502015, 1, 12, False), (502009, 8, 120, False), (502011, 24, 25, False), (502013, 40, 2, False),
            (502001, 20, 16, False), (502010, 24, 50, False), (502012, 40, 10, False), (502014, -1, 16, False)]

    @image('shop/mall_crisis_scrolled.webp')
    def test_crisis_scrolled(self, main: MallShop):
        found = cards(main, Shop_502)
        # 冰鳞之蛋 at 星识 30, the eggs at 25 (this capture is from before 星识 25), 无瑕的星结卡 at 45;
        # a locked card shows its price grey, not read
        assert (502017, 12, -1, True) in found and (502008, 10, -1, True) in found
        assert len(found) == 8 and all(locked for *_, locked in found)

    @image('shop/mall_track_return.webp')
    def test_track_return(self, main: MallShop):
        assert MALL_BALANCE[Shop_401].ocr_single_line(main.device.image) == 50
        assert MALL_BALANCE[Shop_402].ocr_single_line(main.device.image) == 1650
        # the tickets for 10 回归的星轨 have no limit; the 灵子 for 240 are red, 50 do not buy one
        assert cards(main, Shop_401) == [
            (40101, -1, 10, False), (40103, -1, 10, False), (40105, 2, 240, False), (40107, 2, 240, False),
            (40102, -1, 10, False), (40104, 2, 240, False), (40106, 2, 240, False), (40108, 2, 240, False)]

    @image('shop/mall_crisis.webp')
    def test_plan(self, main: MallShop):
        cards = {c.goods: c for c in main.shop_cards(MALL_GRID, Shop_502.goods)}
        plan = plan_purchase(shop_offers(cards), balance=692)
        # the weekly 潜能训练补给 first (kibo), then the monthly 灵粹 cheapest first; never 尤尼 without a limit
        assert plan[0] == (ShopGoods.find(502015), 1)
        assert ShopGoods.find(502014) not in dict(plan)
        assert sum(g.price * n for g, n in plan) <= 692


class TestDialog:
    @image('freebies/shop_dialog_daily_box.webp')
    def test_dialog(self, main: MallShop):
        # the dialog of the daily box of 甄选星品: the same dialog as the exchanges, MIN - 1 + MAX
        assert main.appear(SHOP_DIALOG_CLOSE)
        assert MALL_DIALOG.quantity.ocr_single_line(main.device.image) == 1
