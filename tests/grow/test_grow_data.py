from tasks.dungeon.keywords import DailyDungeon
from tasks.grow.keywords import Gear, GearQuality, GrowLine, RuneBox, RuneRecipe, TalentRank, TalentRune
from tasks.item.keywords import Item
from tasks.weekly.keywords import WeeklyBoss


class TestStageDrops:
    def test_daily(self):
        silver = DailyDungeon.find('银光闪闪')
        # A claim of 银光闪闪 II gives its rewardShow, 15500 尤尼 (live 12-04), and 星识经验
        assert silver.stage(2).rewards == (('currency', 10, 300), ('currency', 2, 15500))
        # 武备获取: the gear a claim gives one of, in table order
        stage = DailyDungeon.find('苍雷之卫').stage(1)
        assert stage.gear[0] == 1220111 and all(Gear.find(g) for g in stage.gear)

    def test_weekly(self):
        boss = WeeklyBoss.find('暗焰兽')
        assert ('common_item', 1505002, 1) in boss.stage(1).rewards


class TestTalent:
    def test_ranks(self):
        ranks = TalentRank.of(101003)
        assert [r.rank for r in ranks] == list(range(1, 13)) and ranks[0].cn == '寒悠悠'
        six = ranks[5]
        assert six.level == 70 and six.cost == (('currency', 2, 20000), ('common_item', 1505002, 1))
        assert len(six.runes) == 5 and all(isinstance(r, TalentRune) for r in six.rune_keywords)
        # No test heroes (199990 ..)
        assert all(r.hero < 199990 for r in TalentRank.instances.values())

    def test_runes_recipes_boxes(self):
        rune = TalentRune.of_item(1531015)
        assert rune.cn == '铁鬃统御·烁' and rune.tier == '烁' and rune.quality == 1 and rune.uni == 2000
        assert rune.cost == (('currency', 705, 20), ('currency', 700, 20)) and rune.skill == (2, 1)
        assert Item.find(1531015) is not None
        assert RuneRecipe.find(1531001).materials == (('common_item', 1530002, 5),)
        box = RuneBox.find('初级星赐启辉礼盒')
        assert ('common_item', 1530001, 1) in box.contents


class TestGear:
    def test_levels(self):
        ring = Gear.find('卓行先锋之戒')
        assert (ring.rarity, ring.slot, ring.max_level) == (2, 5, 7) and ring.levels[-1] == ()
        # The bill from +0 to the max level
        cost = ring.cost(0)
        assert cost[('currency', 2)] == 17000 and cost[('common_item', 1600031)] == 14
        assert ring.cost(7) == {} and ring.cost(0, 1) == dict(((t, i), a) for t, i, a in ring.levels[0])
        assert [q.cn for q in GearQuality.instances.values()] == ['新手', '进阶', '精良', '史诗', '传奇']

    def test_gold_per_exp(self):
        # 尤尼 per experience: 0.2 for characters and 灵子 (100 exp -> 20 尤尼 live), kibo free
        assert GrowLine.hero().gold_per_exp == 0.2 and GrowLine.soul(3).gold_per_exp == 0.2
        assert GrowLine.kibo().gold_per_exp == 0
