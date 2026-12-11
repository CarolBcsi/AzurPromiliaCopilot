from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/story/time'

# 取消 of the dialog 时间调整, leaves the time as it is
TIME_CANCEL = Asset(
    path=_path_, name='TIME_CANCEL',
    button=(414, 491, 623, 527),
    template=lambda: (
        Template(
            area=(494, 494, 542, 524), color=(86, 87, 89)
            # source='~menu_sun_icon_2.webp'
        ),
        Template(
            lang='jp', area=(470, 495, 566, 522), color=(80, 81, 84)
            # source='~page_time.webp'
        ),
    )
)
# 左右拖动调整时间, the hint at the top of the dialog 时间调整 (the sun of the main menu)
TIME_CHECK = Asset(
    path=_path_, name='TIME_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(586, 163, 690, 182), color=(46, 49, 46)
            # source='~menu_sun_icon_2.webp'
        ),
        Template(
            lang='jp', area=(550, 164, 724, 182), color=(55, 71, 59)
            # source='~page_time.webp'
        ),
    )
)
# 确定 of the dialog 时间调整, sets the time chosen on the timeline
TIME_CONFIRM = Asset(
    path=_path_, name='TIME_CONFIRM',
    button=(644, 491, 854, 527),
    template=lambda: (
        Template(
            area=(722, 492, 776, 525), color=(225, 194, 101)
            # source='~menu_sun_icon_2.webp'
        ),
        Template(
            lang='jp', area=(726, 494, 772, 521), color=(212, 182, 94)
            # source='~page_time.webp'
        ),
    )
)
