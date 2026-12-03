from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/grow/gear'

# Characters, tab 装备: 详情, opens the summary of the stats
GEAR_DETAIL = Asset(
    path=_path_, name='GEAR_DETAIL',
    button=(870, 535, 1030, 567),
    template=lambda: (
        Template(
            area=(924, 543, 976, 563), color=(80, 82, 84)
            # source='~v28_moyin_before.webp'
        ),
    )
)
# The summary of 详情: its header 属性加成
GEAR_DETAIL_CHECK = Asset(
    path=_path_, name='GEAR_DETAIL_CHECK',
    template=lambda: (
        Template(
            area=(228, 166, 306, 190), color=(127, 127, 127)
            # source='~v29_moyin_detail.webp'
        ),
    )
)
# 装备强化, the level-up page of a piece of gear: the title
GEAR_ENHANCE_CHECK = Asset(
    path=_path_, name='GEAR_ENHANCE_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(76, 27, 163, 52), color=(162, 163, 165)
            # source='~v43_armor_enhance.webp'
        ),
    )
)
# 装备强化: the text 强化 on the yellow button
GEAR_ENHANCE_CONFIRM = Asset(
    path=_path_, name='GEAR_ENHANCE_CONFIRM',
    button=(990, 600, 1215, 645),
    template=lambda: (
        Template(
            area=(1078, 610, 1122, 636), color=(200, 170, 88)
            # source='~v43_armor_enhance.webp'
        ),
    )
)
# Characters, tab 装备: the text 一键装备 on the yellow button (equips the best gear and 灵子 of the bag)
GEAR_ONE_KEY = Asset(
    path=_path_, name='GEAR_ONE_KEY',
    button=(1043, 535, 1212, 567),
    template=lambda: (
        Template(
            area=(1076, 543, 1134, 563), color=(226, 197, 102)
            # source='~v28_moyin_before.webp'
        ),
    )
)
# 装备强化: 快速强化 not ticked (an empty circle)
GEAR_QUICK_OFF = Asset(
    path=_path_, name='GEAR_QUICK_OFF',
    template=lambda: (
        Template(
            area=(1124, 447, 1218, 469), color=(219, 219, 217)
            # source='~v43_armor_enhance.webp'
        ),
    )
)
# 装备强化: 快速强化 ticked (an orange check)
GEAR_QUICK_ON = Asset(
    path=_path_, name='GEAR_QUICK_ON',
    template=lambda: (
        Template(
            area=(1124, 447, 1218, 469), color=(245, 229, 207)
            # source='~v44_quick_enhance.webp'
        ),
    )
)
# Characters, tab 星赐: the text 一键赐予 on the yellow button (gives every rune that can be given)
STAR_ONE_KEY = Asset(
    path=_path_, name='STAR_ONE_KEY',
    button=(1013, 585, 1225, 622),
    template=lambda: (
        Template(
            area=(1082, 593, 1160, 614), color=(211, 182, 94)
            # source='~v50_star_current.webp'
        ),
    )
)
# Characters: the tab 星赐 selected, a white pill
STAR_TAB_ON = Asset(
    path=_path_, name='STAR_TAB_ON',
    template=lambda: (
        Template(
            area=(238, 660, 300, 684), color=(217, 221, 226)
            # source='~v50_star_current.webp'
        ),
    )
)
