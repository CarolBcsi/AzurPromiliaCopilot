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
    )
)
