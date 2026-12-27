"""Kibo camps high above the ground: a place that shows them, the view lifted there, the aim up"""
import math
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from module.config.config_file import ConfigFile
from tasks.kibo import catch as catch_module
from tasks.kibo import kibo as kibo_module
from tasks.kibo.catch import AIM_UP, VIEW_PITCH, KiboCatchUI
from tasks.kibo.collect import collect_stops
from tasks.kibo.farm import FarmSpot, FarmState
from tasks.kibo.high import (
    HIGH_FAR, HIGH_LIFT, HIGH_LIFTS, HIGH_UP, flying_camps, high_camp_at, high_camps, high_stand, is_flying_near,
    sight_of)
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.kibo import CROSSHAIR, KiboCatch
from tasks.kibo.plate import KiboPlate
from tasks.kibo.plate_view import PLATE_SHOWN
from tasks.kibo.stand import Stand, attackers_near, ground_heights, is_dry
from tasks.kibo.target import KiboSpotLog
from tasks.map.control.joystick import Turned
from tasks.map.control.view_same import is_view_same
from tasks.map.keywords import Teleport
from tasks.map.route.planner import RouteStop
from tasks.map.route.target import RouteTarget
from tasks.map.route.walk import load_walk

LAND, CITY = 100000, 101000
# 焰火雀, both looked at on 12-26 with the view lifted; bats that attack by themselves; 摩空球 over a valley
WEST, EAST, BATS, FAR_UP = (372.4, -129.7), (460.6, -87.1), (607.3, -90.3), (-28.1, 167.3)
# 焰灵偶, on the ground
GROUND = (431.5, -153.8)


class TestPlace:
    def test_which_camps(self):
        assert {WEST, EAST} <= high_camps(LAND).keys() and {BATS, FAR_UP} <= high_camps(CITY).keys()
        assert GROUND not in high_camps(LAND)
        # A few of hundreds
        assert 20 < len(high_camps(LAND)) + len(high_camps(CITY)) < 100
        # The spots of the farm are the middle of several camps
        assert high_camp_at(LAND, (WEST[0] + 3, WEST[1] - 2)) == (WEST, high_camps(LAND)[WEST])
        assert high_camp_at(LAND, GROUND) is None and high_camp_at(LAND, (0., 9000.)) is None

    @pytest.mark.parametrize('plane, camp, landing', [
        (LAND, WEST, (438.3, -115.8)), (LAND, EAST, (438.3, -115.8)), (CITY, BATS, (560., -120.)),
    ])
    def test_where_it_shows(self, plane, camp, landing):
        walk, height = load_walk(plane), high_camps(plane)[camp]
        stand = high_stand(walk, plane, camp, height, start=landing)
        assert stand.camp == camp and stand.metres in HIGH_FAR and stand.free
        assert math.dist(stand.position, camp) == pytest.approx(stand.metres, abs=.1)
        assert is_dry(walk, stand.position)
        assert stand.height == pytest.approx(ground_heights(walk, stand.position)[0], abs=.1)
        # Above the level view, in a lifted one, and near enough for the plates
        assert stand.rise == pytest.approx(height - stand.height) and stand.is_over and stand.up <= HIGH_UP
        assert stand.away == pytest.approx(math.hypot(stand.metres, stand.rise)) and stand.away <= PLATE_SHOWN
        for other in attackers_near(plane, camp, metres=40.):
            # The bats themselves notice her at 16 m, where nobody sees their plates
            assert math.dist(stand.position, other[:2]) >= other.outside - .2 or other[:2] == camp == BATS

    def test_nowhere(self):
        # 33 m above the valley, no ground of its own height that a way leads to
        walk, height = load_walk(CITY), high_camps(CITY)[FAR_UP]
        assert high_stand(walk, CITY, FAR_UP, height, start=(-137.6, 86.2)) is None
        assert high_stand(None, CITY, FAR_UP, height) is None

    def test_near_enough_for_the_plates(self):
        # And that costs none of the places: two camps have none, as with twice the distance
        none = []
        for plane in (LAND, CITY):
            landings = [t.landing[:2] for t in Teleport.instances.values() if t.landing and t.arrival_plane_id == plane]
            none += [camp for camp, height in high_camps(plane).items()
                     if high_stand(load_walk(plane), plane, camp, height, landings=landings) is None]
        assert len(none) == 2 and FAR_UP in none

    def test_behind_something(self, monkeypatch):
        monkeypatch.setattr('tasks.kibo.high.is_sight_free', lambda *args: False)
        stand = high_stand(load_walk(LAND), LAND, WEST, high_camps(LAND)[WEST])
        assert stand is not None and not stand.free

    def test_only_those_far_up_get_a_lifted_view(self):
        stand = Stand((0., -12.), (0., 0.), 12., 100., rise=8.5)
        assert stand.is_over and stand.up == pytest.approx(26.6, abs=.1)
        assert not stand._replace(rise=1.).is_over and not stand._replace(rise=-4.).is_over
        # The attackers of stand.py stay as they were
        assert not stand._replace(rise=None).is_over

    def test_camps_of_those_that_fly(self):
        # 火烈鹰 over a rock 14 m below: 9 m above the ground beside it, and one flew over her head on the top (12-27)
        assert is_flying_near(LAND, (387.4, -127.7)) and not is_flying_near(LAND, GROUND)
        assert not is_flying_near(LAND, None) and WEST in flying_camps(LAND)

    def test_a_stop_of_its_own(self):
        # 猪古力 on the ground, 18 m from the perch of 焰火雀
        pig, bird = KiboSpecies.find('猪古力').id, KiboSpecies.find('焰火雀').id
        near = [stop for stop in collect_stops({pig, bird}) if math.dist(stop.position, (-137.8, -422.9)) < 25]
        assert sorted((pig in stop.wants, bird in stop.wants) for stop in near) == [(False, True), (True, False)]


