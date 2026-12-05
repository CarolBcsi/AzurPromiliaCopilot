from types import SimpleNamespace

from tasks.kibo_planner.grow_executor import (
    CraftingReserves,
    KiboState,
    default_gold_genes,
    evaluate_mutation_result,
    plan_kibo_grow_actions,
)
from tasks.planner.model import UNI


class TestKiboGrowExecutionPlanner:
    def test_ordered_actions_evolve_starsoul_talent_train(self):
        # 幻蝶 (500045) -> 森彩灵蝶 (500185): needs Lv.60 + 499002 x1
        # StarSoul template 2100, echo 2200008, potential fruits 1700001..1700006, supply 1760000
        state = KiboState(
            species_id=500045,
            level=60,
            starsoul_node=0,
            potential_level=1,
            talent_levels={},
            target_species_id=500185,
            target_starsoul_node=2,
            target_talent_level=3,
            train_attempts=2,
            recommend_train=True,
        )
        inventory = {
            UNI: 250_000,
            ('common_item', 499002): 2,
            ('common_item', 2200008): 5,
            ('common_item', 1720001): 50,
            ('common_item', 1700001): 10,
            ('common_item', 1700002): 10,
            ('common_item', 1700003): 10,
            ('common_item', 1700004): 10,
            ('common_item', 1700005): 10,
            ('common_item', 1700006): 10,
            ('common_item', 1760000): 2000,
        }
        reserves = CraftingReserves(
            uni_reserve=100_000,
            item_reserves={499002: 1, 1760000: 500},
        )
        plan = plan_kibo_grow_actions(state, inventory, reserves)

        assert plan.final_species_id == 500185
        kinds = plan.action_kinds
        assert kinds[0] == 'evolve_rank'
        assert 'upgrade_starsoul' in kinds
        assert 'upgrade_talent' in kinds
        assert 'train_potential' in kinds
        # Strictly ordered by priority: evolve_rank -> upgrade_starsoul -> upgrade_talent -> train_potential
        priorities = [a.priority for a in plan.actions]
        assert priorities == sorted(priorities)

        # Core crafting reserves are strictly preserved
        for key, floor_amt in plan.reserved_floor.items():
            assert plan.remaining_inventory.get(key, 0) >= floor_amt
        assert plan.remaining_inventory[('common_item', 499002)] == 1
        assert plan.remaining_inventory[UNI] >= 100_000
        assert plan.remaining_inventory[('common_item', 1760000)] >= 500

    def test_reserve_protection_blocks_spending_below_floor(self):
        state = KiboState(
            species_id=500045,
            level=60,
            starsoul_node=0,
            target_species_id=500185,
            target_starsoul_node=2,
            target_talent_level=1,
            train_attempts=1,
        )
        # Have 499002 x1 and UNI 100,000, but reserves protect all of them!
        inventory = {
            UNI: 100_000,
            ('common_item', 499002): 1,
            ('common_item', 1760000): 600,
        }
        reserves = CraftingReserves(
            uni_reserve=100_000,
            item_reserves={499002: 1, 1760000: 600},
        )
        plan = plan_kibo_grow_actions(state, inventory, reserves)

        assert plan.actions == []
        assert plan.final_species_id == 500045
        assert plan.remaining_inventory[UNI] == 100_000
        assert plan.remaining_inventory[('common_item', 499002)] == 1
        assert plan.remaining_inventory[('common_item', 1760000)] == 600
        assert any('reserve_protected' in b.blocked_reason for b in plan.blocked_actions)

    def test_level_gate_blocks_underleveled_evolution_and_starsoul(self):
        state = KiboState(
            species_id=500045,
            level=20,  # Needs Lv.60 to evolve to 500185
            starsoul_node=0,
            target_species_id=500185,
            target_starsoul_node=21,
            target_talent_level=1,
        )
        inventory = {
            UNI: 1_000_000,
            ('common_item', 499002): 5,
            ('common_item', 2200008): 30,
            ('common_item', 1720001): 200,
            ('common_item', 1720004): 200,
        }
        plan = plan_kibo_grow_actions(state, inventory, CraftingReserves(uni_reserve=100_000))
        assert plan.final_species_id == 500045
        evo_blocked = [a for a in plan.blocked_actions if a.kind == 'evolve_rank']
        assert len(evo_blocked) == 1
        assert 'level_required' in evo_blocked[0].blocked_reason

    def test_train_potential_probability_and_max_tier_stop(self):
        # Level 8 -> 9 on rarity 6 still has weight=1 (100% upgrade probability)
        state_lv8 = KiboState(
            species_id=500185,
            level=60,
            starsoul_node=21,
            potential_level=8,
            target_talent_level=1,
            train_attempts=1,
        )
        plan8 = plan_kibo_grow_actions(state_lv8, {('common_item', 1760000): 5000}, CraftingReserves(uni_reserve=0))
        assert len(plan8.actions) == 1
        assert plan8.actions[0].kind == 'train_potential'
        assert plan8.actions[0].expected_gain['upgrade_prob'] == 1.0

        # Max tier (Lv.9) has 0 upgrade probability -> cleanly blocked, zero wasted supply
        state_lv9 = KiboState(
            species_id=500185,
            level=60,
            starsoul_node=21,
            potential_level=9,
            target_talent_level=1,
            train_attempts=3,
        )
        plan9 = plan_kibo_grow_actions(state_lv9, {('common_item', 1760000): 5000}, CraftingReserves(uni_reserve=0))
        assert plan9.actions == []
        assert any(a.blocked_reason == 'already_max_potential_tier' for a in plan9.blocked_actions)


