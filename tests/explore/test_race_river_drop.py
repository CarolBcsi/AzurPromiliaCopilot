"""Replay the boosted descent from PL10041's third seed to the lower river."""
import math
from dataclasses import replace
from itertools import product
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from alasio.base.timer import Timer

from tasks.explore.minigames import race, race_river as river, race_river_drop as drop
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.minimap import MinimapResult
from tasks.map.resource.resource import angle_diff
from tasks.map.route.walk import load_walk

THIRD = (-45.55, -425.88)
WATERFALL = (-49.78, -413.34)
APPROACH = (-54.11, -402.71)
WEST = (-56.85, -395.93)
STALLED = (-51.2, -375.6)


@pytest.fixture
def leg(monkeypatch):
    ui = SimpleNamespace(
        nav_fly_has_stamina=False, is_in_main=lambda: True, is_mounted=lambda: True,
        is_flying=lambda: True, is_fly_up_visible=lambda: True, is_fly_up_locked=lambda: False,
        is_field_combat=lambda: False, is_combo=lambda: False, is_auto_fighting=lambda: False,
        field_special_kibo=lambda: None, field_kibo_plates=lambda: [], flight_stamina=lambda: None,
        nav_gate_at=lambda *a: None, nav_flight_clear_of_gates=lambda *a: True,
        appear=lambda *a: False, _mg_is_challenge_hud=lambda: True, FLY_STAMINA_LAND_MIN=.2,
        device=SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8)),
    )
    monkeypatch.setattr(river, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(river, '_close_plate', lambda _: False)
    course = race.Course.from_spec(minigame_spec(10041))
    fix = MinimapResult(plane=100000, position=THIRD, camera=8.5, similarity=.944, inlier=.74, local=True)
    return ui, course, fix


def test_10041_westward_boost_exits_the_river_before_the_fourth_seed(leg):
    ui, course, _ = leg
    mesh = load_walk(100000).mesh
    x, z, y = course.seeds[3]
    drift = (APPROACH[0] - WATERFALL[0]) / (APPROACH[1] - WATERFALL[1])
    missed = APPROACH[0] + (z - APPROACH[1]) * drift
    assert missed == pytest.approx(-57.94, abs=.02)
    assert not river._channel(mesh, (missed, z))
    assert 2.4 < x - missed < 3. and abs(y - 102.946) < .01
    for offset in (0., .3, .6, .9, 1.1):
        assert river._clear(ui, mesh, (x + offset, -398.), (x + offset, z))
    assert math.dist(STALLED, (x, z)) > 18.


@pytest.mark.parametrize('bad', [
    None, 'plate', 'wild', 'locked', 'health', 'enemy', 'combat', 'reward', 'stamina', 'gate', 'mesh',
    'weak', 'camera', 'single', 'wrong_count', 'turn', 'late', 'slow', 'no_orb', 'other_course', 'jp',
])
def test_fifth_brakes_before_the_high_speed_turn_only_on_two_fours(leg, monkeypatch, bad):
    ui, course, fix = leg
    before = (-53.95, -396.48)
    fix = replace(fix, position=(-55.41, -390.27), camera=7.4, similarity=.96, inlier=.83)
    ui.minimap = SimpleNamespace(result=fix)
    ui.nav_walk = lambda plane: None if bad == 'mesh' else load_walk(plane)
    ui.nav_gate_at = lambda _, p: bad == 'gate' and p == course.seeds[4][:2]
    ui._has_nav_context = lambda: True
    ui.is_field_locked_on = lambda: bad == 'locked'
    ui.is_hp_bar = lambda: True
    ui.hp_ratio = lambda: .42 if bad == 'health' else 1.
    ui.is_field_combat = lambda: bad == 'combat'
    ui.appear = lambda button: bad == 'reward' and button == river.GET_REWARD
    ui.field_special_kibo = lambda: 'rare' if bad == 'wild' else None
    ui.flight_stamina = lambda: .18 if bad == 'stamina' else None
    if bad == 'plate':
        before, fix = fix.position, replace(fix, position=(-56.72, -385.43), camera=3.7)
        ui.field_kibo_plates = lambda: [1]
    if bad == 'enemy':
        monkeypatch.setattr(river, 'enemy_bars', lambda _: [1])
    if bad == 'weak':
        fix = replace(fix, inlier=.69)
    if bad == 'turn':
        before = (-58.5, -391.65)
    if bad == 'other_course':
        course = race.Course.from_spec(minigame_spec(12081))
    if bad == 'jp':
        monkeypatch.setattr(river, 'game_lang', lambda: 'jp')
    monkeypatch.setattr(river, '_cones', lambda *args: (15. if bad == 'camera' else 7.72, None))
    marker = SimpleNamespace(area=SimpleNamespace(center=lambda: (413, 352)))
    detect = Mock(return_value=[] if bad == 'no_orb' else [marker])
    monkeypatch.setattr(river, 'get_button', lambda _: SimpleNamespace(match_multi=detect))
    dt = {'plate': .38, 'late': 1.4, 'slow': .80}.get(bad, .58)
    state = ui, course, before, fix, dt, 100.44 if bad == 'plate' else 102.91, 3 if bad == 'wrong_count' else 4
    answer = river.river_fifth_run(*state, True, stable=bad != 'single')
    if bad in ('plate', 'wild', 'locked', 'health', 'enemy', 'combat', 'reward', 'stamina', 'gate', 'mesh'):
        assert answer is None
    else:
        assert answer is (bad is not None)
    # Never accelerate an existing slow approach.
    assert river.river_fifth_run(*state, False, stable=True) is False


@pytest.mark.parametrize('bad', [
    None, 'angle', 'cam_missing', 'lost_arrow', 'weak', 'old_fix', 'late', 'far', 'odd_motion', 'fast',
    'no_marker', 'duplicate', 'shift', 'off_channel', 'unknown', 'gate', 'stale', 'plate', 'expired',
])
def test_000045_compensate_only_a_verified_cone_jump_over_water(leg, monkeypatch, bad):
    ui, course, fix = leg
    p = (-53.38, -405.)
    prior = (-52.05, -408.93)
    target = course.seeds[3]
    dt = .473
    fix = replace(fix, position=p, camera=43.9, similarity=.966, inlier=.813)
    ui.minimap = SimpleNamespace(result=fix)
    ui.nav_walk = lambda plane: None if bad == 'unknown' else load_walk(plane)
    if bad == 'angle':
        fix = replace(fix, camera=7.4)
    elif bad == 'cam_missing':
        fix = replace(fix, camera=None)
    elif bad == 'weak':
        fix = replace(fix, inlier=.64)
    elif bad == 'late':
        dt = .94
    elif bad == 'far':
        fix = replace(fix, position=(-53.38, -403.75))
    elif bad == 'odd_motion':
        prior = (-52.05, -412.)
    elif bad == 'fast':
        dt = .26
    elif bad == 'off_channel':
        fix = replace(fix, position=(-54.22, -405.))
    elif bad == 'gate':
        ui.nav_gate_at = lambda _, pos: pos == (target[0]+1.1, target[1])
    elif bad == 'plate':
        ui.field_kibo_plates = lambda: [1]
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(drop, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    reading = None if bad == 'old_fix' else (7.86, 307. if bad == 'lost_arrow' else 349.)
    cone = Mock(return_value=reading)
    monkeypatch.setattr(drop, '_river_cone', cone)

    def markers(*args, **kw):
        if bad == 'stale':
            ui.device.image = ui.device.image.copy()
        if bad == 'expired':
            clock.now += .7
        marker = SimpleNamespace(area=SimpleNamespace(center=lambda: (490 if bad == 'shift' else 558, 519)))
        return [] if bad == 'no_marker' else [marker] * (2 if bad == 'duplicate' else 1)

    monkeypatch.setattr(drop, 'get_button', lambda _: SimpleNamespace(match_multi=markers))
    aim = race._intercept(prior, fix.position, target, dt)
    result = drop.river_drop_aim(ui, course, prior, fix, dt, 105.075, aim, False)
    if bad in ('cam_missing', 'plate', 'expired'):
        assert result is None
    elif bad:
        assert result == (aim, False)
    else:
        actual, run = result
        assert not run and actual == pytest.approx(32.76, abs=.05)
        assert fix.camera == 43.9
        def intercept(yaw):
            return p[0] + (target[1]-p[1]) * math.tan(math.radians(yaw - fix.camera + reading[0]))

        assert abs(intercept(aim) - target[0]) > 6.
        assert intercept(actual) == pytest.approx(target[0]+1.1)
        assert river._clear(ui, load_walk(100000).mesh, p, (intercept(actual), target[1]))
    if bad == 'plate':
        cone.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'other_plane', 'no_map', 'stale', 'different_rings', 'missing', 'wrong',
                                 'no_arrow'])
