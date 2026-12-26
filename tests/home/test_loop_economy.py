"""
The day plan of 家园循环模式: the catalog of the game data, the linear program and the rules of a visit.
"""
from dataclasses import replace
from datetime import datetime

import numpy as np
import pytest

from module.base.server_day import SERVER_TZ
from tasks.home.loop.catalog import (
    Catalog, Crop, Recipe, base_key, by_base, home_catalog, order_demand, recipe_key, seed_crops, station_speed)
from tasks.home.loop.day import home_stock, loop_day, week_start
from tasks.home.loop.economy import (
    WAIT_LONG, WAIT_SURE, WEEK_SALES, DayPlan, HomeStock, SaleRule, day_plan, food_to_lay, food_to_make, owe,
    pick_orders, rows_to_start, goods_made, next_week, sale_rules, sell_early, simplex, table_hours, table_use,
    wait_days, wait_sure)
from tasks.home.loop.state import HomeState

HOUR = 3600
T = int(datetime(2026, 12, 23, 12, tzinfo=SERVER_TZ).timestamp())
POT, FURNACE, WORKSHOP = 10001, 2004, 2023
WHEAT, BISCUIT, SOUP, ORE, INGOT, TOY = 'wheat', 'biscuit', 'soup', 'ore', 'ingot', 'toy'
PLACED = {1000: 2, 2004: 2, 2007: 2, 2008: 2, 2009: 1, 2014: 1, 2020: 1, 2021: 1, 2022: 1, 2023: 1, 2027: 1, 10001: 2}


def recipe(key, output, materials, building, seconds, satiety, limit=100):
    return Recipe(key=key, product=0, output=output, amount=1, materials=materials, building=building,
                  seconds=seconds, satiety=satiety, limit=limit, extra=0.)


@pytest.fixture
def small():
    """One pot, one furnace, one workshop"""
    return Catalog(
        recipes={'b': recipe('b', BISCUIT, ((WHEAT, 4),), POT, 10, 2, 50),
                 'i': recipe('i', INGOT, ((ORE, 5),), FURNACE, 5, 3, 500),
                 't': recipe('t', TOY, ((INGOT, 2),), WORKSHOP, 20, 8)},
        buildings={POT: 1, FURNACE: 1, WORKSHOP: 1},
        crops={WHEAT: Crop(WHEAT, 1, 250, 1, .4, 7)},
        price={TOY: 100, ORE: 1}, chance={TOY: .3}, foods={BISCUIT: 50, SOUP: 100},
        demand={TOY: 60, ORE: 100}, senior={TOY: 60})


PLAN = DayPlan(rate={'b': 48, 'i': 240, 't': 120}, feed={BISCUIT: 48}, satiety=4800)


def order(name, amount, coins):
    return name, {TOY: amount}, coins


