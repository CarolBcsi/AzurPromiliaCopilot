from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/combat/page'

# Back arrow at the top right of the commission catalogs and of the setup page
COMMISSION_BACK = Asset(
    path=_path_, name='COMMISSION_BACK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1220, 20, 1255, 55), color=(226, 231, 229)
            # source='~daily_resource_catalog_ready.webp'
        ),
        Template(
            frame=2, area=(1220, 20, 1255, 55), color=(204, 207, 209)
            # source='~weekly_darkflame_i.webp'
        ),
        Template(
            frame=3, area=(1220, 20, 1255, 55), color=(77, 98, 94)
            # source='~daily_silver_setup.webp'
        ),
        Template(
            frame=4, area=(1220, 20, 1255, 55), color=(133, 159, 186)
            # source='~crisis_catalog_1.webp'
        ),
    )
)
# Commission hub: the title 委托 at the top left
COMMISSION_CHECK = Asset(
    path=_path_, name='COMMISSION_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(75, 26, 124, 54), color=(99, 103, 101)
            # source='~commission_resources_ready.webp'
        ),
    )
)
# Commission hub, tab 星协集会: label of the 危机讨伐 card
COMMISSION_GOTO_CRISIS = Asset(
    path=_path_, name='COMMISSION_GOTO_CRISIS',
    button=(770, 250, 950, 580),
    template=lambda: (
        Template(
            area=(802, 525, 882, 551), color=(192, 194, 195)
            # source='~hub_star.webp'
        ),
    )
)
# Commission hub: label of the 日常委托 card
COMMISSION_GOTO_DAILY = Asset(
    path=_path_, name='COMMISSION_GOTO_DAILY',
    button=(830, 455, 960, 515),
    template=lambda: (
        Template(
            area=(850, 474, 918, 498), color=(202, 199, 192)
            # source='~commission_resources_ready.webp'
        ),
    )
)
# Commission hub: label of the 往厄残影 card
COMMISSION_GOTO_WEEKLY = Asset(
    path=_path_, name='COMMISSION_GOTO_WEEKLY',
    button=(1040, 380, 1150, 420),
    template=lambda: (
        Template(
            area=(1058, 386, 1130, 412), color=(199, 202, 197)
            # source='~commission_resources_ready.webp'
        ),
    )
)
# Commission hub: tab 地区委托 selected (white text on the dark pill)
COMMISSION_REGIONAL_ON = Asset(
    path=_path_, name='COMMISSION_REGIONAL_ON',
    button=(410, 668, 577, 706),
    template=lambda: (
        Template(
            area=(470, 677, 538, 697), color=(125, 127, 128)
            # source='~commission_resources_ready.webp'
        ),
    )
)
# Commission hub: tab 星协集会 selected (white text on the dark pill)
COMMISSION_STAR_ON = Asset(
    path=_path_, name='COMMISSION_STAR_ON',
    button=(676, 668, 843, 706),
    template=lambda: (
        Template(
            area=(737, 679, 803, 695), color=(142, 144, 145)
            # source='~hub_star.webp'
        ),
    )
)
