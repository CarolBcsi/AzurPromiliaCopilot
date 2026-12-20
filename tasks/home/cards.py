"""
Homestead Star-link card crafting planner (共鸣石台).

Maps the three user-facing card tiers (`basic`, `blue`, `boss`) to `HomeProduct` recipes
derived from game data, skips locked or level-gated recipes, protects higher-priority
reserves (orders, weekly forging, construction), expands upstream intermediates onto
their production buildings, and calculates remaining raw-material gather needs.
"""
from collections import defaultdict
from dataclasses import dataclass
from functools import cache

from tasks.gather.keywords import GatherItem
from tasks.home.base import home_coin_guide, known_player_level
from tasks.home.keywords import HomeProduct, HomeTechnology
from tasks.kibo.keywords import StarlinkCardKind
from tasks.kibo.stock import CardStockRecord

# 共鸣石台 building group id
CARD_BENCH_ID = 11001
# The three configurable card tiers in crafting priority order
CARD_TIERS = ('basic', 'blue', 'boss')
GUIDE_GOLD_CARD = 501009  # 无瑕的星结卡
_TIER_QUALITIES = {
    'basic': (0, 1),   # white + green: 普通 / 奇特 / 精美
    'blue': (2,),      # blue: 珍贵 / 出众
    'boss': (3, 4),    # purple + gold: 闪耀 / 卓然 / 鎏光 / 无瑕
}
# Preferred recipe ID order when `choice == 'auto'`:
# - basic: prefer ore-free 奇特 (501002) / 普通 (501001) over ore-consuming 精美 (501003)
# - blue: prefer material-efficient 珍贵 (501004) over 出众 (501005)
_AUTO_TIER_ORDER = {
    'basic': (501002, 501001, 501003),
    'blue': (501004, 501005),
}


@cache
def gatherable_item_ids():
    """Item ids of raw/ore/spark materials that `Gather` can collect in the open world."""
    return frozenset(g.item for g in GatherItem.instances.values())


@cache
def _card_recipe_entries():
    """
    Pair every starlink card `HomeProduct` with its `StarlinkCardKind`, sorted weakest-first.

    Returns:
        tuple[tuple[HomeProduct, StarlinkCardKind], ...]:
    """
    by_item = {c.item: c for c in StarlinkCardKind.instances.values() if c.item}
    entries = []
    for recipe in HomeProduct.all():
        if recipe.output and recipe.output[0] == 'common_item':
            card = by_item.get(recipe.output[1])
            if card is not None:
                entries.append((recipe, card))
    entries.sort(key=lambda pair: pair[1].rarity_order)
    return tuple(entries)


@cache
def tier_recipes(tier):
    """
    Return the craftable card `HomeProduct` list for `tier` (`basic`, `blue`, `boss`), weakest first.
    """
    qualities = _TIER_QUALITIES[tier]
    return tuple(recipe for recipe, card in _card_recipe_entries() if card.quality in qualities)


def recipe_required_player_level(recipe):
    """
    Minimum player level (星识等级) required by `recipe` from data, 0 if story/quest-gated or Lv.1.
    """
    if recipe.player_level:
        return recipe.player_level
    if recipe.technology:
        tech = HomeTechnology.instances.get(recipe.technology)
        if tech is not None:
            return tech.player_level
    return 0


def tier_candidates(tier, choice='auto', locked=(), player_level=0):
    """
    Eligible `HomeProduct` choices for `tier` in descending preference order.

    Args:
        tier (str): 'basic', 'blue', or 'boss'
        choice (str): 'auto', 'none', or a `HomeProduct` name/id
        locked (set[int] | tuple[int, ...]): Recipe ids known locked on this account
        player_level (int): Known 星识等级, 0 if unknown

    Returns:
        list[HomeProduct]: Highest unlocked candidate first; [] if disabled or all locked
    """
    if not choice or choice == 'none':
        return []
    recipes = tier_recipes(tier)
    if choice == 'auto':
        preferred = _AUTO_TIER_ORDER.get(tier)
        if preferred is not None:
            by_id = {r.id: r for r in recipes}
            ordered = [by_id[rid] for rid in preferred if rid in by_id] + [
                r for r in reversed(recipes) if r.id not in preferred
            ]
        else:
            ordered = list(reversed(recipes))
    else:
        ordered = [r for r in recipes if r.name == choice or str(r.id) == str(choice)]
    out = []
    for recipe in ordered:
        if recipe.id in locked:
            continue
        req = recipe_required_player_level(recipe)
        if player_level > 0 and req > player_level:
            continue
        out.append(recipe)
    return out


