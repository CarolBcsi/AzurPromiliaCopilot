from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/combat/enemy'

# The letters of 「BATTLE」 when a fight begins, without the two T that are under a flash (tasks/combat/enemy.py)
BATTLE_BANNER = Asset(
    path=_path_, name='BATTLE_BANNER',
    template=lambda: (
        Template(
            area=(470, 336, 812, 390), color=(26, 26, 26)
            # source='~enemy_signs.webp'
        ),
    )
)
# What points at an enemy out of the picture, as it is at the bottom of the screen
ENEMY_POINTER = Asset(
    path=_path_, name='ENEMY_POINTER',
    template=lambda: (
        Template(
            area=(614, 550, 667, 603), color=(67, 67, 67)
            # source='~enemy_signs.webp'
        ),
    )
)
