from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/bag'

# 打开 on the item panel of the bag
BAG_BOX_OPEN = Asset(
    path=_path_, name='BAG_BOX_OPEN',
    button=(941, 614, 1232, 653),
    template=lambda: (
        Template(
            area=(1060, 620, 1114, 646), color=(76, 78, 80)
            # source='~s07_after.webp'
        ),
        Template(
            lang='jp', area=(1066, 622, 1105, 644), color=(97, 98, 100)
            # source='~jp_bag_box_open.webp'
        ),
    )
)
# 礼包兑换, the title of the choice page of a select box
BOX_EXCHANGE_CHECK = Asset(
    path=_path_, name='BOX_EXCHANGE_CHECK',
    template=lambda: (
        Template(
            area=(100, 124, 182, 150), color=(90, 91, 97)
            # source='~s03_high_open_b.webp'
        ),
        Template(
            lang='jp', area=(103, 128, 198, 147), color=(100, 101, 105)
            # source='~jp_bag_exchange.webp'
        ),
    )
)
# The X of 礼包兑换
BOX_EXCHANGE_CLOSE = Asset(
    path=_path_, name='BOX_EXCHANGE_CLOSE',
    template=lambda: (
        Template(
            area=(1212, 106, 1244, 136), color=(89, 89, 93)
            # source='~s03_high_open_b.webp'
        ),
    )
)
# 确认兑换, shows once an option is picked
BOX_EXCHANGE_CONFIRM = Asset(
    path=_path_, name='BOX_EXCHANGE_CONFIRM',
    button=(866, 618, 1220, 662),
    template=lambda: (
        Template(
            area=(1000, 627, 1086, 654), color=(111, 111, 114)
            # source='~s04_pick_wuyue.webp'
        ),
        Template(
            lang='jp', area=(1021, 629, 1064, 649), color=(141, 141, 143)
            # source='~jp_bag_exchange.webp'
        ),
    )
)
# 可合成, the label over the quantity of 星赐合成
COMPOSE_CHECK = Asset(
    path=_path_, name='COMPOSE_CHECK',
    template=lambda: (
        Template(
            area=(355, 548, 413, 566), color=(107, 118, 140)
            # source='~s15_compose_hui.webp'
        ),
        Template(
            lang='jp', area=(349, 549, 420, 566), color=(117, 109, 153)
            # source='~jp_rune_compose.webp'
        ),
    )
)
# 合成 of 星赐合成
COMPOSE_CONFIRM = Asset(
    path=_path_, name='COMPOSE_CONFIRM',
    button=(222, 616, 576, 666),
    template=lambda: (
        Template(
            area=(378, 630, 420, 653), color=(117, 118, 120)
            # source='~s15_compose_hui.webp'
        ),
        Template(
            lang='jp', area=(377, 630, 421, 653), color=(123, 124, 126)
            # source='~jp_rune_compose.webp'
        ),
    )
)
# 星赐合成, the first way to get a rune on the item panel of the bag, lower or higher with the length of the text
RUNE_COMPOSE_SOURCE = Asset(
    path=_path_, name='RUNE_COMPOSE_SOURCE',
    search=(950, 400, 1060, 610),
    button=(942, 467, 1228, 495),
    template=lambda: (
        Template(
            area=(972, 472, 1032, 490), color=(175, 177, 180)
            # source='~s14_rune_hui_panel.webp'
        ),
        Template(
            lang='jp', area=(972, 511, 1046, 528), color=(172, 174, 176)
            # source='~jp_rune_panel.webp'
        ),
    )
)
