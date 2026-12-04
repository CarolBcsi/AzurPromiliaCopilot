"""
What the bag holds of the plan's items: the counts under their icons on the tab 道具 of 背包, and the 尤尼 at the top.
"""
from alasio.logger import logger

from module.base.button import ClickButton
from module.ocr.ocr import Digit
from tasks.base.page import page_bag
from tasks.base.ui import UI
from tasks.data_update.data_update import OCR_BAG_UNI
from tasks.grow.keywords import ExpItem
from tasks.item.icon import SCALE_BAG, ItemIcon, item_find
from tasks.planner.model import EXP, FRUIT, UNI, item_key

# The grid of the bag, as the potions are found in it (tasks/combat/potion.py)
BAG_GRID = ClickButton((100, 130, 900, 680), name='BAG_GRID')


def count_area(button):
    """The count on the dark bar under an icon found in the grid"""
    x1, y1, x2, y2 = button.area
    x, y = (x1 + x2) // 2, (y1 + y2) // 2
    return x - 42, y + 40, x + 42, y + 61


def stock_of(counts, crystal_reserve=0, fruit_reserve=0):
    """
    Args:
        counts (dict[Item, int]): Count of each item found
        crystal_reserve (int): Kept of each 星脉结晶 (Grow.CrystalReserve)
        fruit_reserve (int): Kept of each 星语果 (Grow.FruitReserve)

    Returns:
        dict[tuple, int]: Plan item -> amount above the reserves, the experience items as experience
    """
    out = {}
    for item, count in counts.items():
        exp = ExpItem.find_or_none(item.id)
        if exp is not None:
            reserve = crystal_reserve if exp.target == 'hero_soul' else fruit_reserve
            key, amount = (EXP if exp.target == 'hero_soul' else FRUIT), max(count - reserve, 0) * exp.exp
        else:
            key, amount = item_key((item.table, item.id)), count
        out[key] = out.get(key, 0) + amount
    return out


class PlannerStock(UI):
    def bag_counts(self, items):
        """
        Args:
            items (list[Item]): Items to look for

        Returns:
            dict[Item, int]: Count of each item found on the current screenshot

        Pages:
            in: page_bag
        """
        icons = [ItemIcon(item) for item in items if item.icon_file]
        found = item_find(self.device.image, icons, tuple(BAG_GRID.area), SCALE_BAG)
        counts = {}
        for icon, button in found.items():
            counts[icon.item] = Digit(count_area(button), name='BagCount').ocr_single_line(self.device.image)
        return counts

    def planner_stock(self):
        """
        Returns:
            dict[tuple, int]: Plan item -> amount owned above Grow's reserves

        Pages:
            in: Any
            out: page_bag
        """
        self.ui_ensure(page_bag)
        uni = 0
        for _ in self.loop(timeout=3):
            uni = OCR_BAG_UNI.ocr_single_line(self.device.image)
            if uni:
                break
        items = [exp.item_keyword for exp in ExpItem.instances.values()]
        counts = self.bag_counts(items)
        logger.attr('BagCounts', {item.cn: n for item, n in counts.items()})
        conf = self.config
        stock = stock_of(counts, conf.cross_get('Grow', 'Grow', 'CrystalReserve', 0),
                         conf.cross_get('Grow', 'Grow', 'FruitReserve', 0))
        stock[UNI] = max(uni - conf.cross_get('Grow', 'Grow', 'UniReserve', 0), 0)
        return stock
