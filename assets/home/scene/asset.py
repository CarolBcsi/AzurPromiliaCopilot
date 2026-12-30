from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/home/scene'

# 建造模式, the title while a building from the shortcut bar is being placed
BUILD_CHECK = Asset(
    path=_path_, name='BUILD_CHECK',
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(592, 35, 688, 60), color=(112, 142, 157)
            # source='~build_overlap.webp'
        ),
        Template(
            lang='jp', area=(578, 35, 700, 61), color=(92, 121, 141)
            # source='~l8_build1.webp'
        ),
    )
)
# 建造模式, the ✓ lit up: the building fits where it stands
BUILD_CONFIRM = Asset(
    path=_path_, name='BUILD_CONFIRM',
    button=(1020, 495, 1095, 570),
    template=lambda: (
        Template(
            area=(1030, 508, 1088, 552), color=(105, 129, 100)
            # source='~s5_fit_1.webp'
        ),
    )
)
BUILD_ROTATE = Asset(
    path=_path_, name='BUILD_ROTATE',
    template=lambda: (
        Template(
            area=(912, 460, 948, 496), color=(139, 159, 121)
            # source='~buildmode_sky.webp'
        ),
    )
)
DORM_CHECK = Asset(
    path=_path_, name='DORM_CHECK',
    search=(10, 10, 80, 75),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(31, 29, 57, 54), color=(94, 99, 108)
            # source='~door_in.webp'
        ),
    )
)
# 家园扩建·一 at 栗栗花, 提交 of the permit
EXPAND_SUBMIT = Asset(
    path=_path_, name='EXPAND_SUBMIT',
    button=(835, 648, 1185, 690),
    template=lambda: (
        Template(
            area=(985, 657, 1035, 681), color=(106, 108, 109)
            # source='~talk1_0.webp'
        ),
    )
)
# The guide pages shown the first time 耕作模式 opens, 关闭
FARM_GUIDE_CLOSE = Asset(
    path=_path_, name='FARM_GUIDE_CLOSE',
    button=(505, 610, 770, 652),
    template=lambda: (
        Template(
            area=(600, 620, 676, 642), color=(63, 71, 70)
            # source='~farm_guide.webp'
        ),
        Template(
            lang='jp', area=(608, 620, 672, 645), color=(79, 86, 86)
            # source='~jp_guide_card_last.webp'
        ),
    )
)
# Homestead scene, the pill 耕作模式 inside a buildable area
FARM_MODE_ENTER = Asset(
    path=_path_, name='FARM_MODE_ENTER',
    button=(1108, 322, 1250, 354),
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(1150, 327, 1224, 349), color=(103, 124, 103)
            # source='~scene_area.webp'
        ),
        Template(
            lang='jp', area=(1139, 324, 1251, 349), color=(113, 110, 98)
            # source='~040_loaded.webp'
        ),
    )
)
# 耕作模式, the pill 退出耕作
FARM_MODE_EXIT = Asset(
    path=_path_, name='FARM_MODE_EXIT',
    button=(1108, 322, 1250, 354),
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(1148, 327, 1220, 349), color=(139, 153, 116)
            # source='~farm_mode.webp'
        ),
        Template(
            lang='jp', area=(1136, 323, 1248, 351), color=(86, 98, 79)
            # source='~jp_farm_mode.webp'
        ),
    )
)
# 耕作模式, 吸附对齐 switched off (关闭 on white); the button switches it on
FARM_SNAP_OFF = Asset(
    path=_path_, name='FARM_SNAP_OFF',
    button=(1140, 36, 1250, 63),
    template=lambda: (
        Template(
            area=(1050, 38, 1125, 61), color=(231, 232, 232)
            # source='~farm_mode.webp'
        ),
        Template(
            lang='jp', area=(1034, 35, 1117, 63), color=(219, 221, 221)
            # source='~jp_farm_mode.webp'
        ),
    )
)
# 耕作模式, 吸附对齐 switched on (开启 on white)
FARM_SNAP_ON = Asset(
    path=_path_, name='FARM_SNAP_ON',
    template=lambda: (
        Template(
            area=(1160, 38, 1235, 61), color=(233, 234, 234)
            # source='~farm_mode_snap.webp'
        ),
        Template(
            lang='jp', area=(1138, 36, 1250, 63), color=(230, 234, 233)
            # source='~jp_farm_snap_on.webp'
        ),
    )
)
# The hoe of 耕作模式 lit up: the ghost of a field fits where the character stands (grey where a field or the edge is)
FIELD_HOE_ON = Asset(
    path=_path_, name='FIELD_HOE_ON',
    button=(1020, 495, 1095, 570),
    template=lambda: (
        Template(
            area=(1034, 498, 1080, 562), color=(140, 163, 132)
            # source='~scene_farm_mode.webp'
        ),
    )
)
# Hub, 闪亮奇珍 (the label under its button)
HOME_GOTO_RARE_SHOP = Asset(
    path=_path_, name='HOME_GOTO_RARE_SHOP',
    button=(282, 590, 360, 660),
    template=lambda: (
        Template(
            area=(290, 620, 352, 646), color=(207, 201, 195)
            # source='~hub.webp'
        ),
        Template(
            lang='jp', area=(315, 619, 413, 646), color=(200, 194, 188)
            # source='~page_home.webp'
        ),
    )
)
MENU_GOTO_SCENE = Asset(
    path=_path_, name='MENU_GOTO_SCENE',
    button=(495, 636, 545, 688),
    template=lambda: (
        Template(
            area=(504, 638, 533, 663), color=(116, 115, 115)
            # source='~esc_back1.webp'
        ),
    )
)
# The card of an item of 闪亮奇珍, 购买
RARE_BUY = Asset(
    path=_path_, name='RARE_BUY',
    button=(820, 456, 990, 494),
    template=lambda: (
        Template(
            area=(870, 464, 922, 486), color=(220, 189, 97)
            # source='~permit_card_0.webp'
        ),
        Template(
            lang='jp', area=(885, 461, 926, 487), color=(218, 187, 96)
            # source='~jp_rare_buy.webp'
        ),
    )
)
# The card of an item of 闪亮奇珍, the 闪亮的硬币 icon of its price
RARE_COIN = Asset(
    path=_path_, name='RARE_COIN',
    template=lambda: (
        Template(
            area=(711, 465, 733, 487), color=(215, 182, 115)
            # source='~permit_card_0.webp'
        ),
    )
)
# 闪亮奇珍, its return arrow
RARE_SHOP_BACK = Asset(
    path=_path_, name='RARE_SHOP_BACK',
    button=(1215, 18, 1260, 58),
    template=lambda: (
        Template(
            area=(1220, 24, 1254, 52), color=(196, 191, 186)
            # source='~tab4_0.webp'
        ),
    )
)
# 闪亮奇珍, the shop of the hub that sells for 闪亮的硬币
RARE_SHOP_CHECK = Asset(
    path=_path_, name='RARE_SHOP_CHECK',
    template=lambda: (
        Template(
            area=(78, 28, 162, 52), color=(182, 183, 186)
            # source='~tab4_0.webp'
        ),
        Template(
            lang='jp', area=(70, 22, 188, 55), color=(200, 200, 200)
            # source='~page_home_rare_shop.webp'
        ),
    )
)
# The homestead scene, 的家园 of the level banner at the top left
SCENE_CHECK = Asset(
    path=_path_, name='SCENE_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(318, 33, 366, 51), color=(116, 142, 166)
            # source='~scene.webp'
        ),
        Template(
            lang='jp', area=(280, 30, 368, 51), color=(135, 159, 171)
            # source='~040_loaded.webp'
        ),
    )
)
# 栗栗花小铺, the seed shop of 栗栗花 in the homestead
SEED_SHOP_CHECK = Asset(
    path=_path_, name='SEED_SHOP_CHECK',
    match=Template.match_template_luma,
    similarity=0.7,
    template=lambda: (
        Template(
            area=(232, 105, 362, 135), color=(100, 114, 113)
            # source='~shop.webp'
        ),
        Template(
            lang='jp', area=(200, 104, 392, 138), color=(125, 123, 115)
            # source='~jp_seed_shop.webp'
        ),
    )
)
# 全部购买 of a selected pack
SHOP_BUY = Asset(
    path=_path_, name='SHOP_BUY',
    button=(1055, 640, 1262, 680),
    template=lambda: (
        Template(
            area=(1120, 648, 1196, 671), color=(201, 172, 89)
            # source='~shop_card.webp'
        ),
        Template(
            lang='jp', area=(1112, 646, 1196, 673), color=(213, 183, 95)
            # source='~jp_seed_pack.webp'
        ),
    )
)
# The 闪亮的硬币 icon of the 消耗 row of a selected pack, the currency the pack is paid with
SHOP_COIN = Asset(
    path=_path_, name='SHOP_COIN',
    template=lambda: (
        Template(
            area=(690, 649, 710, 669), color=(144, 128, 88)
            # source='~shop_card.webp'
        ),
    )
)
# The button left of the 快捷栏: the bar shows in the building areas of the homestead only
SHORTCUT_BAR = Asset(
    path=_path_, name='SHORTCUT_BAR',
    template=lambda: (
        Template(
            area=(350, 622, 380, 654), color=(92, 103, 93)
            # source='~scene_area.webp'
        ),
    )
)
# The talk menu of 栗栗花: the shop icon of the row 栗栗花小铺 (her nameplate above her head reads the same, it is no row)
TALK_SHOP_ROW = Asset(
    path=_path_, name='TALK_SHOP_ROW',
    search=(730, 280, 800, 460),
    template=lambda: (
        Template(
            area=(744, 327, 772, 355), color=(192, 200, 214)
            # source='~after_story.webp'
        ),
    )
)
