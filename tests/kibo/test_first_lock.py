"""
A kibo that walks is locked for 0.6 to 8 s (live 12-27, 5 of 12 locks for 1.1 s or less): the first card flies on the
first locked frame, and what flew when the finger went up is found out.
"""
import time
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.kibo import catch
from tasks.kibo.catch import CROSSHAIR, KiboCatchUI
from tasks.kibo.farm import KiboFarmMixin
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.lost_cards import BossCards
from tasks.kibo.plate import KiboPlate
from tests.kibo.test_aim_closed import frame, player
from tests.kibo.test_catch import _StubCatchUI, _StubTimer
from tests.kibo.test_farm_special import camp, main as main  # noqa: F401 (the fixture)

RAY, BEAST = KiboSpecies.find('星鳐'), KiboSpecies.find('磐甲兽')
X = ('m', *catch.AIM_CANCEL_X)


@pytest.fixture(scope='module')
def lock():
    # In star-link mode, a kibo locked with its rate and the bonus rows
    return frame('starlink_never_caught')


class TestThrow:
    def test_on_the_first_locked_frame(self, lock):
        main = player(KiboCatchUI, [lock])
        waits = []
        send = main.device.touch_send
        main.device.touch_send = lambda builder: waits.extend(
            int(command.split()[1]) for command in builder.commands if command.startswith('w')) or send(builder)
        assert main.starlink_aim(adsorb=True) and main.aim_how == 'ahead' and main.aim_rate > 0
        # The press, the shake of the release, and nothing in between
        assert sum(waits) <= 300 and main.device.log.count('frame') <= 3
        assert X not in main.device.touches and not main.aim_cancelled_x

    def test_the_bonus_rows_fade_in(self, lock):
        # Live 12-27 19:39: only the rate on the first frame
        first = lock.copy()
        first[330:400, 700:] = 0
        main = player(KiboCatchUI, [first, first, lock])
        assert main.is_target_locked() and not main.is_target_aimed()
        main.aim_lock_still = Mock(return_value=False)
        assert main.starlink_aim(adsorb=True) and not main.aim_lock_still.called

    def test_a_rate_before_a_bright_scene(self, lock):
        # Live 12-27 19:36: 100 % on the first frame, with a fifth of the white pixels, seen 2.6 s later
        main = player(KiboCatchUI, [lock])
        x1, y1, x2, y2 = catch.RATE_AREA
        pale = lock.copy()
        pale[y1:y2, x1:x2] = np.minimum(pale[y1:y2, x1:x2], 225)
        main.device.image = pale
        assert main.is_target_locked() and main.is_target_aimed() and main.starlink_rate_shown() > 0

    @pytest.mark.parametrize('kwargs', [{'offset': (0, 18)}, {'adsorb': False}])
    def test_the_next_one_waits(self, lock, monkeypatch, kwargs):
        main = player(KiboCatchUI, [lock])
        still = Mock(return_value=True)
        monkeypatch.setattr(main, 'aim_lock_still', still)
        monkeypatch.setattr(main, 'aim_probe', lambda hold, offset, **kw: False)
        jitter = Mock()
        monkeypatch.setattr(catch.AimHold, 'jitter', jitter)
        assert main.starlink_aim(**{'adsorb': True, **kwargs})
        assert still.called and jitter.called == ('adsorb' not in kwargs)

    def test_the_flag_ends_with_the_aim(self, lock):
        # A special kibo is aimed at by special_aim(), with a still camera
        main = player(KiboCatchUI, [lock])
        main.starlink_aim(adsorb=True)
        assert not main._aim_quick


class _Hold(KiboCatchUI):
    """`locks`: if a kibo is locked at each frame. `rates`: what is read at each lock"""
    def __init__(self, locks, rates=(100.,), plates=()):
        self.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))
        self.locks, self.rates, self.plates = list(locks), list(rates), list(plates)
        self.hold = SimpleNamespace(offset=(0, 0), release_moving=Mock(), jitter=Mock(), cancel_x=Mock(),
                                    release=Mock(), move=Mock())
        self.cancelled = Mock()

    def aim_hold(self):
        self.look()
        return self.hold

    def look(self):
        self.locked = self.locks.pop(0) if len(self.locks) > 1 else self.locks[0]
        self.aim_locks += self.locked

    aim_screenshot = look

    def is_target_locked(self):
        return self.locked

    is_target_aimed = is_target_locked

    def aim_nudge(self, hold):
        return False

    def aim_find(self, hold, sweep=None, **kwargs):
        self.look()
        return self.locked

    def aim_plate(self, hold, **kwargs):
        self.plates.append(kwargs)
        self.look()
        return self.locked

    def aim_rate_read(self):
        return self.rates.pop(0)

    def appear(self, button, **kwargs):
        return False

    def starlink_progress(self):
        return None

    def aim_frame(self, what):
        """No frames from here"""

    def aim_cancel(self, hold):
        self.cancelled()


