"""
Which orders of the board to work on, from the game data and the account: the stock HomeProduce reads on the
cards of the buildings, the buildings placed, and how fast each raw material comes in.

The weekly quests count orders, not coins: 完成5笔家园交易站订单 (weekly activity, 20 points) and
完成8个家园交易站订单 (battle pass, 800 exp). A full board (订单上限 15/15) gets no new orders, so the board is
worked the way a player works it:
- an order whose goods are there is submitted at once (HomeOrder.order_submit_all);
- the others are ranked by the days until they can be submitted: the stock covers what it can, the shortest orders
  take it first, a product is made in the buildings, a raw material comes at the pace of its source (the daily
  limits of the world shops, the farm, gathering, or the pace its count grew on the board, which is all the ranch
  goods 磨损部件 / 星质原液 / 元素凝质 have);
- only the FOCUS soonest orders get production and the needs file (farm, shops, gathering), so a giant order
  (21 古力炉, 23 彩窗装饰) never takes the materials, the queues or the shopping of the small ones; a spare slot
  goes to an order whose materials were never read, so its buildings are visited and the next plan knows;
- an order that can not be submitted within HORIZON days (ranch goods nobody makes, a chain through a building the
  homestead can not have) is hopeless: the free refreshes of the board (总刷新次数) replace it, the worst first.

Rates are estimates to rank the orders and to tell a week from a month, not amounts to buy: the amounts are the
shortages of the chosen orders.
"""
import math
import time
from collections import defaultdict
from dataclasses import dataclass, field

from module.config.config_file import ConfigFile
from tasks.home.produce import item_recipe, iter_order_needs, recipe_buildings

# Orders that get production and the needs file at once; each building has 4 rows
FOCUS = 4
# Days within which an order is worth working on, the period of the weekly quests
HORIZON = 7
# Days until a building the homestead lacks but can craft (CONSTRUCT_ORDER) is placed and producing
BUILD_DAYS = 1
# Rows of a production building
ROWS = 4
# A pace read from the board needs this long between two reads
SEEN_WINDOW = 12 * 3600
# What the sources bring of a raw material a day when the board has not shown it grow yet. Farm: the free slots of
# the seed queue, a harvest each, at most every 4 hours (the pace of Home). Gather: one trip of Gather.
FARM_SLOTS = 12
FARM_HARVESTS = 6
GATHER_DAY = 200
INF = math.inf


def order_sig(order):
    """
    Returns:
        tuple: The same order of another faction (磨损部件大批收购 of 10, 11, 12) has the same signature
    """
    return order.cn, order.level, tuple(order.needs), tuple(order.reward)


def order_reward(order):
    return order.reward[0][2] if order.reward else 0


def is_ready(order, have, need):
    return all(h >= n for _, h, n in iter_order_needs(order, have, need))


@dataclass
class OrderAssess:
    order: object
    have: object
    need: object
    # Days until it can be submitted, INF if never at the known pace
    days: float = 0
    # Raw materials short after the stock: (table, id) -> amount
    raw: dict = field(default_factory=dict)
    # Products to make: (table, id) -> amount
    make: dict = field(default_factory=dict)
    # HomeBuilding ids the chain needs and the homestead does not have
    blocked: set = field(default_factory=set)
    # A raw material short comes at a pace not known yet (the board has not been read long enough)
    unknown: bool = False

    @property
    def demand(self):
        return self.order, self.have, self.need

    def __str__(self):
        days = 'never' if self.days == INF else f'{self.days:.1f}d'
        return f'{self.order.cn} {days}'


@dataclass
class OrderPlan:
    # Every order of the board, soonest first
    ranked: list
    # The ones to make and buy for, soonest first
    focus: list
    # The ones to refresh, worst first
    hopeless: list


