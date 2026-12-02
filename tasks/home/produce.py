"""
Make what the orders of the board miss, in the production buildings of 建筑管理.

The orders tell what is missing (tasks/home/order.py), the recipes of the game data tell
what makes it: HomeProduct.group is the production group of the buildings that make a
recipe, a material may be made itself (风铜锭 from 风铜矿 and 木炭), the chain ends at raw
materials that only gathering brings.
"""
import json
import os
import re
import time
from collections import defaultdict
from functools import cache

from alasio.base.timer import Timer
from alasio.ext import env
from alasio.logger import logger

from assets.home.cook.asset import COOK_FINISHED, COOK_IDLE, COOK_START
from assets.home.order.asset import ORDER_CHECK
from module.base.button import ClickButton
from module.ocr.keyword import normalize
from module.ocr.ocr import Digit, Duration, Ocr
from tasks.base.page import page_home_building, page_home_order, page_home_produce
from tasks.home.building import HomeBuildingList
from tasks.home.keywords import HomeBuilding, HomeProduct
from tasks.home.ocr import NeedCounter
from tasks.home.order import HomeOrder
from tasks.item.keywords import resolve_item

# Production group (table home_building_production, groupId) -> HomeBuilding id.
# A stand-in until the data projection carries it next to the buildings.
PRODUCTION_BUILDINGS = {
    1: 1000,  # 工作台
    4: 2004,  # 熔炉
    5: 2008,  # 纺车
    6: 2007,  # 制革台
    7: 2009,  # 元素石炉
    8: 11001,  # 共鸣石台
    9: 10001,  # 烹饪锅
    14: 2014,  # 磨坊
    17: 2020,  # 熔炼铺
    18: 2021,  # 制革铺
    19: 2022,  # 纺织铺
    20: 2023,  # 工作室
    24: 2027,  # 料理铺
    30: 9001,  # 炼金台
}
# Production groups whose recipes are a list with the name inside each cell (productListype 2),
# the others are a grid with the name under each picture, like the cooking pot
LIST_GROUPS = {4, 5, 6, 8, 14, 17, 18, 19}

# The panel of a production building is the one of the cooking pot: queue on the left, recipes in the
# middle, the card of the selected recipe on the right
RECIPE_AREA = (345, 120, 825, 640)
OCR_RECIPE_LIST = Ocr(RECIPE_AREA, name='OCR_RECIPE_LIST')
# Tabs of a building with several (工作台: 生产 装饰 商品 冒险), in the order of HomeBuilding.tabs
RECIPE_TAB = (440, 140)
RECIPE_TAB_PITCH = 96
OCR_PRODUCT_NAME = Ocr((866, 146, 1001, 169), name='OCR_PRODUCT_NAME')
# "拥有数量: 10"
OCR_PRODUCT_STOCK = Digit((865, 171, 977, 193), name='OCR_PRODUCT_STOCK')
# owned/needed under each material, along a curved path: "2850/3", "2.1万/1"
OCR_PRODUCT_MATERIALS = Ocr((845, 255, 1060, 385), name='OCR_PRODUCT_MATERIALS')
REGEX_MATERIAL = re.compile(r'(\d+(?:\.\d+)?)(万?)/(\d+)')
OCR_PRODUCT_QUANTITY = Digit((961, 538, 1047, 563), name='OCR_PRODUCT_QUANTITY')
# The quantity between - and +; a tap opens a number input of Android
PRODUCT_QUANTITY = ClickButton((955, 545, 1050, 578), name='PRODUCT_QUANTITY')
PRODUCT_MIN = ClickButton((862, 548, 900, 574), name='PRODUCT_MIN')
# Rows of the production queue, 空闲中 of the first at y=395; a working row shows made/total and the time left
PRODUCE_ROWS = 4
PRODUCE_ROW_Y = 395
PRODUCE_ROW_PITCH = 66
# Most of one product per run, whatever the orders and the stock allow
PRODUCE_BATCH = 200


