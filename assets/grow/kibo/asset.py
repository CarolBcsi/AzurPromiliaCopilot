from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/grow/kibo'

# 奇波喂食: 喂食, opens the fruits
FEED_BUTTON = Asset(
    path=_path_, name='FEED_BUTTON',
    button=(834, 646, 1188, 690),
    template=lambda: (
        Template(
            area=(985, 656, 1037, 681), color=(106, 108, 109)
            # source='~s32_feed_panel.webp'
        ),
        Template(
            lang='jp', area=(989, 645, 1061, 679), color=(88, 89, 91)
            # source='~page_kibo.webp'
        ),
    )
)
# 奇波喂食: the title, the scene and the kibo shine through behind it. JP: over a bright one the template of a dark one
# makes 0.81 (12-28), so there is one of each
FEED_CHECK = Asset(
    path=_path_, name='FEED_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(76, 27, 163, 52), color=(122, 134, 131)
            # source='~s32_feed_panel.webp'
        ),
        Template(
            frame=2, area=(76, 27, 163, 52), color=(122, 134, 131)
            # source='~s50_magnifier.webp'
        ),
        Template(
            lang='jp', area=(76, 26, 186, 52), color=(145, 152, 136)
            # source='~jp_feed.webp'
        ),
        Template(
            lang='jp', frame=2, area=(76, 26, 186, 52), color=(161, 182, 179)
            # source='~jp_feed_bright.webp'
        ),
    )
)
# 奇波喂食, the fruits: 确认喂食
FEED_CONFIRM = Asset(
    path=_path_, name='FEED_CONFIRM',
    button=(834, 646, 1188, 690),
    template=lambda: (
        Template(
            area=(968, 656, 1053, 681), color=(114, 115, 117)
            # source='~s34_fruit_panel.webp'
        ),
        Template(
            lang='jp', area=(942, 652, 1082, 686), color=(92, 93, 95)
            # source='~jp_grow_feed.webp'
        ),
    )
)
# 材料返还 after feeding a kibo past its cap: the fruits over it come back, closed by a tap below
FEED_REFUND = Asset(
    path=_path_, name='FEED_REFUND',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(586, 190, 694, 216), color=(185, 192, 189)
            # source='~r02_after_stuck.webp'
        ),
    )
)
# 奇波喂食: the pencil behind the name of the kibo, wherever the name ends
FEED_RENAME = Asset(
    path=_path_, name='FEED_RENAME',
    search=(900, 106, 1148, 140),
    similarity=0.75,
    template=lambda: (
        Template(
            area=(998, 112, 1014, 134), color=(216, 217, 225)
            # source='~01_feed.webp'
        ),
    )
)
# 奇波喂食, the fruits: the label 经验果实
FRUIT_CHECK = Asset(
    path=_path_, name='FRUIT_CHECK',
    template=lambda: (
        Template(
            area=(52, 75, 106, 91), color=(169, 171, 165)
            # source='~s34_fruit_panel.webp'
        ),
        Template(
            lang='jp', area=(35, 72, 136, 94), color=(184, 186, 182)
            # source='~jp_grow_fruit.webp'
        ),
    )
)
# 奇波喂食, the fruits: the - of a card with fruits given, the cream badge with its bar only (its place varies).
# Only to be searched on the list: the ー of a JP kibo name is one too (モルフォーレ 0.86)
FRUIT_MINUS = Asset(
    path=_path_, name='FRUIT_MINUS',
    search=(15, 95, 580, 360),
    template=lambda: (
        Template(
            area=(312, 116, 330, 132), color=(214, 211, 186)
            # source='~l03_fruit_weitian.webp'
        ),
    )
)
# 奇波小屋, the kibo box: the title
KIBO_CHECK = Asset(
    path=_path_, name='KIBO_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(76, 27, 163, 52), color=(189, 191, 185)
            # source='~s29_kibo_box.webp'
        ),
        Template(
            lang='jp', area=(37, 19, 170, 57), color=(185, 188, 179)
            # source='~page_kibo.webp'
        ),
    )
)
# 编队: the magnifier beside the kibo, opens 奇波喂食 of that kibo
KIBO_DETAIL = Asset(
    path=_path_, name='KIBO_DETAIL',
    search=(340, 370, 480, 480),
    template=lambda: (
        Template(
            area=(388, 410, 410, 434), color=(195, 202, 184)
            # source='~s49_team_kibo_moyin2.webp'
        ),
        Template(
            frame=2, area=(403, 411, 425, 435), color=(173, 186, 148)
            # source='~s26_kibo_from_char.webp'
        ),
    )
)
# 奇波小屋: 喂食 of the selected kibo
KIBO_FEED = Asset(
    path=_path_, name='KIBO_FEED',
    button=(850, 642, 1204, 686),
    template=lambda: (
        Template(
            area=(1001, 651, 1055, 676), color=(103, 104, 105)
            # source='~s29_kibo_box.webp'
        ),
        Template(
            lang='jp', area=(989, 648, 1061, 678), color=(93, 94, 95)
            # source='~page_kibo.webp'
        ),
        Template(
            frame=2, area=(1145, 655, 1187, 678), color=(112, 112, 115), button=(1106, 652, 1224, 686)
            # source='~box_mutation.webp'
        ),
        Template(
            lang='jp', frame=2, area=(1135, 655, 1195, 680), color=(102, 102, 105), button=(1106, 652, 1224, 686)
            # source='~jp_box.webp'
        ),
    )
)
# Main menu: the label 奇波 of the kibo box
MENU_GOTO_KIBO = Asset(
    path=_path_, name='MENU_GOTO_KIBO',
    button=(1096, 22, 1150, 80),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1106, 58, 1140, 76), color=(58, 66, 69)
            # source='~s58_menu.webp'
        ),
        Template(
            lang='jp', area=(1105, 58, 1142, 77), color=(47, 48, 44)
            # source='~jp_menu_labels.webp'
        ),
    )
)
# 编队, here the kibo of a team member: the title. JP: its white letters only, the scene behind them moves: 0.87 to 0.99 on
# 85 pictures (bright clouds). No other page has over 0.68, the list of the squads with its pale panel 0.48
TEAM_CHECK = Asset(
    path=_path_, name='TEAM_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(76, 27, 121, 52), color=(120, 124, 116)
            # source='~s26_kibo_from_char.webp'
        ),
        Template(
            lang='jp', area=(36, 22, 124, 54), color=(163, 179, 183), match=Template.match_template_white, similarity=0.8
            # source='~page_team.webp'
        ),
    )
)
