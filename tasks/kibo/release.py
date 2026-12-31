"""
自动放生 as a strategy on top of the 奇波盘点: which kibo may go, pure and offline. Off by default.

A kibo goes only if everything holds; what the settings say comes after what no setting changes (PROTECTED):
- its verdict is 'ordinary' (tasks/kibo/value.py: no special, no combat or training value, not the last ones of its
  species, read completely) and it was read twice with the same result;
- it is not locked, has no crown of any colour, is with no character, squad, duel deck or homestead job, has no mark
  特殊 and was looked at for these since it was last read anew, may not be in the deck of 奇波对决, is not raised (by
  its level now or at any look before) nor above 亲和 Lv.1, which it only gets with somebody (carried along, patted,
  fed), and not of a family the growth plan, a codex goal or a five-of-each goal still counts on;
- the player's choices: the best grade it may have, purple factors, the species kept, how many of a species stay (the
  best ones), whose training partners stay, if one caught at Lv.20 and more counts as not raised once its 奇波喂食
  showed no exp, most a run.

    plan = release_plan(record.kibo, policy, families={500185, ...})
    plan.go                    # the ones that would go, the worst first
    plan.stay                  # slot -> why it stays, for the preview
"""
from collections import Counter
from dataclasses import dataclass, field, replace
from typing import Dict, FrozenSet, Iterable, List, Optional, Sequence, Tuple

from module.config.config_file import ConfigFile
from tasks.kibo.box_record import RAISED_LEVEL, BoxKibo
from tasks.kibo.box_rules import KIBO_SIGNS, RARE_SPECIES, parse_kibo_genes
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.value import (
    FACTOR_GOLD, FACTOR_PURPLE, FACTOR_SHINY, ORDINARY, PARTNER, STAT_ATTR, grade_rank)
from tasks.kibo_planner.catalog import family_chain
from tasks.kibo_planner.model import kibo_plan_load

# 'preview' only lists what 'always' would let go
OFF, PREVIEW, NEARLY_FULL, ALWAYS = 'off', 'preview', 'nearly_full', 'always'
MODES = (OFF, PREVIEW, NEARLY_FULL, ALWAYS)
# Training partners that stay: of every kibo that was raised, or only of the ones something still counts on. The lines
# of those stay whole in any case (needed_families), so 'planned' takes nothing from 潜能训练
PARTNERS_ALL, PARTNERS_PLANNED = 'all', 'planned'
# Reads with the same result before a kibo may go
READS = 2
# Kibo on one page 放生确认: ten were seen on it at once, in three rows (12-25). A longer list was never looked at
PAGE_MOST = 10
MARKS_UNKNOWN = '还没看过它有没有「特殊」标记、谁带着、是否在工作'
# Nothing was read otherwise: a kibo is read a second time only when it would go
READ_ONCE = '只读过一次，要放之前会再读一次'


@dataclass
class ReleasePolicy:
    mode: str = OFF
    # Part of the slots taken before 'nearly_full' starts, %
    threshold: int = 90
    # A kibo with a stat better than this stays
    grade_ceiling: str = 'B'
    # Species ids the player keeps all of
    keep_species: frozenset = frozenset()
    # Kibo of a species that stay in any case
    keep_count: int = 3
    per_run: int = 10
    # A kibo with a purple factor stays
    keep_purple: bool = True
    # Not more a day than the game gives a reward for
    reward_limit: bool = True
    keep_partners: str = PARTNERS_ALL
    # One caught at the level of a raised one may go too, once 奇波喂食 showed it without exp
    caught: bool = False

    def key(self) -> str:
        """The settings in one text: a run with others than the last preview only lists"""
        species = ','.join(str(i) for i in sorted(self.keep_species))
        # Nothing for the default: an update alone is no change of the player
        partners = '' if self.keep_partners == PARTNERS_ALL else f'/{self.keep_partners}'
        caught = '/caught' if self.caught else ''
        return (f'{self.mode}/{self.threshold}/{self.grade_ceiling}/{self.keep_count}/{self.per_run}/'
                f'{int(self.keep_purple)}/{int(self.reward_limit)}/{species}{partners}{caught}')


@dataclass
class ReleasePlan:
    go: List[BoxKibo] = field(default_factory=list)
    stay: Dict[Tuple[int, int, int], str] = field(default_factory=dict)

    def stay_counts(self) -> Dict[str, int]:
        return dict(Counter(self.stay.values()).most_common())


