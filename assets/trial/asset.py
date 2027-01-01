from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/trial'

# The guide on the big map, 点击地图等级按钮
GUIDE_MAP_LEVEL = Asset(
    path=_path_, name='GUIDE_MAP_LEVEL',
    button=(48, 124, 268, 158),
    template=lambda: (
        Template(
            area=(354, 132, 486, 153), color=(187, 198, 208)
            # source='~153544_guide1.webp'
        ),
    )
)
# The guide after the first trial, 点击打开地图 next to the minimap
GUIDE_OPEN_MAP = Asset(
    path=_path_, name='GUIDE_OPEN_MAP',
    button=(80, 60, 180, 160),
    template=lambda: (
        Template(
            area=(324, 104, 424, 124), color=(186, 194, 202)
            # source='~153531_stuck.webp'
        ),
    )
)
# 当前地图等级, the level selected is the current one
LEVEL_CURRENT = Asset(
    path=_path_, name='LEVEL_CURRENT',
    template=lambda: (
        Template(
            area=(596, 590, 685, 608), color=(66, 78, 73)
            # source='~154632_diff_page3.webp'
        ),
        Template(
            lang='jp', area=(572, 590, 707, 609), color=(65, 73, 61)
            # source='~jp_level_page2.webp'
        ),
    )
)
# 启用该难度, the level selected is not the current one
LEVEL_ENABLE = Asset(
    path=_path_, name='LEVEL_ENABLE',
    button=(462, 620, 818, 662),
    template=lambda: (
        Template(
            area=(588, 628, 692, 652), color=(197, 169, 87)
            # source='~153639_diff_I.webp'
        ),
        Template(
            lang='jp', area=(545, 629, 735, 652), color=(194, 166, 85)
            # source='~jp_level_page1.webp'
        ),
    )
)
# The intro page 地图等级 the guide opens, closed by 关闭
LEVEL_INTRO = Asset(
    path=_path_, name='LEVEL_INTRO',
    button=(510, 612, 770, 650),
    template=lambda: (
        Template(
            area=(595, 78, 686, 102), color=(134, 150, 160)
            # source='~153612_guide3.webp'
        ),
    )
)
# The level page with I 初之星溯 selected, its name under the orb. On JP the plant in the orb too: the name is in
# another font on some clients
LEVEL_PAGE_1 = Asset(
    path=_path_, name='LEVEL_PAGE_1',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(596, 200, 688, 223), color=(125, 161, 188)
            # source='~153639_diff_I.webp'
        ),
        Template(
            lang='jp', area=(582, 197, 698, 223), color=(116, 152, 179)
            # source='~jp_level_page1.webp'
        ),
        Template(
            lang='jp', frame=2, area=(596, 50, 684, 130), color=(116, 134, 143), similarity=0.78
            # source='~jp_level_page1.webp'
        ),
    )
)
# The level page with II 启之星泉 selected
LEVEL_PAGE_2 = Asset(
    path=_path_, name='LEVEL_PAGE_2',
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(596, 200, 688, 223), color=(121, 164, 199)
            # source='~153734_fris_diff.webp'
        ),
        Template(
            lang='jp', area=(582, 197, 698, 223), color=(117, 161, 194)
            # source='~jp_level_page2.webp'
        ),
        Template(
            lang='jp', frame=2, area=(596, 50, 684, 130), color=(95, 136, 158), similarity=0.72
            # source='~jp_level_page2.webp'
        ),
    )
)
# The level page with III 跃之星涌 selected. On JP its plant too, frame 2 with the lock on it, frame 3 unlocked
LEVEL_PAGE_3 = Asset(
    path=_path_, name='LEVEL_PAGE_3',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(596, 200, 688, 223), color=(119, 156, 189)
            # source='~154632_diff_page3.webp'
        ),
        Template(
            lang='jp', area=(582, 197, 698, 223), color=(123, 159, 186)
            # source='~jp_level_page3.webp'
        ),
        Template(
            lang='jp', frame=2, area=(596, 50, 684, 130), color=(88, 106, 117), similarity=0.72
            # source='~jp_level_page3.webp'
        ),
        Template(
            lang='jp', frame=3, area=(596, 50, 684, 130), color=(111, 152, 182), similarity=0.72
            # source='~154632_diff_page3.webp'
        ),
    )
)
# 地图等级 I 初之星溯 on the button at the top left of the big map. On JP without the numeral, its font differs
MAP_LEVEL_1 = Asset(
    path=_path_, name='MAP_LEVEL_1',
    button=(48, 124, 268, 158),
    match=Template.match_template_luma,
    similarity=0.92,
    template=lambda: (
        Template(
            area=(60, 128, 166, 150), color=(89, 128, 124)
            # source='~154710_reverted_I.webp'
        ),
        Template(
            lang='jp', area=(98, 128, 184, 151), color=(91, 133, 142)
            # source='~jp_bigmap_level1.webp'
        ),
    )
)
# 地图等级 II 启之星泉 on the button at the top left of the big map
MAP_LEVEL_2 = Asset(
    path=_path_, name='MAP_LEVEL_2',
    button=(48, 124, 268, 158),
    match=Template.match_template_luma,
    similarity=0.92,
    template=lambda: (
        Template(
            area=(60, 128, 166, 150), color=(98, 132, 132)
            # source='~153721_fris_map.webp'
        ),
        Template(
            lang='jp', area=(98, 128, 184, 151), color=(110, 143, 140)
            # source='~jp_bigmap_level2.webp'
        ),
    )
)
# 地图等级 III 跃之星涌 on the button at the top left of the big map
MAP_LEVEL_3 = Asset(
    path=_path_, name='MAP_LEVEL_3',
    button=(48, 124, 268, 158),
    match=Template.match_template_luma,
    similarity=0.92,
    template=lambda: (
        Template(
            area=(60, 128, 166, 150), color=(101, 137, 134)
            # source='~154618_bigmap_after2.webp'
        ),
        Template(
            lang='jp', area=(98, 128, 184, 151), color=(114, 148, 144)
            # source='~jp_bigmap_level3.webp'
        ),
    )
)
# N秒后自动退出 at the top of a trial won, its goals done
TRIAL_AUTO_EXIT = Asset(
    path=_path_, name='TRIAL_AUTO_EXIT',
    search=(500, 20, 800, 58),
    match=Template.match_template_luma,
    similarity=0.68,
    template=lambda: (
        Template(
            area=(611, 31, 698, 46), color=(160, 166, 179)
            # source='~154415_walk.webp'
        ),
        Template(
            lang='jp', area=(556, 30, 738, 47), color=(147, 139, 105)
            # source='~jp_trial_won.webp'
        ),
    )
)
