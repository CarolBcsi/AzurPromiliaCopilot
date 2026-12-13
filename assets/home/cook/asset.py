from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/home/cook'

# Building management: the title 建筑管理
BUILDING_CHECK = Asset(
    path=_path_, name='BUILDING_CHECK',
    template=lambda: (
        Template(
            area=(41, 25, 165, 55), color=(209, 205, 198)
            # source='~production_buildings.webp'
        ),
        Template(
            lang='jp', area=(70, 21, 167, 56), color=(209, 206, 199)
            # source='~page_home_building.webp'
        ),
    )
)
# Building management: label NO.5 烹饪锅 of the cooking pot tile
BUILDING_GOTO_COOK = Asset(
    path=_path_, name='BUILDING_GOTO_COOK',
    button=(450, 470, 640, 560),
    template=lambda: (
        Template(
            area=(462, 405, 534, 450), color=(203, 196, 182)
            # source='~production_buildings.webp'
        ),
        Template(
            lang='jp', area=(472, 425, 526, 453), color=(201, 194, 180)
            # source='~jp_ac_b0e11920.webp'
        ),
    )
)
# Cooking pot: the title 烹饪锅
COOK_CHECK = Asset(
    path=_path_, name='COOK_CHECK',
    template=lambda: (
        Template(
            area=(118, 128, 188, 152), color=(191, 189, 175)
            # source='~cooking_finished.webp'
        ),
        Template(
            lang='jp', area=(118, 125, 190, 154), color=(196, 194, 182)
            # source='~0012.webp'
        ),
    )
)
# Cooking queue: 制作完成! of a finished row, the click is the basket of that row
COOK_FINISHED = Asset(
    path=_path_, name='COOK_FINISHED',
    search=(150, 370, 345, 645),
    button=(300, 372, 332, 400),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(228, 408, 296, 426), color=(96, 79, 43)
            # source='~cooking_finished.webp'
        ),
        Template(
            lang='jp', area=(223, 403, 272, 430), color=(73, 65, 45)
            # source='~jp_cook_done.webp'
        ),
    )
)
# Cooking queue: 空闲中 of an idle row
COOK_IDLE = Asset(
    path=_path_, name='COOK_IDLE',
    search=(150, 370, 345, 645),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(227, 461, 273, 480), color=(83, 81, 77)
            # source='~cooking_finished.webp'
        ),
        Template(
            lang='jp', area=(226, 394, 276, 416), color=(75, 75, 71)
            # source='~0012.webp'
        ),
    )
)
# Cooking pot: the + of the quantity row
COOK_PLUS = Asset(
    path=_path_, name='COOK_PLUS',
    template=lambda: (
        Template(
            area=(1062, 538, 1096, 560), color=(105, 106, 109)
            # source='~cooking_finished.webp'
        ),
    )
)
# Cooking pot: 开始生产
COOK_START = Asset(
    path=_path_, name='COOK_START',
    button=(862, 592, 1146, 626),
    template=lambda: (
        Template(
            area=(1044, 599, 1111, 619), color=(107, 109, 110)
            # source='~cooking_finished.webp'
        ),
        Template(
            lang='jp', area=(1034, 596, 1122, 622), color=(104, 106, 107)
            # source='~0012.webp'
        ),
    )
)
# Cooking pot recipe card: name 普通小份波波饼
RECIPE_BISCUIT = Asset(
    path=_path_, name='RECIPE_BISCUIT',
    template=lambda: (
        Template(
            area=(868, 148, 999, 168), color=(195, 190, 180)
            # source='~cooking_finished.webp'
        ),
        Template(
            lang='jp', area=(863, 138, 982, 160), color=(218, 213, 204)
            # source='~jp_ac_8b04a99f.webp'
        ),
    )
)
# Cooking pot recipe grid: the cell of 小份波波饼
RECIPE_BISCUIT_CELL = Asset(
    path=_path_, name='RECIPE_BISCUIT_CELL',
    search=(345, 170, 825, 640),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(400, 212, 462, 262), color=(193, 193, 173)
            # source='~cooking_finished.webp'
        ),
    )
)
