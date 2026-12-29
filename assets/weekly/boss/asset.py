from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/weekly/boss'

# Weekly remnant, the picture on the card of 暗焰兽, the same one in every language
WEEKLY_CARD_1 = Asset(
    path=_path_, name='WEEKLY_CARD_1',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(150, 590, 250, 626), color=(114, 118, 133)
            # source='~weekly_cards_left_jp.webp'
        ),
    )
)
# Weekly remnant, the picture on the card of 双翼之舞
WEEKLY_CARD_2 = Asset(
    path=_path_, name='WEEKLY_CARD_2',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(430, 590, 530, 626), color=(133, 152, 172)
            # source='~weekly_cards_left_jp.webp'
        ),
    )
)
# Weekly remnant, the picture on the card of 灾陨者
WEEKLY_CARD_3 = Asset(
    path=_path_, name='WEEKLY_CARD_3',
    match=Template.match_template_luma,
    template=lambda: (
        Template(
            area=(440, 590, 540, 626), color=(134, 115, 155)
            # source='~weekly_cards_right_jp.webp'
        ),
    )
)