def recipe_buildings(recipe):
    """
    Args:
        recipe (HomeProduct):

    Returns:
        list[HomeBuilding]: Buildings that make it, the basic one first (熔炉 before 熔炼铺)
    """
    return [HomeBuilding.find(PRODUCTION_BUILDINGS[g]) for g in recipe.group if g in PRODUCTION_BUILDINGS]


@cache
def item_recipes():
    """
    Returns:
        dict[tuple[str, int], HomeProduct]: (table, id) of an output -> the recipe that makes it in a building
    """
    out = {}
    for recipe in HomeProduct.all():
        key = recipe.output[:2]
        if key not in out and recipe_buildings(recipe):
            out[key] = recipe
    return out


def item_recipe(ref):
    """
    Args:
        ref: (table, id) or (table, id, amount)

    Returns:
        HomeProduct | None: The recipe that makes the item, None for a raw material
    """
    return item_recipes().get(tuple(ref[:2]))


def production_needs(missing, depth=4):
    """
    What to make for what the orders miss, materials included, without the stock of the materials.

    Args:
        missing (dict[tuple[str, int], int]): (table, id) -> amount the orders miss
        depth (int): Longest chain followed

    Returns:
        tuple[dict[tuple[str, int], int], dict[tuple[str, int], int]]:
            Products to make, deepest material first: (table, id) -> amount;
            raw materials they need: (table, id) -> amount
    """
    make = defaultdict(int)
    raw = defaultdict(int)
    level = {}

    def add(key, amount, d):
        # currencies (元素微粒 ...) are not made for orders, their recipes only exchange one for another
        recipe = item_recipe(key) if key[0] == 'common_item' else None
        if recipe is None or d > depth:
            raw[key] += amount
            return
        make[key] += amount
        level[key] = max(level.get(key, 0), d)
        for table, ident, per in recipe.materials:
            add((table, ident), per * amount, d + 1)
        # one material of each choice slot, whichever the building has; counted by its first option
        for options in recipe.choices:
            table, ident, per = options[0]
            raw[(table, ident)] += per * amount

    for key, amount in missing.items():
        if amount > 0:
            add(tuple(key), amount, 0)
    order = sorted(make, key=lambda k: -level[k])
    return {k: make[k] for k in order}, dict(raw)


def save_needs(config, raw):
    """
    Write the raw materials the orders are short of, for the Gather task:
    config/<config>.needs.json, {"version": 1, "time": <unix seconds>, "items": {"common_item:303000": 40}}

    Args:
        config: The config of the task
        raw (dict[tuple[str, int], int]): (table, id) -> amount still short
    """
    if config.is_template_config:
        return
    items = {f'{table}:{ident}': int(amount) for (table, ident), amount in sorted(raw.items()) if amount > 0}
    file = os.path.join(str(env.PROJECT_ROOT), 'config', f'{config.config_name}.needs.json')
    with open(file, 'w', encoding='utf-8') as f:
        json.dump({'version': 1, 'time': int(time.time()), 'items': items}, f, ensure_ascii=False, indent=1)
    logger.attr('OrderNeeds', items)


def parse_material(text):
    """
    Args:
        text (str): "2850/3", "2.1万/1", "0/2"

    Returns:
        tuple[int, int] | None: (owned, needed), owned rounded down as shown
    """
    result = REGEX_MATERIAL.search(text.replace(',', ''))
    if not result:
        return None
    owned = float(result.group(1)) * (10000 if result.group(2) else 1)
    return int(owned), int(result.group(3))


def material_keys(recipe, materials):
    """
    The items of the counters of a card: a card draws the choice slots first (闪锡矿: the element particle,
    then 风铜矿), the fixed materials in the order of the data.

    Args:
        recipe (HomeProduct):
        materials (list[tuple[int, int]]): (owned, needed) of one product, along the path of the card

    Returns:
        list[tuple[str, int] | None]: (table, id) of each counter, None if the needs do not fit the recipe
    """
    fixed = [m for m in recipe.materials]
    choices = [c[0] for c in recipe.choices]
    needs = [need for _, need in materials]
    for refs in (choices + fixed, fixed + choices):
        if [r[2] for r in refs] == needs:
            return [tuple(r[:2]) for r in refs]
    return [None] * len(materials)


