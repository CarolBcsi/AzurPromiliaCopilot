"""闪亮的硬币 on the dashboard: the fine read of 闪亮奇珍, what is booked since then, and the board that checks it"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from module.config.config import Config
from tasks.home import purse as mod
from tasks.home.home import Home
from tasks.home.order import OCR_ORDER_COIN
from tasks.home.purse import coins_counted, coins_earned, coins_fit, coins_seen, coins_shown, coins_spent


@pytest.fixture
def config():
    return Config('template', task='Home')


def purse(config):
    return config.HomeCoin.Value, config.HomeCoin.AtLeast


def test_day_of_12_30(config):
    # The board alone, a million at a time
    assert coins_seen(config, 14_000_000) and purse(config) == (14_000_000, True)
    coins_counted(config, 15_479_000)
    for proceeds, board in ((190836, 14_000_000), (428755, 15_000_000), (134512, 15_000_000)):
        coins_earned(config, proceeds)
        assert coins_seen(config, board)
    assert purse(config) == (16_233_103, False)
    coins_spent(config, 500_000)
    assert purse(config) == (15_733_103, False)


class Days:
    """The clock of the dashboard"""

    def __init__(self):
        self.now = datetime(2026, 12, 30, 5, tzinfo=timezone.utc)

    def go(self, hours):
        self.now += timedelta(hours=hours)


@pytest.fixture
def days(monkeypatch):
    out = Days()
    monkeypatch.setattr(mod, 'getnow', lambda: out.now)
    monkeypatch.setattr('tasks.home.order.getnow', lambda: out.now)
    monkeypatch.setattr('alasio.config.alasio.store_model.getnow', lambda: out.now)
    return out


def test_misread(config, days):
    coins_counted(config, 14_300_000)
    assert not coins_seen(config, 114_000_000) and not coins_seen(config, 1_000_000) and not coins_seen(config, 0)
    # There may be more than that, until the board says otherwise
    assert purse(config) == (14_300_000, True)
    coins_earned(config, 200_000)
    assert coins_seen(config, 13_000_000) and purse(config) == (14_500_000, False)
    # The next misread stands alone again
    days.go(4)
    assert not coins_seen(config, 114_000_000) and purse(config) == (14_500_000, True)


def test_misread_of_a_lower_bound(config, days):
    coins_seen(config, 14_000_000)
    assert not coins_seen(config, 114_000_000) and coins_seen(config, 14_000_000)
    assert purse(config) == (14_000_000, True)


def test_misread_on_two_visits(config, days):
    # 10.2 million, read as 110m twice: the true reads after it are below a tenth, two visits bring them back as well
    coins_counted(config, 10_200_000)
    assert not coins_seen(config, 109_000_000)
    days.go(1)
    assert coins_seen(config, 109_000_000) and purse(config) == (109_000_000, True)
    days.go(1)
    assert not coins_seen(config, 9_000_000)
    coins_earned(config, 90_000)
    days.go(0.1)
    assert not coins_seen(config, 9_000_000)
    days.go(1)
    assert coins_seen(config, 9_000_000) and purse(config) == (9_000_000, True)


def test_low_read_of_board_and_shop(config, days):
    coins_seen(config, 109_000_000)
    assert not coins_seen(config, 9_000_000)
    coins_counted(config, 10_200_000)
    assert purse(config) == (10_200_000, False)


def test_one_low_misread(config, days):
    # A higher number is no lower bound for that, and nothing is left of it after the next look
    coins_counted(config, 15_479_000)
    assert not coins_seen(config, 1_000_000) and purse(config) == (15_479_000, False)
    days.go(1)
    assert coins_seen(config, 14_000_000)
    days.go(1)
    assert not coins_seen(config, 1_000_000) and purse(config) == (15_479_000, False)


def test_first_figure_on_every_visit(config, days):
    # Live 12-18 to 12-21: the coins of the board read as 1. The number stays for a day, as before
    coins_counted(config, 806_482)
    for _ in range(5):
        days.go(4)
        coins_earned(config, 1_000)
        assert not coins_seen(config, 1)
    assert purse(config) == (811_482, False)


def test_board_after_an_unread_card(config):
    coins_seen(config, 900_001)
    coins_earned(config, None, seen=OCR_ORDER_COIN.format_result('2m'))
    assert purse(config) == (1_000_000, True)


def test_unknown_income_beside_a_misread(config, days):
    coins_counted(config, 14_300_000)
    assert not coins_seen(config, 114_000_000)
    coins_earned(config, None)
    assert coins_seen(config, 13_000_000) and purse(config) == (13_000_000, True)


@pytest.mark.parametrize('hours', [1, 4])
def test_sold_by_hand(config, days, hours):
    # 8 million, 7 more sold by hand, and a sale booked on every visit
    coins_counted(config, 8_000_000)
    days.go(hours)
    assert not coins_seen(config, 14_000_000) and purse(config) == (8_000_000, True)
    coins_earned(config, 90_000)
    # The same visit says nothing new
    days.go(0.1)
    assert not coins_seen(config, 14_000_000)
    days.go(hours)
    assert coins_seen(config, 14_000_000) and purse(config) == (14_000_000, True)


def test_board_and_shop_agree(config, days):
    coins_counted(config, 8_000_000)
    assert not coins_seen(config, 14_000_000)
    days.go(0.1)
    coins_counted(config, 15_479_000)
    assert purse(config) == (15_479_000, False)


def test_shop_misread(config, days):
    # 15.479m without its first figure
    coins_counted(config, 15_479_000)
    coins_counted(config, 5_479_000)
    assert purse(config) == (5_479_000, False)
    for _ in range(2):
        coins_seen(config, 14_000_000)
        assert config.HomeCoin.AtLeast
        coins_earned(config, 90_000)
        days.go(1)
    assert purse(config) == (14_090_000, True)
    coins_counted(config, 15_659_000)
    assert purse(config) == (15_659_000, False)


def test_a_day_is_counted_from_a_read(config, days):
    # A new number on every visit, none says the same as the one before
    coins_counted(config, 8_000_000)
    taken = []
    for visit in range(1, 8):
        days.go(4)
        coins_earned(config, 10_000)
        taken.append(coins_seen(config, 20_000_000 + visit % 2 * 10_000_000))
    assert taken == [False] * 6 + [True]


def test_spent_by_hand(config):
    coins_counted(config, 15_479_000)
    assert coins_seen(config, 11_000_000)
    assert purse(config) == (11_000_000, True)
    # What is booked on a lower bound leaves one
    coins_earned(config, 300_000)
    assert purse(config) == (11_300_000, True)


def test_below_a_million(config):
    # Written out on the board
    assert coins_seen(config, 806_482) and purse(config) == (806_482, False)
    coins_earned(config, None, seen=832_482)
    assert purse(config) == (832_482, True)


@pytest.mark.parametrize('text, value, fits', [
    ('1m', 1_900_000, True), ('1m', 2_100_000, False), ('2m', 2_900_000, True), ('2m', 3_100_000, False),
    ('15m', 15_999_000, True), ('15m', 16_200_000, False), ('806482', 806_482, True), ('806482', 806_483, False)])
def test_room(config, text, value, fits):
    config.HomeCoin.set(value)
    assert coins_fit(config, OCR_ORDER_COIN.format_result(text)) is fits


@pytest.mark.parametrize('value', [900_000, 1_500_000, 2_500_000, 3_100_000, 15_479_000])
def test_a_walk_ends_at_no_page_it_could_know(value):
    # What the dialog of a totem reads with the coins of the dashboard is not less than what the walk was planned with
    text = f'{value // 1_000_000}m' if value >= 1_000_000 else str(value)
    assert coins_shown(value) <= OCR_ORDER_COIN.format_result(text) <= value


class Frames:
    """A device whose frames are the texts of the coins"""

    def __init__(self, *texts):
        self.texts = list(texts)
        self.image = self.texts.pop(0)

    def screenshot(self):
        if self.texts:
            self.image = self.texts.pop(0)
        return self.image

    def stuck_record_check(self):
        pass


@pytest.fixture
def board(config, monkeypatch):
    monkeypatch.setattr(OCR_ORDER_COIN, 'ocr_single_line', OCR_ORDER_COIN.format_result)

    def run(*texts):
        return Home(config, device=Frames(*texts))
    return run


def test_a_second_look(config, board):
    coins_counted(config, 15_479_000)
    main = board('15m', '1m')
    assert main.get_order_coin() == 14_000_000 and main.device.texts == ['1m']
    # 15m without its first digit for one frame
    assert board('5m', '15m', '15m').get_order_coin() == 14_000_000
    assert purse(config) == (15_479_000, False)
    assert board('13m', '13m').get_order_coin() == 12_000_000
    assert purse(config) == (12_000_000, True)
    # The two frames of 12-30 say the same
    assert board('115m', '115m').get_order_coin() == 0
    assert board('115m').get_order_coin(record=False) == 0
    assert purse(config) == (12_000_000, True)


def test_the_loop_notes_no_misread(config, board, monkeypatch):
    noted = []
    main = board('115m', '115m')
    main.loop_state = SimpleNamespace(note_count=lambda *args, **kwargs: noted.append(args))
    coins_counted(config, 15_479_000)
    main.get_order_coin()
    assert noted == []
    main.device = Frames('15m')
    main.get_order_coin()
    assert noted == [('coin', 14_000_000)]
