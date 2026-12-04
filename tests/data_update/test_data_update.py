from alasio.testing.screenshot import image

from tasks.base.page import page_bag
from tasks.data_update.data_update import OCR_BAG_CRYSTAL, OCR_BAG_UNI, DataUpdate


class TestDataUpdate:
    @image('item/bag.webp')
    def test_bag(self, main: DataUpdate):
        assert main.ui_get_current_page() == page_bag
        assert OCR_BAG_CRYSTAL.ocr_single_line(main.device.image) == 6728
        assert OCR_BAG_UNI.ocr_single_line(main.device.image) == 437242
        cards = main.bag_cards_get(wait_stable=False)
        assert cards[1000002] == 73 and cards[1000003] == 4 and cards[1000091] == 1

    @image('crisis/catalog.webp')
    def test_crisis_keys(self, main: DataUpdate):
        # 晶钥石 8/10, 异辉晶钥石 2/5
        assert main.ticket_read(411) == 8
        assert main.ticket_read(412) == 2

    @image('base/menu.webp')
    def test_menu_is_not_bag(self, main: DataUpdate):
        assert not main.ui_page_appear(page_bag)
