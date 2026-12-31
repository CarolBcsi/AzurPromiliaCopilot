"""
潜能训练, pure and offline: which stat of a kibo is trained next, and which kibo of the box is used up for it.

Rules of the game (「潜能训练」功能说明, pet_train, pet_train_cost; the cap and the form by player guides of 12-25):
- One training takes one partner (陪练奇波) of the same form and 潜能训练补给, twice as many for a stat the game
  recommends for the species. The partner is released for good.
- The partner must be better in the trained stat. The stat rises by one grade or more, never above the partner's.
  How far is random up to S by the weights of pet_train, from S on it is one grade.

What APC adds: a partner is an ordinary kibo by the rules of 自动放生, only that the best ones of its species may go
too, they are what a training is for. See partner_stays(). Most wild kibo are of a level that counts as raised: with
KiboGrow.TrainingCaught one is a partner that stands as it was caught, see caught_levels().

    train_series(trained, box, rules, supplies)         # the partners to look at again before the first training
    pick = train_next(trained, box, rules, supplies)
    pick.stat, pick.partners, pick.odds

The pages are in tasks/kibo_grow/train_page.py.
"""
import re
import time
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

from module.base.lang import game_lang
from module.base.server_day import server_day
from module.config.config_file import ConfigFile
from tasks.grow.keywords import ExpItem, GrowLine
from tasks.kibo.box_record import RAISED_LEVEL, BoxKibo
from tasks.kibo.box_rules import STAT_GRADE_RANK, parse_kibo_genes
from tasks.kibo.keywords import KiboSource, KiboSpecies
from tasks.kibo.keywords.classes import KiboTrainCost
from tasks.kibo.release import READS, protected, worth
from tasks.kibo.target import camp_fights
from tasks.kibo.value import FACTOR_PURPLE, STAT_ATTR, UNKNOWN, grade_rank, judge
from tasks.kibo_planner.catalog import family_chain
from tasks.kibo_planner.model import KiboPlan, kibo_plan_load

from .plan import evolve_items, grow_targets

ATTACK, HP = 1, 5
ATTR_STAT = {attr: key for key, attr in STAT_ATTR.items()}
GRADES = {rank: grade for grade, rank in STAT_GRADE_RANK.items()}
SUPPLY = ('common_item', 1760000)
# Game languages whose 确认 is tapped. None: seen by hand on JP (12-25), never done by APC
TRAIN_LANGS = ()


@dataclass(frozen=True)
class TrainRules:
    # A kibo with a stat better than this is no partner
    grade_ceiling: str = 'A'
    # Reads with the same result a partner needs
    reads: int = READS
    # One caught at the level of a raised one is a partner too, once 奇波喂食 showed it without exp: until then it is
    # only one that may be, see KiboTrain.train_untouched()
    caught: bool = False
    # Those it showed with exp, see kibo_mark()
    raised: FrozenSet[str] = frozenset()


def train_rules(config) -> TrainRules:
    """The rules by the settings of KiboGrow and by what it read of kibo caught at a high level"""
    return TrainRules(
        grade_ceiling=config.cross_get('KiboGrow', 'KiboGrow', 'TrainingGrade', 'A'),
        caught=config.cross_get('KiboGrow', 'KiboGrow', 'TrainingCaught', False),
        raised=raised_seen(config))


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


def training_open(config) -> bool:
    """
    If 潜能训练 uses partners up at all: in the languages of TRAIN_LANGS, or for the one config that has a file
    config/<config name>.train_open.json, made by hand, with {"config": "<config name>"}. APC never writes it.
    """
    file = ConfigFile(config, 'train_open')
    return game_lang() in TRAIN_LANGS or file.exists() and file.load().get('config') == file.config_name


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


@dataclass(frozen=True)
class NamedKibo:
    """A kibo the player names for a training, row and column from 0 on"""
    species: KiboSpecies
    house: int
    row: int
    col: int

    @property
    def slot(self) -> Tuple[int, int, int]:
        return self.house, self.row, self.col

    def __str__(self):
        return f'{self.species.cn} {self.house}-{self.row + 1}-{self.col + 1}'


