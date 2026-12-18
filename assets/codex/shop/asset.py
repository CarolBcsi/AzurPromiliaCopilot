from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/codex/shop'

# 特殊兑换, 全部购买 of the selected goods
SHOP_BUY = Asset(
    path=_path_, name='SHOP_BUY',
    button=(1052, 640, 1266, 682),
    template=lambda: (
        Template(
            area=(1121, 648, 1197, 670), color=(199, 170, 88)
            # source='~shop_buy_selected.webp'
        ),
        Template(
            lang='jp', area=(1111, 647, 1204, 669), color=(208, 179, 93)
            # source='~jp_world_shop_panel.webp'
        ),
    )
)
# 特殊兑换 of 夏露露村's 村长, the title of the shop panel
SHOP_CHECK = Asset(
    path=_path_, name='SHOP_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(240, 104, 352, 137), color=(103, 104, 101)
            # source='~shop2.webp'
        ),
        Template(
            lang='jp', area=(235, 100, 356, 140), color=(126, 117, 108)
            # source='~jp_ac_8fe29446.webp'
        ),
    )
)
# 特殊兑换, the 精致的贝壳 icon of the cost 消耗 of the selected goods
SHOP_COST_SHELL = Asset(
    path=_path_, name='SHOP_COST_SHELL',
    template=lambda: (
        Template(
            area=(694, 650, 711, 670), color=(131, 134, 176)
            # source='~shop_buy_selected.webp'
        ),
    )
)
# 特殊兑换, the 精致的贝壳 icon of the balance at the top right
SHOP_SHELL = Asset(
    path=_path_, name='SHOP_SHELL',
    template=lambda: (
        Template(
            area=(1050, 26, 1071, 48), color=(163, 165, 214)
            # source='~shop2.webp'
        ),
    )
)
