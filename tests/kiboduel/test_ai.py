import json
from pathlib import Path

from alasio.testing.screenshot import image

from module.base.button import ClickButton
from tasks.kiboduel.ai import (
    BattleState,
    DuelCard,
    FieldUnit,
    KiboDuelAI,
    RosterCandidate,
    SkillSlot,
    build_element_matrix,
    element_damage_multiplier,
    element_matchup_score,
    element_offense_bp,
    find_stages_by_spawner,
    get_duel_stage,
    load_duel_stages,
    load_event_duel_stages,
    plan_stage_roster,
    recommended_counter_elements,
)
from tasks.kiboduel.duel import duel_hp_ratios
from tasks.kiboduel.kiboduel import KiboDuel


class TestElementCounterMatrix:
    def test_matrix_reads_apc_kibo_restraint(self):
        kibo_m = build_element_matrix(use_kibo_restraint=True)
        char_m = build_element_matrix(use_kibo_restraint=False)

        # Fire (1) counters Wood (4) and Ice (5), weak to Earth (3) and Water (6)
        assert kibo_m[1][4] == 3300
        assert kibo_m[1][5] == 3300
        assert kibo_m[1][3] == -3300
        assert kibo_m[1][6] == -3300
        assert char_m[1][4] == 2500

        # Light (8) and Dark (9) mutually counter each other
        assert kibo_m[8][9] == 3300
        assert kibo_m[9][8] == 3300
        assert kibo_m[0][1] == 0

    def test_element_matchup_and_multiplier(self):
        # Water (6) vs Fire (1): +3300 offense, -3300 defense taken => +6600 net
        assert element_offense_bp((6,), (1,)) == 3300.0
        assert element_damage_multiplier((6,), (1,)) == 1.33
        assert element_matchup_score((6,), (1,)) == 6600.0
        assert element_matchup_score((1,), (6,)) == -6600.0
        assert element_matchup_score((8,), (9,)) == 0.0  # mutual advantage cancels net

    def test_stage_1001_recommended_elements_match_ingame(self):
        # Stage 1001 (燎焰): Fire + Thunder roster -> in-game prep shows 推荐属性: 地(3) 水(6)
        stage = get_duel_stage(1001)
        assert stage is not None
        assert stage.recommend_level == 20
        assert stage.world_spawner_id == 8004275
        rec = recommended_counter_elements(stage.enemy_species, top_k=2)
        assert [el for el, _ in rec] == [3, 6]


class TestStageCatalogAndRosterPlanner:
    def test_distilled_catalog_counts(self):
        stages = load_duel_stages()
        events = load_event_duel_stages()
        assert len(stages) == 232
        assert len(events) == 7
        assert all(ev.kibo_duel_id in stages for ev in events.values())
        assert any(s.id == 1001 for s in find_stages_by_spawner(8004275))

    def test_live_json_loader(self, tmp_path: Path):
        sample = {
            'texts': {'zh-CN': {'1': '测试关卡'}},
            'rows': [
                {
                    'id': 9901,
                    'recommendLevel': 35,
                    'enemy': '500083|500244',
                    'KiboNumber': 3,
                    'minimumKibo': 8,
                    'isAuto': True,
                    'autoCondition': '12100|1|3',
                    'duelMode': 1,
                    'type': 1,
                    'areaType': 1,
                    'areaLevel': 3,
                    'worldSpawnerId': 12345,
                    'levelName': '1',
                }
            ],
        }
        p = tmp_path / 'kibo_duel.json'
        p.write_text(json.dumps(sample), encoding='utf-8')
        loaded = load_duel_stages(p)
        assert loaded[9901].name == '测试关卡'
        assert loaded[9901].enemy_species == (500083, 500244)
        assert loaded[9901].recommend_level == 35

    def test_roster_planner_prefers_counter_elements_and_flags_underleveled(self):
        # Against stage 1001 (Fire + Thunder, Lv.20), Earth (3) and Water (6) beat Wood (4)
        candidates = [
            RosterCandidate(species_id=500001, level=25, elements=(3,), role='tank', name='EarthTank'),
            RosterCandidate(species_id=500002, level=25, elements=(6,), role='ranged', name='WaterDPS'),
            RosterCandidate(species_id=500003, level=25, elements=(3,), role='melee', name='EarthMelee'),
            RosterCandidate(species_id=500004, level=25, elements=(6,), role='healer', name='WaterHeal'),
            RosterCandidate(species_id=500005, level=25, elements=(4,), role='melee', name='WoodWeak'),
        ]
        plan = plan_stage_roster(1001, candidates, team_size=3)
        chosen_names = [c.name for c in plan.selected]
        assert 'WoodWeak' not in chosen_names
        assert plan.recommended_elements == (3, 6)
        assert not plan.should_forfeit

        # Severely underleveled squad triggers forfeit recommendation
        weak = [RosterCandidate(species_id=500001, level=1, elements=(3,), role='tank', name='Tiny')]
        weak_plan = plan_stage_roster(1001, weak, team_size=1, max_level_deficit=15)
        assert weak_plan.should_forfeit
        assert 'squad_underleveled' in weak_plan.reason


