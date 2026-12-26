"""
Read-only game-data catalog for KiboPlanner (`奇波捕捉养成规划`).

All costs, evolution trees, StarSoul tracks, DNA factors, training supply tiers,
potential fruits, egg hatch routes, boss spawns, shop offers and card tier maths
are derived strictly from extracted keywords (`tasks.kibo.keywords`,
`tasks.grow.keywords`, `tasks.codex.keywords`, `tasks.shop.keywords`,
`tasks.world.keywords`). Zero hardcoded gameplay estimates where game tables exist.
"""
import math
import re
from functools import lru_cache
from typing import Dict, Iterable, List, Optional, Tuple

from tasks.codex.keywords import EggHatch
from tasks.grow.keywords import ExpItem, GrowConstant, GrowLine
from tasks.item.keywords import Currency, Item
from tasks.kibo.card import CARDS
from tasks.kibo.keywords import (
    KiboDna,
    KiboEgg,
    KiboLabour,
    KiboPotential,
    KiboSource,
    KiboSpecies,
    KiboStarSoul,
    KiboTrainCost,
    StarlinkCardKind,
)
from tasks.kibo.target import camp_fights
from tasks.planner.model import FRUIT, UNI, item_amount, item_key
from tasks.shop.keywords import ShopGoods
from tasks.world.keywords import WorldBoss

# 潜能训练补给 (`pet_train_cost`)
SUPPLY_ITEM_ID = 1760000
SUPPLY_ITEM = ('common_item', SUPPLY_ITEM_ID)

# 恒光之蛋·自选 in 晶尘商店 (shop 504 -> 50001001..50001011 恒光的*蛋)
SELECT_EGG_ITEM_ID = 1600050
SELECT_EGG_ITEM = ('common_item', SELECT_EGG_ITEM_ID)

# 幻彩的星结卡 must NEVER be queued for crafting or purchase
FIXED_RAINBOW_CARD_ID = 1000091

# Maps StarlinkCardKind.colour -> HomeProduce card tier
COLOUR_TO_TIER = {
    'white': 'basic',
    'green': 'basic',
    'blue': 'blue',
    'purple': 'boss',
    'gold': 'boss',
}

TIER_TO_COLOURS = {
    'basic': ('white', 'green'),
    'blue': ('blue',),
    'boss': ('purple', 'gold'),
}


def resolve_species(value) -> Optional[KiboSpecies]:
    """Resolve species id, Keyword, variable name, or cn text -> KiboSpecies | None."""
    if isinstance(value, KiboSpecies):
        return value
    if isinstance(value, int):
        return KiboSpecies.instances.get(value)
    if not value or value == '_none':
        return None
    if isinstance(value, str):
        if value.isdigit():
            return KiboSpecies.instances.get(int(value))
        return KiboSpecies.find_or_none(value)
    return None


def kibo_level_cap(player_level: int = 0) -> int:
    """
    Highest Kibo level reachable at `player_level`.
    When `player_level <= 0` (account not yet scanned), returns GrowLine max level.
    """
    line = GrowLine.kibo()
    if player_level <= 0:
        return line.max_level
    return line.level_limit(player_level)


def dna_mutation_limit() -> int:
    return GrowConstant.get('KIBO_DNA_MUTATION_TIMES_LIMIT', 100)


def family_chain(species_id: int) -> Tuple[KiboSpecies, ...]:
    """
    Walk `evo_from` / `evo_next` into the ordered linear evolution family root -> final.
    Returns empty tuple if `species_id` is unknown.
    """
    species = KiboSpecies.instances.get(species_id)
    if species is None:
        return ()

    root = species
    seen = {root.id}
    while root.evo_from and root.evo_from in KiboSpecies.instances and root.evo_from not in seen:
        root = KiboSpecies.instances[root.evo_from]
        seen.add(root.id)

    chain = [root]
    visited = {root.id}
    cur = root
    while cur.evo_next and cur.evo_next in KiboSpecies.instances and cur.evo_next not in visited:
        cur = KiboSpecies.instances[cur.evo_next]
        chain.append(cur)
        visited.add(cur.id)
    return tuple(chain)


