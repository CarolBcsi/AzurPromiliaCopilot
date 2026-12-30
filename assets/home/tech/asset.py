from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/home/tech'

# Main menu: 心得
MENU_GOTO_TECH = Asset(
    path=_path_, name='MENU_GOTO_TECH',
    button=(195, 632, 260, 686),
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(205, 664, 250, 684), color=(73, 74, 73)
            # source='~160505_menu.webp'
        ),
        Template(
            lang='jp', area=(206, 663, 246, 685), color=(84, 85, 85)
            # source='~jp_menu_tech.webp'
        ),
    )
)
# 家园心得: the title over the scene
TECH_CHECK = Asset(
    path=_path_, name='TECH_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(108, 610, 207, 632), color=(161, 172, 159)
            # source='~160515_xinde0.webp'
        ),
        Template(
            lang='jp', area=(101, 610, 217, 632), color=(171, 181, 169)
            # source='~jp_tech_landing.webp'
        ),
        Template(
            frame=2, area=(838, 326, 872, 348), color=(207, 202, 199)
            # source='~cn_xinde0.webp'
        ),
        Template(
            lang='jp', frame=2, area=(839, 327, 872, 346), color=(194, 191, 188)
            # source='~jp_tech_landing2.webp'
        ),
    )
)
# 家园心得: X
TECH_CLOSE = Asset(
    path=_path_, name='TECH_CLOSE',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1222, 24, 1252, 52), color=(203, 214, 217)
            # source='~160515_xinde0.webp'
        ),
    )
)
# 家园心得: card 工业
TECH_GOTO_TREE_1 = Asset(
    path=_path_, name='TECH_GOTO_TREE_1',
    button=(645, 115, 890, 355),
    template=lambda: (
        Template(
            area=(838, 326, 872, 348), color=(207, 202, 199)
            # source='~160515_xinde0.webp'
        ),
        Template(
            lang='jp', area=(839, 327, 872, 346), color=(194, 191, 188)
            # source='~jp_tech_landing.webp'
        ),
    )
)
# 家园心得: card 农牧
TECH_GOTO_TREE_2 = Asset(
    path=_path_, name='TECH_GOTO_TREE_2',
    button=(940, 85, 1185, 325),
    template=lambda: (
        Template(
            area=(1132, 297, 1168, 319), color=(193, 196, 183)
            # source='~160515_xinde0.webp'
        ),
        Template(
            lang='jp', area=(1135, 296, 1168, 314), color=(172, 176, 164)
            # source='~jp_tech_landing.webp'
        ),
    )
)
# 家园心得: card 冒险
TECH_GOTO_TREE_3 = Asset(
    path=_path_, name='TECH_GOTO_TREE_3',
    button=(845, 390, 1090, 630),
    template=lambda: (
        Template(
            area=(1040, 600, 1078, 622), color=(187, 194, 197)
            # source='~160515_xinde0.webp'
        ),
        Template(
            lang='jp', area=(1039, 601, 1071, 619), color=(167, 175, 178)
            # source='~jp_tech_landing.webp'
        ),
    )
)
# 心得 node panel: 学习, the panel opens right or left of its node
TECH_LEARN = Asset(
    path=_path_, name='TECH_LEARN',
    search=(380, 500, 960, 690),
    button=(660, 640, 910, 673),
    template=lambda: (
        Template(
            area=(810, 645, 850, 668), color=(223, 191, 99)
            # source='~160634_node_panel.webp'
        ),
        Template(
            lang='jp', area=(840, 645, 907, 667), color=(209, 178, 92)
            # source='~jp_tech_panel.webp'
        ),
    )
)
# 心得 node panel: -能力- over its name, right or left of the node
TECH_PANEL = Asset(
    path=_path_, name='TECH_PANEL',
    search=(380, 140, 960, 330),
    template=lambda: (
        Template(
            area=(655, 294, 694, 305), color=(229, 217, 201)
            # source='~160634_node_panel.webp'
        ),
        Template(
            lang='jp', area=(700, 293, 742, 307), color=(228, 219, 202)
            # source='~jp_tech_panel.webp'
        ),
    )
)
# 心得 tree: 搜索节点 on the card
TECH_TREE_CHECK = Asset(
    path=_path_, name='TECH_TREE_CHECK',
    template=lambda: (
        Template(
            area=(130, 608, 180, 626), color=(197, 189, 180)
            # source='~160524_xinde_ind.webp'
        ),
        Template(
            lang='jp', area=(105, 604, 193, 629), color=(197, 190, 181)
            # source='~jp_tech_tree.webp'
        ),
    )
)
