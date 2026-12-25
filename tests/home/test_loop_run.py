"""
家园循环模式 at work (tasks/home/loop/run.py): the rows it fills, what it sells, and that it does nothing unless it is
on
"""
import time
from types import SimpleNamespace

import pytest

from tasks.home.base import home_guide_leads
from tasks.home.keywords import HomeProduct
from tasks.home.loop import notes, run
from tasks.home.loop.day import home_stock
from tasks.home.loop.run import HomeLoopRun
from tasks.home.loop.state import HomeState
from tasks.home.sale import sale_name

HOUR = 3600
SMELTER, WORKSHOP = 2020, 2023
# 镜铁锭: 3 镜铁矿 and 木炭; 坚岩砖: 3 坚岩
INGOT, INGOT_KEY = HomeProduct.find(304003), 'common_item:353002'
ORE, CHARCOAL, ROCK = 303004, 350006, 301001
# 5 锋锐利喙 and an ingot are a 锋喙契印
BEAK = 302020
PLENTY = {ORE: 5000, CHARCOAL: 5000, ROCK: 5000, BEAK: 5000}
# 铁艺花园雕塑 and the order of 38
STATUE, STATUES = 'common_item:1200008', 1104061


class Hands:
    """The buildings of the list: rows, and what is started in them"""
    rows = 4
    # What produce_recipe() returns first: so many made at most, None if the start is not confirmed
    most = 10 ** 6

    def __init__(self):
        self.done = []
        self.free = {}
        self.device = SimpleNamespace(screenshot=lambda: None)
        self.produce_made = 0

    def produce_rest(self, reserves, reserve):
        return []

    def building_list_open(self):
        self.done.append('list')

    def building_layout(self):
        slots = {SMELTER: [5], WORKSHOP: [2]}
        return SimpleNamespace(slots_of=lambda building: slots.get(building, []))

    def building_goto(self, building):
        return building.id

    def produce_open_tile(self, building, tile):
        self.done.append(building.id)
        self.open = building.id

    def panel_idle_rows(self):
        return self.free.get(self.open, self.rows)

    def panel_finish_times(self):
        return [600] * (self.rows - self.panel_idle_rows())

    def produce_recipe(self, building, recipe, want, reserve, reserves=None, guide=False, amount=None):
        assert want is None and guide
        self.done.append((recipe.id, amount))
        self.reserves = reserves
        if self.most is None:
            return None, None, []
        self.free[self.open] = self.panel_idle_rows() - 1
        return min(amount, self.most), None, [(5000, need) for _, _, need in recipe.materials]

    def ui_goto(self, page):
        self.done.append('back')


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.setattr(notes, 'HomeState', lambda config: HomeState('test', folder=str(tmp_path)))
    monkeypatch.setattr(notes, 'known_player_level', lambda config, default=0: 55)
    monkeypatch.setattr('tasks.home.building.BuildingLayoutRecord.for_config',
                        lambda config: SimpleNamespace(slots={5: SMELTER, 2: WORKSHOP}))
    monkeypatch.setattr(HomeLoopRun, 'loop_records', lambda self: None)
    # without a kitchen and a farm there is no food, and nothing is made
    monkeypatch.setattr(HomeLoopRun, 'loop_placed', lambda self: {SMELTER: 1, WORKSHOP: 1, 2027: 1})
    monkeypatch.setattr(HomeLoopRun, 'loop_plots', lambda self: 80)
    monkeypatch.setattr(HomeLoopRun, 'loop_foods', lambda self: None)

    class Task(HomeLoopRun, Hands):
        pass

    def make(mode='run', guide=False, **switches):
        values = {('Home', 'HomeLoop', 'Mode'): mode, ('Home', 'Home', 'CoinGuide'): guide,
                  ('HomeProduce', 'Scheduler', 'Enable'): True}
        values.update({('HomeProduce', 'HomeProduce', key): value for key, value in switches.items()})
        main = Task()
        main.config = SimpleNamespace(
            is_template_config=False, config_name='test', task='HomeProduce',
            cross_get=lambda task, group, arg, default=None: values.get((task, group, arg), default))
        main.loop_begin()
        return main

    return make


def stock(main, counts):
    now = int(time.time())
    for ident, value in counts.items():
        main.loop_state.note_count(f'common_item:{ident}', value, now=now)
    for building in (SMELTER, WORKSHOP):
        main.loop_state.note_rows(building, [], 4, now=now)


