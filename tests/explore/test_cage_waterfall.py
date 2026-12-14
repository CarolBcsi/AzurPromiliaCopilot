"""Recheck the last two PL20401 steps on the map with the December 14 drift."""
import math
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import cage_pursuit, cage_waterfall as bank
from tasks.explore.minigames.cage_route import WATERFALL_STEPS, _floor
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.route.walk import load_walk

START = (-123.38, 145.44)
FIRST, LAST = WATERFALL_STEPS


@pytest.fixture
def shore(monkeypatch):
    target = minigame_spec(20401).to_route_target()
    walk = load_walk(target.plane)
    scene = SimpleNamespace(stamp=0., frame=0, frame_time=.35, pos=START, camera=50., pulses=[],
                            change=None, hp=1., coast=.25, overhead=0.)
    image = np.zeros((720, 1280, 3), np.uint8)

    def frames(skip_first, timeout):
        assert skip_first is False
        for i in range(5):
            scene.stamp += scene.frame_time
            scene.frame += 1
            image[168:392, 260:600] = scene.frame % 256
            if scene.change:
                scene.change(i)
            yield None

    def fix(*a, **k):
        return SimpleNamespace(position=scene.pos, plane=target.plane, similarity=.95, inlier=.71,
                               camera=scene.camera, local=True)

    def step(device, heading, duration):
        assert 0 < duration <= 640
        scene.stamp += .075 + duration / 1000 + scene.overhead
        angle = math.radians(heading + scene.camera + GotoController.CONE_OFFSET)
        reach = duration / 1000 * MotionModel.WALK_SPEED + scene.coast
        scene.pulses.append((scene.pos, duration))
        scene.pos = scene.pos[0] + reach * math.sin(angle), scene.pos[1] + reach * math.cos(angle)
        scene.camera += 4.

    forbidden = Mock(side_effect=AssertionError('No engagement, jump, chase or corrective steering'))
    ui = SimpleNamespace(
        NAV_FLY=False, nav_flying=False, joystick=nullcontext(), FLEE_HP=.4, loop=frames,
        device=SimpleNamespace(image=image), minimap=SimpleNamespace(update=fix), is_in_main=lambda: True,
        appear=lambda _: False, is_flying=lambda: False, is_mounted=lambda: False,
        world_interrupts=lambda: [], nav_interrupted=lambda: '', nav_gate_at=lambda *_: False,
        nav_flight_clear_of_gates=lambda *_: True, nav_height_here=lambda p: _floor(walk.mesh, p),
        nav_height_track=Mock(), is_hp_bar=lambda: True, hp_ratio=lambda: scene.hp, is_combo=lambda: False,
        is_field_combat=lambda: False, is_auto_fighting=lambda: False, field_special_kibo=lambda: None,
        field_kibo_plates=lambda: [], _goto=forbidden, field_fight=forbidden, handle_world_combat=forbidden,
        handle_walk_combat=forbidden, _walk_combat=forbidden, attack=forbidden, jump=forbidden)
    ui.joystick.is_down = False
    monkeypatch.setattr(bank, 'time', SimpleNamespace(monotonic=lambda: scene.stamp))
    monkeypatch.setattr(bank, 'walk_pulse', step)
    return ui, scene, target, walk


def _late_frame(scene):
    def delayed(i):
        if not scene.pulses:
            return
        if i == 0:
            scene.moved = scene.pos
            scene.pos = scene.pulses[-1][0]
        if i == 1:
            scene.pos = scene.moved

    scene.change = delayed


@pytest.mark.parametrize('delay', [False, True])
def test_each_step_needs_two_fresh_fixes_and_verified_progress(shore, delay):
    ui, scene, target, walk = shore
    if delay:
        _late_frame(scene)
    end = bank.walk_bank_steps(ui, target, walk)
    points = [p for p, _ in scene.pulses] + [end]
    assert points[0] == START
    assert min(math.dist(p, FIRST) for p in points) <= .8 and math.dist(end, LAST) <= .8
    assert all(p[1] < target.position[1] for p in points)
    assert all(.12 < math.dist(a, b) <= 1.8 for a, b in zip(points, points[1:]))
    assert scene.frame == 2 + len(scene.pulses) * (3 if delay else 2)
    assert ui.nav_height_track.call_count == len(points)