def pick_tier_recipe(tier, choice='auto', locked=(), player_level=0):
    """Pick the single preferred `HomeProduct` for `tier`, or None if disabled/locked."""
    candidates = tier_candidates(tier, choice=choice, locked=locked, player_level=player_level)
    return candidates[0] if candidates else None


def _planner_card_floors(config) -> dict:
    from tasks.kibo_planner.model import kibo_plan_hints

    floors = kibo_plan_hints(config).get('card_floors') or {}
    return {str(k): max(0, int(v)) for k, v in floors.items()} if isinstance(floors, dict) else {}


def card_tier_specs(config):
    """
    Read card crafting tier configuration from `config.HomeProduce`.
    Honors KiboPlanner `card_floors` as `max(user_target, planner_floor)` for enabled tiers
    while preserving HomeOrder P1 reserves and never crafting `幻彩的星结卡`.

    Returns:
        list[tuple[str, str, int]]: [(tier, choice, target), ...] in tier priority order;
            empty list if CraftCards is disabled.
    """
    if not config.cross_get('HomeProduce', 'HomeProduce', 'CraftCards', default=True):
        return []
    floors = _planner_card_floors(config)
    specs = [
        (
            'basic',
            config.cross_get('HomeProduce', 'HomeProduce', 'BasicCard', default='auto'),
            int(config.cross_get('HomeProduce', 'HomeProduce', 'BasicCardTarget', default=30)),
        ),
        (
            'blue',
            config.cross_get('HomeProduce', 'HomeProduce', 'BlueCard', default='auto'),
            int(config.cross_get('HomeProduce', 'HomeProduce', 'BlueCardTarget', default=20)),
        ),
        (
            'boss',
            config.cross_get('HomeProduce', 'HomeProduce', 'BossCard', default='auto'),
            int(config.cross_get('HomeProduce', 'HomeProduce', 'BossCardTarget', default=10)),
        ),
    ]
    if home_coin_guide(config):
        gold = HomeProduct.find(GUIDE_GOLD_CARD)
        if known_player_level(config, default=0) >= recipe_required_player_level(gold):
            specs = [(tier, gold.name if tier == 'boss' and choice == 'auto' else choice, target)
                     for tier, choice, target in specs]
    return [
        (tier, choice, max(target, floors.get(tier, 0)) if choice != 'none' else target)
        for tier, choice, target in specs
    ]


def tier_stock_count(tier, recipe, choice, stock, queued=None):
    """
    Count currently available cards relevant to a tier target.

    In 'auto' mode any card in the tier satisfies the tier pool (so having 73 奇特 does
    not force crafting more 精美); when a specific recipe is chosen, count only that recipe.
    """
    queued = queued or {}
    if choice == 'auto':
        return sum(stock.get(r.output[:2], 0) + queued.get(r.output[:2], 0) for r in tier_recipes(tier))
    key = recipe.output[:2]
    return stock.get(key, 0) + queued.get(key, 0)


def needs_card_crafting(config, stock_record=None, force_if_unknown=False):
    """
    Check if any configured card tier currently has fewer cards than its target.

    Used by KiboCatch / HomeHatch to decide whether to queue `HomeProduce` after catching/hatching.
    """
    specs = card_tier_specs(config)
    if not specs:
        return False
    if stock_record is None:
        stock_record = CardStockRecord.for_config(config)
    if not stock_record.known:
        return force_if_unknown
    home_level = int(config.cross_get('Dashboard', 'HomeLevel', 'Value', default=0) or 0)
    locked = stock_record.locked_recipes(home_level=home_level)
    stock = stock_record.stock_dict()
    for tier, choice, target in specs:
        if target <= 0:
            continue
        recipe = pick_tier_recipe(tier, choice=choice, locked=locked)
        if recipe is None:
            continue
        if tier_stock_count(tier, recipe, choice, stock) < target:
            return True
    return False


