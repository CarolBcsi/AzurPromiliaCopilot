from functools import cache

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.page.asset import MENU_CLOSE
from assets.home.farm.asset import (
    FARM_CHECK, FARM_COLLECT, SEED_CHECK, SEED_DEPOSIT, SEED_SLOT_EMPTY, SEED_STAR)
from assets.home.hub.asset import HARVEST_CHECK
from module.base.button import ClickButton, get_button
from module.ocr.ocr import Digit, Ocr
from tasks.base.page import page_home_farm, page_home_seed
from tasks.home.keywords import HomeSeed
from tasks.home.strip import HomeStrip, icon_family
from tasks.item.keywords import Item

# The quantity card is drawn over the stack it is for, its parts are relative to its 存入 button (x1 of the template).
# Name of the seed, with its quality: "普通金麦种子"
SEED_CARD_TITLE = (-100, 206, 170, 236)
# Quantity between - and +
SEED_CARD_QUANTITY = (15, 452, 60, 480)
# The + button
SEED_CARD_PLUS = (74, 452, 118, 478)
# Inventory of the seed warehouse
SEED_STRIP = (60, 550, 1160, 680)
# y range of the stars under a seed icon
SEED_STAR_BAND = (640, 654)
# Count bar of a stack, x relative to the middle of the cell
SEED_STOCK = (-43, 652, 45, 674)
# Count of the last whole slot of the strip at its start, the 8th
OCR_SEED_LAST = Digit((990, 652, 1078, 674), name='OCR_SEED_LAST')


def seed_item(seed):
    """
    Returns:
        Item | None: The item of a seed, None for the fruit trees that are no item
    """
    if not seed.seed_item:
        return None
    return Item.find_or_none(seed.seed_item)


@cache
def seed_options():
    """
    Returns:
        list[HomeSeed]: Every seed with an icon, the choices of HomeFarm.Seed
    """
    out = []
    for seed in HomeSeed.all():
        item = seed_item(seed)
        if item is not None and item.icon_file:
            out.append(seed)
    return out


@cache
def seed_icons():
    """
    Returns:
        dict[str, ItemIcon]: One icon per kind of seed, game icon path -> ItemIcon
    """
    return icon_family(seed_item(seed) for seed in seed_options())


