from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/shop/world'

# 批量购买 (まとめて購入) at the foot of every NPC shop, 关闭: the left end of its white knob, no text
BATCH_BUY_OFF = Asset(
    path=_path_, name='BATCH_BUY_OFF',
    match=Template.match_template_luma,
    similarity=0.93,
    template=lambda: (
        Template(
            area=(455, 659, 476, 676), color=(111, 119, 111)
            # source='~npc_shop_single.webp'
        ),
    )
)
# The same, 开启: the right end of the knob, the tap goes to 关闭
BATCH_BUY_ON = Asset(
    path=_path_, name='BATCH_BUY_ON',
    button=(476, 660, 518, 676),
    match=Template.match_template_luma,
    similarity=0.93,
    template=lambda: (
        Template(
            area=(455, 659, 476, 676), color=(173, 178, 180)
            # source='~npc_shop_batch.webp'
        ),
    )
)
# 城镇商店 / 云游商店 / 水果商店 / 伊冬书铺, the title of an NPC shop of the world that sells for 尤尼
WORLD_SHOP_CHECK = Asset(
    path=_path_, name='WORLD_SHOP_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(240, 104, 352, 137), color=(126, 120, 110)
            # source='~SproutTown_open_3.webp'
        ),
        Template(
            frame=2, area=(240, 84, 352, 114), color=(88, 102, 99)
            # source='~SproutTraveller_open.webp'
        ),
        Template(
            frame=3, area=(240, 104, 352, 137), color=(107, 107, 102)
            # source='~VillageFruit_open.webp'
        ),
        Template(
            frame=4, area=(240, 104, 352, 137), color=(106, 121, 110)
            # source='~books_open.webp'
        ),
        Template(
            lang='jp', area=(214, 85, 368, 112), color=(122, 121, 120)
            # source='~jp_world_shop_traveller.webp'
        ),
        Template(
            lang='jp', frame=2, area=(214, 108, 368, 133), color=(105, 123, 129)
            # source='~jp_world_shop_town.webp'
        ),
    )
)
# An NPC shop of the world, its X at the top right (MENU_CLOSE fails its colour over the scene behind)
WORLD_SHOP_CLOSE = Asset(
    path=_path_, name='WORLD_SHOP_CLOSE',
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(1222, 22, 1252, 52), color=(117, 108, 98)
            # source='~SproutTown_open_3.webp'
        ),
    )
)
# An NPC shop of the world, the 尤尼 icon of the balance at the top right (the scene shows through: luma only)
WORLD_SHOP_UNI = Asset(
    path=_path_, name='WORLD_SHOP_UNI',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1051, 28, 1070, 45), color=(196, 197, 200)
            # source='~SproutTown_open_3.webp'
        ),
    )
)
