from dataclasses import dataclass
from typing import ClassVar, Tuple

from module.ocr.keyword import Keyword


@dataclass(repr=False, eq=False)
class DuelArea(Keyword):
    """A region level of the kibo duels (kibo_duel_area_level), named 新芽山谷·Ⅱ"""
    instances: ClassVar = {}

    # 1 新芽山谷, 2 弗利斯城邦
    area: int
    level: int
    # Region duel exp from this level to the next, 0 at the top
    exp: int
    # 秘虹晶 of the level reward
    crystals: int
    # ((type, id, amount), ...) of the level reward
    reward: Tuple[tuple, ...]


@dataclass(repr=False, eq=False)
class DuelStage(Keyword):
    """
    A kibo duel against a duelist of the world (kibo_duel row), cn/jp is the duelist's name.
    A duelist has a stage per tier (燎焰: 1001 简单难度 at tier I, 1079 普通难度 at tier VIII).
    """
    instances: ClassVar = {}

    # 'region' (地区挑战, 1001-1100) or 'commission' (挑战委托 chapters, 2001-2090)
    kind: str
    # 1 新芽山谷, 2 弗利斯城邦
    area: int
    # Region level the duelist offers this stage at (0 for the commissions)
    tier: int
    recommend_level: int
    difficulty: str
    difficulty_jp: str
    # The duelist in the world: world_spawner id, map plane and (x, z); plane 0 if not placed in a known map
    spawner: int
    plane: int
    position: Tuple[float, float]
    # Every placement of him in that plane, `position` first (a layer of the map may put him elsewhere)
    positions: Tuple[Tuple[float, float], ...]
    # He strolls about his place (尼多 around his boat): look for him around it
    wanders: bool
    # Height (y) of `position`: 赫露娅 stands on a bridge 161.8 m up, the ground under it is no way to her
    height: float
    # A trial lineup (试用对决阵容) comes with the stage, own kibo fill its empty slots
    trial: bool
    # First win loot
    kibo_exp: int
    region_exp: int
    # Region level from which auto battle is allowed, 0 if never
    auto_tier: int
    # Kibo species of the opponent's deck
    enemies: Tuple[int, ...]
