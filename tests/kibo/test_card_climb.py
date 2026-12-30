"""card='cheapest' steps up over white, green and blue: where it starts, where it ends, and what it reads on the way."""
from dataclasses import replace
from types import SimpleNamespace

import pytest
from alasio.testing.screenshot import image

from module.config.config import Config
from tasks.kibo import catch
from tasks.kibo.catch import CardSlot, KiboCatchUI
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.kibo import KiboCatch
from tasks.kibo.lost_cards import LostCards
from tasks.kibo.plate import KiboPlate
from tests.kibo.test_catch import _StubCatchUI, _StubTimer
from tests.kibo.test_farm import _FakeDev


def slots_of(*cards, selected=0):
    return [CardSlot(i, family, count, i == selected, None) for i, (family, count) in enumerate(cards)]


# The column of the hunt of 12-25 and the rates of its three 普隆, Lv.43 and Lv.45
COLUMN = (('green', 31), ('green', 18), ('blue', 10), ('blue', 240), ('purple', 264))
RATES_45 = (0.6, 0.7, 39.6, 56.0, 100.)
RATES_43 = (0.6, 0.7, 46.0, 61.5, 100.)


class ClimbStub(_StubCatchUI):
    """The lock panel shows `rates` by slot, each throw is caught"""

    def __init__(self, rates, cards=COLUMN):
        super().__init__()
        self.rates = rates
        self.cards = cards
        self.aimed = []

    def starlink_card_set(self, card='cheapest', reserve=0, skip_first_screenshot=True, min_index=0, level=0):
        self._card_slots = slots_of(*self.cards)
        slot = self.card_choose(self._card_slots, card=card, reserve=reserve, min_index=min_index, level=level)
        self.slot = slot
        if slot is not None:
            self.card_counts = [slot.count, slot.count - 1]
        return slot

    def starlink_aim(self, min_rate=0., **kwargs):
        self.aim_rate = rate = self.rates[self.slot.index]
        self.aimed.append(self.slot.index)
        self.aim_low_rate = 0 < rate < min_rate
        self.aim_how = '' if self.aim_low_rate else 'ahead'
        return not self.aim_low_rate


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(catch, 'Timer', _StubTimer)


@pytest.mark.parametrize('level, aimed', [
    # Live 12-25 05:17: 0.6, 0.7, 39.6 and 56 %, then the green ones again, three throws at 0.6 to 0.7 %
    (0, [0, 1, 2, 3]),
    (30, [2, 3]),
    (45, [3]),
])
def test_the_strongest_card_allowed_is_thrown_at_any_rate(level, aimed):
    ui = ClimbStub(RATES_45)
    ui.catch(card='cheapest', reserve=5, throws=1, level=level)
    assert ui.aimed == aimed
    assert [t['rate'] for t in ui.throws_log] == [56.0]
    # The next one of its kind begins there
    assert ui.last_card_min_index == 3
    ui.aimed.clear()
    ui.in_starlink = True
    ui.catch(card='cheapest', reserve=5, throws=1, level=level, card_min_index=ui.last_card_min_index)
    assert ui.aimed == [3]


class PackClimbStub(ClimbStub):
    """`locks`: what the lock panel shows at each aim, (catches of the species, rate). Every card is used up"""

    def __init__(self, locks):
        super().__init__(RATES_45)
        self.locks = list(locks)

    def starlink_card_count(self):
        return self.card_counts[0]

    def starlink_aim(self, min_rate=0., **kwargs):
        self.aim_progress, self.aim_rate = self.locks.pop(0)
        self.aimed.append(self.slot.index)
        self.aim_low_rate, self.aim_full = 0 < self.aim_rate < min_rate, False
        self.aim_how = 'ahead'
        if self.aim_low_rate:
            return False
        self.cards = [(family, count - (i == self.slot.index)) for i, (family, count) in enumerate(self.cards)]
        self.card_counts = [self.card_counts[0] - 1]
        return True