def test_10041_cone_does_not_change_the_live_tracker(leg, monkeypatch, bad):
    _, _, fix = leg
    reader = drop.MinimapTracker()
    reader.plane = 101000 if bad == 'other_plane' else 100000
    reader.result = replace(fix) if bad == 'stale' else fix
    reader.map = None if bad == 'no_map' else SimpleNamespace(
        image=np.zeros((600, 600, 3), np.uint8), world_to_image=lambda *a: (300., 300.), screen_to_bearing=lambda v: v)
    radii = []
    def heading(self, frame):
        radii.append(self.CONE_RADIUS)
        if bad == 'missing':
            return None
        if bad == 'wrong':
            return 31.
        return 8.76 if len(radii) == 1 else 4.3 if bad == 'different_rings' else 6.96
    monkeypatch.setattr(drop.MinimapTracker, 'update_camera', heading)
    monkeypatch.setattr(drop.MinimapTracker, 'update_rotation', lambda *args: None if bad == 'no_arrow' else 349.)
    old = reader.CONE_RADIUS
    result = drop._river_cone(reader, np.zeros((720, 1280, 3), np.uint8), fix)
    assert reader.CONE_RADIUS == old
    if bad:
        assert result is None
    else:
        assert radii == [(14, 30), (31, 45)]
        assert result == pytest.approx((7.86, 349.))


