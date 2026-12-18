"""
The cooking pot (烹饪锅): the food of the 奇波餐桌, cooked from the crops on the production panel (tasks/home/panel.py).

A batch is left to cook, the next run of the pot takes it from the queue (HomeCook is its own task, delayed to the end
of the batch); the Home task feeds the table from the stock.
"""
import math

from alasio.base.timer import Timer
from alasio.logger import logger

from module.base.words import has_word
from module.ocr.ocr import Ocr
from tasks.base.page import page_home_building, page_home_cook, page_home_produce
from tasks.home.building import BUILDING_LIST_DRAG, HomeBuildingList
from tasks.home.feed import HomeFeed
from tasks.home.keywords import HomeBuilding, HomeCooking, HomeFood
from tasks.home.needs import needs_save
from tasks.home.panel import PANEL_QUEUE, PanelTabs, ProductionPanel

# Cooking buildings in 建筑管理: 烹饪锅 (10001) and upgraded 料理铺 (2027, same 5-tab ProductionPanel)
COOKING_POT_ID = 10001
KITCHEN_ID = 2027

# The tabs of the pot: 近期 全部 恢复 战斗 生存, every recipe is in 全部
COOK_TABS = 5
COOK_TAB_ALL = 1
COOK_TABS_NO_RECENT = 4
COOK_TAB_ALL_NO_RECENT = 0
OCR_COOK_TABS = Ocr((350, 115, 820, 175), name='OCR_COOK_TABS')
# Per-row batch ceiling enforced by the cooking pot input box (typing >100 clamps to 100 with MAX greyed out)
COOK_BATCH_MAX = 100
# Items of 金麦 in all qualities, the material shown on the dashboard
WHEAT_ITEMS = (400101, 400102, 400103, 400104, 400105)
WHEAT_KEY = ('common_item', 400101)
WHEAT_MIN_FLOOR = 400


def cook_wheat_shortage(wheat_owned, target, wheat_per=4, cooked=0):
    """
    Wheat short of two cooking targets (at least WHEAT_MIN_FLOOR), after subtracting what was just started.
    """
    floor = max(WHEAT_MIN_FLOOR, 2 * target * wheat_per)
    remaining = max(wheat_owned - cooked * wheat_per, 0)
    return max(floor - remaining, 0)


def cook_recipes():
    """
    Returns:
        list[HomeCooking]: Recipes of the cooking pot that have materials, not the flours of the mill (mill.py)
    """
    from tasks.home.mill import is_mill_recipe
    return [r for r in HomeCooking.all() if r.materials and r.time > 0 and not is_mill_recipe(r)]


