"""No card at a rate of 0 %, at most one at a rate nobody knows, and the ends of throws that come to nothing"""
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from alasio.base.image.imfile import image_load

import tasks.kibo.catch as catch_mod
from module.base.button import get_button
from module.base.lang import set_game_lang
from module.base.server_day import server_day
from module.config.config import Config
from tasks.kibo import lost_cards
from tasks.kibo.catch import REFUNDS_IN_ROW, CardSlot
from tasks.kibo.lost_cards import LOST_CATCHES, LOST_IN_ROW, LOST_MOST, UNREAD_CHANCE, LostCards, is_catch_over
from tasks.kibo.special_catch import REFUNDS_AROUND, ZERO_LOOKS
from tests.conftest import lost_row
from tests.kibo.test_catch import _StubCatchUI, _StubTimer
from tests.kibo.test_special import Catcher
from tests.jp_util import jp as jp  # noqa: F401 (the fixture)


def load(name):
    return image_load(f'collection/kibo/{name}.webp')


class _Still(catch_mod.KiboCatchUI):
    """The finger on one picture that does not change"""

    def __init__(self, image):
        self.device = SimpleNamespace(image=image, stuck_record_add=lambda button: None)
        self.done = []

    def aim_hold(self):
        return SimpleNamespace(offset=(0, 0), release=lambda: self.done.append('thrown'))

    def aim_cancel(self, hold):
        self.done.append('cancelled')

    def aim_lock_still(self, hold):
        return self.is_target_locked()

    def aim_nudge(self, hold, moves=()):
        return False

    def aim_find(self, hold, sweep=None, **kwargs):
        return False

    def aim_screenshot(self):
        pass


class TestSign:
    @pytest.mark.parametrize('name', ['starlink_hp_high', 'starlink_hp_high_far'])
    def test_too_much_hp(self, name):
        """Live 12-26 at the 星彩蓝羽西格尼: a lone 0 % is told by the mark on the arc, not by its white pixels"""
        main = _Still(load(name))
        assert main.is_target_locked() and main.is_lock_refused()
        assert not main.starlink_aim(use_plates=False) and main.done == ['cancelled']
        assert main.aim_zero_rate and main.aim_zero_why == 'hp' and not main.aim_low_rate

    def test_too_much_hp_beside_the_distance(self):
        """Live 12-27 at 异色星鳐: 「24m」 stood left of 「0%」 and the crop read as 24.0 %, a card flew at nothing"""
        main = _Still(load('starlink_hp_high_distance'))
        assert main.is_target_locked() and main.is_lock_refused()
        assert catch_mod.OCR_RATE.ocr_single_line(main.device.image) == 0.0
        assert main.starlink_rate_shown() == 0.0
        assert not main.starlink_aim(use_plates=False) and main.done == ['cancelled']
        assert main.aim_zero_rate and main.aim_zero_why == 'hp' and not main.aim_low_rate

    @pytest.mark.parametrize('words, rate', [
        ('24 0', 0.0), ('24 91.7', 91.7), ('100%', 100.0), ('48.3%', 48.3), ('0%', 0.0), ('240%', None), ('', None),
        ('1008', 100.0), ('24 1008', 100.0), ('48.38', 48.3), ('24m 48,3%', 48.3),
        ('24', None), ('24m', None), ('08', None), ('48 3', None), ('47.0', 47.0)])
    def test_the_rate_is_the_rightmost_number(self, words, rate):
        assert catch_mod.OCR_RATE.format_result(words) == rate

    @pytest.mark.parametrize('words, why', [
        ('血量过高', 'hp'), ('等级过高', 'level'), ('HP制限', 'hp'), ('レベル制限', 'level'), ('', 'hp')])
    def test_why(self, monkeypatch, words, why):
        monkeypatch.setattr(catch_mod, 'OCR_LOCK_REFUSED', SimpleNamespace(ocr_single_line=lambda image: words))
        assert _Still(None).lock_refused_why() == why

    @pytest.mark.parametrize('name', [
        'starlink_locked_day', 'starlink_locked_held', 'starlink_selected_progress', 'starlink_never_caught',
        'lock_1of5', 'lock_2of5_pink', 'lock_4of5', 'lock_5of5_lifted', 'rare_lock_plate', 'special_lock_marker',
        'jp_lock_plate', 'starlink_day', 'starlink_night'])
    def test_any_other_lock(self, name):
        assert not _Still(load(name)).is_lock_refused()

    @pytest.mark.parametrize('name', ['jp_lock_rows', 'jp_lock_plate', 'jp_lock_5of5_lifted', 'jp_lock_thin_rate'])
    def test_the_rate_in_japanese(self, name, jp):
        # Its % is thinner: the CN sign alone, .54 to .59 on it, missed 12 of 94 locks of the films of 12-29
        main = _Still(load(name))
        sign = next(sign for sign in get_button(catch_mod.RATE_SIGN).templates if sign.lang == 'jp')
        assert sign.match(main.device.image, similarity=.75)
        assert main.is_rate_shown()
        main.device.image = main.device.image.copy()
        main.device.image[315:340, 625:655] = 90
        assert not main.is_rate_shown()

    def test_the_bonus_rows_in_japanese(self):
        # Without them a 0.0 is never sure and the stronger card never comes
        main = _Still(load('jp_lock_plate'))
        assert not main.appear(catch_mod.LOCK_BONUS)
        set_game_lang('jp')
        try:
            assert main.is_target_aimed()
        finally:
            set_game_lang('cn')


