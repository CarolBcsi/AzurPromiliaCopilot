"""
Decisions of the codex track, from the game data and the account state (the codex record):
which egg the hatchery starts first, which 星结卡 a hatch takes, which eggs of 特殊兑换 to buy.

Why the card does not matter for a hatch: pet_catchitem holds catch parameters only (catchModulus, pity
counters), plus the 星彩 / 异色 roll of 幻彩的星结卡; the talents and factors of a hatched kibo come from its egg
(pet_egg.petBuilderRuleId -> pet_builder) and its labour scores from its species (pet_home_talent ranges, fixed
when the kibo is obtained). The card stays with the kibo as the frame of its card. So a hatch takes the weakest
card the account can spare, the strong ones stay for catching.
"""
from tasks.codex.keywords import CodexShopEgg, EggHatch
from tasks.kibo.card import CARDS
from tasks.kibo.keywords import KiboSpecies

# A species whose labour score can reach this is worth more rolls (the economy's wanted list: 50-75 ranges)
LABOUR_WANTED = 50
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


def egg_rank(egg, record):
    """
    Sort key of an egg in the hatchery, the smallest first:
    1. eggs that always hatch a species the codex lacks, the larger the share of such species the earlier;
    2. eggs that always hatch a species with a strong labour score (LABOUR_WANTED), the best score first;
    3. other named eggs, then eggs with a hint or a pity count of a species (闪耀的奇波蛋·火: 似乎含有青华幼狐);
    4. random eggs; a rarer egg first, it rolls better talents (pet_builder).

    Args:
        egg (KiboEgg):
        record (CodexRecord):

    Returns:
        tuple:
    """
    hatch = EggHatch.instances.get(egg.id)
    species = hatch.species if hatch is not None else ()
    sure = hatch is not None and hatch.sure
    missing = sum(1 for s in species if record.is_missing(s)) / len(species) if species else 0.
    labour = max((labour_best(s) for s in species), default=0)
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
    return tier, -missing, -labour, -egg.rarity, egg.id


def hatch_card(cards, reserve):
    """
    The card of a hatch: the weakest of HATCH_FAMILIES with more than `reserve` left, so catching keeps
    `reserve` of each kind.

    Args:
        cards (dict[StarlinkCard, int]): Cards the game offers and how many the account has
        reserve (int):

    Returns:
        StarlinkCard | None: None if no card can be spared
    """
    for card in CARDS:
        if card.family in HATCH_FAMILIES and cards.get(card, 0) > reserve:
            return card
    return None


def plan_egg_purchase(offers, record, shells, reserve, policy='labour'):
    """
    Eggs of 特殊兑换 to buy now: one egg of each species the codex lacks, then the second egg of those, then the
    eggs of species with a strong labour score (each egg rolls its own score). Never below the reserve, never
    more than the weekly limit left.

    Args:
        offers (list[tuple[CodexShopEgg, int]]): Eggs on sale and the purchases left this week
        record (CodexRecord):
        shells (int): 精致的贝壳 owned
        reserve (int): 精致的贝壳 never spent
        policy (str): 'missing' for eggs of species the codex lacks only,
            'labour' for those first, then eggs of species with a strong labour score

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
        if missing:
            # the first egg completes the codex, the next ones are labour rolls
            rounds.append(((0, -labour, goods.order), goods, 1))
            if left > 1:
                rounds.append(((1, -labour, goods.order), goods, left - 1))
        elif policy == 'labour' and labour >= LABOUR_WANTED:
            rounds.append(((2, -labour, goods.order), goods, left))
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
