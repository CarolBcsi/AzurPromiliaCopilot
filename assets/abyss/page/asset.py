from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/abyss/page'

# 日渡尘影 mode page: 兑换商店 at the bottom right (lower on the stage list)
ABYSS_CHECK = Asset(
    path=_path_, name='ABYSS_CHECK',
    template=lambda: (
        Template(
            area=(1104, 596, 1189, 621), color=(94, 96, 95)
            # source='~a04_abyss_main.webp'
        ),
        Template(
            lang='jp', area=(1085, 638, 1207, 666), color=(77, 81, 84)
            # source='~jp_abyss.webp'
        ),
        Template(
            lang='jp', frame=2, area=(1083, 594, 1209, 621), color=(78, 81, 84)
            # source='~jp_abyss_mode.webp'
        ),
    )
)
# 日渡尘影 stage panel: 预设编队, opens the preset list
ABYSS_PRESET = Asset(
    path=_path_, name='ABYSS_PRESET',
    button=(710, 643, 878, 688),
    template=lambda: (
        Template(
            area=(748, 651, 838, 678), color=(107, 108, 110)
            # source='~a13_stage1.webp'
        ),
        Template(
            lang='jp', area=(717, 649, 871, 678), color=(92, 93, 95)
            # source='~jp_astage.webp'
        ),
    )
)
# Preset list over the stage panel: its title 预设编队
ABYSS_PRESET_CHECK = Asset(
    path=_path_, name='ABYSS_PRESET_CHECK',
    template=lambda: (
        Template(
            area=(29, 89, 93, 113), color=(187, 187, 183)
            # source='~a14_preset.webp'
        ),
    )
)
# Star milestones of a mode (奖励馈赠): the 晦影星沙 counter sits further right than on the other pages (no ? button)
ABYSS_REWARDS_CHECK = Asset(
    path=_path_, name='ABYSS_REWARDS_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1048, 22, 1072, 52), color=(64, 75, 90)
            # source='~a11_rewards.webp'
        ),
    )
)
# 日渡尘影 stage list: 奖励馈赠 under the cards, opens the star milestones
ABYSS_STAGES_CHECK = Asset(
    path=_path_, name='ABYSS_STAGES_CHECK',
    button=(726, 632, 962, 672),
    template=lambda: (
        Template(
            area=(830, 640, 912, 665), color=(96, 98, 97)
            # source='~a06_mode1.webp'
        ),
        Template(
            lang='jp', area=(829, 638, 913, 666), color=(98, 100, 98)
            # source='~jp_abyss.webp'
        ),
    )
)
# 日渡尘影 stage panel: 开始挑战
ABYSS_START = Asset(
    path=_path_, name='ABYSS_START',
    button=(896, 643, 1252, 688),
    template=lambda: (
        Template(
            area=(1028, 651, 1119, 678), color=(207, 178, 92)
            # source='~a13_stage1.webp'
        ),
        Template(
            lang='jp', area=(1027, 649, 1120, 679), color=(202, 174, 90)
            # source='~jp_astage.webp'
        ),
    )
)
# 日渡尘影 stage panel: a member slot without a character (silhouette and +), the three slots are 150 px apart
ABYSS_TEAM_EMPTY = Asset(
    path=_path_, name='ABYSS_TEAM_EMPTY',
    search=(740, 320, 1200, 390),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(775, 337, 809, 363), color=(162, 170, 187)
            # source='~a13_stage1.webp'
        ),
        Template(
            lang='jp', area=(774, 243, 812, 274), color=(145, 155, 175)
            # source='~jp_astage.webp'
        ),
    )
)
