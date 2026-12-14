from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/explore/totem_entry'

MG_MEADOW_ORNAMENT = Asset(
    path=_path_, name='MG_MEADOW_ORNAMENT',
    search=(1153, 185, 1174, 206),
    match=Template.match_template_luma,
    similarity=0.95,
    template=lambda: (
        Template(
            area=(1154, 186, 1173, 205), color=(40, 63, 69)
            # source='~meadow_icons_only_10219.webp'
        ),
    )
)
MG_MEADOW_TENT = Asset(
    path=_path_, name='MG_MEADOW_TENT',
    search=(475, 128, 1178, 390),
    match=Template.match_template_luma,
    similarity=0.95,
    template=lambda: (
        Template(
            area=(787, 186, 844, 244), color=(211, 157, 141)
            # source='~meadow_icons_only_10219.webp'
        ),
    )
)