class HomeCook(ProductionPanel, HomeBuildingList, HomeFeed):
    def cook_buildings(self):
        """Return placed-candidate cooking buildings in priority order (`烹饪锅`, then `料理铺`)."""
        out = []
        for bid in (COOKING_POT_ID, KITCHEN_ID):
            building = HomeBuilding.find_or_none(bid)
            if building is not None:
                out.append(building)
        return out

    def cook_find_tile(self):
        """
        Locate `烹饪锅` (or upgraded `料理铺`) in `建筑管理` regardless of `NO.x` slot order or
        finished-dish bubbles (fixes Issue #13 where a static `NO.5` template clicked `投食点`).
        """
        targets = self.cook_buildings()
        if not targets:
            return None
        layout = self.building_layout()

        def _pick(found):
            if not found:
                return None
            for wanted in targets:
                for building, tile, _slot in found:
                    if building.id == wanted.id:
                        return tile
            return found[0][1]

        tile = BUILDING_LIST_DRAG.insight(
            self,
            find=lambda: _pick(self.building_view_scan(targets=targets, layout=layout)[0]),
        )
        if tile is None:
            self.building_list_enter()
            tile = BUILDING_LIST_DRAG.insight(
                self,
                find=lambda: _pick(
                    self.building_view_scan(targets=targets, layout=layout, ocr_fallback=True)[0]
                ),
            )
        layout.save()
        if tile is None:
            logger.warning('No 烹饪锅 or 料理铺 in the building list')
            self.building_list_enter()
        return tile

    def cook_open(self) -> bool:
        """
        Open the `烹饪锅` (or `料理铺`) production panel via `HomeBuildingList` pixel-sprite & OCR scan.

        Returns:
            bool: True if the cooking panel is open, False if no cooking building is placed
        """
        if getattr(self, 'device', None) is None:
            return True
        if self.ui_page_appear(page_home_cook):
            return True
        self.building_list_enter()
        self.building_collect()
        tile = self.cook_find_tile()
        if tile is None:
            return False
        wrong_panel = Timer(4.0, count=6)
        for _ in self.loop(skip_first=False, timeout=20):
            if self.ui_page_appear(page_home_cook) or self.ui_page_appear(page_home_produce):
                self.wait_until_stable(PANEL_QUEUE)
                return True
            if self.ui_page_appear(page_home_building):
                wrong_panel.clear()
                self.click_interval(tile, interval=3)
                continue
            if self.ui_additional():
                wrong_panel.clear()
                continue
            wrong_panel.start()
            if wrong_panel.reached():
                logger.warning('Opened non-cooking building panel from 建筑管理, closing back')
                if not self.handle_ui_close(interval=1.5):
                    self.handle_ui_back(interval=1.5)
                wrong_panel.reset()
        logger.warning('Cooking panel did not open in time')
        return False

    def _max_tab_orange(self, count: int) -> int:
        image = self.device.image
        best = 0
        for data in PanelTabs(count).state_list:
            x1, y1, x2, y2 = data['check_button'].area
            area = image[y1:y2, x1:x2].astype(int)
            r, g, b = area[..., 0], area[..., 1], area[..., 2]
            orange = int(((r - b > 70) & (r > 180) & (g > 90) & (g < 190)).sum())
            if orange > best:
                best = orange
        return best

    def cook_tab_layout(self):
        """Return the number of visible tabs and the index of 全部."""
        tabs5 = PanelTabs(COOK_TABS)
        tabs4 = PanelTabs(COOK_TABS_NO_RECENT)
        with_recent = tabs5.get(self) != 'unknown'
        without_recent = tabs4.get(self) != 'unknown'
        if with_recent and not without_recent:
            return COOK_TABS, COOK_TAB_ALL
        if without_recent and not with_recent:
            return COOK_TABS_NO_RECENT, COOK_TAB_ALL_NO_RECENT

        labels = OCR_COOK_TABS.detect_and_ocr(self.device.image)
        if any(has_word(label.ocr_text, '近期') for label in labels):
            return COOK_TABS, COOK_TAB_ALL
        for label in labels:
            if has_word(label.ocr_text, '全部'):
                x = (label.box[0] + label.box[2]) / 2
                if x < 465:
                    return COOK_TABS_NO_RECENT, COOK_TAB_ALL_NO_RECENT
                return COOK_TABS, COOK_TAB_ALL

        if with_recent and without_recent:
            # Wide active orange pill straddling the 12px window overlap while white-on-orange OCR missed:
            # pick whichever layout's centered slot contains more orange highlight pixels.
            if self._max_tab_orange(COOK_TABS_NO_RECENT) > self._max_tab_orange(COOK_TABS):
                return COOK_TABS_NO_RECENT, COOK_TAB_ALL_NO_RECENT
        return COOK_TABS, COOK_TAB_ALL

    def cook_select(self, name):
        if getattr(self, 'device', None) is None:
            return self.panel_select(name, tab=COOK_TAB_ALL, tabs=COOK_TABS)
        if self.panel_selected(name):
            return True
        tabs, tab = self.cook_tab_layout()
        logger.attr('CookTabLayout', f'{tabs} tabs, 全部 index {tab}')
        return self.panel_select(name, tab=tab, tabs=tabs)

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
        if not self.cook_open():
            return 0
        self.panel_collect()
        if getattr(self, 'device', None) is not None and not (
            self.ui_page_appear(page_home_cook) or self.ui_page_appear(page_home_produce)
        ):
            if not self.cook_open():
                return 0
        if not self.cook_select(recipe.cn):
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
        target = self.cook_target(recipe)
        is_wheat = bool(recipe.materials and recipe.materials[0].items == WHEAT_ITEMS)
        if is_wheat:
            wheat_owned, wheat_per = materials[0]
            self.config.HomeWheat.set(wheat_owned)
        started = 0
        if stock >= target:
            logger.info(f'Stock {stock} reached target {target}')
        elif idle <= 0:
            logger.info('No idle row in the cooking queue')
        else:
            remaining = min([target - stock] + [(owned - conf.MaterialReserve) // need for owned, need in materials])
            if remaining <= 0:
                logger.info(f'Materials {materials} are not enough above the reserve {conf.MaterialReserve}')
            else:
                rows_left = idle
                while remaining > 0 and rows_left > 0:
                    batch = min(remaining, COOK_BATCH_MAX)
                    if not self.panel_set_quantity(batch):
                        break
                    logger.info(f'Start cooking {batch}')
                    if not self.panel_start():
                        break
                    started += batch
                    remaining -= batch
                    rows_left -= 1
        if is_wheat:
            short = cook_wheat_shortage(wheat_owned, target, wheat_per=wheat_per, cooked=started)
            needs_save(self.config, 'cook', {WHEAT_KEY: short} if short > 0 else {})
        return started
