from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/crisis/page'

# Crisis catalog: the title 危机讨伐
CRISIS_CHECK = Asset(
    path=_path_, name='CRISIS_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(75, 25, 167, 54), color=(204, 200, 194)
            # source='~crisis_herbs.webp'
        ),
        Template(
            frame=2, area=(75, 25, 167, 54), color=(204, 200, 194)
            # source='~crisis_catalog_1.webp'
        ),
        Template(
            lang='jp', area=(71, 21, 167, 55), color=(207, 203, 197)
            # source='~page_crisis.webp'
        ),
    )
)
# Crisis catalog: the thumbs-up of the level badge under the selected tier
CRISIS_TIER_SELECTED = Asset(
    path=_path_, name='CRISIS_TIER_SELECTED',
    search=(10, 80, 110, 620),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(30, 314, 47, 328), color=(150, 136, 137)
            # source='~crisis_catalog_1.webp'
        ),
    )
)
