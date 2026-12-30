from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/data_update'

# Bag: the title 背包
BAG_CHECK = Asset(
    path=_path_, name='BAG_CHECK',
    template=lambda: (
        Template(
            area=(77, 28, 121, 54), color=(99, 100, 100)
            # source='~menu_bag.webp'
        ),
        Template(
            lang='jp', area=(66, 21, 146, 56), color=(51, 52, 52)
            # source='~page_bag.webp'
        ),
    )
)
# Main menu: the label 背包 of the bag entry
MENU_GOTO_BAG = Asset(
    path=_path_, name='MENU_GOTO_BAG',
    button=(738, 630, 792, 688),
    match=Template.match_template_luma_glyph,
    template=lambda: (
        Template(
            area=(746, 662, 783, 685), color=(98, 100, 99)
            # source='~main_menu_3.webp'
        ),
        Template(
            lang='jp', area=(729, 658, 798, 689), color=(53, 55, 59)
            # source='~042_menu2.webp'
        ),
    )
)
