from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/home/ranch'

# Hub: label 奇波牧场
HOME_GOTO_RANCH = Asset(
    path=_path_, name='HOME_GOTO_RANCH',
    button=(1032, 588, 1106, 670),
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(1032, 647, 1108, 671), color=(99, 107, 91)
            # source='~160135_hub.webp'
        ),
        Template(
            lang='jp', area=(1031, 649, 1105, 671), color=(89, 97, 81)
            # source='~jp_hub_ranch.webp'
        ),
    )
)
# 牧场管理: the card of a kibo tapped, 产出列表
RANCH_CARD = Asset(
    path=_path_, name='RANCH_CARD',
    template=lambda: (
        Template(
            area=(551, 196, 607, 214), color=(209, 213, 189)
            # source='~160205_tap_kibo.webp'
        ),
        Template(
            lang='jp', area=(550, 195, 662, 211), color=(210, 215, 194)
            # source='~jp_ranch_card.webp'
        ),
    )
)
# 奇波牧场: the title 牧场
RANCH_CHECK = Asset(
    path=_path_, name='RANCH_CHECK',
    template=lambda: (
        Template(
            area=(70, 115, 120, 140), color=(144, 147, 147)
            # source='~160144_ranch0.webp'
        ),
        Template(
            lang='jp', area=(68, 113, 122, 142), color=(136, 137, 137)
            # source='~jp_ranch.webp'
        ),
    )
)
# 奇波牧场: 牧场管理
RANCH_GOTO_MANAGE = Asset(
    path=_path_, name='RANCH_GOTO_MANAGE',
    button=(1118, 585, 1204, 682),
    template=lambda: (
        Template(
            area=(1124, 660, 1196, 681), color=(113, 124, 114)
            # source='~160144_ranch0.webp'
        ),
        Template(
            lang='jp', area=(1121, 658, 1197, 681), color=(114, 125, 114)
            # source='~jp_ranch.webp'
        ),
    )
)
# 牧场管理: the title
RANCH_MANAGE_CHECK = Asset(
    path=_path_, name='RANCH_MANAGE_CHECK',
    template=lambda: (
        Template(
            area=(74, 25, 166, 53), color=(169, 175, 161)
            # source='~160154_manage0.webp'
        ),
        Template(
            lang='jp', area=(74, 25, 165, 52), color=(174, 180, 166)
            # source='~jp_ranch_manage.webp'
        ),
    )
)
