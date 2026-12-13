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
