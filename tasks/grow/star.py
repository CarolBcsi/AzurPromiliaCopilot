"""
星赐 of the team: the runes of the rank a character is at and, with Grow.TeamRankUp, 临阶 to the next one.

临阶 cannot be undone. It costs 尤尼 and, from VI on, a material only one boss of 往厄残影 gives, a few a week, so the
whole cost of the rank is in the log before anything is given for it, and the material the next 临阶 of a character
planned before this one needs is left for it.
"""
from alasio.logger import logger

from assets.grow.gear.asset import STAR_RANK_UP
from tasks.combat.keywords import CharacterKit
from tasks.grow.keywords import TalentRank
from tasks.planner.model import (
    UNI, CharacterState, StarState, bill_star, item_key, item_text, plan_load, plan_save)
from tasks.planner.particle import particle_amounts
from tasks.planner.scan import PlannerScan

# 临阶 goes up to XII
STAR_RANKS = 12


def rank_materials(name, rank):
    """
    Args:
        name (str): CharacterKit cn
        rank (int): The rank it is at

    Returns:
        dict[tuple, int]: Item -> amount the 临阶 out of the rank asks beside 尤尼, {} below VI
    """
    kit = CharacterKit.find_or_none(name)
    step = next((r for r in TalentRank.of(kit.id) if r.rank == rank), None) if kit is not None else None
    if step is None:
        return {}
    return {item_key(ref): ref[2] for ref in step.cost if item_key(ref) != UNI}


def rank_uni(name, rank):
    """
    Returns:
        int: 尤尼 the 临阶 out of the rank costs, 0 if not known
    """
    kit = CharacterKit.find_or_none(name)
    step = next((r for r in TalentRank.of(kit.id) if r.rank == rank), None) if kit is not None else None
    return sum(ref[2] for ref in step.cost if item_key(ref) == UNI) if step is not None else 0


def rank_held(plan, name):
    """
    Args:
        plan (Plan): The growth plan, its characters in the order they are served
        name (str): Who is to rise

    Returns:
        dict[tuple, int]: Item -> amount kept for the next 临阶 of the characters planned before it, of all of them if
            it is not planned
    """
    held = {}
    for state in plan.characters:
        if state.name == name:
            break
        if state.star is None:
            continue
        for item, amount in rank_materials(state.name, state.star.rank).items():
            held[item] = held.get(item, 0) + amount
    return held


def rank_blocked(plan, name, rank):
    """
    Args:
        plan (Plan | None):
        name (str):
        rank (int): The rank it is at

    Returns:
        str: Why the 临阶 out of the rank would take a boss material it may not have, '' if it may
    """
    needs = rank_materials(name, rank)
    if not needs:
        return ''
    if plan is None:
        return 'no growth plan (task Planner), the boss materials owned are not known'
    held = rank_held(plan, name)
    for item, amount in needs.items():
        have = plan.stock.get(item, 0)
        if have - amount < held.get(item, 0):
            return (f'{item_text(item)} {have} owned, {amount} needed, '
                    f'{held.get(item, 0)} kept for a character planned before it')
    return ''


class GrowStar(PlannerScan):
    def star_rank_cost(self, name, state, level, plan):
        """
        Log the whole cost of the rank: the runes not given yet and the 临阶, what is owned and what is left after it.

        Args:
            name (str): CharacterKit cn
            state (StarState): As the tab shows it
            level (int): Level of the character
            plan (Plan | None): Its stock, not older than the Planner's run of the day
        """
        bill = dict(bill_star(CharacterState(name=name, level=level, exp=0, star=state), level, one_rank=True))
        stock = dict(plan.stock) if plan is not None else {}
        for currency, amount in (particle_amounts(self.config) or {}).items():
            stock['currency', currency] = amount
        parts = []
        for item, amount in bill.items():
            have = stock.get(item)
            parts.append(f'{item_text(item)} {amount}' + (
                f' (owned {have}, left {have - amount})' if have is not None else ' (owned: not known)'))
        logger.attr('StarRankCost', f'{name} at {state.rank}: ' + (', '.join(parts) or 'nothing'))

    def star_raise(self, row, uni_reserve, rank_up=False, ranks=STAR_RANKS):
        """
        星赐 of a character as far as its runes, its level and the 尤尼 go: 一键赐予, and with `rank_up` 临阶 once the
        rank is full, the reward of the new rank, and again on the runes of that one.

        Args:
            row (int): Roster row of the character
            uni_reserve (int): 尤尼 kept
            rank_up (bool): Grow.TeamRankUp
            ranks (int): Stop after this many 临阶, the runes of the rank reached are then left

        Returns:
            int: 临阶 ranks gained

        Pages:
            in: Any
            out: page_character, tab 星赐
        """
        logger.hr(f'星赐: character {row}', level=3)
        if not rank_up:
            self.star_tab_enter(row)
            self.star_reward_claim()
            self.star_one_key(row, uni_reserve)
            return 0
        level, _, name, _, _ = self.character_detail(row)
        gained = 0
        self.star_tab_enter(row)
        self.star_reward_claim()
        while gained < ranks:
            plan = plan_load(self.config)
            state = self.star_peek()
            if state is None:
                logger.warning(f'临阶度 of {name} not read, only its runes are given')
            else:
                self.star_rank_cost(name, state, level, plan)
            self.star_one_key(row, uni_reserve)
            if state is None:
                break
            if not self.appear(STAR_RANK_UP):
                logger.info(f'{name} stays at 临阶度 {state.rank}: a rune, its level or 尤尼 is short')
                break
            blocked = rank_blocked(plan, name, state.rank)
            if blocked:
                logger.info(f'{name} stays at 临阶度 {state.rank}: {blocked}')
                break
            if not self.star_rank_up(row, uni_reserve, rank_uni(name, state.rank)):
                break
            gained += 1
            self.star_ranked(plan, name, state.rank)
            self.star_reward_claim()
        return gained

    def star_ranked(self, plan, name, rank):
        """
        Count a 临阶 into the saved plan: its boss material is gone and the character is at the next rank, for the
        characters after it and for a second run before the Planner reads the account again.
        """
        if plan is None:
            return
        for item, amount in rank_materials(name, rank).items():
            plan.stock[item] = max(plan.stock.get(item, 0) - amount, 0)
        for state in plan.characters:
            if state.name == name:
                state.star = StarState(rank=rank + 1, slotted=(False,) * 5)
        plan_save(self.config, plan)
