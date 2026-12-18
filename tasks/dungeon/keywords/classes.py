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
    # Elements of the stage's enemies (Element / element_type ids), the boss first: boss, elite, normal, then the
    # stage's order, without repeats; () if not known
    enemy_elements: Tuple[int, ...] = ()
    # What a claim of this difficulty gives (dungeon_material.rewardShow): ((table, id, amount), ...), 星识经验 too
    rewards: Tuple[tuple, ...] = ()
    # 武备获取: the Gear ids a claim gives one of, in table order
    gear: Tuple[int, ...] = ()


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


class MainQuestStar(NamedTuple):
    """A star of a 主线委托 stage: the challenge of its dungeon and what the star gives the first time"""
    # '3006#99999' clear the stage, '60010#0#1' nobody down, '3006#<s>' clear within <s> seconds
    condition: str
    # Text of the setup page, e.g. '90秒内完成挑战'
    text: str
    # ((table, id, amount), ...), e.g. (('currency', 1, 50),) for 50 秘虹晶
    reward: Tuple[tuple, ...] = ()


@dataclass(repr=False, eq=False)
class MainQuestChapter(Keyword):
    """A chapter of 主线委托 (dungeon_entrust_group), named by its tab, e.g. 萨满手札"""
    instances: ClassVar = {}

    # The label over the title, e.g. 'Chp.Ⅰ'
    label: str
    sort: int
    # MainQuestStage ids of the chapter, in order
    stages: Tuple[int, ...]
    # Raw unlock condition of the game, e.g. '2004#1'
    unlock: str = ''


@dataclass(repr=False, eq=False)
class MainQuestStage(Keyword):
    """A stage of 主线委托 (dungeon_entrust): the title (离故土) and the code on its card ('1-1')"""
    instances: ClassVar = {}

    code: str
    chapter: int
    sort: int
    # Recommended level
    level: int
    # 原初之流 (Currency 3) charged when claiming the reward
    stamina: int
    dungeon_id: int
    # Raw unlock condition of the game, e.g. '2004#1'
    unlock: str = ''
    # Elements of the stage's enemies (Element ids), the boss first, see DailyStage.enemy_elements
    enemy_elements: Tuple[int, ...] = ()
    # The three stars of the setup page in its order, each its challenge and first-time reward
    stars: Tuple[MainQuestStar, ...] = ()

    @classmethod
    def find_code(cls, code):
        """
        Returns:
            MainQuestStage: The stage with this code on its card, None if there is none
        """
        for stage in cls.instances.values():
            if stage.code == code:
                return stage
        return None

    @property
    def chapter_keyword(self) -> MainQuestChapter:
        return MainQuestChapter.find(self.chapter)
