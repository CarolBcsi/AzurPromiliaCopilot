from dataclasses import dataclass
from typing import ClassVar, Tuple

from module.ocr.keyword import Keyword


@dataclass(repr=False, eq=False)
class CrisisDifficulty(Keyword):
    """A difficulty of 危机讨伐, from dungeon_crisiscrusade_info"""
    instances: ClassVar = {}

    difficulty: int
    # Player level required to open this difficulty
    unlock_level: int


@dataclass(repr=False, eq=False)
class CrisisStage(Keyword):
    """A stage of 危机讨伐 (dungeon_crisiscrusade row)"""
    instances: ClassVar = {}

    # 'regular' or 'surprise'
    kind: str
    difficulty: int
    recommended_level: int
    dungeon_id: int
    sort: int
    # ((table, id, amount), ...), e.g. (('currency', 411, 1),) = 1 晶钥石
    cost: Tuple[tuple, ...]
    reward_preview: Tuple[tuple, ...]
    unlock: str
    # Elements of the stage's enemies (Element / element_type ids), the boss first; () if not known
    enemy_elements: Tuple[int, ...] = ()
