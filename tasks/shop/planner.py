"""
What to buy in the shops that sell for a soft currency, the same rule for every shop (owner, 2026-12-03:
"特殊兑换之类的一般都是先换抽卡资源之类的，就是先换那些有次数限制的资源"; coordinator's tables, ref/shop-plan.md):

1. Gacha tickets first, everywhere (纯粹 / 璀璨 / 析光忆痕, the costItem of every banner).
2. The other limited goods by value class, in the order of the shop's filter (ALAS module/shop filters):
   runes (灵子, 灵子 material, 星赐 and its boxes) > gear (equipment, 织造图谱) > kibo (potential, 源脉, factors,
   回响, the egg select box) > materials (灵粹) > exp > cards. For a currency with a steady income every limit of the
   period (daily, weekly, monthly) goes before the permanent ones, a permanent one can wait for the next income; for
   a finite one (精致的贝壳) the value class alone decides.
3. Eggs: species the codex lacks, then species with a strong labour score, random eggs last (tasks/codex/plan.py).
Never: a price in 秘虹晶, stamina (原初水滴), goods without a limit (the currency waits for the next limited goods),
vehicles, 幻彩的星结卡 (APC never throws it), quest items (家园扩建许可: HomeBuild). Not in the default filter:
kibo evolution items, affection gifts, home buildings, lore books, 尤尼.
Within one item the cheapest tier first; a tier at twice the price of the item's cheapest tier or more is left
unless the shop allows expensive tiers, gacha tickets always bought.
"""
from dataclasses import dataclass

from tasks.codex.plan import LABOUR_PRIORITY, egg_rank
from tasks.item.keywords import Item
from tasks.kibo.keywords import KiboEgg

# Value classes of goods, the filter tokens of the config
GACHA = 'gacha'
FILTER_DEFAULT = 'gacha > runes > gear > kibo > materials > exp > cards > eggs'
FILTER_OPTIONS = ('gacha', 'runes', 'gear', 'kibo', 'materials', 'exp', 'cards', 'eggs', 'evolution', 'gifts',
                  'buildings', 'books', 'currency')
# common_item.type -> class
ITEM_TYPE_CLASS = {
    501: 'gacha',  # 抽卡券
    357: 'runes',  # 灵子素材 追忆的丝绪
    424: 'runes',  # 星赐 永耀之星辰
    605: 'gear',  # 装备材料 织造图谱
    411: 'kibo', 320: 'kibo', 321: 'kibo', 322: 'kibo', 330: 'kibo', 503: 'kibo',  # potential, 源脉, factor, 回响
    401: 'materials',  # 灵粹
    400: 'exp', 402: 'exp',  # 星脉结晶, 星语果
    410: 'cards',  # 星结卡
    499: 'evolution',  # 奇波成长道具 of one species
    110: 'gifts',  # 牵绊礼物
    100: 'never',  # 原初水滴, stamina
    300: 'never',  # 任务, 家园扩建许可
}
# Select boxes (common_item type 6), by what they hold (giftBagReward)
BOX_CLASS = {
    1520001: 'runes', 1520002: 'runes', 1520003: 'runes', 1520004: 'runes', 1520005: 'runes',  # 星赐启辉礼盒
    1520032: 'runes', 1520033: 'runes',  # 首领星赐秘礼
    1520900: 'runes',  # 特别记忆礼盒: 灵子
    1600040: 'gear', 1600041: 'gear',  # 自选箱 of equipment
    1520013: 'materials',  # 清光灵粹礼盒
    1600050: 'kibo',  # 恒光之蛋·自选: a guaranteed-species egg
    2300000: 'kibo',  # 曦光回响礼盒
}
# Goods of other tables
TABLE_CLASS = {'soulessence': 'runes', 'accessory_customed': 'gear', 'pet_customized': 'kibo', 'pet_egg': 'eggs',
               'library_readings': 'books', 'home_building': 'buildings', 'vehicle': 'never', 'currency': 'currency'}
# 幻彩的星结卡 is never thrown by APC
NEVER_ITEMS = {1000091}
PREMIUM = ('currency', 1)
PERIOD_ORDER = {'daily': 0, 'weekly': 1, 'monthly': 2, 'permanent': 3}
# A tier at this times the price of its item's cheapest tier or more is an expensive tier
EXPENSIVE_TIER = 2


