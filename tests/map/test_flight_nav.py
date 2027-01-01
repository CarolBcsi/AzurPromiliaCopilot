"""Unit tests for universal flying mount HUD detection, controls, adaptive speed, and routing."""
import math
from types import SimpleNamespace

import numpy as np
import pytest

from tasks.map.control.control import MapControl, MountMotion
from tasks.map.control.joystick import (
    CONTACT_ACTION,
    CONTACT_JOYSTICK,
    FLY_DOWN_BUTTON,
    FLY_UP_BUTTON,
    JUMP_BUTTON,
    Joystick,
)
from tasks.map.control.state import (
    FLY_UP_AREA,
    SATIETY_BAR_AREA,
    STAMINA_BAR_AREA,
    STAMINA_ICON_AREA,
    NavState,
    _bar_fill_ratio,
)
from tasks.map.control.waypoint import DeadReckoning, FlyMotion, GotoController, Waypoint
from tasks.map.minimap.minimap import MinimapTracker


class _FakeBuilder:
    log = []

    def __init__(self, device, contact=0):
        self.contact = contact
        self.ops = []

    def down(self, x, y):
        self.ops.append(('down', self.contact, x, y))
        return self

    def move(self, x, y):
        self.ops.append(('move', self.contact, x, y))
        return self

    def up(self):
        self.ops.append(('up', self.contact))
        return self

    def commit(self):
        return self

    def wait(self, ms):
        return self

    def send(self):
        _FakeBuilder.log.extend(self.ops)


class _DummyDevice:
    def __init__(self):
        self.image = np.zeros((720, 1280, 3), dtype=np.uint8)
        self.stuck_clears = 0

    def stuck_record_clear(self):
        self.stuck_clears += 1

    def stuck_record_add(self, *_a):
        pass

    def click_record_clear(self):
        pass

    def screenshot(self):
        return self.image

    def screenshot_interval_set(self, *_a):
        pass


class _DummyNav(MapControl):
    def __init__(self):
        self.device = _DummyDevice()
        self.config = None
        self.minimap = MinimapTracker()
        self.nav_stats = {}
        self.nav_riding = False
        self.nav_flying = False
        self.nav_mount_refused = None
        self.nav_fly_refused = None
        self.nav_fly_fails = 0
        self._nav_fly_plane_fails = None
        self._nav_fly_plane_locked = None
        self.nav_default_mount_is_flyer = None
        self.nav_fly_speed = None
        self.nav_mount_speed = None
        self.map_mount = True
        self.NAV_FLY = True
        self._flying = False
        self._mounted = False
        self._mount_avail = True
        self._stamina = 1.0
        self._dash_ready = True
        self._gates = []
        self.events = []

    def is_in_main(self):
        return True

    def ui_additional(self):
        return False

    def is_flying(self):
        return self._flying

    def is_mounted(self):
        return self._mounted or self._flying

    def is_mount_available(self):
        return self._mount_avail

    def flight_stamina(self):
        return self._stamina if self._flying else None

    def mount_dash_ready(self):
        return self._dash_ready

    def nav_gates_closed(self, plane=None):
        return self._gates

    def mount_set(self, ride):
        self.events.append(('mount_set', ride))
        self._mounted = ride
        if not ride:
            self._flying = False
        self.nav_riding = ride
        self.nav_flying = bool(ride and self._flying)
        return True


def test_bar_fill_ratio_green_warn_and_empty():
    img = np.zeros((720, 1280, 3), dtype=np.uint8)
    assert _bar_fill_ratio(img, STAMINA_BAR_AREA) is None
    x1, y1, x2, y2 = STAMINA_BAR_AREA
    mid = x1 + (x2 - x1) // 2
    img[y1 + 2:y2 - 2, x1:mid] = (40, 220, 90)
    r = _bar_fill_ratio(img, STAMINA_BAR_AREA)
    assert 0.45 <= r <= 0.55

    # Low yellow/red bar should still register cleanly
    img[y1:y2, x1:x2] = 0
    low = x1 + int((x2 - x1) * 0.2)
    img[y1 + 2:y2 - 2, x1:low] = (230, 80, 40)
    r_low = _bar_fill_ratio(img, STAMINA_BAR_AREA)
    assert 0.15 <= r_low <= 0.25


