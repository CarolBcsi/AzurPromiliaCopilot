"""
潜能训练, pure and offline: which stat of a kibo is trained next, and which kibo of the box is used up for it.

Rules of the game (「潜能训练」功能说明, pet_train, pet_train_cost; the cap and the form by player guides of 12-25):
- One training takes one partner (陪练奇波) of the same form and 潜能训练补给, twice as many for a stat the game
  recommends for the species. The partner is released for good.
- The partner must be better in the trained stat. The stat rises by one grade or more, never above the partner's.
  How far is random up to S by the weights of pet_train, from S on it is one grade.

What APC adds: a partner is an ordinary kibo by the rules of 自动放生, only that the best ones of its species may go
too, they are what a training is for. See partner_stays(). A kibo caught at a high level counts as never raised, but
only once 奇波喂食 showed it without any exp:

    exp = {}
    while kibo := train_look(trained, box, rules, supplies, exp):
        exp[kibo.slot] = ...    # as 奇波喂食 shows it
    pick = train_next(trained, box, rules, supplies, exp)
    pick.stat, pick.partners, pick.odds
"""
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Dict, FrozenSet, List, Optional, Sequence, Tuple

from tasks.grow.keywords import ExpItem, GrowLine
from tasks.kibo.box_record import RAISED_LEVEL, BoxKibo
from tasks.kibo.box_rules import STAT_GRADE_RANK, parse_kibo_genes
from tasks.kibo.keywords import KiboSource, KiboSpecies
from tasks.kibo.keywords.classes import KiboTrainCost
from tasks.kibo.release import READS, protected, worth
from tasks.kibo.target import camp_fights
from tasks.kibo.value import FACTOR_PURPLE, STAT_ATTR, found_factors, grade_rank, judge
from tasks.kibo_planner.catalog import family_chain

ATTACK, HP = 1, 5
ATTR_STAT = {attr: key for key, attr in STAT_ATTR.items()}
GRADES = {rank: grade for grade, rank in STAT_GRADE_RANK.items()}
SUPPLY = ('common_item', 1760000)
# (house, row, col) of a kibo -> its exp on 奇波喂食
KiboExp = Dict[Tuple[int, int, int], int]


@dataclass(frozen=True)
class TrainRules:
    # A kibo with a stat better than this is no partner
    grade_ceiling: str = 'A'
    # Reads with the same result a partner needs
    reads: int = READS


@dataclass(frozen=True)
class TrainPick:
    # Key of the box reader (value.STAT_ATTR)
    stat: str
    start: str
    # All of the grade to use now, the least useful first
    partners: Tuple[BoxKibo, ...]
    # Grade -> chance
    odds: Dict[str, float]
    supplies: int


def train_cost(species: KiboSpecies, stat: str) -> int:
    """潜能训练补给 of one training, 0 if the data has none"""
    row = KiboTrainCost.instances.get(species.rarity)
    if row is None:
        return 0
    cost = row.recommend_cost if STAT_ATTR[stat] in species.attr_recommend else row.not_recommend_cost
    return sum(amount for table, item, amount in cost if (table, item) == SUPPLY)


def train_stats(species: KiboSpecies) -> List[str]:
    """
    The stats worth a training, the best first. Attack multiplies all damage of a kibo, a grade of it is worth more
    than one of the crit rate and takes half the supplies where the game does not recommend it. A kibo recommended for
    生命 only heals by it, there the recommended ones are all.
    """
    stats = [ATTR_STAT[attr] for attr in species.attr_recommend if attr in ATTR_STAT]
    if not stats or set(species.attr_recommend) == {HP}:
        return stats
    return [ATTR_STAT[ATTACK]] + [stat for stat in stats if stat != ATTR_STAT[ATTACK]]


def train_odds(rarity: int, start: int, offer: int) -> Dict[int, float]:
    """
    Args:
        rarity: KiboSpecies.rarity
        start: Rank of the trained stat (box_rules.STAT_GRADE_RANK)
        offer: Rank of the partner's

    Returns:
        dict[int, float]: Rank after the training -> chance, {} if there is no training
    """
    row = KiboTrainCost.instances.get(rarity)
    weights = next((level.weights for level in row.levels if level.level == start), ()) if row else ()
    ranks = {rank: weight for rank, weight in enumerate(weights, 1) if start < rank <= offer and weight}
    total = sum(ranks.values())
    return {rank: weight / total for rank, weight in ranks.items()}


@lru_cache(maxsize=4096)
def _best(rarity: int, start: int, offers: Tuple[int, ...], left: int) -> Tuple[float, float, int]:
    """
    Returns:
        tuple[float, float, int]: Rank to expect in the end, trainings it takes, rank of the partner to use first, 0
            for none
    """
    best = (float(start), 0.0, 0)
    if left <= 0:
        return best
    for offer in sorted({offer for offer in offers if offer > start}):
        rest = list(offers)
        rest.remove(offer)
        odds = train_odds(rarity, start, offer)
        if not odds:
            continue
        then = {rank: _best(rarity, rank, tuple(rest), left - 1) for rank in odds}
        rank = sum(chance * then[r][0] for r, chance in odds.items())
        count = 1 + sum(chance * then[r][1] for r, chance in odds.items())
        if (round(rank, 6), -round(count, 6)) > (round(best[0], 6), -round(best[1], 6)):
            best = (rank, count, offer)
    return best


def _camp_levels(species_id: int) -> FrozenSet[int]:
    return frozenset(
        level for fight in camp_fights(KiboSource.instances.get(species_id)) for level in fight.levels if level)


