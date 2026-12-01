from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/dungeon/page'

# Daily commission catalog: the title 日常委托
DAILY_CHECK = Asset(
    path=_path_, name='DAILY_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(75, 25, 167, 54), color=(203, 203, 201)
            # source='~daily_resource_catalog_ready.webp'
        ),
    )
)
