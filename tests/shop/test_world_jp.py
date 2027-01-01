import pytest
from alasio.testing.screenshot import image

from assets.codex.shop.asset import SHOP_BUY
from assets.shop.world.asset import BATCH_BUY_OFF, BATCH_BUY_ON, WORLD_SHOP_CHECK, WORLD_SHOP_UNI
from tasks.map.keywords import WorldInteraction_1000
from tasks.shop.special import SPECIAL_PANEL
from tasks.shop.world import WorldShop
from tests.jp_util import jp, jp_only

pytestmark = pytest.mark.usefixtures(jp.__name__)


class TestWorldShopJP:
    @image('shop/jp_world_town_row.webp')
    def test_town_row(self, main: WorldShop):
        # 街のショップ of メムメム in the interaction column (JP 12-19)
        rows = main.interact_rows(WorldInteraction_1000)
        assert rows and 780 < rows[0].box[0] < 800

    @image('shop/jp_world_traveller_panel.webp')
    def test_traveller_panel(self, main: WorldShop):
        # 行商ショップ, 未熟な源脈の実 selected: 1 for 10000, すべて購入
        assert main.appear(WORLD_SHOP_CHECK)
        assert jp_only(main, SHOP_BUY)
        assert main.appear(WORLD_SHOP_UNI)
        assert SPECIAL_PANEL.quantity.ocr_single_line(main.device.image) == 1
        assert main.shop_dialog_price(SPECIAL_PANEL) == 10000

    @image('home/jp_seed_pack.webp')
    def test_batch_buy(self, main: WorldShop):
        # まとめて購入 is ON in the shops of リリカ and メムメム
        assert main.appear(BATCH_BUY_ON) and not main.appear(BATCH_BUY_OFF)

    @image('shop/jp_world_town_shop.webp')
    def test_batch_buy_town(self, main: WorldShop):
        assert main.appear(BATCH_BUY_ON) and not main.appear(BATCH_BUY_OFF)

    @image('shop/jp_world_town_shop.webp')
    def test_town_shop(self, main: WorldShop):
        # 街のショップ of メムメム
        assert main.appear(WORLD_SHOP_CHECK)