def order_chain(order, have, need, pool, absent=(), reserve=0):
    """
    What an order still lacks, taking what it can from `pool` (consumed).

    Args:
        order (HomeOrder):
        have: The counter(s) of the card
        need: The counter(s) of the card
        pool (dict[tuple[str, int], int]): Stock left, (table, id) -> amount
        absent (Iterable[int]): HomeBuilding ids not placed
        reserve (int): Raw materials production keeps (HomeProduce.MaterialReserve), not kept from a submit

    Returns:
        tuple[dict, dict, set, int]: raw materials short, products to make, buildings missing, craft seconds
    """
    raw = defaultdict(int)
    make = defaultdict(int)
    blocked = set()
    seconds = 0

    def walk(key, amount, depth):
        nonlocal seconds
        if amount <= 0:
            return
        recipe = item_recipe(key) if key[0] == 'common_item' else None
        keep = reserve if depth and recipe is None else 0
        taken = min(max(pool.get(key, 0) - keep, 0), amount)
        pool[key] = pool.get(key, 0) - taken
        amount -= taken
        if amount <= 0:
            return
        if recipe is None or depth > 4:
            raw[key] += amount
            return
        buildings = recipe_buildings(recipe)
        if all(b.id in absent for b in buildings):
            blocked.add(buildings[0].id)
        make[key] += amount
        seconds += amount * recipe.time
        for table, ident, per in recipe.materials:
            walk((table, ident), per * amount, depth + 1)
        for options in recipe.choices:
            table, ident, per = options[0]
            walk((table, ident), per * amount, depth + 1)

    for key, _, n in iter_order_needs(order, have, need):
        walk(key, n, 0)
    return dict(raw), dict(make), blocked, seconds


def order_days(raw, blocked, seconds, rates, constructible=()):
    """
    Args:
        raw (dict): Raw materials short
        blocked (set): Buildings missing
        seconds (int): Craft time of the products
        rates (dict[tuple[str, int], float | None]): Raw material -> amount a day, None if not known yet
        constructible (Iterable[int]): HomeBuilding ids the homestead can craft

    Returns:
        tuple[float, bool]: Days until the order can be submitted, if a pace is not known yet
    """
    days = seconds / ROWS / 86400
    unknown = False
    for key, short in raw.items():
        rate = rates.get(key, 0)
        if rate is None:
            unknown = True
            rate = 0
        days = max(days, short / rate if rate > 0 else INF)
    if blocked:
        days += BUILD_DAYS if all(b in constructible for b in blocked) else INF
    return days, unknown


def board_stock(demands):
    """
    A card shows no more than it asks for: 500/500 蜜汁 with 12,000 there.

    Returns:
        tuple[dict[tuple[str, int], int], dict[tuple[str, int], int]]: What the homestead has of the goods a card
            lacks, and what it has at least of the others
    """
    stock, lacked = {}, set()
    for order, have, need in demands:
        for key, h, n in iter_order_needs(order, have, need):
            stock[key] = max(stock.get(key, 0), h)
            if h < n:
                lacked.add(key)
    return ({key: h for key, h in stock.items() if key in lacked},
            {key: h for key, h in stock.items() if key not in lacked})


