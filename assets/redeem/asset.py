from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/redeem'

# Gear of the main menu, opens the settings
MENU_GOTO_SETTINGS = Asset(
    path=_path_, name='MENU_GOTO_SETTINGS',
    button=(130, 90, 178, 126),
    match=Template.match_template_luma_glyph,
    similarity=0.8,
    template=lambda: (
        Template(
            area=(137, 95, 171, 120), color=(116, 125, 145)
            # source='~hud_tl_spiral_open.webp'
        ),
    )
)
# Title 兑换码 of the gift code dialog and of its result
REDEEM_CHECK = Asset(
    path=_path_, name='REDEEM_CHECK',
    template=lambda: (
        Template(
            area=(304, 266, 350, 285), color=(174, 179, 179)
            # source='~r04_dialog.webp'
        ),
        Template(
            lang='jp', area=(300, 262, 412, 288), color=(206, 208, 207)
            # source='~jp_redeem_dlg.webp'
        ),
    )
)
# 点击兑换 of the row 兑换码, first row of the tab 账户
REDEEM_ENTER = Asset(
    path=_path_, name='REDEEM_ENTER',
    search=(1040, 145, 1200, 205),
    button=(1047, 157, 1195, 191),
    template=lambda: (
        Template(
            area=(1086, 165, 1156, 183), color=(147, 160, 173)
            # source='~settings_tab5.webp'
        ),
        Template(
            lang='jp', area=(1040, 160, 1200, 188), color=(171, 179, 182)
            # source='~jp_acc_tab.webp'
        ),
    )
)
# Edit icon of the code field, click the field
REDEEM_INPUT = Asset(
    path=_path_, name='REDEEM_INPUT',
    button=(420, 330, 830, 358),
    template=lambda: (
        Template(
            area=(834, 331, 858, 357), color=(200, 200, 198)
            # source='~r04_dialog.webp'
        ),
    )
)
# Placeholder 请输入兑换码 of the empty code field
REDEEM_INPUT_EMPTY = Asset(
    path=_path_, name='REDEEM_INPUT_EMPTY',
    template=lambda: (
        Template(
            area=(592, 335, 691, 353), color=(191, 192, 191)
            # source='~r04_dialog.webp'
        ),
        Template(
            lang='jp', area=(500, 331, 778, 357), color=(204, 204, 202)
            # source='~jp_redeem_dlg.webp'
        ),
    )
)
# Tab 账户 of the settings, selected
SETTINGS_ACCOUNT_ON = Asset(
    path=_path_, name='SETTINGS_ACCOUNT_ON',
    search=(300, 625, 1000, 675),
    template=lambda: (
        Template(
            area=(812, 640, 848, 660), color=(118, 117, 116)
            # source='~settings_tab5.webp'
        ),
        Template(
            lang='jp', area=(728, 634, 900, 668), color=(95, 94, 93)
            # source='~jp_acc_tab.webp'
        ),
    )
)
# Title 设置 of the settings page
SETTINGS_CHECK = Asset(
    path=_path_, name='SETTINGS_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(76, 26, 124, 56), color=(185, 194, 199)
            # source='~menu_settings.webp'
        ),
        Template(
            lang='jp', area=(70, 23, 125, 55), color=(180, 192, 199)
            # source='~page_settings.webp'
        ),
    )
)
# Icon of the tab 账户 of the settings, not selected. Tabs move with the selected one
SETTINGS_GOTO_ACCOUNT = Asset(
    path=_path_, name='SETTINGS_GOTO_ACCOUNT',
    search=(40, 620, 1240, 680),
    template=lambda: (
        Template(
            area=(874, 632, 912, 668), color=(203, 203, 202)
            # source='~menu_settings.webp'
        ),
    )
)
