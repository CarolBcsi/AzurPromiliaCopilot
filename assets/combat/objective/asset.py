from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/combat/objective'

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
