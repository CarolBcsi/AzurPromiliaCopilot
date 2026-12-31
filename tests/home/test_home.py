import math
from types import SimpleNamespace
from typing import NamedTuple

import pytest
from alasio.testing.screenshot import image

from assets.home.cook.asset import COOK_START
from assets.home.farm.asset import FARM_COLLECT, SEED_DEPOSIT, SEED_SLOT_EMPTY
from assets.home.hub.asset import HOME_COLLECT, HOME_COLLECT_RANCH
from module.base.server_day import server_day
from module.exception import (
    ChestKeptError, EmulatorNotRunningError, FieldCombatBlockedError, GameBugError, GameNotRunningError,
    GamePageUnknownError, GameStuckError, GameTooManyClickError, GuideWaitsError, RequestHumanTakeover, TaskStop)
from tasks.base.page import (
    page_home, page_home_building, page_home_cook, page_home_farm, page_home_food, page_home_order, page_home_seed,
    page_main, page_menu)
from tasks.home.panel import OCR_PANEL_STOCK
from tasks.home.feed import OCR_FOOD_SATIETY
from tasks.home.home import Home
from tasks.home.keywords import HomeSeed
from tasks.home.order import OCR_ORDER_COIN, OCR_ORDER_COUNT


WHEAT = HomeSeed.find('普通金麦种子')


def ocr(main, o):
    return o.ocr_single_line(main.device.image)


class TestPage:
    @image('base/menu.webp')
    def test_menu_entry(self, main: Home):
        from assets.home.hub.asset import MENU_GOTO_HOME
        assert main.appear(MENU_GOTO_HOME)
        assert main.ui_get_current_page() == page_menu

    @image('home/hub.webp')
    def test_hub(self, main: Home):
        assert main.ui_get_current_page() == page_home
        assert main.appear(HOME_COLLECT)
        assert main.appear(HOME_COLLECT_RANCH)
        assert main.get_hub_satiety() == (25, 12100)
        assert main.get_hub_chips() == {'workers': 3, 'plots': 12, 'pasture': 3}

    @image('home/hub_low_food.webp')
    def test_hub_low_food(self, main: Home):
        assert main.ui_get_current_page() == page_home

    @image('home/order_top.webp')
    def test_order(self, main: Home):
        assert main.ui_get_current_page() == page_home_order

    @image('home/food.webp')
    def test_food(self, main: Home):
        assert main.ui_get_current_page() == page_home_food

    @image('home/farm_ready.webp')
    def test_farm(self, main: Home):
        assert main.ui_get_current_page() == page_home_farm

    @image('home/seed_empty.webp')
    def test_seed(self, main: Home):
        assert main.ui_get_current_page() == page_home_seed

    @image('home/building.webp')
    def test_building(self, main: Home):
        assert main.ui_get_current_page() == page_home_building

    @image('home/cook_finished.webp')
    def test_cook(self, main: Home):
        assert main.ui_get_current_page() == page_home_cook

    @image('home/harvest.webp')
    def test_harvest_is_not_a_page(self, main: Home):
        for page in (page_main, page_menu, page_home):
            assert not main.ui_page_appear(page)
        assert main.handle_home_popup()

    @image('home/hub_particle_cap.webp')
    def test_particle_cap(self, main: Home):
        # 上限已满 over the hub after the basket (issue #54, the reporter's frame): 确认 collects the rest
        assert not main.ui_page_appear(page_home)
        assert main.handle_particle_cap()
        assert [c.name for c in main.device.clicks] == ['POPUP_CONFIRM']

    @image('home/labour_dialog_riding.webp')
    def test_particle_cap_other_dialog(self, main: Home):
        # any other 提示 is left alone
        assert not main.handle_particle_cap()
        assert not main.device.clicks

    @image('home/upgrade.webp')
    def test_upgrade(self, main: Home):
        assert not main.ui_page_appear(page_home)
        assert main.handle_home_popup()


class TestOrder:
    @image('home/order_top.webp')
    def test_top(self, main: Home):
        assert ocr(main, OCR_ORDER_COIN) == 22890
        assert ocr(main, OCR_ORDER_COUNT) == (8, 7, 15)
        buttons = main.iter_order_submit()
        assert len(buttons) == 1
        x, y = buttons[0].button.center()
        assert abs(x - 936) < 10 and abs(y - 392) < 10

    @image('home/order_bottom.webp')
    def test_bottom(self, main: Home):
        buttons = main.iter_order_submit()
        assert len(buttons) == 1
        x, y = buttons[0].button.center()
        assert abs(x - 1138) < 10 and abs(y - 571) < 10


class TestFeed:
    @image('home/food.webp')
    def test_food(self, main: Home):
        assert ocr(main, OCR_FOOD_SATIETY) == (25, 12375, 12400)


class TestFarm:
    @image('home/farm_ready.webp')
    def test_ready(self, main: Home):
        assert main.appear(FARM_COLLECT)

    @image('home/farm_empty.webp')
    def test_empty(self, main: Home):
        assert not main.appear(FARM_COLLECT)

    @image('home/seed_empty.webp')
    def test_seed_empty(self, main: Home):
        assert main.appear(SEED_SLOT_EMPTY)
        assert main.get_seed_stock(main.seed_stack(WHEAT)) == 448
        assert not main.appear(SEED_DEPOSIT)

    @image('home/seed_queued.webp')
    def test_seed_queued(self, main: Home):
        assert not main.appear(SEED_SLOT_EMPTY)
        assert main.get_seed_stock(main.seed_stack(WHEAT)) == 432

    @image('home/seed_quantity.webp')
    def test_seed_quantity(self, main: Home):
        assert main.ui_get_current_page() == page_home_seed
        assert main.appear(SEED_DEPOSIT)
        assert main.get_seed_card() == WHEAT


