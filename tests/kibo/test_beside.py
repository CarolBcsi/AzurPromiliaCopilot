"""A lock on a kibo beside the wanted one: that this one has all its catches says nothing of the one she came for."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from alasio.testing.screenshot import image

from tasks.kibo import catch
from tasks.kibo.catch import AIM_OVER, CROSSHAIR, KiboCatchUI
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.kibo import KiboCatch
from tasks.kibo.plate import KiboPlate
from tests.kibo.test_catch import _StubTimer
from tests.kibo.test_catch_count import PackStub
from tests.kibo.test_collect import _Run, stop
from tests.kibo.test_farm_special import camp, main as main  # noqa: F401 (the fixture)

RAY, BEAST = KiboSpecies.find('星鳐'), KiboSpecies.find('磐甲兽')


class TestPlateNamed:
    @image('kibo/starlink_full_beside.webp')
    def test_beside_the_lock(self, main: KiboCatchUI):
        # Locked is 普隆 with 5/5, in a fight and without a plate
        plate = main.aim_plate_named(BEAST)
        assert plate.icon == (1085, 108) and plate.body[0] - CROSSHAIR[0] > AIM_OVER
        assert main.aim_plate_named(KiboSpecies.find('普隆')) is None

    @image('kibo/starlink_never_caught.webp')
    def test_over_the_lock(self, main: KiboCatchUI):
        assert abs(main.aim_plate_named(BEAST).body[0] - CROSSHAIR[0]) <= AIM_OVER

    @pytest.mark.parametrize('name, found', [('星鳐', True), ('异色星鳐', False), ('兔耳鳐', False), ('', False)])
    def test_by_its_name(self, monkeypatch, name, found):
        ui, plate = KiboCatchUI.__new__(KiboCatchUI), KiboPlate((640, 200), .8, name=name)
        ui.device = SimpleNamespace(image=None)
        monkeypatch.setattr('tasks.kibo.shiny.catch_plates', lambda image, **kwargs: [plate])
        assert ui.aim_plate_named(RAY) is (plate if found else None)


class _Aim(KiboCatchUI):
    """`locks`: (catches on the panel, x of the plate of the wanted one) at each look, None for no plate in sight"""

    def __init__(self, locks, turned=True):
        self.locks, self.turned = list(locks), turned
        self.turns = []
        self.hold = SimpleNamespace(offset=(0, 0), release=Mock())
        self.aim_probe = lambda hold, offset, settle=None: False
        self.aim_cancel = self.aim_x = lambda hold: None

    def aim_hold(self):
        return self.hold

    def aim_lock_still(self, hold):
        return True

    def aim_rate_read(self):
        self.lock = self.locks.pop(0)
        return 60.9

    def starlink_progress(self):
        return self.lock[0]

    def aim_plate_named(self, species):
        assert species is RAY
        return None if self.lock[1] is None else KiboPlate((self.lock[1], 200), .8)

    def aim_plate(self, hold, start=None, **kwargs):
        self.turns.append(start[0])
        return self.turned

    def run(self, wanted=RAY):
        thrown = self.starlink_aim(goal=1, wanted=wanted)
        assert self.hold.release.called == thrown
        return thrown, self.aim_full, self.aim_beside


class TestAim:
    @pytest.mark.parametrize('locks, turns, ended', [
        # Its own number: none yet
        ([(None, 640)], 0, (True, False, False)),
        # Another one with 3/5: over to its plate, and there it is
        ([(3, 900), (None, 640)], 1, (True, False, False)),
        # The other one stands in front of it
        ([(3, 900), (3, 800)], 1, (False, False, True)),
        # It is not in sight
        ([(3, None)], 0, (False, False, True)),
        # The number is its own after all, over the crosshair or once the aim is on it
        ([(3, 640)], 0, (False, True, False)),
        ([(3, 900), (3, 640)], 1, (False, True, False)),
    ])
    def test_whose_number_it_is(self, locks, turns, ended):
        ui = _Aim(locks)
        assert ui.run() == ended and not ui.locks and len(ui.turns) == turns

    def test_the_aim_does_not_get_there(self):
        assert _Aim([(3, 900)], turned=False).run() == (False, False, True)

    def test_no_name_was_read(self):
        # Whatever stands there, it is done
        assert _Aim([(3, 900)]).run(wanted=None) == (False, True, False)


class _Pack(PackStub):
    def starlink_aim(self, wanted=None, **kwargs):
        thrown = super().starlink_aim(**kwargs)
        # Where the wanted one is not in sight any more
        self.aim_beside, self.aim_full = self.aim_full and wanted is not None, self.aim_full and wanted is None
        return thrown


class TestCatch:
    @pytest.fixture(autouse=True)
    def clock(self, monkeypatch):
        monkeypatch.setattr(catch, 'Timer', _StubTimer)

    def test_after_a_card(self):
        # Live 12-26 02:37: 星鳐 at 60.9 %, none caught before, then a lock at 100 % with 3/5
        ui = _Pack([(0, 60.9), (3, 100.)], notice=None)
        assert ui.run(goal=1, wanted=RAY) == ('missed', 1, ['likely']) and ui.aim_beside

    def test_the_card_was_a_catch(self):
        # Like 飞鳐 at 54.5 % on 12-26 00:25, then 2/5 of another one: 'full' must wait for the notice. That card did
        # not catch, the one 20 minutes later did
        species = KiboSpecies.find('飞鳐')
        ui = _Pack([(None, 54.5), (2, 63.3)], notice=species)
        assert ui.run(goal=1, wanted=species)[0] == 'caught' and ui.caught_kibo is species

    def test_before_a_card(self):
        # Live 12-25 18:04: 环尾猴 by its plate, the first lock with 1/5, its codex page said 0/5
        ui = _Pack([(1, 71.2)], notice=None)
        assert ui.run(goal=1, wanted=KiboSpecies.find('环尾猴')) == ('none', 1, []) and ui.aim_beside
        # None of the last catch
        ui.locks, ui.in_starlink = [(1, 71.2)], True
        assert ui.run(goal=1)[0] == 'full' and not ui.aim_beside


@pytest.mark.parametrize('result, beside, full, unsure', [
    ('full', False, {RAY.id}, set()), ('missed', True, set(), {RAY.id}), ('caught', True, set(), set()),
    ('missed', False, set(), set()),
])
def test_only_its_own_number_passes_it_over(main, monkeypatch, result, beside, full, unsure):  # noqa: F811
    def caught(**kwargs):
        assert kwargs['wanted'] is RAY
        main.aim_beside = beside
        return result
    monkeypatch.setattr('tasks.kibo.shiny.plate_name', lambda image, plate: '星鳐')
    main.catch = caught
    assert main.farm_wild_spot(camp(), goal=1) == result
    assert main._farm_full == full and main._farm_beside == unsure and not KiboCatch._farm_beside


@pytest.mark.parametrize('visit, ended', [
    # (what it ended with, a plate in sight, the lock was on another one)
    # Live 12-26 02:37: the visit was booked as an empty camp and 星鳐 was out of the run
    ([('missed', True, True), ('none', False, False)], 'missed'),
    ([('none', True, True), ('full', True, False), ('full', True, False)], 'missed'),
    ([('missed', True, True), ('missed', True, True)], 'missed'),
    ([('none', True, True), ('caught', True, False)], 'caught'),
    # Five cards at the wanted one itself: no second round
    ([('missed', True, False)], 'missed'),
])
def test_the_visit_goes_on(tmp_path, visit, ended):
    run = _Run(tmp_path, {})
    run.knocked_out, run.caught_times, run.caught_kibo = 0, 1, RAY
    # Nothing is left once it is caught
    run.collect_left = lambda stop, goal: (set(), set())

    def spot(*args, **kwargs):
        result, run.kibo_spot_sighted, run.aim_beside = visit.pop(0)
        return result
    run.farm_wild_spot = spot
    here = stop('near', {RAY.id: 1.}, (10., 0.))
    assert run.collect_visit(here, card='cheapest', reserve=0, goal=1) == ended and not visit
