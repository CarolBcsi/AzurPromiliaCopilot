"""The look for a chest behind her: a side that was not seen is no proof that there is none"""
from types import SimpleNamespace

import pytest

from tasks.chest.chest import ChestOpen
from tasks.chest.indicator import ChestIndicator
from tasks.map.control.joystick import Turned
from tasks.map.route.planner import RouteStop
from tasks.map.route.target import RouteTarget
from tasks.map.world.world import DONE, FAILED


class Looks(ChestOpen):
    """`turns` are what the turns bring one after the other, `shown` the turn after which a chest is in sight"""
    CHEST_ROW_WAIT = 0

    def __init__(self, monkeypatch, turns, shown=None):
        self.device = SimpleNamespace(screenshot=lambda: None, touch_send=None, image=None)
        self.asked, self.turns, self.chest_count = [], list(turns), 0
        self.__dict__['joystick'] = SimpleNamespace(camera_turn_rest=self.turn)
        chest = ChestIndicator((640, 300), 8, '')
        monkeypatch.setattr('tasks.chest.chest.chest_indicators', lambda _: [chest] if len(self.asked) == shown else [])

    def turn(self, degree):
        self.asked.append(degree)
        return self.turns.pop(0)

    def ensure_on_foot(self):
        pass

    def is_in_main(self, *args, **kwargs):
        return True

    def interact_until_gone(self, *args, **kwargs):
        return False

    def interact_row(self, *args, **kwargs):
        return None

    def is_stop_blocked_by_energy_door(self, stop):
        return False


SEEN, NOT_TAKEN, UNKNOWN = Turned(178., True), Turned(2., False), Turned(180, False)


@pytest.mark.parametrize('turns, asked, unseen', [
    ([SEEN], [180], False),
    ([NOT_TAKEN, SEEN], [180, 178.], False),
    ([NOT_TAKEN, NOT_TAKEN], [180, 178.], True),
    # Nothing told if the view turned: another turn may bring it back
    ([UNKNOWN], [180], True),
])
def test_nothing_behind(monkeypatch, turns, asked, unseen):
    main = Looks(monkeypatch, turns)
    assert main.harvest_nearby_chests() == 0
    assert main.asked == asked and main.chest_side_unseen is unseen and not main.turns


@pytest.mark.parametrize('turns', [[UNKNOWN], [NOT_TAKEN, SEEN]])
def test_a_chest_in_sight_is_enough(monkeypatch, turns):
    main = Looks(monkeypatch, turns, shown=len(turns))
    assert len(main._chest_look_behind(25.)) == 1 and not main.chest_side_unseen


@pytest.mark.parametrize('spawner, turns, result', [
    (50103, [SEEN], DONE),
    (50103, [NOT_TAKEN, NOT_TAKEN], FAILED),
    (50103, [UNKNOWN], FAILED),
])
def test_the_chest_of_a_boss_is_not_booked_as_opened(monkeypatch, spawner, turns, result):
    main = Looks(monkeypatch, turns)
    target = RouteTarget((10., 10.), 'chest', 1, spawner, 100000, height=5.)
    assert main.chest_open(RouteStop(position=(10., 10.), kind='chest', target=target)) == result


def test_a_side_unseen_before_does_not_stay(monkeypatch):
    main = Looks(monkeypatch, [UNKNOWN, SEEN])
    main.harvest_nearby_chests()
    main.harvest_nearby_chests()
    assert main.chest_side_unseen is False