def needed_families(config) -> Optional[FrozenSet[int]]:
    """
    Species something still counts on, with their whole evolution lines: the goals of KiboPlanner (squad kibo, species
    the codex lacks, labour, custom slots) and the kibo TeamSet recorded with a character or waiting for one.

    Returns:
        frozenset[int] | None: None without a plan, then nobody knows
    """
    plan = kibo_plan_load(config)
    if not plan.goals:
        return None
    ids = {i for goal in plan.goals for i in (goal.species_id, goal.current_species_id) if i}
    team = ConfigFile(config, 'team').load()
    names = {str(name) for squad in (team.get('kibo') or {}).values() for name in (squad or {}).values()}
    names |= {str(row.get('kibo')) for row in team.get('kibo_targets') or []}
    ids |= {s.id for s in KiboSpecies.instances.values() if s.cn in names}
    return frozenset(s.id for i in ids for s in family_chain(i)) | ids


def release_due(policy: ReleasePolicy, occupied: int, capacity: int) -> bool:
    if policy.mode in (ALWAYS, PREVIEW):
        return True
    if policy.mode == NEARLY_FULL:
        return capacity > 0 and occupied * 100 >= policy.threshold * capacity
    return False


def protected(kibo: BoxKibo, families: Iterable[int] = (), reads: int = READS, partners: str = PARTNERS_ALL,
              marked: bool = True, caught: bool = False) -> str:
    """
    Why a kibo never goes, whatever the settings but `partners`; '' if nothing protects it. A training partner is an
    ordinary kibo but for the raised one it is good for: value.judge() says special, combat and unknown before that.
    Without `marked` one passes whose marks nobody looked at yet: for a list of those to look at. With `caught` its
    level is no reason, it is the one it was caught at
    """
    if kibo.locked:
        return '已上锁'
    if kibo.rare or is_special(kibo):
        return '特殊奇波'
    if kibo.crown or kibo.any_crown:
        return '带皇冠'
    if kibo.gold or any(g.rarity >= FACTOR_GOLD for g in parse_kibo_genes(kibo.genes)):
        return '有金色因子'
    if kibo.used:
        return '角色携带或编队中'
    if kibo.duel:
        return '可能在奇波对决的阵容里'
    if kibo.working:
        return '家园工作中'
    if kibo.sign:
        return KIBO_SIGNS.get(kibo.sign, kibo.sign)
    if kibo.verdict != ORDINARY and not (kibo.verdict == PARTNER and partners == PARTNERS_PLANNED):
        return '，'.join(kibo.reasons) or kibo.verdict
    if kibo.unread:
        # The verdict of a record that was judged before that says nothing about it
        return '面板未读全'
    if not kibo.species_id:
        return '种类未识别'
    if not caught and kibo.level >= RAISED_LEVEL:
        return f'已培养 Lv.{kibo.level}'
    if not caught and kibo.top >= RAISED_LEVEL:
        return f'以前读到过 Lv.{kibo.top}'
    if kibo.affinity > 1:
        return f'亲和 Lv.{kibo.affinity}，带过、摸过或喂过'
    if kibo.reads < reads:
        return READ_ONCE
    if not kibo.affinity and reads >= READS:
        # In a list of those to look at it may still be missing: the look reads it
        return '亲和等级没读出来'
    if kibo.species_id in families:
        return '养成 / 图鉴目标的种类'
    if marked and not kibo.marked:
        return MARKS_UNKNOWN
    return ''


def is_special(kibo: BoxKibo) -> bool:
    """
    If it is 异色, 闪光, 星彩 or 珍迹. The pill 特殊 (`rare`) does not tell it: the kibo of the story have it (菜鸡,
    乌尔), and one of those stood for a special one of its line that was not seen. The 珍迹 in the box have none.
    """
    return kibo.shiny or kibo.starlight or kibo.species_id in RARE_SPECIES or any(
        g.matched and g.rarity >= FACTOR_SHINY for g in parse_kibo_genes(kibo.genes))


def specials_unseen(kibo: Sequence[BoxKibo], got: Dict[int, int]) -> FrozenSet[int]:
    """
    The second sign beside the mark of a kibo: the record of the special ones caught and hatched.

    Args:
        kibo: every kibo of the box
        got: {species id: how many}, ShinyRecord.got()

    Returns:
        frozenset[int]: The lines with fewer marked in the box than there are by the record, of a species or of what
            it evolves into: one was overlooked or is gone. None of such a line goes then
    """
    marked = Counter(k.species_id for k in kibo if is_special(k))
    out = set()
    for line in {tuple(s.id for s in family_chain(ident)) or (ident,) for ident in got}:
        # From the last stage back: one too many there was a stage before when the player got it
        spare = 0
        for ident in reversed(line):
            spare += marked[ident] - got.get(ident, 0)
            if spare < 0:
                out |= set(line)
    return frozenset(out)


