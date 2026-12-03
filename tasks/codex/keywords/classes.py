import re
from dataclasses import dataclass
from typing import ClassVar, Optional, Tuple

from module.ocr.keyword import Keyword

# NO.12A on a card of the codex; OCR reads the dot as a comma or drops it, the O as a 0
REGEX_LABEL = re.compile(r'N[O0]\W*(\d{1,3})\s*([A-Z]?)', re.IGNORECASE)


@dataclass(repr=False, eq=False)
class CodexEntry(Keyword):
    """A card of 星临图志, the kibo codex: one kibo species (pet iconographyNum, iconographyNumSuffix)"""
    instances: ClassVar = {}

    # NO. of the card, e.g. 12 and 'A' for NO.12A
    number: int
    suffix: str
    # KiboSpecies id, also the id of the entry
    species: int
    # Place of the card in the codex, 0 for the first one (cards are sorted by number and suffix)
    order: int
    # A special variant (isSpecial), the suffixed cards
    special: bool

    @property
    def label(self):
        return f'NO.{self.number}{self.suffix}'

    @property
    def species_keyword(self):
        from tasks.kibo.keywords import KiboSpecies
        return KiboSpecies.instances[self.species]

    @classmethod
    def ordered(cls):
        """
        Returns:
            list[CodexEntry]: In the order of the codex
        """
        return sorted(cls.instances.values(), key=lambda e: e.order)

    @classmethod
    def find_label(cls, text) -> Optional['CodexEntry']:
        """
        Args:
            text (str): OCR of the label of a card, e.g. 'NO.12A', 'N0.12'

        Returns:
            CodexEntry | None:
        """
        found = REGEX_LABEL.search(str(text).replace(' ', ''))
        if not found:
            return None
        number, suffix = int(found.group(1)), found.group(2).upper()
        for entry in cls.instances.values():
            if entry.number == number and entry.suffix == suffix:
                return entry
        return None


@dataclass(repr=False, eq=False)
class EggHatch(Keyword):
    """What a kibo egg (pet_egg) hatches, as its texts tell; the id is the KiboEgg id"""
    instances: ClassVar = {}

    # KiboEgg id
    egg: int
    # KiboSpecies ids the egg names, e.g. (500020,) for 小雪狼蛋, six for 曦光之蛋, () for a random egg
    species: Tuple[int, ...]
    # True if the egg always hatches one of them; False for a hint (似乎含有…的气息) or a pity count
    # (必定在六次孵化之内获得…), the element of the egg decides the rest
    sure: bool

    @property
    def egg_keyword(self):
        from tasks.kibo.keywords import KiboEgg
        return KiboEgg.instances[self.egg]


@dataclass(repr=False, eq=False)
class CodexShopEgg(Keyword):
    """An egg of 特殊兑换, the shop of 夏露露村's 村长 (shop 130100), e.g. 小雪狼蛋"""
    instances: ClassVar = {}

    shop: int
    # KiboEgg id
    egg: int
    # (table, id, amount) one costs, e.g. ('common_item', 502002, 75): 75 精致的贝壳
    cost: tuple
    # Purchases until the refresh
    limit: int
    # (refreshType, refreshTypeParam) of the table, (5, '1') is weekly
    refresh: tuple
    order: int

    @property
    def egg_keyword(self):
        from tasks.kibo.keywords import KiboEgg
        return KiboEgg.instances[self.egg]

    @property
    def hatch(self) -> EggHatch:
        return EggHatch.instances[self.egg]
