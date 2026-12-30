from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/stroll'

STROLL_SCAN = Asset(
    path=_path_, name='STROLL_SCAN',
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(292, 40, 315, 61), color=(142, 159, 174)
            # source='~s1_end.webp'
        ),
    )
)