def kibo_named(text: str) -> Tuple[List[NamedKibo], List[str]]:
    """
    Args:
        text: KiboGrow.TrainingKibo, one kibo a line: name, then house, row and column, 小浮蝶 15-5-4

    Returns:
        tuple[list[NamedKibo], list[str]]: And the lines that name none
    """
    out, wrong = [], []
    for line in filter(None, map(str.strip, str(text or '').splitlines())):
        res = re.fullmatch(r'(.+?)\s*(\d{1,2})\s*[-－]\s*([1-5])\s*[-－]\s*([1-6])', line)
        species = KiboSpecies.find_or_none(res.group(1)) if res else None
        if species is None:
            wrong.append(line)
        else:
            house, row, col = map(int, res.group(2, 3, 4))
            out.append(NamedKibo(species, house, row - 1, col - 1))
    return out, wrong


def named_check(named: Sequence[NamedKibo], seen: Dict[str, dict], box: Sequence[BoxKibo]) \
        -> Tuple[Dict[str, dict], List[str]]:
    """
    If the kibo the player names still stand where he wrote it: after a sorting by hand another one is there, of the
    same species maybe. So the score, level and grades of each are kept from the first time it was found.

    Args:
        named:
        seen: What was kept, by the text of the NamedKibo
        box: Every kibo of the box

    Returns:
        tuple[dict[str, dict], list[str]]: What to keep now, and what does not fit, for the player
    """
    keep, wrong = {}, []
    for kibo in named:
        before = seen.get(str(kibo)) or {}
        there = next((k for k in box if k.slot == kibo.slot), None)
        same = [k for k in box if k.species_id == kibo.species.id and k.score == before.get('score')]
        if there is not None and there.species_id == kibo.species.id and (
                not before or there in same or not same and _raised(before, there)):
            keep[str(kibo)] = {
                'score': there.score, 'level': there.level or before.get('level', 0), 'stats': dict(there.stats)}
            continue
        if before:
            keep[str(kibo)] = before
        now = f'{there.name} 评分{there.score}' if there is not None else '空的' \
            if any(k.house == kibo.house for k in box) else f'空的，或者 {kibo.house} 号小屋还没盘点过'
        moved = ''.join(f'，原来那只在 {k.house}-{k.row + 1}-{k.col + 1}' for k in same)
        again = '，要的就是现在这只就删掉这行、运行一次再写回来' \
            if there is not None and there.species_id == kibo.species.id else ''
        wrong.append(f'{kibo}（盘点里这个位置是{now}{moved}{again}）')
    return keep, wrong


def _raised(before: dict, there: BoxKibo) -> bool:
    """If this can be the kibo of before after a training or some levels: nothing of it is lower"""
    return (there.score > before.get('score', 0) and there.level >= before.get('level', 0)
            and all(grade_rank(there.stats.get(stat, '')) >= grade_rank(grade)
                    for stat, grade in (before.get('stats') or {}).items()))


def queue_rows(config, members: str) -> List[dict]:
    """The leveling queue of TeamSet if KiboGrow trains it: not where KiboGrow.Members leaves one kibo to grow"""
    if members == 'carry' or not config.cross_get('Grow', 'Grow', 'QueueKibo', True):
        return []
    return ConfigFile(config, 'team').load().get('kibo_targets') or []


def trained_species(config) -> FrozenSet[int]:
    """Species KiboGrow trains a kibo of: the battle kibo of the plan, the leveling queue, the ones the player names"""
    members = config.cross_get('KiboGrow', 'KiboGrow', 'Members', 'team')
    names = {row.get('kibo') for row in queue_rows(config, members)}
    named, _ = kibo_named(config.cross_get('KiboGrow', 'KiboGrow', 'TrainingKibo', ''))
    return frozenset(
        {target.species.id for target in grow_targets(kibo_plan_load(config), carry=members == 'carry')}
        | {kibo.species.id for kibo in named} | {s.id for s in KiboSpecies.instances.values() if s.cn in names})


def wanted_families(plan: KiboPlan) -> FrozenSet[int]:
    """
    Species the growth plan counts on, with their whole evolution lines: for the codex, for the homestead, for a factor,
    and the ones for a fight that are not there yet. A battle kibo the player has does not keep its own line: it is
    the one that is trained, and who carries it is known.
    """
    ids = {goal.species_id for goal in plan.goals if goal.species_id and not (
        goal.kind == 'combat_build' and goal.current_species_id and goal.target_count == 1)}
    return frozenset(s.id for ident in ids for s in family_chain(ident)) | ids


