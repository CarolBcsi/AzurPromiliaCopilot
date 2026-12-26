"""
What shows of a special kibo at the start of a ride goes to the log, and a start that showed nothing of one that was
noticed later is a miss (tasks/kibo/special_ride.py).
"""
from types import SimpleNamespace

import numpy as np
import pytest

from tasks.kibo import special, special_ride
from tasks.kibo.marker import MINIMAP_CENTER, MinimapSpecial, SpecialMarker
from tasks.kibo.special import SpecialWatch
from tasks.kibo.special_catch import SpecialKiboCatch
from tasks.map.resource.resource import MapImage

ICON = MinimapSpecial((MINIMAP_CENTER[0] + 1, MINIMAP_CENTER[1] - 24), .8)
PLANE = 101000


class Control:
    """MapControl as far as a ride goes"""
    nav_riding = False

    def __init__(self):
        self.counted = []

    def _nav_count(self, key):
        self.counted.append(key)

    def fly_takeoff(self, climb_s=1.0):
        self.nav_riding = True
        self._nav_count('fly_takeoff')
        return True


class Rider(SpecialWatch, Control):
    def is_in_main(self):
        return True

    def is_special_hidden(self):
        return False


@pytest.fixture
def ride(monkeypatch):
    """One at (100, 100). `now` is the clock, `told` the lines, `shown` and `icon` what shows, `saddle` if she rides"""
    main = Rider()
    main.now, main.told, main.saved, main.shown, main.icon, main.saddle = 1000., [], [], [], None, True
    main.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8), frame_time=None)
    main.minimap = SimpleNamespace(plane=PLANE, position=(100., 100.), position_time=0., map=MapImage(PLANE),
                                   result=SimpleNamespace(camera=0.))
    monkeypatch.setattr(special_ride.time, 'time', lambda: main.now)
    monkeypatch.setattr(special_ride.logger, 'attr', lambda name, text: main.told.append(text))
    for module in (special, special_ride):
        monkeypatch.setattr(module, 'is_riding', lambda image: main.saddle)
        monkeypatch.setattr(module, 'special_markers', lambda image: list(main.shown))
        monkeypatch.setattr(module, 'minimap_special', lambda image, near=False: main.icon)
    monkeypatch.setattr('tasks.combat.boss_catch.mask_and_save_boss_screenshot',
                        lambda image, prefix='': main.saved.append((image, prefix)))
    monkeypatch.setattr(special, '_LEFT', [])
    monkeypatch.setattr(special_ride, '_RIDES', type(special_ride._RIDES)(maxlen=12))
    return main


def looks(main, seconds, step=.25):
    end, sight = main.now + seconds, None
    while main.now < end:
        main.now += step
        sight = main.special_look() or sight
    return sight


def test_nothing_near_a_known_one(ride):
    special.special_left_add(PLANE, (80., 100.), now=ride.now - 100)
    ride._nav_count('mount')
    looks(ride, 5)
    assert ride.told == ['mount, 20 m to the west, on the left, of a known one (2 min ago): NOTHING in 4.0 s, 16 looks']
    # The minimaps of these seconds
    (image, prefix), = ride.saved
    assert prefix == 'special_ride' and image.shape == (720, 1280, 3)


@pytest.mark.parametrize('sign, told', [
    (SpecialMarker((227, 360), 45, 'left'), 'on the screen, left, 45 m'),
    (SpecialMarker((640, 300), 54), 'on the screen, in the picture, 54 m'),
    (ICON, 'on the minimap only, north, 20 m')])
def test_it_shows(ride, sign, told):
    ride._nav_count('mount')
    looks(ride, 1)
    ride.shown, ride.icon = ([sign], None) if isinstance(sign, SpecialMarker) else ([], sign)
    looks(ride, 2)
    assert len(ride.told) == 1 and ride.told[0].startswith(f'mount, one not known before: {told}, after ')
    assert not ride.saved


