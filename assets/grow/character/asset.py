from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/grow/character'

# Characters 角色: the title at the top left
CHARACTER_CHECK = Asset(
    path=_path_, name='CHARACTER_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(76, 27, 121, 52), color=(126, 151, 157)
            # source='~s01_character.webp'
        ),
        Template(
            frame=2, area=(76, 27, 121, 52), color=(185, 164, 148)
            # source='~s02_avatar.webp'
        ),
        Template(
            lang='jp', area=(78, 30, 182, 52), search=(60, 18, 200, 64), color=(166, 180, 162)
            # source='~jp_aff_char_detail.webp'
        ),
        Template(
            lang='jp', frame=2, area=(78, 30, 182, 52), search=(60, 18, 200, 64), color=(162, 178, 163)
            # source='~jp_aff_char_0004.webp'
        ),
        Template(
            lang='jp', frame=3, area=(78, 30, 182, 52), search=(60, 18, 200, 64), color=(90, 121, 122)
            # source='~jp_aff_char_0042.webp'
        ),
        Template(
            lang='jp', frame=4, area=(78, 30, 182, 52), search=(60, 18, 200, 64), color=(151, 162, 149)
            # source='~jp_aff_char_0005.webp'
        ),
        Template(
            lang='jp', frame=5, area=(78, 30, 182, 52), search=(60, 18, 200, 64), color=(152, 160, 149)
            # source='~jp_aff_char_0008.webp'
        ),
    )
)
# Characters: the + at the right of the level bar, opens 升级
CHARACTER_LEVEL_UP = Asset(
    path=_path_, name='CHARACTER_LEVEL_UP',
    button=(1178, 220, 1212, 252),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1185, 226, 1205, 246), color=(86, 89, 87)
            # source='~s02_avatar.webp'
        ),
    )
)
# Characters: the tab 详情 selected, a white pill
DETAIL_TAB_ON = Asset(
    path=_path_, name='DETAIL_TAB_ON',
    template=lambda: (
        Template(
            area=(120, 661, 172, 684), color=(208, 213, 218)
            # source='~s01_character.webp'
        ),
        Template(
            lang='jp', area=(134, 661, 174, 685), color=(211, 215, 220)
            # source='~ch_detail.webp'
        ),
    )
)
# Characters: the tab 装备 selected, a white pill
EQUIP_TAB_ON = Asset(
    path=_path_, name='EQUIP_TAB_ON',
    template=lambda: (
        Template(
            area=(378, 661, 437, 684), color=(217, 221, 226)
            # source='~s13_equip_tab.webp'
        ),
        Template(
            lang='jp', area=(379, 660, 438, 685), color=(217, 221, 225)
            # source='~ch_equip.webp'
        ),
    )
)
# Main menu: the label 角色 of the characters entry
MENU_GOTO_CHARACTER = Asset(
    path=_path_, name='MENU_GOTO_CHARACTER',
    button=(1150, 22, 1204, 80),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1158, 58, 1194, 76), color=(55, 63, 67)
            # source='~s58_menu.webp'
        ),
        Template(
            lang='jp', area=(1152, 58, 1200, 77), color=(38, 39, 35)
            # source='~jp_menu_labels.webp'
        ),
    )
)
# Characters: the digit 1 on the dark disc of the first team slot's badge, right of a roster portrait
TEAM_BADGE_1 = Asset(
    path=_path_, name='TEAM_BADGE_1',
    search=(107, 123, 140, 156),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(117, 133, 130, 146), color=(71, 81, 94)
            # source='~s47_char_moyin.webp'
        ),
    )
)
# Characters: the digit 2 of the second team slot's badge
TEAM_BADGE_2 = Asset(
    path=_path_, name='TEAM_BADGE_2',
    search=(107, 203, 140, 236),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(117, 213, 130, 226), color=(83, 92, 105)
            # source='~s47_char_moyin.webp'
        ),
    )
)
# Characters: the digit 3 of the third team slot's badge
TEAM_BADGE_3 = Asset(
    path=_path_, name='TEAM_BADGE_3',
    search=(107, 283, 140, 316),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(117, 293, 130, 306), color=(92, 97, 115)
            # source='~s47_char_moyin.webp'
        ),
    )
)
