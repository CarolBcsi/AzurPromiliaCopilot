from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/home/sale'

# 货品出售: the title 我的背包 of the stock panel (left of the cart)
SALE_CHECK = Asset(
    path=_path_, name='SALE_CHECK',
    template=lambda: (
        Template(
            lang='jp', area=(438, 127, 548, 152), color=(187, 182, 168)
            # source='~jp_sale_page.webp'
        ),
        Template(
            area=(446, 130, 537, 155), color=(170, 165, 151)
            # source='~cn_sale_page.webp'
        ),
    )
)
# 货品出售: the button 出售 under the cart
SALE_CONFIRM = Asset(
    path=_path_, name='SALE_CONFIRM',
    button=(930, 562, 1190, 604),
    template=lambda: (
        Template(
            lang='jp', area=(1036, 573, 1076, 595), color=(206, 177, 92)
            # source='~jp_sale_page.webp'
        ),
        Template(
            area=(1038, 574, 1074, 594), color=(208, 180, 94)
            # source='~cn_sale_page.webp'
        ),
    )
)
# 货品出售: 最大模式 ticked (green tick), a tap on a stack puts all of it into the cart
SALE_MAX_MODE = Asset(
    path=_path_, name='SALE_MAX_MODE',
    template=lambda: (
        Template(
            lang='jp', area=(661, 134, 760, 154), color=(174, 176, 159)
            # source='~jp_sale_page.webp'
        ),
        Template(
            area=(673, 134, 757, 154), color=(171, 174, 157)
            # source='~cn_sale_page.webp'
        ),
    )
)
# The close X of the daily 财报 (market report) and 出货结算 (shipment settlement) that cover 货品出售 on its first open of a game day
SALE_REPORT_CLOSE = Asset(
    path=_path_, name='SALE_REPORT_CLOSE',
    search=(1127, 22, 1253, 100),
    button=(1200, 47, 1238, 85),
    template=lambda: (
        Template(
            area=(1205, 52, 1233, 80), color=(52, 56, 59)
            # source='~cn_sale_report.webp'
        ),
    )
)
# 货品出售: the switch 按涨幅进行排序 off; the button is its 开启 half
SALE_SORT_OFF = Asset(
    path=_path_, name='SALE_SORT_OFF',
    button=(762, 606, 812, 629),
    template=lambda: (
        Template(
            lang='jp', area=(762, 607, 866, 628), color=(202, 199, 194)
            # source='~jp_sale_page.webp'
        ),
        Template(
            area=(762, 607, 866, 628), color=(206, 203, 200)
            # source='~cn_sale_page.webp'
        ),
    )
)
# 货品出售: the title 货品出售 of the cart panel
SALE_TITLE = Asset(
    path=_path_, name='SALE_TITLE',
    template=lambda: (
        Template(
            lang='jp', area=(934, 110, 1046, 138), color=(176, 170, 156)
            # source='~jp_sale_page.webp'
        ),
        Template(
            area=(936, 113, 1022, 138), color=(172, 166, 152)
            # source='~cn_sale_page.webp'
        ),
    )
)
