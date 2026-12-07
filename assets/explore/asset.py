from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/explore'

# 探索度 sub-region panel fixed category header (奇波解谜 / 探索挑战)
EXPLORE_PANEL_CHECK = Asset(
    path=_path_, name='EXPLORE_PANEL_CHECK',
    search=(795, 200, 1000, 245),
    template=lambda: (
        Template(
            area=(808, 212, 986, 233), color=(222, 219, 210)
            # source='~c1_explore.webp'
        ),
    )
)
# 挑战目标 top-left HUD header during an active open-world challenge
MG_CHALLENGE_CHECK = Asset(
    path=_path_, name='MG_CHALLENGE_CHECK',
    search=(16, 86, 120, 128),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(26, 96, 102, 118), color=(125, 155, 173)
            # source='~T19_pl12036_2_ui.webp'
        ),
    )
)
# Top-left exit button inside an active open-world minigame HUD
MG_EXIT = Asset(
    path=_path_, name='MG_EXIT',
    search=(16, 16, 68, 68),
    button=(20, 22, 64, 66),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(26, 26, 58, 58), color=(133, 171, 199)
            # source='~T19_pl12036_2_ui.webp'
        ),
    )
)
# 重新挑战 top-left HUD button during an active open-world challenge
MG_RESTART = Asset(
    path=_path_, name='MG_RESTART',
    search=(16, 182, 130, 224),
    button=(20, 186, 126, 218),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(27, 192, 117, 214), color=(103, 164, 182)
            # source='~T19_pl12036_2_ui.webp'
        ),
    )
)
