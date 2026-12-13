from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/explore/totem'

MG_TOTEM_CHECK = Asset(
    path=_path_, name='MG_TOTEM_CHECK',
    search=(24, 8, 90, 78),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(38, 20, 75, 60), color=(83, 86, 84)
            # source='~stack_hud_masked.webp'
        ),
    )
)
MG_TOTEM_END = Asset(
    path=_path_, name='MG_TOTEM_END',
    search=(359, 435, 484, 494),
    button=(362, 446, 481, 476),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(380, 445, 463, 477), color=(94, 94, 96)
            # source='~stack_pause_masked.webp'
        ),
        Template(
            lang='jp', area=(356, 446, 490, 478), search=(344, 434, 502, 490), color=(83, 83, 85)
            # source='~jp_mg_pause.webp'
        ),
    )
)
MG_TOTEM_PAUSED = Asset(
    path=_path_, name='MG_TOTEM_PAUSED',
    search=(580, 328, 701, 378),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(595, 342, 682, 364), color=(201, 202, 204)
            # source='~stack_pause_masked.webp'
        ),
        Template(
            lang='jp', area=(576, 340, 702, 366), search=(564, 328, 714, 378), color=(209, 210, 210)
            # source='~jp_mg_pause.webp'
        ),
    )
)
MG_TOTEM_PLACE = Asset(
    path=_path_, name='MG_TOTEM_PLACE',
    search=(990, 482, 1091, 584),
    button=(1017, 508, 1063, 551),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1004, 494, 1074, 568), color=(85, 95, 90)
            # source='~stack_hud_masked.webp'
        ),
    )
)
