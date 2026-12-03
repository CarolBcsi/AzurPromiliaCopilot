"""
Seeds from 栗栗花小铺, the seed shop of the homestead, for 闪亮的硬币 (currency 103).

The coordinator's rules (2026-12-03): only seeds the farm plan needs for the next runs, within the daily limits
of the shop, never below HomeFarm.CoinReserve, at most HomeFarm.DailySpend a day; the price shown must be
闪亮的硬币 and the goods the intended seed, else nothing is bought.

The shop is an NPC in the homestead scene (plane 701001), not a page of the hub: the trip to her is the World
part of this chore.
"""
import math

from tasks.home.keywords import HomeShopGoods, HomeSeed

SEED_SHOP = 200001
SHOP_CURRENCY = ('currency', 103)
# 栗栗花小铺 on the map of the homestead (world_markers 701301)
SEED_SHOP_PLANE = 701001
SEED_SHOP_POSITION = (-69.33, -2.98)


def seed_packs(level=999):
    """
    Returns:
        dict[int, HomeShopGoods]: Seed item id -> the daily pack of the shop the player level unlocks
    """
    out = {}
    for goods in HomeShopGoods.instances.values():
        if goods.shop != SEED_SHOP or tuple(goods.cost[:2]) != SHOP_CURRENCY:
            continue
        if goods.refresh[:1] != (4,) or goods.item[2] <= 1 or goods.player_level > level:
            continue
        out[goods.item[1]] = goods
    return out


def plan_seed_purchase(wanted, coins, spent, reserve, cap, level=999, bought=None):
    """
    Packs to buy for the seeds the farm plan misses.

    Args:
        wanted (list[tuple[HomeSeed, int]]): Seeds the plan would plant beyond the stock, most needed first
        coins (int): 闪亮的硬币 owned
        spent (int): Coins spent on seeds today
        reserve (int): Coins never spent
        cap (int): Coins spent on seeds a day at most
        level (int): Player level, packs unlock with it
        bought (dict[int, int]): Goods id -> packs bought today, the shop shows what is left

    Returns:
        list[tuple[HomeShopGoods, int]]: (goods, packs)
    """
    bought = bought or {}
    budget = min(coins - reserve, cap - spent)
    packs = seed_packs(level)
    out = []
    for seed, amount in wanted:
        goods = packs.get(seed.seed_item)
        if goods is None or amount <= 0 or budget <= 0:
            continue
        price = goods.cost[2]
        count = min(math.ceil(amount / goods.item[2]), goods.limit - bought.get(goods.id, 0), budget // price)
        if count > 0:
            out.append((goods, count))
            budget -= count * price
    return out


def shop_seed(goods):
    """
    Returns:
        HomeSeed | None: The seed of a pack, the plain star the shop sells
    """
    return next((s for s in HomeSeed.all() if s.seed_item == goods.item[1]), None)
