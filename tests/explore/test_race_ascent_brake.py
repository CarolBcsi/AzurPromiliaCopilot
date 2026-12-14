"""Reproduce the two fast approaches to PL12061's first seed, without granting a pickup from motion."""
import math
from types import SimpleNamespace

import pytest

from tasks.explore.minigames import race, race_ascent as ascent
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.joystick import CONTACT_ACTION, FLY_UP_BUTTON
from tests.explore.test_race_ascent import TRACE, _session

FIRST = race.Course.from_spec(minigame_spec(12061)).seeds[0]
FAST = ((-412.03, 364.57), (-414.71, 367.56), .51, (644, 485, 11), (647, 548, 7))
SLOW_FRAME = ((-411.24, 361.97), (-414.81, 366.92), .89, (661, 524, 14), (665, 600, 8))


@pytest.mark.parametrize('observed', [FAST, SLOW_FRAME])
def test_12061_release_precedes_the_next_observed_crossing(observed):
    a, b, dt, previous, current = observed
    ms = ascent._braking_step(a, b, FIRST, dt, previous, current)
    assert 350 <= ms <= 420
    assert ms < dt * 1000
    assert math.dist(a, b) / dt * (ms / 1000 + .25) < math.dist(b, FIRST[:2])


@pytest.mark.parametrize('bad', [
    'one', 'missing', 'wrong_side', 'bad_range', 'flat', 'off_course', 'slow', 'stale', 'distant',
])
def test_12061_no_pulse_from_one_marker_or_an_unrelated_approach(bad):
    a, b, dt, previous, current = FAST
    if bad == 'one':
        previous = None
    elif bad == 'missing':
        current = None
    elif bad == 'wrong_side':
        current = (610, 548, 7)
    elif bad == 'bad_range':
        current = (647, 548, 10)
    elif bad == 'flat':
        previous = current
    elif bad == 'off_course':
        a = (-409., 368.5)
    elif bad == 'slow':
        dt = .89
    elif bad == 'stale':
        dt = 1.5
    elif bad == 'distant':
        b = a
    assert not ascent._braking_step(a, b, FIRST, dt, previous, current)


def _play(monkeypatch, *, speed=7.8, coast=.25, fault=None):
    ui, course, timer, stick = _session(monkeypatch, 'unchanged')
    ui.p = TRACE[0][1]
    ui.heading = None
    ui.inputs = []
    ui.count = 0
    ui.approach = []

    def frames(**kw):
        for i in range(13):
            ui.step = i
            ui.elapsed += TRACE[i][0] if i < 8 else .55
            ui.device.image[120:280, 240:420] = (i * 43) % 256
            if i < 8:
                ui.p = TRACE[i][1]
            if i == 7 and fault == 'wild':
                ui.field_kibo_plates.return_value = [object()]
            if i == 8 and fault == 'late_wild':
                ui.field_special_kibo.return_value = ('special',)
            if i == 8 and fault == 'combat':
                ui.is_field_combat.return_value = True
            if i == 8 and fault == 'off_axis':
                ui.p = (ui.p[0] + 8., ui.p[1])
            if i >= 8 and fault == 'frozen':
                ui.device.image[120:280, 240:420] = (7 * 43) % 256
            yield None

    def fix(*a, **kw):
        return SimpleNamespace(position=ui.p, camera=328., local=True, plane=100000, similarity=.94, inlier=.8)

    def pulse(device, angle, ms):
        assert device is ui.device and not ui.heading
        assert ui.step >= 7 and ui.count == 0
        assert 0 < ms <= 420
        ui.inputs.append((ui.step, 'pulse', ms))
        ui.approach.append(ui.p)
        if fault == 'no_motion':
            return
        distance = speed * (ms / 1000. + coast)
        direction = math.radians(angle + stick.camera)
        ui.p = (ui.p[0] + math.sin(direction) * distance, ui.p[1] + math.cos(direction) * distance)
        if fault == 'no_credit':
            return
        # A simulated pickup is a new HUD observation. The production logic
        # has no access to the altitude used by this replay.
        if math.dist((*ui.p, FIRST[2] + .2), FIRST) <= 2.4:
            ui.count = 1

    def score(*args):
        if ui.step in (6, 7):
            assert ui.heading is None
        if ui.step == 7 and fault == 'unreadable':
            return None
        return ui.count

    def marker(_):
        if ui.step == 7:
            if fault == 'no_marker':
                return None
            if fault == 'late_read':
                ui.elapsed += .75
            if fault == 'late_plate':
                ui.field_kibo_plates.return_value = [object()]
        if ui.step < 8:
            return TRACE[ui.step][2]
        if fault == 'lost_marker':
            return None
        return 645, 385, round(math.dist(ui.p, FIRST[:2]))

    def steer(heading, run=False):
        assert not run and 1 < ui.step < 7
        ui.heading = heading

    def vertical(button, contact, wait_ms):
        assert ui.heading is None and contact == CONTACT_ACTION
        ui.inputs.append((ui.step, 'vertical', wait_ms))

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = fix
    stick.steer.side_effect = steer
    stick.release.side_effect = lambda: setattr(ui, 'heading', None)
    stick.tap.side_effect = vertical
    monkeypatch.setattr(ascent, 'walk_pulse', pulse)
    monkeypatch.setattr(ascent, '_range_marker', marker)
    monkeypatch.setattr(race, '_score', score)
    result = ascent.first_ascent(ui, course, timer, stick)
    assert ui.inputs[0] == (1, 'vertical', 1100)
    stick.tap.assert_called_once_with(FLY_UP_BUTTON, contact=CONTACT_ACTION, wait_ms=1100)
    assert ui.heading is None and stick.fly_vertical_release.called
    ui._mg_claim_all_rewards.assert_not_called()
    return result, ui


@pytest.mark.parametrize('speed,coast', [(6., .22), (6.6, .25), (7.8, .25), (8.5, .31)])
def test_12061_paced_entry_still_requires_two_hud_readings(monkeypatch, speed, coast):
    result, ui = _play(monkeypatch, speed=speed, coast=coast)
    assert result and ui.count == 1
    assert 1 <= len(ui.approach) <= 2
    if len(ui.approach) == 2:
        assert math.dist(ui.approach[1], FIRST[:2]) < math.dist(ui.approach[0], FIRST[:2]) - .35


@pytest.mark.parametrize('fault,number', [
    ('wild', 0), ('late_plate', 0), ('late_read', 0), ('unreadable', 0), ('no_marker', 0),
    ('late_wild', 1), ('combat', 1), ('frozen', 1), ('off_axis', 1), ('no_motion', 1),
    ('no_credit', 2), ('lost_marker', 1),
])
def test_12061_braking_releases_on_uncertain_evidence(monkeypatch, fault, number):
    result, ui = _play(monkeypatch, speed=5.8, coast=.20, fault=fault)
    assert not result and len(ui.approach) == number