class TestAgain:
    def test_a_lock_gone_at_once(self):
        ui = _Hold([True], rates=[None, 100.])
        assert ui.starlink_aim(adsorb=True) and ui.aim_how == 'plate' and len(ui.plates) == 1

    def test_only_once(self):
        ui = _Hold([True], rates=[None, None])
        ui.aim_plate = lambda hold, **kwargs: False
        assert not ui.starlink_aim(adsorb=True) and not ui.rates

    def test_not_after_the_first_throw(self):
        ui = _Hold([True], rates=[None])
        ui.aim_probe = lambda hold, offset, **kwargs: False
        assert not ui.starlink_aim(adsorb=True, offset=(0, 18)) and not ui.plates


class TestFingerUp:
    @pytest.mark.parametrize('locks, rates, kwargs, x', [
        # The kibo was locked and is near: it may walk under the crosshair again right then
        ([True, False], [None], {}, True),
        # Nothing was locked in all the time
        ([False], [], {}, False),
        # A stronger card comes next, the view stays on the kibo
        ([True], [30.], {'min_rate': 45.}, False),
        ([True], [0], {}, False),
        # At a boss: the view stays as well
        ([True, False], [None], {'adsorb': False}, False),
    ])
    def test_red_x(self, locks, rates, kwargs, x):
        ui = _Hold(locks, rates)
        assert not ui.starlink_aim(**{'adsorb': True, **kwargs})
        assert ui.hold.cancel_x.called == x == ui.aim_cancelled_x and ui.cancelled.called != x

    def test_the_view_is_level_after_it(self):
        ui = KiboCatchUI.__new__(KiboCatchUI)
        ui.device, ui.camera_pitch = SimpleNamespace(touch=None), Mock()
        ui.kibo_sighted, ui.aim_up, ui.aim_cancelled_x = None, 31., True
        ui._level_camera_pitch()
        ui.camera_pitch.assert_called_once_with(-31.)
        assert ui.aim_up == 0


class TestOnTheWay:
    @pytest.fixture
    def ui(self, monkeypatch):
        # The body 200 px right of the crosshair
        plate = KiboPlate((CROSSHAIR[0] + 200, 200), .9)
        monkeypatch.setattr(catch, 'guard_plates', lambda image: [plate])
        ui = _Hold([True])
        ui.locked = True
        return ui

    def turns(self, ui, **kwargs):
        reached = KiboCatchUI.aim_plate(ui, ui.hold, steps=2, **kwargs)
        return reached, ui.hold.move.called

    def test_stops_at_a_lock(self, ui):
        assert self.turns(ui) == (True, False)

    def test_leaves_another_ones_lock(self, ui):
        assert self.turns(ui, leave=True) == (False, True)

    def test_goes_on_to_the_point_of_the_next_throw(self, ui):
        assert self.turns(ui, offset=(12, 0)) == (False, True)


class _Slip(_StubCatchUI):
    def __init__(self, left, count=25):
        super().__init__(card_counts=(count, count))
        self._card_left = left
        self._card_slots = [SimpleNamespace(index=2, count=count)]
        self.box = SimpleNamespace(came_in=Mock(), full=False)
        self.kibo_box_full_record = lambda: self.box
        self.told = []
        self.kibo_card_slipped = lambda species, rate: self.told.append((species, rate))


def left(count, ago=5., card=1000083, boss=False):
    return card, count, time.time() - ago, 100., RAY, boss


