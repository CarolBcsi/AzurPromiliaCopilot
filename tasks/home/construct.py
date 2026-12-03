"""
Buildings of the homestead crafted at the 工作台 (tab 生产), the ones that add a feature or a production line first.

A card of the tab shows how many of its building the homestead has of how many the home level allows ("1/3" for
孵化桩), a locked card (a technology of a higher 星识等级) shows a lock and no counter. A crafted building goes into
the 快捷栏 of the homestead scene once taken from the queue, HomeBuild places it where it fits.

The order (coordinator, 2026-12-03): what opens a production line or a feature first, then the capacity copies by
what the orders, the labour and the forge need; decorations never.
"""
import re
import time

from alasio.logger import logger

from module.base.button import ClickButton
from module.ocr.keyword import normalize
from module.ocr.ocr import Ocr
from tasks.base.page import page_home_building, page_home_produce
from tasks.home.keywords import HomeBuilding, HomeBuildingRecipe
from tasks.home.ocr import NeedCounter
from tasks.home.place import PlaceMemory
from tasks.home.produce import (
    OCR_PRODUCT_NAME, OCR_RECIPE_LIST, PRODUCT_MIN, RECIPE_TAB, RECIPE_TAB_PITCH, HomeProduce)

WORKBENCH = 1000
# HomeBuilding ids in the order they are crafted: 闪锡矿场 (a mine of a new ore), 磨坊 (flours), 孵化桩 (more eggs),
# the second 熔炉 and 纺车 (青铜锭 and 月麻布 of the forge and the orders), the other second copies, 元素星楔 (more
# element particles kept), the dorm, the display
CONSTRUCT_ORDER = (13011, 2014, 3023, 2004, 2008, 10001, 1000, 2007, 8001, 5001, 13010)
# Columns of the cards of the tab, x of the middle of the name under the picture
CARD_COLUMNS = (430, 535, 640, 745)


def building_recipe(building):
    """
    Returns:
        HomeBuildingRecipe | None: The recipe of the 生产 tab that makes the building
    """
    for recipe in HomeBuildingRecipe.instances.values():
        if recipe.tab == '301' and recipe.building == building.id:
            return recipe
    return None