class TestCatalog:
    def test_stars_are_one_good(self):
        assert base_key('common_item:400103') == 'common_item:400101'
        assert by_base({'common_item:400101': 5, 'common_item:400102': 7, 'currency:103': 1}) == {
            'common_item:400101': 12, 'currency:103': 1}
        # 卓越 dish and flour, a good without stars
        assert recipe_key(9100103) == '9100101'
        assert recipe_key(400102) == '400101'
        assert recipe_key(800017) == '800017'

    def test_level_opens_recipes(self):
        low, high = home_catalog(15, PLACED), home_catalog(55, PLACED)
        assert set(low.recipes) < set(high.recipes)
        # 彩窗装饰, 260000 coins an order
        assert '800017' in high.recipes and '800017' not in low.recipes
        assert high.recipes['800017'].building == WORKSHOP
        assert high.senior[high.recipes['800017'].output] == 23

    def test_no_particles(self):
        # the element particles are the player's
        for item in home_catalog(55, PLACED).recipes.values():
            assert not any(key.startswith('currency') for key, _ in item.materials), item

    def test_measured_speed(self):
        usual = home_catalog(55, PLACED).recipes['800017'].seconds
        assert home_catalog(55, PLACED, {WORKSHOP: .25}).recipes['800017'].seconds < usual
        assert station_speed(FURNACE, 55) < station_speed(FURNACE, 20)

    @pytest.mark.parametrize('speeds', [{}, {2023: .599}, {1000: .601}, {2023: .2, 2020: .2}])
    def test_goods_two_benches_make(self, speeds):
        # the 工作室 makes all the 工作台 does and ten goods of its own, four rows are all it has: a kibo that was a bit
        # better there moved every good of the 工作台 to it, for 72000 coins a day less
        recipes = home_catalog(55, PLACED, speeds).recipes
        # 软木板, 苗鸡木雕 and 木炭; 彩窗装饰 and 空铁锭 have one place alone
        assert [recipes[key].building for key in ('302001', '800001', '301002')] == [1000, 1000, 2004]
        assert (recipes['800017'].building, recipes['304005'].building) == (2023, 2020)

    def test_two_pots(self):
        # what is sold is made in the kitchen, the food in the pot
        recipes = home_catalog(55, PLACED, sells={'common_item:9002601'}).recipes
        assert (recipes['9101801'].building, recipes['9102001'].building) == (2027, POT)

    def test_kibo_that_eat_more(self):
        usual, more = home_catalog(55, PLACED), home_catalog(55, PLACED, eats=1.2)
        assert more.recipes['800017'].satiety == pytest.approx(1.2 * usual.recipes['800017'].satiety)
        assert (table_use(usual, DayPlan(), {}, 10), table_use(more, DayPlan(), {}, 10)) == (1000, 1200)

    def test_missing_station(self):
        assert not any(r.building == WORKSHOP for r in home_catalog(55, {1000: 1, 2004: 1}).recipes.values())

    def test_wild_fruit_is_no_food(self):
        # it gives 1, and 500 of them are an order
        assert min(home_catalog(55, PLACED).foods.values()) >= 5

    def test_only_allowed_foods(self):
        assert set(home_catalog(55, PLACED, foods=[9002901, 9002902]).foods) == {'common_item:9002901'}
        assert home_catalog(55, PLACED, foods=[]).foods == {}

    def test_locked(self):
        assert '800017' not in home_catalog(55, PLACED, locked=['800017']).recipes

    def test_crops(self):
        crops = seed_crops(55)
        assert len(crops) == 12
        wheat = crops['common_item:400101']
        assert wheat.seeds == 250 and wheat.cost == 1
        # a bought seed comes back now and then: more than the 4 of one harvest
        assert 6 < wheat.crops < 9
        assert set(seed_crops(5)) < set(crops)

    def test_demand_of_the_level(self):
        assert order_demand(20, tier=3) != order_demand(55, tier=3)
        assert len(order_demand(55, tier=3)) == 4