class TestCook:
    @image('home/cook_finished.webp')
    def test_finished(self, main: Home):
        rows = main.panel_finished_rows()
        assert len(rows) == 1
        x, y = rows[0].button.center()
        assert abs(x - 316) < 8 and abs(y - 386) < 8
        assert main.panel_idle_rows() == 3
        assert main.appear(COOK_START)
        assert ocr(main, OCR_PANEL_STOCK) == 0
        # the quantity row of a dish, 12 px above the one of goods
        assert main.panel_quantity_row() == 549
        assert ocr(main, main.panel_quantity_ocr(549)) == 1
        assert main.panel_materials([4]) == [(5, 4)]

    @image('home/cook_idle.webp')
    def test_idle(self, main: Home):
        assert main.panel_finished_rows() == []
        assert main.panel_idle_rows() == 4
        # read as "974" on the plain area
        assert main.panel_materials([4]) == [(9, 4)]

    @image('home/cook_idle_2.webp')
    def test_idle_2(self, main: Home):
        assert ocr(main, OCR_PANEL_STOCK) == 2
        # read as "7674" on the plain area
        assert main.panel_materials([4]) == [(76, 4)]


class TestLive:
    @image('home/hub_wide_satiety.webp')
    def test_hub_wide_satiety(self, main: Home):
        # 2000/18700 is wider than the counter used to be, the old box read "2000/1870"
        assert main.ui_get_current_page() == page_home
        assert main.get_hub_satiety() == (2000, 18700)
        assert main.get_hub_chips() == {'workers': 8, 'plots': 32, 'pasture': 9}

    @image('home/hub_no_basket.webp')
    def test_hub_no_basket(self, main: Home):
        # the baskets are gone when there is nothing to collect
        assert main.ui_get_current_page() == page_home
        assert not main.appear(HOME_COLLECT)
        assert not main.appear(HOME_COLLECT_RANCH)
        assert main.get_hub_satiety() == (50, 17700)

    @image('home/cook_tab_all.webp')
    def test_recipe_grid(self, main: Home):
        from tasks.home.keywords import HomeCooking
        biscuit = HomeCooking.find('小份波波饼')
        assert not main.panel_selected(biscuit.cn)
        assert main.panel_selected(HomeCooking.find('玉米煎饼').cn)
        # 全部, the second of the five tabs
        from tasks.home.cook import COOK_TAB_ALL, COOK_TABS
        from tasks.home.panel import PanelTabs
        assert PanelTabs(COOK_TABS).get(main) == COOK_TAB_ALL
        cell = main.panel_recipe_cell(biscuit.cn)
        x, y = cell.button.center()
        assert abs(x - 429) < 20 and abs(y - 475) < 25
        # a caption merged with its neighbour by the detector
        cell = main.panel_recipe_cell('红萝排骨汤')
        x, _ = cell.button.center()
        assert abs(x - 745) < 25

    @image('home/food_fed.webp')
    def test_food_fed(self, main: Home):
        assert ocr(main, OCR_FOOD_SATIETY)[::2] == (500, 17700)

    @image('home/order_none.webp')
    def test_order_none(self, main: Home):
        assert main.ui_get_current_page() == page_home_order
        assert main.iter_order_submit() == []
        assert ocr(main, OCR_ORDER_COIN) == 81090
        assert ocr(main, OCR_ORDER_COUNT)[::2] == (7, 15)


class TestHubJP:
    @image('home/jp_hub.webp')
    def test_chips(self, main: Home):
        from module.base.lang import set_game_lang
        set_game_lang('jp')
        try:
            assert main.get_hub_chips()['workers'] == 13
        finally:
            set_game_lang('cn')


class TestChoreWait:
    def test_short_rows(self):
        from tasks.home.home import chore_wait
        # 12-22 04:02: rows of a few seconds made HomeProduce come back in 2 min, 13 runs in 3 h
        finish = [1565, 60, 60, 21, 41, 60, 8, 60, 99, 60, 60, 60]
        assert chore_wait(finish, 4) == 2 * 3600

    def test_half_done(self):
        from tasks.home.home import chore_wait
        # half of the rows done after 3 h
        assert chore_wait([600, 3 * 3600, 3 * 3600, 5 * 3600], 4) == 3 * 3600

    def test_long_rows(self):
        from tasks.home.home import chore_wait
        # every row longer than the pace: back when the first is done
        assert chore_wait([6 * 3600, 9 * 3600], 4) == 6 * 3600
        # past the pace when half of them work longer, at the pace
        assert chore_wait([3600, 8 * 3600, 9 * 3600], 4) == 4 * 3600

    def test_idle(self):
        from tasks.home.home import chore_wait
        assert chore_wait([], 4) == 4 * 3600