def _camp_levels(species_id: int) -> FrozenSet[int]:
    return frozenset(
        level for fight in camp_fights(KiboSource.instances.get(species_id)) for level in fight.levels if level)


@lru_cache(maxsize=None)
def caught_levels(species_id: int) -> FrozenSet[int]:
    """
    The levels of its camps at which a kibo without exp stands as it was caught. A raised one has 0 exp too:
    - where it waits for the 星识 of the player: 30, 50, 60, ...
    - where whole 星语果 end, from a level it or what it evolved from may have had before: one 淡味星语果 makes a Lv.6
      with 0 / 35 of a Lv.1 (live 12-03)
    - where the form before is caught at the same level, if the evolution took an item
    """
    line, form = GrowLine.kibo(), KiboSpecies.instances[species_id]
    waits = {line.level_limit(step.player_level) for step in line.levels}
    fruit = min(item.exp for item in ExpItem.instances.values() if item.target == 'kibo' and item.exp)
    chain = [form]
    for species in family_chain(species_id):
        if species.id == species_id:
            break
        chain.append(species)
    before = {1} | waits | {level for species in chain for level in _camp_levels(species.id)}
    paid, items = set(), False
    for species in reversed(chain[1:]):
        items = items or bool(evolve_items(species))
        if items:
            paid |= _camp_levels(species.id)
    return frozenset(
        level for level in _camp_levels(species_id) - waits - paid
        if all(line.exp_to(start, 0, level) % fruit for start in before if start < level))


def as_caught(kibo: BoxKibo) -> bool:
    """If a kibo at the level of a raised one may still be as it was caught: its exp tells"""
    return kibo.level >= RAISED_LEVEL and kibo.level in caught_levels(kibo.species_id)


def kibo_mark(kibo: BoxKibo) -> str:
    """What stays the same of a kibo that is not raised any more, wherever it stands"""
    return f'{kibo.species_id}/{kibo.score}/{kibo.level}'


def raised_seen(config) -> FrozenSet[str]:
    """kibo_mark() of those that showed exp on their 奇波喂食"""
    return frozenset(ConfigFile(config, 'kibo_grow').load().get('raised') or ())


def raised_add(file: ConfigFile, kibo: BoxKibo, box: Sequence[BoxKibo]):
    """Keep that a kibo has exp, as long as it is in the box"""
    data, here = file.load(), {kibo_mark(k) for k in box}
    raised = here.intersection(data.get('raised') or ()) | {kibo_mark(kibo)}
    file.save({**data, 'raised': sorted(raised)})


def maybe_caught(kibo: BoxKibo, raised: FrozenSet[str]) -> bool:
    """
    If a kibo of Lv.20 and more may stand as it was caught, by all that is recorded of it. Its exp tells for sure

    Args:
        kibo:
        raised: See raised_seen()
    """
    # One that was read with a higher level than now is not as it was caught
    return as_caught(kibo) and kibo.top <= kibo.level and kibo_mark(kibo) not in raised


def partner_stays(kibo: BoxKibo, trained: BoxKibo, rules: TrainRules) -> str:
    """
    Why a kibo of the box is no partner for `trained`, '' if it may be used up. As for a release: ordinary, read
    completely and twice, without a lock, a crown, a purple or a gold factor (the one every kibo of its species has as
    well), with nobody and not at work, at 亲和 Lv.1, below the level of a raised one or, by the rules, at one it is
    caught at. Who has it must have been looked at on this game day.
    """
    # The trained one is known by its score where nobody knows its slot. Of two with the same score both stay
    if kibo.slot == trained.slot or kibo.score == trained.score:
        return '就是要训练的那只'
    if kibo.species_id != trained.species_id:
        return '形态不同'
    # What makes it a partner is no reason to keep it here, everything else that makes it more than ordinary is
    value = judge(kibo.kibo_record())
    reason = protected(
        replace(kibo, verdict=value.verdict, reasons=list(value.reasons)), reads=rules.reads, marked=False,
        caught=rules.caught and maybe_caught(kibo, rules.raised))
    if reason:
        return reason
    if max((grade_rank(kibo.stats.get(stat, '')) for stat in STAT_ATTR), default=0) > grade_rank(rules.grade_ceiling):
        return f'有高于 {rules.grade_ceiling} 的评级'
    if any(gene.rarity >= FACTOR_PURPLE for gene in parse_kibo_genes(kibo.genes)):
        return '有紫色因子'
    if server_day(kibo.marked) != server_day():
        return '今天还没看过它有没有人带着、是否在工作'
    return ''