@pytest.mark.parametrize('locks, first, second, in_row', [
    # The next lock tells what became of the throw before, its low rate asks for a better card
    (((3, 76.), (4, 20.), (4, 90.)), 'caught', 'likely', (0, 0.)),
    (((None, 76.), (None, 20.), (None, 90.)), 'likely', 'hit_failed', (1, .9)),
    (((3, 76.), (3, 20.), (3, 90.)), 'hit_failed', 'hit_failed', (2, 1.66)),
    # Two better cards in a row
    (((3, 76.), (4, 20.), (4, 20.), (4, 90.)), 'caught', 'likely', (0, 0.)),
])
def test_a_throw_is_judged_once(monkeypatch, locks, first, second, in_row):
    # Before: the count of its cards was read a second time, now the same, and the card had come back
    lost, told = LostCards(None, readonly=True), []
    monkeypatch.setattr(LostCards, 'for_config', classmethod(lambda cls, config: lost))
    ui = PackClimbStub(locks)
    ui.aim_frames_back = lambda: told.append('back')
    ui.catch(card='cheapest', reserve=5, throws=2)
    assert ui.aimed == [0, *range(len(locks) - 1)] and not ui.locks
    assert [row['result'] for row in ui.throws_log] == [first, second] and not told
    assert lost.rows['cards'] == in_row


def test_a_fair_rate_on_the_way_ends_the_climb():
    ui = ClimbStub((20., 76., 90., 99., 100.))
    ui.catch(card='cheapest', reserve=5, throws=1)
    assert ui.aimed == [0, 1] and ui.last_card_min_index == 1


@pytest.mark.parametrize('kwargs, aimed', [
    # A camp with guards, a flying one: the card selected stays
    ({'card': 'cheapest', 'step_up': False}, [0]),
    # A colour is a choice of the player
    ({'card': 'green'}, [0]),
    ({'card': 'blue'}, [2]),
    ({'card': ('gold', 'purple', 'blue')}, [4]),
])
def test_the_level_changes_nothing_but_the_climb(kwargs, aimed):
    ui = ClimbStub(RATES_43)
    ui.catch(reserve=5, throws=1, level=45, **kwargs)
    assert ui.aimed == aimed


@pytest.mark.parametrize('cards, reserve, level, index', [
    (COLUMN, 5, 25, 0),
    (COLUMN, 5, 26, 2),
    (COLUMN, 5, 42, 2),
    (COLUMN, 5, 43, 3),
    # The reserve of the player holds: the other blue, then the better green
    (COLUMN, 10, 26, 3),
    (COLUMN, 240, 45, 4),
    ((('white', 9), ('green', 9), ('green', 9), ('blue', 5), ('purple', 90)), 5, 45, 2),
    # Only purple and better left: the weakest, as without a climb
    ((('blue', 5), ('purple', 90), ('gold', 90)), 5, 45, 1),
    ((('blue', 5), ('purple', 5)), 5, 45, None),
])
def test_first_card_by_the_level(cards, reserve, level, index):
    slot = KiboCatchUI.card_choose(slots_of(*cards), reserve=reserve, level=level)
    assert (slot.index if slot is not None else None) == index


@image('kibo/starlink_day.webp')
def test_counts_are_read_once_while_the_column_stays(main: KiboCatchUI):
    read = []
    number = main._starlink_card_number
    main._starlink_card_number = lambda image, index, area, selected: read.append(index) or number(
        image, index, area, selected)
    first = main.starlink_cards()
    main._card_counts_keep(first)
    # Once is not enough
    assert main.starlink_cards() == first and read == [0, 1, 2, 3, 4] * 2
    main._card_counts_keep(first)
    read.clear()
    # The selected one is that of the throws
    assert main.starlink_cards() == first and read == [0]
    # One that read differently in between
    main._card_counts_keep([first[0], replace(first[1], count=1), *first[2:]])
    read.clear()
    assert main.starlink_cards() == first and read == [0, 1]
    read.clear()
    # Another card in between: everything again
    main._card_counts = main._card_counts[1:]
    assert main.starlink_cards() == first and read == [0, 1, 2, 3, 4]


