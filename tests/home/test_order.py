from itertools import chain, repeat
from types import SimpleNamespace

import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from assets.home.order.asset import ORDER_SUBMIT
from module.base.button import ClickButton
from module.config.config import Config
from tasks.home.home import Home
from tasks.home.ocr import NeedCounter
from tasks.home.order import OCR_ORDER_COIN, OCR_ORDER_COUNT, OrderCounter, order_income
from tasks.home.purse import coins_counted
from tests.sim import GuardDevice, SimDevice


def cards(main):
    """(column, order, have, need) of the whole cards in view"""
    return [((x - 502) // 200, order.cn, have, need) for x, y, order, have, need in main.order_cards()]


class TestOrderCards:
    @image('home/order_top.webp')
    def test_top(self, main: Home):
        # the second row is cut under its title, its counters are not read
        assert cards(main) == [
            (0, '浮音风铃委托', 0, 5), (1, '尘石砖供应', 0, 70), (2, '蜜汁征集', 200, 200), (3, '桃荔子征集', 0, 200)]
        order = main.order_cards()[0][2]
        assert order.needs[0][1] == 1200017  # 浮音风铃

    @pytest.mark.parametrize('file', ['order_top', 'order_bottom'])
    def test_card_of_a_button(self, file, monkeypatch):
        device = SimDevice()
        device.set_image(image_load(f'collection/home/{file}.webp'))
        main = Home(Config('template'), device=device)
        cards = main.order_cards()
        buttons = main.iter_order_submit()
        assert buttons
        reads = []
        read = main._read_order_counters
        monkeypatch.setattr(main, '_read_order_counters', lambda *args: reads.append(args) or read(*args))
        for button in buttons:
            order = main.order_of(button)
            assert order is next(card[2] for card in cards if abs(card[0] - button.area[0]) <= 12)
            assert order_income(order) > 0
        # one card read for each button
        assert len(reads) == len(buttons)
        assert main.order_of(ClickButton((10, 10, 20, 20), name='SUBMIT')) is None

    @image('home/order_bottom.webp')
    def test_bottom(self, main: Home):
        # the first row is cut above its titles; "0/7" read as "017" without the tight crop
        assert cards(main) == [
            (0, '苗鸡木雕委托', 0, 7), (1, '尘石砖供应', 0, 70),
            (2, '新鲜的蛋征集', 107, 200), (3, '斑红菇征集', 200, 200)]

    @image('home/order_none.webp')
    def test_none(self, main: Home):
        # the title read as 良神石俑批量委托
        assert cards(main) == [(0, '尘石砖供应', 0, 70), (1, '狼神石俑批量委托', 0, 20), (2, '月麻布订单', 1, 17)]

    @image('home/order_none.webp')
    def test_refresh_icons(self, main: Home):
        # each whole card has its refresh icon 92 px right of and 114 px above its label; 总刷新次数: 6
        from assets.home.order.asset import ORDER_REFRESH
        from tasks.home.order import ORDER_REFRESH_OFFSET
        dx, dy = ORDER_REFRESH_OFFSET
        for x, y, *_ in main.order_cards():
            icons = main.match_multi(ORDER_REFRESH, search=(x + dx - 25, y + dy - 25, x + dx + 25, y + dy + 25))
            assert len(icons) == 1
            cx, cy = icons[0].area[0] + 12, icons[0].area[1] + 12
            assert abs(cx - x - dx) <= 3 and abs(cy - y - dy) <= 3
        assert main.order_refresh_left() == 6

    @image('home/order_ready_counter.webp')
    def test_ready_counter(self, main: Home):
        # "7/7" of a card ready to submit read as "717", the need comes from the order
        assert cards(main) == [
            (0, '浮音风铃委托', 0, 5), (1, '桃荔子征集', 0, 200),
            (2, '苗鸡木雕委托', 7, 7), (3, '狼神石俑批量委托', 0, 20)]


class TestNeedCounter:
    def test_lost_slash(self):
        def read(text, needs):
            have, _, need = NeedCounter((0, 0, 10, 10), needs=needs, name='TEST').format_result(text)
            return have, need

        assert read('717', [7]) == (7, 7)
        assert read('0170', [70]) == (0, 70)
        # the needs of a recipe tell which digits are the needed part
        assert read('643713', [3, 1]) == (6437, 3)
        assert read('6771', [2, 1, 1]) == (67, 1)
        assert read('6437/3', [3, 1]) == (6437, 3)
        assert read('6771', []) == (0, 0)

    def test_end_of_the_ring(self):
        # JP, 12-25: the counter of 7 of 13 orders on the board
        def read(text, needs):
            have, _, need = OrderCounter((0, 0, 10, 10), needs=needs, name='TEST').format_result(text)
            return have, need

        assert read('0/231', [23]) == (0, 23) and read('0/381', [38]) == (0, 38)
        assert read('2/1081', [108]) == (2, 108) and read('4/601', [60]) == (4, 60)
        # the slash is lost as well
        assert read('07231', [23]) == (0, 23)
        # a need that ends with 1 is what it says
        assert read('5/21', [2, 21]) == (5, 21) and read('5/21', [21]) == (5, 21)
        assert read('0/232', [23])[1] != 23

    def test_slash_read_as_a_letter(self):
        def read(text, needs):
            have, _, need = NeedCounter((0, 0, 10, 10), needs=needs, name='TEST').format_result(text)
            return have, need

        assert read('0i2', [2, 5]) == (0, 2) and read('12|5', [2, 5]) == (12, 5) and read('3l2', [2, 5]) == (3, 2)
        # only for an amount the recipe takes, and with one letter
        assert read('0i3', [2, 5]) == (0, 0) and read('0i2', []) == (0, 0) and read('0ii2', [2, 5]) == (0, 0)


class TestOrderDisambiguation:
    def test_duplicate_name_disambiguation(self):
        from tasks.home.order import disambiguate_order, order_candidates, parse_order_reward

        # 迷你狼神石俑委托: tutorial lv=1 reward=7000 (1000001) vs repeatable lv=3 reward=40000 (1101041)
        wolf = order_candidates('迷你狼神石俑委托')
        assert {o.level for o in wolf} == {1, 3}
        assert disambiguate_order(wolf, need_counts=[7], level=3).id == 1101041
        assert disambiguate_order(wolf, need_counts=[7], level=1).id == 1000001
        assert disambiguate_order(wolf, need_counts=[7], reward=40000).id == 1101041
        assert disambiguate_order(wolf, need_counts=[7], reward=7000).id == 1000001
        assert disambiguate_order(wolf, need_counts=[7]).id == 1101041

        # 烟花工坊大采购: 2-need (20, 67) reward 15000 vs (25, 83) reward 18000
        fw = order_candidates('烟花工坊大采购')
        assert len(fw) == 2
        assert disambiguate_order(fw, need_counts=[20, 67]).reward[0][2] == 15000
        assert disambiguate_order(fw, need_counts=[25, 83]).reward[0][2] == 18000
        assert disambiguate_order(fw, need_counts=[25]).reward[0][2] == 18000
        assert disambiguate_order(fw, reward=15000).needs == (('common_item', 303008, 20), ('common_item', 303005, 67))
        assert disambiguate_order(fw, reward=18000).needs == (('common_item', 303008, 25), ('common_item', 303005, 83))

        # Reward parser handles coin-icon prefix and UP-badge trailing artifacts
        assert parse_order_reward('0X40000', expected=[40000, 7000]) == 40000
        assert parse_order_reward('0X80001', expected=[8000]) == 8000
        assert parse_order_reward('X18000W', expected=[15000, 18000]) == 18000

    def test_multi_need_order_card_reads_both_counters(self, monkeypatch):
        from types import SimpleNamespace
        from tasks.home import order as home_order
        from tasks.home.order import HomeOrder

        ho = HomeOrder.__new__(HomeOrder)
        ho.config = SimpleNamespace(is_template_config=True)
        ho.device = SimpleNamespace(image=None)
        ho.match_multi = lambda asset, search=None: [SimpleNamespace(area=(502, 266, 560, 286))]

        monkeypatch.setattr(home_order.Ocr, 'ocr_single_line', lambda self, img: '烟花工坊大采购')
        monkeypatch.setattr(
            home_order.Ocr, 'detect_and_ocr',
            lambda self, img: [
                SimpleNamespace(ocr_text='10/25', box=(470, 326, 520, 350)),
                SimpleNamespace(ocr_text='30/83', box=(540, 326, 590, 350)),
            ],
        )
        found = ho.order_cards()
        assert len(found) == 1
        _, _, kw, have, need = found[0]
        assert kw.cn == '烟花工坊大采购'
        assert kw.reward[0][2] == 18000
        assert have == (10, 30) and need == (25, 83)


class TestOrderCardsJP:
    @image('home/jp_order_ready.webp')
    def test_ready_counter_of_three_digits(self, main: Home):
        # the JP counter 167/167 is wider than the CN one: the last digit was cut by the region
        from module.base.lang import set_game_lang
        set_game_lang('jp')
        try:
            cards = main.order_cards()
            # 納品: the gold button of every order that can be handed in
            submits = len(main.match_multi(ORDER_SUBMIT, search=(420, 100, 1250, 630)))
        finally:
            set_game_lang('cn')
        assert [(card[2].cn, card[3], card[4]) for card in cards] == [('闪锡海量收购', 167, 167)]
        assert submits == 4

    @image('home/jp_order_ready.webp')
    def test_parts_of_a_card(self, main: Home, monkeypatch):
        # The label of JP starts 19 px further left: no button was told to be of its card, so the coin guide handed
        # nothing in, the income was missing in the record and no card was ever refreshed
        from module.base.lang import set_game_lang
        set_game_lang('jp')
        try:
            (x, y, order, _, _), = main.order_cards()
            button = next(b for b in main.iter_order_submit() if b.area[1] > 400)
            assert main.order_of(button) == order
            assert [b.area for b in main.iter_order_submit(guide=True)] == [button.area]
            left = iter((6, 5, 5))
            monkeypatch.setattr(main, 'order_refresh_left', lambda: next(left))
            monkeypatch.setattr(main, 'wait_until_stable', lambda *args, **kwargs: True)
            monkeypatch.setattr(main.device, 'click_record_clear', lambda: None, raising=False)
            assert main.order_refresh_one(x, y)
        finally:
            set_game_lang('cn')
        x1, y1, x2, y2 = main.device.clicks[-1].area
        assert x1 < 594 < x2 and y1 < 240 < y2

    @image('home/jp_order_ready.webp')
    def test_the_whole_title(self, main: Home, monkeypatch):
        # 閃錫の超大量買取 is short, 青銅のインゴットの超大量供給 ends 114 px right of the label
        from module.base.lang import set_game_lang
        from tasks.home import order as home_order
        areas = []
        read = home_order.OrderTitleOcr.ocr_single_line
        monkeypatch.setattr(home_order.OrderTitleOcr, 'ocr_single_line',
                            lambda self, img: areas.append(self.area) or read(self, img))
        set_game_lang('jp')
        try:
            main.order_cards()
        finally:
            set_game_lang('cn')
        assert areas and all(area[2] - area[0] >= 40 + 114 for area in areas)

    @image('home/jp_order_ready.webp')
    def test_tier(self, main: Home, monkeypatch):
        from tasks.home import order as home_order
        assert main._read_order_tier(483, 350) == 1
        # OCR gives the 上級 of the JP board (鏡鉄工芸品の特級依頼, 12-20) with the CN 级
        for text, level in (('上级', 3), ('上級', 3), ('中級', 2), ('中级', 2), ('普通', 1), ('高级', 3), ('', 0)):
            monkeypatch.setattr(home_order.Ocr, 'ocr_single_line', lambda self, img, text=text: text)
            assert main._read_order_tier(483, 350) == level, text

    def test_two_orders_of_one_jp_name(self, monkeypatch):
        # 轻羽冠批量委托 (8, 星识 20-29) and 轻羽冠大量委托 (28, 星识 30-44) have one JP name; only the first was a
        # candidate, so the counter of the second was no known need and the card was left out
        from types import SimpleNamespace

        from module.base.lang import set_game_lang
        from tasks.home import order as home_order
        from tasks.home.order import HomeOrder, order_candidates

        ho = HomeOrder.__new__(HomeOrder)
        ho.config = SimpleNamespace(is_template_config=True)
        ho.device = SimpleNamespace(image=None)
        ho.match_multi = lambda asset, search=None: [SimpleNamespace(area=(502, 266, 560, 286))]
        read = {}
        monkeypatch.setattr(home_order.Ocr, 'ocr_single_line', lambda self, img: self.format_result(read[self.name]))
        set_game_lang('jp')
        try:
            for title, few, many in (('軽羽の冠の大量依頼', '轻羽冠批量委托', '轻羽冠大量委托'),
                                     ('宝石箱の大量依頼', '首饰盒批量委托', '首饰盒大量委托'),
                                     ('森鏡の木鼓の大量依頼', '森镜木鼓批量委托', '森镜木鼓大量委托')):
                assert {o.cn for o in order_candidates(title)} == {few, many}
                for name in (few, many):
                    need = needed_by(name)
                    read.update(OCR_ORDER_TITLE=title, OCR_ORDER_COUNTER=f'3/{need}')
                    assert [(c[2].cn, c[3], c[4]) for c in ho.order_cards()] == [(name, 3, need)]
        finally:
            set_game_lang('cn')
        # the CN names differ, one stays one
        assert {o.cn for o in order_candidates('轻羽冠大量委托')} == {'轻羽冠大量委托'}


def needed_by(cn):
    from tasks.home.keywords import HomeOrder as OrderKeyword
    return next(o.needs[0][2] for o in OrderKeyword.instances.values() if o.cn == cn)


class SimBoard(SimDevice):
    """A board of `count` orders, the first card goes away a few frames after its submit is clicked"""

    def __init__(self, clock, count=9, fade=3):
        self.count = count
        self.fade = fade
        self.clicked = None
        super().__init__(clock)

    def on_click(self, button):
        self.clicked = 0

    def click_record_clear(self):
        pass

    def screenshot(self):
        if self.clicked is not None:
            self.clicked += 1
            if self.clicked == self.fade:
                self.count -= 1
        return super().screenshot()


class ReadHome(Home):
    def on_page(self, page):
        return True

    def is_order_submit_at(self, button):
        return self.device.clicked is None or self.device.clicked < self.device.fade


class BoardHome(ReadHome):
    # the coins of the board read as 1 (live 2026-12-18 to 12-21), the count still reads
    def get_order_coin(self, record=True):
        return 1

    def order_count(self):
        return self.device.count


class TestOrderSubmit:
    def test_count_confirms(self, clock):
        device = SimBoard(clock)
        main = BoardHome(Config('template'), device=device)
        assert main.order_submit_one(ClickButton((1108, 569, 1170, 589), name='SUBMIT'))
        assert device.count == 8

    def test_last_order(self, clock, monkeypatch):
        # live 2026-12-23 13:15:47: the board went from 1/15 to 0/15 while the coins stayed at 1m, the order was taken
        # for not submitted after 12 s
        device = SimBoard(clock, count=1)
        monkeypatch.setattr(OCR_ORDER_COIN, 'ocr_single_line', lambda _: 1000000)
        monkeypatch.setattr(OCR_ORDER_COUNT, 'ocr_single_line', lambda _: (device.count, 15 - device.count, 15))
        main = ReadHome(Config('template'), device=device)
        start = clock.perf_counter()
        assert main.order_submit_one(ClickButton((503, 382, 565, 402), name='SUBMIT'))
        assert device.count == 0
        assert clock.perf_counter() - start < 5

    @pytest.mark.parametrize('income, noted', [(260000, (15739000, False)), (None, (15479000, True))])
    def test_what_it_pays(self, clock, monkeypatch, income, noted):
        # live 2026-12-30 04:09:38: 114m between frames of 14m was noted, and was the sign that the order went through
        device = SimBoard(clock)
        coins = chain([14000000, 114000000, 0, 114000000], repeat(14000000))
        monkeypatch.setattr(OCR_ORDER_COIN, 'ocr_single_line', lambda _: next(coins))
        monkeypatch.setattr(OCR_ORDER_COUNT, 'ocr_single_line', lambda _: (device.count, 15 - device.count, 15))
        main = ReadHome(Config('template'), device=device)
        main.order_of = lambda button: income and SimpleNamespace(
            reward=(('currency', 103, income), ('common_item', 5, 9)))
        coins_counted(main.config, 15479000)
        assert main.order_submit_one(ClickButton((503, 382, 565, 402), name='SUBMIT'))
        assert (main.config.HomeCoin.Value, main.config.HomeCoin.AtLeast) == noted

    def test_count_unread(self, clock, monkeypatch):
        # a counter that is not read is no board without orders
        device = SimBoard(clock, fade=999)
        counts = chain([(1, 14, 15)], repeat((0, 0, 0)))
        monkeypatch.setattr(OCR_ORDER_COIN, 'ocr_single_line', lambda _: 1000000)
        monkeypatch.setattr(OCR_ORDER_COUNT, 'ocr_single_line', lambda _: next(counts))
        main = ReadHome(Config('template'), device=device)
        assert not main.order_submit_one(ClickButton((503, 382, 565, 402), name='SUBMIT'))

    def test_nothing_left(self, clock):
        # a button fading out with its card: the board keeps its count, no order counted
        device = SimBoard(clock, fade=999)
        main = BoardHome(Config('template'), device=device)
        assert not main.order_submit_one(ClickButton((1108, 569, 1170, 589), name='SUBMIT'))


class SlideBoard(SimDevice):
    """12-25 14:04: the coins rise two frames after the tap while the button is not seen for one, then it is back 18 px
    lower, and goes with its card and the count of the board"""

    def __init__(self, clock, orders=1):
        self.orders = orders
        self.coin = 740000
        # frames since the tap that took an order
        self.frames = None
        super().__init__(clock)

    def on_click(self, button):
        if self.frames is None:
            self.frames = 0

    def click_record_clear(self):
        pass

    def screenshot(self):
        if self.frames is not None:
            self.frames += 1
            if self.frames == 2:
                self.coin += 260000
            elif self.frames == 8:
                self.orders, self.frames = self.orders - 1, None
        return super().screenshot()

    def buttons(self):
        if not self.orders or self.frames == 2:
            return []
        y = 382 if self.frames is None or self.frames < 2 else 400
        return [ClickButton((503, y, 565, y + 20), name='ORDER_SUBMIT')]


class TestOrderOnce:
    def visit(self, clock, monkeypatch, orders, count=None):
        device = SlideBoard(clock, orders=orders)
        main = ReadHome(Config('template', task='Home'), device=device)
        monkeypatch.setattr(OCR_ORDER_COIN, 'ocr_single_line', lambda _: device.coin)
        monkeypatch.setattr(OCR_ORDER_COUNT, 'ocr_single_line',
                            lambda _: count(device) if count else (device.orders, 15 - device.orders, 15))
        monkeypatch.setattr(type(main.config.HomeOrderWeek), 'update', lambda self: None)
        main.ui_ensure = lambda page: None
        main.order_top = lambda: None
        main.order_drag = lambda: 0
        main.iter_order_submit = lambda guide=False: device.buttons()
        main.is_order_submit_at = lambda button: Home.is_order_submit_at(main, button)
        return main.order_submit_all(), device

    @pytest.mark.parametrize('orders', [1, 2])
    def test_card_sliding_away(self, clock, monkeypatch, orders):
        # one order was tapped again on its way out and counted twice, 520000 coins for 260000
        done, device = self.visit(clock, monkeypatch, orders)
        assert (done, device.orders, len(device.clicks)) == (orders, 0, orders)

    def test_next_card_in_its_place(self, clock, monkeypatch):
        # the button of the next order is where the last one was, that is no reason to wait to the end
        warned = []
        monkeypatch.setattr('tasks.home.order.logger.warning', warned.append)
        self.visit(clock, monkeypatch, 3)
        assert 'Order submit timeout' not in warned

    def test_count_misread_before_the_tap(self, clock, monkeypatch):
        # 4 read as 14: the right number on the next look is no order that left
        done, device = self.visit(clock, monkeypatch, 1, count=lambda device: (
            device.orders if device.clicks else 14, 1, 15))
        assert (done, len(device.clicks)) == (1, 1)

    def test_count_unread(self, clock, monkeypatch):
        # without the count the coins and the button tell it, as before
        done, _ = self.visit(clock, monkeypatch, 1, count=lambda device: (0, 0, 0))
        assert done


class TestOrderBoard1221:
    # live 2026-12-21: 镜铁 read as 竞铁 matched 空铁工艺特级委托, the two counters of 烟花工坊大采购 read as one text
    @image('home/order_board_1221.webp')
    def test_top(self, main: Home):
        assert [(x, o.cn, h, n) for x, y, o, h, n in main.order_cards()] == [
            (502, '烟花工坊大采购', (8, 11), (25, 83)), (704, '镜铁工艺特级委托', 1, 60),
            (905, '烟花工坊大采购', (8, 11), (25, 83)), (1107, '镜铁工艺特级委托', 1, 60)]
        assert main.order_count() == 9
        assert main.get_order_coin(record=False) == 904482

    @image('home/order_board_1221_drag.webp')
    def test_second_row(self, main: Home):
        assert [o.cn for x, y, o, h, n in main.order_cards()] == [
            '云棉布海量供应', '镜铁工艺特级委托', '石矿特级委托', '硬木板海量供应']


def test_split_counters():
    from tasks.home.order import split_counters
    assert split_counters('8/2511/83', [[20, 25], [67, 83]]) == ['8/25', '11/83']
    assert split_counters('8/25', [[20, 25]]) == ['8/25']
    # a part that is no known need is left alone
    assert split_counters('8/3011/83', [[20, 25], [67, 83]]) == ['8/3011/83']


class SimRefused(SimDevice):
    """A submit the trading post refuses: 交易站操作错误 (12-22 00:51 stuck frame) until its X"""

    def __init__(self, clock):
        from alasio.base.image.imfile import image_load
        from tests.home.test_sale import collection
        self.error = image_load(collection('home/order_trade_error.webp'))
        self.state = 'board'
        super().__init__(clock)

    def render(self):
        return self.error if self.state == 'error' else super().render()

    def on_click(self, button):
        if button.name == 'SUBMIT':
            self.state = 'error'
        elif button.name == 'POPUP_CLOSE':
            self.state = 'board'

    def click_record_clear(self):
        pass


class RefusedHome(BoardHome):
    def order_count(self):
        return 9

    def on_page(self, page):
        if self.device.state == 'board':
            return True
        self.ui_additional()
        return False

    def is_order_submit_at(self, button):
        return True


class TestOrderRefused:
    def test_refused_submit(self, clock):
        # 12-22 00:52: the message had no handler, HomeProduce waited under it until GameStuckError
        device = SimRefused(clock)
        main = RefusedHome(Config('template'), device=device)
        assert main.order_submit_one(ClickButton((1108, 382, 1170, 402), name='SUBMIT')) is None
        assert [str(b) for b in device.clicks] == ['SUBMIT', 'POPUP_CLOSE']
        assert device.state == 'board'

    def test_refused_card_is_not_tapped_again(self, clock, monkeypatch):
        # the refused card stays on the board with its gold button: tapped again, it was refused again, forever
        from tasks.home import order as order_module
        main = Home(Config('template', task='Home'), device=SimDevice(clock))
        first = ClickButton((704, 382, 766, 402), name='ORDER_SUBMIT_1')
        second = ClickButton((1108, 382, 1170, 402), name='ORDER_SUBMIT_2')
        board = [first, second]
        taps = []

        def submit(button):
            taps.append(button)
            if button is first:
                return None
            board.remove(button)
            return True

        monkeypatch.setattr(order_module.OCR_ORDER_COUNT, 'ocr_single_line', lambda image: (9, 6, 15))
        monkeypatch.setattr(order_module, 'home_coin_guide', lambda config: False)
        main.ui_ensure = lambda page: None
        main.get_order_coin = lambda record=True: 1
        main.order_top = lambda: None
        main.on_page = lambda page: True
        main.iter_order_submit = lambda guide=False: list(board)
        main.order_submit_one = submit
        main.order_drag = lambda: False
        monkeypatch.setattr(type(main.config.HomeOrderWeek), 'update', lambda self: None)
        assert main.order_submit_all() == 1
        assert taps == [first, second]


@pytest.mark.parametrize('answers, moved, drags', [
    # The first one got lost: the board was taken for read, the cards further down were never seen
    ([(0, False), (120, True)], 120, 2),
    ([(0, False), (0, False)], 0, 2),
    # It gave way and sprang back: its end, no second drag
    ([(0, True)], 0, 1),
    ([(120, True)], 120, 1),
])
def test_a_lost_drag_is_not_the_end(clock, monkeypatch, answers, moved, drags):
    main = Home(Config('template'), device=SimDevice(clock))
    done = iter(answers)
    monkeypatch.setattr(main, '_order_drag', lambda down: next(done))
    assert main.order_drag() == moved
    assert len(answers) - len(list(done)) == drags


def test_a_board_that_does_not_move(clock, monkeypatch):
    main = Home(Config('template'), device=SimDevice(clock))
    monkeypatch.setattr(main, 'match_multi', lambda *args, **kwargs: [ClickButton((502, 266, 560, 280), name='ROW')])
    assert main.order_drag(down=False) == 0
    assert len(main.device.drags) == 2 and main.device.slow
    # One look at the board after the other, all of them end at once: no GameTooManyClickError
    main.device = GuardDevice(clock)
    for _ in range(8):
        assert main.order_drag() == 0
