"""Tests for Day-1 Fishing & Rogue future-mode hooks (tasks/future/hooks.py)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tasks.future.hooks import (
    FishingQTEController,
    FishingState,
    RogueArtifact,
    RogueGraphNode,
    RogueNodeAdvisor,
    RogueNodeType,
    RoguePhase,
    RogueRelic,
    RogueRunState,
    all_fish_group_pools,
    all_fishing_qte_profiles,
    check_future_tables_ready,
    load_future_hooks_data,
)


def test_distilled_fishing_data_counts_and_profiles():
    data = load_future_hooks_data()
    assert data['meta']['counts']['fish_qte'] == 90
    assert data['meta']['counts']['fish_groups'] == 77
    assert data['meta']['counts']['fish_event_groups'] == 76

    profiles = all_fishing_qte_profiles()
    assert len(profiles) == 10
    assert sum(p.step_count for p in profiles.values()) == 90

    # Profile 101 is easy (disappear=1500ms), 301..303 are tighter
    p101 = profiles[101]
    assert p101.step_count == 9
    assert p101.difficulty_tier == 'easy'
    assert p101.total_duration_ms > 0
    for step in p101.steps:
        px, py = step.screen_point(1280, 720)
        assert 0 <= px < 1280
        assert 0 <= py < 720

    # Fish pools probabilities sum to 1.0
    pools = all_fish_group_pools()
    assert len(pools) == 11
    assert sum(len(p.entries) for p in pools.values()) == 77
    for pool in pools.values():
        probs = pool.probabilities()
        assert abs(sum(probs.values()) - 1.0) < 1e-4


def test_fishing_qte_controller_catch_and_escape_lifecycle():
    ctrl = FishingQTEController()
    assert ctrl.state == FishingState.IDLE
    assert ctrl.cast() == FishingState.CASTING
    assert ctrl.on_bobber_settled() == FishingState.WAITING_BITE
    assert ctrl.on_bite() == FishingState.HOOKED

    profile = ctrl.start_qte(101, fish_strength=2, max_errors=2, rod_strength=1)
    assert ctrl.state == FishingState.QTE_ACTIVE

    schedule = ctrl.build_tap_schedule()
    assert len(schedule) == profile.step_count
    first_tap = ctrl.next_scheduled_tap(0)
    assert first_tap is not None and first_tap.step_order == 1

    # Hit step 1 cleanly in sweet spot -> perfect, strength 2 -> 1
    r1 = ctrl.evaluate_hit(1, elapsed_ms=750, hit_xy=first_tap.screen_xy)
    assert r1.outcome == 'perfect'
    assert r1.remaining_strength == 1
    assert r1.state == FishingState.QTE_ACTIVE

    # Hit step 2 -> strength 1 -> 0 -> CAUGHT
    second_tap = ctrl.next_scheduled_tap(first_tap.optimal_tap_ms)
    assert second_tap is not None and second_tap.step_order == 2
    r2 = ctrl.evaluate_hit(2, elapsed_ms=200, hit_xy=second_tap.screen_xy)
    assert r2.outcome == 'good'
    assert r2.remaining_strength == 0
    assert r2.state == FishingState.CAUGHT

    # Escape lifecycle when errors reach max_errors
    ctrl.reset()
    ctrl.start_qte(101, fish_strength=3, max_errors=2)
    m1 = ctrl.evaluate_hit(1, elapsed_ms=9999)  # expired
    assert m1.outcome == 'miss' and m1.state == FishingState.QTE_ACTIVE
    m2 = ctrl.evaluate_hit(2, elapsed_ms=500, hit_xy=(0, 0), tolerance_px=10.0)  # off target
    assert m2.outcome == 'miss' and m2.state == FishingState.ESCAPED


def test_rogue_run_state_and_node_advisor():
    nodes = {
        1: RogueGraphNode(node_index=1, node_id=101, node_type=RogueNodeType.COMBAT, next_nodes=(2, 3, 4)),
        2: RogueGraphNode(node_index=2, node_id=102, node_type=RogueNodeType.ELITE, pre_nodes=(1,), next_nodes=(5,)),
        3: RogueGraphNode(node_index=3, node_id=103, node_type=RogueNodeType.REST, pre_nodes=(1,), next_nodes=(5,)),
        4: RogueGraphNode(
            node_index=4, node_id=104, node_type=RogueNodeType.SHOP_RELIC, pre_nodes=(1,), next_nodes=(5,)
        ),
        5: RogueGraphNode(node_index=5, node_id=105, node_type=RogueNodeType.BOSS, pre_nodes=(2, 3, 4)),
    }
    state = RogueRunState(activity_id=1, difficulty=2, hp_ratio=0.95, currency=40, graph_nodes=nodes)
    assert state.transition(RoguePhase.SELECT_DIFFICULTY) == RoguePhase.SELECT_DIFFICULTY
    assert state.transition(RoguePhase.NAVIGATING_GRAPH) == RoguePhase.NAVIGATING_GRAPH

    # Invalid jump directly to COMPLETED from LOBBY raises
    fresh = RogueRunState()
    with pytest.raises(ValueError):
        fresh.transition(RoguePhase.COMPLETED)

    # Start at root node 1
    assert [n.node_index for n in state.available_next_nodes()] == [1]
    state.advance_to_node(1)
    assert state.phase == RoguePhase.IN_COMBAT
    state.transition(RoguePhase.NAVIGATING_GRAPH)

    advisor = RogueNodeAdvisor()
    # Healthy + low currency -> prefers ELITE (node 2) over REST (3) or SHOP (4)
    recs_healthy = advisor.recommend_next_node(state)
    assert recs_healthy[0].node.node_index == 2

    # Low HP -> strongly prioritizes REST (node 3) and avoids ELITE (node 2)
    state.hp_ratio = 0.30
    recs_low_hp = advisor.recommend_next_node(state)
    assert recs_low_hp[0].node.node_index == 3
    assert recs_low_hp[-1].node.node_index == 2

    # High currency + healthy -> SHOP becomes competitive
    state.hp_ratio = 0.90
    state.currency = 300
    recs_rich = advisor.recommend_next_node(state)
    shop_rec = next(r for r in recs_rich if r.node.node_index == 4)
    assert shop_rec.score >= 95.0

    # Advancing to unreachable node (5 directly from 1) raises
    with pytest.raises(ValueError):
        state.advance_to_node(5)


def test_rogue_advisor_relic_draft_synergy_and_upgrades():
    state = RogueRunState(
        currency=150,
        preferred_sect=3,
        relics=[RogueRelic(id=1001, carp_id=10, name='火羽Lv1', level=1, sect=3, quality=2)],
        artifacts=[RogueArtifact(id=501, name='烈焰圣器', quality=3, need_carp_type=7, need_carp_num=2)],
    )
    choices = [
        RogueRelic(id=2001, carp_id=20, name='普通圣物', level=1, sect=1, quality=1, cost=50),
        RogueRelic(id=1002, carp_id=10, name='火羽Lv2', level=2, sect=3, quality=2, cost=80),
        RogueRelic(id=3001, carp_id=30, name='太贵圣物', level=1, sect=3, quality=3, cost=500),
    ]
    advisor = RogueNodeAdvisor()
    ranked = advisor.recommend_relic(state, choices)
    # Upgrade + matching sect + affordable wins cleanly over unaffordable epic or off-sect common
    assert ranked[0].relic.id == 1002
    assert 'upgrade' in ranked[0].reason
    assert 'sect 3' in ranked[0].reason


def test_check_future_tables_ready_dormant_vs_day1_live(tmp_path: Path):
    # Dormant tables (0 rows in fish/fish_pond/rogue_graph/rogue_carp)
    for name in ('fish', 'fish_pond', 'fish_qte', 'fish_group', 'rogue_graph', 'rogue_carp'):
        rows = [{'id': 1}] if name in ('fish_qte', 'fish_group') else []
        (tmp_path / f'{name}.json').write_text(json.dumps({'rows': rows}), encoding='utf-8')
    dormant = check_future_tables_ready(tmp_path)
    assert dormant.fishing_ready is False
    assert dormant.rogue_ready is False

    # Flip Day-1 live rows on
    for name in ('fish', 'fish_pond', 'rogue_graph', 'rogue_carp'):
        (tmp_path / f'{name}.json').write_text(json.dumps({'rows': [{'id': 1}]}), encoding='utf-8')
    live = check_future_tables_ready(tmp_path)
    assert live.fishing_ready is True
    assert live.rogue_ready is True
