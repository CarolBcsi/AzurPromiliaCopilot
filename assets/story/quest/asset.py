from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/story/quest'

# Title 任务 of the quest log, the note icon and its text, the same on every tab
QUEST_CHECK = Asset(
    path=_path_, name='QUEST_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(40, 20, 122, 58), color=(151, 168, 170)
            # source='~menu_quest_log.webp'
        ),
    )
)
# 查看目标 of the main quest on tab 星之旅谣
QUEST_GOTO_TARGET = Asset(
    path=_path_, name='QUEST_GOTO_TARGET',
    button=(832, 492, 1184, 530),
    template=lambda: (
        Template(
            area=(970, 499, 1056, 523), color=(184, 185, 183)
            # source='~menu_quest_log.webp'
        ),
    )
)
# Tab 星之旅谣 of the quest log selected, its label in the dark pill. Not selected it is the round icon at x 398
QUEST_TAB_MAIN = Asset(
    path=_path_, name='QUEST_TAB_MAIN',
    button=(380, 632, 416, 668),
    template=lambda: (
        Template(
            area=(440, 638, 516, 662), color=(111, 111, 110)
            # source='~menu_quest_log.webp'
        ),
    )
)
# Tab 长路余音 of the quest log selected, its label in the dark pill. From tab 星之旅谣 it is the icon at x 775
QUEST_TAB_SIDE = Asset(
    path=_path_, name='QUEST_TAB_SIDE',
    button=(757, 632, 793, 668),
    template=lambda: (
        Template(
            area=(676, 638, 750, 662), color=(113, 113, 112)
            # source='~menu_quest_log_tab3.webp'
        ),
    )
)
# 追踪目标 of the quest selected on tab 长路余音
QUEST_TRACK_TARGET = Asset(
    path=_path_, name='QUEST_TRACK_TARGET',
    button=(974, 498, 1184, 535),
    template=lambda: (
        Template(
            area=(1040, 504, 1118, 528), color=(107, 108, 109)
            # source='~menu_quest_log_tab3.webp'
        ),
    )
)
