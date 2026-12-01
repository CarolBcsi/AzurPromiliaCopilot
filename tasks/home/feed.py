from alasio.base.timer import Timer
from alasio.logger import logger

from assets.home.food.asset import FOOD_APPLE, FOOD_BLUEBERRY, FOOD_BREAD, FOOD_MUSHROOM, FOOD_SPROUT
from module.ocr.ocr import DigitCounter
from tasks.base.page import page_home, page_home_food
from tasks.home.base import HomeUI

# Foods recognised on the table inventory: HomeFood keyword name -> template.
# Every quality of a food has the same picture, the template matches all of them.
FOODS = {
    'HomeFood_9002901': FOOD_BREAD,  # 小份波波饼
    'HomeFood_306006': FOOD_MUSHROOM,  # 斑红菇
    'HomeFood_306004': FOOD_BLUEBERRY,  # 汁石
    'HomeFood_306001': FOOD_SPROUT,  # 清月果
    'HomeFood_306000': FOOD_APPLE,  # 红果
}
# "饱腹值 25/12400" at the top of the food table
OCR_FOOD_SATIETY = DigitCounter((585, 149, 696, 176), name='OCR_FOOD_SATIETY')


class HomeFeed(HomeUI):
    def feed_allowed_foods(self):
        """
        Returns:
            list: Food assets the user allows, in the order they are used
        """
        return [FOODS[name] for name in self.config.HomeFeed.Foods if name in FOODS]

    def get_food_satiety(self):
        """
        Returns:
            tuple[int, int]: (current, capacity)
        """
        current, _, total = OCR_FOOD_SATIETY.ocr_single_line(self.device.image)
        return current, total

    def find_food(self, foods):
        """
        Returns:
            Button | None: The first allowed food stack in the inventory strip
        """
        for food in foods:
            if self.appear(food):
                return food
        return None

    def feed_table(self, target, foods):
        """
        Put whole food stacks on the table until satiety reaches the target.
        One click on a stack puts all of it.

        Pages:
            in: page_home_food
            out: page_home_food
        """
        fed = 0
        satiety = None
        wait = Timer(5, count=10)
        for _ in self.loop(skip_first=False):
            if not self.on_page(page_home_food):
                continue
            current, total = self.get_food_satiety()
            if total <= 0:
                # counter still fading in
                continue
            if satiety is not None and current == satiety and not wait.reached():
                # the last stack is still flying to the table
                continue
            if current >= target:
                logger.info(f'Satiety {current} reached target {target}')
                break
            food = self.find_food(foods)
            if food is None:
                logger.info('No allowed food left')
                break
            logger.info(f'Satiety {current}/{total} < {target}, feed {food}')
            self.device.click(food)
            fed += 1
            satiety = current
            wait.reset()
        self.record_satiety(current, total)
        return fed

    def feed(self):
        """
        Pages:
            in: Any
            out: page_home or page_home_food
        """
        logger.hr('Home feed', level=1)
        conf = self.config.HomeFeed
        foods = self.feed_allowed_foods()
        if not foods:
            logger.info('No food allowed, skip feeding')
            return 0
        target = conf.TargetSatiety
        self.ui_ensure(page_home)
        current, total = self.get_hub_satiety()
        self.record_satiety(current, total)
        if total > 0:
            target = min(target, total)
            if current >= target:
                logger.info(f'Satiety {current}/{total} already reached target {target}')
                return 0
        self.ui_goto(page_home_food)
        return self.feed_table(target, foods)
