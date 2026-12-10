from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/home/food'

# Food table: the title 奇波餐桌
FOOD_CHECK = Asset(
    path=_path_, name='FOOD_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(47, 99, 150, 129), color=(144, 143, 137)
            # source='~food_panel_ready.webp'
        ),
        Template(
            lang='jp', area=(50, 96, 178, 128), color=(134, 133, 129)
            # source='~page_home_food.webp'
        ),
    )
)
# Food table inventory: lower half of one quality star under a food icon, counted to tell the quality
FOOD_STAR = Asset(
    path=_path_, name='FOOD_STAR',
    match=Template.match_template_luma,
    similarity=0.8,
    template=lambda: (
        Template(
            area=(148, 639, 158, 646), color=(183, 194, 203)
            # source='~food.webp'
        ),
    )
)
