from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/event/delivery'

# Icon of the title of the hand-in page of an event of type 30 (栗栗花的大计划)
DELIVERY_CHECK = Asset(
    path=_path_, name='DELIVERY_CHECK',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(42, 24, 76, 56), color=(176, 168, 148)
            # source='~delivery_open.webp'
        ),
    )
)
# The mark of a delivery that was handed in, on its tab I to VII
DELIVERY_DONE = Asset(
    path=_path_, name='DELIVERY_DONE',
    search=(1145, 100, 1210, 560),
    match=Template.match_template_luma,
    similarity=0.8,
    template=lambda: (
        Template(
            area=(1168, 135, 1188, 155), color=(208, 195, 146)
            # source='~delivery_done.webp'
        ),
    )
)
# The arrow of 前往查看 on the tab of an event of type 30, leads to its hand-in page, before its quest is done to the quest log
DELIVERY_GOTO = Asset(
    path=_path_, name='DELIVERY_GOTO',
    button=(940, 640, 1120, 660),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1167, 638, 1193, 661), color=(196, 134, 73)
            # source='~event_delivery_no_dot.webp'
        ),
        Template(
            lang='jp', area=(904, 640, 923, 659), color=(254, 181, 78)
            # source='~event_delivery_goto_jp.webp'
        ),
    )
)
# The lock of a delivery that is not open yet, on its tab
DELIVERY_LOCK = Asset(
    path=_path_, name='DELIVERY_LOCK',
    search=(1145, 100, 1210, 560),
    match=Template.match_template_luma,
    similarity=0.8,
    template=lambda: (
        Template(
            area=(1157, 383, 1179, 410), color=(184, 173, 155)
            # source='~delivery_done.webp'
        ),
    )
)
# Left end of the button 提交. It is grey once handed in (已交付), red with a countdown before the delivery opens
DELIVERY_SUBMIT = Asset(
    path=_path_, name='DELIVERY_SUBMIT',
    button=(800, 610, 1000, 630),
    template=lambda: (
        Template(
            area=(728, 600, 772, 641), color=(145, 138, 128)
            # source='~delivery_open.webp'
        ),
    )
)
