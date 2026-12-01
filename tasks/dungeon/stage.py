"""
The stages of 日常委托 (daily commissions), as they are laid out in the catalog:
three bottom tabs, each with its stage cards from left to right.

The option names of `Dungeon.Stage` in module/config/combat/combat.args.yaml
are the `name` here.
"""
from dataclasses import dataclass

from module.base.button import ClickButton


@dataclass(frozen=True)
class DungeonStage:
    # Option name in the config
    name: str
    # Bottom tab: material (基础材料), boss (首领挑战), weapon (武备获取)
    tab: str
    # Card position in the tab, 0 is the leftmost
    index: int
    # Name in game, the title of the detail panel
    cn: str
    en: str

    @property
    def card(self):
        # Cards are tall capsules in a zigzag, y=330 is on all of them
        x = 190 + 233 * self.index
        return ClickButton((x - 40, 300, x + 40, 360), name=f'STAGE_{self.name}')


STAGES = [
    DungeonStage('SilverShimmer', 'material', 0, '银光闪闪', 'Silver Shimmer'),
    DungeonStage('CrystalExtraction', 'material', 1, '结晶萃取', 'Crystal Extraction'),
    DungeonStage('ThousandHammers', 'material', 2, '千锤百炼', 'Thousand Hammers'),
]


def find_stage(name):
    """
    Args:
        name (str): Option name

    Returns:
        DungeonStage:

    Raises:
        KeyError:
    """
    for stage in STAGES:
        if stage.name == name:
            return stage
    raise KeyError(f'No such dungeon stage: {name}')