@pytest.mark.parametrize('period,late,seconds', [
    (.4, False, (8.778, 5.953)), (.55, False, (10.578, 7.153)), (.8, False, (13.578, 9.153)),
    (.4, True, (11.178, 7.553)), (.55, True, (13.878, 9.353)), (.8, True, (18.378, 12.353)),
])
def test_slow_frames_do_not_use_up_the_active_walk_budget(shore, period, late, seconds):
    ui, scene, target, walk = shore
    scene.frame_time, scene.coast = period, 0.
    if late:
        _late_frame(scene)
    approach = bank._BankWalk(ui, target, walk)
    fix = approach.pair(bank.WATERFALL_BANK, 2.25, 4.)
    for point, budget, total_steps in zip(WATERFALL_STEPS, seconds, (6, 10)):
        before = scene.stamp
        fix = approach.leg(fix, point)
        assert math.dist(fix.position, point) <= .8
        assert scene.stamp - before == pytest.approx(budget)
        assert len(scene.pulses) == total_steps


def test_slowest_measured_frames_from_the_far_edge_of_the_bank(shore):
    ui, scene, target, walk = shore
    scene.frame_time, scene.coast = .8, 0.
    _late_frame(scene)
    scene.pos = (-123.9, 142.35)
    end = bank.walk_bank_steps(ui, target, walk)
    assert math.dist(end, LAST) <= .8
    assert scene.stamp == pytest.approx(42.095)
    assert len(scene.pulses) == 13


@pytest.mark.parametrize('bad', [
    None, 'wrong_site', 'jp', 'freeze', 'drift', 'lost', 'low', 'gate', 'wall', 'wild', 'battle', 'edge',
    'before', 'after', 'other_bank',
])
def test_20401_verify_the_late_stop_before_the_first_bank_step(shore, monkeypatch, bad):
    from dataclasses import replace

    ui, scene, target, walk = shore
    scene.pos = (-125., 147.9)
    if bad == 'wrong_site':
        target = replace(target, ref=20399)
    if bad == 'jp':
        monkeypatch.setattr(bank, 'game_lang', lambda: 'jp')
    if bad == 'edge':
        scene.pos = (-125., 149.3)
    if bad == 'other_bank':
        scene.pos = (-121.5, 147.9)
    if bad == 'low':
        ui.nav_height_here = lambda p: 231.
    if bad == 'gate':
        ui.nav_gate_at = lambda *a: True
    if bad == 'wall':
        ui.nav_flight_clear_of_gates = lambda *a: False
    if bad == 'lost':
        scene.camera = None

    def update(i):
        if scene.pulses:
            return
        if bad == 'freeze':
            ui.device.image[168:392, 260:600] = 1
        if i > 0:
            if bad == 'drift':
                scene.pos = (-125., 148.25)
            if bad == 'before':
                scene.pos = START
            if bad == 'wild':
                ui.field_kibo_plates = lambda: [1]
            if bad == 'battle':
                ui.is_field_combat = lambda: True

    scene.change = update
    if bad == 'after':
        approach = bank._BankWalk(ui, target, walk)
        approach.last_view = b'first'
        assert approach.pair(bank.WATERFALL_BANK, 2.25, 4.) == 'stuck'
    else:
        result = bank.walk_bank_steps(ui, target, walk)
        if not bad:
            assert math.dist(result, LAST) <= .8 and scene.pulses[0][0] == (-125., 147.9)
            return
        assert result == ('combat' if bad == 'battle' else 'stuck')
    assert not scene.pulses


@pytest.mark.parametrize('point,start,limit', [
    (FIRST, START, 10), (LAST, FIRST, 5),
])
def test_tiny_progress_still_has_a_step_limit(shore, monkeypatch, point, start, limit):
    ui, scene, target, walk = shore
    scene.pos = start

    def short(device, heading, duration):
        scene.pulses.append((scene.pos, duration))
        angle = math.radians(heading + scene.camera + GotoController.CONE_OFFSET)
        scene.pos = scene.pos[0] + .2 * math.sin(angle), scene.pos[1] + .2 * math.cos(angle)

    monkeypatch.setattr(bank, 'walk_pulse', short)
    app = bank._BankWalk(ui, target, walk)
    assert app.leg(ui.minimap.update(), point) == 'timeout'
    assert len(scene.pulses) == limit


@pytest.mark.parametrize('limit', ['active', 'total', 'reads'])
def test_time_credit_is_bounded_and_only_for_reading(shore, limit):
    ui, scene, target, walk = shore
    scene.coast = 0.
    approach = bank._BankWalk(ui, target, walk)
    if limit == 'total':
        scene.stamp = 49.5
    elif limit == 'reads':
        # 3.8 s for a fresh pair is below the 4 s limit. The excess
        # above 2.4 s is still charged to the 10 s activity budget.
        scene.frame_time = 1.9
    else:
        scene.overhead = 1.1
    assert approach.leg(ui.minimap.update(), FIRST) == 'timeout'
    if limit == 'total':
        assert not scene.pulses
    else:
        assert 1 <= len(scene.pulses) <= 6


