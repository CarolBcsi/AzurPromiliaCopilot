from tasks.kibo.keywords import KiboSpecies
from tasks.kibo_planner import bill, catalog
from tasks.kibo_planner.model import KiboGoal, KiboPlan, KiboRoute, kibo_plan_load, kibo_plan_save
from tasks.kibo_planner.report import format_summary_lines
from tasks.planner.model import FRUIT, UNI


class TestStockPoolAndReserves:
    def test_planner_stock_is_not_double_subtracted(self):
        # `Plan.stock` from Planner already had FruitReserve / UniReserve subtracted
        pool = bill.build_stock_pool(planner_stock={UNI: 120000, FRUIT: 5000})
        assert pool == {UNI: 120000, FRUIT: 5000}

    def test_raw_counts_protect_reserves_once(self):
        pool = bill.build_stock_pool(
            raw_counts={UNI: 150000, FRUIT: 1000},
            fruit_reserve=2,
            uni_reserve=100000,
        )
        assert pool[UNI] == 50000
        assert pool[FRUIT] == 800

    def test_card_reserve_protection(self):
        # white card 1000001 -> basic, blue 1000003 -> blue, purple 1000004 -> boss
        raw, net = bill.card_stock_by_tier({1000001: 12, 1000003: 4, 1000004: 8}, reserve=5)
        assert raw == {'basic': 12, 'blue': 4, 'boss': 8}
        assert net == {'basic': 7, 'blue': 0, 'boss': 3}


class TestBillAndDownstreamOutputs:
    def test_butterfly_combat_build_bill_and_shop_egg_outputs(self):
        # Team character carries 幻蝶(500045) -> target 森彩灵蝶(500185)
        goal = KiboGoal(
            goal_id='pillar1:500185',
            pillar=1,
            kind='combat_build',
            species_id=500185,
            species_name='森彩灵蝶',
            owner='测试角色',
            weight=2.0,
            target_count=1,
            done_count=1,
            current_species_id=500045,
            target_level=100,
            current_level=1,
            target_starsoul=21,
            train_attempts=1,
            target_potential=5,
            card_tier='boss',
            cards_needed=2,
            routes=(KiboRoute(kind='boss', species_id=500185, plane_id=100000, boss_id=1001004),),
        )
        plan = bill.allocate_plan(
            goals=[goal],
            stock_pool={UNI: 300000, ('common_item', 2200008): 1},
            card_counts={1000004: 3},
            card_reserve=5,
            player_level=70,
            mode='auto',
        )
        short = plan.shortfall()
        assert short[UNI] == 631000 - 300000
        assert short[('common_item', 2200008)] == 20
        assert short[('common_item', 499002)] == 1
        assert short[('common_item', 1760000)] == 640
        assert short[('common_item', 1720001)] == 100
        assert short[('common_item', 1720004)] == 50

        # Downstream exports
        assert plan.card_floors == {}  # goal.done_count == 1 -> remaining == 0 -> no catch card floor needed
        assert 499002 in plan.shop_wants
        assert 1760000 in plan.shop_wants
        assert 1720001 in plan.shop_wants
        assert catalog.FIXED_RAINBOW_CARD_ID not in plan.shop_wants
        # Family egg 小浮蝶蛋 (30004001) receives egg_priority bonus
        # when remaining > 0
        goal.done_count = 0
        goal.cards_needed = 3
        plan2 = bill.allocate_plan([goal], stock_pool={}, card_reserve=5, player_level=70)
        assert plan2.card_floors == {'boss': 3 + 5}
        assert 30004001 in plan2.egg_priority

    def test_selectable_egg_shop_want_triggered(self):
        # 冰鳞(500871) has 恒光的冰鳞之蛋 (50001001) selectable from 1600050 (shop 504)
        goal = KiboGoal(
            goal_id='slot1:500871',
            pillar=0,
            kind='codex',
            species_id=500871,
            species_name='冰鳞龙',
            owner='图鉴',
            target_count=1,
            done_count=0,
            route_source='auto',
            card_tier='boss',
            cards_needed=2,
        )
        plan = bill.allocate_plan([goal], stock_pool={}, card_reserve=5)
        assert 50001001 in plan.egg_priority
        assert 50003001 in plan.egg_priority
        assert catalog.SELECT_EGG_ITEM_ID in plan.shop_wants

    def test_json_roundtrip(self, tmp_path, monkeypatch):
        from alasio.ext.path import PathStr

        monkeypatch.setattr('module.config.config_file.env.PROJECT_ROOT', PathStr(str(tmp_path)))
        (tmp_path / 'config').mkdir()
        goal = KiboGoal(
            goal_id='slot1:500185',
            pillar=0,
            kind='factor_farm',
            species_id=500185,
            species_name='森彩灵蝶',
            owner='因子刷取',
            target_count=10,
            target_dna=('全能', '超凡'),
            route_source='boss_only',
            card_tier='boss',
            cards_needed=20,
            routes=(KiboRoute(kind='boss', species_id=500185, plane_id=100000, boss_id=1001004, reborn_seconds=60),),
        )
        plan = bill.allocate_plan([goal], stock_pool={UNI: 1000}, card_reserve=5, mode='custom', now=12345)
        kibo_plan_save('unit_kp', plan)
        loaded = kibo_plan_load('unit_kp')
        assert isinstance(loaded, KiboPlan)
        assert loaded.mode == 'custom'
        assert loaded.time == 12345
        assert loaded.goals[0].target_dna == ('全能', '超凡')
        assert loaded.card_floors == {'boss': 25}


class TestEchoes:
    """回响 of the kibo that are raised, and what KiboGrow saw of their 源脉"""

    @staticmethod
    def goal(**changes):
        return KiboGoal(**{**dict(
            goal_id='pillar1:500220', pillar=1, kind='combat_build', species_id=500220, species_name='星云伊欧',
            owner='源千代', current_species_id=500220, target_level=100, target_starsoul=21), **changes})

    @staticmethod
    def plan(goal, echoes=1):
        return bill.allocate_plan(goals=[goal], stock_pool={('common_item', 2200048): echoes}, player_level=70)

    def test_only_the_rest(self):
        done = catalog.starsoul_done(KiboSpecies.instances[500220], 4, 4)
        assert done == 12
        plan = self.plan(self.goal(starsoul_done=done))
        assert plan.shortfall()['common_item', 2200048] == 17
        # The fruits of the stages done are not bought again
        assert ('common_item', 1720001) not in plan.shortfall()
        row = plan.echoes[0]
        assert (row['have'], row['need'], row['short'], row['stage'], row['node']) == (1, 18, 17, 4, 4)
        assert row['item'] == 'common_item:2200048' and 500220 in row['species_ids']
        assert KiboPlan.from_dict(plan.to_dict()).echoes == plan.echoes
        assert '还要 18，缺 17，源脉能点到 4 阶 3/4' in '\n'.join(format_summary_lines(plan))

    def test_not_looked_yet(self):
        plan = self.plan(self.goal())
        assert plan.shortfall()['common_item', 2200048] == 20
        assert plan.echoes[0]['need'] == 21 and plan.echoes[0]['stage'] is None

    def test_enough_or_none(self):
        assert self.plan(self.goal(), echoes=30).echoes[0]['short'] == 0
        assert self.plan(self.goal(target_starsoul=0)).echoes == []
        # Up to the 源脉蜕变 of II, Lv50
        assert self.plan(self.goal(target_level=50)).echoes[0]['need'] == 1
