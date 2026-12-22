from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/grow/soul'

# Level-up page of a 灵子: the first empty material slot +, opens the picker
SOUL_ADD = Asset(
    path=_path_, name='SOUL_ADD',
    button=(932, 546, 1008, 626),
    template=lambda: (
        Template(
            area=(952, 568, 988, 602), color=(238, 238, 237)
            # source='~s17_soul_enhance.webp'
        ),
    )
)
# Level-up page of a 灵子: the label 升级材料
SOUL_CHECK = Asset(
    path=_path_, name='SOUL_CHECK',
    template=lambda: (
        Template(
            area=(930, 471, 982, 487), color=(224, 224, 223)
            # source='~s17_soul_enhance.webp'
        ),
        Template(
            lang='jp', area=(927, 468, 982, 488), color=(230, 230, 228)
            # source='~jp_anima.webp'
        ),
    )
)
# Level-up page of a 灵子: the X, dark on the light page
SOUL_CLOSE = Asset(
    path=_path_, name='SOUL_CLOSE',
    template=lambda: (
        Template(
            area=(1224, 24, 1251, 51), color=(186, 185, 188)
            # source='~s17_soul_enhance.webp'
        ),
    )
)
# Level-up page of a 灵子: the text 升级 on the dark button
SOUL_CONFIRM = Asset(
    path=_path_, name='SOUL_CONFIRM',
    button=(1050, 648, 1248, 688),
    template=lambda: (
        Template(
            area=(1122, 655, 1167, 679), color=(98, 100, 101)
            # source='~s17_soul_enhance.webp'
        ),
        Template(
            lang='jp', area=(1085, 653, 1204, 679), color=(80, 82, 84)
            # source='~jp_anima.webp'
        ),
    )
)
# 装备替换: 强化, opens the level-up page of the selected 灵子
SOUL_ENHANCE = Asset(
    path=_path_, name='SOUL_ENHANCE',
    button=(1090, 650, 1258, 694),
    template=lambda: (
        Template(
            area=(1151, 660, 1196, 685), color=(109, 111, 113)
            # source='~s16_equip_circle.webp'
        ),
        Template(
            lang='jp', area=(1146, 656, 1200, 688), color=(93, 95, 97)
            # source='~jp_replace.webp'
        ),
    )
)
# Material picker of a 灵子: the - of a cell with items given, the cream badge with its bar only
SOUL_MINUS = Asset(
    path=_path_, name='SOUL_MINUS',
    search=(48, 110, 500, 150),
    template=lambda: (
        Template(
            area=(58, 121, 76, 137), color=(207, 201, 178)
            # source='~s19_soul_pick_one.webp'
        ),
    )
)
# Material picker of a 灵子: 请选择用作强化的素材
SOUL_PICKER_CHECK = Asset(
    path=_path_, name='SOUL_PICKER_CHECK',
    template=lambda: (
        Template(
            area=(58, 72, 230, 90), color=(183, 184, 186)
            # source='~s18_soul_material_picker.webp'
        ),
        Template(
            lang='jp', area=(52, 68, 291, 93), color=(215, 213, 206)
            # source='~jp_anima.webp'
        ),
    )
)
# 装备替换: the return arrow, dark on the light page
SOUL_REPLACE_BACK = Asset(
    path=_path_, name='SOUL_REPLACE_BACK',
    template=lambda: (
        Template(
            area=(1222, 23, 1253, 53), color=(218, 221, 226)
            # source='~s16_equip_circle.webp'
        ),
    )
)
# 装备替换, the 灵子 and equipment of a character: the title
SOUL_REPLACE_CHECK = Asset(
    path=_path_, name='SOUL_REPLACE_CHECK',
    template=lambda: (
        Template(
            area=(76, 27, 166, 52), color=(184, 184, 189)
            # source='~s16_equip_circle.webp'
        ),
        Template(
            lang='jp', area=(71, 23, 167, 54), color=(189, 191, 196)
            # source='~jp_replace.webp'
        ),
    )
)
# Title icon of the level-up page of a 灵子, there at its cap too
SOUL_TITLE = Asset(
    path=_path_, name='SOUL_TITLE',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(40, 26, 71, 52), color=(137, 147, 152)
            # source='~soul_capped.webp'
        ),
    )
)
