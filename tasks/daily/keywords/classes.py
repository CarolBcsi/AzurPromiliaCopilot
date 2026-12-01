from dataclasses import dataclass
from typing import ClassVar

from module.ocr.keyword import Keyword


@dataclass(repr=False, eq=False)
class ActivityQuest(Keyword):
    """A row of 日常活跃 / 周常活跃 (game table activity)"""
    instances: ClassVar = {}

    # 'daily' or 'weekly'
    tab: str
    # Progress needed, the "total" of "cur/total"
    target: int
    # Activity points, the "x20" on the row
    points: int
    # Game jump id of the 前往 button, 0 if the row has none
    jump: int
    # Raw finish condition of the game
    condition: str