def not_read(box: Sequence[BoxKibo], species: int) -> List[BoxKibo]:
    """Those that may be of `species`, but were not read well enough to tell if they are partners. A lock tells it"""
    return [kibo for kibo in box if not kibo.locked and (not kibo.species_id or kibo.species_id == species and (
        kibo.unread or judge(kibo.kibo_record()).verdict == UNKNOWN))]


def partner_houses(box: Sequence[BoxKibo], species: FrozenSet[int], rules: TrainRules = TrainRules()) -> Set[int]:
    """
    Houses with a kibo of `species` that lacks but the look of today, or a second read, to be a partner. Who carried it
    or where it worked at an older look says nothing: it may be back
    """
    out = set()
    for kibo in box:
        if kibo.species_id in species and server_day(kibo.marked) != server_day():
            looked_at = replace(
                kibo, marked=int(time.time()), reads=max(kibo.reads, READS), affinity=max(kibo.affinity, 1), used=False,
                working=False, sign='')
            if not partner_stays(looked_at, replace(kibo, house=0, row=0, col=0, score=-1), rules):
                out.add(kibo.house)
    return out


def better_elsewhere(kibo: BoxKibo, trained: BoxKibo, stat: str) -> bool:
    """If a partner for `stat` is better than the trained kibo in the other recommended stats: the one to raise then"""
    species = KiboSpecies.instances[trained.species_id]
    others = [key for key, attr in STAT_ATTR.items() if attr in species.attr_recommend and key != stat]
    return sum(grade_rank(kibo.stats.get(key, '')) - grade_rank(trained.stats.get(key, '')) for key in others) > 0


def train_next(trained: BoxKibo, box: Sequence[BoxKibo], rules: TrainRules, supplies: int) -> Optional[TrainPick]:
    """
    Args:
        trained: The kibo that is raised, its grades as they are now
        box: Every kibo of the box
        rules:
        supplies: 潜能训练补给 that may be spent

    Returns:
        TrainPick | None: The next training, one only: its result decides on the one after it
    """
    species = KiboSpecies.instances.get(trained.species_id)
    if species is None:
        return None
    partners = [kibo for kibo in box if not partner_stays(kibo, trained, rules)]
    order = train_stats(species)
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
        # One that is good for a stat trained later as well is used last, and one whose exp has to be read after others
        later = [other for other in order[order.index(stat) + 1:]]
        use = sorted((kibo for kibo in able if grade_rank(kibo.stats[stat]) == offer), key=lambda kibo: (
            sum(max(grade_rank(kibo.stats.get(o, '')) - grade_rank(trained.stats.get(o, '')), 0) for o in later),
            kibo.level >= RAISED_LEVEL, worth(kibo), kibo.slot))
        return TrainPick(
            stat=stat, start=GRADES[start], partners=tuple(use), supplies=cost,
            odds={GRADES[rank]: chance for rank, chance in train_odds(species.rarity, start, offer).items()})
    return None


def train_series(trained: BoxKibo, box: Sequence[BoxKibo], rules: TrainRules, supplies: int) -> List[BoxKibo]:
    """
    Returns:
        list[BoxKibo]: The partners the trainings to come would take if each of them gives the least it can, in order
    """
    out = []
    while pick := train_next(trained, box, rules, supplies):
        partner = pick.partners[0]
        out.append(partner)
        supplies -= pick.supplies
        box = [kibo for kibo in box if kibo.slot != partner.slot]
        trained = replace(trained, stats={**trained.stats, pick.stat: min(pick.odds, key=grade_rank)})
    return out
