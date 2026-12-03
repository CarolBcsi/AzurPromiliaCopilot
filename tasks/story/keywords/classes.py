from dataclasses import dataclass
from typing import ClassVar

from module.ocr.keyword import Keyword


@dataclass(repr=False, eq=False)
class Quest(Keyword):
    """
    A quest (game table task), cn is its name: the main story 星之旅谣 (type 1), side quests 长路余音 (type 2) ...
    """
    instances: ClassVar = {}

    # task_type: 1 星之旅谣, 2 长路余音, 3 旅途, 4 活动任务, 10 偕绊任务, 11 a part of a quest the log does not list
    type: int
    # Tab of the quest log (tabType): 1 星之旅谣, 2 长路余音, 4 活动任务, 10 偕绊任务
    tab: int
    # The quest before it in its chain (CompleteTask 2007# of its accept condition), 0 for none
    prev: int
    # 星识等级 it needs (Level 2004#), 0 for none
    level: int
    # The accept condition as in the table, type#arg joined by |
    condition: str
    auto_accept: bool
    # 星识经验 of its reward (currency 10)
    exp: int
    # Its rewards, (table, id, amount)
    rewards: tuple
    # Its steps (QuestStep ids) in node order
    steps: tuple

    @property
    def is_main(self):
        return self.type == 1

    @property
    def step_keywords(self):
        return [QuestStep.instances[s] for s in self.steps if s in QuestStep.instances]

    @property
    def target_keywords(self):
        return [QuestTarget.instances[t] for s in self.step_keywords for t in s.targets
                if t in QuestTarget.instances]

    @property
    def graph(self):
        """The client's quest graph: not in this prototype, the data track's keywords have it"""
        return None


@dataclass(repr=False, eq=False)
class QuestStep(Keyword):
    """
    A step of a quest (task_step), cn is its description in the quest log
    """
    instances: ClassVar = {}

    quest: int
    # Node of the quest's graph, step conditions name it (CompleteTaskStep 12045#quest#node)
    node: int
    # What the step asks, QuestTarget ids
    targets: tuple
    # Items given when the step is done (drop id), 0 for none
    reward: int

    @property
    def quest_keyword(self):
        return Quest.instances.get(self.quest)


@dataclass(repr=False, eq=False)
class QuestTarget(Keyword):
    """
    What a step asks (task_target), cn is the line of the HUD tracker and the quest log, e.g. 寻找可疑的营地
    """
    instances: ClassVar = {}

    step: int
    quest: int
    # Text of the HUD interaction row of the target, e.g. 交谈, 前往可疑处; '' or '-' for none
    button: str
    # Text of the hand-in page, '' if it is no hand-in
    deliver: str
    # The tracker counts it, e.g. (1/3)
    counted: bool

    @property
    def step_keyword(self):
        return QuestStep.instances.get(self.step)

    @property
    def quest_keyword(self):
        return Quest.instances.get(self.quest)