def plan_orders(demands, stock, rates, absent=(), constructible=(), reserve=0, levels=None, focus=FOCUS,
                horizon=HORIZON):
    """
    Args:
        demands (list[tuple[HomeOrder, have, need]]): The board, HomeOrder.order_demands()
        stock (dict[tuple[str, int], int]): What the homestead has
        rates (dict[tuple[str, int], float]): Raw material -> amount a day
        absent (Iterable[int]): HomeBuilding ids not placed
        constructible (Iterable[int]): Of them, the ones the homestead can craft
        reserve (int): Raw materials production keeps
        levels (Iterable[int] | None): Order levels production works for (HomeProduce.Orders), None for all
        focus (int): Orders worked on at once
        horizon (float): Days within which an order is worth it

    Returns:
        OrderPlan:
    """
    absent = set(absent)
    stock = dict(stock)
    counts, least = board_stock(demands)
    stock.update(counts)
    for key, amount in least.items():
        stock[key] = max(stock.get(key, 0), amount)
    open_ = []
    for demand in demands:
        if is_ready(*demand):
            # submitted before anything is made
            for key, _, n in iter_order_needs(*demand):
                stock[key] = stock.get(key, 0) - n
        else:
            open_.append(demand)

    def alone(demand):
        raw, _, blocked, seconds = order_chain(*demand, pool=dict(stock), absent=absent, reserve=reserve)
        return order_days(raw, blocked, seconds, rates, constructible)[0], -order_reward(demand[0])

    # the stock goes to the soonest orders first
    pool = dict(stock)
    ranked = []
    for demand in sorted(open_, key=alone):
        raw, make, blocked, seconds = order_chain(*demand, pool=pool, absent=absent, reserve=reserve)
        days, unknown = order_days(raw, blocked, seconds, rates, constructible)
        # a material never read (the cards of its building not seen yet) may well be in stock
        unknown |= any(key not in stock for key in raw)
        ranked.append(OrderAssess(*demand, days=days, raw=raw, make=make, blocked=blocked, unknown=unknown))
    # orders not judged yet: the fewest raw materials first
    ranked.sort(key=lambda a: (a.days, sum(a.raw.values()) if a.unknown else 0, -order_reward(a.order)))
    allowed = [a for a in ranked if levels is None or a.order.level in levels]
    chosen = [a for a in allowed if a.days <= horizon][:focus]
    # spare slots go to the orders whose materials were never read: making for them reads the cards of their
    # buildings, the next plan knows the stock
    chosen += [a for a in allowed if a.days > horizon and a.unknown][:focus - len(chosen)]
    # an order waiting for the pace of its material is judged once the board has been read long enough
    hopeless = sorted((a for a in ranked if a.days > horizon and not a.unknown),
                      key=lambda a: (-a.days, order_reward(a.order)))
    return OrderPlan(ranked=ranked, focus=chosen, hopeless=hopeless)


class OrderRecord:
    """
    config/<config>.orders.json: what the homestead had when last read, and how the counts grew.

        {"stock": {"common_item:302017": [118, 1797452546]},              # amount, time read
         "seen": {"common_item:302017": [1797200000, 107, 1797452546, 118]},  # first and last read of a growth
         "least": {"common_item:360005": [500, 1797452546]}}                  # no count: there is this much or more
    """

    def __init__(self, config):
        self.file = ConfigFile(config, 'orders')
        self.readonly = bool(getattr(config, 'is_template_config', False))
        data = self.file.load() if (not self.readonly and self.file.exists()) else {}
        self.stock, self.least = ({
            ref: (int(value[0]), int(value[1])) for key, value in (data.get(name) or {}).items()
            if (ref := _ref(key)) is not None} for name in ('stock', 'least'))
        self.seen = {}
        for key, value in (data.get('seen') or {}).items():
            ref = _ref(key)
            if ref is not None and len(value) == 4:
                self.seen[ref] = tuple(int(v) for v in value)

    def update(self, stock, least=(), now=None):
        """
        Args:
            stock (dict[tuple[str, int], int]): Amounts read now
            least (dict[tuple[str, int], int]): Goods of which there is this much or more, see board_stock()
            now (float):
        """
        now = int(time.time() if now is None else now)
        for key, amount in stock.items():
            amount = int(amount)
            if amount < 0:
                continue
            self.stock[key] = (amount, now)
            self.least.pop(key, None)
            first = self.seen.get(key)
            if first is None or amount < first[3]:
                # a new count, or the count went down: something used it, the pace starts again
                self.seen[key] = (now, amount, now, amount)
            else:
                self.seen[key] = (first[0], first[1], now, amount)
        for key, amount in dict(least).items():
            # a card of a building read after the board knows better
            if key not in stock and amount > self.stock.get(key, (0, 0))[0]:
                self.least[key] = (int(amount), now)

    def amounts(self):
        """
        Returns:
            dict[tuple[str, int], int]: What there is at least
        """
        return {key: amount for key, (amount, _) in {**self.stock, **self.least}.items()}

    def pace(self, key):
        """
        Returns:
            float | None: Amount a day the count grew, None if not read long enough
        """
        seen = self.seen.get(key)
        if seen is None or seen[2] - seen[0] < SEEN_WINDOW:
            return None
        return (seen[3] - seen[1]) * 86400 / (seen[2] - seen[0])

    def save(self):
        if self.readonly:
            return
        self.file.save({
            'stock': {f'{t}:{i}': list(v) for (t, i), v in sorted(self.stock.items())},
            'seen': {f'{t}:{i}': list(v) for (t, i), v in sorted(self.seen.items())},
            'least': {f'{t}:{i}': list(v) for (t, i), v in sorted(self.least.items())},
        })


