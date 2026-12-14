"""Use the two low blue indicators and the measured river floor on the PL10041 retry."""
from dataclasses import replace
from unittest.mock import Mock

import numpy as np
import pytest

from assets.explore.race.asset import MG_RACE_SEED
from module.base.button import get_button
from tasks.explore.minigames import race, race_river_fifth as fifth
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.joystick import CONTACT_ACTION, FLY_DOWN_BUTTON
from tests.explore.test_race_river import _session

ABOVE = (-60.4, -379.87)
WEST = (-65.99, -381.33)


@pytest.mark.parametrize('bad', [None, 'other', 'missing', 'unit', 'two', 'overlay', 'wrong'])
def test_fifth_distance_requires_one_low_blue_seed_marker(monkeypatch, bad):
    a = np.zeros((720, 1280, 3), np.uint8)
    template = get_button(MG_RACE_SEED).templates[0].image
    if bad != 'missing':
        y = 410 if bad == 'overlay' else 560
        a[y-10:y+10, 861:885] = template
    if bad == 'two':
        a[588:608, 572:596] = template
    text = {'unit': '6', 'other': '6mv', 'wrong': '86m'}.get(bad, '6m')
    monkeypatch.setattr(fifth.OCR_SEED_METRES, 'ocr_single_line', lambda _: text)
    assert fifth._marker(a) == (None if bad else (873, 560, 6))


def _play(monkeypatch, clock, bad=None):
    ui, course, timer, stick, fix, _, _ = _session(monkeypatch, clock)
    ui._has_nav_context.return_value = True
    fix = replace(fix, position=ABOVE)
    points = [ABOVE, (-63.67, -380.6), (-65.88, -381.32), WEST, (-66., -381.33),
              WEST, (-63.62, -380.7), (-61.2, -380.19), (-61., -380.1)]
    markers = [(584, 598, 3), None, (827, 575, 6), (873, 560, 6), (875, 560, 6)]
    if bad == 'no_first':
        markers[0] = None
    if bad == 'same_height':
        markers[0] = (584, 598, 1)
    if bad == 'no_second':
        markers[4] = None
    if bad == 'moving':
        points[4] = (-65.61, -381.28)
    if bad == 'far':
        points[3] = (-68., -382.)
    if bad == 'bank':
        points[4] = (-65.88, -372.98)
    if bad == 'single':
        points.pop()
    if bad == 'unchanged':
        points[6:] = [WEST] * 3

    def frames(**kw):
        assert not kw.get('skip_first')
        for i, dt in enumerate((.363, .38, .71, .444, .62, .72, .71, .52), 1):
            if i == len(points):
                return
            ui.step = i
            clock.tick(2.6 if bad == 'slow' and i == 2 else dt)
            ui.device.image[200:290, 300:410] = 90 if bad == 'frozen' else i*27
            if (i == 4 and bad == 'wild') or (i == 6 and bad == 'late_wild'):
                ui.field_kibo_plates.return_value = [1]
            if i == 4 and bad == 'special':
                ui.field_special_kibo.return_value = ('special',)
            if i == 5 and bad == 'locked':
                ui.is_fly_up_locked.return_value = True
            if i == 4 and bad == 'popup':
                ui.appear.return_value = True
            if i == 3 and bad == 'combat':
                ui.is_field_combat.return_value = True
            ui.minimap.update.return_value = replace(fix, position=points[i], local=bad != 'global',
                                                     camera=55. if bad == 'turn' else 6.4)
            yield

    def score(_, total):
        assert total == 16
        if bad == 'late_ocr' and ui.step == 4:
            clock.tick(.8)
        if bad == 'premature' and ui.step == 1:
            return 5
        if bad == 'drift' and ui.step == 8:
            return 4
        return 5 if ui.step >= 7 and bad != 'no_score' else 4

    ui.loop.side_effect = frames
    monkeypatch.setattr(fifth, '_marker', lambda _: markers[ui.step] if ui.step < len(markers) else None)
    monkeypatch.setattr(fifth, 'walk_pulse', lambda device, angle, ms: ui.pulses.append((ui.step, angle, ms)))
    monkeypatch.setattr(race, '_score', score)
    if bad == 'wall':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'gate':
        ui.nav_gate_at.return_value = True
    if bad == 'wrong_site':
        course = race.Course.from_spec(minigame_spec(20041))
    if bad == 'jp':
        monkeypatch.setattr(fifth, 'game_lang', lambda: 'jp')
    return ui, course, timer, stick, fix


