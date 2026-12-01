from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/login'

# Title page: the age rating badge at the bottom left, an opaque image
LOGIN_AGE_RATING = Asset(
    path=_path_, name='LOGIN_AGE_RATING',
    template=lambda: (
        Template(
            area=(50, 590, 110, 668), color=(241, 192, 117)
            # source='~4016a8a4eb7be1638db270a00f2f6a4f3dc7d93c2ef2f39c19aa7bc1f979b832.webp'
        ),
    )
)
# Title page: the start label over an animated bright scene
LOGIN_START = Asset(
    path=_path_, name='LOGIN_START',
    button=(540, 536, 740, 578),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(560, 545, 693, 568), color=(228, 235, 197)
            # source='~4016a8a4eb7be1638db270a00f2f6a4f3dc7d93c2ef2f39c19aa7bc1f979b832.webp'
        ),
    )
)