class TestProduction:
    @pytest.mark.parametrize('mode', ['off', 'dry_run'])
    def test_not_on(self, make, mode):
        main = make(mode)
        if main.loop_state is not None:
            stock(main, PLENTY)
        assert main.produce_rest({}, 100) == []
        assert main.done == []

    def test_rows_are_filled(self, make):
        main = make()
        stock(main, PLENTY)
        finish = main.produce_rest({('common_item', ORE): 38}, 100)
        # the smelter only: the workshop waits for its ingots, the kitchen has a task of its own
        assert main.done[:2] == ['list', SMELTER] and main.done[-1] == 'back'
        batches = main.done[2:-1]
        assert {product for product, _ in batches} == {INGOT.id, 306002}
        assert 0 < len(batches) <= 4 and len(finish) == len(batches)
        assert all(HomeProduct.find(product).limit >= amount > 0 for product, amount in batches)
        assert main.produce_made == sum(amount for _, amount in batches)
        # what the orders still take, and what the player keeps of every good no building makes
        assert main.reserves[('common_item', ORE)] == 38
        assert main.reserves[('common_item', BEAK)] == 100

    def test_what_a_batch_takes(self, make, monkeypatch):
        lines = []
        monkeypatch.setattr(run.logger, 'attr', lambda name, text: lines.append(f'[{name}] {text}'))
        main = make()
        stock(main, PLENTY)
        main.produce_rest({('common_item', ORE): 38}, 100)
        lines = [line for line in lines if line.startswith('[LoopBatch]')]
        assert len(lines) == len(main.done) - 3
        assert any('镜铁矿 5000 - ' in line and 'keeps 38' in line for line in lines)

    @pytest.mark.parametrize('beaks, crafts', [(138, False), (5000, True)])
    def test_reserve_is_kept(self, make, beaks, crafts):
        main = make()
        stock(main, {353002: 5000, BEAK: beaks})
        main.produce_rest({('common_item', BEAK): 38}, 100)
        # 锋喙契印
        assert (800028 in [step[0] for step in main.done if isinstance(step, tuple)]) == crafts

    def test_unconfirmed_start_is_the_last(self, make):
        main = make()
        main.most = None
        stock(main, PLENTY)
        main.produce_rest({}, 100)
        assert len([step for step in main.done if isinstance(step, tuple)]) == 1
        assert main.produce_made == 0 and main.done[-1] == 'back'

    def test_fault_of_the_plan(self, make, monkeypatch):
        main = make()
        monkeypatch.setattr(notes, 'loop_day', lambda *args, **kwargs: {}['x'])
        assert main.produce_rest({}, 100) == [] and main.loop_sale_goods() == {}
        assert main.done == []


class TestSale:
    def names(self, main):
        return {price.cn: usual for price, usual in main.loop_sale_goods().values()}

    def test_handicrafts(self, make):
        main = make()
        stock(main, {1200008: 100, 1200028: 400, 9002601: 80, 353005: 900})
        sold = self.names(main)
        # food of the player and materials stay
        assert set(sold) == {'铁艺花园雕塑', '新芽塔香'}
        assert all(name == sale_name(name) for name in main.loop_sale_goods())
        # of an order on the board
        main.loop_state.note_board([(STATUES, [100], [38])])
        assert set(self.names(main)) == {'新芽塔香'}

    def test_dishes_of_the_guide(self, make):
        # cooked for the sale by the guide mode only, at the marked-up price
        sold = self.names(make(guide=True))
        assert sold and not any(sold.values())
        assert self.names(make()) == {}


class TestState:
    def test_rows(self, tmp_path):
        state = HomeState('test', folder=str(tmp_path))
        now = int(time.time())
        state.note_count(INGOT_KEY, 50, now=now)
        for amount in (100, 40):
            state.note_started(SMELTER, INGOT.id, amount, INGOT.time, now=now)
        first, second = INGOT.time * 100, INGOT.time * 40
        assert state.rows_left(SMELTER, now) == [(INGOT.id, 100), (INGOT.id, 40)]
        assert state.rows_free(SMELTER, 4, now) == 2
        assert state.expected(INGOT_KEY, now) == 50
        later = now + first + second / 2
        assert state.rows_left(SMELTER, later) == [(INGOT.id, 40)]
        assert state.rows_free(SMELTER, 4, later) == 3
        assert state.expected(INGOT_KEY, later) == 150
        end = now + first + second + 1
        assert state.rows_left(SMELTER, end) == [] and state.rows_free(SMELTER, 4, end) == 4
        assert state.expected(INGOT_KEY, end) == 190
        assert state.expected(f'common_item:{ORE}', end) is None

    def test_queue_of_the_player(self, tmp_path):
        # not started here: known by its free rows until it is done
        state = HomeState('test', folder=str(tmp_path))
        now = int(time.time())
        state.note_rows(SMELTER, [600, 1200], 4, now=now)
        assert state.rows_free(SMELTER, 4, now) == 2
        assert state.rows_free(SMELTER, 4, now + 1300) == 4

    def test_orders_of_the_player(self, tmp_path):
        state = HomeState('test', folder=str(tmp_path))
        state.note_board([(STATUES, [0], [38])])
        now = int(time.time())
        assert state.board_needs() == {STATUE: 38}
        assert [coins for _, _, coins in home_stock(state, now, {}, 0).orders] == [260000]
        assert len(home_stock(state, now, {}, 0, ranks=[3]).orders) == 1
        assert home_stock(state, now, {}, 0, ranks=[1, 2]).orders == []


def test_ranks(make):
    assert make().loop_ranks() == [3, 2, 1]
    assert make(Orders='high > normal').loop_ranks() == [3, 1]
    assert make(Orders=['middle']).loop_ranks() == [2]


def test_who_leads(make):
    assert home_guide_leads(make('off', guide=True).config)
    assert home_guide_leads(make('dry_run', guide=True).config)
    assert not home_guide_leads(make('run', guide=True).config)
    assert not home_guide_leads(make('off').config)
