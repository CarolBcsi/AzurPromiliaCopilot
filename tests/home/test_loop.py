"""
家园循环模式 (tasks/home/loop): the record, the plan rules and the stoppage hours, and that the mode changes nothing.
"""
import time
from datetime import datetime
from types import SimpleNamespace

import pytest

from alasio.ext.path import PathStr

from module.base.server_day import SERVER_TZ, server_day
from tasks.home.keywords import HomeCooking, HomeProduct
from tasks.home.loop.catalog import CRAFT_SATIETY
from tasks.home.loop.daily import HomeDaily, game_days
from tasks.home.loop.economy import BASE_SATIETY
from tasks.home.loop.plan import (
    HomeParams, Ledger, LoopPlan, Outlook, farm_until, food_need, horizon_hours, idle_cause, loop_plan, next_visit,
    station_cause, station_recipes)
from tasks.home.loop.state import Count, HomeState, Station, fits, output_key
from tasks.home.order_plan import OrderRecord
from tasks.planner.model import Need, Plan, plan_save

HOUR = 3600
T = int(datetime(2026, 12, 22, 12, tzinfo=SERVER_TZ).timestamp())
IRON_ORE, IRON = 'common_item:303007', 'common_item:353005'
STATUE = 'common_item:1200008'
SMELTER = 2020
# Seconds a piece took over the ones of the game data, 12-23..25
PACE = {SMELTER: 0.41, 2021: 0.56, 2023: 0.575}


def batches(smelter, tannery, workshop):
    """[(building, product, amount)] of a visit: ingots and bricks, leather, goods"""
    return [(building, product, amount) for building, row in ((SMELTER, smelter), (2021, tannery), (2023, workshop))
            for product, amount in row.items()]


# ((hour, on the table), (hour, on the table)), {hour: batches of the visit}; 9102001 are the biscuits of the pot
LOGGED_FOOD = [
    (((0, 10356), (10.36, 3261)), {
        0: [(2027, 9102001, 100), (2027, 9101001, 2)],
        1.24: batches({301002: 200, 304005: 28, 304003: 38, 304006: 23}, {308002: 22, 308001: 44},
                      {302002: 200, 800017: 16, 800028: 4, 800027: 100}),
        3.67: batches({301002: 82, 304005: 53, 304003: 29, 304006: 136}, {308002: 37, 308001: 56},
                      {302002: 39, 800017: 7, 800028: 4, 800027: 100}),
        5.74: batches({301002: 200, 304005: 36, 304003: 49, 304006: 4}, {308002: 24, 308001: 40},
                      {800017: 11, 800027: 100, 800024: 12, 800016: 100}),
    }),
    (((0, 11181), (6.89, 4856)), {
        -0.07: batches({301002: 200, 304005: 84, 304003: 4, 306002: 155}, {308002: 55, 308001: 95},
                       {800017: 5, 800028: 57, 800027: 100, 800024: 8}),
        0.21: [(2027, 9102001, 100)],
        3.61: batches({301002: 74, 304005: 65, 304003: 161, 306002: 115}, {308002: 41, 308001: 65},
                      {800017: 19, 800028: 5, 800027: 100, 800024: 5}),
        5.93: batches({301002: 200, 304005: 2, 304003: 33, 304006: 47}, {308002: 2, 308001: 5},
                      {800017: 14, 800028: 100, 800027: 100, 800016: 100}),
    }),
    (((0, 10576), (7.66, 3591)), {
        -0.52: batches({301002: 83, 304005: 32, 304003: 44, 304006: 141}, {308002: 20, 308001: 37},
                       {302002: 57, 800017: 9, 800027: 100, 800024: 10}),
        0.08: [(2027, 9102001, 83)],
        1.66: batches({301002: 200, 304005: 17, 304003: 21, 304006: 51}, {308002: 10, 308001: 17},
                      {800017: 6, 800028: 5, 800027: 100, 800024: 6}),
        3.74: batches({301002: 82, 304005: 57, 304003: 70, 304006: 91}, {308002: 36, 308001: 64},
                      {800017: 4, 800028: 1, 800027: 100, 800016: 100}),
        6.26: batches({301002: 200, 304005: 53, 304003: 38, 306002: 200}, {308002: 33, 308001: 58},
                      {302002: 200, 800017: 13, 800028: 6, 800027: 100}),
    }),
]


@pytest.fixture
def state(tmp_path):
    return HomeState('test', folder=str(tmp_path))