class TestProgram:
    def test_simplex(self):
        # max 3x + 5y, x <= 4, 2y <= 12, 3x + 2y <= 18: 36 at (2, 6)
        units, worth = simplex(np.array([3., 5.]), np.array([[1., 0.], [0., 2.], [3., 2.]]), np.array([4., 12., 18.]))
        assert units == pytest.approx([2, 6], abs=1e-4)

    def test_without_limit(self):
        with pytest.raises(ValueError):
            simplex(np.array([1.]), np.array([[-1.]]), np.array([1.]))

    def test_small_home(self, small):
        plan = day_plan(HomeStock(inflow={ORE: 1000}, plots=10), small)
        # every ore an ingot, every two ingots a toy; an order and a half of them lies ready
        assert plan.rate['i'] == pytest.approx(200, abs=1)
        assert plan.rate['t'] == pytest.approx(100, abs=1)
        assert plan.satiety > 85 * 24 and plan.seeds[WHEAT] > 0 and plan.feed[BISCUIT] > 0

    def test_kibo_that_eat_more(self, small):
        home = HomeStock(inflow={ORE: 1000}, plots=10)
        small.eats = 1.5
        assert day_plan(home, small).satiety > day_plan(home, replace(small, eats=1.)).satiety + 1000

    def test_more_than_the_weeks_can_sell(self, small):
        # a stock of ore goes over the days as long as its goods find a week that takes them
        small.price[TOY], home = 10000, HomeStock(inflow={ORE: 1000}, plots=10)
        best = small.best_price(TOY)
        plan = day_plan(home, small)
        assert plan.room == 2 * WEEK_SALES / 7 and plan.rate['t'] == pytest.approx(100, abs=1)
        # a week and a half of sales lies ready: half a week may still come, over seven days
        home.stock[TOY] = 1.5 * WEEK_SALES / best + 60
        assert day_plan(home, small).rate['t'] * best == pytest.approx(.5 * WEEK_SALES / 7, rel=.01)
        # nothing is worth making above two weeks
        home.stock[TOY] = 3 * WEEK_SALES / best
        plan = day_plan(home, small)
        assert plan.room == 0 and 't' not in plan.rate

    def test_nothing_read(self, small):
        # only the toys the 高级 orders may ask for are wanted, they start when there is something to make them of
        plan = day_plan(HomeStock(), small)
        assert plan.seeds == {} and plan.rate == {'t': 90} and plan.coins == pytest.approx(0, abs=1)
        assert rows_to_start(HomeStock(free={WORKSHOP: 4}), small, plan, {'t': 90}, 12) == []

    @pytest.mark.parametrize('level, coins', [(15, 100000), (30, 300000), (55, 500000)])
    def test_real_homes(self, level, coins):
        # 软木, 风铜矿 and 尘石 as staffed places bring them
        inflow = dict.fromkeys(('common_item:300000', 'common_item:303000', 'common_item:301000'), 8000)
        catalog = home_catalog(level, PLACED)
        ores = {item for r in catalog.recipes.values() for item, _ in r.materials
                if catalog.maker(item) is None and item not in catalog.crops}
        plan = day_plan(HomeStock(inflow={**dict.fromkeys(ores, 1000), **inflow}, plots=80), catalog)
        assert plan.coins > coins
        # nothing is planned above the time of its station
        used = {}
        for key, rate in plan.rate.items():
            item = catalog.recipes[key]
            used[item.building] = used.get(item.building, 0) + rate * item.seconds
        assert all(seconds <= 86400 * PLACED[b] * 1.05 for b, seconds in used.items())
        assert all(n <= catalog.crops[k].seeds for k, n in plan.seeds.items())


