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
