"""
星结卡, the cards a capture throws: the generated StarlinkCardKind keywords (pet_catchitem, tasks/kibo/keywords).
What makes one card better than another is its catch value `power`; 幻彩的星结卡 (`fixed`, always succeeds, turns
the kibo 星彩 or 异色) is bought with 幻彩流砂 and never thrown by APC, it is not in CARDS.

On screen the card column of star-link mode draws each card in the colour of its quality, the second card of a
colour (精美, 出众, 卓然, 无瑕) with an ornate silver frame (pet_catchitem.cardBgImg, tex_battle_bg_card_<n>). The
column lists the cards the account has, weakest first.
"""
from tasks.kibo.keywords import StarlinkCardKind

# Card families by the colour of the card, in the order of the column
FAMILIES = StarlinkCardKind.QUALITY_COLOURS
# The cards APC may throw, weakest first
CARDS = tuple(sorted((card for card in StarlinkCardKind.instances.values() if not card.fixed),
                     key=lambda card: card.rarity_order))


def family_cards(family):
    """
    Returns:
        list[StarlinkCardKind]: Cards of a colour, weakest first
    """
    return [card for card in CARDS if card.colour == family]