class TestVisit:
    def test_best_paid_order_first(self):
        ready, held = pick_orders(HomeStock(stock={TOY: 60}, orders=[order('a', 10, 18000), order('b', 60, 260000)]))
        assert [o[0] for o in ready] == ['b'] and held == {TOY: 10}

    def test_goods_wait_for_the_better_order(self):
        ready, held = pick_orders(HomeStock(stock={TOY: 50}, orders=[order('a', 10, 18000), order('b', 60, 260000)]))
        assert not ready and held == {TOY: 70}

    def test_food(self, small):
        home = HomeStock(stock={BISCUIT: 500, SOUP: 9}, table_max=30000)
        # 4800 a day over 12 h; 汤 is not in the plan
        assert food_to_lay(home, small, PLAN, 12) == {BISCUIT: 48}
        home.table = 2400
        assert food_to_lay(home, small, PLAN, 12) == {}
        home.table, home.table_max = 0, 1000
        assert food_to_lay(home, small, PLAN, 12) == {BISCUIT: 20}

    def test_goods_not_sold(self):
        catalog = Catalog(price={'toy': 100, 'plank': 9}, sells={'toy'})
        assert catalog.sold('toy') and not catalog.sold('plank') and not catalog.sold('sand')

    def test_sale(self, small):
        # one order's worth stays, the rest waits for a marked-up day however much it is, to the end of the week too
        assert sale_rules(HomeStock(stock={TOY: 500}), small, PLAN) == {TOY: SaleRule(440, 0)}
        assert sale_rules(HomeStock(stock={TOY: 5000}, week_hour=155), small, PLAN) == {TOY: SaleRule(4940, 0)}
        assert sale_rules(HomeStock(stock={TOY: 500}), small, PLAN, held={TOY: 499}) == {TOY: SaleRule(1, 0)}
        # a material and a food are not sold
        assert sale_rules(HomeStock(stock={INGOT: 999, BISCUIT: 999}), small, PLAN) == {}

    def test_sale_of_what_no_day_marks_up(self, small):
        small.chance = {}
        assert sale_rules(HomeStock(stock={TOY: 500}), small, PLAN) == {TOY: SaleRule(440, 440)}

    def test_sale_of_what_waited_long_enough(self, small):
        # its marked-up day should have come: at the base price, a stock must not grow for ever
        assert [round(wait_days(n / 7)) for n in range(6)] == [0, 15, 7, 4, 3, 2]
        small.chance = {TOY: 4 / 7}
        home = HomeStock(stock={TOY: 500}, waited={TOY: 2.5})
        assert sale_rules(home, small, PLAN) == {TOY: SaleRule(440, 0)}
        home.waited[TOY] = 3
        assert sale_rules(home, small, PLAN) == {TOY: SaleRule(440, 440)}
        # the orders and the player's reserves stay either way
        assert sale_rules(home, small, PLAN, held={TOY: 500}) == {}

    def test_a_longer_wait(self, small):
        assert [round(wait_days(n / 7, WAIT_LONG)) for n in range(6)] == [0, 60, 27, 16, 11, 7]
        # not before the production is measured: nothing would go early for a week that has no room then
        assert [wait_sure(True, days) for days in (0, 2.9, 3, 7)] == [WAIT_SURE, WAIT_SURE, WAIT_LONG, WAIT_LONG]
        assert wait_sure(False, 7) == WAIT_SURE
        small.chance = {TOY: 4 / 7}
        home = HomeStock(stock={TOY: 500}, waited={TOY: 10})
        assert sale_rules(home, small, PLAN, sure=WAIT_LONG) == {TOY: SaleRule(440, 0)}
        home.waited[TOY] = 11
        assert sale_rules(home, small, PLAN, sure=WAIT_LONG) == {TOY: SaleRule(440, 440)}

    def test_a_longer_wait_keeps_to_the_week(self, small):
        # what the next week has no room for goes in this one, as far as it has room, however long a good may wait
        small.chance = {TOY: 4 / 7}
        price = small.best_price(TOY)
        home = HomeStock(stock={TOY: int(WEEK_SALES / price) + 60}, waited={TOY: 5}, week_hour=160)
        rules = sale_rules(home, small, PLAN, sure=wait_sure(True, 4))
        assert rules[TOY].usual == 0
        week = next_week(rules, home, small, {'t': 4 * 120}, {}, 4)
        assert sell_early(rules, home, small, week)[TOY].usual == pytest.approx(7 * 120, abs=2)

    def test_sale_before_the_week_ends(self, small):
        # what waits and what was really made in a week fill the next one to the last coin: 100 more than that
        price = small.best_price(TOY)
        rules = {TOY: SaleRule(int(WEEK_SALES / price) - 7 * 120 + 100, 0)}
        home, count = HomeStock(week_hour=149), rules[TOY].marked_up
        week = next_week(rules, home, small, {'t': 4 * 120}, {}, 4)
        assert week.made == 120 * price and 99 * price < week.over <= 100 * price
        assert sell_early(rules, home, small, week) == rules
        home.week_hour = 151
        assert sell_early(rules, home, small, week) == {TOY: SaleRule(count, pytest.approx(100, abs=1))}
        assert 'too much' in str(week)
        # as far as this week has room
        home.sold = WEEK_SALES - 10 * small.price[TOY]
        assert sell_early(rules, home, small, week) == {TOY: SaleRule(count, 10)}
        home.sold = WEEK_SALES
        assert sell_early(rules, home, small, week) == rules

    def test_the_plan_does_not_decide_the_week(self, small):
        # live 12-25: the plan promised 1.37 million a day, by Friday the week had sold 1.5 million. A plan above the
        # limit sold the whole stock at the base price, at a measured 400,000 a day it has room
        rules = {TOY: SaleRule(8000, 0)}
        home = HomeStock(week_hour=160, sold=1_520_129)
        week = next_week(rules, home, small, {'t': 3000 * 3}, {}, 3)
        assert round(week.made) == 405000 and week.over == 0
        assert sell_early(rules, home, small, week) == rules and 'it fits' in str(week)
        # not measured for long enough: nothing goes early, however much waits
        rules = {TOY: SaleRule(10 ** 6, 0)}
        week = next_week(rules, home, small, {'t': 10 ** 6}, {}, 2.9)
        assert week.made is None and sell_early(rules, home, small, week) == rules
        assert '2.9 of 3 days' in str(week)

    def test_goods_made(self, small):
        price = small.best_price(TOY)
        # still in the rows, the ingots are no good for sale, a recipe that is gone, and what the orders took
        home = HomeStock(rows={WORKSHOP: [('t', 40), ('t', 10)], FURNACE: [('i', 99)]})
        begun = {'t': 250, 'i': 500, 'x': 9}
        assert goods_made(home.rows, small, begun, {TOY: 60}) == pytest.approx(140 * price)
        assert goods_made(home.rows, small, {'t': 30}, {}) == 0
        assert goods_made(home.rows, small, {'t': 100}, {TOY: 500}) == 0
        # a whole week: the rows were full at its start as well
        assert next_week({}, home, small, begun, {TOY: 60}, 5).made == pytest.approx(140 * price / 5)
        assert next_week({}, home, small, begun, {TOY: 60}, 6.5).made == pytest.approx(190 * price / 6.5)

    def test_furthest_behind_first(self, small):
        home = HomeStock(stock={WHEAT: 400, ORE: 1000, INGOT: 40}, free={POT: 4, FURNACE: 4, WORKSHOP: 4})
        got = rows_to_start(home, small, PLAN, {'i': 120}, 6)
        assert got[0] == ('i', 180)
        # 40 ingots are 20 toys
        assert sorted(got[1:]) == [('b', 12), ('t', 20)]

    def test_order_chain_first(self, small):
        home = HomeStock(stock={ORE: 1000, INGOT: 40}, free={FURNACE: 4, WORKSHOP: 4},
                         orders=[order('b', 60, 260000)])
        assert rows_to_start(home, small, DayPlan(), {}, 6) == [('t', 20), ('i', 80)]

    def test_food_before_orders(self, small):
        home = HomeStock(stock={WHEAT: 120, INGOT: 200}, free={POT: 1, WORKSHOP: 4}, table_max=2000,
                         orders=[order('b', 60, 260000)])
        first = food_to_make(home, small, PLAN, 12)
        assert first == {'b': 48}
        # wheat for 30 of them
        assert rows_to_start(home, small, PLAN, {}, 1, first=first)[:2] == [('b', 30), ('t', 60)]
        home.stock[BISCUIT] = 48
        assert food_to_make(home, small, PLAN, 12) == {}

    def test_a_full_table_lies_ready(self, small):
        # 2400 are eaten in 12 h of this plan: it is a table of 5000 that is kept, on it, in the bag and in the pot
        home = HomeStock(stock={WHEAT: 9999}, free={POT: 4}, table_max=5000)
        first = food_to_make(home, small, PLAN, 12)
        assert first == {'b': 100}
        # as many rows as it takes
        assert rows_to_start(home, small, DayPlan(), {}, 1, first=first) == [('b', 50), ('b', 50)]
        home.rows, home.free = {POT: [('b', 50), ('b', 20)]}, {POT: 2}
        assert rows_to_start(home, small, DayPlan(), {}, 1, first=first) == [('b', 30)]
        home.table, home.stock[BISCUIT] = 4000, 20
        assert food_to_make(home, small, PLAN, 12) == {}

    def test_rows_empty_the_table(self, small):
        # 200 an hour by the plan; 500 ingots take 1500 in 2500 s, 100 toys 800 in 2000 s
        assert table_use(small, PLAN, {}, 3) == 600
        rows = {FURNACE: [('i', 500)], WORKSHOP: [('t', 100)]}
        assert table_use(small, PLAN, rows, 3) == 300 + 1500 + 800
        # half an hour of both
        assert table_use(small, PLAN, rows, .5) == pytest.approx(50 + 1080 + 720)
        assert table_hours(HomeStock(table=1850), small, PLAN, rows) == pytest.approx(.5, abs=.02)
        assert table_hours(HomeStock(table=9600), small, PLAN, {}) == 48
        assert table_hours(HomeStock(table=0), small, PLAN, rows) == 0
        # a recipe the catalog lost
        assert table_use(small, PLAN, {FURNACE: [('gone', 9)]}, 3) == 600

    def test_full_rows(self, small):
        home = HomeStock(stock={ORE: 1000}, free={FURNACE: 0}, rows={FURNACE: [('i', 9)] * 4})
        assert rows_to_start(home, small, PLAN, {'i': 240}, 6) == []

    def test_owe(self):
        credit = owe({}, PLAN, 6)
        assert credit['i'] == 60
        assert owe(credit, PLAN, 0, [('i', 180), ('gone', 5)])['i'] == -120
        # a day at most after a long absence
        assert owe({}, PLAN, 72)['i'] == 240


