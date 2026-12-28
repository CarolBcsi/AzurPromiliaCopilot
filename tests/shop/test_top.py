"""
特殊兑换 and the shops of the open world come back from a purchase at the start of their list (live 2026-12-07 to 28,
each time; JP 12-19). The bought card was waited for where the list had stood, 30 s each.
"""
from types import SimpleNamespace

import numpy as np
import pytest
from alasio.ext import env
from alasio.ext.path import PathStr

from assets.base.popup.asset import GET_REWARD
from assets.codex.shop.asset import SHOP_BUY, SHOP_CHECK
from module.base.button import ClickButton
from module.config.config import Config
from tasks.shop.clerk import UNTOLD, ShopReceipt, grid_moved
from tasks.shop.keywords import Shop_130100
from tasks.shop.special import SPECIAL_GRID, SPECIAL_PANEL, SpecialExchange
from tasks.shop.ui import ShopCard, grid_offset
from tests.sim import SimDevice

GOODS = list(Shop_130100.goods)
TWINS = [g for g in GOODS if g.cn == '涌动的灵粹']
COLUMNS, ROW, CARD = 3, 196, (140, 186)


class ExchangeDevice(SimDevice):
    """Rows of one height that look alike, the list goes half the way of the finger and to its start by a purchase"""
    jumps = True
    popup = True

    def __init__(self, clock):
        self.y = 0
        self.left = {g: g.limit for g in GOODS}
        # What is on the screen after the tap on the buy button
        self.after = []
        super().__init__(clock)

    @property
    def goods(self):
        # A permanent goods leaves the list once it is sold out
        return [g for g in GOODS if self.left[g] != 0 or g.period != 'permanent']

    @property
    def end(self):
        x1, y1, x2, y2 = SPECIAL_GRID.area
        return -(-len(self.goods) // COLUMNS) * ROW - (y2 - y1)

    def cards(self):
        """(goods, area) of the cards on the screen"""
        x1, y1, *_ = SPECIAL_GRID.area
        for i, goods in enumerate(self.goods):
            x, y = x1 + 6 + i % COLUMNS * 155, y1 + 5 + i // COLUMNS * ROW - self.y
            yield goods, (x, y, x + CARD[0], y + CARD[1])

    def render(self):
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        x1, y1, x2, y2 = SPECIAL_GRID.area
        row = np.random.default_rng(1).integers(0, 255, (ROW, x2 - x1, 3), dtype=np.uint8)
        rows = np.concatenate([row] * (len(GOODS) // COLUMNS + 4))
        for i in range(len(GOODS) // COLUMNS + 4):
            # One row differs a little from the next
            rows[i * ROW:i * ROW + 30] = np.random.default_rng(i).integers(0, 255, (30, x2 - x1, 3), dtype=np.uint8)
        frame[y1:y2, x1:x2] = rows[self.y:self.y + y2 - y1]
        return frame

    def on_drag(self, p1, p2):
        self.y = int(np.clip(self.y + (p1[1] - p2[1]) // 2, 0, self.end))


class Exchange(SpecialExchange):
    def __init__(self, clock, *args, **kwargs):
        super().__init__(Config('template'), device=ExchangeDevice(clock))
        self.clock = clock
        self.reads = 0
        self.image_read = None
        self.selected = None
        self.reward = False

    def _read_cards(self, grid, candidates, wanted_names=None, skip_goods=None, read_unique_price=True):
        if self.image_read is not self.device.image:
            # A look at the whole page, as in the log of 12-28
            self.reads += 1
            self.image_read = self.device.image
            self.clock.tick(1.5)
        view = [(g, area) for g, area in self.device.cards() if grid.inside(area)]
        # The name is at the top of a card
        named = [(g.cn, area) for g, area in self.device.cards() if grid.area[1] <= area[1] + 8 <= grid.area[3] - 24]
        self._shop_view = (self.device.image, grid, named)
        return [ShopCard(goods=g, button=ClickButton(area, name='CARD'), left=self.device.left[g], price=g.price)
                for g, area in view if wanted_names is None or g.cn in wanted_names], [g for g, _ in view]

    def appear(self, button, *args, **kwargs):
        if button == GET_REWARD:
            return self.reward
        return button in (SHOP_BUY, SHOP_CHECK) and not self.reward

    def handle_reward(self, *args, **kwargs):
        shown, self.reward = self.reward, False
        return shown

    def shop_dialog_open(self, dialog, card, candidates):
        x1, y1, x2, y2 = card.button.area
        self.selected = next(g for g, area in self.device.cards() if area == (x1, y1, x2, y2))
        assert self.selected == card.goods
        return True

    def shop_dialog_quantity(self, dialog, goods, count):
        return count

    def _rescue_notice(self):
        pass

    def ui_additional(self):
        return False


@pytest.fixture
def main(clock, monkeypatch):
    main = Exchange(clock)
    main.sold = []

    def click(button, control_check=True):
        assert button == SPECIAL_PANEL.confirm
        main.sold.append(main.selected)
        if main.device.left[main.selected] > 0 and main.takes:
            main.device.left[main.selected] -= main.count
        if main.device.jumps:
            main.device.y = 0
        main.reward = main.device.popup
    main.takes, main.count = True, 1
    monkeypatch.setattr(main.device, 'click', click)
    main.seen = main.shop_scan(SPECIAL_GRID, GOODS)
    assert list(main.seen) == GOODS
    yield main
    SPECIAL_GRID.drag.offset = None


@pytest.fixture(autouse=True)
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(env, 'PROJECT_ROOT', PathStr.new(str(tmp_path)))


def buy(main, goods, count=1):
    main.count = count
    main.shop_go(SPECIAL_GRID, main.seen[goods])
    card = main.shop_find(SPECIAL_GRID, goods, GOODS)
    main.reads, start = 0, main.clock.perf_counter()
    return main.shop_buy(SPECIAL_GRID, SPECIAL_PANEL, card, count, GOODS), main.clock.perf_counter() - start


class TestPlace:
    def test_scan_places_by_names(self, main):
        # The pictures say a row too many for some drags, the names tell
        places = {goods: area for goods, area in main.device.cards()}
        for goods, card in main.seen.items():
            row = (places[goods][1] + places[goods][3]) // 2 - SPECIAL_GRID.area[1] + main.device.y
            assert abs(card.place - row) <= 6, goods
        assert abs(SPECIAL_GRID.drag.offset - main.device.y) <= 6

    @pytest.mark.parametrize('index', [30, 20, 12, 1, 33])
    def test_go(self, main, index):
        goods = GOODS[index]
        main.device.drags.clear()
        forward = main.shop_go(SPECIAL_GRID, main.seen[goods])
        main.reads = 0
        assert main.shop_find(SPECIAL_GRID, goods, GOODS, forward=forward).goods == goods
        # A finger does not go less than 40 px: what is left of the way to an end is one drag more
        assert main.reads <= 2
        # Never away from it
        assert all(p1[1] < p2[1] for p1, p2 in main.device.drags) or index == 33

    def test_go_after_the_place_was_lost(self, main):
        main.device.y = 0
        main.device.screenshot()
        SPECIAL_GRID.drag.offset = None
        main.device.drags.clear()
        assert main.shop_go(SPECIAL_GRID, main.seen[TWINS[0]]) is not None
        assert main.device.drags and all(p1[1] > p2[1] for p1, p2 in main.device.drags)
        assert TWINS[0] in [g for g, area in main.device.cards() if SPECIAL_GRID.inside(area)]

    def test_start_measured_too_far_on(self, main):
        """Live 12-28, 闪亮奇珍: from 212 to 0 for four goods in a row, the list was at its start each time"""
        main.device.y = 0
        main.device.screenshot()
        SPECIAL_GRID.drag.offset = 212
        main.shop_go(SPECIAL_GRID, main.seen[GOODS[0]])
        assert SPECIAL_GRID.drag.offset == 0
        main.device.drags.clear()
        for goods in GOODS[1:4]:
            main.shop_go(SPECIAL_GRID, main.seen[goods])
        assert not main.device.drags


class TestPurchase:
    def test_back_at_the_start(self, main):
        assert main.device.y
        result, seconds = buy(main, TWINS[0], 2)
        assert result == 2 and main.sold == [TWINS[0]]
        # 40 s and 11 reads on 12-28
        assert seconds < 10 and main.reads <= 3
        assert SPECIAL_GRID.drag.offset == 0

    def test_the_next_one_is_further_down(self, main):
        assert buy(main, TWINS[0])[0] == 1
        main.device.drags.clear()
        assert buy(main, GOODS[18], 5)[0] == 5
        assert main.device.drags and all(p1[1] > p2[1] for p1, p2 in main.device.drags)

    @pytest.mark.parametrize('takes', [True, False])
    @pytest.mark.parametrize('count', [1, GOODS[18].limit])
    def test_without_the_popup_nothing_is_told(self, main, takes, count):
        """The last pieces too: a card out of view is not sold out"""
        main.device.popup, main.takes = False, takes
        assert buy(main, GOODS[18], count)[0] == UNTOLD

    @pytest.mark.parametrize('takes', [True, False])
    def test_then_the_whole_list_is_looked_at(self, main, takes, monkeypatch):
        goods, count = GOODS[18], 5
        main.device.popup, main.takes, main.count = False, takes, count
        monkeypatch.setattr(main, '_kibo_planner_shop_hints', lambda: (None, None))
        monkeypatch.setattr('tasks.shop.clerk.plan_purchase', lambda *args, **kwargs: [(goods, count)])
        bought = main.shop_trade(SPECIAL_GRID, SPECIAL_PANEL, GOODS, 1000, filter_text=str(goods.id))
        assert bought == ([(goods, count)] if takes else [])
        # Never a second time by itself
        assert main.sold == [goods]
        # Not bought as far as its limit tells: the next run looks it up first
        assert bool(ShopReceipt(main.config, f'shop_{goods.shop}').pending()) == (not takes)

    def test_after_another_look_the_others_are_found(self, main):
        """That look ends at the goods it was for and knows only the names up to there"""
        main.shop_scan(SPECIAL_GRID, GOODS, wanted=[GOODS[6]])
        for goods in (GOODS[30], GOODS[12]):
            forward = main.shop_go(SPECIAL_GRID, main.seen[goods])
            assert main.shop_find(SPECIAL_GRID, goods, GOODS, forward=bool(forward)).goods == goods

    def test_a_list_that_stays(self, main):
        main.device.jumps = False
        y = main.device.y
        goods = main.device.goods[-1]
        assert buy(main, goods, 3)[0] == 3
        assert main.device.y == y and abs(SPECIAL_GRID.drag.offset - y) <= 6

    def test_black_picture_is_no_page(self, main, monkeypatch):
        monkeypatch.setattr(main, 'appear', lambda *args, **kwargs: False)
        assert not main.shop_page_elsewhere(SPECIAL_GRID, SHOP_CHECK, {'other'}, GOODS)

    def test_another_shop_is_not_its_page(self, main, monkeypatch):
        monkeypatch.setattr(main, 'shop_names', lambda grid: {'other', GOODS[0].cn})
        assert not main.shop_page_elsewhere(SPECIAL_GRID, SHOP_CHECK, {'gone'}, GOODS)


class TestScanOfSections:
    @pytest.mark.parametrize('shift, corrected', [(-196, True), (-588, False)])
    def test_only_a_row_is_corrected(self, clock, monkeypatch, shift, corrected):
        """The same names come again in the next section"""
        main = Exchange(clock)
        monkeypatch.setattr('tasks.shop.ui.grid_offset', lambda view, known, offset: offset + shift if known else None)
        drag, moved = SPECIAL_GRID.drag, iter([True, False])
        monkeypatch.setattr(main, 'shop_drag_to_start', lambda grid: None)

        def once(main, forward=True, far=False):
            drag.offset += 700
            return next(moved)
        monkeypatch.setattr(drag, 'drag', once)
        main.shop_scan(SPECIAL_GRID, GOODS)
        # The second drag finds the end, nothing is read after it
        assert drag.offset == 1400 + shift * corrected
        drag.offset = None


class TestOffset:
    KNOWN = [('a', 80, 100), ('b', 240, 100), ('c', 80, 300), ('b', 240, 500), ('d', 80, 500), ('a', 80, 900),
             ('b', 240, 900)]

    @pytest.mark.parametrize('view, offset, result', [
        ([('c', 80, 100), ('a', 80, 700)], None, 200),
        # One name is not enough, nor are names in another column
        ([('c', 80, 100)], None, None),
        ([('c', 240, 100), ('d', 240, 300)], None, None),
        # Twice in the list: only the way of the finger tells
        ([('a', 80, 50), ('b', 240, 50)], None, None),
        ([('a', 80, 50), ('b', 240, 50)], 700, 850),
        ([('a', 80, 50), ('b', 240, 50)], 90, 50),
        # Two names agree with it, others do not matter
        ([('a', 80, 50), ('b', 240, 50), ('c', 80, 90), ('d', 80, 290)], 848, 848),
        ([], 40, None),
    ])
    def test_offset(self, view, offset, result):
        assert grid_offset(view, self.KNOWN, offset) == result

    def test_moved(self):
        before = [('a', 80, 100), ('b', 240, 100), ('c', 80, 300)]
        assert not grid_moved(before, before, 'a')
        assert not grid_moved(before, [('b', 80, 100), ('c', 80, 305)], 'a')
        assert grid_moved(before, [('b', 240, 296), ('a', 80, 100)], 'a')
        # Nothing was read
        assert not grid_moved(before, [], 'a')


def test_horizontal_list():
    from tasks.shop.mall import MALL_GRID
    main = SpecialExchange.__new__(SpecialExchange)
    main.device = SimpleNamespace(image='image')
    x1, y1, *_ = MALL_GRID.area
    main._shop_view = ('image', MALL_GRID, [('a', (x1 + 100, y1 + 10, x1 + 200, y1 + 50))])
    assert not MALL_GRID.drag.vertical and main.shop_view() == [('a', 30, 150)]
