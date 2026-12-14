from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/explore/monument'

# Blue rune on the PL20385 tablet when seen from the southern stance
MG_TABLET_FRONT = Asset(
    path=_path_, name='MG_TABLET_FRONT',
    search=(549, 160, 718, 325),
    match=Template.match_template_luma,
    similarity=0.9,
    template=lambda: (
        Template(
            area=(590, 195, 676, 294), color=(42, 63, 91)
            # source='~mg_stone_20385_masked.webp'
        ),
    )
)