class ColumnStub(_StubCatchUI):
    """The real choice on a column whose counts are read as `counts`, one row a look, the last one from there on"""
    starlink_card_set = KiboCatchUI.starlink_card_set
    families = ('green', 'green', 'blue', 'purple', 'gold')

    def __init__(self, counts, selected):
        super().__init__()
        self.counts = list(counts)
        self.selected = selected
        self.clicked = []
        self._stock.known = True
        self._stock.update_slots = lambda *args, **kwargs: {}
        self.device = SimpleNamespace(click=self.click)
        self.interval_reset = lambda *args, **kwargs: None

    def click(self, button):
        self.clicked.append(button)
        self.selected = button

    def get_interval_timer(self, *args, **kwargs):
        return SimpleNamespace(reached=lambda: True)

    def starlink_cards(self):
        row = self.counts.pop(0) if len(self.counts) > 1 else self.counts[0]
        known = self._card_counts or []
        return [CardSlot(i, family, known[i][1] if known and known[i][2] and i != self.selected else row[i],
                         i == self.selected, i) for i, family in enumerate(self.families)]


@pytest.mark.parametrize('selected', [0, 3])
@pytest.mark.parametrize('counts, index', [
    # Blue 24 read as 2 on the first look: no purple card for that (code-b 12-25)
    ([(3, 4, 2, 264, 40), (3, 4, 24, 264, 40)], 2),
    # Really used up: purple, as before
    ([(3, 4, 2, 264, 40)], 3),
])
def test_one_wrong_count_costs_no_purple_card(counts, index, selected):
    ui = ColumnStub(counts, selected)
    slot = ui.starlink_card_set(card='cheapest', reserve=5)
    assert slot.index == index and set(ui.clicked) <= {index}


def test_other_cards_do_not_move_the_start_of_the_cheapest():
    ui = ClimbStub(RATES_45)
    ui.catch(card=('gold', 'purple', 'blue'), reserve=5, throws=1, card_min_index=2)
    assert ui.aimed == [4] and ui.last_card_min_index == 2


@pytest.mark.parametrize('level', [0, 45])
def test_farm_spot_hands_on_the_level_and_remembers_the_card(level, monkeypatch):
    kibo = KiboCatch(config=Config('template', task='KiboCatch'), device=_FakeDev())
    calls = []
    kibo.kibo_follower_away = lambda: None
    kibo._kibo_spot_has_aggro_bar = lambda: False
    kibo.kibo_approach = lambda bearing, far=True, plate_y=None: 0
    kibo.kibo_look = lambda **kwargs: 10.
    kibo.kibo_sighted = {'plate_y': 300, 'bearing': 10}
    kibo.kibo_sighted_plate = KiboPlate((640, 300), 0.8)
    kibo._farm_card_min = {}
    kibo.last_card_min_index = 3
    kibo.catch = lambda **kw: calls.append(kw) or 'missed'
    monkeypatch.setattr('tasks.kibo.shiny.plate_name', lambda image, plate: '普隆')
    monkeypatch.setattr('tasks.kibo.plate.plate_level', lambda image, plate: level)
    spot = SimpleNamespace(plane=100000, species=KiboSpecies.find('普隆'))
    assert kibo.farm_wild_spot(spot, reserve=20) == 'missed'
    assert (calls[0]['card'], calls[0]['reserve'], calls[0]['level']) == ('cheapest', 20, level)
    # The next 普隆 starts with the card this one ended with, another species does not
    kibo.farm_wild_spot(spot, reserve=20)
    assert calls[1]['card_min_index'] == 3 and 'level' not in calls[1]
    kibo.farm_wild_spot(SimpleNamespace(plane=100000, species=KiboSpecies.find('加杜')), reserve=20)
    assert 'card_min_index' not in calls[2]
