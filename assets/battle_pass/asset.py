from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/battle_pass'

# Battle pass: the title 普罗米利亚游记 at the top left, on both tabs
BATTLE_PASS_CHECK = Asset(
    path=_path_, name='BATTLE_PASS_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(78, 29, 226, 51), color=(128, 138, 161)
            # source='~R2_pass_open.webp'
        ),
    )
)
# Battle pass: the button 一键领取, shown only when something can be claimed
CLAIM_ALL = Asset(
    path=_path_, name='CLAIM_ALL',
    button=(1014, 552, 1244, 598),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1087, 565, 1166, 584), color=(144, 152, 165)
            # source='~R2_pass_open.webp'
        ),
    )
)
# Battle pass level up popup 游记等级提升, closed by clicking anywhere
LEVEL_UP = Asset(
    path=_path_, name='LEVEL_UP',
    button=(540, 580, 740, 640),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(580, 428, 702, 448), color=(156, 175, 207)
            # source='~R2_pass_claimed_tasks.webp'
        ),
    )
)
# Main menu: the label 游记 of the battle pass entry
MENU_GOTO_BATTLE_PASS = Asset(
    path=_path_, name='MENU_GOTO_BATTLE_PASS',
    button=(940, 18, 984, 76),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(946, 59, 976, 75), color=(73, 76, 77)
            # source='~hud_tl_spiral_open.webp'
        ),
    )
)
# Battle pass season cover, shown on the first visit of a season: the button 开启本期游记
SEASON_START = Asset(
    path=_path_, name='SEASON_START',
    button=(960, 570, 1150, 615),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(996, 578, 1118, 602), color=(135, 162, 190)
            # source='~R2_pass_ready.webp'
        ),
    )
)
# Battle pass: bottom tab 奖励 selected (white text on the blue pill); click to select it
TAB_REWARD_ON = Asset(
    path=_path_, name='TAB_REWARD_ON',
    button=(440, 676, 590, 712),
    template=lambda: (
        Template(
            area=(500, 683, 537, 703), color=(158, 181, 205)
            # source='~menu_battle_pass.webp'
        ),
    )
)
# Battle pass: bottom tab 任务 selected (white text on the blue pill); click to select it
TAB_TASK_ON = Asset(
    path=_path_, name='TAB_TASK_ON',
    button=(720, 676, 870, 712),
    template=lambda: (
        Template(
            area=(776, 683, 813, 703), color=(149, 174, 200)
            # source='~R2_pass_open.webp'
        ),
    )
)
# Battle pass tasks: side tab 日常任务 selected (white text on dark blue); click to select it
TASK_DAILY_ON = Asset(
    path=_path_, name='TASK_DAILY_ON',
    button=(64, 345, 192, 420),
    template=lambda: (
        Template(
            area=(89, 371, 168, 392), color=(157, 177, 204)
            # source='~battle_pass_tasks.webp'
        ),
    )
)
# Battle pass tasks: side tab 本期任务 selected; click to select it
TASK_SEASON_ON = Asset(
    path=_path_, name='TASK_SEASON_ON',
    button=(64, 520, 192, 595),
    template=lambda: (
        Template(
            area=(88, 537, 168, 557), color=(160, 179, 204)
            # source='~battle_pass_tasks_season.webp'
        ),
    )
)
# Battle pass tasks: side tab 周常任务 selected; click to select it
TASK_WEEKLY_ON = Asset(
    path=_path_, name='TASK_WEEKLY_ON',
    button=(64, 432, 192, 505),
    template=lambda: (
        Template(
            area=(88, 449, 168, 469), color=(160, 179, 204)
            # source='~R2_pass_open.webp'
        ),
    )
)
