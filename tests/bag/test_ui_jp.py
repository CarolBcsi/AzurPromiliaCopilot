import pytest
from alasio.testing.screenshot import image

from assets.bag.asset import BAG_BOX_OPEN, BOX_EXCHANGE_CHECK, BOX_EXCHANGE_CLOSE, BOX_EXCHANGE_CONFIRM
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