@pytest.mark.parametrize('bad', [
    None, 'frame', 'not_main', 'popup', 'challenge', 'combat', 'combo', 'auto', 'mount_type', 'not_mounted',
    'not_flying', 'missing_control', 'locked', 'special', 'close_plate', 'enemy', 'plate', 'stamina',
])
def test_flight_diagnostics_report_the_first_veto_without_extra_reads(leg, monkeypatch, bad):
    ui, _, _ = leg
    calls = []

    def check(name, passed, rejected):
        def test(*args):
            calls.append(name)
            return rejected if name == bad else passed
        return test

    if bad == 'frame':
        ui.device.image = None
    ui.is_in_main = check('not_main', True, False)
    ui.appear = check('popup', False, True)
    monkeypatch.setattr(race, '_active', check('challenge', True, False))
    ui.is_field_combat = check('combat', False, True)
    ui.is_combo = check('combo', False, True)
    ui.is_auto_fighting = check('auto', False, True)
    ui.nav_fly_has_stamina = bad == 'mount_type'
    ui.is_mounted = check('not_mounted', True, False)
    ui.is_flying = check('not_flying', True, False)
    ui.is_fly_up_visible = check('missing_control', True, False)
    ui.is_fly_up_locked = check('locked', False, True)
    ui.field_special_kibo = check('special', None, ('rare',))
    monkeypatch.setattr(river, '_close_plate', check('close_plate', False, True))
    monkeypatch.setattr(river, 'enemy_bars', check('enemy', [], [1]))
    ui.field_kibo_plates = check('plate', [], [1])
    ui.flight_stamina = check('stamina', None, .12)
    reasons = []
    assert river._flying(ui, reason=reasons.append) is (bad is None)
    assert reasons == ([bad] if bad else [])
    assert len(calls) == len(set(calls))
    if bad == 'frame':
        assert not calls
    elif bad == 'mount_type':
        assert calls[-1] == 'auto'
    else:
        assert calls[-1] == (bad or 'stamina')
    expected = calls.copy()
    calls.clear()
    assert river._flying(ui) is (bad is None)
    assert calls == expected


