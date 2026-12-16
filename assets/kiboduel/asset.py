from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/kiboduel'

# The padlock of the duel auto battle, locked below the region level III
DUEL_AUTO_LOCKED = Asset(
    path=_path_, name='DUEL_AUTO_LOCKED',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1187, 22, 1215, 52), color=(64, 61, 61)
            # source='~k11_battle_full.webp'
        ),
    )
)
# The minus at the upper right of a kibo card of the box that is in the duel team
DUEL_CARD_IN = Asset(
    path=_path_, name='DUEL_CARD_IN',
    search=(28, 90, 425, 640),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(105, 99, 128, 121), color=(225, 216, 206)
            # source='~k02_editor.webp'
        ),
    )
)
# Title 奇波对决中心 (tabs 地区挑战 / 多人对决)
DUEL_CENTER_CHECK = Asset(
    path=_path_, name='DUEL_CENTER_CHECK',
    template=lambda: (
        Template(
            area=(80, 27, 205, 51), color=(173, 171, 190)
            # source='~c02_center.webp'
        ),
    )
)
# Title 奇波对决 of the duel prep page and of its team editor
DUEL_CHECK = Asset(
    path=_path_, name='DUEL_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(78, 28, 163, 51), color=(116, 103, 110)
            # source='~k08_saved.webp'
        ),
        Template(
            lang='jp', area=(74, 26, 207, 54), color=(78, 58, 69)
            # source='~jp_duel_prep.webp'
        ),
    )
)
# DUEL DEFEAT, the result page of a lost or given up duel
DUEL_DEFEAT = Asset(
    path=_path_, name='DUEL_DEFEAT',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(449, 139, 829, 173), color=(58, 66, 73)
            # source='~k14_after_exit.webp'
        ),
    )
)
# 阵容编辑 at the bottom right of the duel prep page, opens the team editor
DUEL_EDIT = Asset(
    path=_path_, name='DUEL_EDIT',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1193, 652, 1252, 702), color=(117, 118, 130)
            # source='~k08_saved.webp'
        ),
        Template(
            lang='jp', area=(1190, 648, 1256, 704), color=(110, 111, 131)
            # source='~jp_duel_prep.webp'
        ),
    )
)
# 保存修改 of the duel team editor
DUEL_EDITOR_SAVE = Asset(
    path=_path_, name='DUEL_EDITOR_SAVE',
    button=(978, 660, 1255, 694),
    template=lambda: (
        Template(
            area=(1081, 668, 1150, 686), color=(119, 120, 122)
            # source='~k07_dragged2.webp'
        ),
        Template(
            lang='jp', area=(1066, 662, 1164, 692), color=(91, 93, 95)
            # source='~jp_duel_editor.webp'
        ),
    )
)
# 退出挑战 of the duel result page, back to the world
DUEL_EXIT = Asset(
    path=_path_, name='DUEL_EXIT',
    button=(370, 560, 645, 594),
    template=lambda: (
        Template(
            area=(474, 567, 538, 584), color=(129, 130, 131)
            # source='~k14_after_exit.webp'
        ),
        Template(
            lang='jp', area=(458, 560, 551, 590), color=(90, 92, 94)
            # source='~jp_ac_68efe770.webp'
        ),
    )
)
# 选择首发奇波 under the cards before a duel, the first kibo is the one tapped (10 s countdown)
DUEL_FIRST = Asset(
    path=_path_, name='DUEL_FIRST',
    template=lambda: (
        Template(
            area=(590, 661, 690, 680), color=(122, 123, 125)
            # source='~b07_pre.webp'
        ),
    )
)
# 是否放弃对决？ of the dialog the pause button opens
DUEL_FORFEIT_CHECK = Asset(
    path=_path_, name='DUEL_FORFEIT_CHECK',
    template=lambda: (
        Template(
            area=(581, 347, 687, 366), color=(180, 184, 184)
            # source='~k12_pause.webp'
        ),
        Template(
            lang='jp', area=(546, 344, 728, 370), color=(201, 203, 203)
            # source='~jp_duel_forfeit.webp'
        ),
    )
)
# 放弃对决, the right button of the dialog 是否放弃对决？
DUEL_FORFEIT_CONFIRM = Asset(
    path=_path_, name='DUEL_FORFEIT_CONFIRM',
    button=(765, 447, 990, 477),
    template=lambda: (
        Template(
            area=(852, 452, 924, 471), color=(118, 120, 120)
            # source='~k12_pause.webp'
        ),
        Template(
            lang='jp', area=(812, 448, 962, 474), color=(101, 103, 101)
            # source='~jp_duel_forfeit.webp'
        ),
    )
)
# Card 奇波对决中心 of the 委托 tab 星协集会
DUEL_GOTO_CENTER = Asset(
    path=_path_, name='DUEL_GOTO_CENTER',
    template=lambda: (
        Template(
            area=(830, 142, 948, 162), color=(214, 217, 210)
            # source='~c01_star.webp'
        ),
    )
)
# 推荐训练家 of the card of 地区挑战, opens the duel map with the next duelist to beat
DUEL_GOTO_MAP = Asset(
    path=_path_, name='DUEL_GOTO_MAP',
    button=(700, 200, 1190, 590),
    template=lambda: (
        Template(
            area=(1071, 565, 1189, 588), color=(173, 187, 213)
            # source='~c02_center.webp'
        ),
    )
)
# Title 奇波对决 with its compass icon of the duel map (the map shows through it, luma only; the big map has the same icon with 冒险地图)
DUEL_MAP_CHECK = Asset(
    path=_path_, name='DUEL_MAP_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(41, 24, 162, 50), color=(97, 130, 139)
            # source='~c03_map.webp'
        ),
        Template(
            frame=2, area=(41, 24, 162, 50), color=(182, 188, 168)
            # source='~d2_now4.webp'
        ),
    )
)
# Green check right of the level of a duelist of the duel map list, the duelist is beaten
DUEL_MAP_WON = Asset(
    path=_path_, name='DUEL_MAP_WON',
    search=(200, 105, 285, 420),
    template=lambda: (
        Template(
            area=(252, 121, 276, 139), color=(188, 184, 165)
            # source='~c03_map.webp'
        ),
    )
)
# Pause II at the top right of a duel, opens the dialog 放弃对决
DUEL_PAUSE = Asset(
    path=_path_, name='DUEL_PAUSE',
    button=(1230, 18, 1270, 58),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1236, 22, 1264, 52), color=(96, 83, 94)
            # source='~k11_battle_full.webp'
        ),
    )
)
# Title 地区等级 of the region level panel of the duel map
DUEL_REGION_CHECK = Asset(
    path=_path_, name='DUEL_REGION_CHECK',
    template=lambda: (
        Template(
            area=(978, 57, 1075, 80), color=(185, 181, 176)
            # source='~d3_region.webp'
        ),
    )
)
# 领取, the yellow button of the region level panel once the level is reached (尚未达成 before)
DUEL_REGION_CLAIM = Asset(
    path=_path_, name='DUEL_REGION_CLAIM',
    template=lambda: (
        Template(
            area=(1003, 655, 1048, 676), color=(187, 160, 83)
            # source='~d3_region.webp'
        ),
    )
)
# Red dot on the region level emblem of the duel map (no duelist selected), a level reward to claim; the emblem opens 地区等级
DUEL_REGION_DOT = Asset(
    path=_path_, name='DUEL_REGION_DOT',
    button=(1150, 105, 1235, 195),
    template=lambda: (
        Template(
            area=(1223, 93, 1238, 108), color=(181, 127, 113)
            # source='~d3_map_closed.webp'
        ),
    )
)
# A bright diamond of the own bar of a duel, one per kibo card still in hand
DUEL_RESERVE = Asset(
    path=_path_, name='DUEL_RESERVE',
    search=(190, 50, 600, 90),
    template=lambda: (
        Template(
            area=(284, 58, 306, 80), color=(100, 137, 175)
            # source='~b02_now.webp'
        ),
    )
)
# A dim diamond of the own bar of a duel, one per kibo defeated
DUEL_RESERVE_DEAD = Asset(
    path=_path_, name='DUEL_RESERVE_DEAD',
    search=(190, 50, 600, 90),
    template=lambda: (
        Template(
            area=(497, 58, 519, 80), color=(85, 96, 121)
            # source='~b07_070.webp'
        ),
    )
)
# 重新挑战 of the defeat page, the same duel again without walking
DUEL_RETRY = Asset(
    path=_path_, name='DUEL_RETRY',
    template=lambda: (
        Template(
            area=(818, 568, 882, 585), color=(189, 162, 84)
            # source='~b05_result.webp'
        ),
    )
)
# The + of an empty slot of the duel team in the editor
DUEL_SLOT_EMPTY = Asset(
    path=_path_, name='DUEL_SLOT_EMPTY',
    search=(715, 150, 1262, 585),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1039, 460, 1076, 498), color=(188, 187, 206)
            # source='~k02_editor.webp'
        ),
    )
)
# 开始对决, the yellow button of the prep page once the team has 8 kibo (编成8只奇波开启对决 before)
DUEL_START = Asset(
    path=_path_, name='DUEL_START',
    button=(505, 664, 782, 698),
    template=lambda: (
        Template(
            area=(606, 668, 680, 691), color=(213, 183, 95)
            # source='~k08_saved.webp'
        ),
        Template(
            lang='jp', area=(598, 666, 684, 692), color=(218, 189, 98)
            # source='~jp_duel_start.webp'
        ),
    )
)
# Duel prep bottom button text 编成8只奇波开启对决 when squad has < 8 kibo
DUEL_TEAM_SHORT = Asset(
    path=_path_, name='DUEL_TEAM_SHORT',
    search=(480, 660, 800, 700),
    template=lambda: (
        Template(
            area=(578, 671, 706, 690), color=(154, 178, 214)
            # source='~prep_team_short.webp'
        ),
        Template(
            lang='jp', area=(506, 670, 774, 694), color=(158, 181, 215)
            # source='~jp_duel_prep.webp'
        ),
    )
)
# DUEL VICTORY, the result page of a won duel
DUEL_VICTORY = Asset(
    path=_path_, name='DUEL_VICTORY',
    template=lambda: (
        Template(
            area=(820, 55, 1125, 100), color=(130, 137, 125)
            # source='~b08_now.webp'
        ),
    )
)
# 退出挑战 of the victory page, back to the world
DUEL_VICTORY_EXIT = Asset(
    path=_path_, name='DUEL_VICTORY_EXIT',
    template=lambda: (
        Template(
            area=(1088, 660, 1146, 678), color=(109, 110, 112)
            # source='~b08_now.webp'
        ),
    )
)
