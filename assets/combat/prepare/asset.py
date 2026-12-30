from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/combat/prepare'

# Stamina drop icon at the top right of the chest popup
CHEST_STAMINA_ICON = Asset(
    path=_path_, name='CHEST_STAMINA_ICON',
    search=(1095, 24, 1165, 68),
    match=Template.match_template_luma,
    similarity=0.75,
    template=lambda: (
        Template(
            area=(1115, 32, 1134, 61), color=(70, 80, 100)
            # source='~daily_silver_retry_progress.webp'
        ),
    )
)
# Catalog: text of the 单人挑战 button (daily and weekly catalogs, at different heights)
COMBAT_SOLO = Asset(
    path=_path_, name='COMBAT_SOLO',
    search=(1080, 540, 1210, 680),
    template=lambda: (
        Template(
            area=(1110, 559, 1181, 580), color=(98, 99, 101)
            # source='~daily_resource_catalog_ready.webp'
        ),
        Template(
            frame=2, area=(1102, 647, 1164, 662), color=(119, 119, 119)
            # source='~weekly_darkflame_i.webp'
        ),
        Template(
            lang='jp', area=(1091, 557, 1196, 581), color=(90, 91, 93)
            # source='~page_dungeon_daily.webp'
        ),
        Template(
            lang='jp', frame=2, area=(1082, 642, 1186, 668), color=(84, 84, 84)
            # source='~jp_weekly_page.webp'
        ),
    )
)
# Crisis catalog: text of the tilted 单人挑战 button
CRISIS_SOLO = Asset(
    path=_path_, name='CRISIS_SOLO',
    button=(970, 622, 1160, 672),
    template=lambda: (
        Template(
            area=(1030, 632, 1102, 661), color=(76, 76, 76)
            # source='~crisis_herbs.webp'
        ),
        Template(
            lang='jp', area=(1013, 629, 1115, 663), color=(77, 77, 76)
            # source='~page_crisis.webp'
        ),
    )
)
# Difficulty bar of a catalog: the lock of a difficulty not unlocked yet
DIFFICULTY_LOCK = Asset(
    path=_path_, name='DIFFICULTY_LOCK',
    match=Template.match_template_luma,
    similarity=0.8,
    template=lambda: (
        Template(
            area=(1053, 226, 1067, 246), color=(157, 180, 181)
            # source='~daily_resource_catalog_ready.webp'
        ),
        Template(
            frame=2, area=(1050, 259, 1064, 279), color=(183, 197, 215)
            # source='~weekly_darkflame_i.webp'
        ),
    )
)
# Setup page: the title 单人挑战
SETUP_CHECK = Asset(
    path=_path_, name='SETUP_CHECK',
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(75, 26, 163, 53), color=(135, 136, 132)
            # source='~daily_silver_setup.webp'
        ),
        Template(
            lang='jp', area=(71, 20, 210, 55), color=(77, 78, 75)
            # source='~jp_setup_page.webp'
        ),
    )
)
# Setup page: text of the yellow 开始委托 button
SETUP_START = Asset(
    path=_path_, name='SETUP_START',
    button=(923, 650, 1202, 689),
    template=lambda: (
        Template(
            area=(1029, 658, 1096, 683), color=(216, 186, 96)
            # source='~daily_silver_setup.webp'
        ),
        Template(
            lang='jp', area=(1020, 657, 1103, 680), color=(207, 179, 92)
            # source='~jp_prep.webp'
        ),
        Template(
            lang='jp', frame=2, area=(1020, 657, 1104, 680), color=(208, 179, 93)
            # source='~jp_setup_page.webp'
        ),
    )
)
# Stamina drop icon on catalogs and setup, it moves with the digit count of the stamina
STAMINA_ICON = Asset(
    path=_path_, name='STAMINA_ICON',
    search=(990, 15, 1075, 60),
    match=Template.match_template_luma,
    similarity=0.75,
    template=lambda: (
        Template(
            area=(1015, 23, 1037, 52), color=(181, 187, 202)
            # source='~daily_resource_catalog_ready.webp'
        ),
        Template(
            frame=2, area=(1015, 23, 1037, 52), color=(91, 108, 121)
            # source='~daily_silver_setup.webp'
        ),
    )
)
