from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/chest'

# World HUD: the indicator of a chest nearby, a chest in a dark disc with the distance below, anywhere on screen
CHEST_INDICATOR = Asset(
    path=_path_, name='CHEST_INDICATOR',
    search=(0, 0, 1280, 720),
    match=Template.match_template_luma,
    similarity=0.8,
    template=lambda: (
        Template(
            area=(205, 361, 240, 389), color=(72, 76, 79)
            # source='~c1_at_chest3b.webp'
        ),
    )
)