class TestCounts:
    def test_lost_digit_is_not_used(self, state):
        assert state.note_count('coin', 816982, now=T)
        assert not state.note_count('coin', 81698, now=T + HOUR)
        assert state.count('coin') is None
        # the next read fits the old one: the doubt is gone
        assert state.note_count('coin', 817000, now=T + 2 * HOUR)
        assert state.count('coin') == 817000

    def test_second_read_confirms(self, state):
        # the player spent most of it
        state.note_count(IRON_ORE, 9000, now=T)
        assert not state.note_count(IRON_ORE, 300, now=T + HOUR)
        assert state.note_count(IRON_ORE, 320, now=T + 2 * HOUR)
        assert state.count(IRON_ORE) == 320

    def test_rise_needs_a_source(self):
        last = Count(1000, T)
        assert not fits(last, 10000, 4)
        assert fits(last, 10000, 4, due=9000)
        assert fits(last, 1300, 4, flow=1200)
        assert not fits(last, 3000, 4, flow=1200)
        assert not fits(last, -1, 4)

    def test_rounded_count(self, state):
        # 1.5万 and 1.6万 are 15000 and 16000: no 1000 came in for sure
        state.note_count(IRON_ORE, 15000, now=T, comes=True)
        assert state.note_count(IRON_ORE, 16000, now=T + 12 * HOUR, comes=True)
        assert state.flow(IRON_ORE) is None

    @pytest.mark.parametrize('reload', [False, True])
    def test_rounded_count_after_a_batch(self, tmp_path, reload):
        # 尘石 on 12-28: 4.2万, a batch took 855, two hours later 4.2万 again. 41145 was taken for a full number, the
        # read for a doubt, and 尘石砖 was left out of the plan for a day
        stone = 'common_item:301000'
        state = HomeState('test', folder=str(tmp_path))
        state.flows[stone] = (T - 30 * HOUR, 1195)
        for hours, shown, used in [(0, 43000, 570), (3, 43000, 1491), (5.7, 42000, 816), (8.6, 42000, 855),
                                   (10.7, 42000, 633)]:
            assert state.note_count(stone, shown, now=T + hours * HOUR, comes=True)
            state.note_used(stone, used)
            assert state.count(stone) == shown - used
            if reload:
                state.save()
                state = HomeState('test', folder=str(tmp_path))
        # a lost or added digit is still none of it
        for wrong in (4200, 60000, 420000):
            state.counts[stone].doubt = None
            assert not state.note_count(stone, wrong, now=T + 13 * HOUR, comes=True)

    def test_pace_of_a_rounded_count(self, state):
        # 1.2万 and a use of 400 every 4 hours, 200 come in an hour: each read is off by up to half a step, all of them
        # together by no more than that. The rises alone would say twice as much
        have, stone = 12000, 'common_item:301000'
        for visit in range(20):
            shown = (have + 500) // 1000 * 1000
            assert state.note_count(stone, shown, now=T + 4 * HOUR * visit, comes=True)
            assert (state.flow(stone) is None) is (visit < 12)
            state.note_used(stone, 400)
            have += 4 * 200 - 400
        assert state.flow(stone) == pytest.approx(4800, abs=400)
        assert state.came == {}

    def test_rounded_count_that_goes_down(self, state):
        # used elsewhere in small steps: no pace, no dry mine, and the days after are not judged by it
        for visit in range(9):
            state.note_count(IRON_ORE, 19000 - 1000 * visit, now=T + 8 * HOUR * visit, comes=True)
        assert state.flow(IRON_ORE) == 0 and state.flows[IRON_ORE][1] >= -1000
        assert state.dried_up([IRON_ORE]) == []
        # full numbers start a pace of their own
        state.note_count(IRON_ORE, 9684, now=T + 72 * HOUR, comes=True)
        assert state.flow(IRON_ORE) is None and IRON_ORE not in state.flows
        for visit in range(1, 3):
            state.note_count(IRON_ORE, 9684 + 100 * visit, now=T + (72 + 4 * visit) * HOUR, comes=True)
        assert state.flow(IRON_ORE) == 600

    def test_pace_over_many_days(self, state):
        # what came since the last read belongs to its hours when the old days are cut off, else it is 5 % too much
        for visit in range(60):
            state.note_count(IRON_ORE, 100 * visit, now=T + 4 * HOUR * visit, comes=True)
        assert state.flow(IRON_ORE) == pytest.approx(600, abs=2)

    def test_rounded_count_of_a_good_made_here(self, state):
        # 硬木 grows and is made of 软木: what of the steps came in by itself is not told apart. The pace of its full
        # numbers is given up, it sank from 2400 to 178 a day in ten days
        for visit in range(4):
            state.note_count(IRON_ORE, 8000 + 400 * visit, now=T + (4 * visit - 16) * HOUR, comes=True, due=8000)
        assert state.flow(IRON_ORE) == 2400
        for visit in range(20):
            state.note_count(IRON_ORE, 30000 + 1000 * (visit % 2), now=T + 4 * HOUR * visit, comes=True, due=30000)
        assert state.flow(IRON_ORE) is None

    def test_full_number_after_a_batch(self, state):
        # 14620 was read to the last digit: what is left of it is as exact
        state.note_count(IRON_ORE, 14620, now=T)
        state.note_used(IRON_ORE, 620)
        assert state.counts[IRON_ORE].error == 0
        state.note_count(IRON_ORE, 9000, now=T + HOUR)
        assert state.counts[IRON_ORE].error == 0

    def test_record_of_an_older_version(self, tmp_path):
        # no errors in it, three values a count; and an older version finds its three values
        state = HomeState('test', folder=str(tmp_path))
        state.note_count(IRON_ORE, 42000, now=T)
        state.note_used(IRON_ORE, 855)
        state.save()
        data = state.file.load()
        assert data['counts'] == {IRON_ORE: [41145, T, None]} and data['errors'] == {IRON_ORE: 500}
        del data['errors']
        state.file.save(data)
        count = HomeState('test', folder=str(tmp_path)).counts[IRON_ORE]
        assert (count.value, count.error) == (41145, 0)

    def test_own_use_is_no_drop(self, state):
        state.note_count(IRON_ORE, 1000, now=T)
        state.note_used(IRON_ORE, 990)
        assert state.note_count(IRON_ORE, 10, now=T + 60)
        assert state.count(IRON_ORE) == 10

    def test_use_of_done_batches(self, state):
        # more than was read went out: the rest came from the batches done since, the row still at work stays
        rock, piece = output_key(305001), HomeProduct.find(305001).time
        state.note_count(rock, 100, now=T)
        state.note_started(2009, 305001, 100, piece, now=T)
        state.note_started(2009, 305001, 50, piece, now=T)
        assert state.expected(rock, T + 100 * piece) == 200
        state.note_used(rock, 200)
        assert state.expected(rock, T + 100 * piece) == 0
        assert state.expected(rock, T + 150 * piece) == 50

    def test_flow_of_ore_used_every_visit(self, state):
        state.note_count(IRON_ORE, 0, now=T)
        for visit in range(1, 7):
            assert state.note_count(IRON_ORE, 40, now=T + 4 * HOUR * visit, comes=True)
            state.note_used(IRON_ORE, 40)
        assert state.flow(IRON_ORE) == 240

    def test_own_batch_is_no_inflow(self, state):
        # 坚岩 from the mine and from 元素石炉: only what the batch does not explain came in
        rock = 'common_item:301001'
        state.note_count(rock, 1000, now=T, comes=True)
        state.note_started(2009, 305001, 100, 10, now=T)
        assert state.note_count(rock, 1410, now=T + 12 * HOUR, comes=True)
        assert state.flow(rock) == 600
        assert state.pending == {}
        # what the visit logs of the mine
        assert state.came[rock] == (300, 12.)

    def test_dry_mine(self, state):
        copper = 'common_item:303000'
        for visit in range(5):
            state.note_count(IRON_ORE, 40, now=T + 8 * HOUR * visit, comes=True)
            state.note_count(copper, 40 + 100 * visit, now=T + 8 * HOUR * visit, comes=True)
        assert state.dried_up([IRON_ORE, copper, 'common_item:303001']) == [IRON_ORE]
        # not watched long enough
        assert state.dried_up([IRON_ORE], hours=48) == []

    def test_saved(self, tmp_path, state):
        state.note_count('coin', 5, now=T)
        state.note_started(SMELTER, 303005, 10, 20, now=T)
        state.note_seeds([(1, 200)], 9, now=T)
        state.note_board([(1105063, [3], [23])], now=T)
        state.note_visit(T)
        state.save()
        again = HomeState('test', folder=str(tmp_path))
        assert again.count('coin') == 5
        assert again.stations[SMELTER].until == T + 200
        assert again.seed_queue == [(1, 200)] and again.seed_free == 9
        assert again.board == [(1105063, [3], [23])]


