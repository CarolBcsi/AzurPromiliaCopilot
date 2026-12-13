"""Verify first-seed control without treating a pass underneath the marker as a pickup."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from tasks.explore.minigames import race, race_ascent as ascent
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.joystick import CONTACT_ACTION, FLY_DOWN_BUTTON, FLY_UP_BUTTON
from tasks.map.route.walk import load_walk

# Local fixes and marker readings, PL12061 at 02:41:43–49.
TRACE = (
    (.55, (-404.27, 352.23), (652, 132, 26)),
    (.65, (-404.27, 352.23), (652, 132, 26)),
    (.64, (-404.27, 352.24), (652, 132, 26)),
    (.74, (-405.09, 354.14), (652, 146, 24)),
    (.86, (-407.08, 357.10), None),
    (.66, (-409.92, 361.28), (643, 382, 14)),
    (.51, (-412.03, 364.57), (644, 485, 11)),
    (.51, (-414.71, 367.56), (647, 548, 7)),
    (.61, (-417.01, 370.95), (651, 600, 6)),
    (.52, (-419.64, 374.36), (650, 600, 7)),
)


@pytest.mark.parametrize('bad', ['blank', 'duplicate', 'side', 'no_unit', 'ocr_noise', None])
def test_range_requires_one_blue_marker_and_an_exact_metres_label(monkeypatch, bad):
    image = np.zeros((720, 1280, 3), np.uint8)
    if bad != 'blank':
        template = get_button(MG_RACE_SEED).templates[0].image
        x = 530 if bad == 'side' else 631
        image[372:392, x:x + 24] = template
        if bad == 'duplicate':
            image[542:562, 631:655] = template
    text = {'no_unit': '14', 'ocr_noise': '1.4m'}.get(bad, '14m')
    monkeypatch.setattr(ascent.OCR_SEED_METRES, 'ocr_single_line', lambda _: text)
    assert ascent._range_marker(image) == ((643, 382, 14) if bad is None else None)


@pytest.mark.parametrize('marker, distance, direction', [
    ((644, 485, 11), 10.43, None), ((647, 548, 7), 6.45, None),
    ((651, 600, 6), 2.36, FLY_DOWN_BUTTON), ((650, 600, 7), 2., FLY_DOWN_BUTTON),
    ((650, 140, 7), 2., FLY_UP_BUTTON), ((650, 380, 7), 2., None),
    ((602, 599, 13), 2.12, None), ((648, 600, 13), 4.55, None), (None, 2., None),
])
def test_12061_marker_needs_excess_range_and_vertical_displacement(marker, distance, direction):
    result = ascent._correction(marker, distance)
    if direction is None:
        assert result is None
    else:
        assert result[0] == direction and 0 < result[1] <= 420


def _session(monkeypatch, case):
    course = race.Course.from_spec(minigame_spec(12061))
    ui = Mock()
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.nav_fly_has_stamina = False
    ui.is_in_main.return_value = ui._mg_is_challenge_hud.return_value = True
    ui.is_mounted.return_value = ui.is_flying.return_value = ui.is_fly_up_visible.return_value = True
    ui.is_field_combat.return_value = ui.is_auto_fighting.return_value = ui.is_combo.return_value = False
    ui.appear.return_value = ui.is_fly_up_locked.return_value = False
    ui.flight_stamina.return_value = None
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.nav_walk.side_effect = load_walk
    ui.nav_gate_at.return_value = None
    ui.nav_flight_clear_of_gates.return_value = case != 'gate'
    ui._has_nav_context.return_value = True
    ui.step = 0
    ui.elapsed = 0.
    clock = SimpleNamespace(current_time=lambda: ui.elapsed, reached=lambda: False)
    stick = Mock()
    monkeypatch.setattr(ascent, 'game_lang', lambda: 'jp' if case == 'jp' else 'cn')

    def frames(**kw):
        for ui.step, (dt, pos, marker) in enumerate(TRACE):
            ui.elapsed += 2.8 if case == 'slow' and ui.step == 8 else dt
            ui.device.image[120:280, 240:420] = 15 if case == 'frozen' else ui.step * 20
            if case == 'wild_at_start':
                ui.field_kibo_plates.return_value = [object()]
            if ui.step == 9:
                ui.is_fly_up_visible.return_value = case != 'up'
                ui.is_flying.return_value = case != 'down'
                ui.is_field_combat.return_value = case == 'combat'
                ui.appear.return_value = case == 'popup'
                ui.field_kibo_plates.return_value = [object()] if case == 'wild' else []
                ui.field_special_kibo.return_value = 'special' if case == 'special' else None
            yield None

    def fix(*a, **k):
        here = TRACE[ui.step][1]
        if case == 'drift' and ui.step == 4:
            here = (-411., 370.)
        return SimpleNamespace(position=here, camera=328., local=case != 'global',
                               plane=101000 if case == 'plane' else 100000, similarity=.94, inlier=.8)

    def marker(_):
        if case == 'no_first' and ui.step < 2:
            return None
        if case == 'one_low' and ui.step == 8:
            return None
        return TRACE[ui.step][2]

    def score(ui, total):
        assert total == 8
        if case == 'single':
            return int(ui.step == 9)
        if case == 'confirmed':
            return int(ui.step >= 8)
        if case == 'early':
            return int(ui.step >= 3)
        return 0

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = fix
    monkeypatch.setattr(ascent, '_range_marker', marker)
    monkeypatch.setattr(race, '_score', score)
    return ui, course, clock, stick


@pytest.mark.parametrize('case', [
    'unchanged', 'confirmed', 'single', 'early', 'wild', 'special', 'popup', 'combat', 'up', 'down', 'gate',
    'one_low', 'slow', 'drift', 'global', 'plane', 'frozen', 'no_first', 'wild_at_start',
])
def test_12061_first_ascent_requires_confirmed_pickup_and_releases_inputs(monkeypatch, case):
    ui, course, clock, stick = _session(monkeypatch, case)
    assert ascent.first_ascent(ui, course, clock, stick) is (case == 'confirmed')
    if case in ('gate', 'global', 'plane', 'frozen', 'no_first', 'wild_at_start'):
        stick.tap.assert_not_called()
        stick.steer.assert_not_called()
    else:
        first = stick.tap.call_args_list[0]
        assert first.args == (FLY_UP_BUTTON,)
        assert first.kwargs == {'contact': CONTACT_ACTION, 'wait_ms': 1100}
        assert stick.tap.call_count == (2 if case == 'unchanged' else 1)
        if case == 'unchanged':
            stick.tap.assert_called_with(FLY_DOWN_BUTTON, contact=CONTACT_ACTION, wait_ms=420)
    stick.fly_up_hold.assert_not_called()
    stick.fly_down_hold.assert_not_called()
    assert stick.release.called and stick.fly_vertical_release.called
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', ['jp', 'other', 'stamina', 'other_layout'])
def test_12061_leaves_other_flights_to_the_normal_controller(monkeypatch, bad):
    ui, course, clock, stick = _session(monkeypatch, bad)
    if bad == 'other':
        course = race.Course.from_spec(minigame_spec(10077))
    if bad == 'stamina':
        ui.nav_fly_has_stamina = True
    if bad == 'other_layout':
        course = replace(course, start=(1., 2., 3.))
    assert ascent.first_ascent(ui, course, clock, stick) is None
    stick.tap.assert_not_called()
    stick.steer.assert_not_called()


@pytest.mark.parametrize('bad', ['single', 'unchanged', 'later_stall', None])
def test_12061_only_a_confirmed_first_seed_hands_off_to_the_existing_flight_loop(monkeypatch, bad):
    ui, course, clock, stick = _session(monkeypatch, bad if bad in ('single', 'unchanged') else 'confirmed')
    first_frames = ui.loop.side_effect
    counts = []

    def frames(**kw):
        if kw.get('skip_first'):
            yield from first_frames(**kw)
            return
        ui.minimap.update.side_effect = None
        for i, seed in enumerate(course.seeds[1:], 2):
            ui.elapsed += .6
            ui.minimap.update.return_value = SimpleNamespace(
                position=seed[:2], plane=100000, local=True, camera=330., similarity=.95, inlier=.75)
            counts.append(i)
            monkeypatch.setattr(race, '_score', lambda *args: 1 if bad == 'later_stall' else counts[-1])
            yield None

    ui.loop.side_effect = frames
    assert race._fly_race(ui, course, clock, stick, took_off=False) is (bad is None)
    if bad in ('single', 'unchanged'):
        assert not counts
    else:
        assert counts == list(range(2, 9))
    ui._mg_claim_all_rewards.assert_not_called()
