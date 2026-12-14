"""Replay the descending 12081 launch through the first unsuccessful third-orb pass."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import race, race_descent, race_river
from tasks.explore.minigames.cage_route import _floor, _samples
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.minimap import MinimapResult
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.walk import load_walk

# Watch times and local fixes, starting at 19:44:45.760. Only the two
# actual HUD changes at 47.780 and 50.300 advance the recorded count.
TRACE = (
    (.44, (294.86, -620.23)), (.63, (294.86, -620.23)), (.43, (294.85, -619.32)),
    (.437, (294.98, -616.72)), (.523, (295.52, -612.61)), (.547, (295.71, -608.57)),
    (.40, (296.15, -604.97)), (.43, (295.63, -602.67)), (.613, (294.84, -599.13)),
    (.53, (292.89, -594.48)), (.443, (291.39, -590.88)), (.43, (290.13, -588.71)),
    (.403, (289.45, -585.22)), (.52, (289.38, -582.54)), (1.043, (288.67, -577.60)),
)


@pytest.fixture
def slope(monkeypatch):
    ui = SimpleNamespace(
        nav_fly_has_stamina=False, nav_flying=True, is_in_main=lambda: True, is_mounted=lambda: True,
        is_flying=lambda: True, is_fly_up_visible=lambda: True, is_fly_up_locked=lambda: False,
        is_field_combat=lambda: False, is_combo=lambda: False, is_auto_fighting=lambda: False,
        field_special_kibo=lambda: None, field_kibo_plates=lambda: [], flight_stamina=lambda: None,
        _has_nav_context=lambda: True, nav_walk=load_walk, nav_gate_at=lambda *a: None,
        nav_flight_clear_of_gates=lambda *a: True, appear=lambda *a: False, _mg_is_challenge_hud=lambda: True,
        device=SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8), stuck_record_clear=Mock()),
    )
    monkeypatch.setattr(race, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(race_descent, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(race_river, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(race_river, '_close_plate', lambda _: False)
    course = race.Course.from_spec(minigame_spec(12081))
    fix = MinimapResult(plane=100000, position=TRACE[10][1], camera=10.2, local=True, similarity=.925, inlier=.826)
    return ui, course, fix


def test_12081_turn_follows_the_dry_side_before_the_cutout(slope):
    ui, course, fix = slope
    seed = course.seeds[2]
    mesh = ui.nav_walk(100000).mesh
    assert any(_floor(mesh, p) is None for p in _samples(fix.position, seed[:2], .2))
    east = (291.6, -582.4)
    for a, b in ((fix.position, east), (east, seed[:2])):
        for x, z in _samples(a, b, .2):
            for dx in (-.4, 0., .4):
                assert _floor(mesh, (x + dx, z)) is not None
    height, slow, aim = race._third_descent(ui, TRACE[9][1], fix, .443, 195.55, seed, 6.5)
    assert height == pytest.approx(198.34, abs=.05)
    assert slow and 0 < angle_diff(aim, bearing(fix.position, seed)) <= 25.
    assert not race._downhill_brake(14., 3., .45, height - seed[2], 6.5)
    assert race._downhill_brake(14., 9., .45, height - seed[2], 6.5)
    assert not race._downhill_brake(14., 9., .45, .2, 6.5)


@pytest.mark.parametrize('bad', [
    'plate', 'close', 'shiny', 'enemy', 'combat', 'mount', 'popup', 'no_hud', 'up', 'flight', 'lock',
    'plane', 'global', 'weak', 'camera', 'no_mesh', 'closed', 'wall', 'east_wall', 'no_context',
])
def test_12081_new_descent_controls_need_a_live_clear_lane(slope, monkeypatch, bad):
    ui, course, fix = slope
    if bad == 'plate':
        ui.field_kibo_plates = lambda: [1]
    elif bad == 'close':
        monkeypatch.setattr(race_river, '_close_plate', lambda _: True)
    elif bad == 'shiny':
        ui.field_special_kibo = lambda: 'rare'
    elif bad == 'enemy':
        monkeypatch.setattr(race_river, 'enemy_bars', lambda _: [1])
    elif bad == 'combat':
        ui.is_field_combat = lambda: True
    elif bad == 'mount':
        ui.is_mounted = lambda: False
    elif bad == 'popup':
        ui.appear = lambda *a: True
    elif bad == 'no_hud':
        ui._mg_is_challenge_hud = ui.match_white = lambda *a, **k: False
    elif bad == 'up':
        ui.is_fly_up_visible = lambda: False
    elif bad == 'flight':
        ui.is_flying = lambda: False
    elif bad == 'lock':
        ui.is_fly_up_locked = lambda: True
    elif bad == 'plane':
        fix = replace(fix, plane=101000)
    elif bad == 'global':
        fix = replace(fix, local=False)
    elif bad == 'weak':
        fix = replace(fix, inlier=.31)
    elif bad == 'camera':
        fix = replace(fix, camera=None)
    elif bad == 'no_mesh':
        ui.nav_walk = lambda _: None
    elif bad == 'closed':
        ui.nav_gate_at = lambda *a: True
    elif bad == 'wall':
        ui.nav_flight_clear_of_gates = lambda *a: False
    elif bad == 'east_wall':
        ui.nav_flight_clear_of_gates = lambda plane, a, b: b != (291.6, -582.4)
    else:
        ui._has_nav_context = lambda: False
    assert race._third_descent(ui, TRACE[9][1], fix, .443, 195.55, course.seeds[2], 6.5) is None


@pytest.mark.parametrize('bad', [None, 'third', 'blocked', 'late', 'slow_read', 'changed_frame', 'jp', 'other'])
def test_12081_first_two_readings_stay_authoritative_during_descent(slope, monkeypatch, bad):
    ui, course, fix = slope
    if bad == 'jp':
        monkeypatch.setattr(race_descent, 'game_lang', lambda: 'jp')
    if bad == 'other':
        course = replace(course, gold=55)
    stick = Mock()
    clock = SimpleNamespace(now=0.)
    timer = SimpleNamespace(current_time=lambda: clock.now, reached=lambda: False)
    events = []
    counts = []

    def frames(**kw):
        for i, (dt, point) in enumerate(TRACE):
            ui.index = i
            ui.minimap = SimpleNamespace(update=lambda *a, **k: replace(fix, position=point))
            clock.now += 2.6 if bad == 'late' and i == 10 else dt
            if bad == 'blocked' and i == 10:
                ui.field_kibo_plates = lambda: [object()]
            stick.reset_mock()
            yield
            events.append((stick.steer.call_args, stick.release.called, stick.fly_vertical_release.called))

    def score(*args):
        count = int(ui.index >= 4) + int(ui.index >= 9) + int(bad == 'third' and ui.index == 14)
        counts.append((ui.index, count))
        return count

    def gate(*args):
        if ui.index == 10 and bad == 'slow_read':
            clock.now += 2.6
        if ui.index == 10 and bad == 'changed_frame':
            ui.device.image = ui.device.image.copy()
        return None

    ui.nav_gate_at = gate
    ui.loop = frames
    guide = Mock(wraps=race._third_descent)
    monkeypatch.setattr(race, '_third_descent', guide)
    monkeypatch.setattr(race, '_score', score)
    assert not race._fly_race(ui, course, timer, stick, took_off=False)
    assert (4, 1) in counts and (9, 2) in counts
    if bad in ('jp', 'other'):
        guide.assert_not_called()
        return
    assert guide.call_args_list[0].args[2].position == TRACE[9][1]
    if bad in ('blocked', 'late', 'slow_read', 'changed_frame'):
        assert len(events) == 10
        stick.steer.assert_not_called()
        return
    assert all(not events[i][0].kwargs['run'] for i in range(10, 14))
    assert not any(events[i][2] for i in range(10, 14))
    assert math.dist(TRACE[14][1], course.seeds[2][:2]) <= 1.4
    if bad == 'third':
        assert counts[-1] == (14, 3)
        assert events[14][0] and not events[14][1]
    else:
        assert counts[-1] == (14, 2)
        assert events[14][1] and events[14][2]
        assert not events[14][0]


@pytest.mark.parametrize('lag', [.1, .28, .4])
def test_12081_slope_clearance_with_delayed_controls(slope, monkeypatch, lag):
    """Replay the recorded two pickups, then move independently of the controller's height estimate."""
    ui, course, fix = slope
    mesh = ui.nav_walk(100000).mesh
    third = course.seeds[2]
    original = race._third_descent
    monkeypatch.setattr(race, '_score', lambda *args: int(ui.frame >= 4) + int(ui.frame >= 9))

    def replay(adjust):
        state = SimpleNamespace(now=0., closest=math.inf, clear=True, motion=(0., 0.), rate=0.)
        timer = SimpleNamespace(current_time=lambda: state.now, reached=lambda: False)
        stick = Mock()
        stick.steer.side_effect = lambda angle, run: setattr(state, 'motion', (angle, 8.6 if run else 4.5))
        stick.release.side_effect = lambda: setattr(state, 'motion', (0., 0.))
        stick.fly_up_hold.side_effect = lambda: setattr(state, 'rate', 4.)
        stick.fly_down_hold.side_effect = lambda: setattr(state, 'rate', -6.5)
        stick.fly_vertical_release.side_effect = lambda: setattr(state, 'rate', 0.)
        if not adjust:
            monkeypatch.setattr(race, '_third_descent', lambda *args: (args[4], False, None))
        else:
            monkeypatch.setattr(race, '_third_descent', original)
        ui.minimap = SimpleNamespace(update=lambda *a, **k: replace(fix, position=state.point))

        def frames(**kw):
            for ui.frame, (dt, state.point) in enumerate(TRACE[:10]):
                state.now += dt
                yield
            # At 2/14, the rider is moving at 337°. Use a 0.6 m hover
            # above solid ground while recording any hole in the mesh.
            actual = _floor(mesh, state.point) + .6
            prior = (337., 8.5, 0.)
            for dt in (.443, .43, .403, .52, 1.043, 1.153, .81):
                current = *state.motion, state.rate
                for i in range(10):
                    yaw, speed, rate = prior if (i + .5) * dt / 10 < lag else current
                    angle = math.radians(yaw)
                    x, z = state.point
                    state.point = x + math.sin(angle) * speed * dt / 10, z + math.cos(angle) * speed * dt / 10
                    actual += rate * dt / 10
                    ground = _floor(mesh, state.point)
                    if ground is None:
                        state.clear = False
                    else:
                        actual = max(actual, ground + .6)
                    state.closest = min(state.closest, math.dist((*state.point, actual), third))
                    if state.point[1] >= third[1] + .3:
                        return
                prior = current
                state.now += dt
                yield

        ui.loop = frames
        # The HUD never advances to 3/14 in this model, even on a close pass.
        assert not race._fly_race(ui, course, timer, stick, took_off=False)
        return state

    before, after = replay(False), replay(True)
    assert before.closest > 3.5 and not before.clear
    assert after.closest < 2. and after.clear