class TestSafeDnaMutationGuard:
    def test_blocks_overwriting_gold_gene(self):
        res = evaluate_mutation_result(
            before_genes=['勇敢·普通', '全能'],
            after_genes=['勇敢·普通', '奋发·优良'],
            target_genes=['超凡'],
            gold_genes=['全能'],
        )
        assert res.decision == 'block_overwrite'
        assert res.allow_auto_confirm is False
        assert res.blocked is True
        assert res.stop_mutation_loop is True
        assert '全能' in res.overwritten_gold_genes

    def test_auto_detects_gold_genes_when_none(self):
        # 533821 (全能) has rarity 6 >= 5
        assert 533821 in default_gold_genes()
        res = evaluate_mutation_result(
            before_genes=[533821, '勇敢·普通'],
            after_genes=['奋发·普通', '勇敢·普通'],
            target_genes=['超凡'],
            gold_genes=None,
        )
        assert res.allow_auto_confirm is False
        assert res.blocked is True
        assert '全能' in res.overwritten_gold_genes

    def test_blocks_overwriting_target_gene(self):
        res = evaluate_mutation_result(
            before_genes=['勇敢·普通', '无孔不入'],
            after_genes=['勇敢·普通', '奋发·优良'],
            target_genes=['无孔不入', '超凡'],
            gold_genes=[],
        )
        assert res.decision == 'block_overwrite'
        assert res.allow_auto_confirm is False
        assert '无孔不入' in res.overwritten_target_genes

    def test_target_gene_roll_triggers_immediate_onepush_notify(self, monkeypatch):
        sent = []

        def fake_notify(cfg, **kwargs):
            sent.append((cfg, kwargs))
            return True

        monkeypatch.setattr('module.notify.handle_notify', fake_notify)
        cfg = SimpleNamespace(
            config_name='apc',
            Error=SimpleNamespace(OnePushConfig='provider: bark\nkey: test_key'),
        )
        res = evaluate_mutation_result(
            before_genes=['勇敢·普通', '奋发·普通'],
            after_genes=['勇敢·普通', '全能'],
            target_genes=['全能', '超凡'],
            gold_genes=['全能', '超凡'],
            notify_config=cfg,
            kibo_name='森彩灵蝶',
        )
        assert res.decision == 'target_rolled'
        assert res.target_hit is True
        assert res.stop_mutation_loop is True
        assert res.allow_auto_confirm is True
        assert res.blocked is False
        assert res.notified is True
        assert res.rolled_target_genes == ('全能',)
        assert len(sent) == 1
        assert '全能' in sent[0][1]['title']
        assert '森彩灵蝶' in sent[0][1]['content']

    def test_target_roll_that_overwrites_gold_still_blocks_confirm_and_notifies(self, monkeypatch):
        sent = []
        monkeypatch.setattr('module.notify.handle_notify', lambda cfg, **kw: sent.append(kw) or True)

        res = evaluate_mutation_result(
            before_genes=['大力士', '勇敢·普通'],
            after_genes=['超凡', '勇敢·普通'],
            target_genes=['超凡'],
            gold_genes=['大力士', '超凡'],
            notify_config='provider: bark\nkey: abc',
            kibo_name='冰鳞龙',
        )
        # STRICT: never auto-confirm when a gold gene would be overwritten, even if target rolled!
        assert res.decision == 'block_overwrite'
        assert res.allow_auto_confirm is False
        assert res.blocked is True
        assert res.target_hit is True
        assert res.notified is True
        assert '大力士' in res.overwritten_gold_genes
        assert '超凡' in res.rolled_target_genes
        assert len(sent) == 1
        assert '禁止自动确认' in sent[0]['content']

    def test_safe_non_target_mutation_allows_confirm_without_alert(self, monkeypatch):
        called = []
        monkeypatch.setattr('module.notify.handle_notify', lambda *a, **kw: called.append(1) or True)

        res = evaluate_mutation_result(
            before_genes=['勇敢·普通', '全能'],
            after_genes=['勇敢·优良', '全能'],
            target_genes=['超凡'],
            gold_genes=['全能'],
            notify_config='provider: bark\nkey: abc',
        )
        assert res.decision == 'allow_confirm'
        assert res.allow_auto_confirm is True
        assert res.blocked is False
        assert res.notified is False
        assert res.grade_delta > 0
        assert not called
