import json
import time

from module.config.config import Config
from module.config.config_file import ConfigFile
from tasks.codex.record import CodexRecord
from tasks.kibo.stock import CardStockRecord
from tasks.kibo_planner import catalog
from tasks.kibo_planner.auto import synthesize_plan
from tasks.kibo_planner.kibo_planner import KiboPlanner
from tasks.kibo_planner.model import kibo_plan_load
from tasks.kibo_planner.report import dashboard_values
from tasks.planner.model import FRUIT, UNI, CharacterState, Plan, plan_save


def _make_isolated_config(tmp_path, monkeypatch, mode='auto'):
    from alasio.ext.path import PathStr

    monkeypatch.setattr('module.config.config_file.env.PROJECT_ROOT', PathStr(str(tmp_path)))
    (tmp_path / 'config').mkdir(exist_ok=True)
    cfg = Config('template', task='KiboPlanner')
    cfg.config_name = 'kp_test'
    cfg.is_template_config = False
    cfg.auto_save = False
    cfg.KiboPlanner.Mode = mode
    return cfg


class TestAutoThreePillarSynthesis:
    def test_auto_priority_pillars_and_speed(self, tmp_path, monkeypatch):
        cfg = _make_isolated_config(tmp_path, monkeypatch, mode='auto')

        # Pillar 1: active combat character with 幻蝶 (500045) + 迅狼 (500001)
        p = Plan(
            time=100,
            player_level=50,
            mode='auto',
            characters=[
                CharacterState(name='寒悠悠', level=50, exp=0, kibo=500045),
                CharacterState(name='星临者', level=45, exp=0, kibo=500001),
            ],
            stock={UNI: 200000, FRUIT: 50000},
        )
        plan_save(cfg, p)

        # Pillar 2: Codex collected mostly except early wild species + missing 500019..500025
        codex_file = ConfigFile(cfg, 'codex')
        codex_file.save({'version': 1, 'time': 100, 'collected': [500045, 500185, 500001]})
        assert CodexRecord(codex_file).known

        # Pillar 3: Homestead labour short on 浇水 (type 6: places 4, pool 1) and 锻造 (11: places 2, pool 0)
        ConfigFile(cfg, 'labour').save(
            {
                'version': 1,
                'time': 100,
                'types': {
                    '6': {'name': '浇水', 'places': 4, 'pool': 1},
                    '11': {'name': '锻造', 'places': 2, 'pool': 0},
                    '3': {'name': '伐木', 'places': 2, 'pool': 2},
                },
            }
        )

        # Card stock
        cs = CardStockRecord.for_config(cfg)
        cs.update_counts({1000001: 10, 1000003: 6, 1000004: 2})
        cs.save()

        # Teleports: mark non-butterfly plane locked to check warning edge cleanly (all planes 100000 unlocked)
        ConfigFile(cfg, 'teleports').save({'version': 1, 'locked': {}, 'activated': [1000001]})

        # What KiboGrow saw of the 源脉 of two kibo, one of them is not carried any more
        ConfigFile(cfg, 'kibo_grow').save({'vein': {
            '寒悠悠': {'species': 500185, 'stage': 3, 'node': 2},
            '星临者': {'species': 500220, 'stage': 5, 'node': 1}}})

        t0 = time.process_time()
        kplan = synthesize_plan(cfg)
        elapsed = time.process_time() - t0
        assert elapsed < 5.0  # Offline execution (straight-line walker), processor seconds

        pillars = [g.pillar for g in kplan.goals]
        # Pillar 1 precedes Pillar 2 precedes Pillar 3
        assert pillars == sorted(pillars)
        assert 1 in pillars and 2 in pillars and 3 in pillars

        # Pillar 1 promoted 幻蝶 -> 森彩灵蝶 and billed 蝶变映镜 + StarSoul 2100
        p1_species = [g.species_id for g in kplan.goals if g.pillar == 1]
        assert p1_species[0] == 500185
        assert [g.starsoul_done for g in kplan.goals if g.pillar == 1] == [2 + 3 + 1, -1]
        assert 499002 in kplan.shop_wants

        # Pillar 3 picked small obtainable high-floor Kibos for 浇水(6) & 锻造(11)
        p3_goals = [g for g in kplan.goals if g.pillar == 3]
        assert len(p3_goals) == 2
        assert p3_goals[0].target_count == 3  # 浇水 gap 4-1=3
        assert p3_goals[1].target_count == 2  # 锻造 gap 2-0=2

        # Safety invariants: never rainbow card, never release or sparring sacrifice in catch_queue
        assert catalog.FIXED_RAINBOW_CARD_ID not in kplan.shop_wants
        dumped = json.dumps(kplan.to_dict(), ensure_ascii=False)
        assert '放生' not in dumped


