from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/base/popup'

# Reward popup: the hint text, click the blank area below to close
GET_REWARD = Asset(
    path=_path_, name='GET_REWARD',
    button=(480, 620, 800, 690),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(569, 577, 710, 591), color=(127, 126, 123)
            # source='~7e4427c730e2c285a7bbd6a0c51edb39010d32d72b80d5bf20b1d4a156fc5ef8.webp'
        ),
    )
)