@pytest.mark.parametrize('previous,here,dt,height,correct,slow', [
    ((-44.93, -434.99), THIRD, .76, 119.124, True, False),
    (THIRD, WATERFALL, 1.36, 110.28, True, False),
    (WATERFALL, APPROACH, .824, 104.93, False, True),
    (APPROACH, WEST, .503, 102.87, False, True),
    ((-46.1, -434.), (-47.75, -425.1), .78, 119.124, False, False),
    ((-49.5, -419.6), (-52.4, -406.8), .92, 111.0, False, True),
    ((-51.2, -375.5), STALLED, .7, 102.8, False, False),
])
def test_10041_inbound_heading_and_speed_change_only_on_verified_travel(leg, previous, here, dt, height, correct, slow):
    ui, course, fix = leg
    target = course.seeds[3]
    aim = race._intercept(previous, here, target, dt)
    revised, run = drop.river_drop_aim(ui, course, previous, replace(fix, position=here), dt, height, aim, True)
    assert run is not slow
    if correct:
        assert 0. < angle_diff(revised, aim) <= 4.
        projected = here[0] + (target[1] - here[1]) * math.tan(math.radians(revised))
        assert projected == pytest.approx(target[0] + 1.1, abs=.01)
    else:
        assert aim == revised


@pytest.mark.parametrize('bad', [
    'other', 'changed', 'jp', 'missing', 'slow_frame', 'unrelated', 'still', 'plate', 'special', 'enemy',
    'combat', 'mount', 'popup', 'no_clock', 'lock', 'flying', 'up', 'stamina', 'glide', 'height', 'late',
    'camera', 'global', 'plane', 'weak', 'nan', 'closed', 'wall', 'correction_wall',
])
def test_10041_rejects_bad_sightings_and_never_steers_another_course(leg, monkeypatch, bad):
    ui, course, fix = leg
    previous = (-44.93, -434.99)
    height, dt = 119.124, .76
    aim = race._intercept(previous, THIRD, course.seeds[3], dt)
    if bad == 'other':
        course = race.Course.from_spec(minigame_spec(20041))
    if bad == 'changed':
        course = replace(course, boosts=frozenset())
    if bad == 'jp':
        monkeypatch.setattr(drop, 'game_lang', lambda: 'jp')
    if bad == 'missing':
        previous = None
    if bad == 'slow_frame':
        dt = 1.6
    if bad == 'unrelated':
        previous = (-53., -428.)
    if bad == 'still':
        previous = THIRD
    if bad == 'plate':
        ui.field_kibo_plates = lambda: [1]
    if bad == 'special':
        ui.field_special_kibo = lambda: 'special'
    if bad == 'enemy':
        monkeypatch.setattr(river, 'enemy_bars', lambda _: [1])
    if bad == 'combat':
        ui.is_field_combat = lambda: True
    if bad == 'mount':
        ui.is_mounted = lambda: False
    if bad == 'popup':
        ui.appear = lambda *a: True
    if bad == 'no_clock':
        ui._mg_is_challenge_hud = ui.match_white = lambda *a, **k: False
    if bad == 'lock':
        ui.is_fly_up_locked = lambda: True
    if bad == 'flying':
        ui.is_flying = lambda: False
    if bad == 'up':
        ui.is_fly_up_visible = lambda: False
    if bad == 'stamina':
        ui.flight_stamina = lambda: .1
    if bad == 'glide':
        ui.nav_fly_has_stamina = True
    if bad == 'height':
        height = math.nan
    if bad == 'late':
        dt = 2.51
    if bad == 'camera':
        fix = replace(fix, camera=None)
    if bad == 'global':
        fix = replace(fix, local=False)
    if bad == 'plane':
        fix = replace(fix, plane=101000)
    if bad == 'weak':
        fix = replace(fix, similarity=.63)
    if bad == 'nan':
        fix = replace(fix, position=(math.nan, -425.88))
    if bad == 'closed':
        ui.nav_gate_at = lambda *a: True
    if bad == 'wall':
        ui.nav_flight_clear_of_gates = lambda *a: False
    if bad == 'correction_wall':
        ui.nav_flight_clear_of_gates = lambda plane, a, b: b == course.seeds[3][:2]
    result = drop.river_drop_aim(ui, course, previous, fix, dt, height, aim, True)
    if bad in ('other', 'changed', 'jp', 'missing', 'slow_frame', 'unrelated', 'still', 'correction_wall'):
        assert result == (aim, True)
    else:
        assert result is None