class _Cards(_StubCatchUI):
    """A column of white, green and blue, each with its rate (None: not read), and what becomes of each throw"""
    FAMILIES = ('white', 'green', 'blue')

    def __init__(self, rates, results=(), why='', bonus=True):
        super().__init__(card_counts=(50,))
        self.rates, self.results, self.why = rates, list(results), why
        self.slot, self.aims, self.left, self.told = 0, [], 50, None

    def loop(self, skip_first=True):
        return range(500)

    def slots(self):
        return [CardSlot(index=i, family=f, count=self.left, selected=i == self.slot, button=None)
                for i, f in enumerate(self.FAMILIES)]

    def starlink_card_set(self, card='cheapest', reserve=0, min_index=0, **kwargs):
        self._card_slots = self.slots()
        slot = self.card_choose(self._card_slots, card=card, reserve=reserve, min_index=min_index)
        self.slot = slot.index
        return slot

    def starlink_card_count(self):
        # Asked more than once after a throw
        if self.told is not self.throws_log[-1]:
            self.told = self.throws_log[-1]
            self.left -= self.results.pop(0) != 'back'
        return self.left

    def aim_hold(self):
        return SimpleNamespace(offset=(0, 0), release=lambda: None, release_moving=lambda: None, jitter=lambda: None)

    def aim_cancel(self, hold):
        pass

    def aim_lock_still(self, hold):
        return True

    def aim_probe(self, hold, offset):
        return True

    def aim_screenshot(self):
        pass

    def aim_rate_read(self, looks=4):
        self.aims.append(self.slot)
        rate = self.rates[self.slot]
        self.aim_zero_why = self.why if rate == 0 else ''
        return rate

    def starlink_progress(self):
        return None

    def appear(self, button, *args, **kwargs):
        return button is catch_mod.LOCK_BONUS

    def starlink_aim(self, **kwargs):
        return catch_mod.KiboCatchUI.starlink_aim(self, **kwargs)


@pytest.fixture
def config():
    return Config('template', task='KiboCatch')


@pytest.fixture(autouse=True)
def timers(monkeypatch):
    monkeypatch.setattr(catch_mod, 'Timer', _StubTimer)


