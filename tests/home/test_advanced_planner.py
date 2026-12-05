"""Tests for the Home Advanced Economy Brain (tasks/home/advanced_planner.py)."""
from __future__ import annotations

import math

from tasks.home.advanced_planner import (
    all_dna_trees,
    all_exchange_events,
    all_exchange_items,
    all_technologies,
    all_totems,
    all_wild_stations,
    core_material_reserves,
    load_advanced_data,
    plan_dna_tree,
    plan_exchange_arbitrage,
    plan_tech_tree,
    plan_totem_upgrades,
    plan_wild_stations,
)


def test_distilled_dataset_counts():
    data = load_advanced_data()
    counts = data['meta']['counts']
    assert counts['technologies'] == 99
    assert counts['dna_trees'] == 15
    assert counts['wild_stations'] == 36
    assert counts['totems'] == 150
    assert counts['exchange_items'] == 404
    assert counts['exchange_events'] == 7
    assert len(all_technologies()) == 99
    assert len(all_dna_trees()) == 15
    assert len(all_wild_stations()) == 36
    assert len(all_totems()) == 150
    assert len(all_exchange_items()) == 404
    assert len(all_exchange_events()) == 7


def test_plan_tech_tree_topological_order_all_99():
    plan = plan_tech_tree(unlocked_ids=[], inventory=None, home_level=60)
    assert len(plan) == 99

    seen_types: set[int] = set()
    for item in plan:
        for pre in item.node.pre_types:
            assert pre in seen_types, f'Tech {item.node.id} scheduled before prerequisite {pre}'
        seen_types.add(item.node.type)
        assert item.level_met
        assert item.affordable


def test_plan_tech_tree_respects_level_category_and_budget():
    # Low level restricts higher-tier techs
    lv10 = plan_tech_tree(unlocked_ids=[], inventory={201: 2, 202: 1, 204: 0}, home_level=10)
    assert len(lv10) > 0
    assert all(item.node.player_level <= 10 for item in lv10)
    assert all(item.node.home_level <= 10 for item in lv10)

    # Category 1 (工业) budget: root 1000201 costs 0 pts, plus 2 paid nodes = 3 affordable
    cat1 = plan_tech_tree(unlocked_ids=[], inventory={('currency', 201): 2}, home_level=15, category=1)
    assert all(item.node.category == 1 for item in cat1)
    affordable_paid = [item for item in cat1 if item.affordable and item.cost_points > 0]
    assert sum(item.cost_points for item in affordable_paid) == 2

    # Already-unlocked nodes (by tech id or type id) are excluded
    unlocked = [1000201, 11005]
    after = plan_tech_tree(unlocked_ids=unlocked, inventory=None, home_level=15, category=1)
    returned_ids = {item.node.id for item in after}
    assert 1000201 not in returned_ids
    assert 1100501 not in returned_ids
    # Dependent of 11005 (1101001) must still be reachable
    assert 1101001 in returned_ids


def test_plan_tech_tree_roi_priorities():
    # With roots unlocked, production unlocks & harvest yield outrank stamina-only buffs
    roots = [1000201, 2000101, 3000101]
    plan = plan_tech_tree(unlocked_ids=roots, inventory=None, home_level=60)
    by_id = {item.node.id: item for item in plan}
    # 基础工业I (production unlock) vs 采矿减耗I (stamina_efficiency)
    assert by_id[1100501].intrinsic_score > by_id[1010201].intrinsic_score
    # 土壤活性化II (harvest_yield) vs 采矿减耗I (stamina_efficiency)
    assert by_id[2007501].intrinsic_score > by_id[1010201].intrinsic_score
    # 作坊丰产I (all collection stations) vs 采矿减耗I (stamina_efficiency)
    assert by_id[1002501].intrinsic_score > by_id[1010201].intrinsic_score


def test_plan_dna_tree_ordering_and_inventory():
    plan = plan_dna_tree(unlocked_ids=[], inventory={310970: 3})
    assert len(plan) == 15

    # Every node appears strictly after its prev_id star tier
    seen: set[int] = set()
    for item in plan:
        if item.node.prev_id:
            assert item.node.prev_id in seen
        seen.add(item.node.id)

    # First recommended tree must be 1-star 因子果树 (id=83, tree_type=1)
    assert plan[0].node.id == 83
    assert plan[0].node.family == '因子果树'
    assert plan[0].node.star == 1
    assert plan[0].has_seed is True
    assert plan[0].seed_count == 3

    # Partial unlock skips already-unlocked nodes while unlocking next star tier
    partial = plan_dna_tree(unlocked_ids={83, 84}, inventory={})
    assert len(partial) == 13
    assert partial[0].node.id == 85


