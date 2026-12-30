from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/combat/state'

# Popup opened by the gear: 自动托管领取原初之流宝箱
AUTO_COLLECT_CHECK = Asset(
    path=_path_, name='AUTO_COLLECT_CHECK',
    template=lambda: (
        Template(
            area=(312, 342, 511, 371), color=(201, 201, 201)
            # source='~crisis_skip_confirm.webp'
        ),
        Template(
            lang='jp', area=(273, 337, 547, 357), color=(193, 193, 192)
            # source='~l3_gear.webp'
        ),
    )
)
# Popup opened by the gear: its X
AUTO_COLLECT_CLOSE = Asset(
    path=_path_, name='AUTO_COLLECT_CLOSE',
    template=lambda: (
        Template(
            area=(1015, 249, 1043, 278), color=(84, 84, 87)
            # source='~crisis_skip_confirm.webp'
        ),
    )
)
# Dungeon HUD: objective 前往调查, the walk to the arena
COMBAT_APPROACH = Asset(
    path=_path_, name='COMBAT_APPROACH',
    match=Template.match_template_luma,
    similarity=0.7,
    template=lambda: (
        Template(
            area=(25, 111, 92, 132), color=(80, 93, 108)
            # source='~daily_silver_arena.webp'
        ),
        Template(
            lang='jp', area=(23, 111, 98, 131), color=(135, 131, 116)
            # source='~jp_hud.webp'
        ),
        Template(
            lang='jp', frame=2, area=(23, 111, 98, 131), color=(136, 152, 158)
            # source='~jp_hud2.webp'
        ),
    )
)
# Dungeon HUD: the auto battle toggle in its off look
COMBAT_AUTO_OFF = Asset(
    path=_path_, name='COMBAT_AUTO_OFF',
    button=(1218, 25, 1256, 63),
    match=Template.match_template_luma,
    similarity=0.92,
    template=lambda: (
        Template(
            area=(1223, 30, 1251, 58), color=(117, 125, 144)
            # source='~daily_silver_arena.webp'
        ),
    )
)
# Dungeon HUD: the gear shown left of the auto toggle while native auto battle is on
COMBAT_AUTO_ON = Asset(
    path=_path_, name='COMBAT_AUTO_ON',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1170, 34, 1190, 56), color=(93, 108, 124)
            # source='~silver_final_verification.webp'
        ),
    )
)
# The objective 打开宝箱，领取任务奖励 after the last wave: the stage is won, the chest waits to be walked to
COMBAT_CHEST_GOAL = Asset(
    path=_path_, name='COMBAT_CHEST_GOAL',
    match=Template.match_template_luma,
    similarity=0.6,
    template=lambda: (
        Template(
            area=(25, 111, 92, 132), color=(120, 133, 142)
            # source='~091.webp'
        ),
        Template(
            lang='jp', area=(24, 109, 151, 131), color=(111, 111, 107)
            # source='~jp_chestgoal.webp'
        ),
    )
)
# The gold COMBO counter of the hits, upper left, shows while hits land (dungeon and world HUD); matched by its gold glyph shape
COMBAT_COMBO = Asset(
    path=_path_, name='COMBAT_COMBO',
    search=(342, 278, 478, 326),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(362, 292, 458, 312), color=(159, 123, 84)
            # source='~e3887d6d4600d0371a7f7c6d7ade71e16ed0a720b56676a8dfdcb0a0d2046c9c.webp'
        ),
    )
)
# Dungeon HUD: the exit door icon at the top left
COMBAT_EXIT = Asset(
    path=_path_, name='COMBAT_EXIT',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(41, 40, 68, 66), color=(154, 161, 170)
            # source='~daily_silver_arena.webp'
        ),
    )
)
# Banner above the HP bar, 自动战斗中, native auto battle has something to fight (dungeon and world HUD)
COMBAT_FIGHTING = Asset(
    path=_path_, name='COMBAT_FIGHTING',
    search=(590, 535, 720, 585),
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(609, 552, 674, 569), color=(139, 150, 203)
            # source='~s2_lv1_auto.webp'
        ),
        Template(
            lang='jp', area=(608, 551, 696, 571), color=(136, 152, 202)
            # source='~l2_auto_06.webp'
        ),
    )
)
# Dungeon HUD: the label 挑战目标
COMBAT_GOAL = Asset(
    path=_path_, name='COMBAT_GOAL',
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(27, 86, 95, 102), color=(129, 135, 143)
            # source='~daily_silver_arena.webp'
        ),
        Template(
            lang='jp', area=(21, 79, 101, 107), color=(150, 146, 129), similarity=0.78
            # source='~jp_hud.webp'
        ),
        Template(
            lang='jp', frame=2, area=(21, 79, 101, 107), color=(147, 165, 173), similarity=0.78
            # source='~jp_hud2.webp'
        ),
    )
)
# Dungeon HUD: the status banner 待机中 under the character, native auto battle waits with no enemy in reach
COMBAT_STANDBY = Asset(
    path=_path_, name='COMBAT_STANDBY',
    search=(600, 530, 720, 590),
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(625, 551, 677, 570), color=(125, 140, 190)
            # source='~d_041510.webp'
        ),
        Template(
            lang='jp', area=(619, 546, 681, 574), color=(112, 125, 184)
            # source='~040_loaded.webp'
        ),
    )
)
# Banner above the HP bar, 玩家接管中, the player moved the joystick and has the control for a moment
COMBAT_TAKEOVER = Asset(
    path=_path_, name='COMBAT_TAKEOVER',
    search=(590, 535, 720, 585),
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(609, 552, 674, 569), color=(216, 182, 144)
            # source='~s1_walk1.webp'
        ),
        Template(
            lang='jp', area=(593, 551, 716, 571), color=(202, 168, 126)
            # source='~l2_take_01.webp'
        ),
    )
)
# Boss entrance cutscene: the SKIP pill at the top right
CUTSCENE_SKIP = Asset(
    path=_path_, name='CUTSCENE_SKIP',
    button=(1149, 20, 1256, 60),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1164, 28, 1240, 50), color=(67, 71, 66)
            # source='~weekly_i_repeat_arena.webp'
        ),
    )
)
