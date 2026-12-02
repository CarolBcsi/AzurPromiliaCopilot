from dataclasses import dataclass
from typing import ClassVar, NamedTuple, Tuple

from module.ocr.keyword import Keyword


class Material(NamedTuple):
    """One ingredient; `items` are the accepted item ids (several qualities of one crop)"""
    amount: int
    items: Tuple[int, ...]


@dataclass(repr=False, eq=False)
class HomeBuilding(Keyword):
    """A building group of 家园 (home_building_group), e.g. 工作台, 烹饪锅"""
    instances: ClassVar = {}

    type: int
    # home_building row ids of each level, level 1 first
    levels: Tuple[int, ...]
    # Recipe tab ids the building produces
    tabs: Tuple[str, ...]


@dataclass(repr=False, eq=False)
class HomeProduct(Keyword):
    """A production recipe (game table products), named after its output item"""
    instances: ClassVar = {}

    # (table, id, amount) of the output
    output: tuple
    # ((table, id, amount), ...) fixed materials
    materials: Tuple[tuple, ...]
    time: int
    tab: str
    type: int
    # Production groups of the buildings that make it (home_building_production.groupId), e.g. (4, 17)
    group: Tuple[int, ...] = ()
    # One material of each slot: (((table, id, amount), ...), ...), e.g. 木炭 from 软木 or 硬木
    choices: Tuple[tuple, ...] = ()
    # Most made by one production run
    limit: int = 0


@dataclass(repr=False, eq=False)
class HomeCooking(Keyword):
    """A cooking recipe (products_multi_quality), e.g. 小份波波饼"""
    instances: ClassVar = {}

    materials: Tuple[Material, ...]
    # ((quality, product id, output item id), ...)
    variants: Tuple[tuple, ...]
    # Base cooking time in seconds of quality 1
    time: int


@dataclass(repr=False, eq=False)
class HomeSeed(Keyword):
    """A seed of 家园 (home_seeds), named after the seed item, e.g. 普通金麦种子"""
    instances: ClassVar = {}

    crop: str
    crop_id: int
    star: int
    seed_item: int
    # (item id, amount) harvested per seed
    harvest: tuple
    grow_seconds: int
    need_water: int


@dataclass(repr=False, eq=False)
class HomeFood(Keyword):
    """A food item (game table food), named after the item"""
    instances: ClassVar = {}

    food_type: int
    pet_satiety: int
    hero_satiety: int


@dataclass(repr=False, eq=False)
class HomeOrder(Keyword):
    """An order of 订单看板 (home_exchange_order). Names repeat across factions, use find_all()"""
    instances: ClassVar = {}

    level: int
    faction: int
    # ((table, id, amount), ...)
    needs: Tuple[tuple, ...]
    reward: Tuple[tuple, ...]