class TestSlip:
    @pytest.mark.parametrize('before, told', [
        (left(26), True),
        # Came back, was read wrong, is another card, too long ago, nothing before
        (left(25), False), (left(28), False), (left(24), False), (left(26, card=1000082), False),
        (left(26, ago=700), False), (None, False),
    ])
    def test_one_card_less(self, before, told):
        ui = _Slip(before)
        ui.card_slip_check()
        assert ui.told == [(RAY, 100.)] * told and ui.box.came_in.called == told
        assert ui._card_left is None
        # Told once
        ui.card_slip_check()
        assert len(ui.told) == told

    def test_at_a_boss(self, monkeypatch):
        saved = []
        file = SimpleNamespace(exists=lambda: False, save=saved.append)
        cards = BossCards(file, limit=10)
        cards.begin()
        cards.add([{'result': 'hit_failed'}])
        ui = _Slip(left(26, boss=True))
        ui.boss_cards = cards
        ui.card_slip_check()
        assert cards.cards == 2 and cards.left() == 8 and saved[-1]['cards'] == 2
        cards.begin()
        cards.add([{'result': 'unknown'}])
        assert cards.cards == 3
        # After the run it belonged to
        ui._card_left, ui.boss_cards = left(26, boss=True), None
        monkeypatch.setattr(BossCards, 'for_config', classmethod(lambda cls, config: cards))
        ui.card_slip_check()
        assert cards.cards == 4

    def test_from_one_catch_to_the_next(self, monkeypatch):
        monkeypatch.setattr(catch, 'Timer', _StubTimer)
        ui = _Slip(None, count=26)
        ui.starlink_aim = lambda **kwargs: False
        assert ui.catch(card='blue', reserve=5, goal=1, wanted=RAY) == 'none' and not ui.told
        ui.card_counts, ui._last_slot_cards, ui.in_starlink = [25], {2: 1000083}, True

        def cards(**kwargs):
            ui._card_slots = [SimpleNamespace(index=2, count=25)]
            return _StubCatchUI.starlink_card_set(ui)
        ui.starlink_card_set = cards
        assert ui.catch(card='blue', reserve=5, goal=1, wanted=RAY) == 'none'
        assert [species for species, _ in ui.told] == [RAY]


class TestWhoseLock:
    @pytest.mark.parametrize('theirs, full', [({0, 5}, True), ({2, 5}, False), (None, False)])
    def test_a_number_nobody_else_has(self, theirs, full):
        ui = _Hold([True])
        ui.starlink_progress, ui.aim_plate_named = lambda: 2, lambda species: None
        assert not ui.starlink_aim(adsorb=True, goal=1, wanted=RAY, theirs=theirs)
        assert (ui.aim_full, ui.aim_beside) == (full, not full)

    @pytest.mark.parametrize('counts, numbers', [
        ({RAY.id: 0, BEAST.id: 3}, {3}), ({RAY.id: 0, BEAST.id: None}, None)])
    def test_the_neighbours(self, counts, numbers):
        ui = SimpleNamespace(kibo_catch_record=lambda: SimpleNamespace(count=lambda s: counts[getattr(s, 'id', s)]))
        assert KiboFarmMixin.farm_neighbours(ui, SimpleNamespace(wants=list(counts)), RAY) == numbers

    @pytest.mark.parametrize('species, rate, full, beside', [
        (RAY, 100., {RAY.id}, set()), (RAY, 70., set(), {RAY.id}), (RAY, 0., set(), {RAY.id}),
        (None, 100., set(), set())])
    def test_a_slipped_card_counts_until_the_codex_says(self, species, rate, full, beside):
        ui = SimpleNamespace(_farm_full=frozenset(), _farm_beside=frozenset())
        KiboFarmMixin.kibo_card_slipped(ui, species, rate)
        assert ui._farm_full == full and ui._farm_beside == beside


@pytest.mark.parametrize('result, folders', [('miss_refunded', 1), ('hit_failed', 0)])
def test_frames_of_a_card_that_came_back(monkeypatch, result, folders):
    monkeypatch.setattr(catch, 'Timer', _StubTimer)
    saved = []
    monkeypatch.setattr(catch, 'save_frame', lambda image, folder, name, **kwargs: saved.append(
        (folder, name.split('_')[1])) or name)
    ui = _StubCatchUI(aim_rate=60., card_counts=(25, 25 if folders else 24))
    aim = ui.starlink_aim

    def thrown(**kwargs):
        ui.aim_frame('throw')
        return aim(**kwargs)
    ui.starlink_aim = thrown
    ui.catch(card='blue', reserve=5, throws=1, throws_more=0)
    assert {folder for folder, _ in saved} == ({catch.BACK_FRAMES_FOLDER} if folders else set())
    if folders:
        assert [kind for _, kind in saved] == ['throw'] + ['flight'] * 3


@pytest.mark.parametrize('plate', [True, False])
def test_the_first_card_by_the_level_of_the_tables(main, monkeypatch, plate):  # noqa: F811
    # Live 12-26 and 12-27: 钻山蜥 of level 48 got a green card first, 0.7 %, wherever its plate was not read
    main.kibo_team = 60

    def beatable(*args):
        main.kibo_level = 48
        return True
    main.kibo_beatable, main.collect_name_needed = beatable, lambda spot: False
    if not plate:
        main.kibo_look, main.kibo_sighted, main.kibo_sighted_plate = lambda **look: None, None, None
        main._kibo_spot_bars = lambda: []
        main._kibo_spot_has_aggro_bar = lambda: True
        main.field_tap = Mock()
    monkeypatch.setattr('tasks.kibo.shiny.plate_name', lambda image, plate: '')
    main.farm_wild_spot(camp(), card='cheapest', goal=1)
    assert main.catch.call_args.kwargs['level'] == 48