def test_plan_exchange_arbitrage_surge_and_core_reserve_protection():
    # Event 20001 surges tags 119 (金麦), 128 (金沙南瓜), 114 (矿)
    # 9003501 = 普通秋日田园派 (tags 119|128, non-core dish)
    # 303000  = 风铜矿 (tag 114, core building/craft material!)
    # 300000  = 软木 (tag 116, core building material, NOT surging in 20001)
    core_floors = core_material_reserves()
    assert 300000 in core_floors and core_floors[300000] > 0
    assert 303000 in core_floors and core_floors[303000] > 0

    copper_floor = core_floors[303000]
    inventory = {
        9003501: 12,
        303000: copper_floor + 15,
        300000: core_floors[300000] - 1,  # below core floor -> must NEVER be sold
        9004501: 50,  # tag 999 -> not surging
    }
    reserve_map = {
        9003501: 2,  # caller reserve
    }

    recs = plan_exchange_arbitrage([20001], inventory, reserve_map)
    by_item = {r.item.item_id: r for r in recs}

    # Non-surging item 9004501 and below-floor core item 300000 are excluded
    assert 9004501 not in by_item
    assert 300000 not in by_item

    # Multi-tag surging dish 9003501 sells exactly 12 - 2 = 10 at +30% surge price
    pie = by_item[9003501]
    assert pie.is_surge is True
    assert set(pie.matched_tags) == {119, 128}
    assert pie.sell_qty == 10
    assert pie.reserved == 2
    assert pie.effective_price > pie.base_price
    assert pie.surge_bonus_coins > 0

    # Core material 303000 (风铜矿) keeps its full core reserve floor even though omitted from reserve_map!
    copper = by_item[303000]
    assert copper.core_protected is True
    assert copper.reserved == copper_floor
    assert copper.sell_qty == 15

    # Even during event 10001 (tags 114|115|116 -> 木/石/矿), core wood below floor is NEVER liquidated
    recs_wood = plan_exchange_arbitrage([10001], {300000: core_floors[300000]}, {})
    assert all(r.item.item_id != 300000 for r in recs_wood)

    # Caller reserve higher than core floor wins
    recs_high = plan_exchange_arbitrage(
        [20001],
        {303000: copper_floor + 50},
        {('common_item', 303000): copper_floor + 40},
    )
    assert len(recs_high) == 1
    assert recs_high[0].sell_qty == 10


def test_plan_wild_stations_planes_coordinates_and_routing():
    all_plan = plan_wild_stations(unlocked_stations={1, 2, 5})
    assert len(all_plan) == 36
    assert sum(1 for s in all_plan if s.unlocked) == 3
    for item in all_plan:
        assert item.station.plane in (100000, 101000)
        assert len(item.station.position) == 3
        assert all(math.isfinite(v) for v in item.station.position)

    p100 = plan_wild_stations(unlocked_stations={1, 2, 3}, plane=100000)
    p101 = plan_wild_stations(unlocked_stations=set(), plane=101000)
    assert len(p100) == 19
    assert len(p101) == 17

    # Unlocked-only + origin nearest-neighbor check
    origin = (-222.0, -629.0)  # right next to station 1 (-222.25, -629.21)
    routed = plan_wild_stations(unlocked_stations={1, 2, 5}, plane=100000, origin=origin, unlocked_only=True)
    assert [r.station.id for r in routed] == [1, 2, 5]
    assert routed[0].leg_distance < 2.0

    # Collection type filter
    mines = plan_wild_stations(unlocked_stations=set(), collection_type='采矿场')
    assert len(mines) == 7
    assert all(m.station.collection_type_name == '采矿场' for m in mines)


def test_plan_totem_upgrades():
    recs = plan_totem_upgrades(current_levels={140001: 1}, inventory={103: 15000}, preferred_stat_ids=[52])
    assert len(recs) == 10
    fire = next(r for r in recs if r.node.build_id == 140001)
    assert fire.node.lv == 2
    assert fire.coin_cost == 20000
    assert fire.affordable is False
    hp_totem = next(r for r in recs if r.node.build_id == 140010)
    assert hp_totem.node.lv == 1
    assert hp_totem.affordable is True
