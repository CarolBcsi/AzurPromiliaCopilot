"""
星结卡, the cards a capture throws.

The card items are generated item keywords (`tasks/item/keywords`, type 410); what makes one card
better than another is its catch modulus in the game table pet_catchitem, which has no keyword
of its own: the nine cards and their moduli are listed here, weakest first.
幻彩的星结卡 (always succeeds, turns the kibo 星彩 or 异色) is bought with 幻彩流砂 and never thrown
by APC, it is not in the list.
"""
from dataclasses import dataclass
from functools import cached_property

from tasks.item.keywords import Item


@dataclass(frozen=True)
class StarlinkCard:
    # Item id of the card (common_item)
    item_id: int
    # catchModulus of pet_catchitem, the success rate grows with it
    modulus: int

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
    StarlinkCard(1000001, 20),  # 普通的星结卡
    StarlinkCard(1000002, 28),  # 奇特的星结卡
    StarlinkCard(1000007, 40),  # 精美的星结卡
    StarlinkCard(1000003, 48),  # 珍贵的星结卡
    StarlinkCard(1000008, 58),  # 出众的星结卡
    StarlinkCard(1000004, 68),  # 闪耀的星结卡
    StarlinkCard(1000006, 78),  # 卓然的星结卡
    StarlinkCard(1000005, 90),  # 鎏光的星结卡
    StarlinkCard(1000009, 115),  # 无瑕的星结卡
)
CARD_BY_NAME = {card.name: card for card in CARDS}
