"""Verify the two Fris opening straights without inferring any score from a flight."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from tasks.explore.minigames import race, race_fris_first as first
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.joystick import CONTACT_ACTION, FLY_UP_BUTTON


@pytest.mark.parametrize('point', [(565, 158), (626, 185), (605, 599), None, 'duplicate'])
def test_blue_indicator_must_be_unique(point):
    frame = np.zeros((720, 1280, 3), np.uint8)
    if point:
        for x, y in ([(565, 158), (626, 185)] if point == 'duplicate' else [point]):
            frame[y-10:y+10, x-12:x+12] = get_button(MG_RACE_SEED).templates[0].image
    assert first._marker(frame) == (None if point == 'duplicate' else point)


def _bright_disc(pid):
    frame = np.zeros((720, 1280, 3), np.uint8)
    x, y = (565, 158) if pid == 20116 else (626, 185)
    patch = frame[y-10:y+10, x-12:x+12]
    patch[:] = get_button(MG_RACE_SEED).templates[0].image
    r, g, b = np.moveaxis(patch.astype(np.int16), 2, 0)
    white = (b >= 215) & (g >= 171) & (r > 145) & (b-r < 80)
    blue = (b-r >= 38) & (g-r > 19) & (b > 152) & (b-g > 8)
    patch[~white & ~blue] = (130, 200, 248)
    return frame, patch, (x, y)


@pytest.mark.parametrize('pid', [20116, 20118])
@pytest.mark.parametrize('bad', [
    None, 'duplicate', 'shift', 'solid', 'centre', 'arch', 'first', 'wrong_course', 'grey',
])
def test_fris_bright_background_requires_a_distinct_arch_stroke_and_disc(pid, bad):
    frame, patch, centre = _bright_disc(pid)
    assert first._marker(frame) is None
    if bad == 'duplicate':
        frame[421:441, 661:685] = patch
    if bad == 'shift':
        frame = np.roll(frame, 7, axis=1)
    if bad == 'solid':
        patch[:] = (75, 135, 205)
    if bad == 'centre':
        patch[:8, 9:14] = (75, 135, 205)
    if bad == 'arch':
        patch[:, :6] = (75, 135, 205)
    if bad == 'first':
        pid = 10077
    if bad == 'wrong_course':
        pid = 20118 if pid == 20116 else 20116
    if bad == 'grey':
        patch[:] = patch.mean(axis=2, keepdims=True)
    assert first._fris_start_marker(frame, pid) == (None if bad else centre)


def _session(monkeypatch, pid, bad=None):
    course = race.Course.from_spec(minigame_spec(pid))
    ui, stick = Mock(), Mock()
    ui.nav_fly_has_stamina = False
    ui._has_nav_context.return_value = ui.is_in_main.return_value = ui._mg_is_challenge_hud.return_value = True
    ui.is_mounted.return_value = ui.is_flying.return_value = ui.is_fly_up_visible.return_value = True
    ui.is_field_combat.return_value = ui.is_auto_fighting.return_value = ui.is_combo.return_value = False
    ui.appear.return_value = ui.is_fly_up_locked.return_value = False
    ui.FLY_STAMINA_LAND_MIN = .2
    ui.flight_stamina.return_value = None
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.nav_gate_at.return_value = None
    ui.nav_flight_clear_of_gates.return_value = bad != 'gate'
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.elapsed = 0.
    clock = SimpleNamespace(current_time=lambda: ui.elapsed, reached=lambda: False)
    if pid == 20116:
        origin, marker, camera, arrow = (331.08, -275.79), (565, 158), 19., 8.
        route = [origin, origin, origin, (331.4, -271.3), (331.6, -268.1), (331.65, -267.5)]
    else:
        origin, marker, camera, arrow = (-310.83, 107.19), (626, 185), 87.8, 89.
        route = [origin, origin, origin, (-305.83, 107.25), (-300.71, 107.5), (-295.45, 107.7), (-294.23, 107.8)]

    def frames(**kw):
        assert kw['skip_first'] and kw['timeout'] == 16.
        for i, pos in enumerate(route):
            ui.index = i
            ui.elapsed += 2.6 if bad == 'slow' and i == 2 else .8
            if bad == 'deadline' and i == 2:
                ui.elapsed = 16.1
            ui.device.image[120:340, 280:460] = 50 if bad == 'frozen' else i*30
            if bad == 'drift' and i == 1:
                pos = (pos[0]+.5, pos[1])
            if bad == 'off_course' and i == 3:
                pos = (pos[0]+4., pos[1]+4.)
            if bad == 'no_move':
                pos = origin
            yaw = 73.1 if pid == 20118 and i == 1 else camera
            if bad == 'camera' or (bad == 'turn' and i >= 2):
                yaw = 260.
            if i == 2:
                ui.flight_stamina.return_value = .1 if bad == 'empty' else None
                ui.is_flying.return_value = bad != 'ground'
                ui.is_mounted.return_value = bad != 'mount'
                ui.is_fly_up_visible.return_value = bad != 'hidden'
                ui.is_fly_up_locked.return_value = bad == 'locked'
                ui.field_kibo_plates.return_value = [object()] if bad == 'wild' else []
                ui.field_special_kibo.return_value = 'special' if bad == 'special' else None
                ui.is_field_combat.return_value = bad == 'combat'
                ui.appear.return_value = bad == 'popup'
            ui.minimap.update.return_value = SimpleNamespace(
                position=pos, local=bad != 'global', plane=100000 if bad == 'plane' else 101000,
                camera=yaw, rotation=None if bad == 'no_arrow' else arrow,
                similarity=.76 if bad == 'weak' else .95, inlier=.6)
            yield

    def read(_):
        if ui.index < 2:
            return None if bad == 'missing' else marker
        if bad == 'no_lift':
            return marker
        return (605, 599) if bad == 'too_high' else (marker[0], 308)

    def score(ui, total):
        assert total == 13
        if bad == 'late_ocr' and ui.index == 2:
            ui.elapsed += .7
        if bad == 'early':
            return int(ui.index >= 2)
        if bad in ('one', 'missing_score') and ui.index == len(route)-1:
            return 0 if bad == 'one' else None
        return int(ui.index >= len(route)-2 and bad != 'no_score')

    ui.loop.side_effect = frames
    monkeypatch.setattr(first, '_marker', read)
    monkeypatch.setattr(first, 'walk_pulse', Mock())
    monkeypatch.setattr(race, '_score', score)
    return ui, course, clock, stick


@pytest.mark.parametrize('pid', [20116, 20118])
@pytest.mark.parametrize('bad', [
    None, 'gate', 'frozen', 'plane', 'global', 'weak', 'missing', 'camera', 'no_arrow', 'drift', 'early',
    'ground', 'mount', 'hidden', 'locked', 'wild', 'special', 'combat', 'popup', 'empty', 'slow', 'deadline',
    'turn', 'late_ocr', 'no_lift', 'too_high', 'one', 'missing_score', 'no_score', 'off_course', 'no_move',
])
def test_one_bounded_ascent_and_two_real_first_pickup_frames(monkeypatch, pid, bad):
    ui, course, clock, stick = _session(monkeypatch, pid, bad)
    assert first.fris_first(ui, course, clock, stick) is (bad is None)
    stick.release.assert_called_once()
    stick.fly_vertical_release.assert_called_once()
    stick.fly_up_hold.assert_not_called()
    stick.fly_down_hold.assert_not_called()
    stick.steer.assert_not_called()
    if bad in ('gate', 'frozen', 'plane', 'global', 'weak', 'missing', 'camera', 'no_arrow', 'drift'):
        stick.tap.assert_not_called()
    else:
        stick.tap.assert_called_once_with(FLY_UP_BUTTON, contact=CONTACT_ACTION, wait_ms=380)
    if bad not in (None, 'one', 'missing_score', 'no_score', 'off_course', 'no_move'):
        first.walk_pulse.assert_not_called()
    elif bad in ('no_move', 'off_course'):
        assert first.walk_pulse.call_count == 1
    else:
        assert first.walk_pulse.call_count == (2 if pid == 20116 else 3)
        assert all(90 <= c.args[2] <= 680 for c in first.walk_pulse.call_args_list)
        # A spurious 73° replaces the second measured 88° in the real
        # 20118 pair. The straight still needs a nearly forward pulse.
        if pid == 20118:
            assert abs(first.walk_pulse.call_args_list[0].args[1]) < 4.
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', ['jp', 'other', 'changed', 'stamina', 'ground'])
def test_other_boards_keep_the_existing_controller(monkeypatch, bad):
    ui, course, clock, stick = _session(monkeypatch, 20116)
    if bad == 'jp':
        monkeypatch.setattr(first, 'game_lang', lambda: 'jp')
    if bad == 'other':
        course = race.Course.from_spec(minigame_spec(10077))
    if bad == 'changed':
        course = replace(course, seeds=course.seeds[::-1])
    if bad == 'stamina':
        ui.nav_fly_has_stamina = True
    if bad == 'ground':
        course = replace(course, kind=0)
    assert first.fris_first(ui, course, clock, stick) is None
    assert not stick.mock_calls
    ui.loop.assert_not_called()


@pytest.mark.parametrize('pid', [20116, 20118])
@pytest.mark.parametrize('bad', [None, 'one', 'no_score', 'stall'])
def test_handoff_never_skips_the_second_orb(monkeypatch, pid, bad):
    ui, course, clock, stick = _session(monkeypatch, pid, bad)
    opening = ui.loop.side_effect
    later = []

    def frames(**kw):
        if kw.get('skip_first'):
            yield from opening(**kw)
            return
        for count, seed in enumerate(course.seeds[1:], 2):
            ui.elapsed += .75
            ui.minimap.update.return_value = SimpleNamespace(
                position=seed[:2], plane=101000, camera=88., similarity=.95, inlier=.7, local=True)
            later.append(count)
            monkeypatch.setattr(race, '_score', lambda *args: 1 if bad == 'stall' else later[-1])
            yield

    ui.loop.side_effect = frames
    assert race._fly_race(ui, course, clock, stick, took_off=False) is (bad is None)
    assert later == ([] if bad in ('one', 'no_score') else list(range(2, 14)))
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'frozen', 'late_again', 'wild', 'control', 'late_score', 'no_progress'])
def test_20118_slow_second_step_waits_for_a_fresh_fix_and_never_uses_the_old_frame(monkeypatch, bad):
    ui, course, clock, stick = _session(monkeypatch, 20118)
    fixes = [
        (-310.82, 107.22), (-310.82, 107.21), (-310.83, 107.22), (-305.01, 107.23), (-305., 107.23),
    ]
    pulses = []

    def frames(**kw):
        for i, pos in enumerate(fixes):
            ui.index = i
            ui.elapsed += .7
            if i == 4 and bad == 'no_progress':
                pos = fixes[2]
            ui.minimap.update.return_value = SimpleNamespace(
                position=pos, local=True, plane=101000, camera=88., rotation=89., similarity=.98, inlier=.61)
            ui.device.image[120:340, 280:460] = 45 * (3 if i == 4 and bad == 'frozen' else i)
            if i == 4:
                ui.field_kibo_plates.return_value = [1] if bad == 'wild' else []
                ui.is_fly_up_locked.return_value = bad == 'control'
            yield

    def score(_, total):
        if ui.index == 3 or (ui.index == 4 and bad == 'late_again'):
            ui.elapsed += .72
        return int(ui.index == 4 and bad == 'late_score')

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = None
    monkeypatch.setattr(first, 'walk_pulse', lambda *args: pulses.append(ui.index))
    monkeypatch.setattr(race, '_score', score)
    assert first.fris_first(ui, course, clock, stick) is False
    assert pulses == ([2, 4] if bad is None else [2])
    stick.tap.assert_called_once_with(FLY_UP_BUTTON, contact=CONTACT_ACTION, wait_ms=380)
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'edge', 'wrong_arrow', 'prior_arrow', 'prior_yaw', 'wrong_yaw', 'weak', 'moved', 'frozen', 'lost',
    'edge_marker', 'height', 'no_lift', 'missing', 'cone', 'late', 'changed', 'health', 'locked', 'wild',
    'special', 'stamina', 'ground', 'early', 'reward', 'combat', 'gate', 'stale',
])
def test_020228_stationary_lift_needs_two_arrows_and_a_verified_shift_before_walking(monkeypatch, bad):
    ui, course, clock, stick = _session(monkeypatch, 20118)
    ui.is_hp_bar.return_value = True
    ui.is_field_locked_on.return_value = False
    ui.hp_ratio.return_value = 1.
    ui.minimap.update.side_effect = None
    fixes = [
        ((-310.84, 107.18), 88.2), ((-310.86, 107.18), 88.2),
        ((-310.84, 107.20), 84. if bad == 'prior_yaw' else 88.3),
        ((-310.84, 107.26), {'wrong_yaw': 54., 'edge': 79.4}.get(bad, 77.2)),
    ]

    def frames(**kw):
        assert kw['skip_first'] and kw['timeout'] == 16.
        for i, (p, yaw) in enumerate(fixes):
            ui.index = i
            ui.elapsed += 2.6 if i == 3 and bad == 'stale' else (.3, .81, 1.17, .49)[i]
            ui.device.image = np.full((720, 1280, 3), (2 if bad == 'frozen' and i == 3 else i)*38, np.uint8)
            if i == 3:
                ui.is_field_locked_on.return_value = bad == 'locked'
                ui.is_field_combat.return_value = bad == 'combat'
                ui.is_flying.return_value = bad != 'ground'
                ui.hp_ratio.return_value = .97 if bad == 'health' else 1.
                ui.field_kibo_plates.return_value = [1] if bad == 'wild' else []
                ui.field_special_kibo.return_value = 'rare' if bad == 'special' else None
                ui.flight_stamina.return_value = .1 if bad == 'stamina' else None
                ui.nav_gate_at.return_value = bad == 'gate'
                ui.appear.side_effect = lambda button: bad == 'reward' and button == first.GET_REWARD
                if bad == 'moved':
                    p = (-310.63, 107.20)
            wrong = i == 2 and bad == 'prior_arrow' or i == 3 and bad == 'wrong_arrow'
            ui.minimap.update.return_value = SimpleNamespace(
                position=p, local=True, plane=101000, camera=yaw, rotation=81. if wrong else 89.,
                similarity=.98, inlier=.515 if i == 3 and bad == 'weak' else .552)
            yield

    def cones(tracker, image, fix, *, narrow):
        assert narrow and ui.index == 3
        if bad == 'changed':
            ui.device.image = image.copy()
        if bad == 'late':
            ui.elapsed += .66
        return {'lost': None, 'cone': 78.}.get(bad, 88.95)

    ui.loop.side_effect = frames
    shifted = {'missing': None, 'edge_marker': (654, 252), 'height': (627, 302),
               'no_lift': (627, 185)}.get(bad, (627, 252))
    monkeypatch.setattr(first, '_marker', lambda _: [(626, 185), (626, 185), None, shifted][ui.index])
    monkeypatch.setattr(first, '_inner_cone', cones)
    monkeypatch.setattr(race, '_score', lambda *args: int(bad == 'early' and ui.index == 3))
    # The recording ends at a stationary 0/13. Neither a direction
    # correction nor a blue icon proves a pickup.
    assert first.fris_first(ui, course, clock, stick) is False
    stick.tap.assert_called_once_with(FLY_UP_BUTTON, contact=CONTACT_ACTION, wait_ms=380)
    if bad in (None, 'edge'):
        first.walk_pulse.assert_called_once_with(ui.device, pytest.approx(2.9, abs=.05), 680)
        assert all(call.kwargs['rotation'] for call in ui.minimap.update.call_args_list)
    else:
        first.walk_pulse.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
