from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/explore/chick'

CHICK_FLIGHT = Asset(
    path=_path_, name='CHICK_FLIGHT',
    search=(986, 485, 1064, 572),
    match=Template.match_template_luma_glyph,
    similarity=0.78,
    template=lambda: (
        Template(
            area=(994, 493, 1056, 564), color=(155, 176, 148)
            # source='~chick_hud_masked.webp'
        ),
    )
)
CHICK_SEED_LABEL = Asset(
    path=_path_, name='CHICK_SEED_LABEL',
    search=(21, 245, 114, 275),
    match=Template.match_template_luma,
    similarity=0.78,
    template=lambda: (
        Template(
            area=(26, 250, 109, 270), color=(82, 89, 86)
            # source='~chick_hud_masked.webp'
        ),
        Template(
            frame=2, area=(26, 250, 109, 270), color=(131, 135, 104)
            # source='~chick_sun_masked.webp'
        ),
        Template(
            lang='jp', area=(26, 250, 109, 270), color=(94, 107, 144)
            # source='~jp_chick_hud.webp'
        ),
    )
)
