"""Replay PL20041's first pickup, reflected title and drift out of the second orb lane."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from alasio.base.timer import Timer

from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from tasks.explore.minigames import race, race_fris_second as second
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController
from tasks.map.minimap.minimap import MinimapResult
from tasks.map.route.walk import load_walk

PICKUP = (60.76, 1245.78)
INBOUND = (70.6, 1245.78)
MISSED = (79.81, 1246.6)
LATE = (114.73, 1243.90)


def _scene(x, y, tick):
    a = np.zeros((720, 1280, 3), np.uint8)
    if x:
        a[y-10:y+10, x-12:x+12] = get_button(MG_RACE_SEED).templates[0].image
    a[210:241, 712:801] = 45 if tick % 2 else 167
    return a


@pytest.mark.parametrize('point', [(496, 287), (406, 307), (228, 336), (599, 599)])
def test_20041_reads_the_leftward_and_clamped_indicators_separately(point):
    a = _scene(*point, 0)
    assert second._marker(a) == point
    a[240:260, 730:754] = get_button(MG_RACE_SEED).templates[0].image
    assert second._marker(a) is None


@pytest.fixture
def leg(monkeypatch):
    ui = Mock()
    ui.device.image = _scene(496, 287, 0)
    ui.nav_fly_has_stamina = False
    ui.FLY_STAMINA_LAND_MIN = .18
    ui._has_nav_context.return_value = ui.is_in_main.return_value = True
    ui.is_mounted.return_value = ui.is_flying.return_value = ui.is_fly_up_visible.return_value = True
    ui._mg_is_challenge_hud.return_value = True
    ui.appear.return_value = ui.match_white.return_value = False
    ui.is_field_combat.return_value = ui.is_combo.return_value = False
    ui.is_auto_fighting.return_value = ui.is_fly_up_locked.return_value = False
    ui.field_special_kibo.return_value = ui.flight_stamina.return_value = ui.nav_gate_at.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.nav_flight_clear_of_gates.return_value = True
    ui.nav_walk.return_value = load_walk(101000)
    ui.fix = MinimapResult(position=PICKUP, camera=98., plane=101000, similarity=.981, inlier=.57, local=True)
    ui.minimap.update.side_effect = lambda *a, **k: ui.fix
    ui.score = 1
    ui.elapsed = 6.4
    ui.readings = []
    timer = SimpleNamespace(current_time=lambda: ui.elapsed, reached=lambda: ui.elapsed > 70.)

    def score(obj, total):
        assert total == 14 and obj is ui
        ui.readings.append(ui.score)
        return ui.score

    monkeypatch.setattr(race, '_score', score)
    monkeypatch.setattr(second, '_close_plate', lambda _: False)
    monkeypatch.setattr(second, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(second, 'walk_pulse', Mock())
    return ui, race.Course.from_spec(minigame_spec(20041)), timer, Mock(), ui.fix, 241.98, 0., 6.4


def test_original_20041_exit_frame_is_off_course_despite_the_visible_1_of_14(leg):
    ui, course, _, _, fix, *_ = leg
    mesh = ui.nav_walk(101000).mesh
    a, b = [v[:2] for v in course.seeds[:2]]
    for p in (PICKUP, INBOUND, b):
        assert second._river(ui, mesh, replace(fix, position=p), a, b)
    for p in (MISSED, (99.84, 1249.07), (112.03, 1249.04), LATE):
        assert not second._river(ui, mesh, replace(fix, position=p), a, b)
    assert math.dist(INBOUND, b) == pytest.approx(9.16, abs=.05)
    assert math.dist(MISSED, b) == pytest.approx(4.3, abs=.05)
    assert math.dist(LATE, b) == pytest.approx(37., abs=.05)


@pytest.mark.parametrize('bad', [
    'other', 'changed', 'jp', 'later', 'not_first', 'vertical', 'height', 'unknown',
])
def test_20041_other_launch_states_leave_every_control_untouched(leg, monkeypatch, bad):
    args = list(leg)
    if bad == 'other':
        args[1] = race.Course.from_spec(minigame_spec(10041))
    if bad == 'changed':
        args[1] = replace(args[1], boosts=frozenset())
    if bad == 'jp':
        monkeypatch.setattr(second, 'game_lang', lambda: 'jp')
    if bad == 'later':
        args[-1] = 12.
    if bad == 'not_first':
        args[4] = replace(args[4], position=INBOUND)
    if bad == 'vertical':
        args[6] = 4.
    if bad == 'height':
        args[5] = 248.
    if bad == 'unknown':
        args[4] = SimpleNamespace(position=PICKUP)
    assert second.fris_second(*args) is None
    assert not args[3].mock_calls
    second.walk_pulse.assert_not_called()
    args[0].loop.assert_not_called()


@pytest.mark.parametrize('speed', [3.5, 5.2, 8.])
@pytest.mark.parametrize('reflection', [False, True])
def test_20041_second_seed_needs_a_bounded_level_approach_and_two_fresh_reads(
        leg, monkeypatch, speed, reflection):
    ui, course, timer, stick, fix, *_ = leg
    target = course.seeds[1][:2]
    ui.here = INBOUND
    ui.stage = 0
    ui.pulses = []

    def pulse(device, direction, ms):
        assert device is ui.device and 0 < ms <= 680 and ui.readings[-1] == 1
        if reflection:
            assert ui.stage >= 3
        angle = math.radians(direction + ui.fix.camera + GotoController.CONE_OFFSET)
        dist = speed * ms / 1000.
        ui.here = (ui.here[0] + dist * math.sin(angle), ui.here[1] + dist * math.cos(angle))
        ui.elapsed += ms / 1000.
        ui.pulses.append(ms)

    def frames(skip_first, timeout):
        assert not skip_first and timeout == 16.
        for i in range(1, 15):
            ui.stage = i
            ui.elapsed += 1.1 if i == 1 else .48
            ui.device.image = _scene(406, 307, i)
            ui.fix = replace(fix, position=ui.here, camera=94.)
            ui.score = 2 if math.dist(ui.here, target) < 2.4 else 1
            ui._mg_is_challenge_hud.return_value = not (reflection and i == 1)
            yield None

    ui.loop.side_effect = frames
    monkeypatch.setattr(second, '_reflection', lambda _: True)
    second.walk_pulse.side_effect = pulse
    assert second.fris_second(*leg) is True
    assert ui.readings[-2:] == [2, 2] and ui.pulses
    assert math.dist(target, ui.here) < 2.4
    assert timer.current_time() - 6.4 <= 16.
    assert stick.release.call_count == stick.fly_vertical_release.call_count == 1 + int(reflection)
    stick.steer.assert_not_called()
    stick.fly_down_hold.assert_not_called()
    stick.fly_up_hold.assert_not_called()


@pytest.mark.parametrize('bad', [
    'late', 'global', 'camera', 'stale', 'frozen', 'clock', 'weak', 'other_plane', 'no_control', 'locked',
    'mount', 'nonfree', 'low', 'hitch', 'plate', 'special', 'enemy', 'close', 'popup', 'combat', 'unreadable',
    'count_early', 'score_jump', 'missing', 'clamped', 'wall', 'gate', 'late_marker', 'no_mesh', 'off_course',
    'reflection', 'two_reflections', 'missing_start', 'opposite',
])
def test_loss_or_uncertain_hud_brakes_both_contacts_without_another_input(leg, monkeypatch, bad):
    ui, course, timer, stick, fix, *_ = leg
    if bad == 'stale':
        ui.elapsed += 1.21
    if bad == 'missing_start':
        ui.device.image = _scene(None, None, 0)
    if bad == 'no_mesh':
        ui.nav_walk.return_value = None

    def frames(**kw):
        for i in range(1, 3):
            ui.elapsed += 2.51 if bad == 'hitch' else 16.1 if bad == 'late' else .94
            if bad == 'clock':
                ui.elapsed = 72.
            point = (None, None) if bad == 'missing' else (599, 599) if bad == 'clamped' else (406, 307)
            if bad != 'frozen':
                ui.device.image = _scene(*point, i)
            if bad == 'late_marker':
                monkeypatch.setattr(second, '_marker', lambda _: (ui.elapsed_increment(), 307))
                ui.elapsed_increment = lambda: setattr(ui, 'elapsed', ui.elapsed + 1.) or 406
            if bad in ('reflection', 'two_reflections'):
                ui._mg_is_challenge_hud.return_value = False
                monkeypatch.setattr(second, '_reflection', lambda _: bad == 'two_reflections')
            ui.fix = replace(fix, position=MISSED if bad == 'off_course' else INBOUND,
                             local=bad != 'global', camera={'camera': None, 'opposite': 184.}.get(bad, 94.),
                             plane=100000 if bad == 'other_plane' else 101000, inlier=.25 if bad == 'weak' else .6)
            ui.is_fly_up_visible.return_value = bad != 'no_control'
            ui.is_fly_up_locked.return_value = bad == 'locked'
            ui.is_mounted.return_value = bad != 'mount'
            ui.nav_fly_has_stamina = bad == 'nonfree'
            ui.flight_stamina.return_value = .07 if bad == 'low' else None
            ui.field_kibo_plates.return_value = [1] if bad == 'plate' else []
            ui.field_special_kibo.return_value = 'rare' if bad == 'special' else None
            if bad == 'enemy':
                monkeypatch.setattr(second, 'enemy_bars', lambda _: [1])
            if bad == 'close':
                monkeypatch.setattr(second, '_close_plate', lambda _: True)
            ui.appear.return_value = bad == 'popup'
            ui.is_field_combat.return_value = bad == 'combat'
            ui.score = {'unreadable': None, 'count_early': 2, 'score_jump': 3}.get(bad, 1)
            ui.nav_gate_at.return_value = bad == 'gate'
            ui.nav_flight_clear_of_gates.return_value = bad != 'wall'
            yield None

    ui.loop.side_effect = frames
    assert second.fris_second(*leg) is False
    second.walk_pulse.assert_not_called()
    assert stick.release.called and stick.fly_vertical_release.called
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', ['single', 'regression', 'no_count', 'stale', 'late_plate', 'late_special'])
def test_second_count_cannot_be_inferred_from_the_crossing(leg, bad):
    ui, course, _, _, fix, *_ = leg

    def frames(**kw):
        for i in range(1, 3 if bad == 'single' else 4):
            ui.elapsed += .95
            ui.device.image = _scene(406, 307, i)
            ui.fix = replace(fix, position=INBOUND if i == 1 else course.seeds[1][:2])
            ui.score = 1 if i == 1 or bad == 'no_count' or (i == 3 and bad == 'regression') else 2
            if i == 3 and bad == 'late_plate':
                ui.field_kibo_plates.return_value = [1]
            if i == 3 and bad == 'late_special':
                ui.field_special_kibo.return_value = 'rare'
            if i == 3 and bad == 'stale':
                ui.elapsed += 3.
            yield None

    ui.loop.side_effect = frames
    assert second.fris_second(*leg) is False
    second.walk_pulse.assert_called_once()


@pytest.mark.parametrize('case', ['unconfirmed', 'stale', 'lost', 'no_pickup', 'checked'])
def test_flight_loop_dispatches_only_at_one_and_requires_verified_two_before_three(leg, clock, monkeypatch, case):
    ui, course, _, stick, fix, *_ = leg
    ui.step = 0
    ui.minimap.update.side_effect = lambda *a, **k: replace(
        fix, position=PICKUP if ui.step == 1 else course.seeds[2][:2], local=case != 'lost')

    def frames(**kw):
        for i in range(1, 3 if case == 'checked' else 2):
            ui.step = i
            clock.tick(2.51 if case == 'stale' else .65)
            yield None

    ui.loop.side_effect = frames
    helper = Mock(return_value=case == 'checked')
    monkeypatch.setattr(second, 'fris_second', helper)
    counter = Mock(side_effect=lambda *a: 0 if case == 'unconfirmed' else 1 if ui.step == 1 else 3)
    monkeypatch.setattr(race, '_score', counter)
    assert not race._fly_race(ui, course, Timer(course.limit).start(), stick, took_off=False)
    if case in ('no_pickup', 'checked'):
        helper.assert_called_once()
        assert helper.call_args.args[4].position == PICKUP
        assert counter.call_count == (2 if case == 'checked' else 1)
    else:
        helper.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