class TestStations:
    def test_rows_run_one_after_the_other(self, state):
        state.note_started(SMELTER, 303005, 100, 10, now=T)
        state.note_started(SMELTER, 303005, 50, 10, now=T)
        assert state.stations[SMELTER].until == T + 1500
        # the waiting row reads as a minute: the end counted stays
        state.note_rows(SMELTER, [990, 60], 4, now=T + 10)
        assert state.stations[SMELTER].until == T + 1500
        assert state.stations[SMELTER].free == 2
        state.note_rows(SMELTER, [], 4, now=T + 2000)
        assert state.stations[SMELTER].until == T + 1500

    def test_finished_row(self, state):
        state.note_started(SMELTER, 303005, 100, 10, now=T)
        # done at once, its goods are still in the row: no pace of the kibo, and the row is not free
        state.note_rows(SMELTER, [0], 4, now=T + 10)
        station = state.stations[SMELTER]
        assert (station.speed, station.until, station.free) == (1, T + 10, 3)

    def test_speed_of_the_kibo(self, state):
        piece = HomeProduct.find(305001).time
        state.note_started(SMELTER, 305001, 1000, piece, now=T)
        state.note_rows(SMELTER, [int(400 * piece)], 4, now=T)
        assert state.stations[SMELTER].speed == 0.4
        assert state.stations[SMELTER].until == T + 400 * piece
        state.note_started(SMELTER, 305001, 100, piece, now=T + 500 * piece)
        assert state.stations[SMELTER].until == T + 540 * piece

    @pytest.mark.parametrize('building, rows, shown, pace, end', [
        # 12-25 14:06 to 15:29: (product, pieces, seconds after the first start), the one time shown and when
        (1000, [(800021, 58, 0), (302001, 500, 6), (800013, 3, 12), (800018, 41, 21)], (674, 22), .6, 2130),
        (2004, [(304006, 500, 0), (301002, 500, 6), (304001, 426, 12), (306001, 500, 18)], (981, 19), .333, 2426),
        # 32 flours are done before the panel is left: the time is the one of the second row
        (2014, [(400301, 32, 0), (400401, 500, 11), (400601, 166, 22), (400201, 2, 33)], (499, 33), .333, 700),
        (10001, [(9102001, 100, 0), (9102001, 100, 6), (9102001, 100, 12), (9102001, 100, 18)], (482, 18), .5, 2000),
    ])
    def test_pace_of_a_full_queue(self, state, building, rows, shown, pace, end):
        for product, amount, at in rows:
            state.note_started(building, product, amount, HomeProduct.find(product).time, now=T + at)
        left, at = shown
        done = 4 - len(rows) + (building == 2014)
        state.note_rows(building, [left] + [left + 60 * i for i in range(1, 4 - done)], 4, now=T + at)
        station = state.stations[building]
        assert station.speed == pytest.approx(pace, abs=.006)
        assert station.until - T == pytest.approx(end, rel=.02)

    def test_row_not_read(self, state):
        # 60 stands for a time nobody read: it is no pace, and the end counted stays
        piece = HomeProduct.find(305001).time
        state.note_started(SMELTER, 305001, 500, piece, now=T)
        state.note_rows(SMELTER, [60], 4, now=T + 5)
        assert state.stations[SMELTER].speed == 1 and state.stations[SMELTER].until == T + 500 * piece

    def test_no_pace_of_a_hungry_kibo(self, state):
        piece = HomeProduct.find(305001).time
        state.note_started(SMELTER, 305001, 1000, piece, now=T)
        # an hour later half of it is done: the table may have been empty. The end is known all the same
        state.note_rows(SMELTER, [int(500 * piece)], 4, now=T + 3600)
        assert state.stations[SMELTER].speed == 1
        assert state.stations[SMELTER].until == T + 3600 + 500 * piece
        # a row the player began is in no record
        state.note_rows(SMELTER, [600, 660], 4, now=T + 3700)
        assert state.stations[SMELTER].speed == 1

    def test_visits(self, state):
        for hours in (0, 0.1, 4, 4.2, 12):
            state.note_visit(T + int(hours * HOUR))
        assert [round(g, 1) for g in state.gaps()] == [4.1, 7.8]


