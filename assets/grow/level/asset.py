from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/grow/level'

# Level-up panel: the - of an item cell with items selected
CELL_MINUS = Asset(
    path=_path_, name='CELL_MINUS',
    search=(816, 452, 1245, 492),
    template=lambda: (
        Template(
            area=(826, 459, 850, 482), color=(205, 199, 178)
            # source='~s06_put_all.webp'
        ),
    )
)
# Level-up panel of a character at its cap: 星识等级30可继续升级, no items
LEVEL_CAPPED = Asset(
    path=_path_, name='LEVEL_CAPPED',
    template=lambda: (
        Template(
            area=(938, 477, 1050, 497), color=(116, 125, 129)
            # source='~s46_capped_panel.webp'
        ),
    )
)
# Level-up panel 升级 of a character: the title at the top left
LEVEL_CHECK = Asset(
    path=_path_, name='LEVEL_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(76, 27, 121, 52), color=(184, 161, 143)
            # source='~s03_levelup_panel.webp'
        ),
        Template(
            frame=2, area=(76, 27, 121, 52), color=(108, 139, 140)
            # source='~s46_capped_panel.webp'
        ),
        Template(
            lang='jp', area=(78, 25, 176, 52), color=(83, 120, 123)
            # source='~055_level_panel2.webp'
        ),
    )
)
# Level-up panel: the text 升级 on the yellow button
LEVEL_CONFIRM = Asset(
    path=_path_, name='LEVEL_CONFIRM',
    button=(990, 622, 1212, 662),
    template=lambda: (
        Template(
            area=(1072, 629, 1128, 653), color=(207, 177, 91)
            # source='~s03_levelup_panel.webp'
        ),
        Template(
            lang='jp', area=(1032, 625, 1165, 655), color=(223, 191, 99)
            # source='~jp_level.webp'
        ),
    )
)
# LEVEL UP after a level-up of a character or a 灵子: 属性提升, closed by a tap
LEVEL_UP_POPUP = Asset(
    path=_path_, name='LEVEL_UP_POPUP',
    template=lambda: (
        Template(
            area=(606, 301, 674, 320), color=(193, 191, 190)
            # source='~s10_lvup_d.webp'
        ),
        Template(
            lang='jp', area=(589, 296, 692, 322), color=(208, 208, 209)
            # source='~jp_lvpop.webp'
        ),
    )
)
