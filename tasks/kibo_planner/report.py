"""
Dashboard values and console summary formatting for KiboPlanner (`奇波捕捉养成规划`).
"""
from typing import Dict, List, Optional

from tasks.kibo.keywords import KiboSpecies
from tasks.planner.model import key_item

from . import catalog
from .bill import card_stock_by_tier
from .model import KiboGoal, KiboPlan

GOAL_DASHBOARD_GROUPS = ('KiboPlanGoal1', 'KiboPlanGoal2', 'KiboPlanGoal3')
TIER_CN = {'basic': '普通卡', 'blue': '蓝卡', 'boss': 'Boss卡'}


def _percent(have: int, need: int) -> int:
    if need <= 0:
        return 100
    return min(100, max(0, int(100 * have / need)))


def _goal_progress(goal: KiboGoal, stock: Dict[tuple, int]) -> int:
    if not goal.needs:
        return _percent(goal.done_count, max(goal.target_count, 1))
    # Weighted completion capped per resource so surplus EXP does not mask missing StarSoul Echoes
    shares = []
    for item_key_t, need in goal.needs.items():
        if need > 0:
            shares.append(min(stock.get(item_key_t, 0), need) / need)
    return min(100, int(100 * sum(shares) / len(shares))) if shares else 100


def _goal_eta(goal: KiboGoal) -> str:
    prefix = f'{goal.owner}·{goal.species_name}' if goal.owner else goal.species_name
    if goal.kind == 'factor_farm':
        is_boss = goal.route_source == 'boss_only' or (goal.routes and goal.routes[0].kind == 'boss')
        route_tag = 'Boss' if is_boss else '捕捉'
        return f'{goal.species_name} {route_tag} {goal.done_count}/{goal.target_count}'
    if goal.kind == 'codex':
        return f'图鉴·{goal.species_name}'
    if goal.target_level:
        return f'{prefix} Lv{goal.target_level}'
    return f'{prefix} x{goal.target_count}'


def _overall_progress(plan: KiboPlan) -> int:
    if not plan.goals:
        return 0
    if plan.rows:
        return _percent(plan.total_have(), plan.total_need())
    done = sum(min(g.done_count, g.target_count) for g in plan.goals)
    total = sum(max(g.target_count, 1) for g in plan.goals)
    return _percent(done, total)


def _next_action_text(plan: KiboPlan) -> str:
    if not plan.goals:
        return '暂无目标'
    short_rows = [r for r in plan.rows if r.short > 0]
    if short_rows:
        top = short_rows[0]
        name = catalog.item_display_name(top.item)
        src = '商店可购' if any(s.startswith('shop:') for s in top.sources) else '待收集'
        return f'{name} 缺{top.short} ({src})'
    top_goal = next((g for g in plan.goals if g.remaining > 0), plan.goals[0])
    if top_goal.routes and top_goal.routes[0].kind == 'boss':
        return f'捕捉Boss {top_goal.species_name} x{top_goal.remaining}'
    return f'进行 {top_goal.species_name} ({top_goal.owner})'