class TestRules:
    def test_ledger_order(self):
        ledger = Ledger({IRON_ORE: 100, 'seed:1': None}, keep={IRON_ORE: 5})
        assert ledger.take('food', IRON_ORE, 60) == 60
        assert ledger.take('orders', IRON_ORE, 60) == 35
        assert ledger.take('sales', IRON_ORE, 1) == 0
        # an amount in doubt is nothing to spend
        assert ledger.spare('seed:1') == 0

    def test_horizon(self):
        assert horizon_hours([]) == 12
        assert horizon_hours([4] * 20) == 8
        assert horizon_hours([4] * 17 + [10, 15, 40]) == 10
        assert horizon_hours([60] * 20) == 24

    def test_cause(self, state):
        recipes = [r for r in station_recipes()[SMELTER] if r.cn == '空铁锭']
        ledger = Ledger({IRON_ORE: 2})
        # the ore was never read: nobody looked
        assert station_cause(recipes, ledger, state, 4, 60)[0] == 'not_visited'
        state.note_count(IRON_ORE, 2, now=T)
        assert station_cause(recipes, ledger, state, 4, 60) == ('material', IRON_ORE)
        stocked = Ledger({key: 5000 for key in (IRON_ORE, 'common_item:350006', 'common_item:300000')})
        assert station_cause(recipes, stocked, state, 4, 60)[0] == 'not_visited'
        assert station_cause(recipes, stocked, state, 0, 60) == ('row', '')

    def test_idle_cause(self, state):
        # 料理铺 on 12-24: its queue was done at 01:22, five visits opened it and began nothing
        state.note_started(2027, 9102001, 100, 10, now=T)
        assert idle_cause(state.stations[2027], T + 60) == 'not_visited'
        assert idle_cause(state.stations[2027], T + 9 * HOUR) == 'not_visited'
        state.note_rows(2027, [], 4, now=T + 10 * HOUR)
        assert idle_cause(state.stations[2027], T + 10 * HOUR) == 'not_started'
        # 元素石炉: only seen in the list
        state.note_ribbon(2009, True, 4, now=T)
        assert idle_cause(state.stations[2009], T + HOUR) == 'not_used'

    def test_ribbon(self, state):
        state.note_ribbon(2009, False, 4, now=T)
        assert 2009 not in state.stations
        state.note_ribbon(2009, True, 4, now=T)
        state.note_ribbon(2009, True, 4, now=T + 5 * HOUR)
        station = state.stations[2009]
        assert (station.until, station.free, station.seen, station.time) == (T, 4, T + 5 * HOUR, 0)
        plan = loop_plan(state, T + 6 * HOUR, buildings=[2009], player_level=60)
        assert plan.outlooks[0].stopped(T + 6 * HOUR) and 'station:2009' not in plan.unread
        # the player began something there
        state.note_ribbon(2009, False, 4, now=T + 7 * HOUR)
        assert station.until == T + 7 * HOUR
        # its panel says until when the queue lasts, the ribbon does not end that
        state.note_rows(2020, [HOUR], 4, now=T)
        state.note_ribbon(2020, True, 4, now=T + 60)
        assert state.stations[2020].until == T + HOUR

    def test_farm(self):
        # 368 金麦 of 15 min on 92 plots
        assert farm_until([(1, 368)], 92, T) == T + 4 * 900
        assert farm_until([(1, 184), (0, 184)], 92, T) == T + 4 * 900
        assert farm_until([(1, 368)], 0, T) is None
        assert farm_until([], 92, T) == T

    def test_food(self, state):
        assert food_need(state, T, 10) == 1000
        assert food_need(state, T, 10, HomeParams(eats=1.2)) == 1200
        product = station_recipes()[SMELTER][0]
        state.note_started(SMELTER, product.id, 200, 60, now=T)
        # a queue costs what is made of it until then
        assert food_need(state, T, 10) == 1000 + int(220 * product.satiety)
        assert food_need(state, T, 1) == 100 + int(66 * product.satiety)
        assert state.crafted(T + HOUR, T + 2 * HOUR) == 60 * product.satiety

    def test_food_of_later_visits(self, state):
        # 灵角摆饰, 8 satiety each: a visit every 4 h starts 100
        for visit in range(8):
            state.note_visit(T + visit * 4 * HOUR)
            if visit < 3:
                # half a day is not known yet, the queue alone counts
                assert state.crafts_pace(T + visit * 4 * HOUR) is None
            state.note_started(2023, 800027, 100, 40, now=T + visit * 4 * HOUR)
        now = T + 28 * HOUR
        assert state.crafts_pace(now) == 200
        assert food_need(state, now, 8) == 800 + 1760
        # what the queue holds until then counts if it is more
        state.note_started(2023, 800027, 900, 40, now=now)
        assert food_need(state, now, 4) == 400 + int(1.1 * 4 * 720)
        assert len(state.crafts) == 7 + 1
        # nothing started for a day
        assert food_need(state, now + 40 * HOUR, 8) == 800

    @pytest.mark.parametrize('reads, batches', LOGGED_FOOD)
    def test_logged_table(self, state, reads, batches):
        # what the table lost between two reads, 7 to 10 h of 12-23..25, with the batches started since
        for hours, rows in batches.items():
            for building, product, amount in rows:
                state.stations.setdefault(building, Station(speed=PACE.get(building, 1.)))
                state.note_started(building, product, amount, HomeProduct.find(product).time, now=T + hours * HOUR)
        (start, before), (end, after) = reads
        hours = end - start
        used = BASE_SATIETY * hours + CRAFT_SATIETY * state.crafted(T + start * HOUR, T + end * HOUR)
        assert used == pytest.approx(before - after, rel=0.1)

    def test_next_visit(self):
        def plan(*hours):
            return LoopPlan(now=T, horizon=12, outlooks=[
                Outlook(i, '', None if h is None else T + int(h * HOUR)) for i, h in enumerate(hours)])
        assert next_visit(plan(5, 9), 12) == T + 5 * HOUR
        # one that ends at once waits for the smallest gap, one that stands still does not call
        assert next_visit(plan(0.1, 9), 12) == T + 2 * HOUR
        assert next_visit(plan(-3, None), 12) == T + 12 * HOUR
        assert next_visit(plan(9), 12, reset=T + 3 * HOUR) == T + 3 * HOUR

    def test_plan(self, state):
        state.note_count('satiety', 1800, now=T)
        state.note_rows(SMELTER, [], 4, now=T)
        state.note_started(2004, 303001, 100, 60, now=T)
        state.note_cost('board', 14)
        plan = loop_plan(state, T, buildings=[SMELTER, 2004, 2021], plots=92, player_level=55)
        assert [o.name for o in plan.outlooks] == ['熔炼铺', '熔炉', '耕作小屋', '制革铺']
        assert plan.outlooks[0].stopped(T) and not plan.outlooks[1].stopped(T)
        assert plan.food_have == 1800
        assert plan.unread['board'] == (None, 14)
        assert 'satiety' not in plan.unread and 'seeds' in plan.unread and 'station:2021' in plan.unread

    def test_new_home(self, state):
        # nothing built, nothing read, the level unknown
        plan = loop_plan(state, T)
        assert plan.outlooks == []
        assert plan.next_visit == T + HomeParams().horizon_unknown * HOUR


