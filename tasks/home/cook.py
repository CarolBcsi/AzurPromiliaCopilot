import math

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.home.cook.asset import COOK_FINISHED, COOK_IDLE, COOK_PLUS, COOK_START
from module.base.button import ClickButton, get_button
from module.ocr.keyword import normalize
from module.ocr.ocr import Digit, Ocr
from tasks.base.page import page_home_cook
from tasks.home.base import HomeUI
from tasks.home.keywords import HomeCooking, HomeFood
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

# Recipe name on the recipe card, with the quality: "普通小份波波饼"
OCR_COOK_RECIPE = Ocr((866, 146, 1001, 169), name='OCR_COOK_RECIPE')
# Captions of the recipe grid
OCR_COOK_GRID = Ocr((345, 170, 825, 640), name='OCR_COOK_GRID')
# Category tab 全部 above the recipe grid
COOK_TAB_ALL = ClickButton((460, 115, 520, 165), name='COOK_TAB_ALL')
# Items of 金麦 in all qualities, the material shown on the dashboard
WHEAT_ITEMS = (400101, 400102, 400103, 400104, 400105)


def cook_recipes():
    """
    Returns:
        list[HomeCooking]: Recipes of the cooking pot that have materials
    """
    return [r for r in HomeCooking.all() if r.materials and r.time > 0]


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
            if not self.on_page(page_home_cook):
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

    def is_recipe_selected(self, recipe):
        """
        Args:
            recipe (HomeCooking):
        """
        name = normalize(OCR_COOK_RECIPE.ocr_single_line(self.device.image))
        # the card shows the quality in front: 普通 / 优质 / ...
        return name.endswith(normalize(recipe.cn))

    def find_recipe_cell(self, recipe):
        """
        Returns:
            ClickButton | None: The recipe cell in the grid
        """
        target = normalize(recipe.cn)
        for result in OCR_COOK_GRID.detect_and_ocr(self.device.image):
            # neighbouring captions may come back as one line, "大块头炭烤肉 红萝排骨汤"
            parts = result.ocr_text.split()
            for index, part in enumerate(parts):
                if normalize(part) != target:
                    continue
                x1, y1, x2, y2 = result.box
                width = (x2 - x1) / len(parts)
                x = int(x1 + width * (index + 0.5))
                # the cell picture is above its caption
                return ClickButton((x - 30, y1 - 70, x + 30, y1 - 20), name=f'RECIPE_{recipe.cn}')
        return None

    def cook_select_recipe(self, recipe):
        """
        Make sure the recipe card shows the recipe, look for it in the tab 全部.

        Args:
            recipe (HomeCooking):

        Returns:
            bool: If selected

        Pages:
            in: page_home_cook
        """
        if self.is_recipe_selected(recipe):
            return True
        logger.info(f'Select recipe {recipe.cn}')
        self.device.click(COOK_TAB_ALL)
        for _ in self.loop(skip_first=False, timeout=1):
            pass
        # back to the top of the grid
        self.device.swipe((585, 260), (585, 600), duration=(0.3, 0.4), name='COOK_GRID_TOP')
        self.device.swipe((585, 260), (585, 600), duration=(0.3, 0.4), name='COOK_GRID_TOP')
        for _ in range(6):
            for _ in self.loop(skip_first=False, timeout=1):
                pass
            cell = self.find_recipe_cell(recipe)
            if cell is not None:
                self.device.click(cell)
                for _ in self.loop(skip_first=False, timeout=3):
                    if self.is_recipe_selected(recipe):
                        return True
                break
            # about two rows per page
            self.device.swipe((585, 520), (585, 280), duration=(0.6, 0.7), name='COOK_GRID_DOWN')
        logger.warning(f'Recipe {recipe.cn} not found')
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
            if not self.on_page(page_home_cook):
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
            if not self.on_page(page_home_cook):
                continue
            if self.cook_finished_rows():
                self.cook_collect()
                continue
            if self.cook_idle_rows() >= COOK_QUEUE_ROWS:
                logger.info('Cooking queue is idle')
                break

    def cook_target(self, recipe):
        """
        Food to keep: two runs of feeding (see feed_target) of the plain quality of the recipe, at least
        HomeCook.TargetStock.

        Returns:
            int:
        """
        conf = self.config.HomeCook
        food = HomeFood.find_or_none(recipe.variants[0][2]) if recipe.variants else None
        if food is None or not food.pet_satiety or not hasattr(self, 'feed_target'):
            return conf.TargetStock
        return max(conf.TargetStock, math.ceil(2 * self.feed_target() / food.pet_satiety))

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
        recipe = HomeCooking.find(conf.Recipe)
        self.ui_ensure(page_home_cook)
        for _ in self.loop(skip_first=False, timeout=3):
            if self.appear(COOK_START):
                break
        self.cook_collect()
        if not self.cook_select_recipe(recipe):
            return 0

        # the card fades in the new numbers
        for _ in self.loop(skip_first=False, timeout=1):
            pass
        stock = OCR_COOK_STOCK.ocr_single_line(self.device.image)
        owned, _, total = OCR_COOK_MATERIAL.ocr_single_line(self.device.image)
        # the counter shows the need of the whole batch (the quantity stays from the last batch),
        # the need of one is in the recipe table
        need = recipe.materials[0].amount if total > 0 else 0
        idle = self.cook_idle_rows()
        logger.attr('CookStock', stock)
        logger.attr('CookMaterial', f'{owned}/{need}')
        logger.attr('CookIdleRows', idle)
        if need > 0 and recipe.materials[0].items == WHEAT_ITEMS:
            self.config.HomeWheat.set(owned)
        target = self.cook_target(recipe)
        if stock >= target:
            logger.info(f'Stock {stock} reached target {target}')
            return 0
        if need <= 0:
            logger.warning('Material counter unreadable, skip cooking')
            return 0
        if idle <= 0:
            logger.info('No idle row in the cooking queue')
            return 0
        quantity = min(target - stock, (owned - conf.MaterialReserve) // need)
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
        # wait for the batch only if the table needs it in this run
        if self.hub_satiety[1] <= 0 or not hasattr(self, 'feed_target') or self.hub_satiety[0] < self.feed_target():
            self.cook_wait(min(COOK_WAIT_LIMIT, 10 + 10 * quantity))
        else:
            logger.info(f'Table satiety {self.hub_satiety[0]} needs no food now, leave the batch for the next run')
        return quantity
