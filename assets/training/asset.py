from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/training'

# Return arrow of the training page, a dark arrow with a dotted line and a sparkle, not MENU_BACK
TRAINING_BACK = Asset(
    path=_path_, name='TRAINING_BACK',
    button=(1216, 18, 1257, 58),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1221, 23, 1251, 52), color=(202, 199, 193)
            # source='~a28_training.webp'
        ),
    )
)
# The CLEAR ribbon at the bottom of a lesson card, the lesson finished
TRAINING_CARD_CLEAR = Asset(
    path=_path_, name='TRAINING_CARD_CLEAR',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(298, 519, 340, 541), color=(239, 210, 161)
            # source='~clear_page.webp'
        ),
    )
)
# Title 入门训练 of the training page (委托 > 地区委托 > 入门训练)
TRAINING_CHECK = Asset(
    path=_path_, name='TRAINING_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(72, 28, 163, 51), color=(196, 190, 189)
            # source='~a28_training.webp'
        ),
        Template(
            lang='jp', area=(73, 22, 168, 55), color=(200, 192, 192)
            # source='~jp_training.webp'
        ),
    )
)
# 前往训练, the button under the character cards of 角色训练 that opens the selected lesson
TRAINING_GO = Asset(
    path=_path_, name='TRAINING_GO',
    button=(745, 558, 1215, 598),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(937, 563, 1016, 582), color=(156, 152, 148)
            # source='~t_open.webp'
        ),
        Template(
            lang='jp', area=(945, 564, 1008, 585), color=(148, 143, 138)
            # source='~jp_training_hero.webp'
        ),
    )
)
# The CLEAR ribbon under the name of a 角色训练 card, the lesson finished
TRAINING_HERO_CLEAR = Asset(
    path=_path_, name='TRAINING_HERO_CLEAR',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(877, 487, 917, 508), color=(220, 179, 131)
            # source='~h_after.webp'
        ),
        Template(
            frame=2, area=(864, 451, 904, 472), color=(233, 198, 135)
            # source='~row_323.webp'
        ),
        Template(
            frame=3, area=(924, 449, 964, 470), color=(214, 187, 142)
            # source='~row_310.webp'
        ),
    )
)
# 开始行动, the start of a lesson on its trial team page
TRAINING_START = Asset(
    path=_path_, name='TRAINING_START',
    button=(790, 653, 1040, 686),
    template=lambda: (
        Template(
            area=(882, 660, 946, 678), color=(208, 179, 93)
            # source='~t_l1.webp'
        ),
        Template(
            lang='jp', area=(881, 660, 944, 678), color=(194, 166, 86)
            # source='~jp_training_lesson.webp'
        ),
    )
)
# 战斗训练 tab selected (the yellow brush behind it)
TRAINING_TAB_BATTLE = Asset(
    path=_path_, name='TRAINING_TAB_BATTLE',
    template=lambda: (
        Template(
            area=(596, 662, 686, 694), color=(219, 200, 166)
            # source='~t_tab2.webp'
        ),
        Template(
            lang='jp', area=(596, 686, 676, 712), color=(247, 231, 191)
            # source='~jp_training_battle.webp'
        ),
    )
)
# 角色训练 tab selected (the yellow brush behind it)
TRAINING_TAB_HERO = Asset(
    path=_path_, name='TRAINING_TAB_HERO',
    template=lambda: (
        Template(
            area=(296, 662, 392, 694), color=(218, 201, 169)
            # source='~t_open.webp'
        ),
        Template(
            lang='jp', area=(270, 686, 350, 712), color=(248, 239, 210)
            # source='~jp_training_hero.webp'
        ),
    )
)
