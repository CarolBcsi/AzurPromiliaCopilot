from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/kibo/plate'

# The round icon right of 「Lv.N」 on the name plate of a wild kibo (white card glyph in a cyan ring), world HUD and star-link mode
KIBO_PLATE_ICON = Asset(
    path=_path_, name='KIBO_PLATE_ICON',
    similarity=0.7,
    template=lambda: (
        Template(
            area=(509, 332, 525, 348), color=(68, 89, 82)
            # source='~plate_night.webp'
        ),
        Template(
            frame=2, area=(762, 373, 778, 389), color=(88, 129, 157)
            # source='~plate_sky.webp'
        ),
        Template(
            frame=3, area=(447, 321, 463, 337), color=(98, 104, 86)
            # source='~plate_grass.webp'
        ),
        Template(
            frame=4, area=(414, 318, 430, 334), color=(89, 124, 148)
            # source='~plate_day.webp'
        ),
        Template(
            frame=5, area=(614, 190, 630, 206), color=(183, 166, 192)
            # source='~kf_plate_pink.webp'
        ),
    )
)
