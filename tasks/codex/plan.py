"""
Decisions of the codex track, from the game data and the account state (the codex record):
which egg the hatchery starts first, which 星结卡 a hatch takes, which eggs of 特殊兑换 to buy.

Why the card does not matter for a hatch: pet_catchitem holds catch parameters only (catchModulus, pity
counters), plus the 星彩 / 异色 roll of 幻彩的星结卡; the talents and factors of a hatched kibo come from its egg
(pet_egg.petBuilderRuleId -> pet_builder) and its labour scores from its species (pet_home_talent ranges, fixed
when the kibo is obtained). The card stays with the kibo as the frame of its card. So a hatch takes the weakest
card the account can spare, the strong ones stay for catching.
"""
import json
import os

from alasio.ext import env

from tasks.codex.keywords import CodexShopEgg, EggHatch
from tasks.kibo.card import CARDS
from tasks.kibo.keywords import KiboSpecies

# A species whose labour score can reach this is worth more rolls (the economy's wanted list: 50-75 ranges)
LABOUR_WANTED = 50
# Work types the homestead needs most, the first the most (status/economy.md "Labour wanted", 2026-12-03: 浇水 and
# 锻造 are thin, then 燃火 and 手工 for the order chains and the second buildings, then 照料 for the hatcheries);
# it orders eggs of equally strong species. KiboLabour ids
LABOUR_PRIORITY = (6, 11, 1, 2, 9, 5, 3, 4, 7)
# Card colours a hatch may take; purple and gold catch bosses and rare kibo
HATCH_FAMILIES = ('white', 'green', 'blue')


def labour_best(species):
    """
    Returns:
        int: The highest labour score the species can roll, 0 if it does not work at home
    """
    keyword = KiboSpecies.instances.get(int(species))
    if keyword is None:
        return 0
    return max((max(work.score) for work in keyword.labour if work.score), default=0)


def labour_order(config_name=None, file=None):
    """
    Work types by need: the short ones first, the most short first (more places at the buildings than kibo of
    that type in the labour pool, config/<name>.labour.json that HomeLabour writes), then LABOUR_PRIORITY.

    Args:
        config_name (str): Config whose labour file to read
        file (str): The file itself, for tests

    Returns:
        tuple[int, ...]: KiboLabour ids
    """
    if file is None and config_name is not None:
        file = os.path.join(str(env.PROJECT_ROOT), 'config', f'{config_name}.labour.json')
    short = {}
    if file is not None and os.path.exists(file):
        with open(file, encoding='utf-8') as f:
            types = json.load(f).get('types', {})
        for labour, row in types.items():
            gap = int(row.get('places', 0)) - int(row.get('pool', 0))
            if gap > 0:
                short[int(labour)] = gap
    rest = [t for t in LABOUR_PRIORITY if t not in short]
    ordered = sorted(short, key=lambda t: (-short[t], LABOUR_PRIORITY.index(t) if t in LABOUR_PRIORITY else 99))
    return tuple(ordered + rest)


def labour_need(species, order=LABOUR_PRIORITY):
    """
    Args:
        species (int):
        order (tuple[int, ...]): Work types by need, labour_order()

    Returns:
        int: Place in `order` of the most needed work type of the species, len(order) if none
    """
    keyword = KiboSpecies.instances.get(int(species))
    works = keyword.labour if keyword is not None else ()
    places = [order.index(w.labour) for w in works if w.labour in order]
    return min(places, default=len(order))


