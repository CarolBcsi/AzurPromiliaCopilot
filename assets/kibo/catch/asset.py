from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/kibo/catch'

# The showcase of a kibo just caught, the button 选择小屋 of the bottom row (一键放生 is left of it, never click there)
GET_PET_CHECK = Asset(
    path=_path_, name='GET_PET_CHECK',
    template=lambda: (
        Template(
            area=(589, 624, 674, 648), color=(199, 201, 196)
            # source='~get_pet.webp'
        ),
    )
)
# The showcase, 点击空白区域关闭 at the bottom
GET_PET_CLOSE = Asset(
    path=_path_, name='GET_PET_CLOSE',
    button=(560, 672, 720, 705),
    template=lambda: (
        Template(
            area=(583, 680, 690, 695), color=(176, 172, 160)
            # source='~get_pet.webp'
        ),
    )
)
# Star-link mode, the white card glyph of the throw button 长按瞄准, matched by its white shape. Hold it to aim, release to throw
STARLINK_CHECK = Asset(
    path=_path_, name='STARLINK_CHECK',
    search=(1018, 489, 1097, 571),
    button=(1040, 510, 1074, 545),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1038, 509, 1077, 551), color=(136, 133, 121)
            # source='~starlink_day.webp'
        ),
        Template(
            frame=2, area=(1038, 509, 1077, 551), color=(115, 117, 113)
            # source='~starlink_night.webp'
        ),
    )
)
# World HUD, the star-link button right of the skills, the selected 星结卡 with its count. Its picture is the selected card
STARLINK_ENTER = Asset(
    path=_path_, name='STARLINK_ENTER',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1182, 358, 1232, 406), color=(116, 125, 110)
            # source='~world_day.webp'
        ),
    )
)
# Star-link mode, the red X that leaves it. Hidden while the throw button is held
STARLINK_EXIT = Asset(
    path=_path_, name='STARLINK_EXIT',
    button=(1160, 356, 1200, 396),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1168, 364, 1191, 387), color=(154, 106, 82)
            # source='~starlink_day.webp'
        ),
        Template(
            frame=2, area=(1168, 364, 1191, 387), color=(127, 80, 53)
            # source='~starlink_night.webp'
        ),
    )
)
