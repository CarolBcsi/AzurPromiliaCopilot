from dataclasses import dataclass
from typing import ClassVar, NamedTuple, Tuple

from module.ocr.keyword import Keyword


class DailyStage(NamedTuple):
    difficulty: int
    # Row id of dungeon_material, the id the game uses for the stage
    stage_id: int
    dungeon_id: int
    # 原初之流 (Currency 3) charged when claiming the reward
    stamina: int
    recommended_level: int
    # Raw unlock condition of the game, e.g. '2004#15|13112#10101#1'
    unlock: str


@dataclass(repr=False, eq=False)
class DailyDungeonTab(Keyword):
    """A tab of 日常委托, e.g. 基础材料"""
    instances: ClassVar = {}

    sort: int


@dataclass(repr=False, eq=False)
class DailyDungeon(Keyword):
    """A stage family of 日常委托 (dungeon_material type), e.g. 银光闪闪 with difficulties I..VI"""
    instances: ClassVar = {}

    tab: int
    sort: int
    difficulties: Tuple[int, ...]
    stages: Tuple[DailyStage, ...]
    # Reward preview of the highest difficulty: ((table, id, amount), ...)
    reward_preview: Tuple[tuple, ...]

    def stage(self, difficulty) -> DailyStage:
        for stage in self.stages:
            if stage.difficulty == difficulty:
                return stage
        raise KeyError(f'{self} has no difficulty {difficulty}')

    @property
    def tab_keyword(self) -> DailyDungeonTab:
        return DailyDungeonTab.find(self.tab)