class TestDaily:
    def test_game_day(self):
        start = datetime(2026, 12, 22, 2, tzinfo=SERVER_TZ).timestamp()
        assert game_days(start, start + 5 * HOUR) == [('2026-12-21', 2.0), ('2026-12-22', 3.0)]
        assert game_days(start, start) == []

    @pytest.mark.skipif(not hasattr(time, 'tzset'), reason='the clock of the process can not be set')
    @pytest.mark.parametrize('zone', ['UTC', 'Asia/Shanghai', 'Asia/Tokyo', 'America/Los_Angeles'])
    def test_clock_of_the_server(self, zone, monkeypatch):
        # 04:00 of the server is 05:00 in Tokyo and the day before in Los Angeles: every PC counts the same day
        from tasks.home.loop.day import week_start
        from tasks.home.loop.notes import next_reset
        reset = int(datetime(2026, 12, 21, 4, tzinfo=SERVER_TZ).timestamp())
        monkeypatch.setenv('TZ', zone)
        time.tzset()
        try:
            assert game_days(reset - HOUR, reset + 2 * HOUR) == [('2026-12-20', 1.0), ('2026-12-21', 2.0)]
            for at in (reset - 1, reset, reset + 5 * HOUR):
                assert game_days(at, at + 1)[0][0] == server_day(at)
            assert week_start(reset - 1) == reset - 7 * 24 * HOUR and week_start(reset) == reset
            assert next_reset(reset - 1) == reset and next_reset(reset) == reset + 24 * HOUR
        finally:
            monkeypatch.undo()
            time.tzset()

    def test_hours(self, tmp_path):
        daily = HomeDaily('test', folder=str(tmp_path))
        before = {SMELTER: ('熔炼铺', T + HOUR, 'material')}
        daily.count(T, before)
        assert daily.days == {}
        daily.count(T + 4 * HOUR, before, table_empty=True, income=18900)
        day = daily.days['2026-12-22']
        assert day['stations'] == {'2020': {'name': '熔炼铺', 'stopped_h': 3.0, 'causes': {'material': 3.0}}}
        assert day['table_empty_h'] == 4.0 and day['income'] == 18900
        daily.save(LoopPlan(now=T, horizon=12, outlooks=[Outlook(SMELTER, '熔炼铺', T, 'material', IRON_ORE)]))
        again = HomeDaily('test', folder=str(tmp_path))
        assert again.days == daily.days
        assert again.now['2020']['stops_by'] == IRON_ORE

    def test_measured(self, tmp_path):
        daily = HomeDaily('test', folder=str(tmp_path))
        # before the loop led nothing is measured, and the hours up to its first visit are not its own
        daily.count(T, {}, begun=[('304003', 900)])
        daily.count(T + 6 * HOUR, {}, ran=True, begun=[('304003', 100), ('800018', 5)])
        assert daily.measured(T + 6 * HOUR) == ({'304003': 100, '800018': 5}, {}, 0.)
        daily.save(LoopPlan(now=T, horizon=12))
        daily = HomeDaily('test', folder=str(tmp_path))
        for day in range(1, 3):
            daily.count(T + (6 + 24 * day) * HOUR, {}, ran=True, begun=[('304003', 100)], handed={STATUE: 38})
        begun, handed, days = daily.measured(T + 54 * HOUR)
        assert (begun['304003'], handed, round(days, 3)) == (300, {STATUE: 76}, 2)
        # a visit that goes on: what it started and the hours since the last one count too
        begun, handed, days = daily.measured(T + 66 * HOUR, [('304003', 50), ('304003', 7)], {STATUE: 1})
        assert (begun['304003'], handed[STATUE], round(days, 3)) == (357, 77, 2.5)
        # the loop off for a day: no hours of it
        daily.count(T + 78 * HOUR, {})
        assert round(daily.measured(T + 90 * HOUR, [])[2], 3) == 2
        # two weeks away: it still makes what it made before
        begun, _, days = daily.measured(T + 14 * 24 * HOUR)
        assert (begun['304003'], round(days, 3)) == (300, 2)
        # of a longer time the last seven days it led count
        for day in range(14, 21):
            daily.count(T + (24 * day) * HOUR, {}, ran=True)
            daily.count(T + (24 * day + 6) * HOUR, {}, ran=True, begun=[('304003', 1)])
        assert daily.measured(T + (24 * 20 + 6) * HOUR)[0]['304003'] == 7

    def test_eats(self, tmp_path):
        # satiety gone over satiety expected; a few hours tell nothing, and one wild day is none to plan by
        daily = HomeDaily('test', folder=str(tmp_path))
        daily.count(T, {}, eaten=(9., 17930, 15422.))
        assert daily.eats(T) == 1.
        daily.count(T + 24 * HOUR, {}, eaten=(6., 5000, 4578.))
        assert daily.eats(T + 24 * HOUR) == pytest.approx(22930 / 20000)
        daily.count(T + 24 * HOUR, {}, eaten=(6., 90000, 4000.))
        assert daily.eats(T + 24 * HOUR) == 1.5
        # two weeks later it is not known any more
        assert daily.eats(T + 14 * 24 * HOUR) == 1.

    def test_mode_off_for_days(self, tmp_path):
        # nothing is written with the mode off, the record still says the loop led: the days between are not its own
        daily = HomeDaily('test', folder=str(tmp_path))
        daily.count(T, {}, ran=True)
        daily.count(T + 6 * HOUR, {}, ran=True)
        assert daily.measured(T + 10 * HOUR)[2] == pytest.approx(10 / 24)
        assert daily.measured(T + 100 * HOUR)[2] == pytest.approx(6 / 24)
        daily.count(T + 100 * HOUR, {}, ran=True)
        daily.count(T + 101 * HOUR, {}, ran=True)
        assert daily.measured(T + 101 * HOUR)[2] == pytest.approx(7 / 24)

    def test_kept(self, tmp_path):
        daily = HomeDaily('test', folder=str(tmp_path))
        for i in range(1, 32):
            daily.day(f'2026-12-{i:02d}')
        daily.save(LoopPlan(now=T, horizon=12))
        assert len(daily.days) == 30 and '2026-12-01' not in daily.days