@pytest.mark.parametrize('pitch', [VIEW_PITCH, VIEW_PITCH + HIGH_LIFT, 48.])
@pytest.mark.parametrize('point', [(640, 360), (640, 120), (200, 150), (1100, 600)])
def test_sight(pitch, point):
    aside, up = sight_of(point, pitch, 15.)
    if point == (640, 360):
        assert (aside, up) == pytest.approx((0., pitch))
    # There and back: 15 m from her in that direction, and the camera 5 m behind her in the direction of the view
    a, u, p = map(math.radians, (aside, up, pitch))
    x, y, z = 15 * math.cos(u) * math.sin(a), 15 * math.sin(u), 15 * math.cos(u) * math.cos(a)
    ahead, above = z * math.cos(p) + y * math.sin(p) + 5, y * math.cos(p) - z * math.sin(p)
    assert (640 + 623.5 * x / ahead, 360 - 623.5 * above / ahead) == pytest.approx(point)
    # Farther to the side for her than for the camera
    assert abs(aside) >= abs(sight_of(point, pitch, 1e6)[0]) - 1e-6


class TestMemory:
    @pytest.mark.parametrize('high', [None, True])
    def test_visits_that_showed_nothing_are_forgotten(self, tmp_path, high):
        file = ConfigFile('t', 'kibo_collect', folder=str(tmp_path))
        old = {'fight:100000:372,-130': [3, 0], 'fight:500157:100000:461,-87': [4, 1], 'fight:100000:432,-154': [2, 0],
               'boss:1001001': [5, 0], 'a': [3, 0]}
        # From below, and from too far beside it
        file.save({'look': 2, 'high': high, 'learned': old})
        state = FarmState(file)
        assert state.learned == {'fight:500157:100000:461,-87': [1, 1], 'fight:100000:432,-154': [2, 0],
                                 'boss:1001001': [5, 0], 'a': [3, 0]}
        # Once: what is seen from the new place counts
        state.learned['fight:100000:372,-130'] = [1, 0]
        state.save()
        assert FarmState(file).learned['fight:100000:372,-130'] == [1, 0]

    def test_those_of_the_hunt_as_well(self, tmp_path):
        file = ConfigFile('t', 'kibo', folder=str(tmp_path))
        file.save({'look': 2, 'spots': {
            '100000:1': {'visits': 4, 'position': list(WEST)}, '100000:2': {'visits': 4, 'position': list(GROUND)}}})
        log = KiboSpotLog(file)
        assert [log.spots[key]['visits'] for key in ('100000:1', '100000:2')] == [0, 4]
        log.spots['100000:1']['visits'] = 2
        log.save()
        assert KiboSpotLog(file).spots['100000:1']['visits'] == 2