@pytest.mark.parametrize('point', [FIRST, LAST])
def test_taper_the_last_metre_and_never_steer_inside_the_arrival_radius(shore, point):
    ui, scene, target, walk = shore
    scene.pos = point[0], point[1] - .95
    approach = bank._BankWalk(ui, target, walk)
    fix = ui.minimap.update()
    result = approach.leg(fix, point)
    assert math.dist(result.position, point) <= .8
    assert approach.leg(result, point) is result
    assert len(scene.pulses) == 1
    assert scene.pulses[0][1] == round(.45 * 1000 / MotionModel.WALK_SPEED)


@pytest.mark.parametrize('issue', [
    'combo', 'fight', 'bar', 'auto', 'hurt', 'low', 'no_hp', 'gate', 'wall', 'height', 'nan',
    'camera', 'turn', 'stale', 'unchanged', 'side', 'back', 'over', 'mount', 'held', 'wild', 'plate',
    'special', 'cutoff', 'expired', 'slow',
])
def test_never_retry_on_contact_drift_or_an_uncertain_bank(shore, monkeypatch, issue):
    ui, scene, target, walk = shore

    def change(i):
        if not scene.pulses:
            return
        if issue == 'combo':
            ui.is_combo = lambda: True
        if issue == 'fight':
            ui.is_field_combat = lambda: True
        if issue == 'bar':
            monkeypatch.setattr(cage_pursuit, 'enemy_bars', lambda _: [object()])
        if issue == 'auto':
            ui.is_auto_fighting = lambda: True
        if issue == 'hurt':
            scene.hp = .99
        if issue == 'low':
            scene.hp = .38
        if issue == 'no_hp':
            ui.is_hp_bar = lambda: False
        if issue == 'gate':
            ui.nav_gate_at = lambda *_: True
        if issue == 'wall':
            ui.nav_flight_clear_of_gates = lambda *_: False
        if issue in ('height', 'nan'):
            ui.nav_height_here = lambda _: 231.6 if issue == 'height' else math.nan
        if issue == 'camera':
            scene.camera = None
        if issue == 'turn':
            scene.camera += 12.
        if issue == 'stale':
            ui.device.image[168:392, 260:600] = 2
        if issue == 'unchanged':
            scene.pos = START
        if issue == 'side':
            scene.pos = (-122.42, 146.35)
        if issue == 'back':
            scene.pos = (-123.45, 145.1)
        if issue == 'over':
            scene.pos = (-124., 147.9)
        if issue == 'mount':
            ui.is_mounted = lambda: True
        if issue == 'held':
            ui.joystick.is_down = True
        if issue == 'wild':
            ui.field_kibo_plates = lambda: [object()]
        if issue == 'plate':
            monkeypatch.setattr(bank, '_close_plate', lambda _: True)
        if issue == 'special':
            ui.field_special_kibo = lambda: 'special'
        if issue == 'cutoff':
            ui.nav_interrupted = lambda: 'timeout'
        if issue == 'expired':
            scene.stamp += 10.
        if issue == 'slow':
            scene.stamp += 4.1

    scene.change = change
    result = bank.walk_bank_steps(ui, target, walk)
    if issue in ('combo', 'fight', 'bar', 'auto', 'hurt', 'low'):
        assert result == 'combat'
    elif issue in ('expired', 'cutoff', 'slow'):
        assert result == 'timeout'
    else:
        assert result == 'stuck'
    assert len(scene.pulses) == 1


@pytest.mark.parametrize('a,b', [
    ((-124., 147.9), (-124.9, 151.2)),
    ((-124.2, 151.1), (-117.5, 148.7)),
    (LAST, (-119.23, 157.83)),
    (LAST, (-118.34, 156.27)),
    (LAST, (-123.42, 154.55)),
])
def test_observed_false_arrivals_and_delayed_overshoots_stop_without_a_countersteer(shore, a, b):
    ui, scene, target, walk = shore
    scene.pos = b
    stop = bank._BankWalk(ui, target, walk)
    assert stop.pair(a, 1.8, 10., FIRST) == 'stuck'
    assert not scene.pulses
    ui.nav_height_track.assert_not_called()
