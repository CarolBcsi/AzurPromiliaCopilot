from alasio.assets.template import Asset, Template


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m dev_tools.button_extract ```

_path_ = 'assets/kibo/card'

# Star-link card column, the ring and the black kibo of the selected card, drawn bigger
CARD_BIG = Asset(
    path=_path_, name='CARD_BIG',
    search=(25, 120, 115, 640),
    match=Template.match_template_luma,
    similarity=0.75,
    template=lambda: (
        Template(
            area=(49, 182, 92, 232), color=(79, 104, 88)
            # source='~starlink_cards.webp'
        ),
    )
)
# Star-link card column, the ring and the black kibo of a card that is not selected, every card has them
CARD_SMALL = Asset(
    path=_path_, name='CARD_SMALL',
    search=(25, 120, 115, 640),
    match=Template.match_template_luma,
    similarity=0.75,
    template=lambda: (
        Template(
            area=(49, 298, 76, 333), color=(82, 109, 116)
            # source='~starlink_cards.webp'
        ),
    )
)