# 6 m south of a camp 8.5 m above her
STAND = Stand((0., -6.), (0., 0.), 6., 100., rise=8.5)


class There(KiboCatch):
    """At STAND, `kibo` degrees up. The view is where the drags left it"""
    walk_given_up = ''

    def __init__(self, kibo=40., at=STAND.position, stand=STAND, lost=()):
        self.minimap = SimpleNamespace(plane=LAND, position=at, update=lambda image: SimpleNamespace(camera=0.))
        self.device = SimpleNamespace(image=None, screenshot=self.shot)
        self.joystick = SimpleNamespace(camera_rest=lambda: None, camera_turn=lambda turn: self.log.append('turn'),
                                        camera_turn_rest=lambda turn: self.log.append('turn') or Turned(turn, True))
        self.kibo, self.pitch = kibo, VIEW_PITCH
        # Drags that are lost, the first one is 0
        self.lost, self.drags = lost, 0
        self.kibo_stand = stand
        self.log = []

    def shot(self):
        self.device.image = np.full((720, 1280, 3), round(self.pitch) + 100, np.uint8)
        return self.device.image

    def camera_pitch(self, degrees):
        if self.drags not in self.lost:
            self.pitch += degrees
        self.drags += 1

    def kibo_lock_off(self):
        pass

    def camera_set(self, target, threshold=15, trials=5):
        self.log.append(f'to {target:.0f}')
        return True

    def _kibo_spot_bars(self):
        return []

    def is_special_here(self, census=True):
        return False

    def world_teleports(self, plane):
        return []

    def kibo_goto(self, plane, position, **kwargs):
        self.log.append((position, kwargs['height']))
        return False


@pytest.fixture(autouse=True)
def views(monkeypatch):
    main = []

    def catch_plates(image):
        """In the picture from 60 px below its top to the skills"""
        y = 360 - 623.5 * math.tan(math.radians(main[0].kibo - main[0].pitch))
        return [KiboPlate(icon=(CROSSHAIR[0], round(y) - 60), similarity=.9)] if 90 < y < 640 else []
    monkeypatch.setattr(kibo_module, 'catch_plates', catch_plates)
    monkeypatch.setattr(kibo_module, 'plate_scale', lambda image, plate: .98)
    monkeypatch.setattr(kibo_module, 'is_view_same', lambda a, b: a[0, 0, 0] == b[0, 0, 0])
    monkeypatch.setattr(kibo_module, 'TURN_SECONDS', .01)
    monkeypatch.setattr(kibo_module, 'LIFT_LOOK_SECONDS', .01)
    monkeypatch.setattr(kibo_module, 'FLYING_LOOK_SECONDS', .01)
    monkeypatch.setattr(KiboCatch, 'kibo_plates_new', lambda self, plates: plates)
    return main


