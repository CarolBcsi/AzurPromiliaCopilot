from alasio.testing.screenshot import image

from assets.home.scene.asset import (
    BUILD_CHECK, FARM_GUIDE_CLOSE, FARM_MODE_ENTER, FARM_MODE_EXIT, FARM_SNAP_OFF, FARM_SNAP_ON, SEED_SHOP_CHECK,
    SHOP_BUY, SHOP_COIN)
from tasks.home.home import Home
from tasks.home.keywords import HomeShopGoods
from tasks.home.seed_shop import (
    OCR_PACK_COST, OCR_PACK_NAME, OCR_PACK_QUANTITY, OCR_SHOP_COINS, OCR_TALK, TALK_SHOP)

WHEAT_PACK = HomeShopGoods.find(2010102)  # 金麦种子*10
HEMP_PACK = HomeShopGoods.find(2010104)  # 月麻种子*10


def center(button):
    x1, y1, x2, y2 = button.area
    return (x1 + x2) // 2, (y1 + y2) // 2


def ocr(main, o):
    return o.ocr_single_line(main.device.image)


class TestScene:
    @image('home/scene_spawn.webp')
    def test_spawn(self, main: Home):
        # the HUD of the homestead: the world HUD with the level banner
        assert main.is_in_main()
        assert main.is_in_scene()
        # the spawn lies in a buildable area
        assert main.appear(FARM_MODE_ENTER)
        # no HP bar in the homestead, no fight on the walks there
        assert main.hp_ratio() == 1.
        assert not main.is_field_combat()

    @image('base/world_day.webp')
    def test_world(self, main: Home):
        assert main.is_in_main()
        assert not main.is_in_scene()

    @image('home/scene_enter_dialog.webp')
    def test_enter_dialog(self, main: Home):
        assert main.scene_dialog('进入')
        assert not main.scene_dialog('离开')

    @image('home/scene_leave_dialog.webp')
    def test_leave_dialog(self, main: Home):
        assert main.scene_dialog('离开')
        assert not main.scene_dialog('进入')


class TestFarmMode:
    @image('home/scene_farm_mode.webp')
    def test_counts(self, main: Home):
        assert main.appear(FARM_MODE_EXIT) and not main.appear(FARM_MODE_ENTER)
        assert main.field_counts() == ((24, 44), (0, 20))
        assert main.appear(FARM_SNAP_OFF) and not main.appear(FARM_SNAP_ON)

    @image('home/scene_farm_mode_snap.webp')
    def test_snap(self, main: Home):
        # a field made with the hoe: 25 of 44
        assert main.field_counts() == ((25, 44), (0, 20))
        assert main.appear(FARM_SNAP_ON)

    @image('home/scene_farm_guide.webp')
    def test_guide(self, main: Home):
        assert main.appear(FARM_GUIDE_CLOSE)

    @image('home/scene_build_overlap.webp')
    def test_build(self, main: Home):
        # 建造模式 of the 锻造铺, 建筑重合 on the fields
        assert main.appear(BUILD_CHECK)
        assert not main.appear(FARM_MODE_EXIT)


class TestSeedShop:
    @image('home/scene_talk.webp')
    def test_talk(self, main: Home):
        assert any(TALK_SHOP in r.ocr_text for r in OCR_TALK.detect_and_ocr(main.device.image))

    @image('home/seed_shop.webp')
    def test_shop(self, main: Home):
        assert main.appear(SEED_SHOP_CHECK)
        assert ocr(main, OCR_SHOP_COINS) == 494290
        x, y = center(main.seed_shop_card(WHEAT_PACK))
        assert 240 < x < 350 and 220 < y < 300
        # 月麻 is further down
        assert main.seed_shop_card(HEMP_PACK) is None
        # nothing selected, nothing to buy
        assert not main.appear(SHOP_BUY)

    @image('home/seed_shop_scrolled.webp')
    def test_scrolled(self, main: Home):
        x, y = center(main.seed_shop_card(HEMP_PACK))
        assert 390 < x < 500 and 380 < y < 470

    @image('home/seed_shop_card.webp')
    def test_card(self, main: Home):
        # the panel of 月麻种子*10: one pack for 20 闪亮的硬币
        assert ocr(main, OCR_PACK_NAME) == '月麻种子*10'
        assert ocr(main, OCR_PACK_QUANTITY) == 1
        assert ocr(main, OCR_PACK_COST) == HEMP_PACK.cost[2] == 20
        assert main.appear(SHOP_COIN)
        assert main.appear(SHOP_BUY)


class TestBuildFields:
    def test_skip(self):
        from module.config.config import Config
        from tasks.home.home import Home as H
        home = H.__new__(H)
        home.config = Config('template', task='Home')
        home.config.HomeLevel.Value = 36
        # nothing to place
        home.hub_chips = {'workers': 0, 'plots': 0, 'pasture': 12}
        assert home.build_fields() == 0
        # 14 to place, but the last try at this level found no free land
        home.hub_chips = {'workers': 0, 'plots': 14, 'pasture': 12}
        home.config.HomeBuild.NoLandLevel = 36
        assert home.build_fields() == 0


class TestBuildMode:
    @image('home/scene_build_fits.webp')
    def test_fits(self, main: Home):
        from assets.home.scene.asset import BUILD_CONFIRM
        # the 锻造铺 on free ground: the plot is green, the ✓ lit up
        assert main.appear(BUILD_CHECK)
        assert main.appear(BUILD_CONFIRM)

    @image('home/scene_build_outside.webp')
    def test_outside(self, main: Home):
        from assets.home.scene.asset import BUILD_CONFIRM
        from tasks.home.scene import OCR_BUILD_STATUS
        assert main.appear(BUILD_CHECK)
        assert not main.appear(BUILD_CONFIRM)
        assert ocr(main, OCR_BUILD_STATUS) == '超出放置区域'

    @image('home/scene_build_overlap.webp')
    def test_overlap(self, main: Home):
        from assets.home.scene.asset import BUILD_CONFIRM
        assert not main.appear(BUILD_CONFIRM)

    @image('home/scene_area.webp')
    def test_shortcut(self, main: Home):
        # the crafted 锻造铺 waits in the first cell of the 快捷栏
        assert main.build_shortcut_count() == 1

    @image('home/scene_forge_placed.webp')
    def test_placed(self, main: Home):
        # placed: the cell is empty, the forge offers 锻造铺 and 移动
        assert main.build_shortcut_count() == 0
