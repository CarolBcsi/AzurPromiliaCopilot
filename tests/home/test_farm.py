from alasio.testing.screenshot import image

from tasks.home.farm import plan_seeds
from tasks.home.home import Home
from tasks.home.keywords import HomeSeed

WHEAT = HomeSeed.find('普通金麦种子')
CORN = HomeSeed.find('普通丰盈玉米种子')
RADISH = HomeSeed.find('普通脆心红萝种子')
POTATO = HomeSeed.find('普通新月薯种子')
PEPPER = HomeSeed.find('普通狼椒种子')
HEMP = HomeSeed.find('月麻种子')
STOCK = {WHEAT: 95, CORN: 100, RADISH: 100, POTATO: 100, PEPPER: 100}


def names(plan):
    return [(seed.cn, amount) for seed, amount in plan]


class TestPlan:
    def test_fill_slow_first(self):
        # 60 plots for 4 hours: 狼椒 (1.5 h) and 新月薯 (1 h) first, a seed keeps a plot busy longest
        plan = plan_seeds(STOCK, [], plots=60, hours=4, demand={}, reserve=10, free_slots=12)
        assert names(plan) == [('普通狼椒种子', 90), ('普通新月薯种子', 90), ('普通脆心红萝种子', 20)]

    def test_queue_counts(self):
        # the queue already covers 50 狼椒 = 75 plot-hours
        plan = plan_seeds(STOCK, [(PEPPER, 50)], plots=60, hours=4, demand={}, reserve=10, free_slots=12)
        assert names(plan) == [('普通狼椒种子', 90), ('普通新月薯种子', 30)]

    def test_demand_first(self):
        # an order needs 48 月麻: 12 seeds of 4 crops, ahead of the fillers, even with the plots covered
        stock = {**STOCK, HEMP: 30}
        plan = plan_seeds(stock, [(PEPPER, 200)], plots=60, hours=4, demand={HEMP.harvest[0]: 48}, reserve=10,
                          free_slots=12)
        assert names(plan) == [('月麻种子', 12)]

    def test_reserve_and_slots(self):
        plan = plan_seeds({WHEAT: 12, PEPPER: 100}, [], plots=60, hours=4, demand={}, reserve=10, free_slots=1)
        assert names(plan) == [('普通狼椒种子', 90)]
        assert plan_seeds(STOCK, [], plots=60, hours=4, demand={}, reserve=10, free_slots=12, filler='none') == []

    def test_fast(self):
        plan = plan_seeds(STOCK, [], plots=10, hours=1, demand={}, reserve=10, free_slots=12, filler='fast')
        assert names(plan) == [('普通金麦种子', 40)]


class TestWarehouse:
    @image('home/seed_queue_empty.webp')
    def test_empty(self, main: Home):
        assert main.seed_queue() == ([], 12)
        # the two single seeds of a higher star have no icon in the data yet
        assert main.seed_stocks() == STOCK

    @image('home/seed_queue_three.webp')
    def test_three(self, main: Home):
        # a 卓越 wheat seed of a harvest went in by itself; the queue shows no stars
        assert main.seed_queue() == ([(WHEAT, 24), (WHEAT, 1), (PEPPER, 50)], 9)

    @image('home/seed_card_typed.webp')
    def test_card(self, main: Home):
        from module.ocr.ocr import Digit
        from tasks.home.farm import SEED_CARD_QUANTITY
        assert main.get_seed_card() == WHEAT
        assert Digit(main.seed_card_area(SEED_CARD_QUANTITY), name='Q').ocr_single_line(main.device.image) == 40


class TestFeedTarget:
    def test_targets(self):
        from module.config.config import Config
        from tasks.home.keywords import HomeCooking
        from tasks.home.home import Home as H
        home = H.__new__(H)
        home.config = Config('template', task='Home')
        home.hub_chips = {'workers': 7, 'plots': 36, 'pasture': 12}
        home.config.HomeLevel.Value = 35
        # level 35 has 29 worker places, 22 at work: 22 x 5 a hour x 4 hours x 1.5 = 660, below the floor 1000
        assert home.feed_target() == 1000
        home.config.Home.RunInterval = 12
        assert home.feed_target() == 1980
        # two runs of feeding in 普通小份波波饼 of 25, the HomeCook task reads the interval of the Home task
        from tasks.home.home import HomeCookTask
        cook = HomeCookTask.__new__(HomeCookTask)
        cook.config = home.config
        cook.hub_chips = home.hub_chips
        assert cook.cook_target(HomeCooking.find(1051)) == 159


class TestQueuedDemand:
    def test_queue_covers_the_order(self):
        # 50 月麻 seeds queued already make 200 月麻, more than the 100 the orders miss: none planned, none bought
        stock = {**STOCK, HEMP: 40}
        plan = plan_seeds(stock, [(HEMP, 50)], plots=60, hours=4, demand={HEMP.harvest[0]: 100}, reserve=10,
                          free_slots=12, filler='none')
        assert plan == []
        # 10 queued make 40 of the 100: 15 seeds more
        plan = plan_seeds(stock, [(HEMP, 10)], plots=60, hours=4, demand={HEMP.harvest[0]: 100}, reserve=10,
                          free_slots=12, filler='none')
        assert names(plan) == [('月麻种子', 15)]
