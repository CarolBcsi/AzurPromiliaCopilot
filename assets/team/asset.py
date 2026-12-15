from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/team'

# slot number 1 on the corner of a card of 快捷编队 (the corner is pasted at the first card's place before the match)
BADGE_1 = Asset(
    path=_path_, name='BADGE_1',
    match=Template.match_template_luma,
    similarity=0.7,
    template=lambda: (
        Template(
            area=(108, 282, 120, 296), color=(117, 109, 107)
            # source='~badge_1.webp'
        ),
    )
)
# slot number 2 on the corner of a card
BADGE_2 = Asset(
    path=_path_, name='BADGE_2',
    match=Template.match_template_luma,
    similarity=0.7,
    template=lambda: (
        Template(
            area=(108, 282, 120, 296), color=(125, 125, 127)
            # source='~badge_2.webp'
        ),
    )
)
# slot number 3 on the corner of a card
BADGE_3 = Asset(
    path=_path_, name='BADGE_3',
    match=Template.match_template_luma,
    similarity=0.7,
    template=lambda: (
        Template(
            area=(108, 282, 120, 296), color=(133, 133, 132)
            # source='~badge_3.webp'
        ),
    )
)
# 奇波小屋 label of the kibo list of 快捷编队 (the number after it changes)
KIBO_PICK_CHECK = Asset(
    path=_path_, name='KIBO_PICK_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(610, 293, 672, 312), color=(140, 141, 140)
            # source='~q3_kibo_tap.webp'
        ),
    )
)
# 显示名字 switch off
NAME_TOGGLE_OFF = Asset(
    path=_path_, name='NAME_TOGGLE_OFF',
    button=(440, 668, 495, 696),
    template=lambda: (
        Template(
            area=(440, 670, 495, 694), color=(192, 192, 192)
            # source='~t3_quick_team.webp'
        ),
    )
)
# 显示名字 switch on
NAME_TOGGLE_ON = Asset(
    path=_path_, name='NAME_TOGGLE_ON',
    button=(440, 668, 495, 696),
    template=lambda: (
        Template(
            area=(440, 670, 495, 694), color=(239, 229, 201)
            # source='~q1_names.webp'
        ),
    )
)
# 快速编队 button at the bottom right of the 编队 page
QUICK_TEAM_BUTTON = Asset(
    path=_path_, name='QUICK_TEAM_BUTTON',
    button=(1018, 634, 1230, 674),
    template=lambda: (
        Template(
            area=(1075, 643, 1175, 667), color=(92, 94, 96)
            # source='~team_page.webp'
        ),
    )
)
# 快速编队 of a squad that is not the active one (the active squad has it alone at the right)
QUICK_TEAM_BUTTON_2 = Asset(
    path=_path_, name='QUICK_TEAM_BUTTON_2',
    button=(786, 634, 1000, 674),
    template=lambda: (
        Template(
            area=(856, 643, 930, 667), color=(108, 108, 111)
            # source='~p1_preset2.webp'
        ),
    )
)
# 快捷编队 title
QUICK_TEAM_CHECK = Asset(
    path=_path_, name='QUICK_TEAM_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(78, 28, 162, 52), color=(160, 168, 172)
            # source='~t3_quick_team.webp'
        ),
    )
)
# the X of 快捷编队, leaves without saving (the scene behind it changes, so only its shape counts)
QUICK_TEAM_CLOSE = Asset(
    path=_path_, name='QUICK_TEAM_CLOSE',
    button=(1216, 18, 1260, 58),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1220, 20, 1256, 56), color=(108, 130, 144)
            # source='~t3_quick_team.webp'
        ),
    )
)
# 确认编队, the only button that saves
QUICK_TEAM_CONFIRM = Asset(
    path=_path_, name='QUICK_TEAM_CONFIRM',
    button=(1000, 660, 1212, 698),
    template=lambda: (
        Template(
            area=(1062, 668, 1148, 692), color=(96, 97, 100)
            # source='~t3_quick_team.webp'
        ),
    )
)
# 启用编队, only a squad that is not the active one has it
SQUAD_ACTIVATE = Asset(
    path=_path_, name='SQUAD_ACTIVATE',
    button=(1018, 634, 1232, 674),
    template=lambda: (
        Template(
            area=(1090, 643, 1160, 667), color=(206, 177, 92)
            # source='~p1_preset2.webp'
        ),
    )
)
# the list icon next to the squad name, opens 预设编队
SQUAD_LIST_BUTTON = Asset(
    path=_path_, name='SQUAD_LIST_BUTTON',
    button=(1135, 20, 1175, 58),
    template=lambda: (
        Template(
            area=(1137, 22, 1173, 56), color=(105, 127, 145)
            # source='~team_page.webp'
        ),
    )
)
# 预设编队 label of the squad list
SQUAD_LIST_CHECK = Asset(
    path=_path_, name='SQUAD_LIST_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(32, 92, 90, 110), color=(198, 202, 204)
            # source='~t1_squad_list.webp'
        ),
    )
)
# yellow tick on the row of 预设编队 of the squad on show (only that row has it, the others are grey)
SQUAD_SHOWN_MARK = Asset(
    path=_path_, name='SQUAD_SHOWN_MARK',
    search=(485, 115, 530, 625),
    match=Template.match_template_color,
    template=lambda: (
        Template(
            area=(498, 132, 516, 150), color=(228, 199, 121)
            # source='~r1_list.webp'
        ),
    )
)
