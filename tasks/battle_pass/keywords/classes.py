from dataclasses import dataclass

from module.ocr.keyword import Keyword


@dataclass(repr=False, eq=False)
class BattlePassTask(Keyword):
    """A task of 游记 (game table battle_pass_task)"""

    # 'daily', 'weekly' or 'season'
    tab: str
    target: int
    # Pass exp given by the task
    exp: int
    jump: int
    condition: str