class TestLook:
    def test_up_and_level_again(self, views):
        main = There()
        views[:] = [main]
        bearing = main.kibo_look()
        assert min(bearing, 360 - bearing) < 3 and main.log == ['to 0'] and main.pitch == VIEW_PITCH
        # From her it is steeper than from the camera, that hangs back and low: 10 degrees at 10 m
        assert 0 < main.kibo_sighted['up'] - main.kibo < 13 and main.kibo_sighted['metres'] is None
        # The names and the level are read on the picture that has the plate, not on the level one after it
        assert main.device.image[0, 0, 0] == round(VIEW_PITCH + HIGH_LIFT) + 100
        # Once more after a try: the same view, not a lift on top of the last one
        assert main.kibo_look(pack=True) is not None and main.pitch == VIEW_PITCH

    def test_right_above(self, views):
        # Not in the view lifted once, that ends some 45 degrees up
        main = There(kibo=65.)
        views[:] = [main]
        assert main.kibo_look() is not None and main.pitch == VIEW_PITCH and main.drags == 2 * HIGH_LIFTS
        assert 0 < main.kibo_sighted['up'] - main.kibo < 13

    @pytest.mark.parametrize('lost', [(0,), (1,), (2,), (3,), (0, 2, 4)])
    def test_a_lost_drag_is_made_again(self, views, lost):
        # Live 12-27: the lift was lost after a landing and the way down was not, she looked at the ground
        main = There(kibo=65., lost=lost)
        views[:] = [main]
        assert main.kibo_look() is not None and main.pitch == VIEW_PITCH and not main.kibo_view_stuck

    def test_the_view_does_not_turn_up(self, views):
        main = There(kibo=65., lost=range(9))
        views[:] = [main]
        assert main.kibo_look() is None and main.pitch == VIEW_PITCH and main.kibo_unsure()
        # The next one is seen again
        main.lost = ()
        assert main.kibo_look() is not None and not main.kibo_view_stuck
        # One looked at level knows nothing of the lift that failed before
        main.lost = range(99)
        main.kibo = -40.
        assert main.kibo_look() is None and main.kibo_unsure()
        main.kibo_stand = STAND._replace(rise=0.)
        assert main.kibo_look() is None and not main.kibo_unsure()

    def test_not_a_step_under_it(self, views):
        # From below there is nobody to see: no look round, no walk into the camp, and this place does show the camp
        main = There(kibo=-40.)
        views[:] = [main]
        assert main.kibo_look() is None and main.log == ['to 0'] and main.kibo_stand is STAND
        assert main.pitch == VIEW_PITCH and not main.kibo_unsure()
        assert not main.kibo_stand_into() and main.kibo_stand is STAND

    def test_nobody_seen_and_nothing_known(self, views):
        main = There(kibo=-40., stand=STAND._replace(free=False))
        views[:] = [main]
        assert main.kibo_look() is None and main.kibo_unsure()
        # Short of the place
        main = There(kibo=-40., at=(0., -30.))
        views[:] = [main]
        assert main.kibo_look() is None and main.kibo_unsure() and (0., 0.) not in main.log
        # Further away than plates show: birds in the picture, none with a plate (12-27)
        main = There(kibo=-40., at=(0., -12.), stand=STAND._replace(position=(0., -12.), metres=12.))
        views[:] = [main]
        assert main.kibo_look() is None and main.kibo_unsure()
        # Any other camp
        main.kibo_stand = STAND._replace(rise=None)
        assert not main.kibo_unsure()
        main.kibo_stand = None
        assert not main.kibo_unsure()

    def test_on_the_level(self, views):
        # Its camp is high above the ground, but so is her place: the view stays as it is
        main = There(kibo=0., stand=STAND._replace(rise=1.))
        views[:] = [main]
        assert main.kibo_look() is not None and 'up' not in main.kibo_sighted and main.pitch == VIEW_PITCH


    def test_a_side_that_was_not_looked_at(self, views, monkeypatch):
        monkeypatch.setattr(kibo_module, 'is_flying_near', lambda plane, position: True)
        main = There(kibo=-40., at=(0., 0.), stand=None)
        views[:] = [main]
        main.kibo_looks_up = True
        assert main.kibo_look() is None and not main.kibo_unsure()
        main.joystick.camera_turn_rest = lambda turn: Turned(0., False)
        assert main.kibo_look() is None and main.kibo_unsure()

    def test_a_flying_one_over_a_camp_on_the_ground(self, views, monkeypatch):
        monkeypatch.setattr(kibo_module, 'is_flying_near', lambda plane, position: True)
        main = There(kibo=60., at=(0., 0.), stand=None)
        main.joystick.camera_turn_rest = lambda turn: main.log.append(turn) or Turned(turn, True)
        views[:] = [main]
        # Nothing for the farm, it comes back all day
        assert main.kibo_look() is None and main.drags == 0
        main.kibo_looks_up = True
        assert main.kibo_look() is not None and main.drags == 4 and main.pitch == VIEW_PITCH
        # After a catch the look is a short one
        assert main.kibo_look(pack=True) is None and main.drags == 4
        main.kibo, main.log = -80., []
        assert main.kibo_look() is None and main.log[-3:] == [90.] * 3 and main.pitch == VIEW_PITCH