class TestCatch:
    @pytest.mark.parametrize('step_up', [True, False])
    def test_the_strongest_card_first(self, step_up):
        ui = _Cards([0., 0., 0.])
        assert ui.catch(card='cheapest', step_up=step_up) == 'zero_rate'
        assert ui.aims == [0, 1, 2] and not ui.throws_log and ui.kibo_seen

    @pytest.mark.parametrize('rates, thrown', [
        ([0., 70., 90.], 70.),
        # Next to nothing with that one too: it climbs on, and the strongest is thrown at any rate
        ([0., 1.5, 90.], 90.), ([0., 0., 1.5], 1.5),
        # Without a 0 % the cheapest is thrown, as such a caller wants it
        ([1.5, 45., 90.], 1.5)])
    def test_a_stronger_card_is_thrown(self, rates, thrown):
        ui = _Cards(rates, results=['used'])
        assert ui.catch(card='cheapest', step_up=False, throws=1) == 'missed'
        assert [row['rate'] for row in ui.throws_log] == [thrown]

    @pytest.mark.parametrize('why', ['hp', 'level'])
    def test_no_card_changes_that(self, why):
        ui = _Cards([0., 90., 90.], why=why)
        assert ui.catch(card='cheapest') == 'zero_rate'
        assert ui.aims == [0] and not ui.throws_log

    @pytest.mark.parametrize('card', ['green', ('green', 'white')])
    def test_only_the_cards_the_player_chose(self, card):
        ui = _Cards([0., 0., 90.])
        assert ui.catch(card=card) == 'zero_rate' and ui.aims == [1]

    @pytest.mark.parametrize('special, cards', [(False, 1), (True, 0)])
    def test_one_card_at_an_unread_rate(self, special, cards):
        ui = _Cards([None] * 3, results=['back'] * 9)
        assert ui.catch(card='cheapest', keep_room=not special) == ('missed' if cards else 'none')
        assert len(ui.throws_log) == cards and len(ui.aims) == cards + 1

    def test_all_cards_come_back(self):
        ui = _Cards([0.7, 0.7, 70.], results=['back'] * 20)
        assert ui.catch(card='cheapest', throws=8) == 'refunded' and len(ui.throws_log) == REFUNDS_IN_ROW
        # One that hits in between: the row begins again
        ui = _Cards([70.] * 3, results=['back'] * 4 + ['used'] + ['back'] * 9)
        ui.CATCH_PACK = False
        assert ui.catch(card='cheapest', throws=8) == 'missed' and len(ui.throws_log) == 8
        # What comes back is not lost
        assert LostCards.for_config(None).rows['cards'] == (1, .7)
        # A boss has a loop of its own
        ui = _Cards([70.] * 3, results=['back'] * 9)
        assert ui.catch(card='blue', boss=True, throws=6) == 'missed' and len(ui.throws_log) == 6


def throws(*results):
    return [{'result': result, 'rate': 50.} for result in results]


