from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/explore/marker_lower'

# PL10164 tent with a downward floor arrow and green completion tick
MG_MARKER_LOWER_TICK = Asset(
    path=_path_, name='MG_MARKER_LOWER_TICK',
    search=(80, 90, 114, 139),
    match=Template.match_template_luma,
    similarity=0.91,
    template=lambda: (
        Template(
            area=(88, 103, 105, 124), color=(137, 151, 115)
            # source='~marker_lower_10164_masked.webp'
        ),
    )
)
