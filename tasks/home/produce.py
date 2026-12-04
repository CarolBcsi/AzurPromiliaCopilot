"""
Make what the orders of the board miss, in the production buildings of 建筑管理.

The orders tell what is missing (tasks/home/order.py), the recipes of the game data tell
what makes it: HomeProduct.group is the production group of the buildings that make a
recipe, a material may be made itself (风铜锭 from 风铜矿 and 木炭), the chain ends at raw
materials that only gathering brings.
"""
from collections import defaultdict
from functools import cache

from alasio.logger import logger

from tasks.base.page import page_home_building, page_home_order, page_home_produce
from tasks.home.building import HomeBuildingList
from tasks.home.keywords import HomeBuilding, HomeProduct
from tasks.home.needs import needs_load
from tasks.home.order import HomeOrder
from tasks.home.panel import PANEL_QUEUE, ProductionPanel
from tasks.item.keywords import resolve_item

# Most of one product per run, whatever the orders and the stock allow
PRODUCE_BATCH = 200


@cache
def production_buildings():
    """
    Returns:
        dict[int, HomeBuilding]: Production group (home_building_production.groupId) -> the building of it
    """
    return {b.production_group: b for b in HomeBuilding.instances.values() if b.production_group}


def recipe_buildings(recipe):
    """
    Args:
        recipe (HomeProduct):

    Returns:
        list[HomeBuilding]: Buildings that make it, the basic one first (熔炉 before 熔炼铺)
    """
    groups = production_buildings()
    return [groups[g] for g in recipe.group if g in groups]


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


class HomeProduce(ProductionPanel, HomeBuildingList, HomeOrder):
    # Products started by the last produce()
    produce_made = 0

    def produce_select(self, building, recipe):
        """
        Select a recipe on the panel of a building: its tab, then its cell.

        Returns:
            bool: If the card shows the recipe

        Pages:
            in: page_home_produce
        """
        tab = building.tabs.index(recipe.tab) if recipe.tab in building.tabs else None
        return self.panel_select(recipe.cn, tab=tab, tabs=len(building.tabs), grid=building.list_type != 2)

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
        card = self.panel_card([m[2] for m in recipe.materials] + [c[0][2] for c in recipe.choices])
        if card is None:
            return 0, 0, []
        stock, materials = card
        logger.attr('Product', f'{recipe.cn} stock {stock}, materials {materials}')
        # the reserve keeps raw materials, the goods the plan makes for the orders are for the orders
        keys = material_keys(recipe, materials)
        keep = [reserve if key is None or key[0] != 'common_item' or item_recipe(key) is None else 0 for key in keys]
        can = min((owned - k) // need for (owned, need), k in zip(materials, keep)) if materials else 0
        make = min(want - stock, can, recipe.limit or PRODUCE_BATCH, PRODUCE_BATCH)
        if make <= 0:
            logger.info(f'Make no {recipe.cn}: want {want}, stock {stock}, materials allow {max(can, 0)}')
            return 0, stock, materials
        if not self.panel_idle_rows():
            logger.info(f'No free row in {building.cn}')
            return 0, stock, materials
        if not self.panel_set_quantity(make):
            return 0, stock, materials
        logger.info(f'Make {make} {recipe.cn} in {building.cn}')
        if not self.panel_start():
            return 0, stock, materials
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
            list[int]: Seconds until each working row of the building is done, with what was started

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
            return []
        for _ in self.loop(skip_first=False):
            if self.ui_page_appear(page_home_produce):
                break
            if self.ui_page_appear(page_home_building):
                self.click_interval(tile, interval=3)
                continue
            if self.ui_additional():
                continue
        self.wait_until_stable(PANEL_QUEUE)
        self.panel_collect()
        busy = self.panel_finish_times()
        if busy:
            # what the rows make is not in stock yet, making it again would waste the materials
            logger.info(f'{building.cn} is still producing, done in {max(busy)}s')
            plan = []
        started = 0
        for recipe, want in plan:
            made, _, materials = self.produce_recipe(building, recipe, want, reserve)
            started += made
            for key, (owned, need) in zip(material_keys(recipe, materials), materials):
                if key is not None:
                    stock[key] = owned - made * need
        if started:
            self.produce_made += started
            self.device.screenshot()
            busy = self.panel_finish_times()
        self.ui_goto(page_home_building)
        self.building_list_enter()
        return busy

    def produce(self):
        """
        Make what the orders of the board miss, from the materials in stock.

        Returns:
            list[int]: Seconds until each working row of the buildings visited is done

        Pages:
            in: Any
            out: page_home_building or page_home_order
        """
        logger.hr('Home produce', level=1)
        conf = self.config.HomeProduce
        self.produce_made = 0
        levels = {'high': 3, 'middle': 2, 'normal': 1}
        ranks = [levels[o] for o in conf.Orders if o in levels]
        self.ui_ensure(page_home_order)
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
        # the forging of the week, see HomeForge.forge(): its products are made with the order goods
        for key, amount in needs_load(self.config, 'make').items():
            if item_recipe(key) is not None:
                missing[key] = missing.get(key, 0) + amount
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
        finish = []
        stock = {}
        if plan:
            self.building_list_enter()
            for building, recipes in plan.values():
                finish += self.produce_building(building, recipes, conf.MaterialReserve, stock)
        # what gathering has to bring: the raw materials of the chains beyond what the cards showed in stock
        short = {key: amount - max(stock.get(key, 0), 0) for key, amount in raw.items()}
        short = {key: amount for key, amount in short.items() if amount > 0}
        logger.attr('OrderShort', {f'{t}:{i}': n for (t, i), n in sorted(short.items())})
        # see HomeUI.home_needs_save()
        if self.home_needs is not None:
            self.home_needs.update(short)
        logger.attr('ProduceFinish', finish)
        return finish
