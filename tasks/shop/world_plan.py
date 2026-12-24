"""
What the NPC shops of the world buy for 尤尼 in a day, and in which shops (tasks/shop/world.py walks to them).

尤尼 is also what growth spends (levels, 灵子, gear, stars), so the shops spend only what the growth does not need
soon: Grow.UniReserve, plus the 尤尼 of every part of the growth plan whose materials the stamina brings in within
UNI_DAYS days (the Planner's plan and farm days), plus WorldShop.UniReserve. A piece of gear the Planner could not read
counts with the most a piece can cost, not with nothing.

The goods follow the shop plan (tasks/shop/planner.py) with WorldShop.Filter; materials are bought only for a need:
- `home`, the building materials, 月麻 / 云棉, meat, leather, sugar, fruits of the shops: what the homestead lacks,
  the needs file of the Home tasks (orders, buildings, the forge: 月麻 for the 月麻布 of the weekly forge);
- `exp`, 星脉结晶: what the growth plan lacks of character experience; 星语果: what the growth plan or the kibo plan
  lacks of kibo experience.

One plan over all the shops: their goods with what is left of the limits (the record of the last visit for a limit
that did not refresh since, the whole limit else), ordered by the filter, within the 尤尼 to spend. Only the shops
with something planned are visited. At each shop the plan is made again from the cards on screen and the balance
read, keeping back what the plan gives to the shops not visited yet.
"""
import math
from functools import lru_cache

from tasks.grow.keywords import ExpItem, Gear
from tasks.planner.model import EXP, FRUIT, UNI, item_key
from tasks.shop.planner import Offer, plan_purchase

# Days of growth whose 尤尼 is kept
UNI_DAYS = 7
# Seconds after which a permanent limit read as sold out counts as unknown again
PERMANENT_RECHECK = 7 * 86400


def period_start(goods, servertime):
    """
    Args:
        goods (ShopGoods):
        servertime (ServerTime):

    Returns:
        float | None: Unix time of the last refresh of the limit, None for a permanent limit
    """
    if goods.period == 'daily':
        return servertime.get_last_update('04:00').timestamp()
    if goods.period == 'weekly':
        return servertime.get_last_update(f'weekday{goods.refresh[1] or 1}-04:00').timestamp()
    # no monthly limit in these shops: a read of one is not kept
    return None


def goods_left(goods, record, servertime):
    """
    Args:
        goods (ShopGoods):
        record (dict): {'<goods id>': [left, unix time of the read]}
        servertime (ServerTime):

    Returns:
        int: Purchases left, the read of the last visit while its limit did not refresh since
    """
    seen = record.get(str(goods.id))
    if not seen:
        return goods.limit
    left, time = seen
    if goods.period == 'permanent':
        # a permanent limit sold out is not on the grid any more: looked at again after a while, in case a card
        # was missed
        if left == 0 and servertime.now().timestamp() - time > PERMANENT_RECHECK:
            return goods.limit
        return left
    start = period_start(goods, servertime)
    if start is not None and time >= start:
        return left
    return goods.limit


def plan_week_uni(plan, days, horizon=UNI_DAYS):
    """
    Args:
        plan (Plan): The plan of the Planner
        days (list[float]): farm_days() of plan.needs
        horizon (int):

    Returns:
        int: 尤尼 of the parts of the plan whose other needs are closed within `horizon` days
    """
    closes = {}
    for need, day in zip(plan.needs, days):
        if need.item == UNI:
            continue
        key = (need.owner, need.part)
        day = day if day >= 0 else math.inf
        closes[key] = max(closes.get(key, 0.), day)
    return sum(need.amount for need in plan.needs
               if need.item == UNI and closes.get((need.owner, need.part), 0.) <= horizon)


@lru_cache(maxsize=1)
def gear_uni_most():
    """
    Returns:
        int: 尤尼 of the most expensive piece of gear from +0 to its highest level
    """
    return max(sum(n for ref, n in gear.cost(0, None).items() if item_key(ref) == UNI) for gear in Gear.all())


def unread_uni(plan):
    """
    Args:
        plan (Plan):

    Returns:
        int: 尤尼 kept for gear the Planner could not read: what it needs is in no part of the plan, so the most it
            can be
    """
    pieces = sum(state.gear_unread for state, target in zip(plan.characters, plan.targets) if target.gear)
    # Who is not in the plan at all: five pieces
    pieces += 5 * len(set(plan.unread) - {state.name for state in plan.characters})
    return pieces * gear_uni_most() if pieces else 0


def exp_caps(exp_short, fruit_short):
    """
    Args:
        exp_short (int): Character experience the growth plan lacks
        fruit_short (int): Kibo experience the plans lack

    Returns:
        tuple[dict, dict]: plan_purchase() caps and worth: the experience short of each kind, the experience of
            each item
    """
    caps = {EXP: max(exp_short, 0), FRUIT: max(fruit_short, 0)}
    worth = {}
    for target, kind in (('hero_soul', EXP), ('kibo', FRUIT)):
        for item in ExpItem.of(target):
            worth[('common_item', item.item)] = (kind, item.exp)
    return caps, worth


def plan_shorts(plan):
    """
    Returns:
        tuple[int, int]: Character and kibo experience the plan lacks
    """
    if plan is None:
        return 0, 0
    exp = sum(need.short for need in plan.needs if need.item == EXP)
    fruit = sum(need.short for need in plan.needs if need.item == FRUIT)
    return exp, fruit


def world_plan(npcs, balance, record, servertime, **plan_kwargs):
    """
    Args:
        npcs (list[ShopNpc]): The shops that may be visited
        balance (int): 尤尼 owned
        record (dict): goods_left()
        servertime (ServerTime):
        **plan_kwargs: plan_purchase(), with the reserve and the caps

    Returns:
        dict[ShopNpc, list[tuple[ShopGoods, int]]]: What each shop buys, the shops with nothing left out
    """
    offers = []
    owner = {}
    for npc in npcs:
        for shop in npc.shops:
            for goods in shop.goods:
                offers.append(Offer(goods=goods, left=goods_left(goods, record, servertime)))
                owner[goods] = npc
    out = {}
    for goods, count in plan_purchase(offers, balance, **plan_kwargs):
        out.setdefault(owner[goods], []).append((goods, count))
    return out


def held_back(plan, visited):
    """
    Args:
        plan (dict[ShopNpc, list[tuple[ShopGoods, int]]]): world_plan()
        visited (set[ShopNpc]): Shops visited today and the one open

    Returns:
        int: 尤尼 the plan gives to the shops not visited yet
    """
    return sum(goods.price * count for npc, bought in plan.items() if npc not in visited for goods, count in bought)
