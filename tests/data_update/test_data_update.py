from contextlib import nullcontext
from types import SimpleNamespace

from alasio.testing.screenshot import image

from tasks.base.page import page_bag
from tasks.data_update import data_update as module
from tasks.data_update.data_update import OCR_BAG_CRYSTAL, OCR_BAG_UNI, DataUpdate
from tasks.planner.stock import parse_uni


class TestDataUpdate:
    @image('item/bag.webp')
    def test_bag(self, main: DataUpdate):
        assert main.ui_get_current_page() == page_bag
        assert OCR_BAG_CRYSTAL.ocr_single_line(main.device.image) == 6728
        assert OCR_BAG_UNI.ocr_single_line(main.device.image) == 437242
        cards = main.bag_cards_get(wait_stable=False)
        assert cards[1000002] == 73 and cards[1000003] == 4 and cards[1000091] == 1

    @image('planner/bag_sub_1.webp')
    def test_bag_uni_abbreviated_1m(self, main: DataUpdate):
        assert OCR_BAG_UNI.ocr_single_line(main.device.image) == 1_000_000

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

    def test_unreadable_currencies_keep_the_dashboard(self, monkeypatch):
        written = []

        def digit(value):
            return SimpleNamespace(ocr_single_line=lambda image: value)

        def read(crystal, uni):
            monkeypatch.setattr(module, 'OCR_BAG_CRYSTAL', digit(crystal))
            monkeypatch.setattr(module, 'OCR_BAG_UNI', digit(uni))
            main = object.__new__(DataUpdate)
            main.loop = lambda **_: range(3)
            main.device = SimpleNamespace(image=None)
            main.config = SimpleNamespace(
                batch_set=nullcontext,
                Crystal=SimpleNamespace(set=lambda v: written.append(('crystal', v))),
                Uni=SimpleNamespace(set=lambda v: written.append(('uni', v))))
            main.bag_currency_get()

        read(0, 0)
        assert written == []
        # Spent to the last one is a number like any other
        read(0, 500)
        assert written == [('crystal', 0), ('uni', 500)]