def goods_class(goods):
    """
    Returns:
        str: One of FILTER_OPTIONS, or 'never'
    """
    table, ident, _ = goods.item
    if tuple(goods.cost[:2]) == PREMIUM or ident in NEVER_ITEMS:
        return 'never'
    if table == 'common_item':
        item = Item.instances.get(ident)
        if item is None:
            return 'never'
        if item.type == 6:
            return BOX_CLASS.get(ident, 'never')
        return ITEM_TYPE_CLASS.get(item.type, 'never')
    return TABLE_CLASS.get(table, 'never')


def parse_filter(value):
    """
    Args:
        value (str | tuple[str, ...]): The classes to buy in order, 'gacha > runes > ...' or the value of a
            filter-order arg, ('gacha', 'runes', ...)

    Returns:
        list[str]:
    """
    if isinstance(value, str):
        value = value.replace('\n', '>').split('>')
    return [token.strip() for token in value if token.strip() in FILTER_OPTIONS]


def cheapest_tiers(goods_list):
    """
    Returns:
        dict[tuple, int]: (table, id) of an item -> the lowest price of its tiers in the shop
    """
    out = {}
    for goods in goods_list:
        key = tuple(goods.item[:2])
        out[key] = min(out.get(key, goods.price), goods.price)
    return out


@dataclass
class Offer:
    """A good on screen and what is left to buy of it this period"""
    goods: object
    left: int


def plan_purchase(offers, balance, filter_text=FILTER_DEFAULT, steady=True, level=999, reserve=0, budget=None,
                  expensive=False, record=None, labour=LABOUR_PRIORITY):
    """
    Args:
        offers (list[Offer]): Goods in the shop and the purchases left
        balance (int): The currency owned
        filter_text (str): Classes to buy, in order
        steady (bool): The currency comes in every period: periodic limits before permanent ones
        level (int): 星识等级 of the account
        reserve (int): The currency never spent
        budget (int | None): The currency to spend at most on goods other than gacha tickets, None for no cap
        expensive (bool): Buy tiers at twice the cheapest price of their item too
        record (CodexRecord): The codex, for the order of eggs
        labour (tuple[int, ...]): Work types by need, for the order of eggs

    Returns:
        list[tuple[ShopGoods, int]]: (goods, how many) in the order to buy
    """
    order = parse_filter(filter_text)
    cheapest = cheapest_tiers([o.goods for o in offers])
    # (sort key, goods, purchases at most)
    candidates = []
    for offer in offers:
        goods = offer.goods
        cls = goods_class(goods)
        if offer.left <= 0 or goods.limit < 0 or goods.player_level > level:
            continue
        if cls == GACHA:
            # tickets first everywhere, whatever the filter
            candidates.append(((0, 0, 0, PERIOD_ORDER.get(goods.period, 3), -goods.rarity, goods.price, goods.order,
                                goods.id), goods, offer.left))
            continue
        if cls not in order:
            continue
        if not expensive and goods.price >= EXPENSIVE_TIER * cheapest[tuple(goods.item[:2])] > 0:
            continue
        periodic = goods.period in ('daily', 'weekly', 'monthly')
        group = 0 if (not steady or periodic) else 1
        key = (1, group, order.index(cls), PERIOD_ORDER.get(goods.period, 3))
        # the better good first, then within one item its cheapest tier
        tail = (-goods.rarity, goods.price, goods.order, goods.id)
        if cls == 'eggs':
            egg = KiboEgg.instances.get(goods.item[1])
            rank = egg_rank(egg, record, labour) if (egg is not None and record is not None) else (4,)
            if rank[0] == 0 and offer.left < goods.limit:
                # an egg of this species was bought this period: it covers the species until it hatches
                rank = (2,) + tuple(rank[1:])
            if rank[0] == 0:
                # the first egg completes the codex, the next ones are labour rolls
                candidates.append((key + (0,) + tuple(rank) + tail, goods, 1))
                if offer.left > 1:
                    candidates.append((key + (1,) + tuple(rank) + tail, goods, offer.left - 1))
                continue
            candidates.append((key + (1,) + tuple(rank) + tail, goods, offer.left))
            continue
        candidates.append((key + tail, goods, offer.left))
    candidates.sort(key=lambda c: c[0])
    money = balance - reserve
    spend = budget
    counts = {}
    for key, goods, cap in candidates:
        price = goods.price
        gacha = key[0] == 0
        afford = money // price if price > 0 else cap
        if not gacha and spend is not None:
            afford = min(afford, spend // price if price > 0 else cap)
        count = min(cap, afford)
        if count <= 0:
            continue
        counts[goods] = counts.get(goods, 0) + count
        money -= count * price
        if not gacha and spend is not None:
            spend -= count * price
    return list(counts.items())
