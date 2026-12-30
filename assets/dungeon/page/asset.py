from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/dungeon/page'

COMMISSION_GOTO_MAIN = Asset(
    path=_path_, name='COMMISSION_GOTO_MAIN',
    template=lambda: (
        Template(
            area=(762, 154, 838, 173), color=(196, 193, 187)
            # source='~wf3_after_back.webp'
        ),
        Template(
            lang='jp', area=(762, 142, 942, 166), color=(222, 221, 218)
            # source='~jp_commission_hub.webp'
        ),
    )
)
# Daily commission catalog: the title 日常委托
DAILY_CHECK = Asset(
    path=_path_, name='DAILY_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(75, 25, 167, 54), color=(203, 203, 201)
            # source='~daily_resource_catalog_ready.webp'
        ),
        Template(
            lang='jp', area=(34, 16, 212, 58), color=(198, 198, 196)
            # source='~page_dungeon_daily.webp'
        ),
    )
)
# Daily catalog: the arrow over the selected tab 首领挑战
DUNGEON_TAB_BOSS = Asset(
    path=_path_, name='DUNGEON_TAB_BOSS',
    button=(600, 655, 700, 695),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(637, 604, 660, 648), color=(188, 203, 188)
            # source='~daily_boss.webp'
        ),
    )
)
# Daily catalog: the arrow over the selected tab 基础材料
DUNGEON_TAB_MATERIAL = Asset(
    path=_path_, name='DUNGEON_TAB_MATERIAL',
    button=(290, 655, 390, 695),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(327, 604, 350, 648), color=(182, 201, 179)
            # source='~daily_1.webp'
        ),
    )
)
# Daily catalog: the arrow over the selected tab 武备获取
DUNGEON_TAB_WEAPON = Asset(
    path=_path_, name='DUNGEON_TAB_WEAPON',
    button=(910, 655, 1010, 695),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(947, 604, 970, 648), color=(198, 212, 202)
            # source='~daily_weapon.webp'
        ),
    )
)
# 主线委托 the padlock on the card of a stage not unlocked yet, under its name
MAIN_QUEST_CARD_LOCK = Asset(
    path=_path_, name='MAIN_QUEST_CARD_LOCK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(866, 318, 882, 342), color=(179, 179, 177)
            # source='~mq_ch3.webp'
        ),
    )
)
# 主线委托: the padlock before the name of a chapter tab not unlocked yet (Chp.IV, 12-21)
MAIN_QUEST_CHAPTER_LOCK = Asset(
    path=_path_, name='MAIN_QUEST_CHAPTER_LOCK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(979, 656, 993, 674), color=(73, 71, 70)
            # source='~main_quest_chapter4_locked.webp'
        ),
    )
)
# 主线委托: the title, one frame per chapter art behind it. JP: its white letters only, on any art
MAIN_QUEST_CHECK = Asset(
    path=_path_, name='MAIN_QUEST_CHECK',
    match=Template.match_template_luma_glyph,
    similarity=0.8,
    template=lambda: (
        Template(
            area=(75, 26, 163, 53), color=(202, 195, 174)
            # source='~ent_main.webp'
        ),
        Template(
            lang='jp', area=(66, 20, 224, 55), color=(39, 42, 46), match=Template.match_template_white
            # source='~page_main_quest.webp'
        ),
        Template(
            frame=2, area=(75, 26, 163, 53), color=(110, 111, 114)
            # source='~mq_ch1.webp'
        ),
        Template(
            frame=3, area=(75, 26, 163, 53), color=(130, 137, 124)
            # source='~mq_ch3.webp'
        ),
        Template(
            frame=4, area=(75, 26, 163, 53), color=(119, 119, 121)
            # source='~mq_ch1_c.webp'
        ),
        Template(
            frame=5, area=(75, 26, 163, 53), color=(107, 108, 113)
            # source='~mq_ch1_b.webp'
        ),
    )
)
