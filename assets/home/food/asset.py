from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/home/food'

# Food table inventory: apple
FOOD_APPLE = Asset(
    path=_path_, name='FOOD_APPLE',
    search=(100, 570, 1130, 660),
    template=lambda: (
        Template(
            area=(594, 588, 666, 644), color=(186, 150, 135)
            # source='~food_panel_ready.webp'
        ),
    )
)
# Food table inventory: blueberry
FOOD_BLUEBERRY = Asset(
    path=_path_, name='FOOD_BLUEBERRY',
    search=(100, 570, 1130, 660),
    template=lambda: (
        Template(
            area=(356, 588, 428, 644), color=(173, 173, 199)
            # source='~food_panel_ready.webp'
        ),
    )
)
# Food table inventory: 波波饼
FOOD_BREAD = Asset(
    path=_path_, name='FOOD_BREAD',
    search=(100, 570, 1130, 660),
    template=lambda: (
        Template(
            area=(118, 592, 190, 640), color=(214, 202, 174)
            # source='~food_panel_ready.webp'
        ),
    )
)
# Food table: the title 奇波餐桌
FOOD_CHECK = Asset(
    path=_path_, name='FOOD_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(47, 99, 150, 129), color=(144, 143, 137)
            # source='~food_panel_ready.webp'
        ),
    )
)
# Food table inventory: red mushroom
FOOD_MUSHROOM = Asset(
    path=_path_, name='FOOD_MUSHROOM',
    search=(100, 570, 1130, 660),
    template=lambda: (
        Template(
            area=(237, 588, 309, 644), color=(214, 175, 164)
            # source='~food_panel_ready.webp'
        ),
    )
)
# Food table inventory: green sprout fruit
FOOD_SPROUT = Asset(
    path=_path_, name='FOOD_SPROUT',
    search=(100, 570, 1130, 660),
    template=lambda: (
        Template(
            area=(475, 588, 547, 644), color=(189, 203, 157)
            # source='~food_panel_ready.webp'
        ),
    )
)
