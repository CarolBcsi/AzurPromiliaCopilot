from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/abyss/stage'

# Stage list of a mode: the lock in the middle of a card not unlocked yet
ABYSS_STAGE_LOCK = Asset(
    path=_path_, name='ABYSS_STAGE_LOCK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(531, 406, 548, 428), color=(124, 127, 131)
            # source='~a06_mode1.webp'
        ),
    )
)
# Stage list of a mode: a star not earned, three of them above the name of a card
ABYSS_STAR_DARK = Asset(
    path=_path_, name='ABYSS_STAR_DARK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(212, 485, 232, 503), color=(111, 117, 125)
            # source='~a06_mode1.webp'
        ),
    )
)