def test_flight_stamina_distinguishes_empty_bar_from_stamina_free_mount():
    class _State(NavState):
        def __init__(self, img, flying=True):
            self.device = _DummyDevice()
            self.device.image = img
            self._flying = flying

        def is_flying(self):
            return self._flying

        def is_mounted(self):
            return self._flying

    # Stamina-free mount (e.g. moveType=2/6): no lightning icon even over bright green grass -> None!
    grass = np.zeros((720, 1280, 3), dtype=np.uint8)
    bx1, by1, bx2, by2 = STAMINA_BAR_AREA
    grass[by1:by2, bx1 + 20:bx2] = (50, 220, 80)
    assert _State(grass, flying=True).flight_stamina() is None

    # Sunlit olive grass across BOTH icon and bar areas must NEVER masquerade as a glider stamina bar
    olive = np.zeros((720, 1280, 3), dtype=np.uint8)
    ix1, iy1, ix2, iy2 = STAMINA_ICON_AREA
    olive[iy1:iy2, ix1:ix2] = (95, 165, 65)
    olive[by1:by2, bx1:bx2] = (95, 165, 65)
    assert _State(olive, flying=True).flight_stamina() is None

    # Active glider stamina bar (~50%): bright neon emerald lightning icon AND left-anchored bar -> ~0.5
    half = np.zeros((720, 1280, 3), dtype=np.uint8)
    half[iy1 + 2:iy2 - 2, ix1 + 2:ix2 - 2] = (60, 220, 100)
    half[by1 + 2:by2 - 2, bx1:bx1 + (bx2 - bx1) // 2] = (60, 220, 100)
    assert 0.45 <= _State(half, flying=True).flight_stamina() <= 0.55

    # Stamina bar depleted to 0%: lightning icon present, bar empty -> 0.0
    depleted = np.zeros((720, 1280, 3), dtype=np.uint8)
    depleted[iy1 + 2:iy2 - 2, ix1 + 2:ix2 - 2] = (220, 70, 40)
    assert _State(depleted, flying=True).flight_stamina() == 0.0

    # Normal mount satiety bar
    sat_img = np.zeros((720, 1280, 3), dtype=np.uint8)
    sx1, sy1, sx2, sy2 = SATIETY_BAR_AREA
    sat_img[sy1 + 1:sy2 - 1, sx1:sx1 + 41] = (60, 210, 100)
    assert 0.45 <= _State(sat_img, flying=True).mount_satiety() <= 0.55


def test_joystick_third_contact_concurrent_and_auto_released(monkeypatch):
    import tasks.map.control.joystick as joy_mod

    _FakeBuilder.log = []
    monkeypatch.setattr(joy_mod, 'TouchBuilder', _FakeBuilder)
    monkeypatch.setattr(joy_mod.time, 'sleep', lambda _s: None)

    dev = _DummyDevice()
    with pytest.raises(RuntimeError):
        with Joystick(dev) as joy:
            joy.steer(0., run=True)
            joy.fly_up_hold(True)
            assert joy.point is not None
            assert joy.action_point == FLY_UP_BUTTON
            joy.fly_down_hold(True)
            assert joy.action_point == FLY_DOWN_BUTTON
            raise RuntimeError('boom')

    # Both joystick (contact 1) and vertical flight action (contact 3) were cleanly lifted on exit
    assert ('up', CONTACT_ACTION) in _FakeBuilder.log
    assert ('up', CONTACT_JOYSTICK) in _FakeBuilder.log
    assert ('down', CONTACT_ACTION, *FLY_UP_BUTTON) in _FakeBuilder.log
    assert ('down', CONTACT_ACTION, *FLY_DOWN_BUTTON) in _FakeBuilder.log


def test_adaptive_speed_fast_dna_mount_no_false_discontinuity():
    """A fast 15 m/s speed-DNA flying mount must not trigger false Position jumped release."""
    wp = Waypoint((0.0, 200.0), speed='run')
    ctrl = GotoController(wp, end=True, camera=0.0, motion=FlyMotion)
    # Feed frames moving north at 15.0 m/s (6.0 m every 0.4 s)
    positions = [(0.0, 0.0), (0.0, 6.0), (0.0, 12.0), (0.0, 18.0), (0.0, 24.0)]
    for idx, pos in enumerate(positions):
        cmd = ctrl.step(pos, now=100.0 + idx * 0.4, age=0.1, local=True)
        assert cmd.action == 'steer', f'Frame {idx} unexpectedly returned {cmd.action}'
    assert ctrl.speed_est is not None and ctrl.speed_est > 11.0
    # Braking distance scales up automatically for fast mounts
    assert ctrl.walk_distance() > 10.0

    # Slow starter glider (3.5 m/s) gets generous timeout instead of false timeout
    wp_slow = Waypoint((0.0, 150.0), speed='run')
    ctrl_slow = GotoController(wp_slow, end=True, camera=0.0, motion=FlyMotion)
    for idx in range(5):
        ctrl_slow.step((0.0, idx * 1.4), now=200.0 + idx * 0.4, age=0.1, local=True)
    assert ctrl_slow.speed_est < 4.2
    assert ctrl_slow.timeout() > 90.0

    # DeadReckoning falls back to online speed_est when instantaneous speed is momentarily 0
    ctrl.speed = 0.0
    dr = DeadReckoning((0.0, 24.0), 102.0)
    nxt = dr.update(ctrl, 103.0)
    assert nxt[1] > 35.0


def test_minimap_tracker_speed_max_override():
    tracker = MinimapTracker()
    assert tracker.speed_max == MinimapTracker.SPEED_MAX
    tracker.set_speed_max(FlyMotion.SPEED_MAX)
    assert tracker.speed_max == 26.0
    tracker.set_speed_max()
    assert tracker.speed_max == MinimapTracker.SPEED_MAX


def test_universal_fly_takeoff_all_player_mount_configurations(monkeypatch):
    import tasks.map.control.control as ctrl_mod

    monkeypatch.setattr(ctrl_mod.time, 'sleep', lambda _s: None)

    # Case A: Player's default mount IS a flying mount (already flying)
    nav_a = _DummyNav()
    nav_a._flying = True
    nav_a.joystick = type('J', (), {
        'release': lambda self: None,
        'fly_vertical_release': lambda self: None,
        'double_jump': lambda self, gap=0.24: nav_a.events.append('double_jump'),
        'triple_jump': lambda self, gap=0.28: nav_a.events.append('triple_jump'),
    })()
    assert nav_a.fly_takeoff(climb_s=0.) is True
    assert nav_a.events == []

    # Case B: Hybrid ground+air mount (moveType=1|2): double-jump lifts off directly without dismounting
    nav_b = _DummyNav()
    nav_b._mounted = True
    nav_b.nav_riding = True

    def _dj_b(self, gap=0.24):
        nav_b.events.append('double_jump')
        nav_b._flying = True

    nav_b.joystick = type('J', (), {
        'release': lambda self: None,
        'fly_vertical_release': lambda self: None,
        'jump': lambda self: nav_b.events.append('jump'),
        'double_jump': _dj_b,
        'triple_jump': lambda self, gap=0.28: nav_b.events.append('triple_jump'),
    })()
    assert nav_b.fly_takeoff(climb_s=0.) is True
    assert nav_b.events == ['double_jump']

    # Case C: Ground-only default mount (moveType=1) + flying mount in arbitrary roulette slot:
    # double-jump does NOT fly -> dismounts -> triple-jump summons auto air mount!
    nav_c = _DummyNav()
    nav_c._mounted = True
    nav_c.nav_riding = True

    def _tj_c(self, gap=0.28):
        nav_c.events.append('triple_jump')
        nav_c._flying = True

    nav_c.joystick = type('J', (), {
        'release': lambda self: None,
        'fly_vertical_release': lambda self: None,
        'jump': lambda self: nav_c.events.append('jump'),
        'double_jump': lambda self, gap=0.24: nav_c.events.append('double_jump'),
        'triple_jump': _tj_c,
    })()
    assert nav_c.fly_takeoff(climb_s=0.) is True
    assert nav_c.events == ['double_jump', ('mount_set', False), 'triple_jump']

    # Case D: Player has NO flying mount equipped -> disables gracefully after FLY_MAX_SESSION_FAILS
    nav_d = _DummyNav()
    nav_d.FLY_TAKEOFF_TIMEOUT = 0.01
    nav_d.joystick = type('J', (), {
        'release': lambda self: None,
        'fly_vertical_release': lambda self: None,
        'jump': lambda self: None,
        'double_jump': lambda self, gap=0.24: None,
        'triple_jump': lambda self, gap=0.28: None,
    })()
    for i in range(nav_d.FLY_MAX_SESSION_FAILS):
        nav_d.minimap.position = (i * 50.0, 0.0)
        assert nav_d.fly_takeoff(climb_s=0.) is False
    assert nav_d.nav_fly_allowed() is False


def test_should_fly_shortcut_adapts_to_player_mount_speed():
    nav = _DummyNav()
    nav.minimap.plane = 0

    # Starter glider (~3.8 m/s): flat 80 m road is faster on foot+dash, do NOT fly
    nav.nav_fly_speed = 3.8
    assert nav._should_fly_shortcut((0., 0.), (80., 0.), [(80., 0.)]) is False

    # Starter glider (~3.8 m/s): huge cliff detour (57 m straight vs 294 m ground) -> DO fly!
    detour = [(0., 120.), (57., 120.), (57., 0.)]
    assert nav._should_fly_shortcut((0., 0.), (57., 0.), detour) is True

    # Fast flying mount (~11.5 m/s): straight 120 m leg beats foot+dash ETA -> DO fly!
    nav.nav_fly_speed = 11.5
    assert nav._should_fly_shortcut((0., 0.), (120., 0.), [(120., 0.)]) is True

    # Unreachable ground route (path=None) -> always fly if allowed, even for short <15 m open-air hops
    nav.nav_fly_speed = 3.8
    assert nav._should_fly_shortcut((0., 0.), (45., 0.), None) is True
    assert nav._should_fly_shortcut((0., 0.), (9.0, 0.), None) is True
    assert nav._should_fly_shortcut((0., 0.), (1.5, 0.), None) is False
    # Normal reachable short walks <15 m still prefer walking on foot
    assert nav._should_fly_shortcut((0., 0.), (9.0, 0.), [(9.0, 0.)]) is False

    # Closed WorldGate blocks flight shortcut
    nav.minimap.plane = 100000
    nav.nav_flight_clear_of_gates = lambda plane, a, b: False
    assert nav._should_fly_shortcut((0., 0.), (57., 0.), detour) is False


def test_mount_motion_has_universal_speed_bounds():
    assert MountMotion.SPEED_MAX >= 20.0
    assert MountMotion.TRAVEL_SPEED_MAX >= 15.0
    assert MountMotion.ADAPTIVE_SPEED is True
    assert FlyMotion.SPEED_MAX >= 24.0
    assert FlyMotion.ADAPTIVE_SPEED is True
    assert JUMP_BUTTON == (1075, 402)


def test_timeout_within_blocked_threshold_counts_as_arrive():
    wp = Waypoint((10.0, 0.0), threshold=1.5, blocked_threshold=5.0, timeout=5.0)
    ctrl = GotoController(wp, end=True, camera=0.0)
    ctrl.step((0.0, 0.0), now=100.0, age=0.1, local=True)
    # At timeout, standing 2.2 m away from a 5 m rock counts as arrival, not timeout_near
    cmd = ctrl.step((7.8, 0.0), now=106.0, age=0.1, local=True)
    assert cmd.action == 'arrive'


def test_nav_has_roof_above_distinguishes_cave_from_open_cliff():
    nav = _DummyNav()
    # Underground 灯炭矿场 entrance (y=208.66 under y=296.7 cliff roof)
    assert nav.nav_has_roof_above(101000, (733.8, 1057.3), 208.66) is True
    # Open-air cliff crop 5900705 (y=160.1 on top of plateau)
    assert nav.nav_has_roof_above(100000, (392.5, -136.2), 160.1) is False


def test_world_start_prefers_nearby_flight_over_cross_continent_detour(monkeypatch):
    import tasks.map.world.world as world_mod
    from tasks.map.keywords import Teleport
    from tasks.map.route.select import StartChoice
    from tasks.map.route.walk import WalkPath
    from tasks.map.world.world import World

    class _DummyWorld(World):
        def __init__(self):
            self.device = _DummyDevice()
            self.config = None
            self.minimap = MinimapTracker()
            self.nav_stats = {}
            self.teleport_locked = set()
            self.teleports_activated = set()
            self.teleported = []

        def teleport(self, tp):
            self.teleported.append(tp.id)
            return True

        def map_init(self, plane, position=None, radius=None):
            self.minimap.plane = plane
            self.minimap.position = position

        def nav_condition(self, condition):
            return None

    far_tp = Teleport.find(1000015)   # 唤雷遗迹 (680m away from herb 400857)
    near_tp = Teleport.find(1000004)  # 缘岩山地 (33.7m away from herb 400857)
    target = (453.4, -86.2)

    # Case 1: choose_start returns a 716s cross-continent mesh detour from 唤雷遗迹;
    # standing at 风障山坞 (65m away) beats it with direct open-air flight (~19s) and zero teleport.
    w = _DummyWorld()
    monkeypatch.setattr(world_mod, 'choose_start', lambda *a, **kw: StartChoice(
        'teleport', far_tp, WalkPath([target], 'mesh', 'found'), 716.0))
    ch = w.world_start(100000, target, standing=(416.0, -32.9))
    assert ch.kind == 'walk' and ch.teleport is None and ch.path.reason == 'fly_fallback'
    assert w.teleported == []

    # Case 2: landing=True (trapped after previous stuck) -> teleports to 缘岩山地 (33.7m away), NOT 唤雷遗迹!
    ch2 = w.world_start(100000, target, standing=(416.0, -32.9), landing=True)
    assert ch2.kind == 'teleport' and ch2.teleport.id == near_tp.id and ch2.path.reason == 'fly_fallback'
    assert w.teleported == [near_tp.id]

    # Case 3: normal 60s mesh walk (~94m) from standing stays ground (no unnecessary fly_fallback)
    w.teleported.clear()
    monkeypatch.setattr(world_mod, 'choose_start', lambda *a, **kw: StartChoice(
        'walk', None, WalkPath([target], 'mesh', 'found'), 60.0))
    ch3 = w.world_start(100000, target, standing=(416.0, -32.9))
    assert ch3.kind == 'walk' and ch3.path.reason == 'found'

    # Case 4: underground cave (灯炭矿场 y=208.66 under y=296.7 roof) NEVER uses aerial fly_fallback
    monkeypatch.setattr(world_mod, 'choose_start', lambda *a, **kw: StartChoice('unresolved'))
    ch4 = w.world_start(101000, (733.8, 1057.3), standing=(749.06, 1055.91), height=208.66)
    assert ch4.kind == 'unresolved'


def test_a_sure_flight_is_the_start_without_a_plan(monkeypatch):
    import tasks.map.world.world as world_mod
    from tasks.map.route.select import StartChoice
    from tasks.map.route.walk import WalkPath
    from tasks.map.world.world import World

    planned = []

    def choose(_walk, standing, position, *_a, **_kw):
        planned.append(standing)
        return StartChoice('walk', None, WalkPath([position], 'mesh', 'found'), 41.)

    world = World.__new__(World)
    world.device, world.config, world.minimap = _DummyDevice(), None, MinimapTracker()
    world.nav_stats, world.teleport_locked, world.teleports_activated = {}, set(), set()
    world.nav_condition = lambda _condition: None
    world.nav_gates_closed = lambda _plane: []
    world.nav_fly_has_stamina, world.nav_fly_speed = False, 8.9
    monkeypatch.setattr(world_mod, 'choose_start', choose)
    # 12-25: 20 s of standing still for a plan of 41 s nobody walked, the flight took 28 s
    choice = world.world_start(101000, (72.8, 796.1), standing=(227.9, 816.5), height=246.394)
    assert (choice.kind, choice.path.reason) == ('walk', 'fly_fallback') and choice.seconds < 30. and not planned
    # 40 m: the way on the ground can be the sooner one
    choice = world.world_start(101000, (72.8, 796.1), standing=(112.8, 796.1), height=246.394)
    assert planned == [(112.8, 796.1)]


def test_flight_near_water_keeps_real_cliffs_but_not_extrapolated_drops():
    from tasks.map.control.control import _surface_height
    from tasks.map.route.walk import load_walk

    mesh = load_walk(101000).mesh
    target = (-70.53, 573.59)
    nearby = mesh.candidates(target, radius=4.)
    assert min(mesh.height(t, target) for t in nearby) < 227.
    assert min(_surface_height(mesh, t, target) for t in nearby) == pytest.approx(234.72, abs=.05)
    for t in nearby:
        if mesh.contains(t, target):
            assert _surface_height(mesh, t, target) == pytest.approx(mesh.height(t, target))
    # A real bridge over a valley must still have two separate floors.
    bridge = (-63.7, 368.12)
    mesh = load_walk(100000).mesh
    heights = [_surface_height(mesh, t, bridge) for t in mesh.candidates(bridge) if mesh.contains(t, bridge)]
    assert min(heights) < 141 and max(heights) > 161


def test_nav_flight_climb_need_profiles_3d_cliff():
    nav = _DummyNav()
    # Valley (y~106m) -> cliff top flower 5900815 (y=153.9m): needs ~50m climb
    nav.nav_height_set(106.7, (437.1, -172.4))
    climb = nav.nav_flight_climb_need(100000, (437.1, -172.4), (464.5, -224.9), target_y=153.9)
    assert 48.0 <= climb <= 55.0

    # Downhill from cliff top (y=153.9m) back to valley (y=106.7m): small clearance only
    nav.nav_height_set(153.9, (464.5, -224.9))
    down = nav.nav_flight_climb_need(100000, (464.5, -224.9), (437.1, -172.4), target_y=106.7)
    assert down <= 5.0


def test_should_fly_shortcut_skips_sheer_cliff_on_glider_but_flies_on_true_flyer():
    nav = _DummyNav()
    nav.minimap.plane = 100000
    nav.nav_height_set(106.7, (437.1, -172.4))
    detour = [(437.1, -110.0), (464.5, -110.0), (464.5, -224.9)]

    # Slow hang-fly glider (moveType=5): +47m sheer cliff when bounce-pad ground path exists -> take ground
    nav.nav_fly_has_stamina = True
    nav.nav_fly_speed = 3.8
    assert nav._should_fly_shortcut((437.1, -172.4), (464.5, -224.9), detour, height=153.9) is False

    # Same +47m cliff when NO ground route exists (path=None) -> still fly!
    assert nav._should_fly_shortcut((437.1, -172.4), (464.5, -224.9), None, height=153.9) is True

    # Fast true flying mount (moveType=2/6, no stamina bar, 11 m/s) -> flies straight up +47m cliff!
    nav.nav_fly_has_stamina = False
    nav.nav_fly_speed = 11.0
    assert nav._should_fly_shortcut((437.1, -172.4), (464.5, -224.9), detour, height=153.9) is True

    # Stamina-free fast flyer also flies medium >=30m detours/straight legs (while skipping tiny <30m hops)
    nav.minimap.plane = 0
    assert nav._should_fly_shortcut((0., 0.), (22., 0.), [(22., 0.)]) is False
    assert nav._should_fly_shortcut((0., 0.), (65., 0.), [(65., 0.)]) is True
    assert nav._should_fly_shortcut((0., 0.), (35., 0.), [(17.5, 20.), (35., 0.)]) is True

    # Fresh session (unmeasured mount): probes once on a >=35m leg to discover mount class automatically
    nav_fresh = _DummyNav()
    nav_fresh.minimap.plane = 0
    assert nav_fresh._should_fly_shortcut((0., 0.), (40., 0.), [(40., 0.)]) is True
    assert nav_fresh._should_fly_shortcut((0., 0.), (25., 0.), [(25., 0.)]) is False


def test_whole_route_tail_and_direct_flight_in_goto():
    from tasks.map.route.navmesh import LinkPoint

    # Standard route_walk: [via_0, via_1, stop]
    w_route = [Waypoint((20., 30.)), Waypoint((60., 40.)), Waypoint((90., 0.), threshold=3.0)]
    tail = MapControl._whole_route_tail(w_route)
    assert tail == [w_route[-1]]

    # Precision route_walk: [via_0, approach, walk] sharing the final stop position
    w_prec = [
        Waypoint((20., 30.)),
        Waypoint((90., 0.), threshold=4.0),
        Waypoint((90., 0.), threshold=1.5, speed='walk'),
    ]
    assert MapControl._whole_route_tail(w_prec) == w_prec[1:]

    # Explicit multi-stop patrol (different positions with thresholds): NOT a single-destination route
    w_patrol = [Waypoint((30., 0.), threshold=3.0), Waypoint((90., 0.), threshold=3.0)]
    assert MapControl._whole_route_tail(w_patrol) is None

    # True flyer skips ground via detours & ground mount_set(True) and flies directly to final_wp
    nav = _DummyNav()
    nav.minimap.plane = 0
    nav.minimap.position = (0., 0.)
    nav.nav_fly_has_stamina = False
    nav.nav_fly_speed = 10.5
    nav.device.screenshot_interval_set = lambda *_a, **_kw: None
    nav.nav_learn = lambda: None
    nav.joystick = type('J', (), {
        '__enter__': lambda self: self,
        '__exit__': lambda self, *a: None,
        'release': lambda self: None,
        'fly_vertical_release': lambda self: None,
    })()
    flew = []

    def _fake_fly(wp, climb_s=None, end=True):
        flew.append((wp.position, end))
        return ['arrive']

    nav._goto_fly = _fake_fly
    res = nav.goto(Waypoint((20., 40.)), Waypoint((60., 40.)), Waypoint((90., 0.), threshold=2.0))
    assert res == ['arrive', 'arrive', 'arrive']
    assert flew == [((90., 0.), True)]
    assert ('mount_set', True) not in nav.events

    # Interrupted in the air or at the landing (12-22 13:22, a chest seen): the via points are behind her
    nav._goto_fly = lambda wp, climb_s=None, end=True: ['is_world_chest']
    res = nav.goto(Waypoint((20., 40.)), Waypoint((60., 40.)), Waypoint((90., 0.), threshold=2.0))
    assert res == ['arrive', 'arrive', 'is_world_chest']

    # Ground link on >=28m path triggers flight shortcut on confirmed stamina-free true flyer
    link_path = [LinkPoint(15., 0., 'pad'), (32., 0.)]
    assert nav._should_fly_shortcut((0., 0.), (32., 0.), link_path) is True
    # While a slow stamina glider keeps ground for a short 32m link path
    nav.nav_fly_has_stamina = True
    nav.nav_fly_speed = 3.8
    assert nav._should_fly_shortcut((0., 0.), (32., 0.), link_path) is False


def test_fly_takeoff_cooldown_retry_and_fly_land_clears_stale_height(monkeypatch):
    import tasks.map.control.control as ctrl_mod

    monkeypatch.setattr(ctrl_mod.time, 'sleep', lambda _s: None)
    nav = _DummyNav()
    nav.FLY_TAKEOFF_TIMEOUT = 0.01
    nav.nav_fly_land_time = ctrl_mod.time.time() - 3.0
    nav.nav_height_set(150.0, (0., 0.))
    attempts = [0]

    def _tj(self, gap=0.28):
        attempts[0] += 1
        if attempts[0] >= 2:
            nav._flying = True

    nav.joystick = type('J', (), {
        'release': lambda self: None,
        'fly_vertical_release': lambda self: None,
        'fly_down_hold': lambda self, hold=True: None,
        'jump': lambda self: None,
        'double_jump': lambda self, gap=0.24: None,
        'triple_jump': _tj,
    })()
    nav._stamina = None
    assert nav.fly_takeoff(climb_s=0.) is True
    assert attempts[0] == 2
    assert nav.nav_fly_has_stamina is False

    # fly_land(dismount=True) clears stale pre-flight elevation
    nav.fly_land(dismount=True, quick=False)
    assert nav.nav_height is None
    assert nav.nav_height_at is None

    # Under-tree / obstructed takeoff on a confirmed flyer verifies displacement & pivots to open clearing
    nav2 = _DummyNav()
    nav2.FLY_TAKEOFF_TIMEOUT = 0.01
    nav2.nav_fly_has_stamina = False
    nav2.minimap.position = (0., 0.)
    steps = []
    tries2 = [0]
    pos_seq = iter([(0.5, 0.), (4.5, 0.)])  # 1st dir blocked (0.5m < 2m), 2nd dir clears (4.5m >= 2m)!

    def _fake_update(_img, rotation=False):
        p = next(pos_seq)
        nav2.minimap.position = p
        return type('R', (), {'position': p})()

    nav2.minimap.update = _fake_update

    def _tj2(self, gap=0.28):
        tries2[0] += 1
        if tries2[0] >= 2:
            nav2._flying = True

    nav2.joystick = type('J', (), {
        'camera': 0.,
        'release': lambda self: None,
        'fly_vertical_release': lambda self: None,
        'jump': lambda self: None,
        'double_jump': lambda self, gap=0.24: None,
        'triple_jump': _tj2,
        'hold': lambda self, b, s, run=False: steps.append((b, s, run)),
    })()
    assert nav2.fly_takeoff(climb_s=0., heading=0.) is True
    assert tries2[0] == 2
    assert [s[0] for s in steps] == [180.0, 90.0]


def test_per_plane_flight_lock_and_default_flyer_fast_path(monkeypatch):
    import tasks.map.control.control as ctrl_mod

    monkeypatch.setattr(ctrl_mod.time, 'sleep', lambda _s: None)

    # 1. is_fly_up_locked() detects the red prohibition slash (🚫) ONLY when FLY_UP template is occluded
    class _LockState(NavState):
        def __init__(self, img, visible=False):
            self.device = _DummyDevice()
            self.device.image = img
            self._vis = visible

        def is_fly_up_visible(self):
            return self._vis

    clean = np.full((720, 1280, 3), 240, dtype=np.uint8)
    assert _LockState(clean, visible=False).is_fly_up_locked() is False
    locked_img = clean.copy()
    x1, y1, x2, y2 = FLY_UP_AREA
    locked_img[y1 + 8:y1 + 23, x1 + 8:x1 + 23] = (220, 60, 55)  # 225 red slash px
    # Red scenery behind an UNOBSTRUCTED FLY_UP button must NOT false-trigger
    assert _LockState(locked_img, visible=True).is_fly_up_locked() is False
    # Occluded FLY_UP with red 🚫 slash -> locked!
    assert _LockState(locked_img, visible=False).is_fly_up_locked() is True

    # 2. Default-flyer MOUNT_BUTTON fast-path on unlocked plane 100000 enters flight in 1 tap (no triple_jump)
    nav = _DummyNav()
    nav.minimap.plane = 100000
    nav._stamina = None
    locked_flag = [False]
    nav.is_fly_up_locked = lambda: locked_flag[0]
    taps = []

    def _tap(self, pt, wait_ms=40):
        taps.append((pt, wait_ms))
        nav._flying = True
        nav._mounted = True

    nav.joystick = type('J', (), {
        'release': lambda self: None,
        'fly_vertical_release': lambda self: None,
        'tap': _tap,
        'jump': lambda self: nav.events.append('jump'),
        'double_jump': lambda self, gap=0.24: nav.events.append('double_jump'),
        'triple_jump': lambda self, gap=0.28: nav.events.append('triple_jump'),
    })()
    assert nav.fly_takeoff(climb_s=0.) is True
    assert nav.nav_default_mount_is_flyer is True
    assert len(taps) == 1 and nav.events == []

    # 3. Travelling to flight-locked plane 101000 immediately locks 101000 ONLY — plane 100000 stays unlocked!
    nav._flying = False
    nav._mounted = False
    nav.nav_flying = False
    nav.nav_riding = False
    nav.minimap.plane = 101000
    locked_flag[0] = True
    def _fake_land(dismount=True, quick=False):
        nav._flying = False
        nav.nav_flying = False

    nav.fly_land = _fake_land
    assert nav.fly_takeoff(climb_s=0.) is False
    assert nav.nav_fly_plane_allowed(101000) is False
    assert nav.nav_fly_plane_allowed(100000) is True

    # 4. Once flight is confirmed on plane 100000, a transient summon fade-in over red scenery must NEVER lock 100000
    nav._flying = False
    nav._mounted = False
    nav.nav_flying = False
    nav.nav_riding = False
    nav.minimap.plane = 100000
    locked_flag[0] = True
    assert nav.fly_takeoff(climb_s=0.) is True
    assert nav.nav_fly_plane_allowed(100000) is True


def test_fly_land_descends_from_high_altitude_before_dismount(monkeypatch):
    import tasks.map.control.control as ctrl_mod

    clock = [100.0]

    def _adv_time():
        clock[0] += 0.2
        return clock[0]

    monkeypatch.setattr(ctrl_mod.time, 'time', _adv_time)

    # 1. High drop_height (28m): must hold FLY_DOWN before tapping MOUNT_BUTTON to prevent fall damage
    nav = _DummyNav()
    nav._flying = True
    nav._mounted = True
    nav.nav_flying = True
    nav.nav_riding = True
    seq = []
    nav._tap_mount_button_quick = lambda: (
        seq.append('mount_tap'),
        setattr(nav, '_flying', False),
        setattr(nav, '_mounted', False),
    )
    nav.joystick = type('J', (), {
        'release': lambda self: seq.append('release'),
        'fly_vertical_release': lambda self: seq.append('vert_rel'),
        'fly_down_hold': lambda self, on=True: seq.append(f'fly_down:{on}'),
    })()
    nav.minimap.update = lambda img, now=None, rotation=False: type('R', (), {'position': (0.0, 0.0)})()
    nav.map_screenshot = lambda: _adv_time()
    nav.fly_land(dismount=True, quick=True, drop_height=28.0)
    assert 'fly_down:True' in seq and 'mount_tap' in seq
    assert seq.index('fly_down:True') < seq.index('mount_tap')

    # 2. Low drop_height (4m): instant zero-delay mount_tap without holding FLY_DOWN
    nav2 = _DummyNav()
    nav2._flying = True
    nav2._mounted = True
    nav2.nav_flying = True
    nav2.nav_riding = True
    seq2 = []
    nav2._tap_mount_button_quick = lambda: (
        seq2.append('mount_tap'),
        setattr(nav2, '_flying', False),
        setattr(nav2, '_mounted', False),
    )
    nav2.joystick = type('J', (), {
        'release': lambda self: seq2.append('release'),
        'fly_vertical_release': lambda self: seq2.append('vert_rel'),
        'fly_down_hold': lambda self, on=True: seq2.append(f'fly_down:{on}'),
    })()
    nav2.map_camera = 342.0
    nav2.minimap.update = lambda img, now=None, rotation=False: type('R', (), {
        'position': (0.0, 0.0),
        'camera': 119.0,
    })()
    nav2.map_screenshot = lambda: _adv_time()
    nav2.fly_land(dismount=True, quick=True, drop_height=4.0)
    assert 'fly_down:True' not in seq2
    assert seq2.index('mount_tap') < seq2.index('release')
    # Post-dismount camera snap (342 -> 119 cone) must sync map_camera before any on-foot touchup walk
    assert nav2.map_camera == pytest.approx((119.0 + GotoController.CONE_OFFSET) % 360.0)


def test_world_start_trapped_teleports_out_of_pavilion_instead_of_reflying_from_trap(monkeypatch):
    import tasks.map.world.world as world_mod
    from tasks.map.keywords import Teleport
    from tasks.map.route.select import StartChoice
    from tasks.map.world.world import World

    class _DummyWorld(World):
        def __init__(self):
            self.device = _DummyDevice()
            self.config = None
            self.nav_fly_has_stamina = False
            self.nav_fly_speed = 9.0
            self.teleported = []

        def nav_walk(self, plane=None):
            return object()

        def nav_gate_at(self, plane, pos):
            return None

        def nav_has_roof_above(self, plane, pos, height):
            return False

        def nav_flight_clear_of_gates(self, plane, a, b):
            return True

        def world_teleports(self, plane):
            return [Teleport.find(1000001)]

        def teleport(self, tp):
            self.teleported.append(tp.id)
            return True

        def map_init(self, plane, pos):
            pass

    monkeypatch.setattr(world_mod, 'choose_start', lambda *a, **kw: StartChoice('unresolved'))
    w = _DummyWorld()
    tp = Teleport.find(1000001)
    trapped_spot = (tp.landing[0] + 10.0, tp.landing[1] + 10.0)
    target = (tp.landing[0] + 80.0, tp.landing[1] + 10.0)
    choice = w.world_start(100000, target, standing=trapped_spot, landing=True)
    # Must teleport to open landing 1000001 instead of trying to fly again from trapped_spot!
    assert choice.kind == 'teleport'
    assert w.teleported == [1000001]


def test_route_walk_tight_threshold_has_solid_prop_blocked_fallback():
    from tasks.map.route.planner import RouteStop
    from tasks.map.route.target import RouteTarget
    from tasks.map.world.world import World

    captured = []

    class _WalkWorld(World):
        def __init__(self):
            self.device = _DummyDevice()
            self.config = None

        def world_interrupts(self):
            return []

        def world_hud_interrupts(self):
            return []

        def goto(self, *wps):
            captured.extend(wps)
            return ['arrive'] * len(wps)

    w = _WalkWorld()
    t = RouteTarget(position=(218.0, 553.3), kind='kibo_egg', object_id=1, spawner=0, plane=100000)
    stop = RouteStop(kind='kibo_egg', position=(218.0, 553.3), target=t)
    assert w.route_walk([], stop, threshold=1.0) == 'arrive'
    assert captured[-1].threshold == 1.0
    assert captured[-1].blocked_threshold == 2.2


def test_fly_motion_stall_time_allows_aerial_uturn_without_false_stuck():
    from tasks.map.control.waypoint import MotionModel

    wp = Waypoint((0.0, 50.0), threshold=3.0, speed='run')
    fly_ctrl = GotoController(wp, end=False, camera=180.0, motion=FlyMotion)
    # Frame 0 at t=0: 50.0m away; t=1.0..2.1s turning arc slightly increases distance to 52.0m
    assert fly_ctrl.step((0.0, 0.0), 0.0).action == 'steer'
    assert fly_ctrl.step((0.5, -1.0), 1.0).action == 'steer'
    assert fly_ctrl.step((1.0, -1.5), 2.1).action == 'steer'
    # At t=2.6s U-turn finishes and closes past 49.0m -> resets best without ever firing stuck
    assert fly_ctrl.step((0.0, 1.0), 2.6).action == 'steer'

    # Ground MotionModel keeps strict 1.6s stall detection (jumps at >1.6s when moved >= 0.5m retouch threshold)
    gnd_ctrl = GotoController(wp, end=False, camera=0.0, motion=MotionModel)
    assert gnd_ctrl.step((0.0, 0.0), 0.0).action == 'steer'
    assert gnd_ctrl.step((0.55, 0.0), 1.8).action == 'jump'


def test_fly_takeoff_aligns_camera_before_default_mount_takeoff():
    nav = _DummyNav()
    nav.map_camera = 210.0
    nav.nav_default_mount_is_flyer = True
    nav.nav_fly_has_stamina = False
    events = []
    nav.is_in_main = lambda: True
    nav.is_mount_available = lambda: True
    nav.is_mounted = lambda: False
    nav.is_fly_up_locked = lambda: False
    flying = [False]
    nav.is_flying = lambda: flying[0]
    nav.camera_set = lambda deg, threshold=45, trials=1: (
        events.append(('camera_set', deg)),
        setattr(nav, 'map_camera', deg),
    )
    nav._tap_mount_button_quick = lambda: (
        events.append(('mount_tap',)),
        flying.__setitem__(0, True),
    )
    nav._fly_climb_pulse = lambda s: events.append(('climb', round(s, 1)))
    nav.joystick = type('J', (), {
        'release': lambda self: None,
        'fly_vertical_release': lambda self: None,
        'tap': lambda self, *_a, **_kw: None,
    })()

    assert nav.fly_takeoff(climb_s=0.0, heading=20.0) is True
    assert [e[0] for e in events[:2]] == ['camera_set', 'mount_tap']


def test_goto_fly_holds_dash_during_reverse_uturn_and_updates_landed_height(monkeypatch):
    import tasks.map.control.control as ctrl_mod

    clock = [500.0]

    def _now():
        return clock[0]

    monkeypatch.setattr(ctrl_mod.time, 'time', _now)

    nav = _DummyNav()
    nav.minimap.plane = 100000
    nav.map_camera = 200.0
    nav.nav_fly_has_stamina = False
    # Two were seen flying on: the landing with the stick is meant here
    nav.nav_fly_ran_on = 2
    nav.is_in_main = lambda: True
    nav.nav_interrupted = lambda: None
    nav._walk_combat = lambda *_a: False
    nav.is_flying = lambda: True
    nav.mount_dash_ready = lambda: True
    nav.fly_takeoff = lambda climb_s=1.0, heading=None: True
    nav.fly_land = lambda **_kw: None
    nav.nav_flight_profile = lambda plane, s, e, h: (238.4, 238.4, 238.4)
    nav._fly_climb_pulse = lambda s: clock.__setitem__(0, clock[0] + s)
    landed_heights = []
    nav.nav_height_set = lambda h, pos=None: landed_heights.append((h, pos))

    dashes_at_pos = []
    current_pos = [(0.0, 0.0)]

    nav.joystick = type('J', (), {
        'camera': 200.0,
        'steer': lambda self, *_a, **_kw: None,
        'dash': lambda self: dashes_at_pos.append(current_pos[0]),
        'release': lambda self: None,
        'fly_vertical_release': lambda self: None,
        'fly_up_hold': lambda self, *_a: None,
        'fly_down_hold': lambda self, *_a: None,
    })()

    # Trajectory toward (0, 60): first 3 frames drift backward (0,-2 -> 0,-4) during U-turn,
    # then turn around and close steadily (0,0 -> 0,8 -> 0,20 -> 0,58.5 arrive).
    fixes = [
        (0.0, 0.0),
        (0.0, -2.0),
        (0.0, -4.0),
        (0.0, 0.0),
        (0.0, 8.0),
        (0.0, 20.0),
        (0.0, 58.5),
    ]
    idx = [0]

    def _shot():
        clock[0] += 0.45
        return clock[0]

    def _upd(img, now=None, rotation=False):
        p = fixes[min(idx[0], len(fixes) - 1)]
        current_pos[0] = p
        idx[0] += 1
        nav.minimap.position = p
        cam = 200.0 if p[1] < 0 else 0.0
        return type('R', (), {'position': p, 'local': True, 'camera': cam})()

    nav.map_screenshot = _shot
    nav.minimap.update = _upd

    res = nav._goto_fly(Waypoint((0.0, 60.0), threshold=3.0, height=238.4), end=True, climb_s=0.0)
    assert res == ['arrive']
    # Must NEVER dash while drifting backward (y < 0), and must dash once closing (y >= 0)
    assert all(p[1] >= 0.0 for p in dashes_at_pos)
    assert len(dashes_at_pos) >= 1
    assert landed_heights and landed_heights[-1][0] == pytest.approx(238.4)


def test_hybrid_fly_to_cave_entrance_propagates_3d_layer_heights_on_400298():
    from contextlib import nullcontext
    from tasks.map.route.walk import load_walk

    walk = load_walk(100000)
    nav = _DummyNav()
    nav.minimap.plane = 100000
    nav.minimap.position = (437.5, -115.9)
    nav.nav_fly_has_stamina = False
    nav.nav_fly_speed = 11.0
    nav.nav_walk = lambda plane=None: walk
    nav.nav_fly_allowed = lambda: True
    nav.nav_mount_allowed = lambda: False
    nav.joystick = nullcontext()

    flown_wps = []
    walked_wps = []
    height_sets = []

    def _fake_fly(wp, end=True, climb_s=None):
        flown_wps.append(wp)
        nav.minimap.position = wp.position
        return ['arrive']

    def _fake_around(wp, end=True, **kwargs):
        walked_wps.append(wp)
        nav.minimap.position = wp.position
        return ['arrive']

    nav._goto_fly = _fake_fly
    nav._goto_around = _fake_around
    nav.nav_height_set = lambda h, pos=None: height_sets.append((h, pos))

    # Build the real cave route to 400298 (464.0, -338.2, y=108.7) where intermediate via points have height=None:
    # includes overhung points (454.5, -338.1) & (456.0, -341.0) under the +150m cliff, plus mouth (462.0, -343.0).
    wps = [
        Waypoint((440.0, -259.0)),
        Waypoint((452.0, -277.0)),
        Waypoint((454.5, -338.1)),
        Waypoint((456.0, -341.0)),
        Waypoint((462.0, -343.0)),
        Waypoint((464.0, -338.2), threshold=2.0, height=108.7),
    ]
    res = nav.goto(*wps)
    assert res == ['arrive'] * len(wps)
    assert len(flown_wps) == 1
    # Must fly to open-sky cave mouth (462.0, -343.0) at y≈105.1m, NOT overhung (454.5, -338.1) with height=None!
    assert flown_wps[0].position == (462.0, -343.0)
    assert flown_wps[0].height == pytest.approx(105.1, abs=1.5)
    assert height_sets and height_sets[0][0] == pytest.approx(105.1, abs=1.5)
    assert len(walked_wps) == 1 and walked_wps[0].height == pytest.approx(108.7)

    # Interrupted on the way to that waypoint: it is the next one, she does not walk back to the first
    nav.minimap.position = (437.5, -115.9)
    walked_wps.clear()
    nav._goto_fly = lambda wp, end=True, climb_s=None: ['is_world_chest']
    assert nav.goto(*wps) == ['arrive'] * 4 + ['is_world_chest'] and not walked_wps
    # No flight at all: the whole way on foot
    nav._goto_fly = lambda wp, end=True, climb_s=None: ['no_fly']
    assert nav.goto(*wps) == ['arrive'] * len(wps) and len(walked_wps) == len(wps)


def test_wumi_300078_under_floating_sky_island_propagates_ground_layer_and_blocks_fly():
    from contextlib import nullcontext
    from tasks.map.route.walk import load_walk

    walk = load_walk(100000)
    nav = _DummyNav()
    nav.minimap.plane = 100000
    nav.minimap.position = (293.54, -338.08)
    nav.nav_height = 136.0
    nav.nav_height_at = (293.54, -338.08)
    nav.nav_fly_has_stamina = False
    nav.nav_fly_speed = 11.0
    nav.nav_walk = lambda plane=None: walk
    nav.nav_fly_allowed = lambda: True
    nav.nav_mount_allowed = lambda: False
    nav.joystick = nullcontext()

    # Un-heighted via (281.2, -321.9) sits on y≈145.2m ground beneath a y≈290.6m floating sky island:
    # nav_flight_profile must pick the ground layer (~145.2m), and _should_fly_shortcut must refuse aerial hop.
    start_y, end_y, _ = nav.nav_flight_profile(100000, (293.54, -338.08), (281.2, -321.9), target_y=None)
    assert start_y == pytest.approx(136.0)
    assert end_y == pytest.approx(145.2, abs=2.0)
    assert nav._should_fly_shortcut((293.54, -338.08), (281.2, -321.9), [(281.2, -321.9)], walk=walk) is False

    # Short 21m route to wumi 300078 (275.4, -317.8, y=144.2): does not fly, and MUST propagate ground heights
    # onto intermediate via points so _goto_around never climbs onto the +290m sky island.
    flown = []
    walked = []
    nav._goto_fly = lambda wp, end=True, climb_s=None: (flown.append(wp), ['arrive'])[1]
    nav._goto_around = lambda wp, end=True, **kwargs: (walked.append((wp, end)), ['arrive'])[1]

    wps = [
        Waypoint((281.2, -321.9)),
        Waypoint((278.8, -319.9)),
        Waypoint((275.4, -317.8), threshold=3.5, height=144.2),
        Waypoint((275.4, -317.8), threshold=2.0, speed='walk', height=144.2),
    ]
    res = nav.goto(*wps)
    assert res == ['arrive'] * len(wps)
    assert flown == []
    assert len(walked) == 4
    for wp, _ in walked:
        assert wp.height is not None and 140.0 <= wp.height <= 148.0


def test_cave_pedestal_400298_allows_same_floor_close_approach_but_blocks_cliff_roof():
    from tasks.map.route.walk import load_walk

    walk = load_walk(100000)
    nav = _DummyNav()
    nav.minimap.plane = 100000
    nav.nav_walk = lambda plane=None: walk
    nav.nav_fly_allowed = lambda: False

    on_foot_calls = []
    nav._goto = lambda wp, end=True, motion=None: (on_foot_calls.append(wp), ['arrive'])[1]

    target_wp = Waypoint((464.0, -338.2), threshold=2.5, blocked_threshold=3.5, height=108.7)

    # Standing inside the cave at (459.2, -341.6) on y=105.0m floor (5.8m horizontally, 3.7m vertically):
    # must finish the last few metres on foot to the Recast-cutout puzzle statue!
    nav.minimap.position = (459.2, -341.6)
    nav.nav_height = 105.0
    nav.nav_height_at = (459.2, -341.6)
    assert nav._goto_around(target_wp, end=True) == ['arrive']
    assert len(on_foot_calls) == 1

    # Standing on the +139.4m cliff roof directly above the cave (|139.4 - 108.7| = 30.7m > 6.0m):
    # must STILL return ['unreachable'] and NOT walk blindly into the cliff edge!
    on_foot_calls.clear()
    nav.minimap.position = (459.2, -341.6)
    nav.nav_height = 139.4
    nav.nav_height_at = (459.2, -341.6)
    assert nav._goto_around(target_wp, end=True) == ['unreachable']
    assert on_foot_calls == []


def test_overshoot_rearms_predictive_stop_and_drop_link_uses_wider_takeoff():
    nav = _DummyNav()
    assert nav.DROP_TAKEOFF == pytest.approx(1.6)
    assert nav.DROP_TAKEOFF > nav.LINK_TAKEOFF
    assert nav._nav_flight_tuning()['spire_lead_s'] == pytest.approx(0.50)
    nav.device.is_cloud_web = True
    assert nav._nav_flight_tuning()['spire_lead_s'] == pytest.approx(0.61)
    assert nav._nav_flight_tuning()['spire_cap_m'] == pytest.approx(5.4)
    nav.device.is_cloud_web = False

    wp = Waypoint((0.0, 0.0), threshold=1.0, speed='walk')
    ctrl = GotoController(wp, end=True, camera=0.0)
    # Simulate having already used 2 predictive stops approaching from south (bearing ~0 deg)
    ctrl.step((0.0, -2.5), now=10.0, age=0.1, local=True)
    ctrl.step((0.0, -1.8), now=10.3, age=0.1, local=True)
    ctrl.predictive_stops = 2
    ctrl.approach_bearing = 0.0

    # Character slid across (0, 0) to (0, +1.25) -> target bearing flips 180 deg to south (180 deg):
    # predictive_stops must re-arm to 0 with overshot=True instead of staying disabled at 2!
    ctrl.step((0.0, 1.25), now=10.7, age=0.1, local=True)
    assert ctrl.overshot is True
    assert ctrl.predictive_stops == 0
    # Next moving frame toward (0, 0) just outside threshold (1.05 > 1.0) triggers damped predictive release
    cmd = ctrl.step((0.0, 1.05), now=10.9, age=0.25, local=True)
    assert cmd.action == 'release'
    assert ctrl.predictive_stops == 1


def test_goto_fly_rejects_drop_landing_onto_overhead_cliff_roof(monkeypatch):
    import tasks.map.control.control as ctrl_mod
    from tasks.map.route.walk import load_walk

    clock = [600.0]
    monkeypatch.setattr(ctrl_mod.time, 'time', lambda: clock[0])

    walk101 = load_walk(101000)
    nav = _DummyNav()
    nav.minimap.plane = 101000
    nav.map_camera = 0.0
    nav.nav_fly_has_stamina = False
    nav.nav_walk = lambda plane=None: walk101
    nav.is_in_main = lambda: True
    nav.nav_interrupted = lambda: None
    nav._walk_combat = lambda *_a: False
    nav.is_flying = lambda: True
    nav.mount_dash_ready = lambda: False
    nav.fly_takeoff = lambda climb_s=1.0, heading=None: True
    nav.fly_land = lambda **_kw: None
    nav.nav_flight_profile = lambda plane, s, e, h: (305.0, 266.9, 305.0)
    nav._fly_climb_pulse = lambda s: clock.__setitem__(0, clock[0] + s)
    landed_heights = []
    nav.nav_height_set = lambda h, pos=None: landed_heights.append((h, pos))

    nav.joystick = type('J', (), {
        'camera': 0.0,
        'steer': lambda self, *_a, **_kw: None,
        'dash': lambda self: None,
        'release': lambda self, after=0.: None,
        'rest': lambda self: None,
        'fly_vertical_release': lambda self: None,
        'fly_up_hold': lambda self, *_a: None,
        'fly_down_hold': lambda self, *_a: None,
    })()

    # Approaching 迷迹森林 wumi 400304 (-47.5, 110.0, y=266.9) from high ridge (start_y=305m),
    # drop-landing at (-51.25, 108.2) hits the y≈298.8m cliff overhang (tri 79241) instead of y=267.5m ground!
    fixes = [(-51.25, 80.0), (-51.25, 108.2)]
    idx = [0]

    def _shot():
        clock[0] += 0.4
        return clock[0]

    def _upd(img, now=None, rotation=False):
        p = fixes[min(idx[0], len(fixes) - 1)]
        idx[0] += 1
        nav.minimap.position = p
        return type('R', (), {'position': p, 'local': True, 'camera': 0.0})()

    nav.map_screenshot = _shot
    nav.minimap.update = _upd

    res = nav._goto_fly(Waypoint((-47.5, 110.0), threshold=4.5, height=266.9), end=True, climb_s=0.0)
    assert res == ['stuck']
    assert landed_heights and landed_heights[-1][0] > 290.0


def test_goto_fly_skips_hover_climb_overshoot_when_already_above_cliff_and_ignores_uturn_stall(monkeypatch):
    import tasks.map.control.control as ctrl_mod
    from tasks.map.route.walk import load_walk

    clock = [700.0]
    monkeypatch.setattr(ctrl_mod.time, 'time', lambda: clock[0])

    walk100 = load_walk(100000)
    nav = _DummyNav()
    nav.device.is_cloud_web = True
    nav.minimap.plane = 100000
    nav.map_camera = 90.0
    nav.nav_fly_has_stamina = False
    nav.nav_walk = lambda plane=None: walk100
    nav.is_in_main = lambda: True
    nav.nav_interrupted = lambda: None
    nav._walk_combat = lambda *_a: False
    nav.is_flying = lambda: True
    nav.mount_dash_ready = lambda: False
    nav.fly_takeoff = lambda climb_s=1.0, heading=None: True
    nav.fly_land = lambda **_kw: None
    # Climb from lower slope y=173.3m to 倚风林地 5400010 pad (200.4, -654.3, y=194.3m)
    nav.nav_flight_profile = lambda plane, s, e, h: (173.3, 194.3, 194.3)
    hover_climbs = []
    nav._fly_climb_pulse = lambda s: (hover_climbs.append(s), clock.__setitem__(0, clock[0] + s))

    nav.joystick = type('J', (), {
        'camera': 90.0,
        'steer': lambda self, *_a, **_kw: None,
        'dash': lambda self: None,
        'release': lambda self: None,
        'fly_vertical_release': lambda self: None,
        'fly_up_hold': lambda self, *_a: None,
        'fly_down_hold': lambda self, *_a: None,
    })()

    # Include a mid-flight `position=None` frame after >=2 valid fixes on a `target_has_drop` waypoint
    # so `actual_vel_b` velocity-alignment lead check is verified None-safe when `cur_tb is None`.
    fixes = [(185.0, -654.3), (190.0, -654.3), None, (199.8, -654.3)]
    idx = [0]

    def _shot():
        clock[0] += 0.35
        return clock[0]

    def _upd(img, now=None, rotation=False):
        p = fixes[min(idx[0], len(fixes) - 1)]
        idx[0] += 1
        nav.minimap.position = p
        return type('R', (), {'position': p, 'local': p is not None, 'camera': 90.0 if p is not None else None})()

    nav.map_screenshot = _shot
    nav.minimap.update = _upd

    # climb_s=7.6 -> cur_est_y = 173.3 + 7.6 * (3.8 * 0.85) = 197.8m (+3.5m above end_y=194.3m):
    # must drop cleanly onto (199.8, -654.3) with ZERO hover-climb overshoot!
    res = nav._goto_fly(Waypoint((200.4, -654.3), threshold=0.85, height=194.3), end=True, climb_s=7.6)
    assert res == ['arrive']
    assert hover_climbs == []

    # Ground MountMotion intermediate via points (`end=False`) keep 3.0m threshold, the way between two fixes counts:
    # it came by 2.4 m from the via point
    via_ctrl = GotoController(Waypoint((-690.4, 154.4)), end=False, camera=220.0, motion=MountMotion)
    assert via_ctrl.threshold == pytest.approx(3.0)
    assert via_ctrl.step((-694.8, 155.1), 0.0).action == 'steer'
    assert via_ctrl.step((-689.9, 150.8), 0.4).action == 'arrive'
    end_ctrl = GotoController(Waypoint((-690.4, 154.4)), end=True, camera=220.0, motion=MountMotion)
    assert end_ctrl.threshold == pytest.approx(1.5)


def test_fly_takeoff_waits_for_post_teleport_mount_hud_fade_in_and_map_init_clears_refused():
    nav = _DummyNav()
    nav.map_camera = 30.0
    nav.nav_default_mount_is_flyer = True
    nav.nav_fly_has_stamina = False
    nav.nav_fly_refused = (91.1, -330.2)
    nav.nav_learned_load = lambda: None
    nav.map_init(100000, position=(91.1, -330.2))
    assert nav.nav_fly_refused is None

    shots = [0]
    flying = [False]
    nav.is_in_main = lambda: True
    # MOUNT_BUTTON fades in on the 3rd screenshot after teleport loading clears
    nav.is_mount_available = lambda: shots[0] >= 3
    nav.is_mounted = lambda: False
    nav.is_fly_up_locked = lambda: False
    nav.is_flying = lambda: flying[0]
    nav.device.screenshot = lambda: shots.__setitem__(0, shots[0] + 1)
    nav._tap_mount_button_quick = lambda: flying.__setitem__(0, True)
    nav._fly_climb_pulse = lambda _s: None
    nav.joystick = type('J', (), {
        'release': lambda self: None,
        'fly_vertical_release': lambda self: None,
        'tap': lambda self, *_a, **_kw: None,
    })()

    assert nav.fly_takeoff(climb_s=0.0, heading=30.0) is True
    assert flying[0] is True


def test_multilayer_bridge_detour_guard_and_unmeshed_perch_miss_reject():
    import math
    from tasks.map.route.walk import load_walk

    walk100 = load_walk(100000)
    # 1. `_way_preserves_mesh_layer` rejects 2D WalkGrid shortcut `(-74.1, 386.5) -> (-68.0, 365.0) -> (-64.7, 360.3)`
    #    that drops -21.7m off the y=161.9m 迹影崖谷 bridge onto the y=140.2m ravine.
    pts = [(-87.51, 379.21), (-72.67, 387.32), (-64.27, 390.59), (-63.8, 372.0), (-64.27, 364.01), (-65.6, 347.56)]
    stations = [0.0]
    for p, q in zip(pts, pts[1:]):
        stations.append(stations[-1] + math.dist(p, q))
    assert (
        walk100._way_preserves_mesh_layer(
            pts,
            stations,
            14.0,
            58.0,
            (-74.1, 386.5),
            (-64.7, 360.3),
            [(-68.0, 365.0), (-64.0, 365.0), (-64.7, 360.3)],
        )
        is False
    )

    # 2. `_nav_target_has_roof` detects +30m cliff overhang within 2.2m of wall mural 2610099 (103.8, 285.1, y=198.5).
    nav = _DummyNav()
    nav.minimap.plane = 100000
    nav.nav_walk = lambda plane=None: walk100
    assert nav._nav_target_has_roof(100000, (103.8, 285.1), height=198.5) is True


def test_nav_flight_profile_wall_erosion_start_and_overhang_drop_floor_anchor(monkeypatch):
    import tasks.map.control.control as ctrl_mod
    from tasks.map.route.walk import load_walk

    walk100 = load_walk(100000)
    nav = _DummyNav()
    nav.minimap.plane = 100000
    nav.nav_fly_has_stamina = False
    nav.nav_walk = lambda plane=None: walk100

    # 1. Takeoff from (225.94, 436.36) pressed into Recast's ~0.7m rock-wall erosion (`exact=[]`)
    #    toward y=147.5 plateau T11 (49.85, 417.821) resolves start_y ~ 103.7m -> >=50m pre-climb.
    start_y, end_y, peak_y = nav.nav_flight_profile(100000, (225.94, 436.36), (49.85, 417.821), target_y=147.5)
    assert start_y is not None and 100.0 < start_y < 108.0
    assert end_y == pytest.approx(147.5)
    assert peak_y is not None and peak_y >= 152.0
    assert nav.nav_flight_climb_need(100000, (225.94, 436.36), (49.85, 417.821), target_y=147.5) >= 48.0

    # 2. If pinned under the (72.7, 430.8) 38m cliff overhang (roof y=147.3m over valley y=109.25m),
    #    dropping to foot + stepping clear refreshes minimap to (75.6, 435.9) and anchors nav_height to ~111m.
    clock = [900.0]
    monkeypatch.setattr(ctrl_mod.time, 'time', lambda: clock[0])
    nav.map_camera = 240.0
    nav.is_in_main = lambda: True
    nav.nav_interrupted = lambda: None
    nav._walk_combat = lambda *_a: False
    nav.is_flying = lambda: True
    nav.mount_dash_ready = lambda: False
    nav.fly_takeoff = lambda climb_s=1.0, heading=None: True
    nav.fly_land = lambda **_kw: None
    nav._fly_climb_pulse = lambda s: clock.__setitem__(0, clock[0] + s)
    stepped = [False]
    nav.joystick = type('J', (), {
        'camera': 240.0,
        'steer': lambda self, *_a, **_kw: None,
        'hold': lambda self, *_a, **_kw: stepped.__setitem__(0, True),
        'dash': lambda self: None,
        'release': lambda self: None,
        'fly_vertical_release': lambda self: None,
        'fly_up_hold': lambda self, *_a: None,
        'fly_down_hold': lambda self, *_a: None,
    })()

    def _shot():
        clock[0] += 0.45
        return clock[0]

    def _upd(img, now=None, rotation=False):
        p = (75.6, 435.9) if stepped[0] else (72.7, 430.8)
        nav.minimap.position = p
        return type('R', (), {'position': p, 'local': True, 'camera': 240.0})()

    nav.map_screenshot = _shot
    nav.minimap.update = _upd
    nav.minimap.position = (72.7, 430.8)

    res = nav._goto_fly(Waypoint((49.85, 417.821), height=147.5), end=True, climb_s=0.0)
    assert res == ['stuck']
    assert nav.minimap.position == (75.6, 435.9)
    assert nav.nav_height is not None and 108.0 < nav.nav_height < 115.0
    assert nav.nav_flight_climb_need(100000, nav.minimap.position, (49.85, 417.821), target_y=147.5) >= 40.0



# Where the first flight of 12-28 19:11 stalled, plane 101000: under a floor, the banks swing her across and back
POCKET_STALLS = [(865.8, 1099.2), (865.8, 1099.2), (871.7, 1100.6), (865.9, 1099.2)]


def test_a_flight_that_stalls_where_it_did_before_is_pinned(monkeypatch):
    import tasks.map.control.control as ctrl_mod

    clock = [700.0]
    monkeypatch.setattr(ctrl_mod.time, 'time', lambda: clock[0])
    nav = _DummyNav()
    nav.minimap.plane = 101000
    nav.map_camera = 209.0
    nav.nav_fly_has_stamina = False
    nav.nav_interrupted = lambda: None
    nav._walk_combat = lambda *_a: False
    nav.is_flying = lambda: True
    nav.mount_dash_ready = lambda: False
    nav.fly_takeoff = lambda climb_s=1.0, heading=None: True
    nav.fly_land = lambda **_kw: None
    nav.nav_flight_profile = lambda *_a: (202.3, 210., 235.)
    nav.nav_flight_climb_need = lambda *_a, **_kw: 33.
    nav._fly_climb_pulse = lambda s: clock.__setitem__(0, clock[0] + s)
    holds = []
    nav.joystick = type('J', (), {
        'camera': 209.0,
        'steer': lambda self, *_a, **_kw: None,
        'hold': lambda self, heading, *_a, **_kw: holds.append(round(heading)),
        'dash': lambda self: None,
        'release': lambda self: None,
        'fly_vertical_release': lambda self: None,
        'fly_up_hold': lambda self, *_a: None,
        'fly_down_hold': lambda self, *_a: None,
    })()

    def _shot():
        clock[0] += 0.45
        return clock[0]

    def _upd(img, now=None, rotation=False):
        # One more hold: the step out of the pocket, by the side she came in
        p = POCKET_STALLS[len(holds)] if len(holds) < 4 else (862.6, 1110.8)
        nav.minimap.position = p
        return type('R', (), {'position': p, 'local': True, 'camera': 209.0})()

    nav.map_screenshot = _shot
    nav.minimap.update = _upd
    nav.minimap.position = POCKET_STALLS[0]

    assert nav._goto_fly(Waypoint((760.2, 905.3)), end=True, climb_s=0.0) == ['stuck']
    # Three banks and the step away from the target, not "stuck after 3 climbs" on the spot
    assert len(holds) == 4 and holds[-1] in range(355, 361)
    assert nav.minimap.position == (862.6, 1110.8)


@pytest.mark.parametrize('position', [
    (868.35, 1100.6), (869.96, 1099.79), (867.6, 1101.5), (865.88, 1099.15), (866.65, 1099.81), (864.3, 1100.6)])
def test_the_way_out_from_under_a_floor(position):
    """12-28 19:10, plane 101000: the floor is at y 202, she stood below it at y 195"""
    from tasks.map.route.walk import WalkGrid

    nav = _DummyNav()
    nav.minimap.plane = 101000
    way = nav.nav_way_from_under(position, (852.8, 1085.6))
    assert way and WalkGrid.length(position, way) <= 12.
    # To the north, where it is open, and the ground there is the lower one
    assert way[-1][1] > 1103.
    mesh = nav.nav_walk().mesh
    # At the nearest point of each triangle: a steep one stretched to a point beside it reads 198 on ground at 193
    assert all(mesh.height(tri, mesh._nearest_point(tri, way[-1])) < 196.
               for tri in mesh.candidates(way[-1], radius=1.))
    # The next plan starts on it and goes round, not back into the wall
    plan = nav.nav_plan(way[-1], (852.8, 1085.6))
    assert plan.ok and not any(math.dist(p, (868.5, 1095.3)) < 5. for p in plan.points)


def test_no_way_out_where_she_is_not_taken_to_stand_under_a_floor():
    pocket, goal = (868.35, 1100.6), (760.2, 905.3)
    nav = _DummyNav()
    nav.minimap.plane = 101000
    assert nav.nav_way_from_under(pocket, goal)
    # Where she came from
    assert nav.nav_way_from_under((862.6, 1110.7), goal) == []
    assert nav.nav_way_from_under(None, goal) == []
    # 3 m to a chest on a bridge: the chest is in the way, and over the edge it would be 7 m down
    assert nav.nav_way_from_under(pocket, (868.5, 1097.6)) == []
    # Farther off, but known to lie on the floor above
    assert nav.nav_way_from_under(pocket, (852.8, 1085.6), goal_height=202.) == []
    assert nav.nav_way_from_under(pocket, (852.8, 1085.6), goal_height=193.)
    # A fall
    nav.UNDER_ROOF_DEEP = 6.
    assert nav.nav_way_from_under(pocket, goal) == []


def test_her_height_says_whether_she_stands_under_the_floor():
    pocket, near = (868.35, 1100.6), (868.5, 1097.6)
    nav = _DummyNav()
    nav.minimap.plane = 101000
    nav.nav_height_set(202.3, pocket)
    assert nav.nav_way_from_under(pocket, (760.2, 905.3)) == []
    # Set by a pinned flight that did not get clear: below, whatever the goal
    nav.nav_height_set(195.1, pocket)
    assert nav.nav_heights(pocket, Waypoint((760.2, 905.3))) is None
    assert nav.nav_way_from_under(pocket, (760.2, 905.3))
    assert nav.nav_way_from_under(pocket, near)


def test_a_known_height_far_below_the_floor_is_no_reason_to_walk_down():
    # A via point on a high bridge can carry the height of the ground under it: the lower floor put 12 m below the top
    class Deep:
        def __init__(self, mesh):
            self.mesh = mesh

        def __getattr__(self, name):
            return getattr(self.mesh, name)

        def height(self, tri, point):
            y = self.mesh.height(tri, point)
            return y - 5. if y < 199. else y

        def route(self, a, b, blocked, heights):
            return self.mesh.route(a, b, blocked, heights=tuple(y + 5. for y in heights))

    pocket, goal = (868.35, 1100.6), (760.2, 905.3)
    nav = _DummyNav()
    nav.minimap.plane = 101000
    walk = nav.nav_walk()
    nav.nav_walk = lambda plane=None: SimpleNamespace(mesh=Deep(walk.mesh), _closed=frozenset())
    nav.nav_has_roof_above = lambda plane, point, height: height < 199.
    nav.nav_height_here = lambda position: 190.1
    assert nav.nav_way_from_under(pocket, goal) == []
    # It is the depth alone
    nav.UNDER_ROOF_DEEP = 13.
    assert nav.nav_way_from_under(pocket, goal)


def _stuck_in_the_pocket(out=('arrive',)):
    """A walker that gets stuck at (868.5, 1095.3) on the upper floor, `out` is what a walk to the open ends with"""
    from tasks.map.route.walk import WalkPath

    nav = _DummyNav()
    nav.minimap.plane, nav.minimap.position = 101000, (868.35, 1100.6)
    nav.map_mount = False
    nav.NAV_FLY = False
    nav.is_locked_on = lambda _image: False
    nav.nav_road_path = lambda *_a, **_kw: None
    nav.follower_state = lambda: None
    nav.nav_back_off = lambda heading: 1.
    nav.walked, nav.blocked = [], []
    nav.nav_block = lambda position, heading, wide=False: nav.blocked.append(position)
    nav.nav_plan = lambda here, end, **_kw: WalkPath(
        [(868.5, 1095.3), end] if here[1] < 1103. else [end], 'mesh')

    def _goto(stop, end=True, motion=None):
        nav.walked.append(tuple(stop.position))
        if stop.position[1] < 1100. and nav.minimap.position[1] < 1103.:
            return ['stuck']
        if nav.minimap.position[1] < 1103. and tuple(out) != ('arrive',):
            return list(out)
        nav.minimap.position = tuple(stop.position)
        return ['arrive']

    nav._goto = _goto
    return nav


@pytest.mark.parametrize('out', ['arrive', 'stuck', 'combat'])
def test_a_walk_stuck_under_a_floor_walks_out_and_plans_again(out):
    nav, goal = _stuck_in_the_pocket((out,)), (852.8, 1085.6)
    result = nav._goto_around(Waypoint(goal), end=False)
    assert nav.walked[0] == (868.5, 1095.3) and nav.walked[1][1] > 1101.
    if out == 'arrive':
        assert result == ['arrive'] and nav.walked[-1] == goal and nav.walked.count((868.5, 1095.3)) == 1
        assert nav.blocked == []
    elif out == 'stuck':
        # Once, then as before: marked and round it
        assert result == ['stuck'] and len(nav.blocked) == nav.REPLAN_MAX
        assert len(nav.walked) == 2 + nav.REPLAN_MAX
    else:
        assert result == ['combat'] and len(nav.walked) == 2


def test_nothing_walks_over_the_edge_of_a_bridge_to_a_target_in_reach():
    nav = _stuck_in_the_pocket()
    assert nav._goto_around(Waypoint((868.5, 1097.6)), end=True) == ['stuck']
    assert nav.minimap.position == (868.35, 1100.6) and all(p[1] < 1100. for p in nav.walked)
    assert nav.nav_stats.get('from_under', 0) == 0


def test_the_way_that_started_on_the_upper_floor_is_given_up_with_its_via_points():
    # The first target of 12-28 19:10:40: two via points on top, the second one 5 m off when she got stuck
    nav, goal = _stuck_in_the_pocket(), (852.8, 1085.6)
    way = (869.3, 1096.7), (868.5, 1095.3), goal
    nav.follower_set = lambda out: True
    joystick = type('J', (), {'__enter__': lambda self: self, '__exit__': lambda self, *_a: None})()
    nav.joystick = joystick
    nav.nav_learn = lambda: None
    assert nav.goto(*way) == ['arrive'] * 3
    assert nav.walked[0] == (868.5, 1095.3) and nav.walked[-1] == goal
    assert not any(p in way[:2] for p in nav.walked[1:])


@pytest.mark.parametrize('height, walks_out', [(202., False), (None, True), (193., True)])
def test_the_end_of_the_route_on_the_upper_floor_keeps_her_there(height, walks_out):
    # Two via points, the end 20 m off: a chest whose height is known says on which floor the way runs
    nav = _stuck_in_the_pocket()
    end = (855., 1085.6)
    nav._goto_around(Waypoint((868.5, 1095.3)), end=False, remaining_positions=[(864.7, 1089.6), end],
                     on_the_way=True, end_height=height)
    assert (nav.nav_stats.get('from_under', 0) == 1) is walks_out
    # goto() hands it over
    seen = []
    nav._goto_around = lambda waypoint, end, **kw: seen.append((kw['on_the_way'], kw['end_height'])) or ['arrive']
    nav._should_skip_via = lambda *_a: False
    nav.nav_learn = lambda: None
    nav.joystick = type('J', (), {'__enter__': lambda self: self, '__exit__': lambda self, *_a: None})()
    nav.goto((868.5, 1095.3), (864.7, 1089.6), Waypoint(end, height=height))
    assert seen == [(True, height), (True, height), (False, height)]


def test_goto_fly_breaks_a_wide_orbit_around_a_flat_target(monkeypatch):
    """T06 PL10114 06:02:59-06:03:20: 1.0-1.5 s frames, a 9.5-13.5 m circle until timeout."""
    import tasks.map.control.control as ctrl_mod

    clock = [800.0]
    monkeypatch.setattr(ctrl_mod.time, 'time', lambda: clock[0])
    nav = _DummyNav()
    nav.minimap.plane = 100000
    nav.map_camera = 120.0
    nav.nav_fly_has_stamina = False
    nav.is_in_main = lambda: True
    nav.nav_interrupted = lambda: None
    nav._walk_combat = lambda *_a: False
    nav.is_flying = lambda: True
    nav.mount_dash_ready = lambda: False
    nav.fly_takeoff = lambda climb_s=1.0, heading=None: True
    landings = []

    class Landed(Exception):
        pass

    def land(**kw):
        landings.append(nav.minimap.position)
        raise Landed

    nav.fly_land = land
    nav.nav_flight_profile = lambda plane, s, e, h: (105.8, 105.8, 105.8)
    nav._fly_climb_pulse = lambda s: clock.__setitem__(0, clock[0] + s)
    nav.nav_height_set = lambda h, pos=None: None
    held = [True]
    nav.joystick = type('J', (), {
        'camera': 120.0,
        'steer': lambda self, *_a, **_kw: held.append(True),
        'dash': lambda self: None,
        'hold': lambda self, *_a, **_kw: None,
        'release': lambda self, after=0.: held.append(False),
        'rest': lambda self: None,
        'fly_vertical_release': lambda self: None,
        'fly_up_hold': lambda self, *_a: None,
        'fly_down_hold': lambda self, *_a: None,
    })()
    # The logged positions from 17.7 m out, then the loop around the target. The stick was held: it stands without
    fixes = [(-17.3, 717.1), (-7.5, 719.9), (5.8, 724.2), (15.7, 724.3), (21.8, 718.3), (21.7, 710.7),
             (16.3, 705.3), (6.6, 704.6), (-2.4, 710.1), (-3.3, 720.7), (9.5, 730.6), (22.7, 727.7),
             (26.6, 720.5), (23.4, 713.0), (12.8, 718.6), (16.9, 725.5), (17.7, 734.4), (14.9, 742.3)]
    idx = [0]

    def _shot():
        clock[0] += 1.2
        return clock[0]

    def _upd(img, now=None, rotation=False):
        p = fixes[min(idx[0], len(fixes) - 1)]
        idx[0] += held[-1]
        nav.minimap.position = p
        return type('R', (), {'position': p, 'local': True, 'camera': 120.0})()

    nav.map_screenshot = _shot
    nav.minimap.update = _upd
    with pytest.raises(Landed):
        nav._goto_fly(Waypoint((9.109, 713.78), threshold=1.5, height=105.73), end=True, climb_s=0.0)
    # One loop is enough: land on the far side at ~12 m instead of circling until the timeout.
    assert landings and landings[0] in fixes[6:10]
    assert idx[0] <= 11


# Chest 9302010 of 12-24 14:32: a flight of 17 s in the plan, then 300 m and 60 s round the hill on foot
MISSED_FROM, MISSED_STOP, MISSED_HEIGHT = (207.6, 821.8), (72.8, 796.1), 246.394


def flyer_at(position, plane=101000):
    nav = _DummyNav()
    nav.minimap.plane, nav.minimap.position = plane, position
    nav.nav_fly_has_stamina, nav.nav_fly_speed = False, 8.9
    nav.nav_learn = lambda: None
    nav._nav_blocked = nav._nav_blocked_saved = {}
    nav._nav_count = lambda *_a: None
    nav.nav_gates_closed = lambda _plane: []
    nav.joystick = type('Stick', (), {'__enter__': lambda self: self, '__exit__': lambda self, *_a: None})()
    flown, walked = [], []

    def fly(waypoint, end):
        flown.append((waypoint.position, end))
        nav.minimap.position = waypoint.position
        return ['arrive']

    def walk(waypoint, end, motion=None):
        walked.append((waypoint.position, nav.nav_riding))
        nav.minimap.position = waypoint.position
        return ['arrive']

    def mount_set(on):
        nav.events.append(('mount_set', on))
        nav.nav_riding = on
        return True

    nav._goto_fly, nav._goto, nav.mount_set = fly, walk, mount_set
    return nav, flown, walked


def test_a_planned_flight_to_a_stop_is_flown():
    nav, flown, walked = flyer_at(MISSED_FROM)
    stop = [Waypoint(MISSED_STOP, threshold=4., height=MISSED_HEIGHT),
            Waypoint(MISSED_STOP, threshold=1.4, speed='walk', height=MISSED_HEIGHT)]
    assert nav.goto(*stop) == ['arrive', 'arrive']
    # From where she stood: not on a mount first, and off the flyer before the last metres
    assert flown == [(MISSED_STOP, True)]
    assert walked == [(MISSED_STOP, False)] and ('mount_set', True) not in nav.events


def test_a_sure_flight_waits_for_no_plan():
    # 137 m on a flyer that stays up: sooner than the straight line on the ground, so than any way on it
    planned = []

    def plan(self, *_a, **_kw):
        planned.append(self.minimap.position)

    nav, flown, _ = flyer_at(MISSED_FROM)
    nav.nav_plan = plan.__get__(nav)
    assert nav._goto_around(Waypoint(MISSED_STOP, height=MISSED_HEIGHT), end=True) == ['arrive']
    assert flown == [(MISSED_STOP, True)] and not planned
    # What a plan can change is planned: a short leg, a glider that sinks, a flyer hardly faster than the ground mount
    short = (MISSED_STOP[0] + 30., MISSED_STOP[1])
    assert not nav._flies_whatever_the_way(short, MISSED_STOP, height=MISSED_HEIGHT)
    assert nav._flies_whatever_the_way(MISSED_FROM, MISSED_STOP, height=MISSED_HEIGHT)
    nav.nav_fly_speed = 5.
    assert not nav._flies_whatever_the_way(MISSED_FROM, MISSED_STOP, height=MISSED_HEIGHT)
    nav.nav_fly_has_stamina, nav.nav_fly_speed = True, 8.9
    assert not nav._flies_whatever_the_way(MISSED_FROM, MISSED_STOP, height=MISSED_HEIGHT)


def test_a_via_point_of_a_ground_route_starts_no_flight():
    # goto() has judged the route as a whole
    nav, flown, walked = flyer_at(MISSED_FROM)
    assert nav._goto_around(Waypoint(MISSED_STOP), end=False) == ['arrive']
    assert not flown and walked[-1][0] == MISSED_STOP


def test_no_flight_after_all_goes_on_the_mount():
    nav, flown, walked = flyer_at(MISSED_FROM)
    nav._should_fly_shortcut = lambda *_a, **_kw: False
    stop = [Waypoint(MISSED_STOP, threshold=4., height=MISSED_HEIGHT),
            Waypoint(MISSED_STOP, threshold=1.4, speed='walk', height=MISSED_HEIGHT)]
    assert nav.goto(*stop) == ['arrive', 'arrive']
    assert not flown and nav.events[0] == ('mount_set', True)
    assert len(walked) > 5 and all(riding for _, riding in walked[:-1]) and walked[-1] == (MISSED_STOP, False)


def test_over_the_fight_of_a_boss_where_no_way_goes_round(monkeypatch):
    # Past 角斗蜥 (92.3, -477.7), 25 m: for the time alone 61 m are walked
    here, stop = (62., -478.), (123., -478.)
    nav, _, _ = flyer_at(here, plane=100000)
    walk = nav.nav_walk(100000)
    nav.nav_flight_climb_need = lambda *_a, **_kw: 0.
    nav._nav_target_has_roof = lambda *_a, **_kw: False
    through, round_it = [stop], [(62., -440.), (123., -440.), stop]
    assert nav._should_fly_shortcut(here, stop, through, walk=walk)
    assert walk.arenas_on(here, through) and not walk.arenas_on(here, round_it, margin=0.)
    monkeypatch.setattr(type(walk), 'arenas_on', lambda *_a, **_kw: [])
    assert not nav._should_fly_shortcut(here, stop, through, walk=walk)
    monkeypatch.undo()
    # Who has no flyer that stays up goes on foot
    nav.nav_fly_has_stamina, nav.nav_fly_speed = True, 3.8
    assert not nav._should_fly_shortcut(here, stop, through, walk=walk)


class TestOverObstacles:
    """
    Live 12-24 23:12: a target on the ground 40 m off, the pictures came 5 s late, each look the same as before counted
    as an obstacle, and four climbs brought her 140 m up. She got off there.
    """

    def fly(self, monkeypatch, ceiling=None, need=0., page=()):
        import tasks.map.control.control as ctrl_mod

        clock = [800.0]
        monkeypatch.setattr(ctrl_mod.time, 'time', lambda: clock[0])
        # The Timer of nav_uncover() counts the same seconds
        monkeypatch.setattr(ctrl_mod.time, 'perf_counter', lambda: clock[0])
        nav = _DummyNav()
        if ceiling is not None:
            nav.FLY_OVER_MAX = ceiling
        nav.minimap.plane, nav.minimap.position, nav.map_camera = 100000, (0., 0.), 0.
        nav.nav_fly_has_stamina = False
        nav.nav_interrupted = lambda: None
        nav._walk_combat = lambda *_a: False
        nav.is_flying = lambda: True
        nav.mount_dash_ready = lambda: False
        nav.nav_walk = lambda plane=None: None
        nav.nav_flight_profile = lambda plane, s, e, h: (100., 100. + need, 100. + need)
        nav.nav_height_set = lambda h, pos=None: None
        state = SimpleNamespace(up=0., most=0., holding=False, north=0., lands=[], pages=0)

        def rise(seconds):
            state.up += seconds * 4.45
            state.most = max(state.most, state.up)

        def takeoff(climb_s=1., heading=None):
            rise(climb_s)
            return True

        def pulse(seconds):
            clock[0] += seconds
            rise(seconds)

        def land(dismount=True, quick=False, drop_height=None, **_):
            state.lands.append(drop_height)
            return True

        def bank(bearing, seconds, run=True, **_):
            # She does move on while no picture tells it
            clock[0] += seconds
            state.north += 5.

        def shot():
            clock[0] += .8
            if state.holding:
                rise(.8)
            return clock[0]

        def update(image, now=None, rotation=False):
            nav.minimap.position = (0., state.north)
            return SimpleNamespace(position=nav.minimap.position, local=True, camera=0.)

        nav.fly_takeoff, nav._fly_climb_pulse, nav.fly_land = takeoff, pulse, land
        nav.map_screenshot, nav.minimap.update = shot, update
        nav.joystick = SimpleNamespace(
            camera=0., steer=lambda *_a, **_kw: None, dash=lambda: None, hold=bank, release=lambda after=0.: None,
            rest=lambda: None, fly_vertical_release=lambda: setattr(state, 'holding', False),
            fly_up_hold=lambda on=True: setattr(state, 'holding', True), fly_down_hold=lambda *_a: None)
        if page:
            nav.is_in_main = lambda: not page[0] <= clock[0] - 800. < page[1] or bool(state.pages)
            nav.is_known_screen = lambda: True
            nav.ui_goto_main = lambda: setattr(state, 'pages', state.pages + 1)
        state.result = nav._goto_fly(Waypoint((0., 80.), threshold=3., height=100. + need), end=True)
        state.seconds, state.stats = clock[0] - 800., nav.nav_stats
        return state

    @pytest.mark.parametrize('need', [0., 20.])
    def test_a_limit_on_the_height(self, monkeypatch, need):
        free = self.fly(monkeypatch, ceiling=1000., need=need)
        kept = self.fly(monkeypatch, need=need)
        assert free.result == kept.result == ['stuck']
        # What the test is about happens without the limit
        assert free.most > 95
        # The need counts with its margin of 3.5 m, one look at 0.8 s is 3.6 m
        assert kept.most <= (need + 3.5) * 1.5 + 50 + 4
        assert kept.stats['fly_climb_recover'] >= 2

    def test_down_first_then_off(self, monkeypatch):
        state = self.fly(monkeypatch)
        assert state.lands == [pytest.approx(state.up, abs=5)] and state.up > 20

    def test_a_page_over_the_world_is_left(self, monkeypatch):
        # 角色, opened by a tap that came late: a minute of nothing, then the task ended as stuck
        state = self.fly(monkeypatch, page=(3., 1000.))
        assert state.pages == 1 and state.stats['page_left'] == 1 and state.seconds < 90


class TestLatePicture:
    @pytest.mark.parametrize('lag, taps', [(1.5, 1), (3.5, 1), (30., 2)])
    @pytest.mark.parametrize('ride', [True, False])
    def test_mount_set(self, monkeypatch, ride, lag, taps):
        """The first tap worked, its picture came late, and the second put her in the saddle again (live 12-24)"""
        import tasks.map.control.control as ctrl_mod
        clock = [800.0]
        monkeypatch.setattr(ctrl_mod.time, 'time', lambda: clock[0])
        nav = _DummyNav()
        tapped = []
        nav.device.screenshot = lambda: clock.__setitem__(0, clock[0] + .5)
        nav.joystick = SimpleNamespace(release=lambda: None, tap=lambda button: tapped.append(clock[0]))
        nav.guide_running = lambda: False
        nav._nav_should_feed_mount = lambda: False
        nav.is_fly_up_locked = lambda: False
        nav._nav_sync_speed_max = lambda motion: None
        nav.is_mounted = lambda: ride if tapped and clock[0] - tapped[0] >= lag else not ride
        assert MapControl.mount_set(nav, ride) is (taps == 1) and len(tapped) == taps
        # As soon as it shows, or given up
        assert clock[0] - 800. <= min(lag + 1.5, nav.MOUNT_TIMEOUT + 1)


def _scenery(seed, shade=0):
    """A scene with texture, the mount in the middle another one each time"""
    image = np.repeat(np.random.default_rng(7).integers(60, 190, (72, 128), np.uint8), 10, 0).repeat(10, 1)
    image = np.roll(image, shade, 0)
    image[:, 440:840] = np.random.default_rng(seed).integers(0, 255, (720, 400), np.uint8)
    return np.dstack([image] * 3)


def test_scene_rests_only_while_nothing_but_the_mount_moves():
    from tasks.map.control.view_same import is_scene_resting

    assert is_scene_resting(_scenery(1), _scenery(2))
    # A few pixels up are a climb
    assert not is_scene_resting(_scenery(1), _scenery(2, shade=4))
    # Nothing to tell it by
    sky = np.full((720, 1280, 3), 180, np.uint8)
    assert not is_scene_resting(sky, sky.copy())


@pytest.mark.parametrize('free_after, asides, left', [(0, [], 20.6), (1, [180.], 20.6), (9, [180., 90., 270.], 0.)])
def test_a_long_climb_steps_out_from_under_what_holds_her(monkeypatch, free_after, asides, left):
    """JP 01-01 13:57: 26.6 s of climbing under the claw of a node, and not a metre up."""
    import tasks.map.control.control as ctrl_mod

    clock, looks, moved, pulses = [100.], [0], [], []
    nav = _DummyNav()
    nav._flying, nav.nav_fly_has_stamina = True, False

    def screenshot():
        clock[0] += .25
        looks[0] += 1
        nav.device.image = _scenery(looks[0], shade=0 if len(moved) < free_after else 3 * looks[0])

    nav.device.screenshot = screenshot
    monkeypatch.setattr(ctrl_mod.time, 'time', lambda: clock[0])
    nav.minimap = SimpleNamespace(plane=None, position=(0., 0.))
    nav.map_camera = 0.
    nav.joystick = SimpleNamespace(fly_up_hold=lambda on: pulses.append(clock[0]), fly_vertical_release=lambda: None,
                                   hold=lambda side, s, run=False: moved.append(side))
    assert nav._fly_out_from_under(26.6) == pytest.approx(left, abs=.4)
    assert moved == asides and len(pulses) == len(asides) + 1