class Chores:
    """Readers of the chores with fixed results"""
    board = [(SimpleNamespace(id=1105063, cn=''), 3, 23)]

    def order_demands(self):
        return self.board

    def get_order_coin(self, record=True):
        return 816982

    def panel_finish_times(self):
        return [120, 60]

    def produce_building(self, building, plan):
        return self.panel_finish_times()

    def cook_card_seen(self, recipe, materials, stars):
        pass

    def get_hub_satiety(self):
        return self.satiety

    satiety = (1800, 30700)

    # two orders on the board, one pays 260,000; an order may be refused, a sale not be confirmed
    done = True

    def order_cards(self):
        pays = [SimpleNamespace(reward=(('currency', 103, n), ('common_item', 5, 9)),
                                needs=(('common_item', 1200008, 38), ('common_item', 400103, 2)))
                for n in (40000, 260000)]
        return [(600, 200, pays[0], 1, 1), (600, 340, pays[1], 1, 1)]

    def order_income(self, button):
        return None

    def order_submit_one(self, button):
        self.income = self.order_income(button)
        return self.done

    def sale_one(self, offer, used):
        return self.done

    def home_level(self):
        return SimpleNamespace(table_food_max=27700)


def main_days(tmp_path):
    return HomeDaily('test', folder=str(tmp_path)).days.values()


def task(mode, tmp_path, monkeypatch):
    from tasks.home.loop import notes

    class Task(notes.HomeLoopNotes, Chores):
        pass

    switches = {('Home', 'HomeLoop', 'Mode'): mode, ('HomeProduce', 'Scheduler', 'Enable'): True}
    main = Task()
    main.config = SimpleNamespace(
        is_template_config=False, config_name='test', task='HomeProduce',
        cross_get=lambda task, group, arg, default=None: switches.get((task, group, arg), default))
    monkeypatch.setattr(notes, 'HomeState', lambda config: HomeState('test', folder=str(tmp_path)))
    monkeypatch.setattr(notes, 'HomeDaily', lambda config: HomeDaily('test', folder=str(tmp_path)))
    monkeypatch.setattr(notes, 'known_player_level', lambda config, default=0: 55)
    monkeypatch.setattr('tasks.home.building.BuildingLayoutRecord.for_config',
                        lambda config: SimpleNamespace(slots={1: SMELTER, 2: 2014}))
    # no event, whatever the day is
    monkeypatch.setattr('tasks.event.record.event_keep', lambda config: {})
    return main


