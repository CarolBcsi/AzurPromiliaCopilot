from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/combat/objective'

# 星结合击, the kibo's joint attack button above the skills once the stance gauge reaches a joint point
FIGHT_JOINT = Asset(
    path=_path_, name='FIGHT_JOINT',
    search=(840, 330, 920, 410),
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(864, 354, 896, 386), color=(214, 192, 152)
            # source='~jc_4.webp'
        ),
    )
)
# The icon of a dungeon's interaction row (下一阶段 of a 传送阵, 结束教程 at the end of a lesson)
INTERACT_DUNGEON_ROW = Asset(
    path=_path_, name='INTERACT_DUNGEON_ROW',
    search=(730, 110, 790, 620),
    button=(746, 348, 980, 381),
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(746, 356, 768, 378), color=(173, 186, 207)
            # source='~micro_0.webp'
        ),
    )
)
# 挑战目标, the title over the goal lines of a dungeon HUD (matched white, the scene behind it changes)
OBJECTIVE_CHECK = Asset(
    path=_path_, name='OBJECTIVE_CHECK',
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(27, 86, 96, 103), color=(116, 121, 116)
            # source='~w_1.webp'
        ),
        Template(
            lang='jp', area=(27, 86, 96, 103), color=(139, 144, 138)
            # source='~jp_objective_switch.webp'
        ),
    )
)
