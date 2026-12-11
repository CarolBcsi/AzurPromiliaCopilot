from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/login'

# Title page: the age rating badge at the bottom left, an opaque image
LOGIN_AGE_RATING = Asset(
    path=_path_, name='LOGIN_AGE_RATING',
    template=lambda: (
        Template(
            area=(50, 590, 110, 668), color=(241, 192, 117)
            # source='~4016a8a4eb7be1638db270a00f2f6a4f3dc7d93c2ef2f39c19aa7bc1f979b832.webp'
        ),
    )
)
# Title page: the start label over an animated bright scene
LOGIN_START = Asset(
    path=_path_, name='LOGIN_START',
    button=(540, 536, 740, 578),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(560, 545, 693, 568), color=(228, 235, 197)
            # source='~4016a8a4eb7be1638db270a00f2f6a4f3dc7d93c2ef2f39c19aa7bc1f979b832.webp'
        ),
        Template(
            lang='jp', area=(565, 539, 711, 574), color=(139, 166, 144)
            # source='~jp_title.webp'
        ),
    )
)
# 需要更新…的游戏资源: a game resource update before login, the size in the text moves its start
LOGIN_UPDATE_CHECK = Asset(
    path=_path_, name='LOGIN_UPDATE_CHECK',
    search=(240, 330, 1040, 400),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(515, 355, 580, 378), color=(185, 187, 189)
            # source='~resource_update.webp'
        ),
    )
)
# 确定 of the resource update dialog
LOGIN_UPDATE_CONFIRM = Asset(
    path=_path_, name='LOGIN_UPDATE_CONFIRM',
    search=(780, 430, 1020, 500),
    button=(792, 452, 998, 485),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(805, 457, 985, 481), color=(55, 59, 62)
            # source='~resource_update.webp'
        ),
    )
)