class TestSatietyRate:
    def test_rate(self):
        from datetime import datetime, timedelta

        from tasks.home.base import satiety_rate
        t = datetime(2026, 12, 22, 0, 40)
        # 12-22: 605 at 00:40, 495 at 00:48 -> 825/h
        assert satiety_rate(605, t, 495, t + timedelta(minutes=8), 0) == 0
        assert round(satiety_rate(605, t, 495, t + timedelta(minutes=12), 0)) == 550
        # half the new measure, half the old one
        assert satiety_rate(1000, t, 500, t + timedelta(hours=1), 300) == 400
        # an empty table: at least that much
        assert satiety_rate(500, t, 0, t + timedelta(hours=1), 800) == 800
        assert satiety_rate(900, t, 0, t + timedelta(hours=1), 300) == 900
        # a feed between, a gap too long or no read before: unchanged
        assert satiety_rate(500, t, 1800, t + timedelta(hours=1), 300) == 300
        assert satiety_rate(5000, t, 100, t + timedelta(hours=20), 300) == 300
        assert satiety_rate(None, None, 100, t, 300) == 300

    def test_feed_target(self):
        from tasks.home.home import Home
        main = Home.__new__(Home)
        main.config = SimpleNamespace(is_template_config=False, task='Home',
                                      Home=SimpleNamespace(RunInterval=4, CoinGuide=True),
                                      HomeFeed=SimpleNamespace(TargetSatiety=1000))
        main.hub_chips = {'workers': 0}
        main.home_level = lambda: SimpleNamespace(worker_max=32)
        main.satiety_rate = lambda: 0.
        # the model: 32 x 6.25/h x 4 h x 1.5
        assert main.feed_target() == 1200
        main.satiety_rate = lambda: 825.
        assert main.feed_target() == 4950
        assert main.table_hours() is None
        main.hub_satiety = (1650, 30700)
        assert main.table_low() and main.table_hours() == 2
        main.hub_satiety = (4950, 30700)
        assert not main.table_low() and main.table_hours() == 6

    def test_what_the_table_took(self, monkeypatch):
        # live 12-25 15:39: a tap laid 129 biscuits, then nothing was left in the bag
        from tasks.home import feed
        from tasks.home.keywords import HomeFood
        biscuit, yam = HomeFood.find('普通小份波波饼'), HomeFood.find('普通狼牙月薯')
        reads = [(1061, 30700), (1000, 30700), (0, 0), (1000, 30700), (4000, 30700), (0, 0), (8156, 30700)]
        seen, stacks = [], [(biscuit, 'stack'), (yam, 'stack'), None]
        main = feed.HomeFeed.__new__(feed.HomeFeed)
        main.device = SimpleNamespace(click=lambda _: None)
        main.loop = lambda skip_first: iter(range(9))
        main.on_page = lambda page: True
        # one before each tap too: the kibo eat during the look over the strip
        main.get_food_satiety = lambda: reads.pop(0)
        main.find_food = lambda foods: stacks.pop(0)
        main.record_satiety = lambda current, total: None
        main.food_laid = lambda food, satiety: seen.append((food, satiety))
        main.food_out = seen.append
        assert main.feed_table(25876, [biscuit, yam]) == 2
        assert seen == [(biscuit, 3000), (yam, 4156), [biscuit, yam]]
        assert main.hub_satiety == (8156, 30700)


class TestTablePercent:
    """HomeFeed.TargetPercent (#103): the table is filled up to a part of its capacity"""

    @pytest.fixture
    def main(self):
        from module.config.config import Config
        from tasks.home.home import Home
        main = Home(Config('template', task='Home'), device=SimpleNamespace(image=None))
        main.config.Home.RunInterval = 4
        main.config.HomeLevel.Value = 75
        main.hub_satiety = (2000, 32700)
        main.feed_workers = lambda: 0
        main.satiety_rate = lambda: 500.
        return main

    def test_target(self, main):
        # what the kibo eat in 4 h and a margin
        assert main.feed_target() == main.feed_need() == 3000 and main.feed_stock() == 6000
        main.config.HomeFeed.TargetPercent = 50
        assert main.feed_target() == 16350 and main.feed_need() == 3000 and main.table_low()
        # the hub is not read: the last capacity on record, none before there was one
        main.hub_satiety = (0, 0)
        assert main.feed_target() == 3000
        main.config.HomeSatiety.set(1000, 30700)
        assert main.feed_target() == 15350
        # more eaten than that
        main.satiety_rate = lambda: 5000.
        assert main.feed_target() == 30000

    def test_the_half_table_is_cooked_once(self, main):
        from tasks.home.cook import guide_biscuit_target
        main.config.HomeFeed.TargetPercent = 50
        stock = {}
        for satiety in (0, 2000, 13350, 16350):
            main.hub_satiety = (satiety, 32700)
            stock[satiety] = main.feed_stock()
            # the guide counts what lies on the table from both feeds
            percent = main.feed_percent()
            assert guide_biscuit_target(3000, satiety, 32700, 0, percent) == math.ceil((19350 - satiety) / 50)
        assert stock == {0: 19350, 2000: 17350, 13350: 6000, 16350: 6000}

    def table(self, main, monkeypatch, reads):
        """The page with these reads of the counter, the last one stays, half a second each"""
        from itertools import count
        from tasks.home import feed
        now = SimpleNamespace(time=0.)

        class FakeTimer:
            def __init__(self, limit, count=0):
                self.limit, self.began = limit, 0.

            def reset(self):
                self.began = now.time

            def reached(self):
                return now.time - self.began > self.limit

        def loop(skip_first):
            for _ in count():
                now.time += .5
                assert now.time < 60, 'GameStuckError'
                yield

        reads = list(reads)
        monkeypatch.setattr(feed, 'Timer', FakeTimer)
        monkeypatch.setattr(feed, 'OCR_FOOD_SATIETY', SimpleNamespace(
            ocr_single_line=lambda _: reads.pop(0) if len(reads) > 1 else reads[0]))
        main.loop, main.on_page, main.find_food, main.strip_lost = loop, lambda page: True, lambda foods: None, False
        assert main.feed_table(main.feed_target(), ['food'], capacity=main.hub_satiety[1]) == 0
        return now.time

    def test_lost_digit(self, main, monkeypatch):
        # live 12-30: 32700 was read as 3270 and 327
        assert self.table(main, monkeypatch, [(2000, 0, 327), (2000, 0, 3270), (2000, 0, 32700)]) < 3
        assert main.hub_satiety == (2000, 32700) and not main.level_wrong
        # for good: the visit goes on without the table
        main.hub_satiety = (0, 0)
        assert self.table(main, monkeypatch, [(2000, 0, 3270)]) < 15
        assert main.hub_satiety == (0, 0)

    def test_table_of_a_lower_home_level(self, main, monkeypatch):
        # the level on record is 75, of another account or a wrong read
        main.config.HomeFeed.TargetPercent = 50
        main.hub_satiety = (0, 0)
        assert self.table(main, monkeypatch, [(500, 0, 12100)]) < 10
        assert main.hub_satiety == (500, 12100) and main.feed_target() == 6050

    def test_capacity_of_the_page(self, main, monkeypatch):
        # the hub was not read, the page is the first to tell the capacity
        main.config.HomeFeed.TargetPercent = 50
        main.hub_satiety, targets = (0, 0), []
        main.food_out = lambda foods: targets.append(main.feed_target())
        self.table(main, monkeypatch, [(5000, 0, 32700)])
        assert targets == [16350]


