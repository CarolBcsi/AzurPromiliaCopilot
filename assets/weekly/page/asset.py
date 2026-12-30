from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/weekly/page'

# Weekly remnant catalog: the title 往厄残影
WEEKLY_CHECK = Asset(
    path=_path_, name='WEEKLY_CHECK',
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(76, 29, 162, 50), color=(119, 122, 153)
            # source='~weekly_darkflame_i.webp'
        ),
        Template(
            lang='jp', area=(71, 23, 188, 54), color=(92, 96, 147)
            # source='~page_weekly_remnant.webp'
        ),
    )
)
