from alasio.base.timer import Timer
from alasio.logger import logger

from assets.home.farm.asset import (
    FARM_CHECK, FARM_COLLECT, SEED_CHECK, SEED_DEPOSIT, SEED_PLUS, SEED_SLOT_EMPTY, SEED_WHEAT, SEED_WHEAT_TITLE)
from assets.home.hub.asset import HARVEST_CHECK
from module.base.button import get_button
from module.ocr.ocr import Digit
from tasks.base.page import page_home_farm, page_home_seed
from tasks.home.base import HomeUI

# Quantity of the seed quantity card, between - and +
OCR_SEED_QUANTITY = Digit((145, 452, 190, 480), name='OCR_SEED_QUANTITY')

# Seed option -> (inventory icon, title of the quantity card)
SEEDS = {
    'HomeSeed_1': (SEED_WHEAT, SEED_WHEAT_TITLE),
}


class HomeFarm(HomeUI):
    def farm_collect(self):
        """
        Collect the harvest chest of the farm if it has something.

        Returns:
            bool: If collected

        Pages:
            in: page_home_farm
            out: page_home_farm
        """
        logger.hr('Farm collect', level=2)
        collected = False
        # The chest bobs and twinkles, give it a few frames
        empty_timer = Timer(1.5, count=3).start()
        for _ in self.loop():
            if self.appear(HARVEST_CHECK):
                collected = True
            if self.handle_home_popup():
                continue
            if self.appear(FARM_CHECK):
                if collected:
                    break
                if self.appear_then_click(FARM_COLLECT, interval=3):
                    empty_timer.reset()
                    continue
                if empty_timer.reached():
                    logger.info('Farm harvest chest is empty')
                    break
                continue
            if self.ui_additional():
                continue
        return collected

    def get_seed_stock(self, icon):
        """
        Args:
            icon: Seed icon asset, matched on the current screenshot

        Returns:
            int: Number in the dark bar under the seed icon
        """
        x1, _, _, y2 = get_button(icon).area
        ocr = Digit((x1 - 11, y2 + 2, x1 + 77, y2 + 24), name='OCR_SEED_STOCK')
        return ocr.ocr_single_line(self.device.image)

    def seed_set_quantity(self, title, quantity):
        """
        On the seed quantity card, click + until the quantity is reached, then 存入.

        Returns:
            int: Quantity deposited, 0 if the card did not show up

        Pages:
            in: page_home_seed, quantity card open
            out: page_home_seed, card closed
        """
        current = 0
        deposited = False
        last = -1
        stuck = 0
        for _ in self.loop(skip_first=False):
            if deposited:
                if not self.appear(SEED_DEPOSIT):
                    break
                if self.appear_then_click(SEED_DEPOSIT, interval=3):
                    continue
                continue
            if not self.appear(SEED_DEPOSIT) or not self.appear(title):
                continue
            current = OCR_SEED_QUANTITY.ocr_single_line(self.device.image)
            if current >= quantity or stuck >= 3:
                logger.info(f'Deposit {current} seeds')
                self.device.click(SEED_DEPOSIT)
                self.interval_reset(SEED_DEPOSIT, interval=3)
                deposited = True
                continue
            if current == last:
                # + did nothing, the stack limit or the stock is reached
                stuck += 1
            else:
                stuck = 0
            last = current
            self.device.click(SEED_PLUS)
            # + is clicked once per seed
            self.device.click_record_remove(get_button(SEED_PLUS))
        return current if deposited else 0

    def farm_plant(self):
        """
        Fill the seed queue with the configured seed when the queue is empty.

        Returns:
            int: Seeds deposited

        Pages:
            in: Any
            out: page_home_seed
        """
        logger.hr('Farm plant', level=2)
        conf = self.config.HomeFarm
        icon, title = SEEDS[conf.Seed]
        self.ui_goto(page_home_seed)
        # wait for the warehouse to settle
        for _ in self.loop(skip_first=False, timeout=3):
            if self.appear(SEED_CHECK) and self.appear(icon):
                break
        # a quantity card left open by an interrupted run covers the first slot
        card_open = self.appear(SEED_DEPOSIT) and self.appear(title)
        if not card_open and not self.appear(SEED_SLOT_EMPTY):
            logger.info('Seed queue is not empty, skip planting')
            return 0
        if not self.appear(icon):
            logger.info(f'No {conf.Seed} seeds')
            return 0
        stock = self.get_seed_stock(icon)
        logger.attr('SeedStock', stock)
        quantity = min(conf.SeedsPerRun, stock - conf.SeedReserve)
        if quantity <= 0:
            logger.info(f'Seed stock {stock} is not above the reserve {conf.SeedReserve}')
            return 0

        # open the quantity card of the seed
        for _ in self.loop():
            if self.appear(SEED_DEPOSIT) and self.appear(title):
                break
            if self.appear(SEED_CHECK) and self.appear_then_click(icon, interval=3):
                continue
            if self.ui_additional():
                continue
        return self.seed_set_quantity(title, quantity)

    def farm(self):
        """
        Pages:
            in: Any
            out: page_home_seed or page_home_farm
        """
        logger.hr('Home farm', level=1)
        # finish a quantity card left open by an interrupted run first
        if not (self.ui_get_current_page() == page_home_seed and self.appear(SEED_DEPOSIT)):
            self.ui_goto(page_home_farm)
            self.farm_collect()
        return self.farm_plant()