class TestMillCallsTheCook:
    def run(self, monkeypatch, satiety=(500, 30700), leads=False, foods=('food',), due=3, finish=(), more=False,
            cook=True):
        from datetime import timedelta
        from alasio.base.timer import getnow
        from tasks.home import home
        monkeypatch.setattr(home, 'home_arg', lambda config, group, arg, default: True)
        monkeypatch.setattr(home, 'home_hours', lambda config: 4)
        done = []
        main = home.HomeMillTask.__new__(home.HomeMillTask)
        main.config = SimpleNamespace(
            cross_get=lambda *keys: getnow() + timedelta(hours=due), is_task_enabled=lambda name: cook,
            task_call=lambda name, force_call: done.append((name, force_call)) or True,
            task_delay=lambda target, server_update: done.append(round((target - getnow()).total_seconds() / 3600, 1)))
        main.loop_begin = main.home_state = lambda: None
        main.ui_ensure = lambda page, skip_first_screenshot=True: None
        main.loop_batches = lambda task: None
        # The task leads the loop until loop_end(), asked after it the answer is always no
        led = [leads]
        main.loop_leads = lambda: led[0]
        main.loop_end = lambda _: led.__setitem__(0, False)
        main.mill = lambda: list(finish)
        main.mill_started, main.mill_more = 0, more
        # Full when the mill began, the table is read again before the rest
        main.hub_satiety = 30000, 30700
        main.get_hub_satiety = lambda: satiety
        main.record_satiety = lambda current, total: None
        main.feed_need, main.feed_percent = lambda: 3000, lambda: 0
        main.feed_allowed_foods = lambda: list(foods)
        home.HomeMillTask.run(main)
        return done

    def test_called(self, monkeypatch):
        # once, and the mill rests as long as before: the cook does not call it back
        assert self.run(monkeypatch) == [('HomeCook', False), 4.]

    @pytest.mark.parametrize('case', [
        dict(satiety=(3000, 30700)), dict(satiety=(0, 0)), dict(leads=True), dict(foods=()), dict(due=0),
        dict(cook=False), dict(finish=(7200,), more=True)])
    def test_not_called(self, monkeypatch, case):
        assert [step for step in self.run(monkeypatch, **case) if isinstance(step, tuple)] == []


class Food(NamedTuple):
    cn: str