def final_species(species_id: int) -> Optional[KiboSpecies]:
    chain = family_chain(species_id)
    return chain[-1] if chain else KiboSpecies.instances.get(species_id)


def root_species(species_id: int) -> Optional[KiboSpecies]:
    chain = family_chain(species_id)
    return chain[0] if chain else KiboSpecies.instances.get(species_id)


def evolution_cost(target_species_id: int, from_species_id: int = 0) -> Dict[tuple, int]:
    """
    Accumulate `evo_items` needed to evolve from `from_species_id` (or family root if 0)
    up to `target_species_id`. When `from_species_id == target_species_id`, cost is empty.
    """
    chain = family_chain(target_species_id)
    if not chain:
        return {}
    ids = [s.id for s in chain]
    try:
        end_idx = ids.index(target_species_id)
    except ValueError:
        return {}
    start_idx = 0
    if from_species_id and from_species_id in ids:
        start_idx = ids.index(from_species_id)
    if start_idx >= end_idx:
        return {}

    totals: Dict[tuple, int] = {}
    for stage in chain[start_idx:end_idx]:
        for ref in stage.evo_items:
            key = item_key(ref)
            amt = item_amount(ref)
            if amt > 0:
                totals[key] = totals.get(key, 0) + amt
    return totals


def starsoul_nodes(species: Optional[KiboSpecies]) -> list:
    """The presses of the 源脉 of a kibo in their order, 注能 and 源脉蜕变 (StarSoulNode)."""
    track = KiboStarSoul.instances.get(species.starsoul_id) if species is not None and species.starsoul_id else None
    return [node for node in track.nodes if node.type in (1, 2)] if track is not None else []


def starsoul_node_cost(species: KiboSpecies, node) -> Dict[tuple, int]:
    """What one press takes: 尤尼, 源脉果 and, in a column of its own of the table, 回响 of the species."""
    out: Dict[tuple, int] = {}
    for ref in node.cost:
        if item_amount(ref) > 0:
            out[item_key(ref)] = out.get(item_key(ref), 0) + item_amount(ref)
    if node.echo_count > 0 and species.starsoul_item:
        echo = ('common_item', species.starsoul_item)
        out[echo] = out.get(echo, 0) + node.echo_count
    return out


def starsoul_done(species: Optional[KiboSpecies], stage: int, node: int) -> int:
    """Presses done when `node` of `stage` is the next one, from 1; 0 for a node that is not known, those of the stages
    before it count then."""
    return sum(1 for n in starsoul_nodes(species) if n.group < stage or (n.group == stage and n.node < node))


def starsoul_place(species: KiboSpecies, stage: int, node: int) -> str:
    """Where a 源脉 stands before `node` of `stage`: 4 阶 3/4 with three of its four 注能 done"""
    infuse = sum(1 for n in starsoul_nodes(species) if n.group == stage and n.type == 1)
    return f'{stage} 阶 {min(node - 1, infuse)}/{infuse}'


def starsoul_cost(
    species_id: int,
    level_cap: Optional[int] = None,
    max_nodes: Optional[int] = None,
    done: int = 0,
) -> Dict[tuple, int]:
    """
    Exact StarSoul upgrade bill (`尤尼`, Echo item `220xxxx`, `源脉果 1720001..1720004`)
    for `species_id`. Respects `node.unlock_level <= level_cap` when given. `done`: presses made already.
    """
    species = KiboSpecies.instances.get(species_id)
    totals: Dict[tuple, int] = {}
    for node in starsoul_nodes(species)[done:max_nodes]:
        if level_cap is not None and node.unlock_level > level_cap:
            continue
        for key, amount in starsoul_node_cost(species, node).items():
            totals[key] = totals.get(key, 0) + amount
    return totals


