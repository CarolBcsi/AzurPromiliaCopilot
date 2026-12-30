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
from tasks.kibo.collect import collect_stops
from tasks.kibo.farm import KiboFarmMixin
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.lost_cards import BossCards
from tasks.kibo.plate import KiboPlate
from tasks.kibo.target import species_around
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
        x1, y1, x2, y2 = 580, 300, 660, 345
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
        self.hold = SimpleNamespace(offset=(0, 0), release_moving=Mock(), jitter=Mock(), on_x=Mock(),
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

    def aim_nudge(self, hold, moves=()):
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

    def aim_x(self, hold):
        self.aim_cancelled_x = True
        hold.on_x()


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
        assert ui.hold.on_x.called == x == ui.aim_cancelled_x and ui.cancelled.called != x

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
        ui = _Hold([True])
        ui.locked = True
        self.right = 100
        monkeypatch.setattr(catch, 'guard_plates', lambda image, **kwargs: [
            KiboPlate((CROSSHAIR[0] + self.right, 200), .9)])
        return ui

    def turns(self, ui, **kwargs):
        reached = KiboCatchUI.aim_plate(ui, ui.hold, steps=2, **kwargs)
        return reached, ui.hold.move.called

    def test_stops_at_a_lock(self, ui):
        assert self.turns(ui) == (True, False)

    def test_goes_on_past_one_far_from_the_plate(self, ui):
        # Whoever stands there, it is not the one with the plate, and nobody read its name
        self.right = 200
        assert self.turns(ui) == (False, True)

    def test_leaves_another_ones_lock(self, ui):
        assert self.turns(ui, leave=True) == (False, True)

    def test_goes_on_to_the_point_of_the_next_throw(self, ui):
        assert self.turns(ui, offset=(12, 0)) == (False, True)


class _Slip(_StubCatchUI):
    def __init__(self, count=25, card=1000083, **left):
        super().__init__(card_counts=(count, count))
        self._last_slot_cards = {2: card}
        self._card_slots = [SimpleNamespace(index=2, count=count)]
        self._cards_left = {card: entry(count) for card, count in left.pop('left', {}).items()}
        self.box = SimpleNamespace(came_in=Mock(), room=Mock(), full=False)
        self.kibo_box_full_record = lambda: self.box
        self.told = []
        self.kibo_card_slipped = lambda species, rate: self.told.append((species, rate))

    def look(self, count, after, card=1000083):
        """The column read so many seconds after the finger went up at 0"""
        self._last_slot_cards, self._card_slots = {2: card}, [SimpleNamespace(index=2, count=count)]
        self.card_slip_check(after)
        return len(self.told)


def entry(count, boss=False):
    return count, 0., 100., RAY, boss


BLUE, GREEN = 1000083, 1000082


class TestSlip:
    @pytest.mark.parametrize('looks, told', [
        # In the air: it comes back after 4 to 5 s
        ([(47, 2), (48, 12)], 0), ([(48, 2), (48, 12)], 0),
        # Gone, told once
        ([(47, 12), (47, 20)], 1), ([(47, 2), (47, 12), (47, 20)], 1),
        # Read wrong, made or used elsewhere, too long ago
        ([(50, 12)], 0), ([(46, 12)], 0), ([(47, 700)], 0),
    ])
    def test_one_card_less(self, looks, told):
        ui = _Slip(left={BLUE: 48})
        for count, after in looks:
            ui.look(count, after)
        assert ui.told == [(RAY, 100.)] * told and ui.box.came_in.call_count == told

    def test_two_kinds(self):
        # Green let go for blue: each has its own number, and what is not in the column stays open
        ui = _Slip(left={GREEN: 48, BLUE: 20})
        assert ui.look(20, 12) == 0 and set(ui._cards_left) == {GREEN}
        assert ui.look(47, 30, card=GREEN) == 1 and not ui._cards_left

    def test_let_go_again_while_one_is_in_the_air(self, monkeypatch):
        ui = _Slip()
        ui.aim_rate = 100.
        now = [0.]
        monkeypatch.setattr(catch, 'time', SimpleNamespace(time=lambda: now[0]))
        ui.card_left(BLUE, 48, RAY)
        now[0] = 3.
        ui.card_left(BLUE, 47, RAY)
        # From the last time the finger went up, by the number before all of it
        assert ui._cards_left[BLUE][:2] == (48, 3.)
        assert ui.look(47, 12.) == 0 and ui.look(48, 14.) == 0 and not ui._cards_left
        ui.card_left(None, 47, RAY)
        ui.card_left(BLUE, None, RAY)
        assert not ui._cards_left

    def test_a_throw_uses_a_card(self, monkeypatch):
        monkeypatch.setattr(catch, 'Timer', _StubTimer)
        ui = _Slip(count=48, left={BLUE: 48})
        ui.card_counts = [48, 47]
        ui._cards_left[BLUE] = 48, time.time(), 100., RAY, False
        assert ui.catch(card='blue', reserve=5, throws=1) == 'caught'
        assert ui._cards_left[BLUE][0] == 47 and not ui.told

    def test_at_a_boss(self, monkeypatch):
        saved = []
        cards = BossCards(SimpleNamespace(exists=lambda: False, save=saved.append), limit=10)
        cards.begin()
        cards.add([{'result': 'hit_failed'}])
        ui = _Slip()
        ui._cards_left, ui.boss_cards = {BLUE: entry(26, boss=True)}, cards
        assert ui.look(25, 12) == 1
        assert cards.cards == 2 and cards.left() == 8 and saved[-1]['cards'] == 2
        cards.begin()
        cards.add([{'result': 'unknown'}])
        assert cards.cards == 3
        # After the run it belonged to
        ui._cards_left, ui.boss_cards = {BLUE: entry(26, boss=True)}, None
        monkeypatch.setattr(BossCards, 'for_config', classmethod(lambda cls, config: cards))
        assert ui.look(25, 12) == 2 and cards.cards == 4

    def test_from_one_catch_to_the_next(self, monkeypatch):
        monkeypatch.setattr(catch, 'Timer', _StubTimer)
        ui = _Slip(count=26)
        ui.starlink_aim = lambda **kwargs: False

        def visit(count):
            ui.card_counts, ui.in_starlink = [count], True
            ui._last_slot_cards = {2: BLUE}

            def cards(**kwargs):
                ui._card_slots = [SimpleNamespace(index=2, count=count)]
                return _StubCatchUI.starlink_card_set(ui)
            ui.starlink_card_set = cards
            assert ui.catch(card='blue', reserve=5, goal=1, wanted=RAY) == 'none'
            return [species for species, _ in ui.told]
        # Right after it the card may be in the air
        assert visit(26) == [] and visit(25) == []
        count, at, *rest = ui._cards_left[BLUE]
        assert count == 26
        ui._cards_left[BLUE] = count, at - 12, *rest
        assert visit(25) == [RAY]


class TestWhoseLock:
    @pytest.mark.parametrize('theirs, full', [({0, 5}, True), ({2, 5}, False), (None, False)])
    def test_a_number_nobody_else_has(self, theirs, full):
        ui = _Hold([True])
        ui.starlink_progress, ui.aim_plate_named = lambda: 2, lambda species: None
        assert not ui.starlink_aim(adsorb=True, goal=1, wanted=RAY, theirs=theirs)
        assert (ui.aim_full, ui.aim_beside) == (full, not full)

    @pytest.mark.parametrize('wanted', [None, (RAY,), (RAY, BEAST), ()])
    @pytest.mark.parametrize('progress, full', [(2, True), (None, False)])
    def test_one_of_several(self, wanted, progress, full):
        # The guards of a camp while the last places of the house are kept, no plate over the crosshair
        ui = _Hold([True])
        ui.starlink_progress, ui.aim_plate_named = lambda: progress, lambda species: None
        assert ui.starlink_aim(adsorb=True, goal=1, wanted=wanted) is not full
        assert (ui.aim_full, ui.aim_beside) == (full, False)

    @pytest.mark.parametrize('goal, thrown', [(1, False), (5, True)])
    def test_a_number_that_stays_unread(self, clock, goal, thrown):
        # Caught before, and by whom is not told: no second one of a kind in one of the last places
        ui = _Hold([True])
        ui.starlink_progress, ui.aim_plate_named = lambda: clock.tick(.2) or 0, lambda species: None
        assert ui.starlink_aim(adsorb=True, goal=goal, wanted=RAY, theirs={5}) == thrown
        assert (ui.aim_full, ui.aim_beside) == (False, not thrown)

    def test_the_lock_goes_away_meanwhile(self, clock):
        # No card into the air: the finger looks for the kibo once more, or lets go
        ui = _Hold([True, True, False], rates=[100.])
        ui.starlink_progress = lambda: clock.tick(.2) or 0
        assert not ui.starlink_aim(adsorb=True, goal=5) and not ui.hold.release_moving.called
        assert len(ui.plates) == 1 and (ui.cancelled.called or ui.hold.on_x.called)
        ui = _Hold([True, True] + [False] * 5 + [True], rates=[100., 100.])
        ui.starlink_progress = lambda: clock.tick(.2) or 0
        assert ui.starlink_aim(adsorb=True, goal=5) and ui.hold.release_moving.called and not ui.rates

    @pytest.mark.parametrize('counts, numbers', [
        ({RAY.id: 0, BEAST.id: 3}, {3}), ({RAY.id: 0, BEAST.id: None}, None)])
    @pytest.mark.parametrize('around', [True, False])
    def test_the_neighbours(self, monkeypatch, around, counts, numbers):
        # `wants` has lost the one that is too strong for the team
        monkeypatch.setattr('tasks.kibo.farm.species_around', lambda spot, trial=None: set(counts) if around else set())
        ui = SimpleNamespace(kibo_trial=None, kibo_catch_record=lambda: SimpleNamespace(count=counts.get),
                             _farm_used=frozenset())
        spot = SimpleNamespace(target=None, wants={RAY.id: 1.}, members={} if around else counts, key='here')
        assert KiboFarmMixin.farm_neighbours(ui, spot, RAY) == numbers
        # After a card that was used up here, one of them may have one more
        ui._farm_used = frozenset({'here'})
        assert KiboFarmMixin.farm_neighbours(ui, spot, RAY) == (numbers and {3, 4})

    def test_all_that_live_around_a_stop(self):
        stop = next(s for s in collect_stops({RAY.id}) if len(s.members) > 1)
        assert set(stop.members) <= species_around(stop.target)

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


@pytest.mark.parametrize('cancelled_x, pitched', [(True, 1), (False, 0)])
def test_a_sky_after_the_red_x_hides_the_hud(monkeypatch, cancelled_x, pitched):
    """Looking up about 80 degrees, nothing told the world HUD: no level view, and the next task had no page"""
    monkeypatch.setattr(catch, 'Timer', _StubTimer)
    ui = _StubCatchUI()
    looks, ui.sky = [], False

    def aim(**kwargs):
        ui.aim_cancelled_x, ui.aim_up = cancelled_x, 80.
        return False

    def leave():
        ui.in_starlink, ui.sky = False, True
        return True

    def level():
        looks.append(ui.waited)
        ui.sky, ui.aim_up = False, 0.

    def additional():
        ui.waited += 1
        return False
    ui.waited = 0
    ui.starlink_aim, ui.handle_starlink_exit, ui._level_camera_pitch = aim, leave, level
    ui.ui_additional, ui.is_drag_lost = additional, lambda before: False
    ui.is_in_main = lambda: not ui.in_starlink and not ui.sky
    assert ui.catch(card='blue', reserve=5) == 'none' and len(looks) == pitched
    # Not at once: star-link mode closes first, a drag then is lost
    assert not looks or looks[0] >= 2


class TestSweepPlate:
    """Live 12-27 22:36: 25 s of sweeps with the plate of a 环尾猴 in the picture, twice"""

    @staticmethod
    def run(monkeypatch, plates, wanted=RAY, locks_at=None, shown=range(8, 99), still=True):
        # `shown`: steps of the sweep with a plate in the picture
        ui, steps = _Hold([False]), []
        ui.hold.move = lambda offset, wait=0: setattr(ui.hold, 'offset', offset)

        def look():
            steps.append(ui.hold.offset)
            ui.locked = False
        ui.aim_screenshot = look
        ui.aim_plate_named = lambda species: plates.pop(0) if plates else None
        ui.aim_plate = lambda hold, start=None, **kwargs: start == locks_at
        ui.aim_lock_still = lambda hold: still
        monkeypatch.setattr(catch, 'guard_plates', lambda image, fine=False: [1] if len(steps) in shown else [])
        found = KiboCatchUI.aim_find(ui, ui.hold, use_plates=True, wanted=wanted)
        return found, len(steps)

    def test_aimed_at(self, monkeypatch):
        plate = SimpleNamespace(body=(456, 160))
        found, looks = self.run(monkeypatch, [plate], locks_at=(456, 160))
        assert found and looks < 12

    def test_in_vain(self, monkeypatch):
        # Another species, then the plate of one that stays out of reach: the sweep goes on to its end
        plates = [None, SimpleNamespace(body=(1, 1))]
        found, looks = self.run(monkeypatch, plates, locks_at=(2, 2))
        assert not found and looks == len(list(catch.aim_sweep())) + catch.SWEEP_PLATES

    def test_out_of_reach(self, monkeypatch):
        # On its body and not selected: the rest of the sweep is not for that one
        plates = [SimpleNamespace(body=(456, 160))] * 3
        found, looks = self.run(monkeypatch, plates, locks_at=(456, 160), still=False)
        assert not found and len(plates) == 2 and looks == len(list(catch.aim_sweep())) + 1

    @pytest.mark.parametrize('metres, near', [(300, False), (10, True)])
    def test_not_onto_another_one(self, monkeypatch, metres, near):
        # The plate that was read is missed on one frame, and another one is in the picture, maybe a special one
        plate = KiboPlate(icon=(456 + metres, 160), similarity=.9)
        monkeypatch.setattr(catch, 'guard_plates', lambda image, fine=False: [plate])
        ui, moves = _Hold([False]), []
        ui.hold.move = lambda offset, wait=0: moves.append(offset)
        body = KiboPlate(icon=(456, 160), similarity=.9).body
        assert not KiboCatchUI.aim_plate(ui, ui.hold, start=body, steps=1) and bool(moves) == near

    def test_none_in_the_picture(self, monkeypatch):
        assert self.run(monkeypatch, [], shown=()) == (False, len(list(catch.aim_sweep())))

    @pytest.mark.parametrize('names, aimed', [
        # An ordinary kibo beside the guards of a camp, alone and nearer than one of them; a special one; nothing read
        (('呼姆猴',), None), (('呼姆猴', '磐甲兽'), 1), (('异色星鳐', '呼姆猴'), None), (('',), None),
        (('', '星鳐'), 1)])
    def test_only_the_guards_of_a_camp(self, monkeypatch, names, aimed):
        plates = [SimpleNamespace(name=name, body=(400 + k, 160), distance=lambda point, k=k: k)
                  for k, name in enumerate(names)]
        monkeypatch.setattr('tasks.kibo.shiny.catch_plates', lambda image: plates)
        monkeypatch.setattr('tasks.kibo.shiny.plate_name', lambda image, plate: plate.name)
        monkeypatch.setattr(catch, 'guard_plates', lambda image, fine=False: plates)
        ui, looks, starts = _Hold([False]), [], []
        ui.hold.move = lambda offset, wait=0: setattr(ui.hold, 'offset', offset)
        ui.aim_screenshot = lambda: looks.append(1)
        ui.locked = False
        ui.aim_plate = lambda hold, start=None, **kwargs: starts.append(start) or True
        ui.aim_lock_still = lambda hold: True
        assert KiboCatchUI.aim_find(ui, ui.hold, use_plates=True, wanted=(RAY, BEAST)) is (aimed is not None)
        assert starts == ([] if aimed is None else [plates[aimed].body])
        # Without a guard's name the whole sweep is gone through, as without plates
        assert aimed is not None or len(looks) == len(list(catch.aim_sweep())) + catch.SWEEP_PLATES

    def test_a_guard_without_a_name_is_still_found_by_the_sweep(self, monkeypatch):
        monkeypatch.setattr('tasks.kibo.shiny.catch_plates', lambda image: [SimpleNamespace(body=(1, 1))])
        monkeypatch.setattr('tasks.kibo.shiny.plate_name', lambda image, plate: '')
        monkeypatch.setattr(catch, 'guard_plates', lambda image, fine=False: [1])
        ui = _Hold([False] * 20 + [True])
        ui.aim_probe = lambda hold, offset, settle=0: True
        assert KiboCatchUI.aim_find(ui, ui.hold, use_plates=True, wanted=(RAY, BEAST))

    def test_several_through_the_whole_catch(self, monkeypatch):
        monkeypatch.setattr(catch, 'Timer', _StubTimer)
        ui, aims, left = _StubCatchUI(), [], []
        ui.starlink_aim = lambda **kwargs: aims.append(kwargs['wanted']) or False
        ui.card_left = lambda card, count, species, boss=False: left.append(species)
        assert ui.catch(card='blue', reserve=5, wanted=(RAY, BEAST)) == 'none'
        assert set(aims) == {(RAY, BEAST)} and set(left) == {None}

    def test_several_while_the_last_places_are_kept(self, monkeypatch):
        # No goal is given, the catch has one of its own then
        monkeypatch.setattr(catch, 'Timer', _StubTimer)
        monkeypatch.setattr(catch, 'kibo_room_kept', lambda config: True)
        monkeypatch.setattr(catch, 'kibo_room_special', lambda config: False)
        ui, hold, goals = _StubCatchUI(), _Hold([True]), []
        hold.starlink_progress, hold.aim_plate_named = lambda: 2, lambda species: None

        def aim(**kwargs):
            goals.append(kwargs['goal'])
            thrown = hold.starlink_aim(**kwargs)
            ui.aim_full, ui.aim_beside, ui.aim_progress = hold.aim_full, hold.aim_beside, hold.aim_progress
            return thrown

        ui.starlink_aim = aim
        assert ui.catch(card='blue', reserve=5, wanted=(RAY, BEAST)) == 'box_full'
        assert goals == [1] and not hold.hold.release_moving.called and not hold.hold.release.called

    @pytest.mark.parametrize('names, found', [
        (('环尾猴',), 0), (('异色环尾猴', '呼姆猴'), 1), (('异色环尾猴',), None), (('',), None), (('星云伊欧',), None)])
    def test_any_ordinary_one(self, monkeypatch, names, found):
        plates = [SimpleNamespace(name=name, distance=lambda point, k=k: k) for k, name in enumerate(names)]
        monkeypatch.setattr('tasks.kibo.shiny.catch_plates', lambda image: plates)
        monkeypatch.setattr('tasks.kibo.shiny.plate_name', lambda image, plate: plate.name)
        ui = SimpleNamespace(device=SimpleNamespace(image=None))
        assert KiboCatchUI.aim_plate_named(ui, None) is (None if found is None else plates[found])
