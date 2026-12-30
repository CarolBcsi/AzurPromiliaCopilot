from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/combat/page'

# Commission hub: the title 委托 at the top left
COMMISSION_CHECK = Asset(
    path=_path_, name='COMMISSION_CHECK',
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(75, 26, 124, 54), color=(99, 103, 101)
            # source='~commission_resources_ready.webp'
        ),
        Template(
            lang='jp', area=(71, 22, 125, 56), color=(106, 110, 103)
            # source='~page_commission_star.webp'
        ),
    )
)
# Commission hub, tab 星协集会: label of the 日渡尘影 card
COMMISSION_GOTO_ABYSS = Asset(
    path=_path_, name='COMMISSION_GOTO_ABYSS',
    button=(965, 300, 1195, 560),
    template=lambda: (
        Template(
            area=(1100, 336, 1190, 372), color=(223, 220, 214)
            # source='~a02_star_tab.webp'
        ),
        Template(
            lang='jp', area=(1077, 322, 1197, 383), color=(217, 214, 208)
            # source='~page_commission_star.webp'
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
        Template(
            lang='jp', area=(792, 515, 887, 555), color=(209, 210, 210)
            # source='~page_commission_star.webp'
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
        Template(
            lang='jp', area=(843, 466, 968, 494), color=(221, 216, 209)
            # source='~jp_commission_hub.webp'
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
        Template(
            lang='jp', area=(1038, 376, 1153, 427), color=(224, 223, 218)
            # source='~page_commission.webp'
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
        Template(
            lang='jp', area=(459, 676, 553, 696), color=(88, 91, 94)
            # source='~page_commission.webp'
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
        Template(
            lang='jp', area=(705, 669, 811, 700), color=(107, 109, 111)
            # source='~page_commission_star.webp'
        ),
    )
)