class TestKiboDuelAI:
    def test_picks_highest_advantage_card_and_lane(self):
        ai = KiboDuelAI(stage=get_duel_stage(1001))
        earth_tank = DuelCard(
            slot_index=0, species_id=500083, name='EarthTank', level=25,
            elements=(3,), cost=2, role='tank', ready=True, recommended=True,
        )
        wood_dps = DuelCard(
            slot_index=1, species_id=500001, name='WoodWeak', level=25,
            elements=(4,), cost=2, role='ranged', ready=True,
        )
        expensive = DuelCard(
            slot_index=2, species_id=500002, name='TooCostly', level=50,
            elements=(3,), cost=6, role='melee', ready=True,
        )
        state = BattleState(
            stage_id=1001,
            recommend_level=20,
            squad_avg_level=25.0,
            cost=3.0,
            deployed_count=0,
            max_deployed=3,
            hand=[wood_dps, earth_tank, expensive],
            enemies_on_field=[FieldUnit(species_id=500244, elements=(1,), lane='front', is_enemy=True)],
        )
        decision = ai.decide(state, now=100.0)
        assert decision.action == 'summon'
        assert decision.card.name == 'EarthTank'
        assert decision.lane == 'front'
        assert decision.target_point is not None

        # With frontline held, healer deploys to backline
        healer = DuelCard(
            slot_index=3, species_id=500004, name='Healer', level=25,
            elements=(6,), cost=2, role='healer', ready=True,
        )
        state2 = BattleState(
            stage_id=1001,
            recommend_level=20,
            squad_avg_level=25.0,
            cost=4.0,
            deployed_count=1,
            max_deployed=3,
            hand=[healer],
            allies_on_field=[FieldUnit(elements=(3,), lane='front', hp_ratio=0.5, is_enemy=False)],
            enemies_on_field=[FieldUnit(elements=(1,), lane='front', is_enemy=True)],
        )
        d2 = ai.decide(state2, now=101.0)
        assert d2.action == 'summon'
        assert d2.lane == 'back'

    def test_triggers_skill_off_cooldown_and_respects_cd(self):
        ai = KiboDuelAI()
        skill = SkillSlot(
            skill_id=19999901,
            slot_index=0,
            cooldown_sec=10.0,
            ready=True,
            priority=5,
            button=ClickButton((1095, 575, 1155, 635), name='SKILL_0'),
        )
        state = BattleState(recommend_level=20, squad_avg_level=25.0, cost=0.0, skills=[skill])
        d1 = ai.decide(state, now=50.0)
        assert d1.action == 'cast_skill'
        assert d1.skill.skill_id == 19999901

        ai.mark_skill_used(19999901, now=50.0)
        d2 = ai.decide(state, now=55.0)
        assert d2.action == 'wait'

        d3 = ai.decide(state, now=61.0)
        assert d3.action == 'cast_skill'

    def test_enables_auto_when_unlocked(self):
        ai = KiboDuelAI()
        state = BattleState(recommend_level=20, squad_avg_level=25.0, auto_unlocked=True, auto_enabled=False)
        d = ai.decide(state, now=10.0)
        assert d.action == 'enable_auto'

    def test_forfeit_fallback_on_power_gap_and_hp_collapse(self):
        ai = KiboDuelAI(max_level_deficit=15.0)
        # Level deficit >= 15 -> immediate forfeit fallback
        gap_state = BattleState(recommend_level=50, squad_avg_level=20.0)
        d_gap = ai.decide(gap_state, now=1.0)
        assert d_gap.action == 'forfeit'
        assert 'level_deficit' in d_gap.reason

        # Mid-battle HP collapse -> forfeit fallback
        collapse_state = BattleState(
            recommend_level=20,
            squad_avg_level=20.0,
            elapsed_sec=35.0,
            player_hp_ratio=0.15,
            enemy_hp_ratio=0.85,
        )
        d_col = ai.decide(collapse_state, now=35.0)
        assert d_col.action == 'forfeit'
        assert 'hp_collapse' in d_col.reason


class TestDuelLiveBattleHelpers:
    @image('kiboduel/battle.webp')
    def test_hp_ratios_and_battle_state_on_screenshot(self, main: KiboDuel):
        player_hp, enemy_hp = duel_hp_ratios(main.device.image)
        assert 0.80 <= player_hp <= 1.0
        assert 0.80 <= enemy_hp <= 1.0
        state = main.duel_battle_state(stage_id=1001, squad_avg_level=20.0)
        assert state.recommend_level == 20
        assert state.auto_unlocked is False
        assert len(state.hand) == 7

    @image('kiboduel/defeat.webp')
    def test_default_duel_battle_preserves_fast_forfeit(self, main: KiboDuel):
        # Default smart_battle=False delegates directly to duel_forfeit()
        assert main.duel_battle() == 'forfeit'
        assert main.duel_result_status() == 'defeat'
