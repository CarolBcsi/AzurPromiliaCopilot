from dataclasses import dataclass
from typing import ClassVar, NamedTuple, Tuple

from module.ocr.keyword import Keyword


class WeeklyStage(NamedTuple):
    difficulty: int
    # Row id of dungeon_weekly
    stage_id: int
    dungeon_id: int
    # ((table, id, amount), ...), charged when claiming the reward
    cost: tuple
    recommended_level: int
    unlock: str
    # Elements of the stage's enemies (Element / element_type ids), the boss first; () if not known
    enemy_elements: Tuple[int, ...] = ()
    # What a claim of this difficulty gives (dungeon_weekly.rewardShow): ((table, id, amount), ...)
    rewards: Tuple[tuple, ...] = ()


@dataclass(repr=False, eq=False)
class WeeklyBoss(Keyword):
    """A boss of 往厄残影 (dungeon_weekly group), e.g. 暗焰兽 with difficulties I..IV"""
    instances: ClassVar = {}

    sort: int
    difficulties: Tuple[int, ...]
    stages: Tuple[WeeklyStage, ...]
    reward_preview: Tuple[tuple, ...]

    def stage(self, difficulty) -> WeeklyStage:
        for stage in self.stages:
            if stage.difficulty == difficulty:
                return stage
        raise KeyError(f'{self} has no difficulty {difficulty}')
