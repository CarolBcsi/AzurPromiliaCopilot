from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/particle'

# 选择使用的原料, title of the material picker of a production card
PICKER_CHECK = Asset(
    path=_path_, name='PICKER_CHECK',
    template=lambda: (
        Template(
            lang='cn', area=(180, 150, 312, 174), color=(174, 174, 174)
            # source='~p12_input_pick.webp'
        ),
        Template(
            lang='jp', area=(180, 151, 349, 173), color=(165, 165, 163)
            # source='~l5_picker.webp'
        ),
    )
)
# X of the material picker
PICKER_CLOSE = Asset(
    path=_path_, name='PICKER_CLOSE',
    template=lambda: (
        Template(
            area=(1141, 133, 1169, 161), color=(90, 90, 94)
            # source='~p12_input_pick.webp'
        ),
    )
)
