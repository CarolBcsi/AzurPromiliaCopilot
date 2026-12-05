from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/map/control'

# Flying mount HUD: descend button (white winged down arrow, exclusive to active flight)
FLY_DOWN = Asset(
    path=_path_, name='FLY_DOWN',
    search=(1108, 457, 1190, 510),
    match=Template.match_template_luma,
    similarity=0.75,
    template=lambda: (
        Template(
            area=(1116, 465, 1182, 502), color=(157, 154, 144)
            # source='~04_triple_jump_air1.webp'
        ),
    )
)
# Flying mount HUD: ascend button (white winged up arrow)
FLY_UP = Asset(
    path=_path_, name='FLY_UP',
    search=(1030, 385, 1112, 437),
    match=Template.match_template_luma,
    similarity=0.75,
    template=lambda: (
        Template(
            area=(1038, 393, 1104, 429), color=(153, 150, 142)
            # source='~04_triple_jump_air1.webp'
        ),
    )
)
# Mount HUD: sprint/dash button ready (horse icon visible, not on numeric cooldown)
MOUNT_DASH = Asset(
    path=_path_, name='MOUNT_DASH',
    search=(989, 626, 1066, 692),
    match=Template.match_template_luma,
    similarity=0.68,
    template=lambda: (
        Template(
            area=(995, 632, 1060, 686), color=(79, 122, 145)
            # source='~cal_03_climb2.webp'
        ),
    )
)