class HomeProduce(HomeBuildingList, HomeOrder):
    def produce_collect(self):
        """
        Take the finished goods of the rows of the queue, the panel needs free rows.

        Pages:
            in: page_home_produce
            out: page_home_produce
        """
        timer = Timer(1.5, count=3)
        for _ in self.loop(skip_first=False):
            if not self.on_page(page_home_produce):
                continue
            rows = self.match_multi(COOK_FINISHED, search=None)
            if not rows:
                if not timer.started():
                    timer.start()
                if timer.reached():
                    break
                continue
            timer.clear()
            interval = self.get_interval_timer(COOK_FINISHED, interval=2)
            if interval.reached():
                logger.info(f'Take finished goods at {rows[0].area}')
                self.device.click(rows[0])
                interval.reset()

    def produce_idle_rows(self):
        return len(self.match_multi(COOK_IDLE, search=None))

    def produce_busy_seconds(self):
        """
        Returns:
            int: Seconds until the working rows of the queue are done, 0 if every row is idle

        Pages:
            in: page_home_produce, finished goods taken
        """
        idle = [b.area[1] for b in self.match_multi(COOK_IDLE, search=None)]
        seconds = 0
        for row in range(PRODUCE_ROWS):
            y = PRODUCE_ROW_Y + PRODUCE_ROW_PITCH * row
            if any(abs(y - i) < 15 for i in idle):
                continue
            left = Duration((236, y + 10, 330, y + 32), name='OCR_ROW_TIME').ocr_single_line(self.device.image)
            seconds = max(seconds, int(left.total_seconds()) or 60)
        return seconds

    def is_product_selected(self, recipe):
        return normalize(OCR_PRODUCT_NAME.ocr_single_line(self.device.image)) == normalize(recipe.cn)

    def produce_select(self, building, recipe):
        """
        Select a recipe: its tab, then its cell found by the name.

        Returns:
            bool: If the card shows the recipe

        Pages:
            in: page_home_produce
        """
        if self.is_product_selected(recipe):
            return True
        if recipe.tab in building.tabs:
            index = building.tabs.index(recipe.tab)
            tab = (RECIPE_TAB[0] + RECIPE_TAB_PITCH * index, RECIPE_TAB[1])
            self.device.click(ClickButton((tab[0] - 30, tab[1] - 20, tab[0] + 30, tab[1] + 20), name='RECIPE_TAB'))
            for _ in self.loop(skip_first=False, timeout=1):
                pass
        for _ in self.loop(skip_first=False, timeout=6):
            cell = self.recipe_cell(recipe)
            if cell is None:
                continue
            self.device.click(cell)
            for _ in self.loop(skip_first=False, timeout=3):
                if self.is_product_selected(recipe):
                    return True
        logger.warning(f'Recipe {recipe.cn} not found in {building.cn}')
        return False

    def recipe_cell(self, recipe):
        """
        Returns:
            ClickButton | None: The cell of a recipe in view, found by its name
        """
        target = normalize(recipe.cn)
        grid = not set(recipe.group) & LIST_GROUPS
        for result in OCR_RECIPE_LIST.detect_and_ocr(self.device.image):
            if normalize(result.ocr_text) != target:
                continue
            x1, y1, x2, y2 = result.box
            x = (x1 + x2) // 2
            # a grid has the picture above the name, a list has the name inside the cell
            cell = (x - 30, y1 - 70, x + 30, y1 - 20) if grid else result.box
            return ClickButton(cell, name=f'RECIPE_{recipe.cn}')
        return None

    def produce_materials(self, needs=()):
        """
        Args:
            needs (list[int]): The amounts the recipe may need of one material, to read counters missing their slash

        Returns:
            list[tuple[int, int]]: (owned, needed) of each material of the card, along its path
        """
        out = []
        for result in sorted(OCR_PRODUCT_MATERIALS.detect_and_ocr(self.device.image), key=lambda r: r.box[0]):
            if '万' in result.ocr_text or not re.search(r'\d', result.ocr_text):
                counter = parse_material(result.ocr_text)
            else:
                # the loose read may take the slash for a digit ("67/1" -> "6771"), the ink is read again tightly
                x1, y1, x2, y2 = result.box
                ocr = NeedCounter((x1, y1 - 1, x2, y2 + 1), needs=needs, name='OCR_MATERIAL')
                owned, _, need = ocr.ocr_single_line(self.device.image)
                counter = (owned, need) if need else None
            if counter is not None:
                out.append(counter)
        return out

    def produce_set_quantity(self, quantity):
        """
        Type the quantity into the number input of the card.

        Returns:
            bool: If the card shows the quantity

        Pages:
            in: page_home_produce
            out: page_home_produce
        """
        for _ in range(2):
            self.device.click(PRODUCT_QUANTITY)
            for _ in self.loop(skip_first=False, timeout=1.5):
                if not self.ui_page_appear(page_home_produce):
                    # the number input covers the panel
                    break
            # a key per digit replaces the selected number, then Enter
            keys = ' '.join(str(7 + int(d)) for d in str(quantity))
            self.device.adb_shell(f'input keyevent {keys} 66')
            for _ in self.loop(skip_first=False, timeout=3):
                if self.ui_page_appear(page_home_produce) and \
                        OCR_PRODUCT_QUANTITY.ocr_single_line(self.device.image) == quantity:
                    return True
        logger.warning(f'Quantity {quantity} not set')
        return False

    def produce_start(self, idle):
        """
        Pages:
            in: page_home_produce, the card at its quantity
            out: page_home_produce, the batch on a row
        """
        for _ in self.loop(skip_first=False):
            if self.produce_idle_rows() < idle:
                break
            if self.appear_then_click(COOK_START, interval=3):
                continue
            if self.ui_additional():
                continue

    def produce_recipe(self, building, recipe, want, reserve):
        """
        Make what the stock of a product misses of `want`, from the materials in stock,
        keeping `reserve` of each raw material.

        Returns:
            tuple[int, int, list[tuple[int, int]]]: Made, stock before, (owned, needed) of the materials

        Pages:
            in: page_home_produce
            out: page_home_produce
        """
        if not self.produce_select(building, recipe):
            return 0, 0, []
        # needed amounts of one product
        self.device.click(PRODUCT_MIN)
        for _ in self.loop(skip_first=False, timeout=1):
            pass
        stock = OCR_PRODUCT_STOCK.ocr_single_line(self.device.image)
        expected = sorted(m[2] for m in recipe.materials) + sorted(c[0][2] for c in recipe.choices)
        materials = self.produce_materials(expected)
        logger.attr('Product', f'{recipe.cn} stock {stock}, materials {materials}')
        if sorted(need for _, need in materials) != sorted(expected):
            logger.warning(f'Materials of {recipe.cn} unreadable: {materials}, expect {expected}')
            return 0, stock, materials
        # the reserve keeps raw materials, the goods the plan makes for the orders are for the orders
        keys = material_keys(recipe, materials)
        keep = [reserve if key is None or key[0] != 'common_item' or item_recipe(key) is None else 0 for key in keys]
        can = min((owned - k) // need for (owned, need), k in zip(materials, keep)) if materials else 0
        make = min(want - stock, can, recipe.limit or PRODUCE_BATCH, PRODUCE_BATCH)
        if make <= 0:
            logger.info(f'Make no {recipe.cn}: want {want}, stock {stock}, materials allow {max(can, 0)}')
            return 0, stock, materials
        idle = self.produce_idle_rows()
        if not idle:
            logger.info(f'No free row in {building.cn}')
            return 0, stock, materials
        if not self.produce_set_quantity(make):
            return 0, stock, materials
        logger.info(f'Make {make} {recipe.cn} in {building.cn}')
        self.produce_start(idle)
        return make, stock, materials

    def produce_building(self, building, plan, reserve, stock):
        """
        Open a building and make what the plan asks of it.

        Args:
            building (HomeBuilding):
            plan (list[tuple[HomeProduct, int]]): Recipes of the building, the stock the orders and the
                products made of them need
            reserve (int):
            stock (dict[tuple[str, int], int]): Filled with the stock of the materials the cards show

        Returns:
            int: Seconds of production started (base time), or until the rows still working are done

        Pages:
            in: page_home_building
            out: page_home_building
        """
        logger.hr(f'Produce {building.cn}', level=2)
        self.building_collect()
        tile = self.building_find(building)
        if tile is None:
            # the search ends at the bottom, the next one starts at the top
            self.building_list_enter()
            return 0
        for _ in self.loop(skip_first=False):
            if self.ui_page_appear(page_home_produce):
                break
            if self.ui_page_appear(page_home_building):
                timer = self.get_interval_timer(tile, interval=3)
                if timer.reached():
                    self.device.click(tile)
                    timer.reset()
                continue
            if self.ui_additional():
                continue
        self.wait_until_stable(ClickButton((150, 370, 345, 645), name='PRODUCE_QUEUE'))
        self.produce_collect()
        seconds = self.produce_busy_seconds()
        if seconds:
            # what the rows make is not in stock yet, making it again would waste the materials
            logger.info(f'{building.cn} is still producing, done in {seconds}s')
            plan = []
        for recipe, want in plan:
            made, _, materials = self.produce_recipe(building, recipe, want, reserve)
            seconds += made * recipe.time
            for key, (owned, need) in zip(material_keys(recipe, materials), materials):
                if key is not None:
                    stock[key] = owned - made * need
        self.ui_goto(page_home_building)
        self.building_list_enter()
        return seconds

    def produce(self):
        """
        Make what the orders of the board miss, from the materials in stock.

        Returns:
            int: Seconds of production started (base time of the recipes, the buildings are faster)

        Pages:
            in: Any
            out: page_home_building or page_home_order
        """
        logger.hr('Home produce', level=1)
        conf = self.config.HomeProduce
        levels = {'high': 3, 'middle': 2, 'normal': 1}
        ranks = [levels[o] for o in conf.Orders if o in levels]
        self.ui_ensure(page_home_order)
        for _ in self.loop(skip_first=False, timeout=3):
            if self.appear(ORDER_CHECK):
                break
        demands = sorted((d for d in self.order_demands() if d[0].level in ranks),
                         key=lambda d: (ranks.index(d[0].level), -d[0].reward[0][2] if d[0].reward else 0))
        # the counter of a card shows the stock, shared by every order of the item
        need = defaultdict(int)
        have = defaultdict(int)
        for order, owned, amount in demands:
            key = tuple(order.needs[0][:2])
            need[key] += amount
            have[key] = max(have[key], owned)
        missing = {key: need[key] - have[key] for key in need if need[key] > have[key]}
        make, raw = production_needs(missing)
        logger.attr('ProduceMake', {resolve_item(k).cn: v for k, v in make.items()})
        logger.attr('ProduceRaw', {getattr(resolve_item(k), 'cn', k): v for k, v in raw.items()})
        # the buildings of the products, the deepest material first; the stock an order misses
        # is counted again on the card, goods taken from the queue of its building are in it
        plan = {}
        for key, amount in make.items():
            recipe = item_recipe(key)
            building = recipe_buildings(recipe)[0]
            plan.setdefault(building.id, (building, []))[1].append((recipe, amount + have.get(key, 0)))
        seconds = 0
        stock = {}
        if plan:
            self.building_list_enter()
            for building, recipes in plan.values():
                seconds = max(seconds, self.produce_building(building, recipes, conf.MaterialReserve, stock))
        # what gathering has to bring: the raw materials of the chains beyond what the cards showed in stock
        short = {key: amount - max(stock.get(key, 0), 0) for key, amount in raw.items()}
        short = {key: amount for key, amount in short.items() if amount > 0}
        save_needs(self.config, short)
        if short:
            self.config.task_call('Gather', force_call=False)
        logger.attr('ProduceSeconds', seconds)
        return seconds
