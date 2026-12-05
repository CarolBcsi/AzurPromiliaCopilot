"""Unit tests for universal flying mount HUD detection, controls, adaptive speed, and routing."""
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
from tasks.map.control.state import SATIETY_BAR_AREA, STAMINA_BAR_AREA, STAMINA_ICON_AREA, NavState, _bar_fill_ratio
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

    def click_record_clear(self):
        pass

    def screenshot(self):
        return self.image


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

    # Stamina-free mount (e.g. moveType=2/6): no bar AND no lightning icon -> None
    blank = np.zeros((720, 1280, 3), dtype=np.uint8)
    assert _State(blank, flying=True).flight_stamina() is None

    # Stamina bar depleted to 0%: lightning icon present, bar empty -> 0.0
    depleted = np.zeros((720, 1280, 3), dtype=np.uint8)
    ix1, iy1, ix2, iy2 = STAMINA_ICON_AREA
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

    def _dj_b(self, gap=0.24):
        nav_b.events.append('double_jump')
        nav_b._flying = True

    nav_b.joystick = type('J', (), {
        'release': lambda self: None,
        'fly_vertical_release': lambda self: None,
        'double_jump': _dj_b,
        'triple_jump': lambda self, gap=0.28: nav_b.events.append('triple_jump'),
    })()
    assert nav_b.fly_takeoff(climb_s=0.) is True
    assert nav_b.events == ['double_jump']

    # Case C: Ground-only default mount (moveType=1) + flying mount in arbitrary roulette slot:
    # double-jump does NOT fly -> dismounts -> triple-jump summons auto air mount!
    nav_c = _DummyNav()
    nav_c._mounted = True

    def _tj_c(self, gap=0.28):
        nav_c.events.append('triple_jump')
        nav_c._flying = True

    nav_c.joystick = type('J', (), {
        'release': lambda self: None,
        'fly_vertical_release': lambda self: None,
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

    # Unreachable ground route (path=None) -> always fly if allowed
    nav.nav_fly_speed = 3.8
    assert nav._should_fly_shortcut((0., 0.), (45., 0.), None) is True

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
