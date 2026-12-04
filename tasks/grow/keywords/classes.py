from dataclasses import dataclass
from typing import ClassVar, NamedTuple, Optional, Tuple

from module.ocr.keyword import Keyword


class LevelStep(NamedTuple):
    level: int
    # Experience from this level to the next one, 0 at the last level
    exp: int
    # 星识等级 the account needs to be at this level (condition 2004 of the game), 0 if none
    player_level: int


class RankStep(NamedTuple):
    """A breakthrough rank (突破) of a 灵子. Characters and kibo have none: their levels need a 星识等级, that is all"""
    rank: int
    # Highest level at this rank
    level_cap: int
    # Cost of the breakthrough to the next rank: ((table, id, amount), ...), () at the last rank
    cost: Tuple[tuple, ...]
    # Needed for the breakthrough to the next rank, 0 if none: the world level (condition 2009, see WorldDifficulty;
    # no 灵子 rank asks for one), 星识等级 (condition 2004)
    world_difficulty: int
    player_level: int


@dataclass(repr=False, eq=False)
class GrowLine(Keyword):
    """
    How one kind of thing levels up: 角色 (GrowLine_1), 奇波 (GrowLine_2), 灵子 of rarity 2 / 3 / 4
    (GrowLine_12 / 13 / 14). The game uses the same curve for every character and every kibo, the same curve and
    ranks for every 灵子 of a rarity. A character's or a kibo's level cap is the 星识等级 its levels need and nothing
    else (no breakthrough: the game's 临阶 ranks of a character need a level but cap none).
    """
    instances: ClassVar = {}

    # hero, kibo, soul
    kind: str
    # Rarity of the 灵子, 0 for heroes and kibo
    rarity: int
    levels: Tuple[LevelStep, ...]
    # Breakthrough ranks from the lowest, () if there are none (characters, kibo)
    ranks: Tuple[RankStep, ...]

    @classmethod
    def hero(cls) -> 'GrowLine':
        return cls.instances[1]

    @classmethod
    def kibo(cls) -> 'GrowLine':
        return cls.instances[2]

    @classmethod
    def soul(cls, rarity) -> 'GrowLine':
        return cls.instances[10 + rarity]

    @property
    def max_level(self) -> int:
        return self.levels[-1].level

    def step(self, level) -> LevelStep:
        return self.levels[min(max(level, 1), self.max_level) - 1]

    def level_limit(self, player_level, rank=None) -> int:
        """
        Args:
            player_level (int): 星识等级 of the account
            rank (int): Breakthrough rank, None to ignore the ranks

        Returns:
            int: Highest level that can be reached
        """
        limit = 1
        for step in self.levels:
            if step.player_level > player_level:
                break
            limit = step.level
        if rank is not None and self.ranks:
            limit = min(limit, self.rank_cap(rank))
        return limit

    def rank_cap(self, rank) -> int:
        for step in self.ranks:
            if step.rank == rank:
                return step.level_cap
        return self.max_level

    def rank_of_cap(self, cap) -> Optional[RankStep]:
        """The lowest rank whose level cap is `cap`, None if no rank has it"""
        for step in self.ranks:
            if step.level_cap == cap:
                return step
        return None

    def exp_to(self, level, exp, target) -> int:
        """
        Args:
            level (int): Current level
            exp (int): Experience already in the current level
            target (int): Level to reach

        Returns:
            int: Experience needed to reach `target`, 0 if already there
        """
        if target <= level:
            return 0
        need = sum(self.step(lv).exp for lv in range(level, min(target, self.max_level)))
        return max(need - exp, 0)

    def level_after(self, level, exp, add, limit) -> Tuple[int, int, int]:
        """
        Args:
            level (int): Current level
            exp (int): Experience already in the current level
            add (int): Experience added
            limit (int): Highest level allowed

        Returns:
            tuple[int, int, int]: (level, experience in that level, experience lost over the limit)
        """
        exp += add
        while level < limit:
            need = self.step(level).exp
            if need <= 0 or exp < need:
                break
            exp -= need
            level += 1
        if level >= limit:
            return level, 0, exp
        return level, exp, 0


@dataclass(repr=False, eq=False)
class ExpItem(Keyword):
    """An experience item: 星脉结晶 for characters and 灵子, 星语果 for kibo. The name is the item name."""
    instances: ClassVar = {}

    # common_item id
    item: int
    # Experience one item gives
    exp: int
    # hero_soul (characters and 灵子) or kibo
    target: str
    quality: int

    @classmethod
    def of(cls, target):
        """Experience items of a target, smallest first"""
        return sorted((i for i in cls.instances.values() if i.target == target), key=lambda i: i.exp)

    @property
    def item_keyword(self):
        from tasks.item.keywords import Item
        return Item.find(self.item)


@dataclass(repr=False, eq=False)
class WorldDifficulty(Keyword):
    """
    A world level (世界等级) of the game's world_difficulty table, e.g. 普通 (lv.1-lv.50): condition 2009
    (WorldDifficulty) is met when its level is at most the highest one whose task is finished. 1 and 2 have no task
    (met from the start); 3 .. 7 name server-side tasks the client has no row for. No character, kibo or 灵子 level
    cap uses it. Not a map's 世界难度 (world_difficulty_city, opened by the 群星的试炼 quests).
    """
    instances: ClassVar = {}

    # Level range of the enemies, e.g. 'lv.1-lv.50'
    note: str
    # Quest that unlocks it, 0 if none
    task: int


@dataclass(repr=False, eq=False)
class Soul(Keyword):
    """A 灵子 (soulessence), e.g. 远古秘钥. Its rarity picks its level curve, GrowLine.soul(rarity)."""
    instances: ClassVar = {}

    rarity: int
    # Character role (position) its passive is for, 0 for any
    profession: int
    # Exp it gives as level-up material
    fodder_exp: int

    @property
    def line(self) -> 'GrowLine':
        return GrowLine.soul(self.rarity)
