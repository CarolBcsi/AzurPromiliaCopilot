"""Replay the PL10041 drift and independently count the seventh pickup."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from alasio.base.timer import Timer

from tasks.explore.minigames import race
from tasks.explore.minigames import race_river as river
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.minimap import MinimapResult
from tasks.map.route.walk import load_walk

SIXTH = (-58.73, -370.05)
DRIFT = (-54.06, -367.94)
BLOCKED = (-52.65, -367.52)


def _session(monkeypatch, clock, start=DRIFT, bad=None):
    ui = Mock()
    ui.nav_fly_has_stamina = False
    ui.nav_walk.side_effect = load_walk
    ui.nav_gate_at.return_value = None
    ui.nav_flight_clear_of_gates.return_value = bad != 'wall'
    ui.is_in_main.return_value = True
    ui.is_combo.return_value = ui.is_auto_fighting.return_value = False
    ui.is_mounted.return_value = True
    ui.is_flying.return_value = bad != 'ground'
    ui.is_fly_up_visible.return_value = bad != 'ascend'
    ui.is_fly_up_locked.return_value = bad == 'lock'
    ui.flight_stamina.return_value = .1 if bad == 'stamina' else None
    ui.FLY_STAMINA_LAND_MIN = .2
    ui._mg_is_challenge_hud.return_value = True
    ui.is_field_combat.return_value = False
    ui.appear.return_value = False
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    monkeypatch.setattr(river, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(river, '_close_plate', lambda _: False)
    course = race.Course.from_spec(minigame_spec(10041))
    fix = MinimapResult(position=SIXTH, plane=100000, local=True, camera=6., similarity=.958, inlier=.74)
    ui.here = start
    ui.pulses = []
    ui.readings = []
    ui.step = 0

    def frames(skip_first, timeout):
        assert not skip_first
        start_time = clock.now
        while clock.now - start_time < timeout:
            ui.step += 1
            clock.tick(2.6 if bad == 'gap' else .65)
            ui.device.image[120, 240] = 1 if bad == 'frozen' else ui.step
            pos = ui.here
            if ui.pulses and bad == 'off_course':
                pos = (-44., -355.)
            if ui.pulses and bad == 'combat':
                ui.is_field_combat.return_value = True
            if ui.pulses and bad == 'popup':
                ui.appear.return_value = True
            if ui.pulses and bad == 'lost_up':
                ui.is_fly_up_visible.return_value = False
            if ui.pulses and bad == 'wild':
                ui.field_kibo_plates.return_value = [1]
            ui.minimap.update.return_value = replace(fix, position=pos, local=bad != 'global',
                                                     plane=101000 if bad == 'plane' else 100000)
            yield None

    def count(_, total):
        assert total == 16
        value = 7 if math.dist(ui.here, course.seeds[6][:2]) <= 2.2 else 6
        if bad == 'no_pickup' or (bad == 'single' and 7 in ui.readings):
            value = 6
        elif bad == 'early':
            value = 7
        elif bad == 'mismatch':
            value = None
        elif bad == 'slow':
            clock.tick(.8)
        ui.readings.append(value)
        return value

    def pulse(device, angle, duration):
        assert device is ui.device and 0 < duration <= 550
        assert ui.readings[-2:] == [6, 6]
        ui.pulses.append((ui.here, angle, duration))
        if bad == 'stuck':
            return
        direction = math.radians(angle + 3.)
        metres = 3.5 * duration / 1000
        ui.here = ui.here[0] + metres * math.sin(direction), ui.here[1] + metres * math.cos(direction)

    ui.loop.side_effect = frames
    monkeypatch.setattr(race, '_score', count)
    monkeypatch.setattr(river, 'walk_pulse', pulse)
    return ui, course, Timer(90.).start(), Mock(), fix, 102.4, 0.


def test_10041_installed_map_has_water_below_the_overhead_layer():
    mesh = load_walk(100000).mesh
    assert river._channel(mesh, BLOCKED) and river._channel(mesh, (-55.5, -364.))
    assert not river._channel(mesh, (-57., -361.))
    ui = SimpleNamespace(nav_flight_clear_of_gates=lambda *args: True)
    assert all(river._clear(ui, mesh, point, river.ENTRY) for point in (SIXTH, DRIFT, BLOCKED))
    assert not river._clear(ui, mesh, (-57., -368.74), (-56.969, -356.246))
    for x in (-56.1, -55.5, -54.9):
        assert river._clear(ui, mesh, (x, -369.4), (x, -357.75))


@pytest.mark.parametrize('water, overhead, clear', [
    (101.4, 110.5, True), (101.4, 104., False), (99., 110., False), (101.4, float('nan'), False),
])
def test_10041_water_at_the_right_elevation_and_headroom_are_both_required(water, overhead, clear):
    mesh = SimpleNamespace(candidates=lambda _: (0, 1), contains=lambda *args: True,
                           tags=(river.WATER_TAG, river.WATER_TAG + 1),
                           height=lambda t, _: (water, overhead)[t])
    assert river._channel(mesh, BLOCKED) is clear


@pytest.mark.parametrize('point', [SIXTH, DRIFT, BLOCKED])
def test_10041_two_hud_reads_before_motion_and_after_exit(monkeypatch, clock, point):
    args = _session(monkeypatch, clock, start=point)
    ui, course, _, stick, *_ = args
    assert river.river_pass(*args) is True
    assert ui.readings[-2:] == [7, 7] and 2 <= len(ui.pulses) <= 12
    assert math.dist(ui.here, course.seeds[6][:2]) <= 2.4
    assert all(abs(p[0] + 55.5) <= .65 for p, _, _ in ui.pulses if -367. < p[1] < -359.)
    stick.release.assert_called_once()
    stick.fly_vertical_release.assert_called_once()
    stick.steer.assert_not_called()
    stick.fly_up_hold.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [
    'wall', 'global', 'plane', 'ascend', 'lock', 'stamina', 'ground', 'glider', 'frozen', 'gap', 'slow',
    'early', 'mismatch', 'no_pickup', 'single', 'low', 'high', 'vertical', 'off_course', 'stuck',
    'combat', 'popup', 'lost_up', 'wild', 'gate', 'land', 'other_layer', 'unknown',
])
def test_10041_never_guess_a_pass_or_move_on_bad_evidence(monkeypatch, clock, bad):
    args = list(_session(monkeypatch, clock, bad=bad))
    ui, _, _, stick, *_ = args
    if bad == 'glider':
        ui.nav_fly_has_stamina = True
    if bad == 'gate':
        ui.nav_gate_at.return_value = object()
    if bad in ('low', 'high'):
        args[5] = 99. if bad == 'low' else 110.
    if bad == 'vertical':
        args[6] = 4.
    if bad == 'land':
        ui.here = (-52.59, -367.78)
    if bad == 'other_layer':
        args[4] = replace(args[4], position=(-55.5, -364.))
    if bad == 'unknown':
        ui.nav_walk.side_effect = lambda _: None
    assert river.river_pass(*args) is False
    if bad in ('off_course', 'stuck', 'combat', 'popup', 'lost_up', 'wild'):
        assert len(ui.pulses) == 1
    elif bad not in ('no_pickup', 'single'):
        assert not ui.pulses
    stick.release.assert_called_once()
    stick.fly_vertical_release.assert_called_once()
    ui._mg_claim_all_rewards.assert_not_called()


def test_10041_other_courses_and_servers_do_not_change(monkeypatch, clock):
    args = list(_session(monkeypatch, clock))
    ui, course, _, stick, *_ = args
    for other in (10077, 12061, 20117, 20039):
        args[1] = race.Course.from_spec(minigame_spec(other))
        assert river.river_pass(*args) is None
    args[1] = course
    monkeypatch.setattr(river, 'game_lang', lambda: 'jp')
    assert river.river_pass(*args) is None
    stick.release.assert_not_called()
    ui.loop.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'persistent', 'multiple', 'late_plate', 'special', 'close', 'one_clear', 'frozen', 'lost_position',
    'drift', 'lost_count', 'wrong_count', 'wrong_plane', 'no_flight', 'late', 'recompressed',
])
def test_10041_plate_at_the_brake_requires_two_new_clean_six_of_sixteen_frames(monkeypatch, clock, bad):
    # 04:00:15.885 the incoming HUD said 6/16. A plate at 04:00:16.468
    # stopped the race before any horizontal input. The final grounded
    # image at (-55.3, -367.43) is not itself evidence of a safe flight.
    args = list(_session(monkeypatch, clock, start=(-55.30, -367.43)))
    ui, course, _, stick, initial, *_ = args
    args[4] = replace(initial, position=(-54.75, -368.5))
    args[5] = 101.8
    ui.field_kibo_plates.side_effect = lambda: (
        [1, 2] if bad == 'multiple' and ui.step == 1 else
        [1] if ui.step == 1 or (bad == 'persistent' and ui.step == 2) or (bad == 'late_plate' and ui.step == 3)
        else [])
    ui.field_special_kibo.side_effect = lambda: ('special',) if bad == 'special' and ui.step == 1 else None
    monkeypatch.setattr(river, '_close_plate', lambda _: bad == 'close' and ui.step == 1)
    original_loop = ui.loop.side_effect
    recorded = []

    def frames(**kw):
        for state in original_loop(**kw):
            if bad != 'recompressed':
                value = 1 if bad == 'frozen' and ui.step >= 2 else ui.step
                ui.device.image[120:160, 240:300] = 60 * (value % 3)
            if ui.step == 2:
                fix = ui.minimap.update.return_value
                if bad == 'lost_position':
                    fix.local = False
                elif bad == 'wrong_plane':
                    fix.plane = 101000
                elif bad == 'drift':
                    fix.position = BLOCKED
                elif bad == 'no_flight':
                    ui.is_fly_up_visible.return_value = False
                if bad == 'late':
                    clock.tick(1.35)
            if bad == 'late' and ui.step == 3:
                clock.tick(1.35)
            if bad == 'frozen' and ui.step >= 3:
                ui.device.image[120, 240] = 2
            yield state
            if bad == 'one_clear' and ui.step >= 2:
                return

    original_score = race._score

    def score(current, total):
        recorded.append(current.step)
        if current.step == 2 and bad in ('wrong_count', 'lost_count'):
            return 7 if bad == 'wrong_count' else None
        return original_score(current, total)

    ui.loop.side_effect = frames
    monkeypatch.setattr(race, '_score', score)
    assert river.river_pass(*args) is (bad is None)
    assert 1 not in recorded
    if bad is None:
        assert recorded[:2] == [2, 3] and ui.readings[:2] == [6, 6]
        assert ui.readings[-2:] == [7, 7] and math.dist(ui.here, course.seeds[6][:2]) <= 2.4
    else:
        assert not ui.pulses
    stick.release.assert_called_once()
    stick.fly_vertical_release.assert_called_once()
    ui.device.click.assert_not_called()
    ui.field_attack.assert_not_called()
    ui.field_fight.assert_not_called()
