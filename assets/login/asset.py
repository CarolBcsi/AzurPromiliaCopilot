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
# A download of the resource update failed: 部分文件下载失败 / 一部ファイルのダウンロードに失敗しました, 重试 / 再試行
LOGIN_DOWNLOAD_FAILED = Asset(
    path=_path_, name='LOGIN_DOWNLOAD_FAILED',
    search=(240, 330, 1040, 400),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            lang='jp', area=(575, 355, 741, 378), color=(208, 209, 210)
            # source='~jp_login_dl_fail.webp'
        ),
    )
)
# 重试 / 再試行 of the download failure dialog
LOGIN_DOWNLOAD_RETRY = Asset(
    path=_path_, name='LOGIN_DOWNLOAD_RETRY',
    search=(780, 430, 1020, 500),
    button=(792, 452, 998, 485),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            lang='jp', area=(805, 457, 985, 481), color=(58, 61, 65)
            # source='~jp_login_dl_fail.webp'
        ),
    )
)
# Title page: the start label over an animated bright scene. CN: its light glyph, 0.80 to 0.92 on 11 title pages (luma
# 0.51 to 0.83, none reached 0.85: the start was tapped after the wait for a title without a label), 0.69 at most on
# 19,000 other pictures. JP: its white letters only, 0.79 to 0.96 on 41 pictures of
# the film, with the film behind them 0.51 to 0.93
LOGIN_START = Asset(
    path=_path_, name='LOGIN_START',
    button=(540, 536, 740, 578),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(560, 545, 693, 568), color=(228, 235, 197), match=Template.match_template_glyph, similarity=0.75
            # source='~4016a8a4eb7be1638db270a00f2f6a4f3dc7d93c2ef2f39c19aa7bc1f979b832.webp'
        ),
        Template(
            lang='jp', area=(565, 539, 711, 574), color=(139, 166, 144), match=Template.match_template_white, similarity=0.78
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
        Template(
            lang='jp', area=(464, 355, 616, 378), color=(214, 214, 215)
            # source='~jp_login_update.webp'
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
        Template(
            lang='jp', area=(805, 457, 985, 481), color=(55, 58, 62)
            # source='~jp_login_update.webp'
        ),
    )
)