class FakeTable:
    """
    The food page. Whole foods go on the table as far as they fit, on the second read after the tap, and the strip is at
    its start then. The kibo eat `rate` an hour. The strip shows 8 cells and a drag moves it by 6, the seconds are those
    of 12-26: a read 0.3, a drag 2.9, one against the end 1.9, a look for all foods 1.5, for one 0.5
    """

    def __init__(self, monkeypatch, satiety, total, stacks, rate, deaf=False, cells=None):
        """
        Args:
            stacks (list[tuple[str, int, int]]): Name, count and satiety of one, the best food first
            deaf (bool): The table takes nothing
            cells (list[int | None] | None): Place of each stack on the strip, other things stand between them, None if
                there is none of it. Default side by side
        """
        from tasks.home import feed
        self.now, self.satiety, self.total, self.rate, self.deaf = 0., float(satiety), total, rate, deaf
        self.foods = [Food(name) for name, _, _ in stacks]
        self.stacks = {Food(name): [count, each] for name, count, each in stacks}
        self.strip = [None] * (max(cell or 0 for cell in cells) + 18 if cells else len(stacks))
        for food, cell in zip(self.foods, cells or range(len(stacks))):
            if cell is not None:
                self.strip[cell] = food
        self.crowded = bool(cells)
        self.at, self.drags = 0, []
        self.taps, self.coming, self.out = [], None, []
        table = self

        class FakeTimer:
            def __init__(self, limit, count=0):
                self.limit, self.began = limit, 0.

            def reset(self):
                self.began = table.now

            def reached(self):
                return table.now - self.began > self.limit

        monkeypatch.setattr(feed, 'Timer', FakeTimer)
        monkeypatch.setattr(feed, 'OCR_FOOD_LAST', SimpleNamespace(ocr_single_line=lambda _: int(self.crowded)))
        main = self.main = feed.HomeFeed.__new__(feed.HomeFeed)
        main.device = SimpleNamespace(click=self.tap, image=None)
        main.loop = self.loop
        main.on_page = lambda page: True
        main.get_food_satiety = lambda: (int(self.satiety), total)
        main.food_view = self.view
        main.strip_drag = self.drag
        main.record_satiety = lambda current, total: None
        main.food_out = self.out.append

    def wait(self, seconds):
        self.now += seconds
        self.satiety = max(self.satiety - self.rate * seconds / 3600, 0)

    def loop(self, skip_first):
        while True:
            assert len(self.taps) < 12, 'GameTooManyClickError'
            self.wait(.3)
            yield
            if self.coming is not None:
                (food, self.coming), (count, each) = (self.coming, None), self.stacks[self.coming]
                laid = min(count, int((self.total - self.satiety) // each))
                self.satiety += laid * each
                self.stacks[food][0] -= laid
                if laid == count:
                    self.strip.remove(food)
                if laid:
                    self.at = 0

    def view(self, foods):
        self.wait(1.5 if len(foods) > 1 else .5)
        return {food: food for food in self.strip[self.at:self.at + 8] if food in foods}

    def drag(self, strip, forward=True):
        at = min(self.at + 6, max(len(self.strip) - 8, 0)) if forward else max(self.at - 6, 0)
        moved, self.at = at != self.at, at
        self.wait(2.9 if moved else 1.9)
        self.drags.append(forward)
        return moved

    def tap(self, food):
        assert food in self.strip[self.at:self.at + 8]
        self.taps.append(food.cn)
        if not self.deaf:
            self.coming = food

    def feed(self, target):
        fed = self.main.feed_table(target, self.foods)
        assert fed == (0 if self.deaf else len(self.taps))
        return self.satiety


class TestFullTable:
    def test_one_walk_a_visit(self, monkeypatch):
        # live 12-26 14:49: 5258/h eaten make a target of 31545 for 30700, tapped at 30641 until GameTooManyClickError
        # with a walk along the whole strip for each of the 15 taps, 574 s
        stacks = [('biscuit', 40, 55), ('biscuit 2', 0, 82), ('yam', 17, 96), ('yam 2', 15, 110),
                  ('noodles', 1500, 103)]
        table = FakeTable(monkeypatch, 23347, 30700, stacks, rate=5258, cells=[0, None, 23, 24, 25])
        assert table.feed(31545) > 30500
        assert table.taps == ['biscuit', 'yam', 'yam 2', 'noodles'] and not table.out
        # to the end and back to the first, then from the start to each of the others
        assert table.drags == [True] * 7 + [False] * 2 + [True] * 3 + [True] * 3
        assert table.now < 75

    def test_the_best_is_at_the_start(self, monkeypatch):
        table = FakeTable(monkeypatch, 17616, 30700, [('biscuit', 148, 55), ('yam', 17, 96)], 1400, cells=[1, 23])
        assert table.feed(23025) > 25000 and table.taps == ['biscuit'] and not table.drags

    def test_nothing_left(self, monkeypatch):
        table = FakeTable(monkeypatch, 5000, 30700, [('biscuit', 20, 55), ('yam', 10, 96)], 1400, cells=[9, 23])
        table.feed(23025)
        # the strip was seen once, that is enough to know
        assert table.taps == ['biscuit', 'yam'] and table.out == [table.foods]
        assert table.drags.count(True) + table.drags.count(False) < 16

    def test_the_table_of_a_new_player(self, monkeypatch):
        # homestead level 1: the biggest food still fits below the goal
        for rate in (0, 1000):
            table = FakeTable(monkeypatch, 40, 3000, [('biscuit', 30, 25), ('feast', 90, 110)], rate)
            assert table.feed(3300) > 2850
            assert table.taps == ['biscuit', 'feast'] and not table.drags

    def test_a_small_stack_is_no_miss(self, monkeypatch):
        # less than the kibo ate during the look over the strip
        stacks = [(f'berry {k}', 1, 14) for k in range(4)] + [('noodles', 200, 103)]
        table = FakeTable(monkeypatch, 5000, 30700, stacks, rate=5258, cells=[23, 24, 25, 26, 27])
        assert table.feed(20000) > 20000 and len(table.taps) == 5

    def test_taps_that_lay_nothing(self, monkeypatch):
        table = FakeTable(monkeypatch, 5000, 30700, [('noodles', 200, 103)], rate=5258, deaf=True, cells=[23])
        table.feed(20000)
        # the second tap where the first one was
        assert table.taps == ['noodles'] * 2 and not table.out and table.drags == [True] * 3

    def test_the_goal_leaves_room_for_any_food(self):
        from tasks.home.feed import food_options, table_goal
        from tasks.home.keywords import HomeLevel
        biggest = max(food.pet_satiety for food in food_options()) * 1.1
        # 3000 without what the level adds: 12400 at one that adds 9400, 30700 at one that adds 27700
        for level in HomeLevel.instances.values():
            total = 3000 + level.table_food_max
            assert total - table_goal(10 ** 6, total) > biggest
        assert table_goal(5000, 30700) == 5000


class TestChoreDelay:
    def minutes(self, monkeypatch, finish, food, hours=4, ready=None):
        from alasio.base.timer import getnow

        from tasks.home import home
        monkeypatch.setattr(home, 'home_hours', lambda config: hours)
        targets = []
        config = SimpleNamespace(task_delay=lambda target, server_update: targets.append(target))
        home.chore_delay(config, finish, food_hours=food, food_ready=ready)
        return round((targets[0] - getnow()).total_seconds() / 60)

    def test_hungry(self, monkeypatch):
        # the first batch is done after 80 min, half of them after 3 h
        finish = [4800, 3 * 3600, 5 * 3600]
        assert self.minutes(monkeypatch, finish, food=None) == 182
        assert self.minutes(monkeypatch, finish, food=0) == 82

    def test_hungry_and_short_batches(self, monkeypatch):
        # batches of 1-2 min while the table never fills: not a run after each of them
        assert self.minutes(monkeypatch, [0, 60, 120], food=0) == 62
        assert self.minutes(monkeypatch, [60], food=0, hours=1) == 17

    def test_food_left(self, monkeypatch):
        # fetched two hours before the table is empty, not before the first batch is done
        finish = [4800, 3 * 3600, 5 * 3600]
        assert self.minutes(monkeypatch, finish, food=4) == 122
        assert self.minutes(monkeypatch, finish, food=3) == 82
        assert self.minutes(monkeypatch, finish, food=6) == 182

    def test_food_for_an_empty_table(self, monkeypatch):
        # live 12-25 15:30: 400 biscuits were done after 6 min, the table was empty and the next run an hour away
        assert self.minutes(monkeypatch, [380, 2460], food=0.2, ready=380) == 8
        # with food for a while they wait like the others
        assert self.minutes(monkeypatch, [380, 2460], food=5, ready=380) == 122
        assert self.minutes(monkeypatch, [380, 2460], food=3, ready=380) == 62
        # never later than without it
        assert self.minutes(monkeypatch, [380, 2460], food=0.2, ready=7200) == 62

    def test_nothing_cooks(self, monkeypatch):
        assert self.minutes(monkeypatch, [], food=0) == 242

    def test_never_later(self, monkeypatch):
        finish = [9 * 3600, 10 * 3600]
        assert self.minutes(monkeypatch, finish, food=0) == self.minutes(monkeypatch, finish, food=None)


class TestHomeCookFeeds:
    def run(self, monkeypatch, satiety, fed, enable=True):
        from tasks.home import home
        done = []
        monkeypatch.setattr(home, 'home_coin_guide', lambda config: True)
        monkeypatch.setattr(home, 'home_arg', lambda config, group, arg, default: enable)
        monkeypatch.setattr(home, 'quests_call', lambda config, *quests: done.append('quests'))
        monkeypatch.setattr(home, 'chore_delay', lambda config, finish, food_hours, food_ready:
                            done.append(food_hours))
        main = home.HomeCookTask.__new__(home.HomeCookTask)
        main.config = SimpleNamespace()
        main.loop_begin = main.home_state = lambda: None
        main.ui_ensure = main.loop_end = lambda _: None
        main.cook_guide = lambda: (0, [600])
        main.feed_target = lambda: 3672
        main.feed_rate = lambda: 612
        main.hub_satiety = (satiety, 30700)

        def feed():
            done.append('feed')
            main.hub_satiety = (satiety + fed, 30700)
            return int(fed > 0)

        main.feed = feed
        home.HomeCookTask.run(main)
        return done

    def test_empty_table(self, monkeypatch):
        # live 2026-12-23 11:07: the food was taken out of the pot and the table stayed at 0 until Home at 13:52
        assert self.run(monkeypatch, 0, 3672) == ['feed', 'quests', 6]
        # nothing in the bag either
        assert self.run(monkeypatch, 0, 0) == ['feed', 0]

    def test_table_not_read(self, monkeypatch):
        # the food page shows it
        from tasks.home import home
        main = home.HomeCookTask.__new__(home.HomeCookTask)
        main.feed_target = lambda: 3672
        main.hub_satiety = (0, 0)
        assert main.table_low()

    def test_full_or_off(self, monkeypatch):
        assert self.run(monkeypatch, 4896, 0) == [8]
        assert self.run(monkeypatch, 0, 0, enable=False) == [None]


class TestGuideBiscuits:
    def test_two_feeds(self):
        from tasks.home.cook import guide_biscuit_target
        # live 2026-12-23: 04:00 26 were wanted, 6 cooked; at 04:47 none with the bag empty
        assert guide_biscuit_target(3719, 2445, 30700, 20) == 100
        assert guide_biscuit_target(3719, 3839, 30700, 20) == 72
        assert guide_biscuit_target(3672, 0, 30700, 20) == 147
        # the table holds two feeds, a small table, a table not read
        assert guide_biscuit_target(3672, 7400, 30700, 20) == 0
        assert guide_biscuit_target(3672, 500, 1000, 20) == 30
        assert guide_biscuit_target(3672, 0, 0, 20) == 0


class TestHubSatiety:
    def read(self, clock, monkeypatch, reads):
        from itertools import chain, repeat
        from module.config.config import Config
        from tasks.home.base import OCR_HUB_SATIETY
        from tasks.home.home import Home
        from tests.sim import SimDevice
        device = SimDevice(clock)
        device.render = lambda: None
        main = Home(Config('template'), device=device)
        main.home_level = lambda: SimpleNamespace(table_food_max=27700)
        reads = chain(reads, repeat(reads[-1]))
        monkeypatch.setattr(OCR_HUB_SATIETY, 'ocr_single_line', lambda _: next(reads))
        return main.get_hub_satiety()

    def test_lost_digits(self, clock, monkeypatch):
        # live 2026-12-23 14:39 and 12-21: the counter comes in with the page
        assert self.read(clock, monkeypatch, [(2656, -2349, 307), (2656, 28044, 30700)]) == (2656, 30700)
        assert self.read(clock, monkeypatch, [(0, 3070, 3070), (0, 0, 0), (0, 30700, 30700)]) == (0, 30700)

    def test_never_read(self, clock, monkeypatch):
        assert self.read(clock, monkeypatch, [(2656, -2349, 307)]) == (0, 0)


class TestHomeOrder:
    def run(self, monkeypatch, loop=None, sell=False, surplus=False, due=True, stuck=None, way_out=True, tech=None):
        """
        Args:
            loop (dict | None): What 家园循环模式 would sell if it leads
            sell (bool): Home.SellBoosted
            surplus (bool): Home.SellSurplus
            due (bool): If the list was not read for these goods today
            stuck (dict | None): Name of a chore -> the error it ends with
            way_out (bool): If the game comes back to page_main then
            tech (HomeTech | None): Its settings, default never run
        """
        from tasks.home import home
        done = self.done = []
        on = SimpleNamespace(Enable=True, Day='', Buy=True, MaxSubmit=15, SellBoosted=sell, SellSurplus=surplus,
                             RunInterval=4)
        self.tech = tech or SimpleNamespace(Enable=True, Day='', Missed='')
        config = SimpleNamespace(
            HomeCollect=on, HomeFeed=on, HomeLabour=on, HomeRanch=on, HomeBuild=on, HomeFarm=on, HomeTech=self.tech,
            HomeTotem=on, HomeForge=on, HomeOrder=on, HomeFruitTree=on, Home=on,
            task_call=lambda name, force_call: done.append(name), task_delay=lambda **kwargs: done.append('delay'))
        monkeypatch.setattr(home, 'home_coin_guide', lambda _: False)
        monkeypatch.setattr(home, 'home_guide_leads', lambda _: False)
        monkeypatch.setattr(home, 'quests_call', lambda *_: done.append('quests'))
        monkeypatch.setattr(home, 'save_error_zip', lambda *_: done.append('zip'))
        main = home.Home.__new__(home.Home)
        main.device = SimpleNamespace(stuck_record_clear=lambda: None, click_record_clear=lambda: None,
                                      dialog_deque=[], screenshot_deque=[])
        main.ui_rescue_main = lambda: done.append('rescue') or way_out
        main.config = config
        main.hub_chips = {'workers': 1}
        main.table_low = lambda: True
        main.forge_short = main.forge_reserve = None
        main.construct_make = main.construct_reserve = {}
        for name in ('loop_begin', 'home_state'):
            setattr(main, name, lambda: None)
        main.ui_ensure = main.loop_end = lambda _: None
        self.needs = []
        main.home_needs_save = lambda *_, **needs: self.needs.append(needs)
        main.loop_leads = lambda: loop is not None
        main.loop_sale_goods = lambda: done.append('LoopSale') or loop
        main.loop_surplus_due = lambda: due
        main.sell_guide_goods = lambda **kwargs: done.append(('sale', kwargs))

        def chore(name):
            def run():
                if stuck and name in stuck:
                    raise stuck[name](name)
                done.append(name)
                return 1
            run.__name__ = name
            return run

        for name in ('collect_all', 'feed', 'labour', 'ranch', 'construct', 'farm', 'tech', 'totem_buy', 'forge',
                     'order_submit_all', 'expand', 'build', 'totem_scene', 'fruit_trees'):
            setattr(main, name, chore(name))
        home.Home.run(main)
        return done

    def test_walks_last(self, monkeypatch):
        # live 2026-12-23: the search for ground ran for minutes with the food table almost empty
        done = self.run(monkeypatch)
        assert done[:3] == ['collect_all', 'feed', 'HomeCook']
        walks = [done.index(name) for name in ('expand', 'build', 'fruit_trees')]
        assert min(walks) > max(done.index(name) for name in ('farm', 'construct', 'order_submit_all', 'quests'))
        assert done[-1] == 'delay'

    def test_a_stuck_chore_costs_itself(self, monkeypatch):
        # live 12-26 14:49: the feeding ended the visit, twice, and nothing after it was done
        goods = {'森镜木鼓': (None, True)}
        whole = self.run(monkeypatch, loop=goods, sell=True)
        assert self.tech.Day
        for name, error in (('feed', GameTooManyClickError), ('tech', GameStuckError), ('expand', GameStuckError)):
            done = self.run(monkeypatch, loop=goods, sell=True, stuck={name: error})
            at = done.index('zip')
            assert done[at:at + 2] == ['zip', 'rescue']
            # what comes after 家园扩建 walks through the same scene
            lost = [name] if name != 'expand' else ['expand', 'build', 'totem_scene', 'fruit_trees']
            assert done[:at] + done[at + 2:] == [step for step in whole if step not in lost]
            # tried again on the next visit
            assert bool(self.tech.Day) == (name != 'tech')

    def test_a_missed_node_is_looked_for_three_times_a_day(self, monkeypatch):
        """A node that can never be read or learnt had the trees walked on each of 8 to 14 visits a day"""
        from module.config.config import Config
        from tasks.home import home
        config = Config('template', task='Home')
        monkeypatch.setattr(home.Home, 'tech_missed', True)
        walked = []
        for day in ['2026-12-31'] * 5 + ['2027-01-01'] * 2:
            monkeypatch.setattr(home, 'server_day', lambda day=day: day)
            # a new object each time as after a restart, only the config stays
            walked.append('tech' in self.run(monkeypatch, tech=config.HomeTech))
        assert walked == [True] * 3 + [False] * 2 + [True] * 2
        assert config.HomeTech.Day == '2026-12-31' and config.HomeTech.Missed == '2027-01-01 2'
        # found this time: the day is done
        monkeypatch.setattr(home.Home, 'tech_missed', False)
        self.run(monkeypatch, tech=config.HomeTech)
        assert config.HomeTech.Day == '2027-01-01'

    def test_stuck_visits_are_counted(self, monkeypatch, home_stuck_file):
        for visits in (1, 2):
            self.run(monkeypatch, stuck={'feed': GameStuckError})
            assert home_stuck_file.load()['feed'] == [visits, server_day()]
        # another one on the next visit, and the first is over it
        self.run(monkeypatch, stuck={'forge': GameStuckError})
        assert home_stuck_file.load()['forge'][0] == 1 and 'feed' not in home_stuck_file.load()
        # the scheduler has a message of its own for a task that fails
        with pytest.raises(GameStuckError):
            self.run(monkeypatch, stuck={'feed': GameStuckError}, way_out=False)
        assert 'feed' not in home_stuck_file.load()

    def test_every_chore_has_a_name(self):
        import inspect
        import re

        from module.config.texts import setting_name
        from tasks.home.home import Home
        from tasks.home.stuck import CHORE_NAMES
        chores = re.findall(r'self\.chore\(self\.(\w+)', inspect.getsource(Home.run))
        assert len(chores) > 10 and set(chores) == set(CHORE_NAMES)
        for lang in ('zh-CN', 'en-US', 'ja-JP'):
            assert all(setting_name(group, arg, lang) != arg for group, arg in CHORE_NAMES.values())

    def test_needs_of_the_visit_before(self, monkeypatch):
        # HomeProduce would use up what the forge and the buildings are to get
        for name, noted in (('farm', 1), ('forge', 0), ('construct', 0)):
            self.run(monkeypatch, stuck={name: GameStuckError})
            assert len(self.needs) == noted

    def test_more_than_a_chore(self, monkeypatch):
        click = GameTooManyClickError
        for stuck, way_out in (({'feed': click, 'farm': click}, True), ({'feed': click}, False),
                               ({'feed': GuideWaitsError}, True), ({'feed': FieldCombatBlockedError}, True),
                               ({'feed': ChestKeptError}, True), ({'feed': GameNotRunningError}, True),
                               ({'feed': EmulatorNotRunningError}, True), ({'feed': GamePageUnknownError}, True),
                               ({'feed': GameBugError}, True), ({'feed': RequestHumanTakeover}, True),
                               ({'feed': TaskStop}, True), ({'feed': KeyError}, True)):
            with pytest.raises(stuck['feed']):
                self.run(monkeypatch, stuck=stuck, way_out=way_out)
            assert 'forge' not in self.done and 'delay' not in self.done

    def test_unread_client_check(self, monkeypatch):
        # the reading failed: the scheduler gets the error of the chore, not that one
        from tasks.home import home

        def broken(images, last_image):
            raise ValueError('no model')

        monkeypatch.setattr(home, 'find_client_check', broken)
        with pytest.raises(GameStuckError):
            self.run(monkeypatch, stuck={'feed': GameStuckError})
        assert 'rescue' not in self.done and 'forge' not in self.done

    def test_loop_sells_with_its_switch_only(self, monkeypatch):
        goods = {'森镜木鼓': (None, True)}
        done = self.run(monkeypatch, loop=goods)
        assert 'LoopSale' in done and not any(step[0] == 'sale' for step in done)
        done = self.run(monkeypatch, loop=goods, sell=True)
        assert ('sale', {'guide': False, 'surplus': False, 'goods': goods}) in done
        assert 'LoopSale' not in self.run(monkeypatch)

    def test_surplus_when_due(self, monkeypatch):
        goods = {'森镜木鼓': (None, True)}
        assert ('sale', {'guide': False, 'surplus': True, 'goods': None}) in self.run(
            monkeypatch, loop=goods, surplus=True)
        assert ('sale', {'guide': False, 'surplus': False, 'goods': goods}) in self.run(
            monkeypatch, loop=goods, sell=True, surplus=True, due=False)
        assert not any(step[0] == 'sale' for step in self.run(monkeypatch, loop=goods, surplus=True, due=False))
