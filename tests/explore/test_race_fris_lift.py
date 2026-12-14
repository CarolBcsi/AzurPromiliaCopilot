"""PL20116. Keep the second ascent separate from the run over the river."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock, call

import numpy as np
import pytest

from assets.base.popup.asset import GET_REWARD
from tasks.explore.minigames import race, race_fris_first, race_fris_lift as lift, race_river
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.joystick import CONTACT_ACTION, FLY_UP_BUTTON
from tasks.map.control.waypoint import GotoController
from tasks.map.minimap.minimap import MinimapResult
from tasks.map.route.walk import load_walk

FIRST = (331.92, -262.59)
STILL = (332.01, -262.52)
BEFORE = (334.34, -246.68)
AFTER = (336.66, -236.71)


@pytest.fixture
def river(monkeypatch):
    ui = Mock()
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.nav_fly_has_stamina = False
    ui._has_nav_context.return_value = ui._mg_is_challenge_hud.return_value = ui.is_in_main.return_value = True
    ui.is_mounted.return_value = ui.is_flying.return_value = ui.is_fly_up_visible.return_value = True
    ui.is_field_locked_on.return_value = ui.is_field_combat.return_value = ui.is_auto_fighting.return_value = False
    ui.is_combo.return_value = ui.is_fly_up_locked.return_value = ui.appear.return_value = False
    ui.match_white.return_value = False
    ui.field_special_kibo.return_value = ui.nav_gate_at.return_value = ui.flight_stamina.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.is_hp_bar.return_value = ui.nav_flight_clear_of_gates.return_value = True
    ui.hp_ratio.return_value = 1.
    ui.FLY_STAMINA_LAND_MIN = .2
    ui.nav_walk.side_effect = load_walk
    ui.minimap.result = MinimapResult(plane=101000, position=FIRST, camera=18.35, local=True,
                                      similarity=.959, inlier=.78)
    ui.fix = replace(ui.minimap.result, position=STILL, camera=19.4)
    ui.minimap.update.side_effect = lambda *a, **k: ui.fix
    ui.stamp, ui.label, ui.marker = 11.27, (601, 189, 21), (607, 296)
    ui.start = ui.stamp
    ui.timer = SimpleNamespace(current_time=lambda: ui.stamp, reached=lambda: False)
    ui.readings = []
    ui.count = 1

    def score(owner, total):
        assert owner is ui and total == 13
        ui.readings.append(ui.count)
        return ui.count

    monkeypatch.setattr(race, '_score', score)
    monkeypatch.setattr(race_river, '_close_plate', lambda _: False)
    monkeypatch.setattr(race_river, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(lift, 'walk_pulse', Mock())
    monkeypatch.setattr(lift, '_marker', lambda _: ui.marker)
    monkeypatch.setattr(lift, '_range_marker', lambda _: ui.label)
    return ui, race.Course.from_spec(minigame_spec(20116)), ui.timer, Mock(), ui.start


def test_the_old_run_crossed_the_orb_then_circled_at_one_of_thirteen(river):
    ui, course, _, _, _ = river
    first, second = course.seeds[:2]
    mesh = ui.nav_walk(101000).mesh
    assert 20.2 < math.dist(STILL, second[:2]) < 20.3
    assert lift._water(ui, mesh, first[:2], second[:2])
    assert lift._water(ui, mesh, BEFORE, AFTER)
    assert race.crossed(BEFORE, AFTER, second)
    assert math.dist(BEFORE, AFTER) / .59 > 17.
    assert math.dist(AFTER, second[:2]) > 5.5
    assert not lift._corridor(ui, replace(ui.fix, position=AFTER), first[:2], second[:2])
    assert not lift._corridor(ui, replace(ui.fix, position=(340.9, -248.25)), first[:2], second[:2])


@pytest.mark.parametrize('bad', [
    'same', 'bubbles', 'missing', 'wrong', 'drift', 'clock', 'no_lift', 'no_view', 'clamped', 'stuck', 'reverse',
    'moved', 'gate', 'wall', 'land', 'roof', 'lost', 'global', 'weak', 'camera', 'missing_camera', 'other_plane',
    'mount', 'other_mount', 'stamina', 'empty', 'low_late', 'control', 'locked', 'combat', 'combo', 'popup', 'auto',
    'hurt', 'hidden', 'plate', 'special', 'enemy', 'close', 'reward', 'no_number', 'advance', 'stale', 'late', 'limit',
])
def test_bad_river_lift_never_grants_an_unchecked_horizontal_input(river, monkeypatch, bad):
    ui, course, clock, stick, _ = river
    if bad == 'land':
        monkeypatch.setattr(ui.nav_walk(101000).mesh, 'candidates', lambda _: [])
    if bad == 'roof':
        monkeypatch.setattr(ui.nav_walk(101000).mesh, 'height', lambda *a: 242.)
    if bad == 'other_mount':
        ui.nav_fly_has_stamina = True
    if bad == 'stamina':
        ui.flight_stamina.return_value = .1
    if bad == 'clock':
        clock.reached = lambda: True
    if bad == 'stale':
        def delayed(*args):
            ui.stamp += .81
            return ui.label
        monkeypatch.setattr(lift, '_range_marker', delayed)

    def frames(**kwargs):
        for i in range(1, 5):
            ui.stamp += {'late': 2.51, 'limit': 16.1}.get(bad, .46)
            if bad != 'same':
                ui.device.image[120:240, 240:420] = i * 55
            if i == 2:
                if bad == 'missing':
                    ui.label = None
                if bad == 'wrong':
                    ui.label = (601, 189, 14)
                if bad == 'bubbles':
                    ui.label = (660, 350, 21)
                if bad == 'drift':
                    ui.fix = replace(ui.fix, position=(332.8, -263.8))
                if bad == 'gate':
                    ui.nav_gate_at.return_value = True
                if bad == 'wall':
                    ui.nav_flight_clear_of_gates.return_value = False
                if bad == 'lost':
                    ui.fix = replace(ui.fix, position=None)
                if bad == 'global':
                    ui.fix = replace(ui.fix, local=False)
                if bad == 'weak':
                    ui.fix = replace(ui.fix, inlier=.4)
                if bad == 'camera':
                    ui.fix = replace(ui.fix, camera=295.)
                if bad == 'missing_camera':
                    ui.fix = replace(ui.fix, camera=None)
                if bad == 'other_plane':
                    ui.fix = replace(ui.fix, plane=100000)
                if bad == 'mount':
                    ui.is_mounted.return_value = False
                if bad == 'empty':
                    ui.flight_stamina.return_value = 0.
                if bad == 'control':
                    ui.is_fly_up_visible.return_value = False
                if bad == 'locked':
                    ui.is_fly_up_locked.return_value = True
                if bad == 'combat':
                    ui.is_field_combat.return_value = True
                if bad == 'combo':
                    ui.is_combo.return_value = True
                if bad == 'auto':
                    ui.is_auto_fighting.return_value = True
                if bad == 'popup':
                    ui.appear.return_value = True
                if bad == 'hurt':
                    ui.hp_ratio.return_value = .96
                if bad == 'hidden':
                    ui.is_hp_bar.return_value = False
                if bad == 'plate':
                    ui.field_kibo_plates.return_value = [1]
                if bad == 'special':
                    ui.field_special_kibo.return_value = 'rare'
                if bad == 'enemy':
                    monkeypatch.setattr(race_river, 'enemy_bars', lambda _: [1])
                if bad == 'close':
                    monkeypatch.setattr(race_river, '_close_plate', lambda _: True)
                if bad == 'reward':
                    ui.appear.side_effect = lambda b: b == GET_REWARD
                if bad == 'no_number':
                    ui.count = None
                if bad == 'advance':
                    ui.count = 2
            if i == 3:
                if bad == 'no_lift':
                    ui.marker = (601, 189)
                if bad == 'no_view':
                    ui.marker = None
                if bad == 'clamped':
                    ui.marker = (630, 551)
                if bad == 'low_late':
                    ui.flight_stamina.return_value = .05
                if bad == 'moved':
                    ui.fix = replace(ui.fix, position=(332.56, -260.87))
            if i == 4 and bad == 'reverse':
                ui.fix = replace(ui.fix, position=(331.9, -264.))
            yield

    ui.loop.side_effect = frames
    assert lift.fris_lift_second(*river) is False
    if bad in ('no_lift', 'no_view', 'clamped', 'low_late', 'moved', 'stuck', 'reverse'):
        stick.tap.assert_called_once_with(FLY_UP_BUTTON, contact=CONTACT_ACTION, wait_ms=480)
    else:
        stick.tap.assert_not_called()
    if bad in ('stuck', 'reverse'):
        lift.walk_pulse.assert_called_once()
    else:
        lift.walk_pulse.assert_not_called()
    assert stick.release.called and stick.fly_vertical_release.called
    stick.steer.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('speed', [3.5, 5.5, 8., 10.])
@pytest.mark.parametrize('bad', [None, 'single', 'regression', 'no_score', 'late_plate', 'low', 'late', 'changed'])
def test_height_and_crossing_never_replace_two_verifiable_counts(river, speed, bad):
    ui, course, _, stick, _ = river
    target = course.seeds[1][:2]
    ui.seen = 0

    def pulse(device, direction, ms):
        assert ui.count == 1 and device is ui.device and 90 <= ms <= 680
        assert stick.tap.call_count == 1
        yaw = math.radians(direction + ui.fix.camera + GotoController.CONE_OFFSET)
        x, z = ui.fix.position
        stride = ms * speed / 1000.
        ui.fix = replace(ui.fix, position=(x + stride * math.sin(yaw), z + stride * math.cos(yaw)))
        ui.stamp += ms / 1000.

    def frames(**kwargs):
        for i in range(18):
            ui.stamp += .46
            ui.device.image[120:240, 240:420] = 50 + 140 * (i % 2)
            if math.dist(ui.fix.position, target) < 2.4:
                ui.seen += 1
                ui.count = 2 if bad != 'no_score' else 1
                if ui.seen == 2:
                    if bad == 'single':
                        return
                    if bad == 'regression':
                        ui.count = 1
                    if bad == 'late_plate':
                        ui.field_kibo_plates.return_value = [1]
                    if bad == 'low':
                        ui.flight_stamina.return_value = .1
                    if bad == 'late':
                        ui.stamp += 2.6
                    if bad == 'changed':
                        ui.hp_ratio.return_value = .9
            yield

    ui.loop.side_effect = frames
    lift.walk_pulse.side_effect = pulse
    assert lift.fris_lift_second(*river) is (bad is None)
    if bad is None:
        assert ui.readings[-2:] == [2, 2]
    assert 1 <= lift.walk_pulse.call_count <= 9
    assert stick.method_calls == [call.release(), call.fly_vertical_release(),
                                  call.tap(FLY_UP_BUTTON, contact=CONTACT_ACTION, wait_ms=480)]
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'missing_first', 'missing_second', 'stale', 'other'])
def test_flight_loop_handoff_only_after_the_first_and_second_pickups(river, monkeypatch, bad):
    ui, course, clock, stick, _ = river
    first = Mock(return_value=bad != 'missing_first')
    second = Mock(return_value=bad != 'missing_second')
    monkeypatch.setattr(race_fris_first, 'fris_first', first)
    monkeypatch.setattr(lift, 'fris_lift_second', second)

    def frames(**kwargs):
        ui.stamp += 2.6 if bad == 'stale' else .5
        ui.fix = replace(ui.fix, position=course.seeds[2][:2])
        ui.count = 3
        yield

    ui.loop.side_effect = frames
    assert not race._fly_race(ui, course, clock, stick, took_off=bad == 'other')
    assert first.called == (bad != 'other')
    assert second.called == (bad not in ('missing_first', 'other'))
    if bad is None:
        assert ui.readings == [3]
    else:
        assert not ui.readings