def exp_cost(from_level: int, from_exp: int, to_level: int) -> Dict[tuple, int]:
    """Kibo EXP and `gold_per_exp` UNI needed to reach `to_level`."""
    if to_level <= from_level:
        return {}
    line = GrowLine.kibo()
    needed = line.exp_to(max(1, from_level), max(0, from_exp), min(to_level, line.max_level))
    if needed <= 0:
        return {}
    out: Dict[tuple, int] = {FRUIT: needed}
    if line.gold_per_exp > 0:
        gold = int(math.ceil(needed * line.gold_per_exp))
        if gold > 0:
            out[UNI] = gold
    return out


def fruit_equivalents(exp_needed: int) -> List[Tuple[ExpItem, int]]:
    """Express `exp_needed` in descending Kibo `ExpItem` (`星语果`) tiers."""
    if exp_needed <= 0:
        return []
    fruits = sorted(
        (e for e in ExpItem.instances.values() if e.target == 'kibo' and e.exp > 0),
        key=lambda e: -e.exp,
    )
    if not fruits:
        return []
    smallest = fruits[-1]
    remaining = exp_needed
    out = []
    for item in fruits[:-1]:
        count = remaining // item.exp
        if count:
            out.append((item, count))
            remaining -= count * item.exp
    if remaining > 0:
        out.append((smallest, math.ceil(remaining / smallest.exp)))
    return out


def train_supply_cost(species_id: int, attempts: int = 0, recommend: bool = True) -> Dict[tuple, int]:
    """
    Sparring (`特训` / `CSProtoKiboTrain`) supply item budget ONLY (`1760000 潜能训练补给`).
    NEVER emits any release or sparring-fodder execution instructions.
    """
    if attempts <= 0:
        return {}
    species = KiboSpecies.instances.get(species_id)
    if species is None or species.rarity <= 0:
        return {}
    cost_row = KiboTrainCost.instances.get(species.rarity)
    if cost_row is None:
        return {}
    refs = cost_row.recommend_cost if recommend else cost_row.not_recommend_cost
    totals: Dict[tuple, int] = {}
    for ref in refs:
        key = item_key(ref)
        amt = item_amount(ref) * attempts
        if amt > 0:
            totals[key] = totals.get(key, 0) + amt
    return totals


def potential_fruit_cost(
    species_id: int,
    target_level: int = 0,
    current_level: int = 1,
) -> Dict[tuple, int]:
    """
    `潜能果实` (`1700001..1700006`) cost to raise recommended potential dims
    from `current_level` to `target_level`.
    """
    if target_level <= current_level:
        return {}
    species = KiboSpecies.instances.get(species_id)
    if species is None:
        return {}
    pots = sorted(KiboPotential.instances.values(), key=lambda p: (p.order, p.id))
    if species.attr_recommend:
        chosen = [p for p in pots if p.attribute in species.attr_recommend]
        if not chosen:
            chosen = pots[:2]
    else:
        chosen = pots[:2]

    totals: Dict[tuple, int] = {}
    for pot in chosen:
        if not pot.fruit_item or pot.fruit_exp <= 0:
            continue
        exp_need = sum(
            lv.next_exp
            for lv in pot.levels
            if current_level <= lv.level < target_level and lv.next_exp > 0
        )
        if exp_need > 0:
            count = math.ceil(exp_need / pot.fruit_exp)
            key = ('common_item', pot.fruit_item)
            totals[key] = totals.get(key, 0) + count
    return totals


def card_tier_for(species_id: int, route_kind: str = 'fight') -> str:
    """
    Pick HomeProduce card tier (`'basic'`, `'blue'`, `'boss'`) for catching `species_id`.
    """
    species = KiboSpecies.instances.get(species_id)
    if route_kind == 'boss':
        return 'boss'
    if species is None:
        return 'basic'
    if species.rarity >= 6 or (species.catch_modulus > 0 and species.catch_modulus <= 8000):
        return 'boss'
    if species.rarity >= 3 or (species.catch_modulus > 0 and species.catch_modulus <= 15000):
        return 'blue'
    return 'basic'


def _representative_card(tier: str) -> Optional[StarlinkCardKind]:
    colours = TIER_TO_COLOURS.get(tier, ('white',))
    for card in CARDS:
        if card.colour in colours and not card.fixed and card.item != FIXED_RAINBOW_CARD_ID:
            return card
    return CARDS[0] if CARDS else None


