"""
Make what the orders of the board miss, in the production buildings of 建筑管理.

The orders tell what is missing (tasks/home/order.py), the recipes of the game data tell
what makes it: HomeProduct.group is the production group of the buildings that make a
recipe, a material may be made itself (风铜锭 from 风铜矿 and 木炭), the chain ends at raw
materials that only gathering brings.
"""
import json
import os
import time
from collections import defaultdict
from functools import cache

from alasio.ext import env
from alasio.logger import logger

from tasks.home.keywords import HomeBuilding, HomeProduct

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
