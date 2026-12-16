from dataclasses import dataclass
from typing import ClassVar, Tuple

from module.ocr.keyword import Keyword

# common_item types of the boxes (common_item_type): 随机礼包, 自选礼包, 固定礼包
TYPE_RANDOM = 5
TYPE_SELECT = 6
TYPE_FIXED = 7
# The use type of the select boxes that are not of the type 自选礼包 (源金果): pick one of the list
USE_SELECT = 3


@dataclass(repr=False, eq=False)
class GiftBox(Keyword):
    """
    An item the bag opens (gift_boxes: common_item of type 随机礼包 / 自选礼包 / 固定礼包 and the other items with a gift
    list and a use), id and cn are the item's, e.g. 曦光回响礼盒
    """
    instances: ClassVar = {}

    # common_item.type: 5 随机礼包, 6 自选礼包, 7 固定礼包, others for 源金果 (330) and the 未开封的记忆 (356)
    type: int
    # common_item.useType, raw
    use_type: int
    # Bag tab (common_item_bag_type, 3 道具) and sub tab (31 the first one, 32 the second one), 0 if not in the bag
    bag: int
    sub_tab: int
    # ((table, id, amount), ...) as giftBagReward lists them: what a select box offers, what the others may give
    contents: Tuple[tuple, ...] = ()

    @property
    def kind(self) -> str:
        """'select' one of the contents, 'fixed' all of them, 'random' some of them"""
        if self.type == TYPE_SELECT or self.use_type == USE_SELECT:
            return 'select'
        if self.type == TYPE_FIXED:
            return 'fixed'
        return 'random'

    @property
    def in_bag(self) -> bool:
        return self.bag > 0
