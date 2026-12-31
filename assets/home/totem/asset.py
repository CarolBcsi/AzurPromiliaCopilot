from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/home/totem'

# Totem dialog: 取消
TOTEM_CANCEL = Asset(
    path=_path_, name='TOTEM_CANCEL',
    button=(652, 524, 850, 562),
    template=lambda: (
        Template(
            area=(738, 532, 776, 554), color=(115, 115, 117)
            # source='~162005_totem_upgrade.webp'
        ),
        Template(
            lang='jp', area=(711, 532, 803, 554), color=(93, 94, 95)
            # source='~l16_totem.webp'
        ),
    )
)
# Icon of the interaction 升级 of a totem, the same in every language
TOTEM_ROW = Asset(
    path=_path_, name='TOTEM_ROW',
    search=(738, 110, 775, 620),
    template=lambda: (
        Template(
            area=(744, 327, 769, 351), color=(200, 207, 220)
            # source='~l15_totem.webp'
        ),
    )
)
# Totem dialog: 升级
TOTEM_UPGRADE = Asset(
    path=_path_, name='TOTEM_UPGRADE',
    button=(870, 524, 1118, 562),
    template=lambda: (
        Template(
            area=(1058, 532, 1102, 554), color=(120, 120, 122)
            # source='~162005_totem_upgrade.webp'
        ),
        Template(
            lang='jp', area=(993, 532, 1109, 554), color=(89, 89, 91)
            # source='~l16_totem.webp'
        ),
    )
)
