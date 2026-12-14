"""PL12055: separate the near ring from the player before waiting for a real appearance."""
import math
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from module.base.button import get_button
from tasks.explore.minigames import mole, mole_plaza as plaza
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.walk import load_walk
from tests.explore.test_minigame_mole import _next_ring, _playback, _sunlit

START = (-214.35, -576.24)
FIRST = (-214.30, -574.22)
# Measured first two standing positions at 10:53:03/07. The two
# subsequent positions are simulated on the actual map at 1.3 m/s.
SECOND = (-214.30, -572.20)
NEAR = (-214.30, -571.48)


def _scene(monkeypatch):
    ui, spec, _, fix = _playback(monkeypatch, [])
    holes = [spec.object_world_pos(o) for o in spec.objects_by_spawner(6040770)]
    ui._mole_sign_read = spec.id
    ui.is_auto_fighting = ui.is_combo = lambda: False
    ui.is_hp_bar = lambda: True
    ui.hp_ratio = lambda: 1.
    ui.nav_walk = load_walk
    ui.nav_gate_at = lambda *a: False
    ui.nav_flight_clear_of_gates = lambda *a: True
    fix.local, fix.plane = True, spec.plane
    fix.position, fix.camera = SECOND, .7
    ui.now = 0.
    clock = SimpleNamespace(monotonic=lambda: ui.now)
    monkeypatch.setattr(plaza, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(mole, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(plaza, 'time', clock)
    monkeypatch.setattr(mole, 'time', clock)
    return ui, spec, fix, holes


def _frame(tick):
    image = np.full((720, 1280, 3), 88, dtype=np.uint8)
    image[170:225, 351:490] = tick * 50 % 256
    return image


def test_12055_off_axis_view_avoids_the_overlapping_centres(monkeypatch):
    _, _, _, holes = _scene(monkeypatch)
    point = holes[3]
    centred = bearing(SECOND, point)
    angle = plaza._side_angle(SECOND, point, holes)
    assert angle == pytest.approx(27.61, abs=.05)
    assert plaza._side_angle(SECOND, point, [point]) is None

    def centres(camera):
        return [mole._project_x(math.dist(SECOND, p[:2]), angle_diff(bearing(SECOND, p), camera)) for p in holes]

    stationary, side = centres(centred), centres(angle)
    assert abs(stationary[3] - stationary[1]) < 65
    assert min(abs(side[3] - side[i]) for i in [1, 2, 5]) > 85
    assert 400 < side[3] < 500 and 880 < side[2] < 970


def test_six_observed_starts_and_five_simulated_speeds_do_not_force_an_ambiguous_angle(monkeypatch):
    ui, spec, fix, holes = _scene(monkeypatch)
    starts = [START, (-214.88, -575.61), (-215.57, -575.68), (-214.83, -577.01),
              (-214.85, -574.99), (-214.93, -575.64)]
    point = holes[3]
    choices = []
    for start in starts:
        distance = math.dist(start, point[:2])
        direction = tuple((b - a) / distance for a, b in zip(start, point[:2]))
        for speed in (1.1, 1.2, 1.3, 1.4, 1.5):
            first = tuple(a + 1.45 * speed * b for a, b in zip(start, direction))
            second = min(1.45, (distance - 1.45 * speed - 2.1) / 1.3)
            fix.position = tuple(a + second * speed * b for a, b in zip(first, direction))
            if not plaza._stance(ui, spec, fix, holes, (start, first, point), 2):
                assert math.dist(fix.position, point[:2]) > 3.75
                continue
            camera = plaza._side_angle(fix.position, point, holes)
            if camera is None:
                assert start == (-215.57, -575.68) and speed == 1.1
                continue
            gap = math.dist(fix.position, point[:2])
            angle = angle_diff(bearing(fix.position, point), camera)
            assert abs(angle) < (30 if gap > 2.5 else 38)
            assert abs(mole._project_x(gap, angle) - 640.) >= 110.
            choices.append(camera)
    assert len(choices) == 26
    ui.field_attack.assert_not_called()
    mole.walk_pulse.assert_not_called()


@pytest.mark.parametrize('bad', [
    'one', 'missing', 'wrong_hole', 'other', 'jp', 'sign', 'wrong_plane', 'global', 'weak', 'camera',
    'drift', 'stalled', 'gate', 'wall', 'water', 'missing_ground', 'plate', 'lock', 'combo', 'hp',
    'duplicate', 'expired', 'slow', 'turn_cap',
])
def test_no_input_from_a_position_or_single_ring_alone(monkeypatch, bad):
    ui, spec, fix, holes = _scene(monkeypatch)
    stage = START, FIRST, holes[3]
    if bad == 'missing':
        stage = None
    if bad == 'wrong_hole':
        stage = START, FIRST, holes[4]
    if bad == 'other':
        spec = minigame_spec(12056)
    if bad == 'jp':
        monkeypatch.setattr(plaza, 'game_lang', lambda: 'jp')
    if bad == 'sign':
        ui._mole_sign_read = None
    if bad == 'wrong_plane':
        fix.plane = 101000
    if bad == 'global':
        fix.local = False
    if bad == 'weak':
        fix.inlier = .3
    if bad == 'camera':
        fix.camera = None
    if bad == 'drift':
        fix.position = (-215.6, -572.2)
    if bad == 'stalled':
        fix.position = FIRST
    if bad == 'gate':
        ui.nav_gate_at = lambda *a: True
    if bad == 'wall':
        ui.nav_flight_clear_of_gates = lambda *a: False
    if bad == 'water':
        monkeypatch.setattr(load_walk(spec.plane), 'line', lambda *a: SimpleNamespace(water=.4))
    if bad == 'missing_ground':
        monkeypatch.setattr(plaza, '_floor', lambda *a: None)
    if bad == 'plate':
        ui.field_kibo_plates = lambda: [object()]
    if bad == 'lock':
        ui.is_field_locked_on = lambda: True
    if bad == 'combo':
        ui.is_combo = lambda: True
    if bad == 'hp':
        ui.hp_ratio = lambda: .75
    view = plaza.PlazaView()
    for i in (0, 1):
        ui.device.image = _frame(0 if bad == 'duplicate' else i)
        ui.now += 2.5 if bad == 'expired' else .7
        stamp = ui.now - (.65 if bad == 'slow' else 0.)
        view.observe(ui, spec, fix, holes, stage, 1 if bad == 'one' else 2, stamp, 4 if bad == 'turn_cap' else 0)
    ui.joystick.camera_turn.assert_not_called()
    mole.walk_pulse.assert_not_called()
    ui.field_attack.assert_not_called()


@pytest.mark.parametrize('bad', ['frozen', 'reverse', 'stale_angle', 'overshoot', 'drift', None])
def test_camera_requires_a_fresh_view_in_the_requested_direction(monkeypatch, bad):
    ui, spec, fix, holes = _scene(monkeypatch)
    stage = START, FIRST, holes[3]
    view = plaza.PlazaView()
    for i in (0, 1):
        ui.device.image = _frame(i)
        ui.now += .7
        assert view.observe(ui, spec, fix, holes, stage, 2, ui.now, 0)
    ui.joystick.camera_turn.assert_called_once()
    fix.camera = {'reverse': 339., 'stale_angle': .8, 'overshoot': 65.}.get(bad, 27.6)
    if bad == 'drift':
        fix.position = (-214.61, -572.2)
    ui.device.image = _frame(1 if bad == 'frozen' else 2)
    assert view.refreshed(fix, ui.device.image) is (bad is None)
    ui.now += .6
    view.observe(ui, spec, fix, holes, stage, 2, ui.now, 1)
    ui.joystick.camera_turn.assert_called_once()
    mole.walk_pulse.assert_not_called()
    ui.field_attack.assert_not_called()


@pytest.mark.parametrize('case', ['clear', 'failed_drag', 'missing', 'plate', 'decoy', 'target', 'one', 'masked'])
def test_side_view_reacquires_the_enlarged_rim_before_a_final_step(monkeypatch, case):
    visible = mole._visible_hole
    ui, spec, fix, holes = _scene(monkeypatch)
    monkeypatch.setattr(mole, '_visible_hole', visible)
    fix.position = START
    ui.score = 0
    ui.i = 0

    def frames(**kw):
        for i in range(12):
            ui.now += .65
            ui.i = i
            fix.position = (START, FIRST, SECOND, NEAR)[mole.walk_pulse.call_count]
            image = ui.device.image = _frame(i)
            if ui.joystick.camera_turn.called and case != 'failed_drag':
                fix.camera = 27.6
            if case == 'plate' and i >= 7:
                ui.field_kibo_plates = lambda: [object()]
            if i < 2:
                _next_ring(image, 0, 640, 364, 1.)
            elif i < 4:
                _next_ring(image, 0, 640, 394, 11.66/8.84)
            elif i in (6, 7) and case != 'missing':
                _next_ring(image, 0, 455, 433, 11.66/6.82)
            if i >= 8 and (case in ('target', 'decoy', 'masked') or (case == 'one' and i == 8)):
                image = ui.device.image = _sunlit()
                image[170:225, 351:490] = i * 50 % 256
                for asset, x, y in ((mole.MG_MOLE_MOUND, 487, 420), (mole.MG_MOLE_QUESTION, 523, 366)):
                    if case == 'masked' and asset == mole.MG_MOLE_QUESTION:
                        continue
                    tile = cv2.resize(get_button(asset).templates[-1].image, None, fx=1.7, fy=1.7)
                    h, w = tile.shape[:2]
                    image[y-h//2:y-h//2+h, x-w//2:x-w//2+w] = tile
                if case == 'decoy':
                    image[390:450, 449:525] = (51, 135, 85)
            yield None

    ui.loop = frames
    # Keep the original marker, mound, terrain, and colour checks in the loop.
    mole._play(ui, spec, holes)
    ui.joystick.camera_turn.assert_called_once()
    assert mole.walk_pulse.call_count == (2 if case in ('failed_drag', 'missing', 'plate') else 3)
    assert ui.field_attack.call_count == int(case == 'target')
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