class TestNotes:
    def visit(self, main):
        main.loop_begin()
        out = (main.order_demands(), main.get_order_coin(), main.get_hub_satiety(),
               main.produce_building(SimpleNamespace(id=SMELTER), []))
        return out, main.loop_end('HomeProduce')

    def test_off_reads_the_same_and_writes_nothing(self, tmp_path, monkeypatch):
        off, plan = self.visit(task('off', tmp_path, monkeypatch))
        assert plan is None
        assert list(tmp_path.iterdir()) == []
        dry, plan = self.visit(task('dry_run', tmp_path, monkeypatch))
        assert dry == off
        assert sorted(p.name for p in tmp_path.iterdir()) == ['test.home_loop.json', 'test.home_state.json']

    def test_dry_run(self, tmp_path, monkeypatch):
        main = task('dry_run', tmp_path, monkeypatch)
        _, plan = self.visit(main)
        # the mill is placed, its task is off: the player's switches stay in force
        assert [o.building for o in plan.outlooks] == [SMELTER]
        assert plan.food_have == 1800
        assert set(plan.unread) == set()

    def test_fault_does_not_stop_the_chore(self, tmp_path, monkeypatch):
        from tasks.home.loop import notes

        def broken(*args, **kwargs):
            raise KeyError('x')

        main = task('dry_run', tmp_path, monkeypatch)
        monkeypatch.setattr(notes, 'loop_day', broken)
        _, plan = self.visit(main)
        assert plan is None and main.loop_state is None

    def test_other_records(self, tmp_path, monkeypatch):
        # 星质原液 and 凝形晶核 are on no card of the chores: the bag as Planner read it, 月麻 as the board showed it
        monkeypatch.setattr('module.config.config_file.env.PROJECT_ROOT', PathStr(str(tmp_path)))
        (tmp_path / 'config').mkdir()
        now = int(time.time())
        main = task('dry_run', tmp_path, monkeypatch)
        record = OrderRecord(main.config)
        record.update({('common_item', 305901): 82, ('common_item', 302011): 4, ('common_item', 353005): 7},
                      now=now - 3 * HOUR)
        record.save()
        plan = Plan(time=now - HOUR, stock={('common_item', 302011): 902, ('common_item', 302024): 9803,
                                            ('common_item', 1520005): 24},
                    needs=[Need(('common_item', ident), amount, 'a', 'gear')
                           for ident, amount in ((302024, 40), (302024, 32), (1520005, 9), (353005, 6))],
                    spent={('common_item', 302011): 2})
        plan_save(main.config, plan)
        main.loop_begin()
        main.loop_state.note_count('common_item:302024', 9500, now=now)
        main.loop_records()
        counts = {key: main.loop_state.count(key) for key in main.loop_state.counts}
        # an ingot is made here, its cards know it better; what was read after the record stays
        assert counts == {'common_item:305901': 82, 'common_item:302011': 900, 'common_item:302024': 9500}
        # the gear of the characters takes some, of what a building makes as well
        assert main.loop_needs == {'common_item:302024': 72, 'common_item:353005': 6}
        # full cards of the order board: 500 蜜汁 of an unknown amount are no count, 50 月麻 nothing new to 82 of them,
        # 1000 星质原液 are more than there were
        record.update({}, {('common_item', 360005): 500, ('common_item', 305901): 50, ('common_item', 302011): 1000},
                      now=now)
        record.save()
        main.loop_records()
        assert main.loop_state.count('common_item:360005') is None
        assert main.loop_state.count('common_item:305901') == 82
        assert main.loop_state.count('common_item:302011') == 1000
        # 80 蜜汁 and then 12,000 on a card: 500 or more fits the read in doubt and does not take its place
        main.loop_state.note_count('common_item:360005', 80, now=now - 2 * HOUR)
        main.loop_state.note_count('common_item:360005', 12000, now=now - HOUR)
        main.loop_records()
        honey = main.loop_state.counts['common_item:360005']
        assert (honey.value, honey.doubt) == (80, 12000)
        assert main.loop_state.note_count('common_item:360005', 12000, now=now)
        # a bag not read to its end
        plan.time, plan.stock_full = now + HOUR, False
        plan_save(main.config, plan)
        main.loop_records()
        assert main.loop_state.count('common_item:302024') == 9500

    def test_goods_of_an_event(self, tmp_path, monkeypatch):
        # 栗栗花的大计划 asks for 5 白糖 on its last day: the 5 there are for it, a sixth may be cooked
        monkeypatch.setattr('module.config.config_file.env.PROJECT_ROOT', PathStr(str(tmp_path)))
        (tmp_path / 'config').mkdir()
        main = task('dry_run', tmp_path, monkeypatch)
        monkeypatch.setattr('tasks.event.record.event_keep', lambda config: {
            ('common_item', 360004): 5, ('common_item', 302024): 5})
        plan_save(main.config, Plan(time=int(time.time()), needs=[Need(('common_item', 302024), 40, 'a', 'gear')]))
        main.loop_begin()
        main.loop_records()
        assert main.loop_kept() == {'common_item:360004': 5, 'common_item:302024': 45}
        # handed in, or the event is over
        monkeypatch.setattr('tasks.event.record.event_keep', lambda config: {})
        main.loop_records()
        assert main.loop_kept() == {'common_item:302024': 40}

    def test_dish_card(self, tmp_path, monkeypatch):
        main = task('dry_run', tmp_path, monkeypatch)
        main.loop_begin()
        # 金麦腿扒千层: the stars of the flours are not read, 新鲜的兽肉 has none
        main.cook_card_seen(HomeCooking.find(1018), [(0, 4), (22, 6), (147, 4), (5452, 1)], [0, 0, 0, 0])
        assert {key: main.loop_state.count(key) for key in main.loop_state.counts} == {'common_item:308000': 5452}
        main.cook_card_seen(HomeCooking.find(1018), [(0, 4)], [1])
        assert len(main.loop_state.counts) == 1
        main.cook_card_seen(HomeCooking.find(1051), [(6215, 4)], [1])
        main.cook_card_seen(HomeCooking.find(1051), [(101, 4)], [5])
        # 新鲜的兽肉 comes in one star, a second one seen on its picture is none
        main.cook_card_seen(HomeCooking.find(1018), [(0, 4), (22, 6), (147, 4), (5452, 1)], [0, 0, 0, 2])
        main.cook_card_seen(HomeCooking.find(1051), [(77, 4)], [0])
        assert main.loop_state.count('common_item:400101') == 6215
        assert main.loop_state.count('common_item:400105') == 101 and len(main.loop_state.counts) == 3

    def test_income(self, tmp_path, monkeypatch):
        # past a million the balance says 1m before and after: orders and sales are counted by their own amounts
        button = SimpleNamespace(area=(601, 456, 700, 480))
        offer = SimpleNamespace(proceeds=49950, item=('common_item', 1200008), count=185)
        main = task('dry_run', tmp_path, monkeypatch)
        main.loop_begin()
        main.loop_state.note_count('common_item:1200008', 200)
        assert main.order_submit_one(button) and main.sale_one(offer, 0)
        assert main.loop_income == 260000 + 49950 and main.income == 260000
        # the stack is gone from the record, no card has to be read for that
        assert main.loop_state.count('common_item:1200008') == 15
        # what the order took, the stars of a crop as one
        assert main.loop_handed == {'common_item:1200008': 38, 'common_item:400101': 2}
        main.done = False
        assert not main.order_submit_one(button) and not main.sale_one(offer, 0)
        assert main.loop_income == 260000 + 49950 and main.loop_handed['common_item:1200008'] == 38
        main.done = True
        assert main.order_submit_one(SimpleNamespace(area=(100, 100, 200, 120))) and main.income is None
        assert main.loop_income == 260000 + 49950

    def test_income_off(self, tmp_path, monkeypatch):
        main = task('off', tmp_path, monkeypatch)
        main.order_cards = None
        main.loop_begin()
        assert main.order_submit_one(SimpleNamespace(area=(601, 456, 700, 480)))
        assert main.sale_one(SimpleNamespace(proceeds=49950), 0)
        assert main.loop_income == 0

    def test_eaten(self, tmp_path, monkeypatch):
        # what the table lost since the last read beside what the plan expects, a day
        main = task('dry_run', tmp_path, monkeypatch)
        self.visit(main)
        state = HomeState('test', folder=str(tmp_path))
        state.counts['satiety'].time -= 2 * HOUR
        state.save()
        self.visit(main)
        # the batches before the first visit were not noted: nothing to judge by
        assert main.loop_eaten == (0., 0, 0)
        state = HomeState('test', folder=str(tmp_path))
        state.counts['satiety'].time -= 2 * HOUR
        state.crafts_since -= 4 * HOUR
        state.crafts = [(time.time() - 3 * HOUR, time.time() + HOUR, 4000)]
        state.save()
        main.satiety = (600, 30700)
        self.visit(main)
        hours, eaten, expected = next(iter(main_days(tmp_path)))['eaten']
        assert (hours, eaten) == (pytest.approx(2, abs=0.05), 1200)
        assert expected == pytest.approx(200 + 1.1 * 2000, rel=0.02)
        assert next(iter(main_days(tmp_path)))['eaten_worst'] == [hours, eaten, expected]
        # food came on the table, or none is left: neither tells what was eaten
        for satiety in (9000, 0):
            main.satiety = (satiety, 30700)
            self.visit(main)
            assert main.loop_eaten == (0., 0, 0)

    def test_capacity_misread(self, tmp_path, monkeypatch):
        main = task('dry_run', tmp_path, monkeypatch)
        main.satiety = (2912, 3070)
        _, plan = self.visit(main)
        assert plan.food_have is None
        assert 'satiety' in plan.unread