def worth(kibo: BoxKibo) -> tuple:
    """The order among the kibo of one species: purple factors, then the recommended stats, then all grades"""
    species = KiboSpecies.instances.get(kibo.species_id)
    rank = {key: grade_rank(kibo.stats.get(key, '')) for key in STAT_ATTR}
    best = [rank[key] for key, attr in STAT_ATTR.items() if species is not None and attr in species.attr_recommend]
    return (sum(g.rarity >= FACTOR_PURPLE for g in parse_kibo_genes(kibo.genes)), max(best, default=0), sum(best),
            max(rank.values()), sum(rank.values()))


def release_plan(kibo: Sequence[BoxKibo], policy: ReleasePolicy, families: Iterable[int] = (), reads: int = READS,
                 only: Optional[Iterable[Tuple[int, int, int]]] = None,
                 specials: Optional[Dict[int, int]] = None, marked: bool = True,
                 caught: Iterable[Tuple[int, int, int]] = ()) -> ReleasePlan:
    """
    Args:
        kibo: every kibo of the box, the counts of a species rest on all of them
        policy:
        families: species ids (whole evolution lines) that goals still count on
        reads: reads with the same result a kibo needs; 1 for the list of the ones to read a second time
        only: slots that were looked at again in this run, every other kibo stays
        specials: special kibo the player got by the record, see specials_unseen()
        marked: False for the list of the ones to look at, see protected()
        caught: slots of kibo of Lv.20 and more that stand as they were caught, or that may for the list to look at

    Returns:
        ReleasePlan: at most policy.per_run kibo, the worst first
    """
    plan = ReleasePlan()
    if policy.mode == OFF:
        return plan
    families, caught = frozenset(families), frozenset(caught)
    only = None if only is None else frozenset(only)
    ceiling = grade_rank(policy.grade_ceiling)
    keep = max(policy.keep_count, 1)
    unseen = specials_unseen(kibo, specials or {})
    able = []
    for k in kibo:
        reason = protected(k, families, reads, policy.keep_partners, marked, caught=k.slot in caught)
        if not reason and k.species_id in unseen:
            reason = '得到过这种的特殊奇波，盘点里没有全部认出来'
        if not reason and only is not None and k.slot not in only:
            reason = '这次没有复核'
        if not reason and k.species_id in policy.keep_species:
            reason = '保留的种类'
        if not reason and max((grade_rank(k.stats.get(key, '')) for key in STAT_ATTR), default=0) > ceiling:
            reason = f'有高于 {policy.grade_ceiling} 的评级'
        if not reason and policy.keep_purple and any(g.rarity >= FACTOR_PURPLE for g in parse_kibo_genes(k.genes)):
            reason = '有紫色因子'
        if reason:
            plan.stay[k.slot] = reason
        else:
            able.append(k)
    # What stays of a species for other reasons may be worse, so only its equals and better ones count for a kibo that
    # goes. The worst go first: those that count for one count for all before it
    known = {k.slot: (k.species_id, worth(k)) for k in kibo if not k.unread}
    able.sort(key=lambda k: (worth(k), k.score, k.slot))
    for k in able:
        better = sum(species == k.species_id and value >= worth(k)
                     for slot, (species, value) in known.items() if slot != k.slot)
        if better < keep:
            plan.stay[k.slot] = f'该种类最好的 {keep} 只'
        elif len(plan.go) >= policy.per_run:
            plan.stay[k.slot] = '超过每次上限'
        else:
            plan.go.append(k)
            known.pop(k.slot, None)
    return plan


def partners_compared(kibo: Sequence[BoxKibo], policy: ReleasePolicy, families: Iterable[int] = (),
                      specials: Optional[Dict[int, int]] = None,
                      caught: Iterable[Tuple[int, int, int]] = ()) -> Dict[str, int]:
    """How many kibo either choice for the training partners would let go by the record, in as many runs as it takes"""
    policy = replace(policy, mode=ALWAYS, per_run=max(len(kibo), 1))
    return {partners: len(release_plan(kibo, replace(policy, keep_partners=partners), families, reads=1,
                                       specials=specials, marked=False, caught=caught).go)
            for partners in (PARTNERS_ALL, PARTNERS_PLANNED)}


def release_page(kibo: Sequence[BoxKibo], most: int = PAGE_MOST) -> List[BoxKibo]:
    """
    The next kibo for one page 放生确认, by house: the selection holds while the houses are turned (live 12-25). The
    page shows a picture and the score of each, so no score is on it twice.
    """
    page = []
    for k in sorted(kibo, key=lambda k: k.slot):
        if len(page) < min(most, PAGE_MOST) and all(k.score != other.score for other in page):
            page.append(k)
    return page
