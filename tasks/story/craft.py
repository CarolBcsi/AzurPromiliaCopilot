"""
Steps that ask for a dish (美食更胜言语: 制作普通惊奇爆谷, 制作星临者素肉丸 ×5): the graph's objective is a
task_condition HaveCommonItem '12041|<item>|<count>', the item the 普通 variant of a cooking recipe
(HomeCooking.variants). A player cooks them at the pot of the homestead; StoryQuest does the same with the Home
track's cooking (tasks/home/cook.py): the hub's 建筑管理 > 烹饪锅, the recipe chosen in the grid, the batch started
and collected. The quest hands over the materials of its own dishes (the reward of 前往璐璐卡家: 5 each of the three
素肉丸 materials), the rest are the account's crops.
"""
from alasio.logger import logger

from tasks.base.page import page_home_cook
from tasks.home.cook import COOK_TAB_ALL, COOK_TABS, HomeCook
from tasks.home.keywords import HomeCooking

# HaveCommonItem of task_condition: '12041|<item>|<count>'
HAVE_ITEM = '12041'
# Seconds the story waits at the pot: for a busy row to free up, for its own batch to be cooked (a dish of the
# story takes 10 s)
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
    def story_cook_wait(self, seconds):
        """
        Wait for a row of the queue to finish, then take what is done.

        Pages:
            in: page_home_cook
            out: page_home_cook
        """
        for _ in self.loop(timeout=seconds):
            if self.panel_finished_rows():
                break
        self.panel_collect()

    def story_cook(self, item, count):
        """
        Have `count` of a dish: cook the rest at the pot.

        Args:
            item (int): Item id, the 普通 variant of a recipe
            count (int):

        Returns:
            bool: True if the dishes are there or cooked, False if the recipe, its materials or a free row is
                missing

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
        self.panel_collect()
        if not self.panel_select(recipe.cn, tab=COOK_TAB_ALL, tabs=COOK_TABS):
            return False
        card = self.panel_card([m.amount for m in recipe.materials])
        if card is None:
            return False
        stock, materials = card
        logger.attr('StoryCook', f'{recipe.cn}: have {stock}/{count}, materials {materials}')
        if stock >= count:
            return True
        quantity = count - stock
        short = [(owned, need) for owned, need in materials if owned < need * quantity]
        if short:
            logger.warning(f'Story cook: materials {short} are not enough for {quantity}')
            return False
        if not self.panel_idle_rows():
            # the account's own batches fill the queue: wait only if one is about done
            busy = min(self.panel_finish_times(), default=0)
            if busy > STORY_COOK_WAIT:
                logger.warning(f'Story cook: no free row for {busy}s')
                return False
            self.story_cook_wait(busy + 5)
        if not self.panel_set_quantity(quantity) or not self.panel_start():
            return False
        self.story_cook_wait(min(STORY_COOK_WAIT, 5 + recipe.time * quantity))
        return True