class TestSameView:
    @pytest.mark.parametrize('scene', ['plate_world_day', 'plate_world_night', 'plate_world_pink'])
    def test_scenes(self, scene):
        image = cv2.cvtColor(cv2.imread(f'collection/kibo/{scene}.webp'), cv2.COLOR_BGR2RGB)
        noise = np.random.default_rng(1).integers(-6, 7, image.shape)
        assert is_view_same(image, np.clip(image + noise, 0, 255).astype(np.uint8))
        # A few pixels of a camera that still moves, and a view turned up
        assert is_view_same(image, np.roll(image, 8, axis=0))
        for px in (120, 300):
            assert not is_view_same(image, np.roll(image, px, axis=0))

    def test_a_sky_without_clouds(self):
        # It looks alike after every drag: one that was made must not be made again
        sky = np.linspace(0, 90, 720)[:, None, None] + np.linspace(0, 40, 1280)[None, :, None] + (60, 90, 120)
        noise = np.random.default_rng(1).integers(-3, 4, (720, 1280, 3))
        assert is_view_same(sky.astype(np.uint8), np.clip(sky + noise, 0, 255).astype(np.uint8)) is None


class TestWay:
    def spot(self, position):
        return FarmSpot(key='fight', kind='fight', species=KiboSpecies.find('焰火雀'), plane=LAND, position=position,
                        target=RouteTarget(position=position, kind='fight', object_id=0, spawner=0, plane=LAND,
                                           height=140.))

    def test_to_the_place_and_not_under_the_camp(self):
        main = There(at=(380., -80.))
        main.nav_walk = load_walk
        assert not main.farm_goto_spot(self.spot(WEST)) and not main.kibo_no_stand
        # Not reached, and the way to the camp itself is not tried
        (position, height), = main.log
        assert 4 <= math.dist(position, WEST) <= 10 and height < high_camps(LAND)[WEST] - 3

    def test_no_place(self, monkeypatch):
        monkeypatch.setattr('tasks.kibo.farm.high_stand', lambda *args, **kwargs: None)
        main = There(at=(380., -80.))
        main.nav_walk = load_walk
        assert not main.farm_goto_spot(self.spot(WEST)) and main.kibo_no_stand and main.kibo_unsure() and not main.log
        # The next one is on the ground
        main.kibo_stand_plan(LAND, GROUND)
        assert not main.kibo_no_stand

    def test_a_stop_of_the_hunt(self, monkeypatch):
        main = There(at=(380., -80.))
        main.nav_walk = load_walk
        target = RouteTarget(position=WEST, kind='kibo', object_id=7, spawner=0, plane=LAND, height=148.5)
        stop = RouteStop(position=WEST, kind='kibo', target=target)
        main.on_route_stop_begin(stop, plane=LAND)
        stand = main.kibo_stand_next
        # The way goes to the ground there. The log goes on with the camp
        assert stop.position == stand.position and stop.target.height == stand.height
        assert stand.height < high_camps(LAND)[WEST] - 3
        assert stop.target.key == target.key and stop.target.position == WEST
        assert stop.target is main._farm_target_spot


class _Aim(KiboCatchUI):
    """The finger on the button, the kibo `kibo` degrees up. The view stays where the finger left it"""
    def __init__(self, kibo, plate=True):
        self.kibo, self.plate, self.pitch = kibo, plate, VIEW_PITCH
        self.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))
        self.moves = []

    @property
    def off(self):
        """Px the kibo is below the crosshair"""
        return (self.pitch - self.offset[1] * AIM_UP - self.kibo) / AIM_UP * 4

    def aim_hold(self):
        self.offset = (0, 0)
        return self

    def move(self, offset, wait=0):
        self.offset = offset
        self.moves.append(offset)

    def release(self):
        self.pitch -= self.offset[1] * AIM_UP

    release_moving = release

    def jitter(self):
        pass

    def aim_cancel(self, hold):
        self.offset = (0, 0)

    def aim_screenshot(self):
        pass

    def is_target_locked(self):
        return abs(self.off) < 25

    def starlink_rate_shown(self):
        return 80.

    def starlink_progress(self):
        return None

    def appear(self, button, **kwargs):
        return False


