from tasks.home.keywords import HomeSeed
from tasks.home.seed_shop import plan_seed_purchase, seed_packs, shop_seed

HEMP = HomeSeed.find('月麻种子')
MELON = HomeSeed.find('普通水灵瓜种子')
WHEAT = HomeSeed.find('普通金麦种子')


def names(plan):
    return [(goods.cn, packs) for goods, packs in plan]


class TestSeedShop:
    def test_packs(self):
        packs = seed_packs()
        assert packs[HEMP.seed_item].cn == '月麻种子*10' and packs[HEMP.seed_item].cost[2] == 20
        # the free single 金麦 seeds and the fruit trees are no daily packs
        assert packs[WHEAT.seed_item].item[2] == 10
        assert all(g.refresh[0] == 4 for g in packs.values())
        assert shop_seed(packs[HEMP.seed_item]) == HEMP
        # player level 15: 月麻 unlocks at 20
        assert HEMP.seed_item not in seed_packs(level=15)

    def test_plan(self):
        # 48 月麻 seeds for an order, then 100 水灵瓜 to fill: 5 packs of 月麻 (100 coins), 10 of 水灵瓜 (1600)
        plan = plan_seed_purchase([(HEMP, 48), (MELON, 100)], coins=143690, spent=0, reserve=20000, cap=2000)
        assert names(plan) == [('月麻种子*10', 5), ('水灵瓜种子*10', 10)]

    def test_guards(self):
        # the daily cap: 300 coins left after 1700 today
        plan = plan_seed_purchase([(HEMP, 48), (MELON, 100)], coins=143690, spent=1700, reserve=20000, cap=2000)
        assert names(plan) == [('月麻种子*10', 5), ('水灵瓜种子*10', 1)]
        # never below the reserve
        assert plan_seed_purchase([(HEMP, 48)], coins=20050, spent=0, reserve=20000, cap=2000) == \
            [(plan[0][0], 2)]
        assert plan_seed_purchase([(HEMP, 48)], coins=19000, spent=0, reserve=20000, cap=2000) == []
        # the shop's daily limit, 15 packs, 12 bought today
        assert names(plan_seed_purchase([(HEMP, 480)], coins=143690, spent=0, reserve=20000, cap=2000,
                                        bought={plan[0][0].id: 12})) == [('月麻种子*10', 3)]

    def test_wanted(self):
        from tasks.home.farm import plan_seeds
        from tasks.home.seed_shop import seeds_wanted, stock_with_shop
        stock = {HomeSeed.find('普通金麦种子'): 55, HomeSeed.find('普通狼椒种子'): 12}
        # 50 plots for 4 hours: with the shop the slowest crops fill them, none of which is in stock
        shop = stock_with_shop(stock, reserve=10)
        plan = plan_seeds(shop, [], plots=50, hours=4, demand={}, reserve=10, free_slots=12)
        wanted = seeds_wanted(plan, stock, reserve=10)
        assert wanted and all(seed.grow_seconds >= 14400 for seed, _ in wanted)
        assert sum(amount for _, amount in wanted) == 50
        # what the stock covers is not bought
        assert seeds_wanted([(HomeSeed.find('普通金麦种子'), 40)], stock, reserve=10) == []
        assert seeds_wanted([(HomeSeed.find('普通金麦种子'), 50)], stock, reserve=10) == [
            (HomeSeed.find('普通金麦种子'), 5)]