def expected_cards_per_catch(species_id: int, route_kind: str = 'fight', tier: Optional[str] = None) -> int:
    """
    Conservative expected throws per catch from `StarlinkCardKind.power`,
    `KiboSpecies.catch_hp`, `catch_modulus`, and `boss_up_rate`.
    Returns integer throw count >= 1 (0 for pure non-card routes such as eggs).
    """
    if route_kind in ('egg', 'egg_shop', 'egg_wild', 'select_egg'):
        return 0
    species = KiboSpecies.instances.get(species_id)
    if species is None:
        return 2
    tier = tier or card_tier_for(species_id, route_kind)
    card = _representative_card(tier)
    if card is None:
        return 2

    hp_scale = max(species.catch_hp / 100.0, 1.0)
    mod_scale = (species.catch_modulus or 10000) / 10000.0
    weaken_bonus = 1.25 if route_kind == 'boss' else 1.5
    base_p = min(0.95, max(0.12, (card.power / hp_scale) * mod_scale * weaken_bonus))

    up = 1.0
    if route_kind == 'boss' and card.boss_up_rate:
        idx = min(2, len(card.boss_up_rate) - 1)
        up = max(1.0, card.boss_up_rate[idx] / 10000.0)

    # Expected throws E[T] = sum_{t>=0} P(T > t), truncated safely at 12
    survive = 1.0
    expected = 0.0
    for throw_idx in range(12):
        expected += survive
        p_t = min(0.98, base_p * (up ** throw_idx))
        survive *= (1.0 - p_t)
        if survive < 1e-4:
            break
    return max(1, min(10, int(math.ceil(expected))))


def parse_boss_reborn_seconds(reborn: str) -> int:
    """`'6|60'` -> 60s; `'1|300'` -> 300s; otherwise 0."""
    if not reborn:
        return 0
    parts = str(reborn).split('|')
    if len(parts) >= 2 and parts[1].isdigit():
        return int(parts[1])
    return 0


@lru_cache(maxsize=1)
def _egg_hatch_index() -> Dict[int, Tuple[EggHatch, ...]]:
    """Map species_id -> tuple[EggHatch] using both `EggHatch` and `KiboEgg.pet`."""
    by_species: Dict[int, List[EggHatch]] = {}
    for hatch in sorted(EggHatch.instances.values(), key=lambda h: h.egg):
        for sid in hatch.species:
            by_species.setdefault(sid, []).append(hatch)
    return {sid: tuple(rows) for sid, rows in by_species.items()}


@lru_cache(maxsize=1)
def _shop_goods_by_item() -> Dict[int, Tuple[ShopGoods, ...]]:
    """Map item_id -> limited refreshable ShopGoods (`limit > 0`)."""
    out: Dict[int, List[ShopGoods]] = {}
    for goods in sorted(ShopGoods.instances.values(), key=lambda g: (g.shop, g.order, g.id)):
        if goods.limit <= 0 or not goods.item:
            continue
        item_id = goods.item[1]
        out.setdefault(item_id, []).append(goods)
    return {iid: tuple(rows) for iid, rows in out.items()}


@lru_cache(maxsize=1)
def selectable_egg_ids() -> Tuple[int, ...]:
    """Egg IDs selectable from `恒光之蛋·自选` (shop 504 -> 50001001..50001011)."""
    return tuple(
        sorted(
            e.egg
            for e in EggHatch.instances.values()
            if e.sure and len(e.species) == 1 and 50001000 <= e.egg < 50001200
        )
    )


def egg_species_set(egg_id: int) -> Tuple[int, ...]:
    hatch = EggHatch.instances.get(egg_id)
    if hatch and hatch.species:
        return hatch.species
    egg = KiboEgg.instances.get(egg_id)
    if egg and egg.pet:
        return (egg.pet,)
    return ()