@dataclass
class CardPlan:
    """Computed crafting plan for starlink cards and their upstream intermediate materials."""
    # {HomeProduct: still_missing_count} on 共鸣石台
    targets: dict
    # {HomeProduct: want_total_on_panel} for 共鸣石台 (accounts for tier pool when choice == 'auto')
    bench_wants: dict
    # {(table, id): total_needed_for_missing_cards} added onto building `want` targets (intermediates only)
    make_wants: dict
    # {(table, id): net_missing_after_free_stock} in deepest-first order (intermediates only)
    make: dict
    # {(table, id): amount} raw leaf requirements for remaining cards
    raw: dict
    # {item_key: unstarted_deficit} for gatherable intermediates (312001/303001/303004) when raw/currency-blocked
    gatherable_intermediates: dict


def card_production_plan(specs, stock=None, queued=None, reserved=None, locked=(), player_level=0, depth=4):
    """
    Build the pure starlink card & intermediate crafting plan without touching Priority 1 reserves.

    Args:
        specs (list[tuple[str, str, int]]): [(tier, choice, target), ...]
        stock (dict[tuple[str, int], int] | None): Known item counts in bag/panels
        queued (dict[tuple[str, int], int] | None): Items already started on panels in this run
        reserved (dict[tuple[str, int], int] | None): Higher-priority reservations (orders/forge/construct)
        locked (set[int] | tuple[int, ...]): Known locked recipe ids
        player_level (int): Known player level (0 if unknown)
        depth (int): Max expansion depth for upstream craftables

    Returns:
        CardPlan:
    """
    from tasks.home.produce import item_recipe

    stock = dict(stock or {})
    queued = dict(queued or {})
    reserved = dict(reserved or {})

    targets = {}
    bench_wants = {}
    card_keys = set()

    for tier, choice, target in specs:
        if target <= 0:
            continue
        recipe = pick_tier_recipe(tier, choice=choice, locked=locked, player_level=player_level)
        if recipe is None:
            continue
        key = recipe.output[:2]
        card_keys.add(key)
        owned_total = tier_stock_count(tier, recipe, choice, stock, queued=queued)
        missing = max(target - owned_total, 0)
        want_panel = stock.get(key, 0) + queued.get(key, 0) + missing if choice == 'auto' else target
        if missing > 0:
            targets[recipe] = targets.get(recipe, 0) + missing
        bench_wants[recipe] = max(bench_wants.get(recipe, 0), want_panel)

    # Free intermediate stock already on hand beyond Priority 1 reservations & already-queued batches
    free_pool = {
        k: max(stock.get(k, 0) - reserved.get(k, 0), 0)
        for k in set(stock)
    }

    make_wants = defaultdict(int)
    make_net = defaultdict(int)
    raw = defaultdict(int)
    gatherable = defaultdict(int)
    level = {}
    g_ids = gatherable_item_ids()

    def expand_material(key, gross_amount, net_parent_missing, d):
        """
        Walk an upstream ingredient of remaining cards.

        `gross_amount` accumulates onto `make_wants` (the building `want` increment above Priority 1),
        while `net_amount` subtracts available free stock before recursing further down the chain.
        """
        recipe = item_recipe(key) if key[0] == 'common_item' else None
        if recipe is None or d > depth or key in card_keys:
            raw[key] += net_parent_missing
            return
        make_wants[key] += gross_amount
        used_free = min(net_parent_missing, free_pool.get(key, 0))
        if used_free:
            free_pool[key] = free_pool.get(key, 0) - used_free
        net_need = net_parent_missing - used_free
        if net_need <= 0:
            return
        make_net[key] += net_need
        level[key] = max(level.get(key, 0), d)
        if key[0] == 'common_item' and key[1] in g_ids:
            gatherable[key] += net_need
        for table, ident, per in recipe.materials:
            expand_material((table, ident), per * gross_amount, per * net_need, d + 1)
        for options in recipe.choices:
            table, ident, per = options[0]
            raw[(table, ident)] += per * net_need

    for card_recipe, missing_cards in targets.items():
        if missing_cards <= 0:
            continue
        for table, ident, per in card_recipe.materials:
            expand_material((table, ident), per * missing_cards, per * missing_cards, 1)
        for options in card_recipe.choices:
            table, ident, per = options[0]
            raw[(table, ident)] += per * missing_cards

    order = sorted(make_net, key=lambda k: -level[k])
    return CardPlan(
        targets=targets,
        bench_wants=bench_wants,
        make_wants=dict(make_wants),
        make={k: make_net[k] for k in order},
        raw=dict(raw),
        gatherable_intermediates=dict(gatherable),
    )