class HomeConstruct(HomeProduce):
    def construct_cards(self, caps):
        """
        Args:
            caps (dict[int, int]): HomeBuilding id -> buildings the home level allows

        Returns:
            dict[int, tuple[int, ClickButton]]: HomeBuilding id -> (buildings the homestead has, the card) of the
                cards in view that show their counter
        """
        names = {normalize(b.cn): b for b in HomeBuilding.instances.values() if b.id in caps}
        out = {}
        for result in OCR_RECIPE_LIST.detect_and_ocr(self.device.image):
            building = names.get(normalize(result.ocr_text))
            if building is None:
                continue
            x1, y1, x2, y2 = result.box
            column = min(CARD_COLUMNS, key=lambda c: abs(c - (x1 + x2) // 2))
            # "1/3" in white at the bottom right of the picture, just over the name (the cards are drawn askew);
            # a lost slash is read with the cap of the level
            box = (column + 8, y1 - 26, column + 55, y1 + 2)
            text = re.sub(r'[^0-9/]', '', Ocr(box, name='OCR_CARD_COUNT').ocr_single_line(self.device.image))
            owned, _, total = NeedCounter(box, needs=[caps[building.id]], name='OCR_CARD_COUNT').format_result(text)
            if total == caps[building.id]:
                out[building.id] = (owned, ClickButton((column - 40, y1 - 100, column + 40, y1 - 5),
                                                       name=f'CARD_{building.id}'))
        return out

    def construct_one(self, building, card, reserve):
        """
        Returns:
            bool: If one was started

        Pages:
            in: page_home_produce of the 工作台, tab 生产
        """
        recipe = building_recipe(building)
        if recipe is None:
            return False
        for _ in self.loop(skip_first=False, timeout=6):
            if normalize(OCR_PRODUCT_NAME.ocr_single_line(self.device.image)) == normalize(building.cn):
                break
            if self.get_interval_timer(card, interval=2).reached():
                self.device.click(card)
                self.get_interval_timer(card, interval=2).reset()
        else:
            logger.warning(f'The card of {building.cn} did not open')
            return False
        self.device.click(PRODUCT_MIN)
        for _ in self.loop(skip_first=False, timeout=1):
            pass
        needs = [m[2] for m in recipe.materials]
        materials = self.produce_materials(sorted(needs))
        if sorted(n for _, n in materials) != sorted(needs):
            logger.warning(f'Materials of {building.cn} unreadable: {materials}, expect {needs}')
            return False
        if any(owned - need < reserve for owned, need in materials):
            logger.info(f'{building.cn}: materials {materials} would go below the reserve {reserve}')
            # what it lacks is gathered, see HomeUI.home_needs_save()
            if self.home_needs is not None:
                for ref, (owned, need) in zip([tuple(m[:2]) for m in recipe.materials], materials):
                    if owned - need < reserve:
                        self.home_needs[ref] += need + reserve - owned
            return False
        idle = self.produce_idle_rows()
        if not idle:
            logger.info('No free row in the 工作台')
            return False
        logger.info(f'Craft {building.cn}')
        self.produce_start(idle)
        return True

    def construct(self):
        """
        Craft at the 工作台 the buildings the home level allows and the homestead lacks, one of each a run, in the
        order of CONSTRUCT_ORDER. The buildings crafted before are placed first (PlaceMemory.waiting).

        Returns:
            int: Buildings crafted

        Pages:
            in: Any
            out: page_home_building
        """
        memory = PlaceMemory(self.config)
        if memory.waiting:
            logger.info(f'{memory.waiting} buildings crafted before wait to be placed')
            return 0
        level = self.home_level()
        if level is None:
            return 0
        caps = {b: level.cap(b) for b in CONSTRUCT_ORDER if level.cap(b)}
        logger.hr('Construct', level=1)
        workbench = HomeBuilding.find(WORKBENCH)
        self.building_list_enter()
        # what the queue made earlier goes to the 快捷栏
        self.building_collect()
        tile = self.building_find(workbench)
        if tile is None:
            return 0
        for _ in self.loop(skip_first=False, timeout=20):
            if self.ui_page_appear(page_home_produce):
                break
            if self.get_interval_timer(tile, interval=3).reached():
                self.device.click(tile)
                self.get_interval_timer(tile, interval=3).reset()
        self.wait_until_stable(ClickButton((150, 370, 345, 645), name='PRODUCE_QUEUE'))
        self.produce_collect()
        tab = (RECIPE_TAB[0] + RECIPE_TAB_PITCH * workbench.tabs.index('301'), RECIPE_TAB[1])
        self.device.click(ClickButton((tab[0] - 30, tab[1] - 20, tab[0] + 30, tab[1] + 20), name='RECIPE_TAB'))
        for _ in self.loop(skip_first=False, timeout=1.5):
            pass
        crafted = []
        cards = self.construct_cards(caps)
        logger.attr('Buildings', {HomeBuilding.find(b).cn: f'{cards[b][0]}/{caps[b]}' for b in cards})
        for building_id in CONSTRUCT_ORDER:
            # the tab puts the cards still to build first: a craft moves the cards, read them again
            cards = self.construct_cards(caps)
            if building_id not in cards:
                continue
            owned, card = cards[building_id]
            if owned >= caps[building_id]:
                continue
            if self.construct_one(HomeBuilding.find(building_id), card, self.config.HomeProduce.MaterialReserve):
                crafted.append(building_id)
            if not self.produce_idle_rows():
                break
        if crafted:
            # HomeBuild places them once the 工作台 is done and they are in the 快捷栏
            memory.waiting, memory.crafted = len(crafted), crafted
            memory.ready = time.time() + self.produce_busy_seconds()
            memory.save()
        logger.attr('Crafted', [HomeBuilding.find(b).cn for b in crafted])
        self.ui_goto(page_home_building)
        return len(crafted)

