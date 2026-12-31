import os

import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from module.config.config import Config
from tasks.base.page import page_bag, page_shop
from tasks.data_update.data_update import OCR_SHOP_CRYSTAL, DataUpdate, has_shop_crystal_icon
from tasks.item.tip import OCR_TIP_COUNT, OCR_TIP_NAME
from tasks.planner.stock import OCR_BAG_UNI, parse_uni
from tests.sim import SimDevice


class TestDataUpdate:
    @image('item/bag.webp')
    def test_bag(self, main: DataUpdate):
        assert main.ui_get_current_page() == page_bag
        assert OCR_BAG_UNI.ocr_single_line(main.device.image) == 437242
        # Left pill on page_bag is the 9-element particle total, not 秘虹晶
        assert not has_shop_crystal_icon(main.device.image)
        cards = main.bag_cards_get(wait_stable=False)
        assert cards[1000002] == 73 and cards[1000003] == 4 and cards[1000091] == 1

    @image('planner/bag_sub_1.webp')
    def test_bag_uni_abbreviated_1m(self, main: DataUpdate):
        assert OCR_BAG_UNI.ocr_single_line(main.device.image) == 1_000_000

    @image('freebies/shop_featured.webp')
    def test_shop_featured_crystal(self, main: DataUpdate):
        assert main.ui_get_current_page() == page_shop
        assert has_shop_crystal_icon(main.device.image)
        assert OCR_SHOP_CRYSTAL.ocr_single_line(main.device.image) == 3525

    @image('shop/mall_featured_daily.webp')
    def test_shop_daily_crystal(self, main: DataUpdate):
        assert has_shop_crystal_icon(main.device.image)
        assert OCR_SHOP_CRYSTAL.ocr_single_line(main.device.image) == 3485

    @image('shop/mall_track_return.webp')
    def test_shop_track_crystal(self, main: DataUpdate):
        assert has_shop_crystal_icon(main.device.image)
        assert OCR_SHOP_CRYSTAL.ocr_single_line(main.device.image) == 3485

    @image('shop/mall_crisis.webp')
    def test_shop_crisis_does_not_match_crystal_icon(self, main: DataUpdate):
        # 资源交换 shows 钥晶片 in the same top-right slot; must not be read as 秘虹晶
        assert not has_shop_crystal_icon(main.device.image)

    def test_parse_uni_abbreviations(self):
        assert parse_uni('437242') == 437242
        assert parse_uni('1m') == 1_000_000
        assert parse_uni('1.5m') == 1_500_000
        assert parse_uni('500k') == 500_000
        assert parse_uni('12.5万') == 125_000
        # Must not treat letters separated from digits (e.g. '2eme') as '2m'
        assert parse_uni('2eme') != 2_000_000

    @image('crisis/catalog.webp')
    def test_crisis_keys(self, main: DataUpdate):
        # 晶钥石 8/10, 异辉晶钥石 2/5
        assert main.ticket_read(411) == 8
        assert main.ticket_read(412) == 2

    @image('base/menu.webp')
    def test_menu_is_not_bag(self, main: DataUpdate):
        assert not main.ui_page_appear(page_bag)


class Bag(SimDevice):
    """背包, and the tip its coin opens, if `opens`"""

    def __init__(self, clock, page, opens=True):
        root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        self.page, self.tip = (image_load(os.path.join(root, 'collection', name)) if name else None
                               for name in (page, 'kibo_grow/tip_uni.webp'))
        self.opens, self.shown = opens, False
        super().__init__(clock)

    def render(self):
        if self.page is None:
            return super().render()
        return self.tip if self.shown else self.page

    def on_click(self, button):
        self.shown = self.opens and button.name == 'BAG_UNI'


class TestBagUni:
    @pytest.mark.parametrize('page, opens, uni, least, taps', [
        # Written in full: nothing is opened
        ('item/bag.webp', True, 437242, False, []),
        ('planner/bag_sub_1.webp', True, 1209362, False, ['BAG_UNI', 'TIP_CLOSE']),
        ('planner/bag_sub_1.webp', False, 1000000, True, ['BAG_UNI'] * 3),
    ])
    def test_the_whole_number(self, clock, page, opens, uni, least, taps):
        main = DataUpdate(Config('template'), device=Bag(clock, page, opens=opens))
        assert main.bag_uni_get() == uni
        assert (main.config.Uni.Value, main.config.Uni.AtLeast) == (uni, least)
        assert [button.name for button in main.device.clicks] == taps and not main.device.shown

    @pytest.mark.parametrize('tip', [0, 120936, 12093620])
    def test_a_tip_that_does_not_fit(self, clock, monkeypatch, tip):
        monkeypatch.setattr(OCR_TIP_COUNT, 'ocr_single_line', lambda image: tip)
        main = DataUpdate(Config('template'), device=Bag(clock, 'planner/bag_sub_1.webp'))
        assert main.bag_uni_read() == (1000000, True)
        assert not main.device.shown

    def test_a_late_tip_is_closed(self, clock, monkeypatch):
        """The tip opens when the wait for it is over: the scan of the bag comes after it is closed"""
        main = DataUpdate(Config('template'), device=Bag(clock, 'planner/bag_sub_1.webp'))

        def late(button, name):
            main.device.shown = True
            main.device.screenshot()
            return 0
        monkeypatch.setattr(main, 'tip_count', late)
        assert main.bag_uni_read() == (1000000, True)
        assert not main.device.shown and [button.name for button in main.device.clicks] == ['TIP_CLOSE']

    def test_jp_name_read_as_kanji(self, clock, monkeypatch):
        """OCR gives the kanji 二 for the kana ニ of the title, on every look (JP 12-31)"""
        monkeypatch.setattr(OCR_TIP_NAME, 'ocr_single_line', lambda image: 'ユ二')
        main = DataUpdate(Config('template'), device=Bag(clock, 'planner/bag_sub_1.webp'))
        assert main.bag_uni_read() == (1209362, False)

    def test_not_readable(self, clock):
        main = DataUpdate(Config('template'), device=Bag(clock, None))
        main.config.Uni.set(500)
        assert main.bag_uni_get() == 0
        assert main.config.Uni.Value == 500