def egg_rank(egg, record, order=LABOUR_PRIORITY):
    """
    Sort key of an egg in the hatchery, the smallest first:
    1. eggs that always hatch a species the codex lacks, the larger the share of such species the earlier;
    2. eggs that always hatch a species with a strong labour score (LABOUR_WANTED), the best score first;
    3. other named eggs, then eggs with a hint or a pity count of a species (闪耀的奇波蛋·火: 似乎含有青华幼狐);
    4. random eggs; a rarer egg first, it rolls better talents (pet_builder).

    Args:
        egg (KiboEgg):
        record (CodexRecord):
        order (tuple[int, ...]): Work types by need, labour_order(), breaks ties of equal scores

    Returns:
        tuple:
    """
    hatch = EggHatch.instances.get(egg.id)
    species = hatch.species if hatch is not None else ()
    sure = hatch is not None and hatch.sure
    missing = sum(1 for s in species if record.is_missing(s)) / len(species) if species else 0.
    labour = max((labour_best(s) for s in species), default=0)
    need = min((labour_need(s, order) for s in species), default=len(order))
    if sure and missing > 0:
        tier = 0
    elif sure and labour >= LABOUR_WANTED:
        tier = 1
    elif sure:
        tier = 2
    elif species:
        tier = 3
    else:
        tier = 4
    return tier, -missing, -labour, need, -egg.rarity, egg.id


def hatch_card(cards, reserve):
    """
    The card of a hatch: the weakest of HATCH_FAMILIES with more than `reserve` left, so catching keeps
    `reserve` of each kind.

    Args:
        cards (dict[StarlinkCardKind, int]): Cards the game offers and how many the account has
        reserve (int):

    Returns:
        StarlinkCardKind | None: None if no card can be spared
    """
    for card in CARDS:
        if card.colour in HATCH_FAMILIES and cards.get(card, 0) > reserve:
            return card
    return None


def plan_egg_purchase(offers, record, shells, reserve, policy='labour', order=LABOUR_PRIORITY):
    """
    Eggs of 特殊兑换 to buy now: one egg of each species the codex lacks, then the second egg of those, then the
    eggs of species with a strong labour score (each egg rolls its own score). Never below the reserve, never
    more than the weekly limit left. A species of which an egg was bought this week (fewer left than the limit)
    waits for that egg to hatch, it counts as covered. Equal eggs go by the work type the homestead needs most.

    Args:
        offers (list[tuple[CodexShopEgg, int]]): Eggs on sale and the purchases left this week
        record (CodexRecord):
        shells (int): 精致的贝壳 owned
        reserve (int): 精致的贝壳 never spent
        policy (str): 'missing' for eggs of species the codex lacks only,
            'labour' for those first, then eggs of species with a strong labour score
        order (tuple[int, ...]): Work types by need, labour_order()

    Returns:
        list[tuple[CodexShopEgg, int]]: (egg, how many) in the order to buy, one entry per egg
    """
    rounds = []
    for goods, left in offers:
        if left <= 0:
            continue
        species = goods.hatch.species if goods.egg in EggHatch.instances else ()
        missing = any(record.is_missing(s) for s in species)
        labour = max((labour_best(s) for s in species), default=0)
        need = min((labour_need(s, order) for s in species), default=len(order))
        if missing and left >= goods.limit:
            # the first egg completes the codex, the next ones are labour rolls
            rounds.append(((0, -labour, need, goods.order), goods, 1))
            if left > 1:
                rounds.append(((1, -labour, need, goods.order), goods, left - 1))
        elif missing:
            rounds.append(((1, -labour, need, goods.order), goods, left))
        elif policy == 'labour' and labour >= LABOUR_WANTED:
            rounds.append(((2, -labour, need, goods.order), goods, left))
    if policy == 'missing':
        rounds = [r for r in rounds if r[0][0] == 0]
    rounds.sort(key=lambda r: r[0])
    budget = shells - reserve
    counts = {}
    for _, goods, left in rounds:
        price = goods.cost[2]
        count = min(left, budget // price) if price > 0 else left
        if count > 0:
            counts[goods] = counts.get(goods, 0) + count
            budget -= count * price
    return [(goods, count) for goods, count in counts.items()]


def shop_eggs():
    """
    Returns:
        list[CodexShopEgg]: The eggs of 特殊兑换, in the order of the shop
    """
    return sorted(CodexShopEgg.instances.values(), key=lambda g: g.order)