class TestLostCards:
    def test_a_row(self, lost_cards_file, monkeypatch):
        LostCards(lost_cards_file).add(throws('hit_failed', 'miss_refunded', 'likely', 'unknown'))
        assert LostCards(lost_cards_file).rows['cards'] == (2, 1.)
        LostCards(lost_cards_file).add(throws('hit_failed', 'caught', 'hit_failed'))
        assert LostCards(lost_cards_file).rows['cards'] == (1, .5)
        for _ in range(LOST_IN_ROW - 2):
            LostCards(lost_cards_file).add(throws('hit_failed'))
        assert not LostCards(lost_cards_file).is_over()
        LostCards(lost_cards_file).add(throws('hit_failed'))
        assert LostCards(lost_cards_file).is_over()
        # A special kibo has a row of its own, and the next day is a new one
        assert not LostCards(lost_cards_file).is_over(special=True)
        monkeypatch.setattr(lost_cards, 'server_day', lambda: 'tomorrow')
        assert not LostCards(lost_cards_file).is_over() and server_day() != 'tomorrow'

    @pytest.mark.parametrize('rate, cards', [
        (100., LOST_IN_ROW), (50., LOST_IN_ROW), (8., LOST_CATCHES / .08),
        # Whatever the rates say: they may be read far too low
        (5., LOST_MOST), (0.5, LOST_MOST),
        # A reading that is broken runs into the wall as well
        (0., LOST_CATCHES / UNREAD_CHANCE)])
    def test_weak_cards_get_more(self, lost_cards_file, rate, cards):
        # A long row at a low rate is bad luck, nothing is wrong
        cards = round(cards)
        LostCards(lost_cards_file).add(lost_row(cards - 1, rate=rate))
        assert not LostCards(lost_cards_file).is_over()
        LostCards(lost_cards_file).add(lost_row(1, rate=rate))
        assert LostCards(lost_cards_file).is_over()

    def test_the_number_of_the_player(self, config, lost_cards_file):
        LostCards(lost_cards_file).add(lost_row(30))
        assert is_catch_over(config)
        config.SpecialKibo.LostCards = 31
        assert not is_catch_over(config)
        config.SpecialKibo.LostCards = 0
        LostCards(lost_cards_file).add(lost_row(500))
        assert not is_catch_over(config) and not LostCards.for_config(config).is_over(special=True)

    def test_told_after_each_card(self, lost_cards_file):
        LostCards(lost_cards_file).add(throws(*['hit_failed'] * 3))
        lost = LostCards(lost_cards_file)
        for results, cards in ((['unknown'], 4), (['miss_refunded'], 3), (['miss_refunded', 'unknown'], 4),
                               (['miss_refunded', 'caught'], 0), (['miss_refunded', 'caught', 'unknown'], 1)):
            lost.add(throws(*results))
            assert LostCards(lost_cards_file).rows['cards'] == (cards, cards / 2)

    def test_an_error_after_the_throw(self, lost_cards_file):
        # A crash that comes again and again is what the wall is for
        ui = _Cards([70.] * 3, results=['used'] * 9)
        ui.starlink_card_count = lambda: 1 / 0
        with pytest.raises(ZeroDivisionError):
            ui.catch(card='cheapest')
        assert len(ui.throws_log) == 1 and LostCards(lost_cards_file).rows['cards'] == (1, .7)

    def test_no_card_is_missing_then(self, lost_cards_file):
        # They did not run out: none are made at home for it
        from tasks.kibo.kibo import KiboCatch
        main = KiboCatch.__new__(KiboCatch)
        main.config = SimpleNamespace(cross_get=lambda *args, **kwargs: True)
        assert main.kibo_craft_cards()
        LostCards(lost_cards_file).add(lost_row())
        assert not main.kibo_craft_cards()

    def test_no_star_link_after_it(self, lost_cards_file):
        ui = _Cards([70.] * 3, results=['used'] * 40)
        ui.CATCH_PACK = False
        for _ in range(4):
            ui.in_starlink = True
            assert ui.catch(card='cheapest', throws=5) == 'missed'
        aims = len(ui.aims)
        ui.in_starlink = True
        assert ui.catch(card='cheapest', throws=5) == 'no_card' and len(ui.aims) == aims == LOST_IN_ROW
        assert ui.catch(card='cheapest', throws=1, keep_room=False) == 'missed'
        assert LostCards(lost_cards_file).rows == {'cards': (LOST_IN_ROW, .7 * LOST_IN_ROW), 'special': (1, .7)}


class TestSpecial:
    @pytest.mark.parametrize('why, words', [('hp', '血量过高'), ('level', '等级过高'), ('', '0%')])
    def test_a_rate_of_nothing(self, config, why, words):
        main, told = Catcher(config, '异色小浮蝶', ['zero_rate'] * 9), []
        main.why = why
        main.special_report = lambda status, kind, action, plane=None, end=False: told.append((status, end, *action))
        assert main.special_run(None) == 'left' and main._special_end == 'zero'
        assert main.log.count('throw0') == ZERO_LOOKS and not any(entry.startswith('hit') for entry in main.log)
        assert told[-1][:2] == ('left', True) and words in told[-1][2] and '没有扔卡' in told[-1][2]

    def test_all_cards_come_back(self, config):
        main = Catcher(config, '异色小浮蝶', ['miss_refunded'] * 30)
        assert main.special_run(None) == 'left' and main._special_end == 'refunded'
        assert main.log.count('throw0') == REFUNDS_IN_ROW
        # From another side after the second one and the fourth one
        assert [i for i, around in enumerate(main.around) if around] == list(REFUNDS_AROUND)

    def test_too_many_cards_lost_today(self, config, lost_cards_file):
        main = Catcher(config, '异色小浮蝶', ['caught'])
        LostCards(lost_cards_file).add(lost_row())
        assert main.special_run(None) == 'caught'
        main = Catcher(config, '异色小浮蝶', ['caught'])
        LostCards(lost_cards_file).add(lost_row(), special=True)
        main.special_face = lambda: None
        assert main.special_run(None) == 'left' and main._special_end == 'lost' and not main.log


def test_a_picture_of_the_sign_with_less_light():
    # The mark is found by its shape
    image = cv2.convertScaleAbs(load('starlink_hp_high'), alpha=0.85)
    assert _Still(np.asarray(image)).is_lock_refused()
