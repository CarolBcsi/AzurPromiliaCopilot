from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/settings'

# 自适应画质 row value set to 关闭 on the 图像 tab
SETTINGS_ADAPTIVE_OFF = Asset(
    path=_path_, name='SETTINGS_ADAPTIVE_OFF',
    button=(860, 341, 1160, 374),
    template=lambda: (
        Template(
            area=(982, 346, 1022, 369), color=(212, 216, 217)
            # source='~settings_graphics.webp'
        ),
        Template(
            lang='jp', area=(979, 344, 1025, 370), color=(225, 227, 229)
            # source='~169_gfx_all.webp'
        ),
    )
)
# Row label 野外BOSS登场演出 on the 其他 tab
SETTINGS_BOSS_INTRO_LABEL = Asset(
    path=_path_, name='SETTINGS_BOSS_INTRO_LABEL',
    search=(65, 140, 420, 540),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(88, 400, 264, 425), color=(166, 172, 171)
            # source='~settings_other_top.webp'
        ),
        Template(
            lang='jp', area=(88, 399, 332, 426), color=(170, 177, 175)
            # source='~174_ot_off.webp'
        ),
    )
)
# White selected 关闭 toggle of 野外BOSS登场演出 on the 其他 tab
SETTINGS_BOSS_INTRO_OFF = Asset(
    path=_path_, name='SETTINGS_BOSS_INTRO_OFF',
    search=(970, 140, 1090, 540),
    template=lambda: (
        Template(
            area=(988, 398, 1068, 428), color=(222, 223, 223)
            # source='~settings_other_top.webp'
        ),
        Template(
            lang='jp', area=(1013, 399, 1070, 425), color=(218, 220, 220)
            # source='~174_ot_off.webp'
        ),
    )
)
# 伤害跳字 row value set to 不显示 on the 图像 tab
SETTINGS_DAMAGE_NUM_OFF = Asset(
    path=_path_, name='SETTINGS_DAMAGE_NUM_OFF',
    button=(860, 403, 1160, 434),
    template=lambda: (
        Template(
            area=(973, 407, 1032, 429), color=(214, 218, 218)
            # source='~settings_graphics.webp'
        ),
        Template(
            lang='jp', area=(970, 404, 1033, 432), color=(219, 222, 223)
            # source='~169_gfx_all.webp'
        ),
    )
)
# Icon of the tab 图像 of the settings, not selected (absent on CloudWeb)
SETTINGS_GOTO_GRAPHICS = Asset(
    path=_path_, name='SETTINGS_GOTO_GRAPHICS',
    search=(40, 620, 1240, 680),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(380, 633, 417, 668), color=(194, 195, 193)
            # source='~settings_other_top.webp'
        ),
    )
)
# Icon of the tab 其他 of the settings, not selected
SETTINGS_GOTO_OTHER = Asset(
    path=_path_, name='SETTINGS_GOTO_OTHER',
    search=(40, 620, 1240, 680),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(992, 633, 1028, 668), color=(203, 203, 201)
            # source='~settings_graphics.webp'
        ),
    )
)
# Tab 图像 of the settings, selected
SETTINGS_GRAPHICS_ON = Asset(
    path=_path_, name='SETTINGS_GRAPHICS_ON',
    search=(40, 620, 1240, 680),
    template=lambda: (
        Template(
            area=(446, 640, 488, 662), color=(105, 104, 102)
            # source='~settings_graphics.webp'
        ),
        Template(
            lang='jp', area=(387, 631, 535, 666), color=(97, 96, 95)
            # source='~169_gfx_all.webp'
        ),
    )
)
# 小地图锁定模式 row value set to 锁定方向 on the 其他 tab
SETTINGS_MINIMAP_LOCK_DIR = Asset(
    path=_path_, name='SETTINGS_MINIMAP_LOCK_DIR',
    search=(915, 140, 1080, 560),
    button=(860, 476, 1160, 512),
    template=lambda: (
        Template(
            area=(956, 484, 1029, 506), color=(213, 217, 219)
            # source='~settings_other_bottom.webp'
        ),
        Template(
            lang='jp', area=(962, 251, 1041, 277), color=(215, 220, 223)
            # source='~173_ot_bot.webp'
        ),
    )
)
# Row label 小地图锁定模式 on the scrolled 其他 tab
SETTINGS_MINIMAP_LOCK_LABEL = Asset(
    path=_path_, name='SETTINGS_MINIMAP_LOCK_LABEL',
    search=(65, 140, 290, 560),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(102, 484, 243, 509), color=(174, 178, 177)
            # source='~settings_other_bottom.webp'
        ),
        Template(
            lang='jp', area=(86, 250, 254, 279), color=(173, 186, 191)
            # source='~173_ot_bot.webp'
        ),
    )
)
# Tab 其他 of the settings, selected
SETTINGS_OTHER_ON = Asset(
    path=_path_, name='SETTINGS_OTHER_ON',
    search=(40, 620, 1240, 680),
    template=lambda: (
        Template(
            area=(920, 640, 962, 662), color=(109, 108, 106)
            # source='~settings_other_top.webp'
        ),
        Template(
            lang='jp', area=(915, 635, 978, 664), color=(98, 97, 96)
            # source='~172_ot_top.webp'
        ),
    )
)
# 画质 row value set to 性能 on the 图像 tab
SETTINGS_QUALITY_PERF = Asset(
    path=_path_, name='SETTINGS_QUALITY_PERF',
    button=(860, 218, 1160, 252),
    template=lambda: (
        Template(
            area=(983, 222, 1023, 246), color=(208, 214, 214)
            # source='~settings_graphics.webp'
        ),
        Template(
            lang='jp', area=(938, 222, 1065, 247), color=(229, 232, 234)
            # source='~169_gfx_all.webp'
        ),
    )
)
