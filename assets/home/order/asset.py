from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/home/order'

# Order board: header label 订单上限 (moves with the width of the count)
ORDER_CHECK = Asset(
    path=_path_, name='ORDER_CHECK',
    search=(725, 55, 875, 92),
    template=lambda: (
        Template(
            area=(759, 64, 839, 83), color=(138, 131, 117)
            # source='~orders_ready.webp'
        ),
        Template(
            lang='jp', area=(751, 59, 826, 87), color=(126, 118, 106)
            # source='~Home.webp'
        ),
    )
)
# Order card, the label 提交材料 above the material of a card; the title, the counter and the reward are read relative to it
ORDER_MATERIAL = Asset(
    path=_path_, name='ORDER_MATERIAL',
    search=(420, 100, 1250, 612),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(502, 266, 557, 280), color=(195, 189, 179)
            # source='~orders_ready.webp'
        ),
        Template(
            lang='jp', area=(483, 259, 575, 285), color=(215, 211, 202)
            # source='~page_home_order.webp'
        ),
    )
)
# Order card: the refresh icon at the top right of a card, 92 px right of and 114 px above the label 提交材料; spends one of 总刷新次数 to replace the order
ORDER_REFRESH = Asset(
    path=_path_, name='ORDER_REFRESH',
    search=(572, 310, 617, 355),
    template=lambda: (
        Template(
            area=(582, 320, 607, 345), color=(166, 157, 139)
            # source='~order_none.webp'
        ),
    )
)
# Order board: the gold 提交订单 button of an order that can be submitted
ORDER_SUBMIT = Asset(
    path=_path_, name='ORDER_SUBMIT',
    search=(420, 100, 1250, 630),
    button=(862, 378, 1012, 406),
    template=lambda: (
        Template(
            area=(906, 382, 968, 402), color=(213, 184, 95)
            # source='~orders_ready.webp'
        ),
        Template(
            lang='jp', area=(503, 471, 563, 495), color=(227, 197, 102), button=(459, 467, 609, 495)
            # source='~jp_order_board.webp'
        ),
    )
)
