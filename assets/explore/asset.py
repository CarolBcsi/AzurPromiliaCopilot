from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/explore'

# 探索度 sub-region panel fixed category header (奇波解谜 / 探索挑战)
EXPLORE_PANEL_CHECK = Asset(
    path=_path_, name='EXPLORE_PANEL_CHECK',
    search=(795, 200, 1000, 245),
    template=lambda: (
        Template(
            area=(808, 212, 986, 233), color=(222, 219, 210)
            # source='~c1_explore.webp'
        ),
        Template(
            lang='jp', area=(797, 211, 880, 231), color=(217, 213, 204)
            # source='~jp_explore.webp'
        ),
    )
)
# Rolling armadillo transformation control
MG_BOWLING_ROLL = Asset(
    path=_path_, name='MG_BOWLING_ROLL',
    search=(1080, 535, 1230, 684),
    match=Template.match_template_color,
    similarity=0.8,
    template=lambda: (
        Template(
            area=(1100, 557, 1210, 665), color=(245, 192, 162)
            # source='~bowling_masked.webp'
        ),
    )
)
# 挑战目标 top-left HUD header during an active open-world challenge
MG_CHALLENGE_CHECK = Asset(
    path=_path_, name='MG_CHALLENGE_CHECK',
    search=(16, 86, 120, 128),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(26, 96, 102, 118), color=(125, 155, 173)
            # source='~T19_pl12036_2_ui.webp'
        ),
    )
)
# T41 target portrait next to the live count
MG_CLOUD_COUNTER = Asset(
    path=_path_, name='MG_CLOUD_COUNTER',
    search=(977, 12, 1084, 116),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(996, 28, 1066, 99), color=(213, 203, 195)
            # source='~cloud_play_masked.webp'
        ),
    )
)
# 咩嗷仔 beside a cloud, never a scoring target
MG_CLOUD_DECOY = Asset(
    path=_path_, name='MG_CLOUD_DECOY',
    search=(838, 398, 1085, 486),
    match=Template.match_template_luma,
    similarity=0.84,
    template=lambda: (
        Template(
            area=(915, 432, 966, 464), color=(168, 159, 144)
            # source='~cloud_decoy_masked.webp'
        ),
    )
)
# 浮云 curled horn, scaled by the rail camera
MG_CLOUD_HORN = Asset(
    path=_path_, name='MG_CLOUD_HORN',
    search=(575, 275, 714, 401),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(615, 316, 670, 365), color=(195, 172, 158)
            # source='~cloud_features_masked.webp'
        ),
    )
)
# 浮云 face surrounded by wool, frontal view
MG_CLOUD_MUZZLE = Asset(
    path=_path_, name='MG_CLOUD_MUZZLE',
    search=(461, 264, 562, 354),
    match=Template.match_template_luma,
    similarity=0.9,
    template=lambda: (
        Template(
            area=(500, 295, 536, 326), color=(164, 148, 144)
            # source='~cloud_features_masked.webp'
        ),
    )
)
# 挑战已暂停
MG_CLOUD_PAUSED = Asset(
    path=_path_, name='MG_CLOUD_PAUSED',
    search=(568, 318, 710, 389),
    match=Template.match_template_luma,
    similarity=0.87,
    template=lambda: (
        Template(
            area=(596, 342, 683, 361), color=(196, 196, 199)
            # source='~cloud_pause_masked.webp'
        ),
    )
)
# 浮云 horn seen edge-on
MG_CLOUD_PROFILE = Asset(
    path=_path_, name='MG_CLOUD_PROFILE',
    search=(589, 381, 698, 481),
    match=Template.match_template_luma,
    similarity=0.87,
    template=lambda: (
        Template(
            area=(631, 428, 660, 462), color=(177, 159, 143)
            # source='~cloud_profile_masked.webp'
        ),
    )
)
# Cloud summary exit, left of the restart button
MG_CLOUD_RESULT_EXIT = Asset(
    path=_path_, name='MG_CLOUD_RESULT_EXIT',
    search=(342, 538, 428, 630),
    button=(425, 570, 540, 596),
    match=Template.match_template_luma,
    similarity=0.87,
    template=lambda: (
        Template(
            area=(363, 555, 409, 611), color=(144, 152, 182)
            # source='~cloud_result_masked.webp'
        ),
    )
)
# 浮云 portrait beside the final fraction
MG_CLOUD_RESULT_FACE = Asset(
    path=_path_, name='MG_CLOUD_RESULT_FACE',
    search=(452, 413, 559, 521),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(478, 431, 546, 503), color=(208, 198, 189)
            # source='~cloud_result_masked.webp'
        ),
    )
)
# PL20404 checked gold chest on the completion panel
MG_CLOUD_RESULT_GOLD = Asset(
    path=_path_, name='MG_CLOUD_RESULT_GOLD',
    search=(689, 405, 727, 437),
    match=Template.match_template_luma,
    similarity=0.9,
    template=lambda: (
        Template(
            area=(694, 409, 722, 432), color=(132, 160, 119)
            # source='~cloud_gold_masked.webp'
        ),
    )
)
# PL20404 illuminated rightmost star
MG_CLOUD_RESULT_THREE = Asset(
    path=_path_, name='MG_CLOUD_RESULT_THREE',
    search=(682, 94, 795, 190),
    match=Template.match_template_luma,
    similarity=0.95,
    template=lambda: (
        Template(
            area=(699, 110, 778, 183), color=(159, 145, 93)
            # source='~cloud_gold_masked.webp'
        ),
    )
)
# 继续挑战
MG_CLOUD_RESUME = Asset(
    path=_path_, name='MG_CLOUD_RESUME',
    search=(827, 436, 943, 488),
    match=Template.match_template_luma,
    similarity=0.87,
    template=lambda: (
        Template(
            area=(849, 449, 925, 474), color=(107, 108, 109)
            # source='~cloud_pause_masked.webp'
        ),
    )
)
# Exit icon visible after the count-in
MG_CLOUD_RUNNING = Asset(
    path=_path_, name='MG_CLOUD_RUNNING',
    search=(18, 15, 76, 71),
    match=Template.match_template_luma,
    similarity=0.87,
    template=lambda: (
        Template(
            area=(30, 27, 63, 59), color=(171, 158, 148)
            # source='~cloud_play_masked.webp'
        ),
    )
)
MG_DRAWER_CHECKED = Asset(
    path=_path_, name='MG_DRAWER_CHECKED',
    search=(820, 269, 865, 470),
    match=Template.match_template_color,
    template=lambda: (
        Template(
            area=(835, 308, 851, 324), color=(168, 190, 172)
            # source='~drawer_checked_masked.webp'
        ),
    )
)
MG_DRAWER_GOLD = Asset(
    path=_path_, name='MG_DRAWER_GOLD',
    search=(804, 275, 859, 354),
    match=Template.match_template_color,
    template=lambda: (
        Template(
            area=(818, 316, 848, 340), color=(218, 191, 153)
            # source='~mg_drawer_masked.webp'
        ),
    )
)
MG_DRAWER_SILVER = Asset(
    path=_path_, name='MG_DRAWER_SILVER',
    search=(804, 317, 859, 396),
    match=Template.match_template_color,
    template=lambda: (
        Template(
            area=(818, 348, 848, 372), color=(174, 175, 185)
            # source='~mg_drawer_masked.webp'
        ),
    )
)
MG_DRAWER_START = Asset(
    path=_path_, name='MG_DRAWER_START',
    search=(954, 642, 1052, 694),
    button=(948, 651, 1059, 679),
    match=Template.match_template_color,
    template=lambda: (
        Template(
            area=(978, 655, 1026, 681), color=(102, 103, 105)
            # source='~mg_drawer_masked.webp'
        ),
    )
)
# Top-left exit button inside an active open-world minigame HUD
MG_EXIT = Asset(
    path=_path_, name='MG_EXIT',
    search=(16, 16, 68, 68),
    button=(20, 22, 64, 66),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(26, 26, 58, 58), color=(133, 171, 199)
            # source='~T19_pl12036_2_ui.webp'
        ),
    )
)
MG_LINK_RESULT_EXIT = Asset(
    path=_path_, name='MG_LINK_RESULT_EXIT',
    search=(347, 546, 433, 625),
    button=(420, 568, 545, 598),
    match=Template.match_template_color,
    template=lambda: (
        Template(
            area=(362, 555, 414, 610), color=(164, 166, 192)
            # source='~link_result_masked.webp'
        ),
    )
)
MG_LINK_RESULT_HEADER = Asset(
    path=_path_, name='MG_LINK_RESULT_HEADER',
    search=(548, 172, 735, 221),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(557, 185, 720, 207), color=(113, 129, 140)
            # source='~link_result_masked.webp'
        ),
    )
)
MG_LINK_RESULT_THREE = Asset(
    path=_path_, name='MG_LINK_RESULT_THREE',
    search=(683, 100, 793, 190),
    match=Template.match_template_color,
    template=lambda: (
        Template(
            area=(699, 112, 775, 181), color=(222, 189, 113)
            # source='~link_result_masked.webp'
        ),
    )
)
MG_MUSIC_BLUE = Asset(
    path=_path_, name='MG_MUSIC_BLUE',
    search=(146, 565, 247, 670),
    match=Template.match_template_color,
    template=lambda: (
        Template(
            area=(163, 588, 232, 655), color=(166, 211, 250)
            # source='~music_notes_masked.webp'
        ),
    )
)
MG_MUSIC_BLUE_HELD = Asset(
    path=_path_, name='MG_MUSIC_BLUE_HELD',
    search=(146, 565, 247, 670),
    match=Template.match_template_color,
    similarity=0.78,
    template=lambda: (
        Template(
            area=(163, 588, 232, 655), color=(203, 227, 250)
            # source='~music_held_masked.webp'
        ),
    )
)
MG_MUSIC_END = Asset(
    path=_path_, name='MG_MUSIC_END',
    search=(323, 580, 467, 635),
    match=Template.match_template_color,
    template=lambda: (
        Template(
            area=(350, 590, 445, 620), color=(87, 88, 90)
            # source='~music_pause_masked.webp'
        ),
    )
)
MG_MUSIC_PINK = Asset(
    path=_path_, name='MG_MUSIC_PINK',
    search=(1025, 565, 1128, 670),
    match=Template.match_template_color,
    template=lambda: (
        Template(
            area=(1042, 588, 1108, 655), color=(251, 191, 211)
            # source='~music_notes_masked.webp'
        ),
    )
)
MG_MUSIC_PINK_HELD = Asset(
    path=_path_, name='MG_MUSIC_PINK_HELD',
    search=(1025, 565, 1128, 670),
    match=Template.match_template_color,
    similarity=0.78,
    template=lambda: (
        Template(
            area=(1042, 588, 1108, 655), color=(250, 217, 228)
            # source='~music_held_masked.webp'
        ),
    )
)
MG_MUSIC_RESULT_CHECK = Asset(
    path=_path_, name='MG_MUSIC_RESULT_CHECK',
    search=(543, 449, 667, 598),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(558, 462, 648, 580), color=(207, 213, 199)
            # source='~music_result_masked.webp'
        ),
    )
)
MG_MUSIC_RESULT_END = Asset(
    path=_path_, name='MG_MUSIC_RESULT_END',
    search=(390, 630, 520, 682),
    button=(352, 642, 550, 667),
    match=Template.match_template_color,
    template=lambda: (
        Template(
            area=(403, 642, 503, 669), color=(104, 105, 107)
            # source='~music_result_masked.webp'
        ),
    )
)
MG_MUSIC_RESUME = Asset(
    path=_path_, name='MG_MUSIC_RESUME',
    search=(816, 580, 950, 635),
    match=Template.match_template_color,
    template=lambda: (
        Template(
            area=(836, 590, 928, 620), color=(220, 191, 99)
            # source='~music_pause_masked.webp'
        ),
    )
)
# 寻觅潜影 target framed, 发现乌咪了！
MG_PHOTO_FOUND = Asset(
    path=_path_, name='MG_PHOTO_FOUND',
    search=(605, 137, 734, 179),
    match=Template.match_template_color,
    similarity=0.8,
    template=lambda: (
        Template(
            area=(615, 144, 723, 171), color=(228, 242, 234)
            # source='~photo_found_masked.webp'
        ),
    )
)
# Photo challenge target lock ring
MG_PHOTO_LOCK = Asset(
    path=_path_, name='MG_PHOTO_LOCK',
    search=(605, 325, 675, 395),
    match=Template.match_template_luma,
    similarity=0.73,
    template=lambda: (
        Template(
            area=(610, 330, 670, 390), color=(71, 95, 102)
            # source='~photo_reticle_masked.webp'
        ),
    )
)
MG_PHOTO_RIVER_CRATE = Asset(
    path=_path_, name='MG_PHOTO_RIVER_CRATE',
    search=(400, 245, 922, 632),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(636, 482, 654, 501), color=(47, 51, 41)
            # source='~river_masked.webp'
        ),
    )
)
# 重新挑战 top-left HUD button during an active open-world challenge
MG_RESTART = Asset(
    path=_path_, name='MG_RESTART',
    search=(16, 182, 130, 224),
    button=(20, 186, 126, 218),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(27, 192, 117, 214), color=(103, 164, 182)
            # source='~T19_pl12036_2_ui.webp'
        ),
    )
)
MG_STRONGHOLD_TREASURE = Asset(
    path=_path_, name='MG_STRONGHOLD_TREASURE',
    search=(48, 276, 142, 308),
    match=Template.match_template_luma,
    similarity=0.78,
    template=lambda: (
        Template(
            area=(54, 282, 136, 302), color=(79, 87, 80)
            # source='~stronghold_treasure_masked.webp'
        ),
    )
)
# 挑战目标 left HUD header below minimap during an active open-world challenge
MG_SUBMAP_CHALLENGE_CHECK = Asset(
    path=_path_, name='MG_SUBMAP_CHALLENGE_CHECK',
    search=(16, 210, 120, 256),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(26, 221, 102, 244), color=(100, 118, 112)
            # source='~T31_pl20242_f47.webp'
        ),
    )
)
# 重新挑战 left HUD button below minimap during an active open-world challenge
MG_SUBMAP_RESTART = Asset(
    path=_path_, name='MG_SUBMAP_RESTART',
    search=(16, 282, 130, 324),
    button=(20, 286, 126, 318),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(27, 292, 117, 314), color=(63, 106, 108)
            # source='~T31_pl20242_f47.webp'
        ),
    )
)
MG_TOTEM_TITLE = Asset(
    path=_path_, name='MG_TOTEM_TITLE',
    search=(910, 47, 1111, 108),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(935, 60, 1086, 86), color=(173, 182, 187)
            # source='~drawer_checked_masked.webp'
        ),
    )
)