def dashboard_values(
    plan: KiboPlan,
    card_counts: Optional[Dict[int, int]] = None,
) -> Dict[str, dict]:
    """
    Compute Dashboard widget fields for `KiboPlanOverall`, `KiboPlanGoal1..3`,
    `KiboPlanCards`, and `KiboPlanAction` (all inherit `DashboardPlanner`).
    """
    overall_prog = _overall_progress(plan)
    short_cnt = len(plan.shortfall())
    if not plan.goals:
        overall_eta = '未配置奇波目标'
    elif short_cnt == 0:
        overall_eta = f'{len(plan.goals)}目标 材料就绪'
    else:
        overall_eta = f'{len(plan.goals)}目标 缺口{short_cnt}项'

    out: Dict[str, dict] = {
        'KiboPlanOverall': {
            'Progress': overall_prog,
            'Eta': overall_eta,
        }
    }

    for idx, group in enumerate(GOAL_DASHBOARD_GROUPS):
        if idx >= len(plan.goals):
            out[group] = {'Progress': 0, 'Eta': '', 'Value': 0, 'Total': 0}
            continue
        goal = plan.goals[idx]
        prog = _goal_progress(goal, plan.stock)
        if goal.kind in ('codex', 'factor_farm'):
            val, tot = goal.done_count, goal.target_count
        else:
            val, tot = goal.current_level or goal.done_count, goal.target_level or goal.target_count
        out[group] = {
            'Progress': prog,
            'Eta': _goal_eta(goal),
            'Value': val,
            'Total': tot,
        }

    # Card floor summary: pick tier with largest shortfall, else total floor vs net owned
    _raw_cards, net_cards = card_stock_by_tier(
        card_counts, reserve=int(plan.farm_hints.get('card_reserve', 0))
    )
    if plan.card_floors:
        ranked_tiers = sorted(
            plan.card_floors.items(),
            key=lambda kv: (kv[1] - net_cards.get(kv[0], 0), kv[1]),
            reverse=True,
        )
        focus_tier, focus_floor = ranked_tiers[0]
        focus_have = net_cards.get(focus_tier, 0)
        card_eta = f'{TIER_CN.get(focus_tier, focus_tier)} {focus_have}/{focus_floor}'
        total_floor = sum(plan.card_floors.values())
        total_have = sum(min(net_cards.get(t, 0), f) for t, f in plan.card_floors.items())
        out['KiboPlanCards'] = {
            'Progress': _percent(total_have, total_floor),
            'Eta': card_eta,
            'Value': total_have,
            'Total': total_floor,
        }
    else:
        out['KiboPlanCards'] = {
            'Progress': 100 if plan.goals else 0,
            'Eta': '星结卡充足' if plan.goals else '',
            'Value': sum(net_cards.values()),
            'Total': sum(net_cards.values()),
        }

    done_goals = sum(1 for g in plan.goals if g.remaining == 0)
    out['KiboPlanAction'] = {
        'Progress': overall_prog,
        'Eta': _next_action_text(plan),
        'Value': done_goals,
        'Total': len(plan.goals),
    }
    return out


def format_summary_lines(plan: KiboPlan) -> List[str]:
    lines = [
        f'Mode={plan.mode} PlayerLv={plan.player_level} Cap={plan.level_cap} Goals={len(plan.goals)}'
    ]
    for goal in plan.goals:
        route_str = goal.routes[0].kind if goal.routes else 'none'
        lines.append(
            f'  [{goal.goal_id}] {goal.kind} {goal.species_name}({goal.species_id}) '
            f'done={goal.done_count}/{goal.target_count} route={route_str} '
            f'card={goal.card_tier}:{goal.cards_needed}'
        )
    for row in plan.rows[:10]:
        name = catalog.item_display_name(row.item)
        lines.append(
            f'  {name}: {row.have}/{row.need} short={row.short} src={",".join(row.sources)}'
        )
    for row in plan.echoes:
        reach = ''
        if row['stage']:
            species = KiboSpecies.instances.get(row['species_ids'][-1])
            reach = '，源脉能点到 ' + catalog.starsoul_place(species, row['stage'], row['node'])
        lines.append(f'  {row["owner"]} {row["name"]}：「{catalog.item_display_name(key_item(row["item"]))}」'
                     f'有 {row["have"]}，还要 {row["need"]}，缺 {row["short"]}{reach}')
    if plan.card_floors:
        lines.append(f'  CardFloors: {plan.card_floors}')
    if plan.shop_wants:
        lines.append(
            '  ShopWants: '
            + ', '.join(f'{catalog.item_display_name(("common_item", k))}x{v}' for k, v in plan.shop_wants.items())
        )
    for warn in plan.warnings:
        lines.append(f'  WARN: {warn}')
    return lines
