from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/planner'

# Bag 道具 sub-tab 1 (boxes, potions, cards) active
BAG_SUB_1 = Asset(
    path=_path_, name='BAG_SUB_1',
    button=(260, 94, 354, 126),
    template=lambda: (
        Template(
            area=(290, 96, 326, 123), color=(84, 78, 66)
            # source='~bag_sub_1.webp'
        ),
    )
)
# Bag 道具 sub-tab 2 (materials, exp, fruit, runes) active
BAG_SUB_2 = Asset(
    path=_path_, name='BAG_SUB_2',
    button=(390, 94, 484, 126),
    template=lambda: (
        Template(
            area=(422, 96, 452, 123), color=(94, 90, 80)
            # source='~bag_sub_2.webp'
        ),
    )
)
# Bag 道具 sub-tab 3 (home, ingredients) active
BAG_SUB_3 = Asset(
    path=_path_, name='BAG_SUB_3',
    button=(522, 94, 616, 126),
    template=lambda: (
        Template(
            area=(556, 96, 584, 123), color=(89, 85, 75)
            # source='~bag_sub_3.webp'
        ),
    )
)
# Bag 道具 sub-tab 4 active
BAG_SUB_4 = Asset(
    path=_path_, name='BAG_SUB_4',
    button=(654, 94, 748, 126),
    template=lambda: (
        Template(
            area=(688, 96, 715, 123), color=(75, 72, 64)
            # source='~bag_sub_4.webp'
        ),
    )
)
