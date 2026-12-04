"""
The cooking pot (烹饪锅): the food of the 奇波餐桌, cooked from the crops on the production panel (tasks/home/panel.py).

A batch is left to cook, the next run of the pot takes it from the queue (HomeCook is its own task, delayed to the end
of the batch); the Home task feeds the table from the stock.
"""
import math

from alasio.logger import logger

from tasks.base.page import page_home_cook
from tasks.home.feed import HomeFeed
from tasks.home.keywords import HomeCooking, HomeFood
from tasks.home.panel import ProductionPanel

# The tabs of the pot: 近期 全部 恢复 战斗 生存, every recipe is in 全部
COOK_TABS = 5
COOK_TAB_ALL = 1
# Items of 金麦 in all qualities, the material shown on the dashboard
WHEAT_ITEMS = (400101, 400102, 400103, 400104, 400105)


def cook_recipes():
    """
    Returns:
        list[HomeCooking]: Recipes of the cooking pot that have materials
    """
    return [r for r in HomeCooking.all() if r.materials and r.time > 0]


class HomeCook(ProductionPanel, HomeFeed):
    def cook_target(self, recipe):
        """
        Food to keep: two runs of feeding (see feed_target) of the plain quality of the recipe, at least
        HomeCook.TargetStock.

        Returns:
            int:
        """
        conf = self.config.HomeCook
        food = HomeFood.find_or_none(recipe.variants[0][2]) if recipe.variants else None
        if food is None or not food.pet_satiety:
            return conf.TargetStock
        return max(conf.TargetStock, math.ceil(2 * self.feed_target() / food.pet_satiety))

    def cook(self):
        """
        Take the cooked food from the queue, then start a batch of the recipe while the stock is below the target and
        the materials allow.

        Returns:
            int: Food started

        Pages:
            in: Any
            out: page_home_cook
        """
        logger.hr('Home cook', level=1)
        conf = self.config.HomeCook
        recipe = HomeCooking.find(conf.Recipe)
        self.ui_ensure(page_home_cook)
        self.panel_collect()
        if not self.panel_select(recipe.cn, tab=COOK_TAB_ALL, tabs=COOK_TABS):
            return 0
        card = self.panel_card([m.amount for m in recipe.materials])
        if card is None:
            logger.warning('Material counters unreadable, skip cooking')
            return 0
        stock, materials = card
        idle = self.panel_idle_rows()
        logger.attr('CookStock', stock)
        logger.attr('CookMaterials', materials)
        logger.attr('CookIdleRows', idle)
        if recipe.materials[0].items == WHEAT_ITEMS:
            self.config.HomeWheat.set(materials[0][0])
        target = self.cook_target(recipe)
        if stock >= target:
            logger.info(f'Stock {stock} reached target {target}')
            return 0
        if idle <= 0:
            logger.info('No idle row in the cooking queue')
            return 0
        quantity = min([target - stock] + [(owned - conf.MaterialReserve) // need for owned, need in materials])
        if quantity <= 0:
            logger.info(f'Materials {materials} are not enough above the reserve {conf.MaterialReserve}')
            return 0
        if not self.panel_set_quantity(quantity):
            return 0
        logger.info(f'Start cooking {quantity}')
        if not self.panel_start():
            return 0
        return quantity