def test_missed(ride):
    """12-23 17:35: right over it, noticed on the next ride only"""
    ride._nav_count('mount')
    looks(ride, 5)
    ride.minimap.position = 100., 160.
    ride.now += 10
    assert ride.told == []
    ride._nav_count('mount')
    looks(ride, 5)
    ride.minimap.position = 100., 130.
    ride.shown = [SpecialMarker((640, 300), 25)]
    assert looks(ride, 2) is not None
    # It stands at (100, 155): the nearer one of the two, once
    line, = ride.told
    assert line.startswith('MISSED: mount 5 m from it, ') and line.endswith('NOTHING in 4.0 s, 16 looks, and 1 more')
    assert len(ride.saved) == 1
    ride.told.clear()
    assert looks(ride, 2) is not None and not ride.told


@pytest.mark.parametrize('place, plane, later', [((300., 100.), PLANE, 10), ((100., 130.), 100000, 10),
                                                 ((100., 130.), PLANE, 400)])
def test_no_miss(ride, place, plane, later):
    ride._nav_count('mount')
    looks(ride, 5)
    ride.now += later
    ride.special_ride_missed(plane, place)
    assert not ride.told and not ride.saved


def test_a_start_without_a_look_tells_nothing(ride):
    """12-26 09:26: three flights away from a fight with it, on which nobody looks, were told as missed"""
    special.special_left_add(PLANE, (80., 100.), now=ride.now - 100)
    ride._nav_count('mount')
    ride.now += 5
    ride.special_ride_end()
    ride.special_ride_missed(PLANE, (80., 100.))
    assert not ride.told and not ride.saved


@pytest.mark.parametrize('fight, told', [
    # Chased for a moment of the ride, a fight that was over when she got on, one long before
    (lambda ride: setattr(ride, 'is_special_hidden', lambda: 1001 <= ride.now <= 1002.5), False),
    (lambda ride: setattr(ride, '_special_fight_at', ride.now - 4), False),
    (lambda ride: setattr(ride, '_special_fight_at', ride.now - 7), True)])
def test_a_fight_hides_it(ride, fight, told):
    special.special_left_add(PLANE, (80., 100.), now=ride.now - 100)
    fight(ride)
    ride._nav_count('mount')
    looks(ride, 5)
    ride.special_ride_missed(PLANE, (80., 100.))
    assert len(ride.told) == (2 if told else 0)


def test_right_over_it_between_two_looks(ride):
    """The figure on her arrow is there for two seconds, the whole look comes once a second"""
    looks(ride, 1.5)
    ride.icon = ICON
    assert looks(ride, .5) is not None
    # On foot the minimap never shows it
    ride.saddle, ride.icon, ride._special_time = False, ICON, ride.now
    ride.now += .1
    assert ride.special_look() is None and not ride._special_hits


def test_one_start(ride):
    """Into the air from the saddle is no new ride, and two starts within a moment are one"""
    ride._nav_count('mount')
    ride.nav_riding = True
    ride.now += 10
    ride.fly_takeoff()
    assert len(special_ride._RIDES) == 1
    ride.nav_riding = False
    ride.fly_takeoff()
    ride.now += 1
    ride._nav_count('mount')
    assert [row.how for row in special_ride._RIDES] == ['mount', 'takeoff']
    assert ride.counted == ['mount', 'fly_takeoff', 'fly_takeoff', 'mount']


def test_the_catcher_tells_its_own_rides(ride, monkeypatch):
    """Its walks stop for none, and it knows where it is"""
    monkeypatch.setattr('tasks.kibo.special_catch.is_riding', lambda image: True)
    monkeypatch.setattr('tasks.kibo.special_catch.special_markers', lambda image: list(ride.shown))
    monkeypatch.setattr('tasks.kibo.special_catch.minimap_special', lambda image: ride.icon)
    main = SpecialKiboCatch.__new__(SpecialKiboCatch)
    main.device, main.nav_stats = ride.device, {}
    main.__dict__['minimap'] = ride.minimap
    main._special_at = 100., 70.
    main._nav_count('mount')
    for _ in range(4):
        ride.now += .5
        assert main.special_look() is None
    ride.shown = [SpecialMarker((640, 590), 31, 'down')]
    assert main.sign_markers() == ride.shown
    assert ride.told == ['mount, 30 m to the south, behind her, of a known one: on the screen, down, 31 m, after 2.0 s']
