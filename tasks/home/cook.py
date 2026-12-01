from alasio.base.timer import Timer
from alasio.logger import logger

from assets.home.cook.asset import (
    COOK_CHECK, COOK_FINISHED, COOK_IDLE, COOK_PLUS, COOK_START, RECIPE_BISCUIT, RECIPE_BISCUIT_CELL)
from module.base.button import get_button
from module.ocr.ocr import Digit
from tasks.base.page import page_home_cook
from tasks.home.base import HomeUI
from tasks.home.ocr import MaterialCounter

# "拥有数量: 4" on the recipe card
OCR_COOK_STOCK = Digit((865, 171, 977, 193), name='OCR_COOK_STOCK')
# Batch quantity between - and +
OCR_COOK_QUANTITY = Digit((961, 538, 1047, 563), name='OCR_COOK_QUANTITY')
# "72/4" under the first material icon
OCR_COOK_MATERIAL = MaterialCounter((845, 269, 940, 285), name='OCR_COOK_MATERIAL')
# Rows of the cooking queue
COOK_QUEUE_ROWS = 4
# Longest wait for a started batch to finish in the same run, in seconds
COOK_WAIT_LIMIT = 240

# Recipe option -> (name on the recipe card, cell in the recipe grid, record of the material)
RECIPES = {
    'SmallBiscuit': (RECIPE_BISCUIT, RECIPE_BISCUIT_CELL, 'HomeWheat'),
}


class HomeCook(HomeUI):
    def cook_idle_rows(self):
        """
        Returns:
            int: Rows of the cooking queue showing 空闲中
        """
        return len(self.match_multi(COOK_IDLE, search=None))

    def cook_finished_rows(self):
        """
        Returns:
            list[ClickButton]: The baskets of the rows showing 制作完成!
        """
        return self.match_multi(COOK_FINISHED, search=None)

    def cook_collect(self):
        """
        Collect every finished row of the queue.

        Returns:
            int: Rows collected

        Pages:
            in: page_home_cook
            out: page_home_cook
        """
        collected = 0
        timer = Timer(1.5, count=3)
        for _ in self.loop(skip_first=False):
            if self.ui_additional():
                continue
            if not self.appear(COOK_CHECK):
                continue
            rows = self.cook_finished_rows()
            if not rows:
                # the basket fades out a moment after the click
                if not timer.started():
                    timer.start()
                if timer.reached():
                    break
                continue
            timer.clear()
            interval = self.get_interval_timer(COOK_FINISHED, interval=2)
            if not interval.reached():
                continue
            logger.info(f'Collect cooked food at {rows[0].area}')
            self.device.click(rows[0])
            interval.reset()
            collected += 1
        return collected

    def cook_select_recipe(self, name, cell):
        """
        Make sure the recipe card shows the recipe.

        Returns:
            bool: If selected

        Pages:
            in: page_home_cook
        """
        for _ in self.loop(skip_first=False, timeout=6):
            if self.appear(name):
                return True
            if self.appear_then_click(cell, interval=2):
                continue
        logger.warning(f'Recipe {name} not found')
        return False

    def cook_set_quantity(self, quantity):
        """
        Click + on the recipe card until the batch quantity is reached.

        Returns:
            int: Quantity set
        """
        current = 0
        last = -1
        stuck = 0
        for _ in self.loop(skip_first=False):
            if not self.appear(COOK_START):
                continue
            current = OCR_COOK_QUANTITY.ocr_single_line(self.device.image)
            if current >= quantity or stuck >= 3:
                break
            if current == last:
                stuck += 1
            else:
                stuck = 0
            last = current
            self.device.click(COOK_PLUS)
            self.device.click_record_remove(get_button(COOK_PLUS))
        return current

    def cook_wait(self, seconds):
        """
        Wait for the running batch and collect it, so the food can be fed in the same run.

        Pages:
            in: page_home_cook
            out: page_home_cook
        """
        logger.info(f'Wait cooking for at most {seconds}s')
        timeout = Timer(seconds).start()
        for _ in self.loop(skip_first=False):
            # waiting for the game, not stuck
            self.device.stuck_record_clear()
            if timeout.reached():
                logger.info('Cooking takes too long, leave it for the next run')
                break
            if not self.appear(COOK_CHECK):
                if self.ui_additional():
                    continue
                continue
            if self.cook_finished_rows():
                self.cook_collect()
                continue
            if self.cook_idle_rows() >= COOK_QUEUE_ROWS:
                logger.info('Cooking queue is idle')
                break

    def cook(self):
        """
        Collect finished food, then start a batch of the configured recipe while
        the stock is below the target and the material allows.

        Returns:
            int: Food started

        Pages:
            in: Any
            out: page_home_cook
        """
        logger.hr('Home cook', level=1)
        conf = self.config.HomeCook
        name, cell, record = RECIPES[conf.Recipe]
        self.ui_ensure(page_home_cook)
        for _ in self.loop(skip_first=False, timeout=3):
            if self.appear(COOK_START):
                break
        self.cook_collect()
        if not self.cook_select_recipe(name, cell):
            return 0

        # the card fades in the new numbers
        for _ in self.loop(skip_first=False, timeout=1):
            pass
        stock = OCR_COOK_STOCK.ocr_single_line(self.device.image)
        owned, _, need = OCR_COOK_MATERIAL.ocr_single_line(self.device.image)
        idle = self.cook_idle_rows()
        logger.attr('CookStock', stock)
        logger.attr('CookMaterial', f'{owned}/{need}')
        logger.attr('CookIdleRows', idle)
        if need > 0:
            getattr(self.config, record).set(owned)
        if stock >= conf.TargetStock:
            logger.info(f'Stock {stock} reached target {conf.TargetStock}')
            return 0
        if need <= 0:
            logger.warning('Material counter unreadable, skip cooking')
            return 0
        if idle <= 0:
            logger.info('No idle row in the cooking queue')
            return 0
        quantity = min(conf.TargetStock - stock, (owned - conf.MaterialReserve) // need)
        if quantity <= 0:
            logger.info(f'Material {owned} is not enough for {need} above the reserve {conf.MaterialReserve}')
            return 0

        quantity = self.cook_set_quantity(quantity)
        logger.info(f'Start cooking {quantity}')
        for _ in self.loop(skip_first=False):
            # the material is debited at once, the queue row shows the batch a moment later
            if self.cook_idle_rows() < idle or self.cook_finished_rows():
                break
            if self.appear_then_click(COOK_START, interval=3):
                continue
            if self.ui_additional():
                continue
        self.cook_wait(min(COOK_WAIT_LIMIT, 10 + 10 * quantity))
        return quantity