class HomeFarm(HomeStrip):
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

    def seed_stack(self, seed):
        """
        Args:
            seed (HomeSeed):

        Returns:
            ClickButton | None: The stack of the seed in the view of the warehouse inventory
        """
        icons = seed_icons()
        path = seed_item(seed).icon
        # The qualities of a crop share the picture, their stars tell them apart
        qualities = [s for s in seed_options() if seed_item(s).icon == path]
        for button in self.strip_stacks(icons[path], list(icons.values()), SEED_STRIP):
            if len(qualities) > 1 and self.strip_stars(SEED_STAR, button, SEED_STAR_BAND) != seed.star:
                continue
            return button
        return None

    def find_seed(self, seed):
        """
        Args:
            seed (HomeSeed):

        Returns:
            ClickButton | None: The stack of the seed in the warehouse inventory, dragged into view

        Pages:
            in: page_home_seed
        """
        return self.strip_search(SEED_STRIP, lambda: self.seed_stack(seed), OCR_SEED_LAST)

    def get_seed_stock(self, button):
        """
        Args:
            button (ClickButton): Icon of a stack, see find_seed()

        Returns:
            int: Number in the dark bar under the seed icon
        """
        ocr = Digit(self.stack_area(button, SEED_STOCK), name='OCR_SEED_STOCK')
        return ocr.ocr_single_line(self.device.image)

    @staticmethod
    def seed_card_area(offset):
        """
        Args:
            offset (tuple): (x1, y1, x2, y2) of a part of the quantity card, x relative to its 存入 button

        Returns:
            tuple: (x1, y1, x2, y2) on the screenshot, where the last appear(SEED_DEPOSIT) found the card
        """
        x = get_button(SEED_DEPOSIT).area[0]
        return x + offset[0], offset[1], x + offset[2], offset[3]

    def get_seed_card(self):
        """
        Returns:
            HomeSeed | None: The seed of the quantity card, None if no card is open
        """
        if not self.appear(SEED_DEPOSIT):
            return None
        text = Ocr(self.seed_card_area(SEED_CARD_TITLE), name='OCR_SEED_TITLE').ocr_single_line(self.device.image)
        # Exact names only: a title cut while the card slides in is no seed, not the closest one
        return HomeSeed.find_ocr(text, threshold=1, candidates=seed_options())

    def seed_set_quantity(self, seed, quantity):
        """
        On the seed quantity card, click + until the quantity is reached, then 存入.

        Returns:
            int: Quantity deposited, 0 if the card did not show up

        Pages:
            in: page_home_seed, quantity card of the seed open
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
            if self.get_seed_card() != seed:
                continue
            current = Digit(self.seed_card_area(SEED_CARD_QUANTITY), name='OCR_SEED_QUANTITY').ocr_single_line(
                self.device.image)
            if current >= quantity or stuck >= 3:
                logger.info(f'Deposit {current} {seed.cn}')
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
            plus = ClickButton(self.seed_card_area(SEED_CARD_PLUS), name='SEED_PLUS')
            self.device.click(plus)
            # + is clicked once per seed
            self.device.click_record_remove(plus)
        return current if deposited else 0

    def seed_warehouse_enter(self):
        """
        Pages:
            in: Any
            out: page_home_seed, the inventory settled at its start
        """
        self.ui_goto(page_home_seed)
        self.strip_scrolled = False
        # the inventory slides in with the page
        self.wait_until_stable(ClickButton(SEED_STRIP, name='SEED_STRIP'))

    def seed_card_close(self):
        """
        Close a quantity card of another seed, left open by a run with another setting.
        The X closes the card and the warehouse with it.

        Pages:
            in: page_home_seed
            out: page_home_seed, no card
        """
        for _ in self.loop(skip_first=False):
            # the warehouse fades out over the farm, both titles are there on the first frames
            if self.ui_page_appear(page_home_farm) and not self.ui_page_appear(page_home_seed):
                break
            if self.appear(SEED_DEPOSIT) and self.appear_then_click(MENU_CLOSE, interval=3):
                continue
            if self.ui_additional():
                continue
        self.seed_warehouse_enter()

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
        seed = HomeSeed.find(conf.Seed)
        self.seed_warehouse_enter()

        # a quantity card left open by an interrupted run covers the first slot
        card = self.get_seed_card()
        if card is not None and card != seed:
            logger.info(f'Quantity card of {card.cn} is open, close it')
            self.seed_card_close()
            card = None
        if card is None and not self.appear(SEED_SLOT_EMPTY):
            logger.info('Seed queue is not empty, skip planting')
            return 0
        stack = self.find_seed(seed)
        if stack is None:
            logger.info(f'No {seed.cn} in the warehouse')
            return 0
        stock = self.get_seed_stock(stack)
        logger.attr('SeedStock', stock)
        quantity = min(conf.SeedsPerRun, stock - conf.SeedReserve)
        if quantity <= 0:
            logger.info(f'Seed stock {stock} is not above the reserve {conf.SeedReserve}')
            return 0

        # open the quantity card of the seed
        clicked = False
        for _ in self.loop():
            card = self.get_seed_card()
            if card == seed:
                break
            if card is not None and clicked:
                # never deposit what was not asked for
                logger.warning(f'The stack opened {card.cn}, not {seed.cn}, skip planting')
                return 0
            if self.appear(SEED_CHECK):
                timer = self.get_interval_timer(stack, interval=3)
                if timer.reached():
                    self.device.click(stack)
                    timer.reset()
                    clicked = True
                continue
            if self.ui_additional():
                continue
        return self.seed_set_quantity(seed, quantity)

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
