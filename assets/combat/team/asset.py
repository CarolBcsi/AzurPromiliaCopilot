from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/combat/team'

# World HUD, the slot badge at the end of the HP bar, the member on the field is 1
ACTIVE_1 = Asset(
    path=_path_, name='ACTIVE_1',
    search=(752, 636, 794, 674),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(767, 648, 778, 661), color=(91, 89, 88)
            # source='~s1_switch1.webp'
        ),
    )
)
# World HUD, the slot badge at the end of the HP bar, the member on the field is 3
ACTIVE_3 = Asset(
    path=_path_, name='ACTIVE_3',
    search=(752, 636, 794, 674),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(767, 648, 778, 661), color=(107, 105, 105)
            # source='~s1_start.webp'
        ),
    )
)
# World HUD, the white 1 on the slot badge of a side portrait (a member not on the field)
SLOT_1 = Asset(
    path=_path_, name='SLOT_1',
    search=(1205, 172, 1252, 292),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1223, 190, 1232, 201), color=(91, 100, 109)
            # source='~s1_start.webp'
        ),
    )
)
# World HUD, the white 2 on the slot badge of a side portrait
SLOT_2 = Asset(
    path=_path_, name='SLOT_2',
    search=(1205, 172, 1252, 292),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1223, 190, 1232, 201), color=(101, 109, 118)
            # source='~s1_switch1.webp'
        ),
    )
)
# World HUD, the white 3 on the slot badge of a side portrait
SLOT_3 = Asset(
    path=_path_, name='SLOT_3',
    search=(1205, 172, 1252, 292),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1223, 261, 1232, 272), color=(97, 100, 106)
            # source='~s1_switch1.webp'
        ),
        Template(
            lang='jp', area=(1222, 260, 1231, 271), color=(85, 87, 99)
            # source='~kiboskill_5b_stage_hud_start.webp'
        ),
    )
)