def _distance(leg, initial, intervals, lag, bias, speeds, adjusted):
    """Measure closest 3D approach independently of the HUD, including delayed vertical motion."""
    ui, course, fix = leg
    p = initial
    previous = p[0] + .62, p[1] - 9.11
    target = course.seeds[3]
    actual = estimate = course.start[2]
    prior = (356., speeds[0], 0.)
    closest = math.inf
    dt = .76
    for i, duration in enumerate(intervals):
        aim = race._intercept(previous, p, target, dt)
        delta = target[2] - estimate
        rate = 4. if delta > .7 else -6.5 if delta < -.8 else 0.
        dist = math.dist(p, target[:2])
        run = dist >= 5. and dist >= 10. * max(0., abs(delta) - .8) / (4. if delta > 0 else 6.5)
        if adjusted:
            aim, run = drop.river_drop_aim(ui, course, previous, replace(fix, position=p), dt, estimate, aim, run)
        current = aim + bias, speeds[min(i, len(speeds)-1)] if run else 3.5, rate
        previous, estimate = p, estimate + rate * duration
        for j in range(40):
            theta, velocity, climb = prior if (j + .5) * duration / 40 < lag else current
            rad = math.radians(theta)
            p = (p[0] + math.sin(rad) * velocity * duration / 40,
                 p[1] + math.cos(rad) * velocity * duration / 40)
            actual += climb * duration / 40
            closest = min(closest, math.dist((*p, actual), target))
            if p[1] > target[1] + 3.:
                return closest
        prior, dt = current, duration
    return closest


def test_10041_three_measured_launches_retain_the_pickup_under_lag(leg):
    gained = 0
    cases = product(
        (THIRD, (-47.75, -425.1), (-46.96, -430.)),
        ((1.36, .824, .503, .94, .745, .6, .7, .5), (.45,) * 12, (.4, .65, .41, .42, .8, .42, .5, .5, .5, .4, .4, .3)),
        (.08, .24, .4), (-7., -4., 0., 2.), ((10.,), (12.,), (14.5,), (9.7, 13.9, 14.5, 12.)),
    )
    for case in cases:
        old = _distance(leg, *case, False)
        new = _distance(leg, *case, True)
        assert new <= 2.4
        gained += old > 2.4
    assert gained > 0


@pytest.mark.parametrize('bad', ['unconfirmed', 'plate', 'expired', 'lost', None])
def test_10041_flight_loop_never_credits_the_missed_fourth_orb(leg, clock, monkeypatch, bad):
    ui, course, fix = leg
    spots = [course.seeds[0][:2], course.seeds[1][:2], (-44.93, -434.99), THIRD,
             WATERFALL, APPROACH, WEST, (-58.11, -391.08)]
    calls = []

    def frames(**kwargs):
        for ui.step, dt in enumerate((.5, .82, .64, .76, 1.36, .824, .503, .94)):
            clock.tick(2.51 if bad == 'expired' and ui.step == 3 else dt)
            yield None

    def count(_, total):
        calls.append(ui.step)
        assert total == 16
        return min(2 if bad == 'unconfirmed' else 3, (1, 2, 2, 3, 3, 3, 3, 3)[ui.step])

    ui.loop = frames
    ui.device.stuck_record_clear = lambda: None
    ui.minimap = SimpleNamespace(update=lambda *a, **k: replace(
        fix, position=spots[ui.step], local=not (bad == 'lost' and ui.step >= 3)))
    ui.field_kibo_plates = lambda: [1] if bad == 'plate' and ui.step >= 3 else []
    monkeypatch.setattr(race, '_score', count)
    hint = Mock(wraps=drop.river_drop_aim)
    monkeypatch.setattr(drop, 'river_drop_aim', hint)
    stick = Mock()
    assert not race._fly_race(ui, course, Timer(course.limit).start(), stick, took_off=False)
    if bad == 'plate':
        hint.assert_called_once()
        assert ui.step == 3
    elif bad:
        hint.assert_not_called()
    else:
        assert hint.call_count >= 3
        assert hint.call_args_list[0].args[3].position == THIRD
        assert hint.call_args_list[2].args[3].position == APPROACH
        assert 6 in calls and 7 in calls
        assert any(not item.kwargs['run'] for item in stick.steer.call_args_list)
