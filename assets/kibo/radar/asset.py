from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/kibo/radar'

# A wild kibo on the minimap of the world HUD, a white kibo head (tex_areamap_icon_field_pet), matched by its white glyph only
RADAR_KIBO = Asset(
    path=_path_, name='RADAR_KIBO',
    search=(55, 37, 210, 192),
    similarity=0.7,
    template=lambda: (
        Template(
            area=(136, 130, 153, 150), color=(149, 172, 153)
            # source='~00_start.webp'
        ),
    )
)
