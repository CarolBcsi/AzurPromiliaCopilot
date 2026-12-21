from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/home/fruit'

CROP_ERADICATE = Asset(
    path=_path_, name='CROP_ERADICATE',
    search=(960, 240, 1120, 380),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1018, 304, 1072, 325), color=(214, 219, 222)
            # source='~1221_0940_spot2_0.webp'
        ),
    )
)
FARM_ROW = Asset(
    path=_path_, name='FARM_ROW',
    search=(720, 290, 810, 430),
    button=(735, 350, 1020, 380),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(748, 354, 774, 378), color=(190, 199, 215)
            # source='~1221_1227_p_cleared2.webp'
        ),
    )
)