class TestAim:
    @pytest.fixture(autouse=True)
    def plates(self, monkeypatch):
        self.ui = None

        def guard_plates(image):
            ui = self.ui
            y = 360 + ui.off
            return [KiboPlate(icon=(640, round(y) - 80), similarity=.9)] if ui.plate and 100 < y < 640 else []
        monkeypatch.setattr(catch_module, 'guard_plates', guard_plates)
        # On the body, whatever the plate's own offsets are
        monkeypatch.setattr(KiboPlate, 'body', property(lambda plate: (plate.icon[0], plate.icon[1] + 80)))

    def test_where_it_was_seen(self):
        self.ui = ui = _Aim(kibo=28.)
        assert ui.starlink_aim(up=28.) and ui.aim_how == 'ahead' and ui.moves[0] == (0, ui.aim_offset[1])
        assert ui.aim_up == pytest.approx(28. - VIEW_PITCH, abs=1.)
        # The view is up there now: the next card needs no lift
        ui.moves.clear()
        assert ui.starlink_aim(up=28.) and ui.moves[0] == (0, 0)

    def test_some_degrees_off(self):
        # The camera stands closer behind her here: by its plate, before the nudges
        self.ui = ui = _Aim(kibo=38.)
        assert ui.starlink_aim(up=28.) and ui.aim_how == 'plate'
        assert ui.aim_up == pytest.approx(38. - VIEW_PITCH, abs=4.)

    def test_without_a_plate(self):
        # Swept for around there, not on the level
        self.ui = ui = _Aim(kibo=37., plate=False)
        assert ui.starlink_aim(up=28.) and ui.aim_how == 'sweep'
        assert max(y for _, y in ui.moves) < -50

    def test_cancelled(self):
        self.ui = ui = _Aim(kibo=80., plate=False)
        assert not ui.starlink_aim(up=28., sweep=[(0, 0)]) and ui.aim_up == 0. and ui.moves[-1] != (0, 0)

    def test_cancelled_on_the_red_x(self, monkeypatch):
        # Up there a kibo is under the crosshair wherever the finger goes. The view comes down again from there
        self.ui = ui = _Aim(kibo=28.)
        assert ui.starlink_aim(up=28.)
        monkeypatch.setattr(ui, 'starlink_progress', lambda: 5)
        monkeypatch.setattr(ui, 'aim_cancel', lambda hold: hold.move((-869, -269)))
        assert not ui.starlink_aim(up=28., goal=5) and ui.aim_full and 60 < ui.aim_up <= 90

    def test_every_other_aim_as_before(self):
        self.ui = ui = _Aim(kibo=VIEW_PITCH)
        assert ui.starlink_aim() and ui.moves == [(0, 0)] and ui.aim_up == 0.


@pytest.mark.parametrize('up, degrees', [(28, -33.5), (None, None)])
def test_level_after_the_aim(monkeypatch, up, degrees):
    ui = KiboCatchUI.__new__(KiboCatchUI)
    sent = []

    class Builder:
        def __init__(self, device, contact):
            pass

        def down(self, x, y):
            sent.append((x, y))
            return self

        move = down

        def commit(self):
            return self

        def wait(self, ms):
            return self

        up = send = commit
    monkeypatch.setattr(catch_module, 'TouchBuilder', Builder)
    ui.device = SimpleNamespace(image=None, touch=None)
    ui.kibo_sighted, ui.aim_up = {'up': up}, 33.5
    ui._level_camera_pitch()
    way = sent[-1][1] - sent[0][1]
    # 80 px for 27 degrees; the fixed way after a throw at a hovering one stays
    assert way == (round(33.5 * 80 / 27) if degrees else 160) and sent[0][1] >= 200
    if degrees:
        assert ui.aim_up == 0.
        sent.clear()
        ui.camera_pitch(27.)
        assert sent[0][1] - sent[-1][1] == 80