@pytest.mark.parametrize('bad', [
    None, 'wrong_site', 'jp', 'no_first', 'same_height', 'no_second', 'moving', 'far', 'bank', 'gate', 'wall',
    'frozen', 'slow', 'wild', 'special', 'locked', 'late_wild', 'popup', 'combat', 'global', 'turn', 'late_ocr',
    'premature', 'drift', 'no_score', 'single', 'unchanged', 'deadline',
])
def test_four_of_sixteen_needs_a_confirmed_coast_and_two_fifth_readings(monkeypatch, clock, bad):
    ui, course, timer, stick, fix = _play(monkeypatch, clock, bad)
    result = fifth.retry_fifth(ui, course, timer, stick, fix, 101.27, 0., 1.8 if bad == 'deadline' else 10.7)
    if bad in ('wrong_site', 'jp', 'no_first', 'same_height'):
        assert result is None
    else:
        assert result is (bad is None)
    if bad in (None, 'drift', 'no_score', 'single', 'unchanged', 'locked', 'late_wild'):
        stick.tap.assert_called_once_with(FLY_DOWN_BUTTON, contact=CONTACT_ACTION, wait_ms=240)
        assert len(ui.pulses) == (0 if bad == 'locked' else 1 if bad in ('unchanged', 'late_wild') else 2)
        for step, angle, ms in ui.pulses:
            assert step in (5, 6) and 60. < angle < 90. and 90 <= ms <= 460
    else:
        stick.tap.assert_not_called()
        assert not ui.pulses
    stick.steer.assert_not_called()
    stick.fly_down_hold.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'single', 'no_score', 'earlier'])
def test_only_the_fifth_count_can_hand_back_to_seed_six(monkeypatch, clock, bad):
    ui, course, timer, stick, fix = _play(monkeypatch, clock, bad)
    middle = ui.loop.side_effect
    real_score = race._score
    observed = []
    verify = Mock(wraps=fifth.retry_fifth)
    monkeypatch.setattr(fifth, 'retry_fifth', verify)
    # Keep the fourth confirmed contact and the 3 m marker distinct.
    # The first three points have a common flight height.
    def frames(**kw):
        if kw.get('timeout') is not None:
            yield from middle(**kw)
            return
        for i, xy in enumerate([*(seed[:2] for seed in course.seeds[:3]), (-52.55, -404.88),
                                 (-54., -399.), (-55.13, -393.31), ABOVE, course.seeds[5][:2]]):
            ui.step = 0
            ui.value = min(i+1, 3) if i < 5 else 4 if i < 7 else 6
            clock.tick(1.2 if i in (3, 4) else .42)
            ui.device.image[160:230, 300:410] = i*31
            ui.minimap.update.return_value = replace(fix, position=xy)
            if i == 7:
                observed.append(i)
            yield

    ui.loop.side_effect = frames
    monkeypatch.setattr(race, '_score', lambda ui, total: real_score(ui, total) if ui.step else ui.value)
    if bad == 'earlier':
        monkeypatch.setattr(fifth, '_marker', lambda _: None)
    monkeypatch.setattr('tasks.explore.minigames.race_river.river_pass', lambda *_: False)
    assert not race._fly_race(ui, course, timer, stick, took_off=False)
    assert verify.called
    if bad in ('single', 'no_score'):
        assert not observed
    if bad is None:
        assert observed == [7] and len(ui.pulses) == 2
    ui._mg_claim_all_rewards.assert_not_called()
