from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/training'

# Return arrow of the training page, a dark arrow with a dotted line and a sparkle, not MENU_BACK
TRAINING_BACK = Asset(
    path=_path_, name='TRAINING_BACK',
    button=(1216, 18, 1257, 58),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1221, 23, 1251, 52), color=(202, 199, 193)
            # source='~a28_training.webp'
        ),
    )
)
# Title 入门训练 of the training page (委托 > 地区委托 > 入门训练)
TRAINING_CHECK = Asset(
    path=_path_, name='TRAINING_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(72, 28, 163, 51), color=(196, 190, 189)
            # source='~a28_training.webp'
        ),
        Template(
            lang='jp', area=(73, 22, 168, 55), color=(200, 192, 192)
            # source='~jp_training.webp'
        ),
    )
)
# 入门训练, the card at the bottom left of 地区委托
TRAINING_GOTO = Asset(
    path=_path_, name='TRAINING_GOTO',
    button=(60, 510, 180, 615),
    template=lambda: (
        Template(
            area=(86, 586, 158, 603), color=(200, 202, 197)
            # source='~g17_comm2.webp'
        ),
    )
)
