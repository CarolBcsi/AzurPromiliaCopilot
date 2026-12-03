"""
Decisions of the Grow task, from the game data (tasks/grow/keywords) and what the screen shows.
No device here: the task reads the screen, these functions say what to do with it.
"""
import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from tasks.grow.keywords import ExpItem, GrowLine


@dataclass
class Member:
    """A character, kibo or 灵子 that can be levelled, as read on the screen"""
    line: GrowLine
    level: int
    # Experience in the current level, e.g. 348 of "348/2200"
    exp: int
    # Highest level it can reach now (rank cap and 星识等级)
    cap: int
    # Where it is on the screen or in the list, whatever the reader needs to go back to it
    index: int = 0
    # A commission team member (or the kibo / 灵子 of one)
    team: bool = False

    @property
    def capped(self) -> bool:
        return self.level >= self.cap

    @property
    def exp_to_next(self) -> int:
        if self.capped:
            return 0
        return self.line.exp_to(self.level, self.exp, self.level + 1)

    def exp_to(self, target) -> int:
        return self.line.exp_to(self.level, self.exp, min(target, self.cap))


def spendable(stock, reserve):
    """
    Args:
        stock (dict[ExpItem, int]): Owned count of each item
        reserve (int): Count of each item to keep

    Returns:
        dict[ExpItem, int]: Count of each item that may be used
    """
    return {item: max(count - reserve, 0) for item, count in stock.items()}


def exp_plan(need, available):
    """
    Items to give for `need` experience.

    The plan with the least exp over `need` wins (past the level cap it is lost, below it it is spent before it is
    needed); among those, the one with the fewest items (fewer taps, the small items stay for the next fine fill).
    With not enough items, everything available is given.

    Args:
        need (int): Experience to reach the target
        available (dict[ExpItem, int]): Items that may be used

    Returns:
        dict[ExpItem, int]: Count of each item to give, items with 0 left out
    """
    items = sorted((i for i, n in available.items() if n > 0), key=lambda i: -i.exp)
    if need <= 0 or not items:
        return {}
    total = sum(i.exp * available[i] for i in items)
    if total <= need:
        return {i: available[i] for i in items}
    # Bounded knapsack on the grid of the common divisor of the item exp (100 in the game data)
    unit = math.gcd(*(i.exp for i in items))
    goal = -(-need // unit)
    limit = goal + items[0].exp // unit
    # best[x] = (items used, plan) reaching exactly x units, x up to `limit`
    best: List[Optional[Tuple[int, Tuple[int, ...]]]] = [None] * (limit + 1)
    best[0] = (0, tuple(0 for _ in items))
    for k, item in enumerate(items):
        step = item.exp // unit
        nxt = list(best)
        for x in range(limit + 1):
            if best[x] is None:
                continue
            used, plan = best[x]
            for n in range(1, available[item] + 1):
                y = x + step * n
                if y > limit:
                    break
                candidate = (used + n, plan[:k] + (plan[k] + n,) + plan[k + 1:])
                if nxt[y] is None or candidate[0] < nxt[y][0]:
                    nxt[y] = candidate
        best = nxt
    for x in range(goal, limit + 1):
        if best[x] is not None:
            return {item: n for item, n in zip(items, best[x][1]) if n}
    return {i: available[i] for i in items}


def plan_exp(plan) -> int:
    return sum(item.exp * n for item, n in plan.items())


def team_target(levels, recommended=0, target=0):
    """
    Level the commission team is raised to.

    Args:
        levels (list[int]): Levels of the team members
        recommended (int): Highest recommended level of the content the config runs
        target (int): Level set by the user, 0 for automatic

    Returns:
        int:
    """
    if target > 0:
        return target
    return max(list(levels) + [recommended])


def cheapest_level_up(members, available):
    """
    The member whose next level costs the least, team members first when they can level at all.

    Args:
        members (list[Member]):
        available (dict[ExpItem, int]): Items that may be used

    Returns:
        tuple[Member, dict[ExpItem, int]] | None: The member and the items to give, None if none can level up
    """
    total = sum(i.exp * n for i, n in available.items())
    choices = [m for m in members if not m.capped and 0 < m.exp_to_next <= total]
    if not choices:
        return None
    team = [m for m in choices if m.team]
    pick = min(team or choices, key=lambda m: (m.exp_to_next, m.index))
    return pick, exp_plan(pick.exp_to_next, available)


def stock_exp(stock) -> int:
    """Experience in a stock of items"""
    return sum(item.exp * n for item, n in stock.items())


def items_of(target) -> Dict[ExpItem, int]:
    """An empty stock of the experience items of a target ('hero_soul' or 'kibo')"""
    return {item: 0 for item in ExpItem.of(target)}
