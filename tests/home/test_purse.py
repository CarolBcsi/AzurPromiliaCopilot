"""闪亮的硬币 on the dashboard: the fine read of 闪亮奇珍, what is booked since then, and the board that checks it"""
from types import SimpleNamespace

import pytest

from module.config.config import Config
from tasks.home.home import Home
from tasks.home.order import OCR_ORDER_COIN
from tasks.home.purse import coins_counted, coins_earned, coins_seen, coins_spent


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


def test_misread(config):
    coins_counted(config, 14_300_000)
    assert not coins_seen(config, 114_000_000) and not coins_seen(config, 1_000_000) and not coins_seen(config, 0)
    coins_counted(config, 114_300_000)
    assert purse(config) == (14_300_000, False)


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
