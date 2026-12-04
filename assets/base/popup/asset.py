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
# 确定 of the input box of Android over the game (the number keyboard): a box left open is closed with BACK
IME_CHECK = Asset(
    path=_path_, name='IME_CHECK',
    template=lambda: (
        Template(
            area=(1148, 258, 1205, 287), color=(189, 189, 189)
            # source='~ime_number.webp'
        ),
    )
)
# 取消 of the confirm dialog 提示, the left one of its two buttons
POPUP_CANCEL = Asset(
    path=_path_, name='POPUP_CANCEL',
    search=(520, 380, 760, 560),
    button=(545, 447, 725, 477),
    template=lambda: (
        Template(
            area=(621, 450, 660, 473), color=(110, 110, 112)
            # source='~after_camera_back.webp'
        ),
    )
)
# 确认 of the confirm dialog 提示, the right one of its two buttons
POPUP_CONFIRM = Asset(
    path=_path_, name='POPUP_CONFIRM',
    search=(740, 380, 1020, 560),
    button=(765, 447, 990, 477),
    template=lambda: (
        Template(
            area=(869, 450, 909, 473), color=(101, 102, 103)
            # source='~after_camera_back.webp'
        ),
    )
)
# 星愿家私, the furniture shop of the homestead that sells for premium currency: never stay on it
PREMIUM_FURNITURE_CHECK = Asset(
    path=_path_, name='PREMIUM_FURNITURE_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(78, 28, 162, 52), color=(193, 183, 181)
            # source='~home_edit_btn2_0.webp'
        ),
    )
)
