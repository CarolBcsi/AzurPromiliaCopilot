from dataclasses import dataclass
from typing import ClassVar, Tuple

from module.ocr.keyword import Keyword


@dataclass(repr=False, eq=False)
class TrainingLesson(Keyword):
    """
    A lesson of 入门训练 (train_task), e.g. 入场技/留场技 of 战斗训练, 阿比 of 角色训练. A lesson is a dungeon with
    a trial team; finishing it is its one star, the stars of a tab fill the tab's chests
    (dungeon_entrust_reward type 3)
    """
    instances: ClassVar = {}

    # Tab: 1 战斗训练, 2 角色训练, 3 奇波对决训练
    group: int
    # 1 a fight, 2 a kibo duel
    kind: int
    dungeon_id: int
    # Order in its tab
    sort: int
    # The trial team, hero_battle_info ids (hero * 100 + n)
    team: Tuple[int, ...] = ()
    # The character a 角色训练 lesson is about, 0 for the others
    hero: int = 0
    # Shown to: 1 a male avatar, 2 a female one, 0 both
    sex: int = 0
    unlock: str = ''
