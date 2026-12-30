from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/abyss/combat'

# 日渡尘影 fight HUD: 前往调查, the place to walk to before the enemies come
ABYSS_APPROACH = Asset(
    path=_path_, name='ABYSS_APPROACH',
    search=(10, 100, 130, 420),
    match=Template.match_template_luma,
    similarity=0.6,
    template=lambda: (
        Template(
            area=(28, 252, 92, 267), color=(105, 107, 112)
            # source='~b03_now.webp'
        ),
        Template(
            lang='jp', area=(25, 249, 120, 272), color=(130, 124, 117)
            # source='~jp_abhud.webp'
        ),
    )
)
# 日渡尘影: the buff of the stage (星沙颂痕：迅岚) shown when its fight begins, 点击任意处关闭
ABYSS_BUFF_CLOSE = Asset(
    path=_path_, name='ABYSS_BUFF_CLOSE',
    button=(520, 560, 760, 640),
    template=lambda: (
        Template(
            area=(581, 674, 700, 697), color=(69, 73, 62)
            # source='~b02_now.webp'
        ),
        Template(
            lang='jp', area=(524, 673, 754, 696), color=(62, 67, 60)
            # source='~jp_buff.webp'
        ),
    )
)
# 日渡尘影: DUEL DEFEAT, a stage lost (its timer ran out or the team fell), 退出挑战 / 重新挑战 under it
ABYSS_DEFEAT = Asset(
    path=_path_, name='ABYSS_DEFEAT',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(457, 139, 837, 173), color=(57, 64, 76)
            # source='~b16_vii_end.webp'
        ),
    )
)
# 日渡尘影 fight HUD: the door at the top left, left of the stage name (塑流圜影I 第1间)
ABYSS_EXIT = Asset(
    path=_path_, name='ABYSS_EXIT',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(36, 33, 61, 56), color=(161, 176, 197)
            # source='~b03_now.webp'
        ),
    )
)
# 日渡尘影 fight HUD: 挑战目标 over the star goals, lower than the 委托目标 of the commissions
ABYSS_GOAL = Asset(
    path=_path_, name='ABYSS_GOAL',
    search=(10, 80, 130, 400),
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(28, 224, 98, 241), color=(126, 130, 139)
            # source='~b03_now.webp'
        ),
        Template(
            lang='jp', area=(24, 221, 98, 244), color=(155, 152, 150)
            # source='~jp_abhud.webp'
        ),
    )
)
# 日渡尘影 BATTLE RESULTS (TRIAL COMPLETED): 返回, back to the stage
ABYSS_RESULT_BACK = Asset(
    path=_path_, name='ABYSS_RESULT_BACK',
    button=(762, 613, 926, 645),
    template=lambda: (
        Template(
            area=(824, 618, 860, 640), color=(91, 92, 95)
            # source='~b04_now.webp'
        ),
    )
)
# 日渡尘影 BATTLE RESULTS of a won stage: 下一关, the panel of the next stage
ABYSS_RESULT_NEXT = Asset(
    path=_path_, name='ABYSS_RESULT_NEXT',
    button=(960, 613, 1126, 645),
    template=lambda: (
        Template(
            area=(1018, 616, 1068, 641), color=(230, 199, 103)
            # source='~b04_now.webp'
        ),
    )
)
# 日渡尘影 BATTLE RESULTS: TRIAL COMPLETED under the title, a won stage
ABYSS_RESULT_WON = Asset(
    path=_path_, name='ABYSS_RESULT_WON',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(758, 273, 900, 289), color=(147, 114, 110)
            # source='~b04_now.webp'
        ),
    )
)
# 日渡尘影 QUEST CLEARED between the rooms of a stage of two teams: the gold English title, the same on every server
ABYSS_ROOM_CLEAR = Asset(
    path=_path_, name='ABYSS_ROOM_CLEAR',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(440, 108, 832, 164), color=(112, 93, 57)
            # source='~jp_roomclear.webp'
        ),
    )
)