def species_routes(
    species_id: int,
    include_family: bool = True,
    route_source: str = 'auto',
    unlocked_planes: Optional[Iterable[int]] = None,
) -> List[dict]:
    """
    Enumerate structured obtain routes for `species_id` (and optionally its pre-evolutions).

    Route dict fields:
        kind: 'boss' | 'fight' (a camp) | 'egg_wild' | 'egg_shop' | 'select_egg'
        species_id: species obtained directly by that route
        plane_id: map plane id (0 for shop)
        position: (x, z) if spatial
        boss_id: WorldBoss id if kind == 'boss'
        reborn_seconds: boss respawn cooldown
        egg_id: KiboEgg id if egg route
        shop_id, good_id: Shop / ShopGoods ids if shop route
        sure: bool (for egg routes)
        unlocked: bool (True if plane_id == 0 or unlocked_planes is None or plane_id in unlocked_planes)
    """
    plane_set = set(unlocked_planes) if unlocked_planes is not None else None
    chain = family_chain(species_id) if include_family else (resolve_species(species_id),)
    target_ids = [s.id for s in chain if s is not None]
    if species_id not in target_ids and resolve_species(species_id) is not None:
        target_ids.append(species_id)

    hatch_idx = _egg_hatch_index()
    goods_idx = _shop_goods_by_item()
    routes: List[dict] = []
    seen_keys = set()

    def add_route(entry: dict):
        key = (
            entry['kind'],
            entry['species_id'],
            entry.get('plane_id', 0),
            entry.get('boss_id', 0),
            entry.get('egg_id', 0),
            entry.get('good_id', 0),
        )
        if key in seen_keys:
            return
        seen_keys.add(key)
        plane = entry.get('plane_id', 0)
        entry['unlocked'] = True if (plane == 0 or plane_set is None or plane in plane_set) else False
        routes.append(entry)

    # Order target species directly requested first, then family members
    ordered_ids = [species_id] + [sid for sid in target_ids if sid != species_id]
    for sid in ordered_ids:
        src = KiboSource.instances.get(sid)
        if src is not None:
            for bid in src.bosses:
                boss = WorldBoss.instances.get(bid)
                if boss is None:
                    continue
                add_route(
                    {
                        'kind': 'boss',
                        'species_id': sid,
                        'plane_id': boss.plane_id,
                        'position': tuple(boss.position),
                        'boss_id': boss.id,
                        'boss_name': boss.cn,
                        'reborn_seconds': parse_boss_reborn_seconds(boss.reborn),
                    }
                )
            for plane, x, z, fight_kind, *_ in camp_fights(src):
                add_route(
                    {
                        'kind': 'fight',
                        'fight_kind': fight_kind,
                        'species_id': sid,
                        'plane_id': plane,
                        'position': (x, z),
                    }
                )
            for egg_id, plane, x, z in src.egg_wild:
                add_route(
                    {
                        'kind': 'egg_wild',
                        'species_id': sid,
                        'egg_id': egg_id,
                        'plane_id': plane,
                        'position': (x, z),
                    }
                )
        for hatch in hatch_idx.get(sid, ()):
            for good in goods_idx.get(hatch.egg, ()):
                add_route(
                    {
                        'kind': 'egg_shop',
                        'species_id': sid,
                        'egg_id': hatch.egg,
                        'shop_id': good.shop,
                        'good_id': good.id,
                        'sure': hatch.sure,
                    }
                )
            if hatch.egg in selectable_egg_ids():
                for good in goods_idx.get(SELECT_EGG_ITEM_ID, ()):
                    add_route(
                        {
                            'kind': 'select_egg',
                            'species_id': sid,
                            'egg_id': hatch.egg,
                            'item_id': SELECT_EGG_ITEM_ID,
                            'shop_id': good.shop,
                            'good_id': good.id,
                            'sure': True,
                        }
                    )
            elif not goods_idx.get(hatch.egg):
                add_route({'kind': 'egg', 'species_id': sid, 'egg_id': hatch.egg, 'sure': hatch.sure})

    if route_source == 'boss_only':
        routes = [r for r in routes if r['kind'] == 'boss']
    elif route_source == 'wild_only':
        routes = [r for r in routes if r['kind'] in ('fight', 'egg_wild')]
    elif route_source == 'egg_only':
        routes = [r for r in routes if r['kind'] in ('egg', 'egg_wild', 'egg_shop', 'select_egg')]

    return routes


