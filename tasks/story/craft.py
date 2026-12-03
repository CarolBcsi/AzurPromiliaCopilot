"""
Steps that ask for a dish (美食更胜言语: 制作普通惊奇爆谷, 制作星临者素肉丸 ×5): the graph's objective is a
task_condition HaveCommonItem '12041|<item>|<count>', the item the 普通 variant of a cooking recipe
(HomeCooking.variants). A player cooks them at the pot of the homestead; StoryQuest does the same with the Home
track's cooking (tasks/home/cook.py): the hub's 建筑管理 > 烹饪锅, the recipe chosen in the grid, the batch started
and collected. The quest hands over the materials of its own dishes (the reward of 前往璐璐卡家: 5 each of the three
素肉丸 materials), the rest are the account's crops.
"""
from alasio.logger import logger

from assets.home.cook.asset import COOK_START
from tasks.base.page import page_home_cook
from tasks.home.cook import OCR_COOK_MATERIAL, OCR_COOK_STOCK, HomeCook
from tasks.home.keywords import HomeCooking

# HaveCommonItem of task_condition: '12041|<item>|<count>'
HAVE_ITEM = '12041'
# Seconds to wait for the batch to be cooked and collected: 10 s a dish
STORY_COOK_WAIT = 120


def have_item(condition):
    """
    Args:
        condition (str): QuestObjective.condition, e.g. '12041|9000301|1'

    Returns:
        tuple[int, int] | None: (item, count) of a HaveCommonItem condition
    """
    parts = (condition or '').split('|')
    if len(parts) == 3 and parts[0] == HAVE_ITEM and parts[1].isdigit() and parts[2].isdigit():
        return int(parts[1]), int(parts[2])
    return None


def cooking_of(item):
    """
    Args:
        item (int): Item id of a dish

    Returns:
        HomeCooking | None: The recipe whose variant makes it
    """
    for recipe in HomeCooking.all():
        for _, _, product in recipe.variants:
            if product == item:
                return recipe
    return None


class StoryCraft(HomeCook):
    def story_cook(self, item, count):
        """
        Have `count` of a dish: cook the rest at the pot.

        Args:
            item (int): Item id, the 普通 variant of a recipe
            count (int):

        Returns:
            bool: True if the dishes are there or cooked, False if the recipe or its materials are missing

        Pages:
            in: Any
            out: page_home_cook
        """
        recipe = cooking_of(item)
        if recipe is None:
            logger.warning(f'Story cook: no recipe makes item {item}')
            return False
        logger.hr(f'Story cook {recipe.cn} x{count}', level=2)
        self.ui_ensure(page_home_cook)
        for _ in self.loop(skip_first=False, timeout=3):
            if self.appear(COOK_START):
                break
        self.cook_collect()
        if not self.cook_select_recipe(recipe):
            return False
        # the card fades in the numbers of the recipe
        for _ in self.loop(skip_first=False, timeout=1):
            pass
        stock = OCR_COOK_STOCK.ocr_single_line(self.device.image)
        owned, _, total = OCR_COOK_MATERIAL.ocr_single_line(self.device.image)
        need = recipe.materials[0].amount
        logger.attr('StoryCook', f'{recipe.cn}: have {stock}/{count}, material {owned}, {need} a dish')
        if stock >= count:
            return True
        quantity = count - stock
        if total <= 0 or owned < need * quantity:
            logger.warning(f'Story cook: material {owned} is not enough for {quantity} x {need}')
            return False
        if not self.cook_idle_rows():
            self.cook_wait(STORY_COOK_WAIT)
        quantity = self.cook_set_quantity(quantity)
        idle = self.cook_idle_rows()
        for _ in self.loop(skip_first=False):
            if self.cook_idle_rows() < idle or self.cook_finished_rows():
                break
            if self.appear_then_click(COOK_START, interval=3):
                continue
            if self.ui_additional():
                continue
        self.cook_wait(min(STORY_COOK_WAIT, 10 + 10 * quantity))
        return True