class TestDay:
    def visit(self, state, now=T, level=55):
        return loop_day(state, now, PLACED, 80, level, 12)

    def test_food_that_cooks(self, tmp_path):
        state = HomeState('test', folder=str(tmp_path))
        state.table_max = 30700
        state.note_count('satiety', 800, now=T)
        for item, amount in ((301000, 5000), (400101, 6000), (302001, 3000)):
            state.note_count(f'common_item:{item}', amount, now=T)
        for building in PLACED:
            state.note_rows(building, [], 4, now=T)
        day = self.visit(state)
        assert (day.coming, day.ready) == (0, 0)
        # the table does not last to the next visit, and all of it has to be cooked
        assert day.use >= day.plan.satiety / 24 * 12 and 0 < day.lasts < 12
        biscuits = [amount for key, amount in day.start if day.names[key] == '普通小份波波饼']
        assert sum(biscuits) >= 400 and len(biscuits) == 4
        for amount in biscuits:
            state.note_started(POT, 9102001, amount, 10, now=T)
        after = self.visit(state, now=T + 60)
        assert after.coming == pytest.approx(sum(biscuits) * 55 * 1.1, rel=.02)
        assert after.ready == state.stations[POT].until - T - 60 > 0

    def test_refused_on_this_visit(self, tmp_path):
        # another recipe takes the row of one that could not be started, and the plan of the day keeps it
        state = HomeState('test', folder=str(tmp_path))
        for item, amount in ((301000, 5000), (400101, 6000), (302001, 3000)):
            state.note_count(f'common_item:{item}', amount, now=T)
        for building in PLACED:
            state.note_rows(building, [], 4, now=T)
        first = self.visit(state)
        dead = first.start[0][0]
        after = loop_day(state, T, PLACED, 80, 55, 12, refused={dead})
        assert dead in after.plan.rate and dead not in dict(after.start)
        assert after.plan.rate == first.plan.rate
        assert set(dict(first.start)) - {dead} <= set(dict(after.start))

    def test_level_unknown(self, tmp_path):
        state = HomeState('test', folder=str(tmp_path))
        day = self.visit(state, level=0)
        assert day.plan.rate == {} and state.day_plan == {}
        day.log()

    def test_once_a_day(self, tmp_path):
        state = HomeState('test', folder=str(tmp_path))
        state.note_count('common_item:301000', 5000, now=T)
        for building in PLACED:
            state.note_rows(building, [], 4, now=T)
        first = self.visit(state)
        assert first.plan.seeds and first.names
        first.log()
        state.save()
        # the plan is kept over the day and a restart, what was started counts
        state = HomeState('test', folder=str(tmp_path))
        key = max(first.plan.rate, key=first.plan.rate.get)
        state.credit[key] -= 40
        later = self.visit(state, now=T + 2 * HOUR)
        assert later.plan.rate == first.plan.rate
        assert state.credit[key] == pytest.approx(min(first.plan.rate[key] / 12, first.plan.rate[key]) - 40, abs=1)
        # a new day, a new plan
        state.note_count('common_item:301000', 3000, now=T + 20 * HOUR)
        self.visit(state, now=T + 20 * HOUR)
        assert state.day_plan['day'] == '2026-12-24'

    def test_income_that_lasts(self, tmp_path, monkeypatch):
        # the stock of today is used up over a week and is no income to count on
        state = HomeState('test', folder=str(tmp_path))
        for item, amount in ((301000, 90000), (400101, 6000), (303007, 9000)):
            state.note_count(f'common_item:{item}', amount, now=T)
        day = self.visit(state)
        bare = self.visit(HomeState('bare', folder=str(tmp_path)))
        assert day.plan.lasting == pytest.approx(bare.plan.coins, rel=.01)
        assert day.plan.coins > day.plan.lasting + 100000
        said = []
        monkeypatch.setattr('tasks.home.loop.day.logger.info', said.append)
        day.log()
        assert said[0].startswith(f'[LoopDay] {day.plan.coins:.0f} coins a day ')
        assert f' {day.plan.lasting:.0f} from what comes in alone' in said[0]

    def test_foods_chosen_in_the_day(self, tmp_path):
        # 可用食物 changed at noon: the plan of the day is made again with them, not the next morning
        state = HomeState('test', folder=str(tmp_path))
        state.note_count('common_item:400201', 90000, now=T)
        biscuits, potatoes = 9002901, 9001701

        def feed(*foods):
            return set(loop_day(state, T, PLACED, 80, 55, 12, foods=foods).plan.feed)
        assert feed(biscuits) == {'common_item:9002901'}
        assert feed(potatoes) == {'common_item:9001701'}
        # the order they are ticked in makes no other day
        feed(biscuits, potatoes)
        state.day_plan['feed'] = {'common_item:9001701': 7.}
        assert feed(potatoes, biscuits) == {'common_item:9001701'}
        assert feed(biscuits) == {'common_item:9002901'}

    def test_goods_of_the_mines(self, tmp_path):
        # from ten thousand on a count is rounded and tells no inflow, the game data do
        state = HomeState('test', folder=str(tmp_path))
        state.note_count('common_item:303007', 30000, now=T)
        alone = self.visit(state).plan.lasting
        state.day_plan = {}
        mines = {'gathers': [13013, 13013, 1000]}
        two = loop_day(state, T, PLACED, 80, 55, 12, **mines).plan.lasting
        assert two > alone + 10000
        state.day_plan = {}
        state.empty['13013'] = [T, 'worker', '']
        assert loop_day(state, T, PLACED, 80, 55, 12, **mines).plan.lasting == pytest.approx(alone, abs=1)

    def test_measured_inflow_first(self, tmp_path):
        state = HomeState('test', folder=str(tmp_path))
        iron = 'common_item:303007'
        for day in range(3):
            state.note_count(iron, 1000 + 200 * day, now=T + (day - 2) * 24 * HOUR, comes=True)
        brought = {iron: 5000., 'common_item:301000': 700.}
        inflow = home_stock(state, T, PLACED, 80, brought=brought).inflow
        assert inflow == {iron: 200., 'common_item:301000': 700.}

    def test_plan_of_an_older_version(self, tmp_path):
        # 0.4.41 knew no `lasting`, and a later one may know more
        state = HomeState('test', folder=str(tmp_path))
        state.note_count('common_item:301000', 5000, now=T)
        first = self.visit(state).plan
        del state.day_plan['lasting']
        state.day_plan['coins'] = 1
        assert self.visit(state).plan.coins == first.coins
        state.day_plan['later'] = 5
        assert self.visit(state).plan.coins == first.coins

    def test_week(self):
        # Wednesday 12-23: the week began on Monday 04:00
        assert week_start(T) == int(datetime(2026, 12, 21, 4, tzinfo=SERVER_TZ).timestamp())
        before = datetime(2026, 12, 21, 3, tzinfo=SERVER_TZ).timestamp()
        assert week_start(before) == int(datetime(2026, 12, 14, 4, tzinfo=SERVER_TZ).timestamp())


def test_mined_are_the_four_ores():
    # two of the ids named no item until 12-22: a 空铁矿场 without a kibo was never warned about
    from tasks.home.loop.day import MINED, item_name
    assert [item_name(key) for key in MINED] == ['风铜矿', '闪锡矿', '镜铁矿', '空铁矿']


def test_every_key_of_the_loop_is_an_item():
    import re
    from pathlib import Path

    from tasks.item.keywords import Item
    folder = Path(__file__).parents[2] / 'tasks/home/loop'
    keys = {key for file in folder.glob('*.py') for key in re.findall(r"common_item:(\d+)", file.read_text('utf-8'))}
    assert keys and not [key for key in keys if Item.find_or_none(int(key)) is None]