def select_egg_source(species_id: int) -> str:
    """
    How else an account comes to a species of 恒光之蛋·自选, or to what it evolves from.

    Returns:
        'wild': a camp, a boss or a wild egg gives it; 'egg': another egg hatches it, for certain, within six hatches or
        by chance, of a shop or not; '' if nothing else does
    """
    chain = [s.id for s in family_chain(species_id)]
    kinds = {route['kind'] for ident in chain[:chain.index(species_id) + 1]
             for route in species_routes(ident, include_family=False)}
    if kinds & {'fight', 'boss', 'egg_wild'}:
        return 'wild'
    return 'egg' if kinds & {'egg', 'egg_shop'} else ''


def species_origin(species) -> Tuple[str, Optional[KiboSpecies], Tuple[str, ...]]:
    """
    Where a species comes from that cannot be caught in the open world.

    Args:
        species (KiboSpecies): without a camp and a boss of its own

    Returns:
        'egg', None and the CN names of the shops with such an egg; 'evolve' and the species it evolves from;
        '' if the data does not tell
    """
    from tasks.shop.keywords import Shop
    eggs = [r for r in species_routes(species.id, include_family=False)
            if r['kind'] in ('egg', 'egg_wild', 'egg_shop', 'select_egg')]
    if eggs:
        shops = dict.fromkeys(Shop.instances[r['shop_id']].cn for r in eggs if r.get('shop_id') in Shop.instances)
        return 'egg', None, tuple(shops)
    before = KiboSpecies.instances.get(species.evo_from)
    return ('evolve', before, ()) if before is not None else ('', None, ())


def origin_log(species) -> str:
    """
    Returns:
        For the log, next to what cannot be done with the species
    """
    kind, before, shops = species_origin(species)
    if kind == 'egg':
        return f'{species.cn} hatches from an egg' + (f' of {" / ".join(shops)}' if shops else '')
    if kind == 'evolve':
        return f'{species.cn} evolves from {before.cn}'
    return f'The game data has no source of {species.cn}'


def has_obtainable_route(species_id: int) -> bool:
    return bool(species_routes(species_id, include_family=True))


def best_labour_candidates(
    labour_id: int,
    limit: int = 5,
    unlocked_planes: Optional[Iterable[int]] = None,
) -> List[Tuple[KiboSpecies, int, Tuple[int, ...]]]:
    """
    Rank obtainable, catchable species for homestead `labour_id` purely from game tables.
    Prefers high floor score (`score[0]`), small body (`size == 1`, fits every building),
    then ceiling (`score[1]`) and unlocked routes.
    """
    candidates = []
    for sp in KiboSpecies.instances.values():
        if not sp.catchable or sp.rarity <= 0:
            continue
        matching = [w for w in sp.labour if w.labour == labour_id]
        if not matching:
            continue
        routes = species_routes(sp.id, include_family=True, unlocked_planes=unlocked_planes)
        if not routes:
            continue
        work = matching[0]
        lo = work.score[0] if work.score else 0
        hi = work.score[1] if len(work.score) >= 2 else lo
        size = sp.size or 9
        has_unlocked = any(r['unlocked'] for r in routes)
        has_camp_or_boss = any(r['kind'] in ('fight', 'boss') for r in routes)
        # Small high-floor species beat oversized sluggish ones
        adjusted = lo - 5 * max(0, size - 1)
        rank_key = (
            1 if has_unlocked else 0,
            1 if has_camp_or_boss else 0,
            adjusted,
            lo,
            -size,
            hi,
            -sp.rarity,
            -sp.id,
        )
        candidates.append((rank_key, sp, lo, work.score))
    candidates.sort(key=lambda row: row[0], reverse=True)
    return [(sp, lo, score) for _, sp, lo, score in candidates[:limit]]


