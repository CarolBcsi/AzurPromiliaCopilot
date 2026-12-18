import pytest
from alasio.testing.screenshot import image

from assets.bag.asset import (
    BAG_BOX_OPEN, BOX_EXCHANGE_CHECK, BOX_EXCHANGE_CLOSE, BOX_EXCHANGE_CONFIRM, COMPOSE_CHECK, COMPOSE_CONFIRM,
    RUNE_COMPOSE_SOURCE)
from tasks.bag import bag as B
from tasks.bag.bag import BagBox
from tasks.bag.keywords import GiftBox
from tests.jp_util import jp, jp_only

pytestmark = pytest.mark.usefixtures(jp.__name__)
MEMORY = GiftBox.find(1810003)


class TestBagJP:
    @image('bag/jp_box_open.webp')
    def test_box_open(self, main: BagBox):
        # 未開封の貴重な記憶 selected, 開く (JP 12-18)
        assert jp_only(main, BAG_BOX_OPEN)
        assert B.box_of(B.OCR_BAG_DETAIL_TITLE.ocr_single_line(main.device.image)) == MEMORY

    @image('bag/jp_random_exchange.webp')
    def test_random_exchange(self, main: BagBox):
        # a random box on パック交換: 以下の報酬の中からランダムで1つ獲得, MIN − 1 + MAX, 交換
        assert jp_only(main, BOX_EXCHANGE_CHECK, BOX_EXCHANGE_CONFIRM)
        assert main.appear(BOX_EXCHANGE_CLOSE)
        assert B.box_of(B.OCR_BOX_TITLE.ocr_single_line(main.device.image), [MEMORY]) == MEMORY
        assert B.OCR_BOX_QUANTITY.ocr_single_line(main.device.image) == 1
        assert MEMORY.kind == 'random'

    @image('bag/jp_rune_panel.webp')
    def test_rune_panel(self, main: BagBox):
        # 金穂満ちて・耀 with its way 星祝の合成
        from tasks.item.keywords import Item
        assert jp_only(main, RUNE_COMPOSE_SOURCE)
        assert Item.find_ocr(B.OCR_BAG_DETAIL_TITLE.ocr_single_line(main.device.image)) == Item.find(1533001)

    @image('bag/jp_rune_compose.webp')
    def test_rune_compose(self, main: BagBox):
        # 星祝の合成: 合成可能：0, 2/8 of the material, 合成
        assert jp_only(main, COMPOSE_CHECK)
        assert main.appear(COMPOSE_CONFIRM)
        assert B.parse_material(B.OCR_COMPOSE_MATERIAL.ocr_single_line(main.device.image), 8) == 2
