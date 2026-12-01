from dataclasses import dataclass
from typing import ClassVar, Dict, Optional

from module.ocr.keyword import Keyword

# Shared by every generated keyword module: an item reference is (table, id, amount)
# table: 'common_item' or 'currency', id: int, amount: int or None
ItemRef = tuple


@dataclass(repr=False, eq=False)
class ItemBase(Keyword):
    # Game table of this row
    table: ClassVar[str] = ''

    # Item quality / rarity, 0 if not set
    quality: int
    # Item type id of the game table
    type: int
    # Icon path in the game, e.g. 'UI/Icon/Item/tex_icon_item_seed01.png'
    icon: str
    # Icon template in this repo, e.g. 'assets/item/icons/f6905d27cea8f482.webp', '' if not exported
    icon_file: str

    @property
    def key(self):
        return f'{self.table}:{self.id}'


@dataclass(repr=False, eq=False)
class Item(ItemBase):
    """A row of the game table common_item"""
    table: ClassVar[str] = 'common_item'


@dataclass(repr=False, eq=False)
class Currency(ItemBase):
    """A row of the game table currency (stamina 原初之流 is Currency 3)"""
    table: ClassVar[str] = 'currency'


TABLES: Dict[str, type] = {'common_item': Item, 'currency': Currency}


def resolve_item(ref) -> Optional[ItemBase]:
    """
    Args:
        ref: (table, id, amount) or (table, id) or 'table:id'

    Returns:
        Item, Currency, or None if the row is not generated
    """
    if isinstance(ref, str):
        table, _, ident = ref.partition(':')
    else:
        table, ident = ref[0], ref[1]
    cls = TABLES.get(table)
    if cls is None:
        return None
    # Importing the generated module registers the instances
    from tasks.item import keywords  # noqa: F401
    return cls.instances.get(int(ident))