def compute_gather_short(
    p1_order_need,
    p1_order_have,
    p1_extra_make,
    p2_cards_missing,
    stock,
    queued,
    reserve,
    unavailable_buildings=(),
    busy_buildings=(),
    depth=4,
):
    """
    Compute remaining raw materials (and blocked gatherable intermediates) to write into `needs.json`.

    Avoids asking `Gather` for raw materials whose craftable intermediate is already in stock or
    already queued in the current run, and emits gatherable intermediates (`细碎的星结之辉`,
    `闪锡矿`, `镜铁矿`) directly if `元素石炉` is absent/busy or currency (`地元素微粒`) is short.

    Returns:
        dict[tuple[str, int], int]: Shortfall >= 1 per `(table, id)` key.
    """
    from tasks.home.produce import item_recipe, recipe_buildings

    g_ids = gatherable_item_ids()
    # Remaining stock/queued pool for craftable goods; raw order items without panel read keep `have`
    pool = {}
    for k in set(stock) | set(queued):
        recipe = item_recipe(k) if k[0] == 'common_item' else None
        if recipe is not None:
            pool[k] = max(stock.get(k, 0), 0) + max(queued.get(k, 0), 0)

    order_raw_need = defaultdict(int)
    craft_raw_need = defaultdict(int)
    blocked_gatherable = defaultdict(int)

    def walk(key, amount, d, is_craft_child):
        if amount <= 0:
            return
        recipe = item_recipe(key) if key[0] == 'common_item' else None
        if recipe is None or d > depth:
            if is_craft_child:
                craft_raw_need[key] += amount
            else:
                order_raw_need[key] += amount
            return
        # Subtract remaining bag stock + in-flight queued items for this craftable
        avail = pool.get(key, p1_order_have.get(key, 0) if d == 0 else 0)
        taken = min(amount, max(avail, 0))
        if taken:
            pool[key] = max(avail - taken, 0)
        deficit = amount - taken
        if deficit <= 0:
            return
        # Check whether crafting `key` was blocked by missing/busy building or short currency (微粒)
        blds = recipe_buildings(recipe)
        bld = blds[0] if blds else None
        building_blocked = bld is None or bld.id in unavailable_buildings or bld.id in busy_buildings
        currency_blocked = any(
            opt[0][0] == 'currency' and opt[0][:2] in stock and stock[opt[0][:2]] < opt[0][2]
            for opt in recipe.choices
        )
        if key[0] == 'common_item' and key[1] in g_ids and (building_blocked or currency_blocked):
            blocked_gatherable[key] += deficit
            return
        for table, ident, per in recipe.materials:
            walk((table, ident), per * deficit, d + 1, is_craft_child=True)
        for options in recipe.choices:
            table, ident, per = options[0]
            craft_raw_need[(table, ident)] += per * deficit

    for key, amount in p1_order_need.items():
        walk(key, amount, 0, is_craft_child=False)
    for key, amount in p1_extra_make.items():
        walk(key, amount, 0, is_craft_child=True)
    for card_recipe, amount in p2_cards_missing.items():
        if amount <= 0:
            continue
        for table, ident, per in card_recipe.materials:
            walk((table, ident), per * amount, 1, is_craft_child=True)
        for options in card_recipe.choices:
            table, ident, per = options[0]
            craft_raw_need[(table, ident)] += per * amount

    short = {}
    for key in set(order_raw_need) | set(craft_raw_need):
        ord_amt = order_raw_need.get(key, 0)
        craft_amt = craft_raw_need.get(key, 0)
        total = ord_amt + craft_amt
        if key in stock:
            need_total = total + (reserve if craft_amt > 0 else 0)
            s = need_total - max(stock[key], 0)
        else:
            s = max(ord_amt - p1_order_have.get(key, 0), 0) + craft_amt
        if s > 0:
            short[key] = s
    for key, amt in blocked_gatherable.items():
        if amt > 0:
            short[key] = short.get(key, 0) + amt
    return short