def test_week_counter(state):
    # LoopCoins: the counter the last visit left, and the last one read
    from tasks.home.loop.notes import HomeLoopNotes

    class Sale:
        def sale_used(self):
            return next(self.reads)

    class Task(HomeLoopNotes, Sale):
        pass

    main = Task()
    main.loop_state = state
    state.note_count('sold', 1000)
    main.reads = iter([1000, 317980, None])
    assert [main.sale_used() for _ in range(3)] == [1000, 317980, None]
    assert main.loop_week == (1000, 317980)


def test_tasks_note():
    # the notes wrap the readers of every home task, and the readers they wrap exist
    from tasks.home import home
    from tasks.home.loop.notes import HomeLoopNotes
    from tasks.home.loop.run import HomeLoopRun
    for cls in (home.Home, home.HomeCookTask, home.HomeMillTask, home.HomeHatchTask, home.HomeProduceTask):
        assert cls.__mro__[1:3] == (HomeLoopRun, HomeLoopNotes)
    wraps = {'get_food_satiety': home.Home, 'farm_plant': home.Home, 'seed_stocks': home.Home,
             'seed_queue': home.Home, 'order_demands': home.HomeProduceTask, 'produce_recipe': home.HomeProduceTask,
             'produce_building': home.HomeProduceTask, 'cook_open': home.HomeCookTask, 'mill_card': home.HomeMillTask,
             'mill_open': home.HomeMillTask, 'panel_finish_times': home.HomeCookTask,
             'produce_rest': home.HomeProduceTask}
    for name, cls in wraps.items():
        assert any(name in vars(base) for base in cls.__mro__[3:]), name