def _ref(key):
    table, _, ident = key.partition(':')
    if not table or not ident.isdigit():
        return None
    return table, int(ident)


def source_rates(keys, record=None, shop=True, farm=True, gather=True):
    """
    Amount a day each raw material comes in: the pace seen on the board, else what its sources give; None for a
    material without a source here (the ranch goods) whose pace is not known yet.

    Args:
        keys (Iterable[tuple[str, int]]): Raw materials
        record (OrderRecord | None):
        shop (bool): If WorldShop runs: the daily limits of the world shops (a weekly one a seventh)
        farm (bool): If HomeFarm runs: the seed queue planted with its crop
        gather (bool): If Gather runs: one trip

    Returns:
        dict[tuple[str, int], float | None]:
    """
    out = {}
    shops = world_shop_rates() if shop else {}
    crops = farm_rates() if farm else {}
    gathered = gather_items() if gather else set()
    for key in keys:
        pace = record.pace(key) if record is not None else None
        if pace is not None and pace > 0:
            out[key] = pace
            continue
        rate = shops.get(key, 0) + crops.get(key, 0)
        if key[0] == 'common_item' and key[1] in gathered:
            rate += GATHER_DAY
        out[key] = None if rate <= 0 and pace is None else rate
    return out


def world_shop_rates():
    """
    Returns:
        dict[tuple[str, int], float]: Item -> amount the world shops sell a day for 尤尼
    """
    from tasks.shop.keywords import ShopGoods
    from tasks.shop.world import WORLD_NPCS
    shops = {shop.id for npc in WORLD_NPCS for shop in npc.shops}
    out = defaultdict(float)
    for goods in ShopGoods.instances.values():
        if goods.shop not in shops or goods.limit <= 0:
            continue
        period = goods.period
        days = {'daily': 1, 'weekly': 7}.get(period)
        if days is None:
            continue
        out[tuple(goods.item[:2])] += goods.item[2] * goods.limit / days
    return dict(out)


def farm_rates():
    """
    Returns:
        dict[tuple[str, int], float]: Crop -> amount the farm brings a day planted with it
    """
    from tasks.home.keywords import HomeSeed
    out = {}
    for seed in HomeSeed.instances.values():
        if len(seed.harvest) < 2 or seed.grow_seconds <= 0:
            continue
        harvests = min(86400 / seed.grow_seconds, FARM_HARVESTS)
        key = ('common_item', seed.harvest[0])
        out[key] = max(out.get(key, 0), FARM_SLOTS * seed.harvest[1] * harvests)
    return out


def gather_items():
    from tasks.gather.keywords import GatherItem
    return {item.item for item in GatherItem.instances.values()}


def raw_keys(demands):
    """
    Returns:
        set[tuple[str, int]]: Every raw material the chains of the orders may need
    """
    from tasks.home.produce import production_needs
    missing = defaultdict(int)
    for order, have, need in demands:
        for key, _, n in iter_order_needs(order, have, need):
            missing[key] += n
    make, raw = production_needs(missing)
    return set(raw) | {k for k in missing if item_recipe(k) is None}