@lru_cache(maxsize=None)
def caught_levels(species_id: int) -> FrozenSet[int]:
    """
    The levels of its camps at which a kibo without exp was not raised. A raised one stands at 0 exp as well where it
    waits for the 星识 of the player (30, 50, 60, ...), and where whole 星语果 end from a level it may have had before:
    one 淡味星语果 makes a Lv.6 with 0 / 35 of a Lv.1 (live 12-03).
    """
    line = GrowLine.kibo()
    ends = {line.level_limit(step.player_level) for step in line.levels}
    fruit = min(item.exp for item in ExpItem.instances.values() if item.target == 'kibo' and item.exp)
    before = {1}.union(*(_camp_levels(species.id) for species in family_chain(species_id)))
    return frozenset(
        level for level in _camp_levels(species_id) - ends
        if all(line.exp_to(start, 0, level) % fruit for start in before if start < level))


def as_caught(kibo: BoxKibo) -> bool:
    """If a kibo above the level of a raised one may still be as it was caught, its exp tells"""
    return kibo.level >= RAISED_LEVEL and kibo.level in caught_levels(kibo.species_id)


def partner_stays(kibo: BoxKibo, trained: BoxKibo, rules: TrainRules, exp: Optional[KiboExp] = None) -> str:
    """
    Why a kibo of the box is no partner for `trained`, '' if it may be used up. As for a release: ordinary, read
    completely and twice, without a lock, a crown or a purple factor, with nobody and not at work, never raised. Two
    things are told closer than there: the gold factor every kibo of the species has does not count, and one at a
    level it is caught at was never raised if it has no exp.
    """
    if kibo.slot == trained.slot:
        return '就是要训练的那只'
    if kibo.species_id != trained.species_id:
        return '形态不同'
    # What makes it a partner is no reason to keep it here, everything else that makes it more than ordinary is
    value = judge(kibo.kibo_record())
    genes = found_factors(kibo.species_id, kibo.genes)
    level = 1 if as_caught(kibo) and (exp or {}).get(kibo.slot) == 0 else kibo.level
    reason = protected(
        replace(kibo, verdict=value.verdict, reasons=list(value.reasons), genes=genes, level=level), reads=rules.reads)
    if reason:
        return reason
    if max((grade_rank(kibo.stats.get(stat, '')) for stat in STAT_ATTR), default=0) > grade_rank(rules.grade_ceiling):
        return f'有高于 {rules.grade_ceiling} 的评级'
    if any(gene.rarity >= FACTOR_PURPLE for gene in parse_kibo_genes(genes)):
        return '有紫色因子'
    return ''


def better_elsewhere(kibo: BoxKibo, trained: BoxKibo, stat: str) -> bool:
    """If a partner for `stat` is better than the trained kibo in the other recommended stats: the one to raise then"""
    species = KiboSpecies.instances[trained.species_id]
    others = [key for key, attr in STAT_ATTR.items() if attr in species.attr_recommend and key != stat]
    return sum(grade_rank(kibo.stats.get(key, '')) - grade_rank(trained.stats.get(key, '')) for key in others) > 0


def train_next(trained: BoxKibo, box: Sequence[BoxKibo], rules: TrainRules, supplies: int,
               exp: Optional[KiboExp] = None, stats: Optional[Sequence[str]] = None) -> Optional[TrainPick]:
    """
    Args:
        trained: The kibo that is raised, its grades as they are now
        box: Every kibo of the box
        rules:
        supplies: 潜能训练补给 that may be spent
        exp: What 奇波喂食 showed of kibo caught at a high level, see train_look()
        stats: The stats that may be trained, None for train_stats()

    Returns:
        TrainPick | None: The next training, one only: its result decides on the one after it
    """
    species = KiboSpecies.instances.get(trained.species_id)
    if species is None:
        return None
    partners = [kibo for kibo in box if not partner_stays(kibo, trained, rules, exp)]
    order = train_stats(species) if stats is None else list(stats)
    for stat in order:
        start, cost = grade_rank(trained.stats.get(stat, '')), train_cost(species, stat)
        able = [kibo for kibo in partners
                if grade_rank(kibo.stats.get(stat, '')) > start and not better_elsewhere(kibo, trained, stat)]
        if not start or not cost or not able:
            continue
        offers = tuple(sorted(grade_rank(kibo.stats[stat]) for kibo in able))
        offer = _best(species.rarity, start, offers, supplies // cost)[2]
        if not offer:
            continue
        # One that is good for a stat trained later as well is used last, one whose exp has to be looked at late
        later = [other for other in order[order.index(stat) + 1:]]
        use = sorted((kibo for kibo in able if grade_rank(kibo.stats[stat]) == offer), key=lambda kibo: (
            sum(max(grade_rank(kibo.stats.get(o, '')) - grade_rank(trained.stats.get(o, '')), 0) for o in later),
            kibo.level >= RAISED_LEVEL, worth(kibo), kibo.slot))
        return TrainPick(
            stat=stat, start=GRADES[start], partners=tuple(use), supplies=cost,
            odds={GRADES[rank]: chance for rank, chance in train_odds(species.rarity, start, offer).items()})
    return None


def train_look(trained: BoxKibo, box: Sequence[BoxKibo], rules: TrainRules, supplies: int, exp: KiboExp,
               stats: Optional[Sequence[str]] = None) -> Optional[BoxKibo]:
    """
    Returns:
        BoxKibo | None: The kibo whose exp has to be read before the next training is known: it would be the partner
            if it has none
    """
    hoped = {**{kibo.slot: 0 for kibo in box if as_caught(kibo)}, **exp}
    pick = train_next(trained, box, rules, supplies, hoped, stats)
    first = pick.partners[0] if pick else None
    return first if first is not None and as_caught(first) and first.slot not in exp else None