class TestCustomButterflyFactorFarmAndTask:
    def test_custom_factor_farm_butterfly_boss_and_offline_task_run(self, tmp_path, monkeypatch):
        cfg = _make_isolated_config(tmp_path, monkeypatch, mode='custom')
        plan_save(cfg, Plan(time=100, player_level=70, stock={UNI: 500000, FRUIT: 10000}))

        # Configure "杀蝶" Slot 1: 森彩灵蝶 boss_only x10 with filter-order TargetDna & training supply budget
        slot1 = cfg.KiboPlannerSlot1
        slot1.Species = 'KiboSpecies_500185'
        slot1.GoalKind = 'factor_farm'
        slot1.TargetCount = 10
        slot1.RouteSource = 'boss_only'
        slot1.TargetDna = (
            'KiboDna_533821',
            'KiboDna_533815',
            'KiboDna_533818',
            'KiboDna_533825',
            'KiboDna_536026',
        )
        slot1.TrainAttempts = 2

        # Avoid SQLite task_delay write on synthetic template-derived Config
        monkeypatch.setattr(cfg, 'task_delay', lambda **kw: None)

        task = KiboPlanner(config=cfg, device=None, task='KiboPlanner')
        t0 = time.process_time()
        task.run()
        elapsed = time.process_time() - t0
        assert elapsed < 5.0

        saved = kibo_plan_load(cfg)
        assert saved.mode == 'custom'
        assert len(saved.goals) == 1
        g = saved.goals[0]
        assert g.species_id == 500185
        assert g.kind == 'factor_farm'
        assert g.target_count == 10
        assert g.route_source == 'boss_only'
        assert g.dna_ids == (533821, 533815, 533818, 533825, 536026)
        assert all(r.kind == 'boss' and r.boss_id == 1001004 for r in g.routes)
        assert g.card_tier == 'boss'
        assert saved.card_floors['boss'] >= 10 + 5  # >= 10 catches * expected + CardReserve(5)
        assert 1760000 in saved.shop_wants  # 潜能训练补给 budget only

        # Catch queue passes exact DNA filter & boss routes downstream
        assert len(saved.catch_queue) == 1
        assert saved.catch_queue[0]['dna_filter'] == '全能|无孔不入|大力士|超凡|锐不可当'
        assert saved.catch_queue[0]['routes'][0]['boss_id'] == 1001004

        # Dashboard widgets updated on Config
        assert cfg.KiboPlanOverall.Eta
        assert '森彩灵蝶' in cfg.KiboPlanGoal1.Eta
        assert cfg.KiboPlanGoal1.Total == 10
        assert cfg.KiboPlanCards.Total == saved.card_floors['boss']
        assert cfg.KiboPlanAction.Eta

    def test_custom_slot_accepts_legacy_pipe_target_dna_string(self, tmp_path, monkeypatch):
        cfg = _make_isolated_config(tmp_path, monkeypatch, mode='custom')
        plan_save(cfg, Plan(time=100, player_level=70, stock={UNI: 500000, FRUIT: 10000}))

        slot1 = cfg.KiboPlannerSlot1
        slot1.Species = 'KiboSpecies_500185'
        slot1.GoalKind = 'factor_farm'
        slot1.TargetCount = 3
        slot1.RouteSource = 'boss_only'
        slot1.TargetDna = '全能|无孔不入|大力士|超凡|锐不可当'

        plan = synthesize_plan(cfg)
        assert len(plan.goals) == 1
        assert plan.goals[0].target_dna == ('全能', '无孔不入', '大力士', '超凡', '锐不可当')
        assert 533821 in plan.goals[0].dna_ids
        assert plan.catch_queue[0]['dna_filter'] == '全能|无孔不入|大力士|超凡|锐不可当'

    def test_empty_config_runs_cleanly_offline(self, tmp_path, monkeypatch):
        cfg = _make_isolated_config(tmp_path, monkeypatch, mode='auto')
        monkeypatch.setattr(cfg, 'task_delay', lambda **kw: None)
        task = KiboPlanner(config=cfg, device=None, task='KiboPlanner')
        task.run()
        saved = kibo_plan_load(cfg)
        assert saved.goals == []
        dash = dashboard_values(saved)
        assert dash['KiboPlanOverall']['Progress'] == 0
        assert dash['KiboPlanAction']['Total'] == 0

    def test_auto_pillar1_team_kibo_level(self, tmp_path, monkeypatch):
        cfg = _make_isolated_config(tmp_path, monkeypatch, mode='auto')
        plan_save(
            cfg,
            Plan(
                player_level=32,
                characters=[CharacterState(name='星临者', level=52, exp=0, kibo=50)],
                stock={('common_item', 1700001): 10},
            ),
        )
        plan = synthesize_plan(cfg)
        assert len(plan.goals) == 1
        g = plan.goals[0]
        assert g.pillar == 1 and g.kind == 'combat_build'
        assert g.current_level == 50 and g.target_level == 60
        assert ('exp', 'kibo') in g.needs and g.needs[('exp', 'kibo')] == 36330
        dash = dashboard_values(plan)
        assert dash['KiboPlanGoal1']['Value'] == 50 and dash['KiboPlanGoal1']['Total'] == 60