def resolve_dna_filter(text) -> Tuple[List[str], Tuple[int, ...]]:
    """
    Parse target DNA filter values into `(terms, matching KiboDna ids)`.

    Accepts:
    - `dt: filter-order` sequences of `KiboDna_*` names (or ints / `KiboDna` instances)
    - `filter-order` strings (`'KiboDna_533821 > KiboDna_533815'`)
    - Legacy pipe/comma/whitespace-separated Chinese strings (`'全能|无孔不入|大力士|超凡|锐不可当'`)
    """
    if not text:
        return [], ()
    if isinstance(text, KiboDna):
        raw_items = [text]
    elif isinstance(text, int):
        raw_items = [text]
    elif isinstance(text, str):
        raw_items = [t.strip() for t in re.split(r'[>|,，、\s]+', text) if t.strip()]
    else:
        raw_items = []
        for entry in text:
            if isinstance(entry, str):
                raw_items.extend(t.strip() for t in re.split(r'[>|,，、\s]+', entry) if t.strip())
            elif entry is not None:
                raw_items.append(entry)

    terms: List[str] = []
    dna_ids: List[int] = []
    seen = set()
    for item in raw_items:
        exact = None
        if isinstance(item, KiboDna):
            exact = item
        elif isinstance(item, int):
            exact = KiboDna.instances.get(item)
        elif isinstance(item, str):
            if item.isdigit():
                exact = KiboDna.instances.get(int(item))
            elif item.startswith('KiboDna_'):
                exact = KiboDna.find_or_none(item)

        if exact is not None:
            if exact.cn:
                terms.append(exact.cn)
            if exact.id not in seen:
                seen.add(exact.id)
                dna_ids.append(exact.id)
            continue

        term = str(item).strip()
        if not term:
            continue
        terms.append(term)
        for dna in KiboDna.instances.values():
            if not dna.cn:
                continue
            if dna.cn == term or term in dna.cn:
                if dna.id not in seen:
                    seen.add(dna.id)
                    dna_ids.append(dna.id)
    return terms, tuple(dna_ids)


def shop_sources_for_item(item_key_tuple: tuple) -> Tuple[str, ...]:
    """Return human-readable source tags (`'shop:200024'`, `'home_produce'`, `'kibo_echo'`, ...) for a bill item."""
    table, ident = item_key_tuple
    if table == 'exp':
        return ('home_farm', 'daily_dungeon', 'shop:502')
    if table == 'currency' and ident == 2:
        return ('daily_dungeon', 'home_order', 'shop:504')

    sources: List[str] = []
    for goods in _shop_goods_by_item().get(ident, ()):
        if goods.item and goods.item[0] == table:
            sources.append(f'shop:{goods.shop}')

    if table == 'common_item':
        if 2200000 <= ident < 2300000:
            sources.append('kibo_echo')
        elif 1720001 <= ident <= 1720004:
            sources.append('starsoul_fruit')
        elif 1700001 <= ident <= 1700006:
            sources.append('potential_fruit')
        elif 1000000 < ident < 1000100:
            sources.append('home_produce')
        elif 499000 <= ident < 500000 and 'shop:200024' not in sources:
            sources.append('shop:200024')
    return tuple(dict.fromkeys(sources))


def item_display_name(item_key_tuple: tuple) -> str:
    table, ident = item_key_tuple
    if item_key_tuple == FRUIT:
        return '星语果经验'
    if item_key_tuple == UNI:
        return Currency.instances[2].cn if 2 in Currency.instances else '尤尼'
    if table == 'common_item' and ident in Item.instances:
        return Item.instances[ident].cn
    if table == 'currency' and ident in Currency.instances:
        return Currency.instances[ident].cn
    if table == 'pet_egg' and ident in KiboEgg.instances:
        return KiboEgg.instances[ident].cn
    return f'{table}:{ident}'


def labour_name(labour_id: int) -> str:
    lab = KiboLabour.instances.get(labour_id)
    return lab.cn if lab is not None else f'劳作{labour_id}'
