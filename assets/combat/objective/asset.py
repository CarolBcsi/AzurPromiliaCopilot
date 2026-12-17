from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/combat/objective'

# 下一阶段, the interaction row of a dungeon's 传送阵 (入门训练), in range of its middle
INTERACT_NEXT_STAGE = Asset(
    path=_path_, name='INTERACT_NEXT_STAGE',
    search=(730, 110, 1010, 620),
    button=(745, 348, 980, 381),
    template=lambda: (
        Template(
            area=(792, 356, 858, 375), color=(196, 204, 205)
            # source='~micro_0.webp'
        ),
    )
)
# 挑战目标, the title over the goal lines of a dungeon HUD (matched white, the scene behind it changes)
OBJECTIVE_CHECK = Asset(
    path=_path_, name='OBJECTIVE_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(27, 86, 96, 103), color=(116, 121, 116)
            # source='~w_1.webp'
        ),
    )
)
