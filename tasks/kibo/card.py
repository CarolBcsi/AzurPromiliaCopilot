"""
星结卡, the cards a capture throws.

The card items are generated item keywords (`tasks/item/keywords`, type 410); what makes one card
better than another is its catch modulus in the game table pet_catchitem, which has no keyword
of its own: the nine cards and their moduli are listed here, weakest first.
幻彩的星结卡 (always succeeds, turns the kibo 星彩 or 异色) is bought with 幻彩流砂 and never thrown
by APC, it is not in the list.

On screen the card column of star-link mode draws each card in the colour of its family, the
second card of a family (精美, 出众, 卓然, 无瑕) with an ornate silver frame (pet_catchitem.cardBgImg,
tex_battle_bg_card_<n>). The column lists the cards the account has, weakest first.
"""
from dataclasses import dataclass
from functools import cached_property

from tasks.item.keywords import Item

# Card families by the colour of the card, in the order of the column
FAMILIES = ('white', 'green', 'blue', 'purple', 'gold')


@dataclass(frozen=True)
class StarlinkCard:
    # Item id of the card (common_item)
    item_id: int
    # catchModulus of pet_catchitem, the success rate grows with it
    modulus: int
    # Colour of the card, one of FAMILIES
    family: str

    @cached_property
    def item(self) -> Item:
        return Item.instances[self.item_id]

    @property
    def name(self):
        return self.item.name

    def __str__(self):
        return f'StarlinkCard({self.item.cn})'

    __repr__ = __str__


# pet_catchitem, by rarityOrder. subId of the item is the pet_catchitem type
CARDS = (
    StarlinkCard(1000001, 20, 'white'),  # 普通的星结卡
    StarlinkCard(1000002, 28, 'green'),  # 奇特的星结卡
    StarlinkCard(1000007, 40, 'green'),  # 精美的星结卡
    StarlinkCard(1000003, 48, 'blue'),  # 珍贵的星结卡
    StarlinkCard(1000008, 58, 'blue'),  # 出众的星结卡
    StarlinkCard(1000004, 68, 'purple'),  # 闪耀的星结卡
    StarlinkCard(1000006, 78, 'purple'),  # 卓然的星结卡
    StarlinkCard(1000005, 90, 'gold'),  # 鎏光的星结卡
    StarlinkCard(1000009, 115, 'gold'),  # 无瑕的星结卡
)
CARD_BY_NAME = {card.name: card for card in CARDS}


def family_cards(family):
    """
    Returns:
        list[StarlinkCard]: Cards of a colour, weakest first
    """
    return [card for card in CARDS if card.family == family]
